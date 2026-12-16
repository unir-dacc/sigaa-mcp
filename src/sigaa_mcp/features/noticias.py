"""Notícias da turma virtual (menu Turma > Notícias).

Páginas (mapeamento em ``docs/features/noticias.md``):

* lista ``/sigaa/ava/NoticiaTurma/listar.jsf``: ``fieldset`` com ``legend`` "Notícias" e
  ``table.listing`` (Título | Data | ícone "Visualizar"), ou ``p.empty-listing``
  ("Nenhum item foi encontrado") quando não há notícias;
* detalhe ``/sigaa/ava/NoticiaTurma/mostrar.jsf``: ``legend`` "Visualização de Notícia",
  ``ul.form li`` com ``label`` "Título:"/"Data:" + ``span`` e o texto em
  ``td.conteudoNoticia``.

A lista só traz título e data; o texto completo exige abrir cada notícia (um POST por
notícia), por isso há um limite de notícias abertas por consulta.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, get_client, mcp
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.jsf import parse_jsfcljs
from sigaa_mcp.models import Link, to_dict
from sigaa_mcp.parsers import (
    clean,
    clean_multiline,
    extract_messages,
    parse_turmas_portal,
    soup_of,
)

#: Máximo de notícias abertas (texto completo) por turma em ``listar_noticias``.
LIMITE_POR_TURMA = 15
#: Em ``noticias_recentes``: notícias abertas por turma e total devolvido.
LIMITE_RECENTES_POR_TURMA = 5
LIMITE_RECENTES = 15

_DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{2}):(\d{2}))?")


# --------------------------------------------------------------------------- modelos


@dataclass
class ItemNoticia:
    """Linha da lista de notícias (antes de abrir o detalhe)."""

    titulo: str
    data: str | None = None
    link: Tag | None = field(default=None, repr=False, compare=False)


@dataclass
class ListaNoticias:
    itens: list[ItemNoticia] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class DetalheNoticia:
    titulo: str
    data: str | None = None
    texto: str = ""
    anexo: Link | None = None


@dataclass
class Noticia:
    turma: str
    titulo: str
    data: str | None = None
    texto: str | None = None
    anexo: Link | None = None
    disciplina: str | None = None


# --------------------------------------------------------------------------- parsers (puros)


def _legenda(soup: BeautifulSoup, texto: str) -> Tag | None:
    alvo = texto.casefold()
    for legend in soup.find_all("legend"):
        if clean(legend.get_text(" ")).casefold() == alvo:
            return legend
    return None


def parse_lista_noticias(html: str) -> ListaNoticias:
    """Lista de 'Turma > Notícias'. Lança ``SigaaError`` se a página não for reconhecida."""
    soup = soup_of(html)
    legend = _legenda(soup, "Notícias")
    fieldset = legend.find_parent("fieldset") if legend else None
    if fieldset is None:
        raise SigaaError("Página de notícias não reconhecida (o SIGAA mudou?).")
    lista = ListaNoticias(mensagens=extract_messages(soup))
    vazio = fieldset.select_one("p.empty-listing")
    tabela = fieldset.select_one("table.listing")
    if tabela is None:
        if vazio is None:
            raise SigaaError("Lista de notícias sem tabela nem mensagem (o SIGAA mudou?).")
        lista.mensagens.append(clean(vazio.get_text(" ")))
        return lista
    cabecalho = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]
    i_titulo = _indice(cabecalho, "título", 0)
    i_data = _indice(cabecalho, "data", 1)
    for tr in tabela.select("tbody tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) <= max(i_titulo, i_data):
            continue
        titulo = clean(tds[i_titulo].get_text(" "))
        if not titulo:
            continue
        lista.itens.append(
            ItemNoticia(
                titulo=titulo,
                data=clean(tds[i_data].get_text(" ")) or None,
                link=_link_visualizar(tr),
            )
        )
    return lista


def _indice(cabecalho: list[str], nome: str, padrao: int) -> int:
    return cabecalho.index(nome) if nome in cabecalho else padrao


def _link_visualizar(tr: Tag) -> Tag | None:
    """O ícone "Visualizar" (``img[title=Visualizar]`` dentro de um ``<a>`` jsfcljs)."""
    for a in tr.find_all("a", onclick=True):
        if "jsfcljs" not in a["onclick"]:
            continue
        img = a.find("img")
        titulo = (img.get("title") or img.get("alt") or "") if img else clean(a.get_text())
        if titulo.casefold() == "visualizar":
            return a
    # Fallback: primeiro link JSF da linha (aluno só vê o ícone de visualizar).
    return next((a for a in tr.find_all("a", onclick=True) if "jsfcljs" in a["onclick"]), None)


def parse_detalhe_noticia(html: str) -> DetalheNoticia | None:
    """Página 'Visualização de Notícia'. ``None`` se a página não for o detalhe."""
    soup = soup_of(html)
    legend = _legenda(soup, "Visualização de Notícia")
    fieldset = legend.find_parent("fieldset") if legend else None
    if fieldset is None:
        return None
    campos: dict[str, Tag] = {}
    for li in fieldset.select("ul.form > li"):
        label = li.find("label")
        valor = li.find("span")
        if label and valor:
            campos[clean(label.get_text(" ")).rstrip(":").strip().casefold()] = valor
    titulo = clean(campos["título"].get_text(" ")) if "título" in campos else ""
    data = clean(campos["data"].get_text(" ")) if "data" in campos else ""
    corpo = fieldset.select_one("td.conteudoNoticia")
    anexo = None
    if "anexo" in campos and (a := campos["anexo"].find("a")):
        anexo = Link(texto=clean(a.get_text(" ")), url=a.get("href") or None)
    return DetalheNoticia(
        titulo=titulo,
        data=data or None,
        texto=clean_multiline(corpo) if corpo else "",
        anexo=anexo,
    )


def data_ordenavel(data: str | None) -> datetime:
    """'dd/mm/aaaa[ hh:mm]' -> datetime (datas ausentes/inválidas vão para o fim)."""
    m = _DATA_RE.search(data or "")
    if not m:
        return datetime.min
    d, mes, a, h, mi = m.groups()
    try:
        return datetime(int(a), int(mes), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return datetime.min


def mais_recentes(itens: list[Any], limite: int) -> list[Any]:
    """Ordena por ``.data`` (mais recentes primeiro) e corta em ``limite``."""
    return sorted(itens, key=lambda i: data_ordenavel(i.data), reverse=True)[:limite]


# --------------------------------------------------------------------------- navegação


async def _noticias_da_turma(
    nav: Navegador, turma: str, limite: int, disciplina: str | None = None
) -> tuple[list[Noticia], int, list[str]]:
    """Abre a turma, a lista de notícias e o detalhe das ``limite`` mais recentes.

    Devolve (notícias, total na lista, mensagens).
    """
    pagina_turma = await nav.abrir_turma(turma)
    lista_resp = await nav.clicar(pagina_turma, "Notícias")
    lista = parse_lista_noticias(lista_resp.text)
    noticias: list[Noticia] = []
    for item in mais_recentes(lista.itens, limite):
        detalhe = None
        if item.link is not None:
            detalhe = await _abrir_detalhe(nav, lista_resp, item)
        noticias.append(
            Noticia(
                turma=turma,
                disciplina=disciplina,
                titulo=(detalhe.titulo if detalhe and detalhe.titulo else item.titulo),
                data=(detalhe.data if detalhe and detalhe.data else item.data),
                texto=detalhe.texto if detalhe else None,
                anexo=detalhe.anexo if detalhe else None,
            )
        )
    return noticias, len(lista.itens), _sem_avisos_globais(lista.mensagens)


async def _abrir_detalhe(
    nav: Navegador, lista_resp: Any, item: ItemNoticia
) -> DetalheNoticia | None:
    """Clica no 'Visualizar' de uma linha usando a página da lista como origem.

    O JSF guarda várias views por sessão, então o ViewState da lista continua válido após
    abrir uma notícia. Se mesmo assim a resposta não for o detalhe, reabre a lista pelo
    menu (presente em toda página da turma virtual) e tenta mais uma vez. Sem sucesso,
    devolve ``None`` (a notícia sai só com título e data).
    """
    resp = await nav.clicar_link(lista_resp, item.link)
    if (detalhe := parse_detalhe_noticia(resp.text)) is not None:
        return detalhe
    id_noticia = _id_noticia(item)
    if id_noticia is None:
        return None
    try:
        nova_lista = await nav.clicar(resp, "Notícias")
        for novo in parse_lista_noticias(nova_lista.text).itens:
            if _id_noticia(novo) == id_noticia:
                resp = await nav.clicar_link(nova_lista, novo.link)
                return parse_detalhe_noticia(resp.text)
    except SigaaError:
        return None
    return None


def _id_noticia(item: ItemNoticia) -> str | None:
    acao = parse_jsfcljs(item.link.get("onclick", "")) if item.link is not None else None
    return acao.params.get("id") if acao else None


def _sem_avisos_globais(mensagens: list[str]) -> list[str]:
    """Remove avisos do sistema que aparecem em toda página (ex.: reinício às 22:00)."""
    return [m for m in mensagens if "será reiniciado" not in m.casefold()]


async def noticias_turma(client: SigaaClient, turma: str) -> dict[str, Any]:
    async with client.navegar() as nav:
        noticias, total, mensagens = await _noticias_da_turma(nav, turma, LIMITE_POR_TURMA)
    if total > len(noticias):
        mensagens.append(
            f"Mostrando as {len(noticias)} notícias mais recentes de {total} cadastradas."
        )
    if not noticias and not mensagens:
        mensagens.append("Nenhuma notícia encontrada nesta turma.")
    return {"turma": turma, "total": total, "noticias": to_dict(noticias), "mensagens": mensagens}


async def noticias_todas_turmas(client: SigaaClient) -> dict[str, Any]:
    todas: list[Noticia] = []
    mensagens: list[str] = []
    async with client.navegar() as nav:
        turmas = parse_turmas_portal((await nav.portal()).text)
        for t in turmas:
            try:
                noticias, _, _ = await _noticias_da_turma(
                    nav, t.codigo, LIMITE_RECENTES_POR_TURMA, disciplina=t.nome
                )
            except SigaaError as e:
                mensagens.append(f"{t.codigo}: {e}")
                continue
            todas.extend(noticias)
    recentes = mais_recentes(todas, LIMITE_RECENTES)
    if not turmas:
        mensagens.append("Nenhuma turma encontrada no semestre atual.")
    elif not recentes:
        mensagens.append("Nenhuma notícia nas turmas do semestre.")
    return {
        "turmas": [t.codigo for t in turmas],
        "noticias": to_dict(recentes),
        "mensagens": mensagens,
    }


# --------------------------------------------------------------------------- ferramentas MCP


@mcp.tool(annotations=SOMENTE_LEITURA)
async def listar_noticias(turma: str, atualizar: bool = False) -> dict[str, Any]:
    """Notícias publicadas pelo professor na turma virtual (menu Turma > Notícias).

    Retorna título, data (dd/mm/aaaa hh:mm) e o texto completo de cada notícia, das mais
    recentes para as mais antigas (no máximo 15), além de anexo quando houver. Turma sem
    notícias devolve lista vazia com a mensagem do SIGAA.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:
        return await cached(
            f"noticias:{turma.casefold()}",
            lambda: noticias_turma(get_client(), turma),
            atualizar,
        )
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def noticias_recentes(atualizar: bool = False) -> dict[str, Any]:
    """Notícias mais recentes de todas as turmas do semestre, das mais novas para as mais
    antigas, com turma, disciplina, título, data e texto completo.

    Abre até 5 notícias por turma e devolve no máximo 15 no total; para ver todas as
    notícias de uma turma use listar_noticias.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:
        return await cached(
            "noticias:recentes", lambda: noticias_todas_turmas(get_client()), atualizar
        )
    except SigaaError as e:
        return erro(e)
