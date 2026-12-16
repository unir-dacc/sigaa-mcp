"""Utilitários compartilhados pelas consultas simples do portal do discente
(``diploma``, ``mobilidade``, ``buscas_institucionais`` e ``links_externos``).

Não registra ferramentas (módulos que começam com ``_`` não são carregados por
``features.carregar()``). Candidatos ao núcleo: ``mensagens`` (o alerta "Ops!" real do
portal beta), ``erro_interno``, ``eh_portal``, ``linhas_tabela`` e ``link_na_secao``.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, extract_messages, soup_of

#: Avisos do sistema que aparecem em toda página (mesmo critério de ``parsers``).
GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
#: Colunas com dados pessoais (do estudante ou de terceiros) que nunca são devolvidas.
COLUNAS_PESSOAIS = re.compile(
    r"^(matr[ií]cula|discente|aluno|nome|cpf|e-?mail|siape|rg|telefone|celular)\b",
    re.IGNORECASE,
)
#: Itens do menu que só existem no próprio portal (a resposta "voltou ao portal").
_MARCAS_PORTAL = ("Consultar Minhas Notas", "Alunos Aptos a Colar Grau", "Calendário Acadêmico")


def norm(texto: str | None) -> str:
    """Minúsculas, sem acentos e com espaços simples (para comparar rótulos e nomes)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def valor(texto: str | None) -> str | None:
    """Texto limpo; vazio, "-" ou "--" viram ``None``."""
    t = clean(texto)
    return None if t in {"", "-", "--", "---"} else t


def _soup(html: str | BeautifulSoup) -> BeautifulSoup:
    return soup_of(html) if isinstance(html, str) else html


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive o alerta "Ops!" real do portal beta.

    ``parsers.extract_messages`` (v4.19.16) não lê o ``<ul>`` sem classe dentro de
    ``#painel-mensagens div.alert-danger`` (ex.: "Ops! Não está no período de divulgação da
    lista de concluintes..."); aqui esses itens entram, sem os avisos globais. Também lê a
    página de erro interno ("Comportamento Inesperado!").
    """
    soup = _soup(html)
    out = [m for m in extract_messages(soup) if m != "Ops!"]
    for li in soup.select("#painel-mensagens li"):
        t = clean(li.get_text(" "))
        if t and t not in out and not GLOBAL_RE.search(t):
            out.append(t)
    if (erro := erro_interno(soup)) and erro not in out:
        out.append(erro)
    return out


def erro_interno(html: str | BeautifulSoup) -> str | None:
    """Página de erro do SIGAA (``#painel-erro`` "Comportamento Inesperado!")."""
    soup = _soup(html)
    painel = soup.select_one("#painel-erro, #mensagem-erro")
    if painel is None:
        return None
    titulo = painel.find(["h3", "h2", "h1"])
    t = clean(titulo.get_text(" ")) if titulo else "Comportamento Inesperado!"
    return (
        f"O SIGAA apresentou um erro interno ({t}) ao abrir esta página; o problema é do "
        "próprio SIGAA. Tente mais tarde ou avise a DTI/UNIR."
    )


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal? (sem dados, o SIGAA volta para ele com "Ops!")."""
    soup = _soup(html)
    return any(jsf.find_link(soup, m) is not None for m in _MARCAS_PORTAL)


def titulo_pagina(html: str | BeautifulSoup) -> str | None:
    """Título do breadcrumb ("Portal do Discente > <título>") de páginas internas."""
    h2 = _soup(html).find("h2")
    if h2 is None:
        return None
    t = clean(h2.get_text(" "))
    return valor(t.split(">")[-1]) if ">" in t else valor(t)


def link_na_secao(html: str | BeautifulSoup, secao: str, texto: str) -> Tag | None:
    """Link ``jsfcljs`` ``texto`` dentro do submenu ``secao`` do menu do portal (há textos
    repetidos entre seções)."""
    soup = _soup(html)
    alvo_secao, alvo = norm(secao), norm(texto)
    for li in soup.find_all("li"):
        rotulo = li.find(["span", "a"], recursive=False)
        if rotulo is None or norm(rotulo.get_text(" ")) != alvo_secao:
            continue
        for a in li.find_all("a"):
            if norm(a.get_text(" ")) == alvo and "jsfcljs" in (a.get("onclick") or ""):
                return a
    return None


async def abrir_menu(
    nav: Navegador,
    texto: str,
    secao: str | None = None,
    portal: httpx.Response | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    """Abre um item do menu do portal (pelo texto; ``secao`` desambigua textos repetidos)."""
    portal = portal or await nav.portal()
    link = (
        link_na_secao(portal.text, secao, texto)
        if secao
        else jsf.find_link(soup_of(portal.text), texto)
    )
    if link is None:
        onde = f"{secao} > {texto}" if secao else texto
        raise SigaaError(f"Link '{onde}' não encontrado no menu do portal (o SIGAA mudou?).")
    return await nav.clicar_link(portal, link, timeout=timeout)


def cabecalho(tabela: Tag) -> list[str]:
    """Rótulos das colunas (texto original), expandindo ``colspan``; usa a última linha do
    ``thead`` (ou a primeira linha com ``th``)."""
    linhas = tabela.select("thead tr")
    tr = (
        linhas[-1]
        if linhas
        else next((t for t in tabela.find_all("tr") if t.find("th", recursive=False)), None)
    )
    cab: list[str] = []
    if tr is None:
        return cab
    for c in tr.find_all(["th", "td"], recursive=False):
        cab += [clean(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


def linhas_corpo(tabela: Tag) -> list[Tag]:
    """``<tr>`` da própria tabela (sem ``thead``/``tfoot`` nem tabelas aninhadas)."""
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("table") is tabela
        and tr.find_parent("thead") is None
        and tr.find_parent("tfoot") is None
    ]


def linhas_tabela(
    tabela: Tag, excluir: re.Pattern[str] = COLUNAS_PESSOAIS
) -> tuple[list[dict[str, str]], list[str]]:
    """Linhas de uma ``table.listagem`` como ``{rótulo: texto}`` (cabeçalho lido
    dinamicamente) e as mensagens de "lista vazia" (linha única com ``colspan``).

    Colunas cujo rótulo casa com ``excluir`` (dados pessoais) e colunas sem rótulo (ícones)
    ficam de fora.
    """
    cab = cabecalho(tabela)
    linhas: list[dict[str, str]] = []
    msgs: list[str] = []
    for tr in linhas_corpo(tabela):
        celulas = tr.find_all(["td", "th"], recursive=False)
        if not celulas or all(c.name == "th" for c in celulas) and tr.find("td") is None:
            t = clean(celulas[0].get_text(" ")) if len(celulas) == 1 else ""
            if t and int(celulas[0].get("colspan") or 1) > 1 and t not in cab:
                msgs.append(t)
            continue
        if len(celulas) == 1:
            t = clean(celulas[0].get_text(" "))
            if t and (int(celulas[0].get("colspan") or 1) > 1 or not cab):
                msgs.append(t)
            continue
        linha: dict[str, str] = {}
        for rotulo, td in zip(cab, celulas, strict=False):
            v = valor(td.get_text(" "))
            if not rotulo or v is None or excluir.match(norm(rotulo)):
                continue
            linha.setdefault(rotulo, v)
        if linha:
            linhas.append(linha)
    return linhas, msgs


def pares_visualizacao(html: str | BeautifulSoup) -> dict[str, str]:
    """Pares ``th``/``td`` de ``table.visualizacao`` (rótulo sem ":"), sem dados pessoais."""
    out: dict[str, str] = {}
    for tabela in _soup(html).select("table.visualizacao"):
        for tr in tabela.find_all("tr"):
            th, td = tr.find("th"), tr.find("td")
            if th is None or td is None:
                continue
            rotulo = clean(th.get_text(" ")).rstrip(":").strip()
            v = valor(td.get_text(" "))
            if rotulo and v and not COLUNAS_PESSOAIS.match(norm(rotulo)):
                out.setdefault(rotulo, v)
    return out


def campos_form(form: Tag) -> dict[str, str]:
    """Campos que o navegador enviaria (checkbox marcado sem ``value`` vai como "on")."""
    data = jsf.form_fields(form)
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name") in data and not cb.has_attr("value"):
            data[cb["name"]] = "on"
    return data


def form_da_pagina(pagina: httpx.Response, form_id: str, descricao: str) -> Tag:
    soup = soup_of(pagina.text)
    try:
        return jsf.find_form(soup, form_id)
    except jsf.JsfError as e:
        msgs = mensagens(soup)
        raise SigaaError(
            f"Formulário de {descricao} não encontrado"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        ) from e


def submissao(pagina: httpx.Response, form: Tag, data: dict[str, str]) -> jsf.FormSubmission:
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=data)


def botao(form: Tag, texto: str) -> tuple[str, str]:
    """``(name, value)`` do botão ``submit`` com o texto ``texto``."""
    for b in form.find_all("input", attrs={"type": "submit"}):
        if norm(b.get("value")) == norm(texto) and b.get("name"):
            return b["name"], b.get("value", texto)
    raise SigaaError(f"Botão '{texto}' do formulário não encontrado (o SIGAA mudou?).")


def opcoes(select: Tag) -> list[tuple[str, str]]:
    """``(valor, texto)`` das opções reais do ``select`` (sem "-- SELECIONE --")."""
    out = []
    for o in select.find_all("option"):
        v, t = o.get("value") or "", clean(o.get_text(" "))
        if v in {"", "0", "-1"} or t.startswith("-"):
            continue
        out.append((v, t))
    return out


def opcao(select: Tag, texto: str, descricao: str) -> tuple[str, str]:
    """Opção do ``select`` cujo texto casa com ``texto`` (sem acento/maiúsculas): igual >
    começa com > palavra inteira > contém. Ambíguo ou inexistente -> ``SigaaError``."""
    alvo = norm(texto)
    todas = opcoes(select)
    for criterio in (
        lambda t: t == alvo,
        lambda t: t.startswith(alvo),
        lambda t: re.search(rf"\b{re.escape(alvo)}\b", t) is not None,
        lambda t: alvo in t,
    ):
        achadas = [o for o in todas if criterio(norm(o[1]))]
        if len(achadas) == 1:
            return achadas[0]
        if len(achadas) > 1:
            nomes = "; ".join(o[1] for o in achadas[:10])
            mais = f" (e mais {len(achadas) - 10})" if len(achadas) > 10 else ""
            raise SigaaError(f"'{texto}' corresponde a vários {descricao}: {nomes}{mais}.")
    disponiveis = "; ".join(o[1] for o in todas[:15]) or "nenhuma"
    raise SigaaError(f"{descricao.capitalize()} '{texto}' não encontrado. Opções: {disponiveis}.")
