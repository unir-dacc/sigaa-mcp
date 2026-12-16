"""Saldo do cartão do Restaurante Universitário (somente consulta), no SIPAC.

Origem: portal do discente, menu *Outros* > "Saldo do Cartão do Restaurante": um link GET
para ``/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf...``,
que redireciona (passando por ``/sipac/logon.do?...&passaporte=true``) para
``sipac.unir.br/sipac/restaurante/vendas/saldo_cartao.jsf``. A sessão httpx segue o salto sem
novo login. Mapeamento em ``docs/features/restaurante.md``.

A página tem uma ``table.listagem`` "Saldo do Cartão do Restaurante"; sem cartão ela traz só
"Você não possui um cartão do restaurante." Somente leitura: nada de comprar créditos (o link
"Voltar para o SIGAA" também não é clicado).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.parsers import clean, extract_messages, soup_of

#: Link "Saldo do Cartão do Restaurante" do portal (GET; salta para o SIPAC).
URL_SALDO = (
    "/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf"
    "?voltar=/sigaa/verPortalDiscente"
)

# O redirecionamento para o SIPAC leva o login do usuário na URL (``logon.do?login=...``) e o
# httpx registra cada requisição no log (nível INFO). Mascaramos esses parâmetros.
_PARAMS_SENSIVEIS = re.compile(r"((?:login|passaporte|senha|cpf)=)[^&\s\"']+", re.IGNORECASE)


class _MascararLogin(logging.Filter):
    """Troca ``login=...`` (e afins) por ``login=***`` nas mensagens do logger do httpx."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except (TypeError, ValueError):  # mensagem malformada: o logging trata
            return True
        if _PARAMS_SENSIVEIS.search(msg):
            record.msg, record.args = _PARAMS_SENSIVEIS.sub(r"\1***", msg), ()
        return True


def _instalar_filtro_log() -> None:
    logger = logging.getLogger("httpx")
    if not any(isinstance(f, _MascararLogin) for f in logger.filters):
        logger.addFilter(_MascararLogin())


_instalar_filtro_log()

#: Rótulos com dados pessoais (não devolvidos).
_PESSOAIS = re.compile(r"^(cpf|nome|usuario|matricula|e-?mail|documento|rg)\b")
_SEM_CARTAO = re.compile(r"n[ãa]o possui (um )?cart[ãa]o", re.IGNORECASE)
_SALDO_TEXTO = re.compile(
    r"saldo(?:\s+(?:atual|dispon[íi]vel))?\s*:?\s*(R\$\s*-?[\d.]+,\d{2}|-?\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)


@dataclass
class SaldoRestaurante:
    """Saldo e operações do cartão do RU, como exibidos pelo SIPAC."""

    tem_cartao: bool | None = None
    saldo: str | None = None
    saldo_valor: float | None = None
    #: pares rótulo -> valor exibidos sobre o cartão (ex.: número, tipo, situação).
    cartao: dict[str, str] = field(default_factory=dict)
    #: operações (refeições, compras e compensações de créditos, transferências).
    extrato: list[dict[str, str]] = field(default_factory=list)
    total_operacoes: int = 0
    mensagens: list[str] = field(default_factory=list)
    #: notas de rodapé do SIPAC (ex.: "* Esta informação pode está depreciada...").
    notas: list[str] = field(default_factory=list)


def _norm(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def valor_monetario(texto: str | None) -> float | None:
    """'R$ 12,50' -> 12.5; '1.234,00' -> 1234.0; '3' -> 3.0; sem número -> None."""
    m = re.search(r"-?\d[\d.]*(?:,\d+)?", texto or "")
    if not m:
        return None
    t = m.group(0)
    t = t.replace(".", "").replace(",", ".") if "," in t else t
    try:
        return float(t)
    except ValueError:
        return None


def _rotulo(texto: str) -> str:
    return clean(texto).rstrip(":*").strip()


def _cabecalho(tabela: Tag) -> list[str]:
    tr = tabela.select_one("thead tr")
    if tr is None:
        tr = next((t for t in tabela.find_all("tr") if t.find("th", recursive=False)), None)
    if tr is None or tr.find("td", recursive=False) and tr.find("th", recursive=False):
        return []  # linha "Rótulo: valor", não cabeçalho
    cab: list[str] = []
    for c in tr.find_all(["th", "td"], recursive=False):
        cab += [_rotulo(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab if sum(1 for c in cab if c) >= 2 else []


def _linhas(tabela: Tag) -> list[Tag]:
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("table") is tabela and tr.find_parent("thead") is None
    ]


def _pares(tr: Tag) -> list[tuple[str, str]]:
    """Linha com pares "Rótulo:" / valor (``th``+``td`` ou ``td``+``td``)."""
    celulas = tr.find_all(["th", "td"], recursive=False)
    out = []
    for rot, val in zip(celulas[::2], celulas[1::2], strict=False):
        r = clean(rot.get_text(" "))
        if rot.name == "th" or r.endswith(":"):
            out.append((_rotulo(r), clean(val.get_text(" "))))
    return out


def eh_pagina_saldo(soup: BeautifulSoup) -> bool:
    titulos = [t.get_text(" ") for t in soup.select("h2, caption")]
    return any("saldo do cartao" in _norm(t) for t in titulos)


def parse_saldo(html: str) -> SaldoRestaurante:
    """'Saldo do Cartão do Restaurante' (SIPAC, ``saldo_cartao.jsf``).

    Lê pares "Rótulo: valor" (dados do cartão, saldo) e tabelas com cabeçalho (extrato),
    sem assumir a ordem das colunas. Página que não é a do saldo (ex.: tela de login do
    SIPAC) vira ``SigaaError``.
    """
    soup = soup_of(html)
    if not eh_pagina_saldo(soup):
        if soup.find("input", attrs={"type": "password"}) is not None:
            raise SigaaError(
                "O SIPAC pediu login em vez de abrir o saldo do cartão do restaurante; "
                "tente de novo mais tarde."
            )
        raise SigaaError("Página do saldo do cartão do restaurante não reconhecida (layout?).")
    res = SaldoRestaurante(mensagens=list(extract_messages(soup)))
    conteudo = soup.select_one("#conteudo") or soup
    for tabela in conteudo.select("table"):
        if tabela.find("table") is not None:
            continue  # só tabelas "folha"
        cab = _cabecalho(tabela)
        for tr in _linhas(tabela):
            tds = tr.find_all("td", recursive=False)
            if cab and tr.find("th", recursive=False) is not None and not tds:
                continue
            if len(tds) == 1 and not tr.find("th", recursive=False):
                t = clean(tds[0].get_text(" "))
                if t and t not in res.mensagens:
                    res.mensagens.append(t)
                continue
            if cab:
                linha = {
                    r: v
                    for r, td in zip(cab, tds, strict=False)
                    if r and (v := clean(td.get_text(" "))) and not _PESSOAIS.match(_norm(r))
                }
                if linha:
                    res.extrato.append(linha)
                continue
            for r, v in _pares(tr):
                if r and v and not _PESSOAIS.match(_norm(r)):
                    res.cartao.setdefault(r, v)
    for p in conteudo.select("p"):
        t = clean(p.get_text(" "))
        if t.startswith("*"):
            res.notas.append(t.lstrip("* ").strip())
    _preencher_saldo(res, clean(conteudo.get_text(" ")))
    res.total_operacoes = len(res.extrato)
    if any(_SEM_CARTAO.search(m) for m in res.mensagens):
        res.tem_cartao = False
    elif res.saldo is not None or res.cartao or res.extrato:
        res.tem_cartao = True
    return res


def _preencher_saldo(res: SaldoRestaurante, texto: str) -> None:
    for rotulo, valor in res.cartao.items():
        if "saldo" in _norm(rotulo):
            res.saldo = valor
            break
    else:
        if m := _SALDO_TEXTO.search(texto):
            res.saldo = clean(m.group(1))
    if res.saldo is not None:
        res.saldo_valor = valor_monetario(res.saldo)


# --------------------------------------------------------------------------- navegação


async def html_saldo(client: SigaaClient) -> str:
    """GET do link do portal; o httpx segue os redirecionamentos até o SIPAC."""
    async with client.navegar() as nav:
        return (await nav.get(URL_SALDO)).text


def resumo_saldo(s: SaldoRestaurante, limite: int) -> dict[str, Any]:
    out: dict[str, Any] = {
        "tem_cartao": s.tem_cartao,
        "saldo": s.saldo,
        "saldo_valor": s.saldo_valor,
        "cartao": s.cartao,
        "total_operacoes": s.total_operacoes,
        "extrato": s.extrato[:limite] if limite > 0 else [],
        "mensagens": s.mensagens,
        "notas": s.notas,
    }
    if s.tem_cartao is False:
        out["observacao"] = "O estudante não tem cartão do restaurante cadastrado no SIPAC."
    elif s.total_operacoes > len(out["extrato"]):
        out["observacao"] = (
            f"Extrato cortado em {limite} de {s.total_operacoes} operações (na ordem do SIPAC)."
        )
    return out


# --------------------------------------------------------------------------- ferramenta


@ferramenta(SOMENTE_LEITURA)
async def saldo_restaurante(limite: int = 20, atualizar: bool = False) -> Any:
    """Saldo e extrato do cartão do Restaurante Universitário (Outros > Saldo do Cartão do
    Restaurante, página do SIPAC acessada pela sessão do SIGAA).

    Retorna ``tem_cartao``, ``saldo`` (texto exibido) e ``saldo_valor`` (número),
    ``cartao`` (dados do cartão exibidos), ``extrato`` (operações: refeições, compras e
    compensações de créditos por GRU ou presenciais, transferências; colunas como no SIPAC),
    ``total_operacoes``, ``mensagens`` (ex.: "Você não possui um cartão do restaurante.") e
    ``notas`` do SIPAC. Só consulta: não compra créditos.

    Args:
        limite: máximo de operações do extrato devolvidas (0 = nenhuma).
        atualizar: ignora o cache e busca de novo no SIPAC.
    """

    async def f():
        return parse_saldo(await html_saldo(get_client()))

    return resumo_saldo(await cached("restaurante:saldo", f, atualizar), limite)
