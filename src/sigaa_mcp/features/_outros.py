"""Utilitários compartilhados pelas features do menu *Outros* do portal do discente
(``atendimento_coordenacao``, ``ouvidoria``, ``comunidades`` e ``dossie``).

Módulo privado (começa com ``_``: não é carregado como feature). Tudo aqui é puro (sem I/O):
mensagens do portal beta, leitura de ``table.listagem`` com cabeçalho dinâmico, pares
rótulo/valor de páginas de detalhe, escolha de um item por nome e filtros de privacidade.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, clean_multiline, extract_messages, soup_of

_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
#: "Matricula: 2023..." que o SIGAA põe em algumas mensagens "Ops!" (dado pessoal).
_MATRICULA_RE = re.compile(r"\s*\bMatr[íi]cula\s*:?\s*\d{6,}\.?", re.IGNORECASE)
_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@([\w-]+\.)+[\w-]+\b")
_TELEFONE_RE = re.compile(r"(?<!\d)(?:\(?\d{2}\)?\s?)?9?\d{4}[-\s]\d{4}(?!\d)")
#: Rótulos de campos com dados pessoais (do estudante ou de terceiros): nunca devolvidos.
ROTULO_PESSOAL = re.compile(
    r"^(?:(?:discente|aluno|estudante|interessado|manifestante|requerente|matricula|cpf|rg|"
    r"identidade|e-?mail|telefone|celular|fone|endereco|cep|data de nascimento|criad[oa] por|"
    r"criador|autor)\b|nome(?: completo| do (?:discente|aluno|usuario|interessado))?\s*$)"
)


def norm(texto: str | None) -> str:
    """Texto sem acentos, espaços repetidos e caixa (para comparar rótulos e nomes)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def anonimizar(texto: str) -> str:
    """Remove matrícula, CPF, telefones e e-mails não institucionais de um texto livre."""
    texto = _MATRICULA_RE.sub("", texto)
    texto = _CPF_RE.sub("[CPF omitido]", texto)
    texto = _EMAIL_RE.sub(
        lambda m: m.group(0) if m.group(0).casefold().endswith("unir.br") else "[e-mail omitido]",
        texto,
    )
    return _TELEFONE_RE.sub("[telefone omitido]", texto).strip()


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens da página: ``extract_messages`` + os itens dos alertas "Ops!" do portal beta
    (``#painel-mensagens div.alert-danger ul > li``, que ficam de fora de ``extract_messages``).
    Sem avisos globais e sem a matrícula do estudante (que o SIGAA põe em algumas)."""
    soup = soup_of(html) if isinstance(html, str) else html
    out = [anonimizar(m) for m in extract_messages(soup)]
    for node in soup.select("#painel-mensagens div.alert li"):
        alerta = node.find_parent("div", class_="alert")
        if alerta is not None and "alert-warning" in (alerta.get("class") or []):
            continue
        t = anonimizar(clean(node.get_text(" ")))
        if not t or _GLOBAL_RE.search(t) or any(t in m for m in out):
            continue
        out.append(t)
    return [m for m in out if m and m.casefold() not in {"ops!", "ops"}]


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal beta (o SIGAA volta a ele quando não há dados)?"""
    soup = soup_of(html) if isinstance(html, str) else html
    return soup.select_one("#main-menu") is not None


def linha_cabecalho(tabela: Tag) -> Tag | None:
    """``thead tr`` ou, sem ``thead``, a 1ª linha com ``th``."""
    return tabela.select_one("thead tr") or next(
        (tr for tr in tabela.find_all("tr") if tr.find("th", recursive=False)), None
    )


def cabecalho(tabela: Tag) -> list[str]:
    """Rótulos das colunas (``thead`` ou 1ª linha com ``th``; ``colspan`` expandido)."""
    tr = linha_cabecalho(tabela)
    cab: list[str] = []
    for c in tr.find_all(["th", "td"], recursive=False) if tr is not None else []:
        cab += [clean(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


@dataclass
class Linha:
    """Uma linha de dados de ``table.listagem``: ``campos`` (rótulo -> texto, só colunas
    com rótulo e valor, sem colunas pessoais), ``grupo`` (linha de agrupamento anterior,
    ex.: "Dossiê Eletrônico") e o ``tr`` original (para achar os ícones de ação)."""

    campos: dict[str, str]
    tr: Tag
    grupo: str | None = None
    celulas: list[str] = field(default_factory=list)


def _eh_grupo(tr: Tag, td: Tag) -> bool:
    """Linha de agrupamento (``td.subFormulario`` ou texto em negrito), não mensagem."""
    if "vazio" in (tr.get("class") or []):
        return False
    return (
        "subFormulario" in (td.get("class") or [])
        or "bold" in (td.get("style") or "")
        or td.find(["b", "strong"]) is not None
    )


def linhas_listagem(
    soup: BeautifulSoup | Tag, filtrar: re.Pattern[str] = ROTULO_PESSOAL
) -> tuple[list[Linha], list[str]]:
    """Linhas de todas as ``table.listagem`` (exceto tabelas aninhadas) e as mensagens de
    linhas vazias (``tr.vazio`` ou célula única com ``colspan``, como "Nenhum item...")."""
    linhas: list[Linha] = []
    msgs: list[str] = []
    for tabela in soup.select("table.listagem"):
        if tabela.find_parent("table", class_="listagem") is not None:
            continue
        cab = cabecalho(tabela)
        tr_cab = linha_cabecalho(tabela)
        grupo: str | None = None
        for tr in tabela.find_all("tr"):
            if tr.find_parent("table") is not tabela or tr.find_parent("thead") is not None:
                continue
            tds = tr.find_all("td", recursive=False)
            if not tds or tr is tr_cab:
                continue
            if len(tds) == 1 and (len(cab) > 1 or "vazio" in (tr.get("class") or [])):
                t = clean(tds[0].get_text(" "))
                if _eh_grupo(tr, tds[0]):
                    grupo = t or grupo
                elif t and t not in msgs:
                    msgs.append(anonimizar(t))
                continue
            celulas = [clean(td.get_text(" ")) for td in tds]
            campos: dict[str, str] = {}
            for rotulo, valor in zip(cab, celulas, strict=False):
                if rotulo and valor and not filtrar.match(norm(rotulo)):
                    campos.setdefault(rotulo, anonimizar(valor))
            if campos:
                linhas.append(Linha(campos=campos, tr=tr, grupo=grupo, celulas=celulas))
    return linhas, msgs


def atalho(campos: dict[str, str], *padroes: str) -> str | None:
    """Valor do 1º campo cujo rótulo (normalizado) casa com algum dos padrões (regex)."""
    for p in padroes:
        rx = re.compile(p)
        for rotulo, valor in campos.items():
            if rx.search(norm(rotulo)):
                return valor
    return None


def pares_rotulo_valor(
    soup: BeautifulSoup | Tag, filtrar: re.Pattern[str] = ROTULO_PESSOAL
) -> dict[str, str]:
    """Pares rótulo/valor de páginas de detalhe: ``tr`` com ``th`` + ``td`` (ou ``td.label``
    / ``td`` terminado em ":" + ``td``) e ``dl > dt + dd``. Rótulos pessoais ficam de fora."""
    out: dict[str, str] = {}

    def add(rotulo: str, valor: str) -> None:
        rotulo = clean(rotulo).rstrip(":").strip()
        if rotulo and valor and not filtrar.match(norm(rotulo)):
            out.setdefault(rotulo, anonimizar(valor))

    for tr in soup.find_all("tr"):
        if tr.find("tr") is not None or tr.find_parent("table", class_="listagem") is not None:
            continue
        celulas = tr.find_all(["th", "td"], recursive=False)
        i = 0
        while i < len(celulas) - 1:
            a, b = celulas[i], celulas[i + 1]
            rot = clean(a.get_text(" "))
            eh_rotulo = (
                a.name == "th" or "label" in (a.get("class") or []) or rot.endswith(":")
            ) and b.name == "td"
            if eh_rotulo:
                add(rot, clean_multiline(b))
                i += 2
            else:
                i += 1
    for dt in soup.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd is not None:
            add(dt.get_text(" "), clean_multiline(dd))
    return out


def escolher[T](
    itens: Sequence[T],
    alvo: str,
    nome: Callable[[T], str],
    o_que: str = "item",
    outros: Callable[[T], list[str]] | None = None,
) -> T:
    """Item pelo nome exato, pela posição na lista ("1" = primeiro) ou por um trecho único
    do nome (sem acentos/caixa), nessa ordem. ``outros`` dá textos extras do item (ex.:
    assunto) aceitos também como nome ou trecho. Lança ``SigaaError`` com as opções se não
    achar ou se o trecho for ambíguo."""
    alvo_n = norm(alvo)
    if not alvo_n:
        raise SigaaError(f"Informe {o_que} (nome, trecho do nome ou posição na lista).")

    def textos(i: T) -> list[str]:
        return [norm(t) for t in [nome(i), *(outros(i) if outros else [])] if t]

    exatos = [i for i in itens if alvo_n in textos(i)]
    if exatos:
        return exatos[0]
    if alvo_n.isdigit() and 1 <= int(alvo_n) <= len(itens):
        return itens[int(alvo_n) - 1]
    parciais = [i for i in itens if any(alvo_n in t for t in textos(i))]
    if len(parciais) == 1:
        return parciais[0]
    if len(parciais) > 1:
        raise SigaaError(
            f"'{alvo}' é ambíguo; corresponde a: "
            + "; ".join(dict.fromkeys(nome(i) for i in parciais))
            + ". Use o nome completo."
        )
    opcoes = "; ".join(dict.fromkeys(nome(i) for i in itens)) or "nenhuma"
    raise SigaaError(f"Nada corresponde a '{alvo}' ({o_que}). Opções: {opcoes}")


def texto_titulo(soup: BeautifulSoup) -> str:
    """Último trecho do ``h2`` (breadcrumb "Portal do Discente > ...")."""
    h2 = soup.find("h2")
    return clean(h2.get_text(" ")).split(">")[-1].strip() if h2 is not None else ""


#: Ícones/links de ação que estas features nunca acionam (só consulta).
ACAO_PROIBIDA = re.compile(
    r"responder|enviar|cadastrar|remover|excluir|cancelar|inativar|alterar|participar|"
    r"solicitar|editar|apagar|desativar|sair",
    re.IGNORECASE,
)
_VISUALIZAR = re.compile(r"visualizar|abrir|\bver\b|detalh|exibir|ler\b", re.IGNORECASE)
_SRC_PROIBIDO = re.compile(r"email_go|delete|remov|cross|alterar|edit", re.IGNORECASE)


def _rotulo_acao(el: Tag) -> tuple[str, str]:
    img = el if el.name == "input" else el.find("img")
    src = (img.get("src") or "") if img is not None else ""
    rot = (
        jsf.titulo_link(el)
        if el.name == "a"
        else (el.get("title") or el.get("alt") or el.get("value") or "")
    )
    return clean(rot or el.get_text(" ")), src


async def abrir_visualizar(nav: Navegador, pagina: httpx.Response, tr: Tag) -> httpx.Response:
    """Aciona o ícone "Visualizar/Abrir" de uma linha (link ``jsfcljs`` ou botão-imagem do
    formulário). Recusa ações de escrita (``ACAO_PROIBIDA``) e falha se não houver ícone."""
    for el in tr.find_all(["a", "input"]):
        if el.name == "input" and (el.get("type") or "").lower() != "image":
            continue
        rot, src = _rotulo_acao(el)
        if ACAO_PROIBIDA.search(rot) or _SRC_PROIBIDO.search(src):
            continue
        if not (_VISUALIZAR.search(rot) or re.search(r"view|zoom|lupa", src, re.IGNORECASE)):
            continue
        if el.name == "a":
            if "jsfcljs" in (el.get("onclick") or ""):
                return await nav.clicar_link(pagina, el)
            href = el.get("href") or ""
            if href and not href.startswith(("#", "javascript")):
                return await nav.get(href)
            continue
        form = el.find_parent("form")
        if form is None or not el.get("name"):
            continue
        dados = jsf.form_fields(form)
        dados[f"{el['name']}.x"] = "1"
        dados[f"{el['name']}.y"] = "1"
        url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
        return await nav.enviar(jsf.FormSubmission(url=url, data=dados))
    raise SigaaError("Ícone de visualização não encontrado na linha (o layout do SIGAA mudou?).")
