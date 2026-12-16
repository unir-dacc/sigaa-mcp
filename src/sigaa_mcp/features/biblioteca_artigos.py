"""Biblioteca > Pesquisar Artigo no Acervo (somente consulta).

Mapeamento em ``docs/features/biblioteca_artigos.md``:

* o item do menu Biblioteca abre ``form#formBuscaInternaArtigos``
  (``.../pesquisa_interna/buscaInternaAcervoArtigos.jsf``): campos Título, Autor e
  Palavra-Chave, cada um com o seu checkbox (``checkTitulo``/``checkAutor``/``checkAssunto``),
  "Ordenação" e "Registros por página" (25, 50, 100);
* o resultado volta na mesma página: ``table.listagem`` "Artigos Encontrados ( 1 a 25 de N )"
  com Autor, Título e Palavras-chave; cada artigo tem uma linha extra com o link "Mostrar
  Detalhes" (``A4J.AJAX.Submit`` com ``idArtigoMostrarDetalhes``);
* "Mostrar Detalhes" responde (XHTML do RichFaces) com o painel "Detalhes do Artigo": o
  periódico (primeira linha) e os pares ``th``/``td`` do fascículo (Biblioteca, Código de
  Barras, Localização, Situação, Ano, Volume, Número, Intervalo de Páginas, Resumo...).

Enviar a BUSCA (e abrir os detalhes) é leitura: nada é gravado no SIGAA.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from sigaa_mcp import jsf
from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features._consultas_portal import cabecalho
from sigaa_mcp.features.caixa_postal import a4j_submission
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, normalizar, soup_of

MENU_ARTIGOS = "Pesquisar Artigo no Acervo"
FORM_ID = "formBuscaInternaArtigos"

#: campo da ferramenta -> rótulo do formulário do SIGAA.
CAMPOS = {"titulo": "Título", "autor": "Autor", "palavra_chave": "Palavra-Chave"}
_SINONIMOS = {
    "titulo": "titulo",
    "autor": "autor",
    "autores": "autor",
    "palavra chave": "palavra_chave",
    "palavras chave": "palavra_chave",
    "chave": "palavra_chave",
    "assunto": "palavra_chave",
}
#: Cada "Mostrar Detalhes" é uma requisição: só os primeiros artigos são detalhados.
MAX_DETALHES = 5

_TOTAL_RE = re.compile(r"de\s+(\d+)\s*\)?\s*$")
_ID_RE = re.compile(r"'idArtigoMostrarDetalhes'\s*:\s*'?(\d+)")


# --------------------------------------------------------------------------- modelos


@dataclass
class DetalhesArtigo:
    """Painel "Detalhes do Artigo": periódico/fascículo onde o artigo está e onde encontrá-lo."""

    periodico: str | None = None
    biblioteca: str | None = None
    localizacao: str | None = None  # número de chamada na estante
    codigo_barras: str | None = None  # do fascículo (para pedir no balcão)
    situacao: str | None = None  # ex.: "Disponível", "Emprestado"
    disponivel: bool | None = None
    ano: str | None = None
    dia_mes: str | None = None  # ex.: "maio-agosto"
    volume: str | None = None
    numero: str | None = None
    edicao: str | None = None
    paginas: str | None = None  # "Intervalo de Páginas", ex.: "290-310"
    autores_secundarios: str | None = None
    local_publicacao: str | None = None
    editora: str | None = None
    resumo: str | None = None


@dataclass
class Artigo:
    titulo: str
    autores: str | None = None
    palavras_chave: list[str] = field(default_factory=list)
    id_artigo: str | None = None  # id do SIGAA usado em "Mostrar Detalhes"
    detalhes: DetalhesArtigo | None = None  # só para os primeiros (``MAX_DETALHES``)


# --------------------------------------------------------------------------- parsers


def _valor(texto: str | None) -> str | None:
    t = clean(texto)
    return None if t in {"", "-", "--", "---"} else t


def normalizar_campo(campo: str) -> str | None:
    """'Título', 'palavras-chave', 'assunto'... -> chave de ``CAMPOS`` (ou ``None``)."""
    return _SINONIMOS.get(normalizar(re.sub(r"[_-]", " ", campo or "")))


def separar_palavras_chave(texto: str | None) -> list[str]:
    """'avaliação; educação superior; discurso.' -> ['avaliação', 'educação superior',
    'discurso'] (o SIGAA usa ";" ou "," como separador)."""
    t = _valor(texto)
    if not t:
        return []
    sep = ";" if ";" in t else ","
    return [p for p in (clean(x).strip(" .") for x in t.split(sep)) if p]


def _soup_ajax(texto: str) -> BeautifulSoup:
    """A resposta A4J é XHTML; o parser HTML lê bem e não depende do XML ser válido."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


def _tabela_resultado(soup: BeautifulSoup) -> Tag | None:
    raiz = soup.find("form", id=FORM_ID) or soup
    for t in raiz.select("table.listagem"):
        if any(normalizar(c) == "titulo" for c in cabecalho(t)):
            return t
    return None


def parse_resultados_artigos(html: str) -> dict[str, Any]:
    """Resultado da busca: ``{"artigos": [Artigo], "total": N, "mensagens": [...]}``.

    Sem resultado o SIGAA mostra o formulário com "Ops! Não foram encontrados resultados..."
    (lista vazia + mensagem); página sem formulário nem resultado = layout desconhecido.
    """
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela_resultado(soup)
    if tabela is None:
        if msgs or soup.find("form", id=FORM_ID) is not None:
            return {"artigos": [], "total": 0, "mensagens": msgs}
        raise SigaaError(
            "Resultado da busca de artigos não reconhecido (o layout do SIGAA mudou?)."
        )
    cab = [normalizar(c) for c in cabecalho(tabela)]
    artigos: list[Artigo] = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead") is not None:
            continue
        link = tr.find("a", onclick=_ID_RE)
        tds = tr.find_all("td", recursive=False)
        if link is not None and len(tds) == 1:  # linha "Mostrar Detalhes" do artigo anterior
            if artigos and artigos[-1].id_artigo is None:
                artigos[-1].id_artigo = _ID_RE.search(link["onclick"]).group(1)
            continue
        if len(tds) < 2:
            continue
        col = {c: td for c, td in zip(cab, tds, strict=False) if c}
        titulo = _valor(col["titulo"].get_text(" ")) if "titulo" in col else None
        if not titulo:
            continue
        autores = next((col[c] for c in col if c.startswith("autor")), None)
        chaves = next((col[c] for c in col if c.startswith("palavra")), None)
        artigos.append(
            Artigo(
                titulo=titulo,
                autores=_valor(autores.get_text(" ")) if autores is not None else None,
                palavras_chave=separar_palavras_chave(
                    chaves.get_text(" ") if chaves is not None else None
                ),
            )
        )
    total = len(artigos)
    if tabela.caption and (m := _TOTAL_RE.search(clean(tabela.caption.get_text(" ")))):
        total = int(m.group(1))
    return {"artigos": artigos, "total": total, "mensagens": msgs}


_ROTULOS_DETALHE = {
    "biblioteca": "biblioteca",
    "codigo de barras": "codigo_barras",
    "localizacao": "localizacao",
    "situacao": "situacao",
    "dia/mes": "dia_mes",
    "volume": "volume",
    "numero": "numero",
    "edicao": "edicao",
    "autores secundarios": "autores_secundarios",
    "intervalo de paginas": "paginas",
    "local de publicacao": "local_publicacao",
    "editora": "editora",
    "resumo": "resumo",
}


def parse_detalhes_artigo(texto: str) -> DetalhesArtigo | None:
    """Painel "Detalhes do Artigo" da resposta A4J (``None`` se não vier o painel)."""
    soup = _soup_ajax(texto)
    painel = soup.find(attrs={"title": re.compile(r"detalhes do artigo", re.IGNORECASE)})
    tabela = (painel or soup).find("table", class_="visualizacao")
    if tabela is None:
        return None
    d = DetalhesArtigo()
    anos: list[str | None] = []  # 1º "Ano:" = fascículo; 2º = dados de publicação
    ano_cronologico = None
    for tr in tabela.find_all("tr"):
        if tr.find("th") is None:
            td = tr.find("td")
            if d.periodico is None and td is not None and (t := _valor(td.get_text(" "))):
                d.periodico = t
            continue
        for th in tr.find_all("th"):
            rotulo = normalizar(th.get_text(" ")).rstrip(":").strip()
            td = th.find_next_sibling("td")
            v = _valor(td.get_text(" ")) if td is not None else None
            if rotulo == "ano cronologico":
                ano_cronologico = ano_cronologico or v
                continue
            if rotulo == "ano":
                anos.append(v)
                continue
            attr = _ROTULOS_DETALHE.get(rotulo)
            if attr and v and getattr(d, attr) is None:
                setattr(d, attr, v)
    d.ano = next((a for a in [*anos[:1], ano_cronologico, *anos[1:]] if a), None)
    if d.situacao:
        d.disponivel = normalizar(d.situacao).startswith("disponivel")
    return d if any(v is not None for v in vars(d).values()) else None


# --------------------------------------------------------------------------- navegação


def montar_busca_artigos(
    pagina: httpx.Response, termo: str, campo: str, por_pagina: int
) -> jsf.FormSubmission:
    """Formulário com um único campo preenchido e marcado (rótulos lidos da página)."""
    soup = soup_of(pagina.text)
    form = soup.find("form", id=FORM_ID)
    if form is None:  # sem acesso à biblioteca: o portal volta com "Ops! ..."
        raise SigaaError(
            "; ".join(extract_messages(soup))
            or "Formulário de busca de artigos não encontrado (o layout do SIGAA mudou?)."
        )
    data = jsf.form_fields(form)
    rotulo = normalizar(CAMPOS[campo])
    preenchido = False
    for tr in form.find_all("tr"):
        th = tr.find("th")
        if th is None:
            continue
        r = normalizar(th.get_text(" ")).rstrip(":").strip()
        if r == rotulo:
            texto = tr.find("input", attrs={"type": "text"})
            cb = tr.find("input", attrs={"type": "checkbox"})
            if texto is None or cb is None:
                break
            data[texto["name"]] = termo
            data[cb["name"]] = "on"
            preenchido = True
        elif r.startswith("registros por p") and (sel := tr.find("select")):
            valores = [o.get("value") for o in sel.find_all("option")]
            if str(por_pagina) in valores:
                data[sel["name"]] = str(por_pagina)
    if not preenchido:
        raise SigaaError(f"Campo '{CAMPOS[campo]}' não encontrado no formulário de artigos.")
    botao = form.find(
        "input", attrs={"type": "submit", "value": re.compile(r"^\s*Pesquisar\s*$", re.IGNORECASE)}
    )
    if botao is None:
        raise SigaaError("Botão 'Pesquisar' não encontrado no formulário de artigos.")
    data[botao["name"]] = botao.get("value", "Pesquisar")
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.get("action") or ""), data=data)


async def _detalhar(nav: Navegador, resultado: httpx.Response, artigos: list[Artigo]) -> None:
    soup = soup_of(resultado.text)
    for a in artigos:
        if not a.id_artigo:
            continue
        link = soup.find(
            "a",
            onclick=re.compile(rf"'idArtigoMostrarDetalhes'\s*:\s*'?{re.escape(a.id_artigo)}\b"),
        )
        sub = a4j_submission(soup, link.get("onclick", ""), str(resultado.url)) if link else None
        if sub is None:
            continue
        a.detalhes = parse_detalhes_artigo((await nav.enviar(sub)).text)


async def buscar_artigos(
    client: SigaaClient, termo: str, campo: str, limite: int, detalhes: bool
) -> dict[str, Any]:
    por_pagina = next((n for n in (25, 50, 100) if limite <= n), 100)
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_ARTIGOS)
        soup = soup_of(pagina.text)
        if soup.find("form", id=FORM_ID) is None and (msgs := extract_messages(soup)):
            res: dict[str, Any] = {"artigos": [], "total": 0, "mensagens": msgs}
        else:
            resp = await nav.enviar(montar_busca_artigos(pagina, termo, campo, por_pagina))
            res = parse_resultados_artigos(resp.text)
            res["artigos"] = res["artigos"][:limite]
            if detalhes:
                await _detalhar(nav, resp, res["artigos"][:MAX_DETALHES])
    artigos: list[Artigo] = res["artigos"]
    out: dict[str, Any] = {
        "termo": termo,
        "campo": campo,
        "artigos": to_dict(artigos),
        "total_encontrado": res["total"],
        "mostrando": len(artigos),
        "mensagens": res["mensagens"],
    }
    if detalhes and len(artigos) > MAX_DETALHES:
        out["aviso"] = (
            f"Periódico, volume, páginas e disponibilidade ('detalhes') só para os "
            f"{MAX_DETALHES} primeiros artigos; refine a busca para detalhar outros."
        )
    return out


# --------------------------------------------------------------------------- ferramenta


@ferramenta(SOMENTE_LEITURA)
async def pesquisar_artigos(
    termo: str,
    campo: str = "titulo",
    limite: int = 20,
    detalhes: bool = True,
    atualizar: bool = False,
) -> Any:
    """Pesquisa artigos de periódicos no acervo das bibliotecas da UNIR (Biblioteca >
    Pesquisar Artigo no Acervo). Somente consulta.

    Para cada artigo: título, autores e palavras-chave. Com detalhes=true (padrão), os
    primeiros 5 artigos trazem também ``detalhes``: periódico, ano, volume, número, edição,
    intervalo de páginas, resumo, biblioteca, localização na estante, código de barras do
    fascículo, situação (ex.: "Disponível") e ``disponivel`` (true/false). O SIGAA não
    oferece link para o texto: o artigo é consultado no fascículo, na biblioteca indicada.
    Sem resultado, ``artigos`` vem vazio com a mensagem do SIGAA em ``mensagens``; buscas
    amplas são cortadas pelo SIGAA em 300 resultados (aviso em ``mensagens``).

    Args:
        termo: texto a buscar (ex.: "educação superior", "Silva").
        campo: onde buscar: "titulo" (padrão), "autor" ou "palavra_chave".
        limite: máximo de artigos devolvidos (1 a 100; padrão 20).
        detalhes: true (padrão) para detalhar os 5 primeiros (uma requisição por artigo);
            false para só a lista, mais rápido.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    chave_campo = normalizar_campo(campo)
    if chave_campo is None:
        return erro(f"Campo inválido: '{campo}'. Use titulo, autor ou palavra_chave.")
    termo = clean(termo)
    if len(termo) < 2:
        return erro("Informe um termo de busca com pelo menos 2 caracteres.")
    limite = min(max(limite, 1), 100)
    chave = f"biblioteca:artigos:{chave_campo}:{termo.casefold()}:{limite}:{detalhes}"
    return await cached(
        chave,
        lambda: buscar_artigos(get_client(), termo, chave_campo, limite, detalhes),
        atualizar,
    )
