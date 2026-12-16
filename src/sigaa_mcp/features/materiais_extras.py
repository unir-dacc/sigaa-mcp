"""Materiais extras da turma virtual: Conteúdo/Página web, Referências e Vídeos.

Páginas (mapeamento em ``docs/features/materiais_extras.md``), todas abertas pelo menu
lateral *Materiais* (``formMenu``) e com ``fieldset > legend`` + ``table.listing``:

* Conteúdo/Página web (``/sigaa/ava/ConteudoTurma/listar.jsf``): legenda "Conteúdos",
  colunas Titulo | Criado em + ícone "Visualizar" (``zoom.png``). O detalhe
  (``mostrar.jsf``, legenda "Visualização de Conteúdo") tem ``th``/``td`` "Título:",
  "Conteúdo:" (HTML do docente) e "Data Cadastro:";
* Referências (``/sigaa/ava/IndicacaoReferencia/listar.jsf``): colunas Nome | Tipo | URL |
  Tópico de Aula + "Visualizar". O detalhe ("Visualização de Referência") tem "Descrição:",
  "Tipo:", "Autor:"/"Ano:" (artigo/revista), "Editora:"/"Edição:" (revista), "URL:",
  "Detalhes:", "Tópico de Aula:" e, para livro do acervo, a ficha (Autor, Título, Edição,
  Ano, Qtd) e os exemplares (Biblioteca, ..., Situação);
* Vídeos (``/sigaa/ava/VideoTurma/listar_discente.jsf``): ``form#formAva``, colunas
  Título | Descrição + ícone "Visualizar Vídeo" (``view.gif``, ``target=_blank``). O
  detalhe (``exibir.jsf``) é uma página sem menu: ``h1`` com o título, ``embed``/``param
  movie`` (vídeo externo) ou ``video > source`` (arquivo enviado ao SIGAA) e a descrição.

Sem itens: ``p.empty-listing`` "Nenhum item foi encontrado".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, chave_turma, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features.plano_curso import texto_formatado
from sigaa_mcp.jsf import find_link_por_titulo, parse_jsfcljs
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, data_iso, extract_messages, soup_of

#: Quantos itens têm a página de detalhe aberta (uma requisição cada).
LIMITE_DETALHES = 15

MENU_CONTEUDOS = "Conteúdo/Página web"
MENU_REFERENCIAS = "Referências"
MENU_VIDEOS = "Vídeos"


# --------------------------------------------------------------------------- modelos


@dataclass
class ItemLista:
    """Linha de uma listagem (dados da tabela + link JSF do detalhe, se houver)."""

    colunas: dict[str, str]
    urls: list[str] = field(default_factory=list)
    link: Tag | None = field(default=None, repr=False, compare=False)

    def get(self, *chaves: str) -> str | None:
        """Valor da primeira coluna cujo cabeçalho contém uma das ``chaves``."""
        for chave in chaves:
            for nome, valor in self.colunas.items():
                if chave in nome:
                    return valor or None
        return None

    @property
    def id(self) -> str | None:
        acao = parse_jsfcljs(self.link.get("onclick", "")) if self.link is not None else None
        return acao.params.get("id") if acao else None


@dataclass
class Listagem:
    itens: list[ItemLista]
    mensagens: list[str]


@dataclass
class Conteudo:
    titulo: str
    data: str | None = None  # ISO (aaaa-mm-dd), data de cadastro
    texto: str | None = None  # None quando o detalhe não foi aberto


@dataclass
class Referencia:
    titulo: str
    tipo: str | None = None  # ex.: "Livro", "Site", "Artigo", "Revista", "Outros"
    url: str | None = None
    topico_aula: str | None = None
    autor: str | None = None
    ano: str | None = None
    editora: str | None = None
    edicao: str | None = None
    detalhes: str | None = None
    #: livro do acervo da biblioteca: exemplares ativos e quantos estão disponíveis
    exemplares: int | None = None
    exemplares_disponiveis: int | None = None
    bibliotecas: list[str] | None = None


@dataclass
class Video:
    titulo: str
    descricao: str | None = None
    url: str | None = None
    origem: str | None = None  # "externo" (link) | "sigaa" (arquivo enviado ao SIGAA)


# --------------------------------------------------------------------------- utilitários


def mensagens_pagina(html: str | BeautifulSoup) -> list[str]:
    """``extract_messages`` + avisos que ele ainda não cobre: o "Ops!" do portal beta
    (``#painel-mensagens div.alert-* ul > li``) e ``p.vazio``."""
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = extract_messages(soup)
    extras = soup.select("#painel-mensagens div.alert-danger li, p.vazio")
    for node in extras:
        t = clean(node.get_text(" "))
        if t and t not in msgs:
            msgs.append(t)
    return msgs


def _norm(texto: str) -> str:
    return clean(texto).rstrip(":").strip().casefold()


def _url_util(href: str | None) -> str | None:
    """URL externa com conteúdo (o SIGAA grava "http://" vazio quando não há URL)."""
    href = (href or "").strip()
    if not re.match(r"^https?://\S", href, re.IGNORECASE):
        return None
    if re.fullmatch(r"https?://", href, re.IGNORECASE):
        return None
    return href


def _texto(node: Tag | None) -> str | None:
    """Texto rico do docente: um parágrafo por linha, ``- `` por item de lista."""
    return texto_formatado(node)


def _fieldset(soup: BeautifulSoup, legenda: str) -> Tag | None:
    alvo = legenda.casefold()
    for leg in soup.find_all("legend"):
        if clean(leg.get_text(" ")).casefold().startswith(alvo):
            return leg.find_parent("fieldset")
    return None


def parse_listagem(html: str, legenda: str, titulo_detalhe: str = r"^Visualizar") -> Listagem:
    """Lê a ``table.listing`` do ``fieldset`` com a ``legenda`` (cabeçalhos dinâmicos).

    Cada linha vira ``ItemLista`` com as colunas (cabeçalho normalizado -> texto), as URLs
    externas da linha e o link-ícone do detalhe (``title`` casando ``titulo_detalhe``).
    Sem tabela: devolve as mensagens do SIGAA ("Nenhum item foi encontrado"); sem tabela e
    sem mensagens: ``SigaaError`` (layout mudou).
    """
    soup = soup_of(html)
    mensagens = mensagens_pagina(soup)
    fs = _fieldset(soup, legenda)
    tabela = (fs or soup).select_one("table.listing")
    if tabela is None:
        if not mensagens:
            raise SigaaError(
                f"Página de {legenda} em formato inesperado (o SIGAA mudou?): "
                "tabela não encontrada."
            )
        return Listagem(itens=[], mensagens=mensagens)
    cabecalhos = [_norm(th.get_text(" ")) for th in tabela.select("thead th")]
    itens: list[ItemLista] = []
    for tr in tabela.select("tbody tr"):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        colunas = {
            cab: clean(td.get_text(" ")) for cab, td in zip(cabecalhos, tds, strict=False) if cab
        }
        urls = [u for a in tr.find_all("a") if (u := _url_util(a.get("href")))]
        link = find_link_por_titulo(tr, titulo_detalhe, somente_jsf=True)
        itens.append(ItemLista(colunas=colunas, urls=urls, link=link))
    return Listagem(itens=itens, mensagens=mensagens)


def _pares(raiz: Tag) -> dict[str, Tag]:
    """``th`` (rótulo) -> ``td`` seguinte, das linhas diretas de tabelas simples."""
    pares: dict[str, Tag] = {}
    for tr in raiz.find_all("tr"):
        th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = _norm(th.get_text(" "))
        if rotulo and rotulo not in pares:
            pares[rotulo] = td
    return pares


# --------------------------------------------------------------------------- conteúdos


def parse_conteudo(html: str) -> Conteudo | None:
    """Detalhe "Visualização de Conteúdo" (``None`` se a página não for o detalhe)."""
    soup = soup_of(html)
    fs = _fieldset(soup, "Visualização de Conteúdo")
    if fs is None:
        return None
    pares = _pares(fs)
    titulo = clean(pares["título"].get_text(" ")) if "título" in pares else ""
    data = pares.get("data cadastro")
    return Conteudo(
        titulo=titulo,
        data=data_iso(data.get_text(" ")) if data is not None else None,
        texto=_texto(pares.get("conteúdo")),
    )


def conteudo_da_linha(item: ItemLista, detalhe: Conteudo | None) -> Conteudo:
    titulo = item.get("titulo", "título") or ""
    data = data_iso(item.get("criado", "data") or "")
    if detalhe is None:
        return Conteudo(titulo=titulo, data=data)
    return Conteudo(titulo=detalhe.titulo or titulo, data=detalhe.data or data, texto=detalhe.texto)


# --------------------------------------------------------------------------- referências


def _valor(pares: dict[str, Tag], *chaves: str) -> str | None:
    for chave in chaves:
        if chave in pares:
            return clean(pares[chave].get_text(" ")) or None
    return None


def _tabela_por_cabecalho(raiz: Tag, primeiro: str) -> Tag | None:
    """Tabela (sem tabelas internas) cujo primeiro ``th`` é ``primeiro``."""
    for tab in raiz.find_all("table"):
        if tab.find("table") is not None:
            continue
        th = tab.find("th")
        if th is not None and _norm(th.get_text(" ")) == primeiro:
            return tab
    return None


def _linhas_dados(tabela: Tag) -> list[dict[str, str]]:
    cabs = [_norm(th.get_text(" ")) for th in tabela.find_all("th")]
    linhas = []
    for tr in tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if tds:
            linhas.append({c: clean(td.get_text(" ")) for c, td in zip(cabs, tds, strict=False)})
    return linhas


def parse_referencia(html: str) -> Referencia | None:
    """Detalhe "Visualização de Referência" (``None`` se a página não for o detalhe)."""
    soup = soup_of(html)
    fs = _fieldset(soup, "Visualização de Referência")
    if fs is None:
        return None
    pares = _pares(fs)
    url_td = pares.get("url")
    url = None
    if url_td is not None and (a := url_td.find("a")) is not None:
        url = _url_util(a.get("href"))
    ref = Referencia(
        titulo=_valor(pares, "descrição") or "",
        tipo=_valor(pares, "tipo"),
        url=url,
        topico_aula=_valor(pares, "tópico de aula"),
        autor=_valor(pares, "autor"),
        ano=_ano(_valor(pares, "ano")),
        editora=_valor(pares, "editora"),
        edicao=_valor(pares, "edição"),
        detalhes=_texto(pares.get("detalhes")),
    )
    ficha = _tabela_por_cabecalho(fs, "autor")
    if ficha is not None and (linhas := _linhas_dados(ficha)):
        livro = linhas[0]
        ref.autor = ref.autor or livro.get("autor") or None
        ref.edicao = ref.edicao or livro.get("edição") or None
        ref.ano = ref.ano or _ano(livro.get("ano"))
    if (exemplares := _tabela_por_cabecalho(fs, "biblioteca")) is not None:
        linhas = _linhas_dados(exemplares)
        ref.exemplares = len(linhas)
        ref.exemplares_disponiveis = sum(
            1 for ln in linhas if (ln.get("situação") or "").casefold().startswith("dispon")
        )
        ref.bibliotecas = sorted({b for ln in linhas if (b := ln.get("biblioteca"))}) or None
    return ref


def _ano(texto: str | None) -> str | None:
    t = (texto or "").strip().rstrip(".").strip()
    return t or None


def referencia_da_linha(item: ItemLista, detalhe: Referencia | None) -> Referencia:
    base = Referencia(
        titulo=item.get("nome", "descrição", "título", "titulo") or "",
        tipo=item.get("tipo"),
        url=item.urls[0] if item.urls else None,
        topico_aula=item.get("tópico"),
    )
    if detalhe is None:
        return base
    detalhe.titulo = detalhe.titulo or base.titulo
    detalhe.tipo = detalhe.tipo or base.tipo
    detalhe.url = detalhe.url or base.url
    detalhe.topico_aula = detalhe.topico_aula or base.topico_aula
    return detalhe


# --------------------------------------------------------------------------- vídeos


def parse_video(html: str, base_url: str = "") -> Video | None:
    """Página do vídeo (``exibir.jsf``, sem menu). ``None`` se não for essa página."""
    soup = soup_of(html)
    h2 = soup.find("h2")
    form = soup.find("form", id="formAva")
    midia = soup.select_one("embed[src], iframe[src], video source[src], param[name=movie]")
    eh_popup = soup.find("form", id="formMenu") is None  # a página do vídeo não tem menu
    if form is None or not (eh_popup or (h2 and clean(h2.get_text()) == "Vídeo")):
        return None
    if midia is not None and midia.find_parent("form") is not form:
        midia = None
    h1 = soup.find("h1")
    url, origem = None, None
    if midia is not None:
        bruto = (midia.get("src") or midia.get("value") or "").strip()
        if bruto:
            url = urljoin(base_url, bruto) if base_url else bruto
            origem = "sigaa" if midia.name == "source" else "externo"
    desc = None
    for div in form.find_all("div", recursive=False):
        if div.find(["video", "object", "embed", "iframe"]) is None:
            desc = _texto(div) or desc
    return Video(
        titulo=clean(h1.get_text(" ")) if h1 else "", descricao=desc, url=url, origem=origem
    )


def video_da_linha(item: ItemLista, detalhe: Video | None) -> Video:
    titulo = item.get("título", "titulo") or ""
    descricao = item.get("descrição", "descricao")
    url = item.urls[0] if item.urls else None
    if detalhe is None:
        return Video(titulo=titulo, descricao=descricao, url=url, origem="externo" if url else None)
    return Video(
        titulo=detalhe.titulo or titulo,
        descricao=detalhe.descricao or descricao,
        url=detalhe.url or url,
        origem=detalhe.origem or ("externo" if url else None),
    )


# --------------------------------------------------------------------------- navegação


async def _abrir_detalhe(
    nav: Navegador,
    lista_resp: Any,
    item: ItemLista,
    menu: str,
    legenda: str,
    titulo_detalhe: str,
    parse: Any,
) -> Any:
    """Abre o detalhe de uma linha a partir da página da lista (o JSF guarda várias views
    por sessão). Se a resposta não for o detalhe, reabre a lista pelo menu e tenta de novo
    uma vez, achando a linha pelo ``id`` do link."""
    resp = await nav.clicar_link(lista_resp, item.link)
    if (det := parse(resp)) is not None:
        return det
    if item.id is None:
        return None
    try:
        nova = await nav.clicar(lista_resp, menu)
        for novo in parse_listagem(nova.text, legenda, titulo_detalhe).itens:
            if novo.id == item.id and novo.link is not None:
                return parse(await nav.clicar_link(nova, novo.link))
    except SigaaError:
        return None
    return None


async def _coletar(
    client: SigaaClient,
    turma: str,
    periodo: str | None,
    menu: str,
    legenda: str,
    titulo_detalhe: str,
    parse: Any,
    limite: int,
) -> tuple[list[ItemLista], list[Any], list[str]]:
    """Abre a turma, a listagem do menu e o detalhe dos ``limite`` primeiros itens."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        lista_resp = await nav.clicar(pagina, menu)
        lista = parse_listagem(lista_resp.text, legenda, titulo_detalhe)
        detalhes: list[Any] = []
        for i, item in enumerate(lista.itens):
            det = None
            if i < limite and item.link is not None:
                det = await _abrir_detalhe(
                    nav, lista_resp, item, menu, legenda, titulo_detalhe, parse
                )
            detalhes.append(det)
    mensagens = list(lista.mensagens)
    if len(lista.itens) > limite:
        mensagens.append(
            f"Detalhes abertos para os {limite} primeiros de {len(lista.itens)} itens; os "
            "demais saem só com os dados da listagem."
        )
    return lista.itens, detalhes, mensagens


async def obter_conteudos(
    client: SigaaClient, turma: str, periodo: str | None = None, limite: int = LIMITE_DETALHES
) -> dict[str, Any]:
    itens, detalhes, mensagens = await _coletar(
        client,
        turma,
        periodo,
        MENU_CONTEUDOS,
        "Conteúdos",
        r"^Visualizar",
        lambda r: parse_conteudo(r.text),
        limite,
    )
    conteudos = [conteudo_da_linha(i, d) for i, d in zip(itens, detalhes, strict=True)]
    return {
        "turma": turma,
        "total": len(conteudos),
        "conteudos": to_dict(conteudos),
        "mensagens": mensagens,
    }


async def obter_referencias(
    client: SigaaClient, turma: str, periodo: str | None = None, limite: int = LIMITE_DETALHES
) -> dict[str, Any]:
    itens, detalhes, mensagens = await _coletar(
        client,
        turma,
        periodo,
        MENU_REFERENCIAS,
        "Referências",
        r"^Visualizar",
        lambda r: parse_referencia(r.text),
        limite,
    )
    refs = [referencia_da_linha(i, d) for i, d in zip(itens, detalhes, strict=True)]
    return {
        "turma": turma,
        "total": len(refs),
        "referencias": to_dict(refs),
        "mensagens": mensagens,
    }


async def obter_videos(
    client: SigaaClient, turma: str, periodo: str | None = None, limite: int = LIMITE_DETALHES
) -> dict[str, Any]:
    itens, detalhes, mensagens = await _coletar(
        client,
        turma,
        periodo,
        MENU_VIDEOS,
        "Vídeos",
        r"Visualizar",
        lambda r: parse_video(r.text, str(r.url)),
        limite,
    )
    videos = [video_da_linha(i, d) for i, d in zip(itens, detalhes, strict=True)]
    return {"turma": turma, "total": len(videos), "videos": to_dict(videos), "mensagens": mensagens}


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def conteudos_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Páginas de conteúdo publicadas pelo docente na turma virtual (menu Materiais >
    Conteúdo/Página web).

    Retorna título, data de cadastro (aaaa-mm-dd) e o texto de cada página (abre no máximo
    15; as demais saem só com título e data). Turma sem conteúdos devolve lista vazia com a
    mensagem do SIGAA.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("conteudos_turma", turma, periodo),
        lambda: obter_conteudos(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def referencias_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Referências indicadas pelo docente na turma virtual (menu Materiais > Referências):
    livros, artigos, revistas, sites e outros.

    Retorna, para cada referência: título/descrição, tipo, URL, tópico de aula, autor, ano,
    editora, edição e detalhes; para livros do acervo, a quantidade de exemplares, quantos
    estão disponíveis e em quais bibliotecas. Abre o detalhe de no máximo 15 referências.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("referencias_turma", turma, periodo),
        lambda: obter_referencias(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def videos_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Vídeos publicados na turma virtual (menu Materiais > Vídeos).

    Retorna título, descrição e o link de cada vídeo (``origem`` "externo" para links como
    YouTube; "sigaa" para arquivos enviados ao SIGAA, que só abrem com sessão no navegador).
    Abre a página de no máximo 15 vídeos.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("videos_turma", turma, periodo),
        lambda: obter_videos(get_client(), turma, periodo),
        atualizar,
    )
