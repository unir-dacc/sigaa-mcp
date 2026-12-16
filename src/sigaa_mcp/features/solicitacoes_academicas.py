"""Andamento das solicitações acadêmicas do estudante (somente consulta).

Origem: menu *Ensino* do portal do discente (mapeamento em
``docs/features/solicitacoes_academicas.md``):

* Trancamento Parcial de Matrícula > "Exibir Andamento do Trancamento Parcial" e
  "Exibir Andamento do Trancamento em Período Suplementar";
* Trancamento Geral > "Exibir Solicitações de Trancamento Geral";
* Reposição de Avaliação > "Exibir Solicitações";
* Solicitar Turmas Específicas / Solicitações de Turma de Férias > "Visualizar Solicitações
  Enviadas" (o mesmo texto nos dois submenus: o link é escolhido pela seção).

Somente leitura: só cliques nos itens de consulta (nunca "Solicitar", "Trancar",
"Iniciar" ou "Cancelar"). Nome e matrícula do estudante exibidos nessas páginas não são
devolvidos.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of


@dataclass(frozen=True)
class TipoSolicitacao:
    chave: str
    descricao: str
    secao: str  # item do menu Ensino que agrupa o link
    link: str


TIPOS: tuple[TipoSolicitacao, ...] = (
    TipoSolicitacao(
        "trancamento_parcial",
        "Trancamento parcial de matrícula",
        "Trancamento Parcial de Matrícula",
        "Exibir Andamento do Trancamento Parcial",
    ),
    TipoSolicitacao(
        "trancamento_periodo_suplementar",
        "Trancamento em período suplementar",
        "Trancamento Parcial de Matrícula",
        "Exibir Andamento do Trancamento em Período Suplementar",
    ),
    TipoSolicitacao(
        "trancamento_geral",
        "Trancamento geral (do curso)",
        "Trancamento Geral",
        "Exibir Solicitações de Trancamento Geral",
    ),
    TipoSolicitacao(
        "reposicao_avaliacao",
        "Reposição de avaliação",
        "Reposição de Avaliação",
        "Exibir Solicitações",
    ),
    TipoSolicitacao(
        "turma_especifica",
        "Turma específica",
        "Solicitar Turmas Específicas",
        "Visualizar Solicitações Enviadas",
    ),
    TipoSolicitacao(
        "turma_ferias",
        "Turma de férias",
        "Solicitações de Turma de Férias",
        "Visualizar Solicitações Enviadas",
    ),
)
POR_CHAVE = {t.chave: t for t in TIPOS}

#: Colunas com dados pessoais do próprio estudante (não devolvidas).
_COLUNAS_PESSOAIS = re.compile(r"^(discente|aluno|nome|matricula|cpf|e-?mail)\b")
#: Links/ícones de ação que nunca são clicados aqui (só consulta).
_ACOES = re.compile(r"solicitar|trancar|iniciar|cancelar|remover|excluir", re.IGNORECASE)
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)


@dataclass
class Solicitacao:
    """Uma linha de uma lista de solicitações. ``campos`` tem todas as colunas (rótulo do
    SIGAA -> texto); ``data``, ``situacao`` e ``parecer`` são atalhos quando existem."""

    data: str | None = None
    situacao: str | None = None
    parecer: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class GrupoSolicitacoes:
    tipo: str
    descricao: str
    solicitacoes: list[Solicitacao] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)
    erro: str | None = None


# --------------------------------------------------------------------------- parsers


def _norm(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive a lista sem classe dos alertas do portal beta ("Ops!
    Você não realizou nenhuma solicitação...") e o aviso em itálico de lista vazia."""
    soup = soup_of(html) if isinstance(html, str) else html
    out = list(extract_messages(soup))
    for li in soup.select("#painel-mensagens li"):
        t = clean(li.get_text(" "))
        if t and t not in out and not _GLOBAL_RE.search(t):
            out.append(t)
    for div in soup.find_all("div", style=re.compile(r"italic")):
        t = clean(div.get_text(" "))
        if t and t not in out and re.search(r"\bn[ãa]o\b|nenhum", t, re.IGNORECASE):
            out.append(t)
    return out


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal (o SIGAA volta para ele quando não há dados)?"""
    soup = soup_of(html) if isinstance(html, str) else html
    return any(jsf.find_link(soup, t.link) is not None for t in TIPOS[:3])


def _cabecalho(tabela: Tag) -> list[str]:
    tr = tabela.select_one("thead tr") or tabela.find("tr")
    cab: list[str] = []
    for c in tr.find_all(["th", "td"], recursive=False) if tr is not None else []:
        cab += [clean(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


def _atalhos(s: Solicitacao) -> None:
    for rotulo, valor in s.campos.items():
        r = _norm(rotulo)
        if s.data is None and r.startswith("data"):
            s.data = valor
        elif s.situacao is None and r.startswith(("situa", "status")):
            s.situacao = valor
        elif s.parecer is None and re.match(r"parecer|justificativa|observa|motivo|resposta", r):
            s.parecer = valor


def parse_solicitacoes(html: str) -> tuple[list[Solicitacao], list[str]]:
    """Linhas das ``table.listagem`` da página (cabeçalho lido dinamicamente) e mensagens.

    Linha única com ``colspan`` ("Nenhum Solicitação Cadastrada.") vira mensagem; colunas
    pessoais (Discente, Matrícula...) e de ícones ficam de fora.
    """
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    out: list[Solicitacao] = []
    for tabela in soup.select("table.listagem"):
        cab = _cabecalho(tabela)
        for tr in tabela.find_all("tr"):
            if tr.find_parent("thead") is not None or tr.find_parent("table") is not tabela:
                continue
            tds = tr.find_all("td", recursive=False)
            if not tds:
                continue
            if len(tds) == 1:
                t = clean(tds[0].get_text(" "))
                if t and t not in msgs and int(tds[0].get("colspan") or 1) > 1:
                    msgs.append(t)
                continue
            s = Solicitacao()
            for rotulo, td in zip(cab, tds, strict=False):
                valor = clean(td.get_text(" "))
                if not rotulo or not valor or _COLUNAS_PESSOAIS.match(_norm(rotulo)):
                    continue
                s.campos.setdefault(rotulo, valor)
            if s.campos:
                _atalhos(s)
                out.append(s)
    return out, msgs


# --------------------------------------------------------------------------- navegação


def link_na_secao(html: str, secao: str, texto: str) -> Tag | None:
    """Link ``jsfcljs`` ``texto`` dentro do submenu ``secao`` do menu do portal (há textos
    repetidos, como "Visualizar Solicitações Enviadas")."""
    soup = soup_of(html)
    alvo_secao, alvo = _norm(secao), _norm(texto)
    for li in soup.find_all("li"):
        rotulo = li.find(["span", "a"], recursive=False)
        if rotulo is None or _norm(rotulo.get_text(" ")) != alvo_secao:
            continue
        for a in li.find_all("a"):
            if _norm(a.get_text(" ")) == alvo and "jsfcljs" in (a.get("onclick") or ""):
                return a
    return None


async def _abrir(nav: Navegador, portal: httpx.Response, tipo: TipoSolicitacao) -> httpx.Response:
    if _ACOES.search(tipo.link):  # defesa extra: este módulo só consulta
        raise SigaaError(f"Link de ação recusado: {tipo.link}")
    link = link_na_secao(portal.text, tipo.secao, tipo.link)
    if link is None:
        raise SigaaError(f"Link '{tipo.secao} > {tipo.link}' não encontrado no portal.")
    return await nav.clicar_link(portal, link)


async def buscar_andamento(
    client: SigaaClient, tipos: list[str] | None = None
) -> list[GrupoSolicitacoes]:
    escolhidos = list(TIPOS)
    if tipos:
        invalidos = [t for t in tipos if t not in POR_CHAVE]
        if invalidos:
            raise SigaaError(
                f"Tipo(s) desconhecido(s): {', '.join(invalidos)}. Use: {', '.join(POR_CHAVE)}."
            )
        escolhidos = [POR_CHAVE[t] for t in tipos]
    grupos: list[GrupoSolicitacoes] = []
    async with client.navegar() as nav:
        portal: httpx.Response | None = None
        for tipo in escolhidos:
            grupo = GrupoSolicitacoes(tipo=tipo.chave, descricao=tipo.descricao)
            grupos.append(grupo)
            if portal is None:
                portal = await nav.portal()
            try:
                resp = await _abrir(nav, portal, tipo)
                grupo.solicitacoes, grupo.mensagens = parse_solicitacoes(resp.text)
                if not grupo.solicitacoes and not grupo.mensagens:
                    raise SigaaError(
                        f"Página '{tipo.link}' sem lista nem mensagem reconhecível "
                        "(o layout do SIGAA mudou?)."
                    )
            except SigaaError as e:
                grupo.erro = str(e)
                portal = None
                continue
            # Sem dados, o SIGAA volta ao portal: a resposta serve para o próximo clique.
            portal = resp if eh_portal(resp.text) else None
    return grupos


def resumo_andamento(grupos: list[GrupoSolicitacoes]) -> dict[str, Any]:
    total = sum(len(g.solicitacoes) for g in grupos)
    return {
        "total": total,
        "grupos": [
            {k: v for k, v in to_dict(g).items() if not (k == "erro" and v is None)} for g in grupos
        ],
        "observacao": (
            "Nenhuma solicitação encontrada; as mensagens do SIGAA explicam cada caso."
            if total == 0
            else "Solicitações agrupadas por tipo; 'campos' traz todas as colunas do SIGAA."
        ),
    }


# --------------------------------------------------------------------------- ferramenta


@ferramenta(SOMENTE_LEITURA)
async def andamento_solicitacoes(tipos: list[str] | None = None, atualizar: bool = False) -> Any:
    """Andamento das solicitações acadêmicas do estudante, agrupadas por tipo (consulta).

    Fonte: menu Ensino do SIGAA (Exibir Andamento do Trancamento Parcial e em Período
    Suplementar, Exibir Solicitações de Trancamento Geral, Reposição de Avaliação > Exibir
    Solicitações e Visualizar Solicitações Enviadas de Turma Específica e de Férias).
    Retorna ``total`` e ``grupos``: para cada tipo, ``solicitacoes`` (``data``,
    ``situacao``, ``parecer`` e todas as colunas em ``campos``) e ``mensagens`` do SIGAA
    (ex.: "Você não realizou nenhuma solicitação de trancamento."). Lista vazia = nenhuma
    solicitação. Não solicita nem cancela nada. Até 12 requisições (todos os tipos).

    Args:
        tipos: limita a consulta a estes tipos: trancamento_parcial,
            trancamento_periodo_suplementar, trancamento_geral, reposicao_avaliacao,
            turma_especifica, turma_ferias. Padrão: todos.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return resumo_andamento(await buscar_andamento(get_client(), tipos))

    chave = "solicitacoes:" + ",".join(sorted(tipos or []))
    return await cached(chave, f, atualizar)
