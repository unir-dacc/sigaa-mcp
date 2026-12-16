"""Materiais da turma virtual: listar arquivos/links e baixar arquivos.

Fontes no SIGAA (veja ``docs/features/materiais.md``):

* página principal da turma virtual: cada ``.topico-aula`` tem ``.conteudotopico`` com
  materiais (``div.item`` com ícone ``porta_arquivos/icones/<tipo>.png`` e link ``jsfcljs``
  que devolve o binário) e links externos no texto (``<a href="https://...">``);
* menu Materiais > Arquivos (``/sigaa/ava/ArquivoTurma/listar_discente.jsf``): tabela
  ``table.listing`` com Título, Descrição e Tópico de Aula, e um link "Baixar Arquivo" por
  linha.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import Tag

from sigaa_mcp.app import (
    DOWNLOAD_LOCAL,
    SOMENTE_LEITURA,
    cached,
    chave_turma,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_pagina,
    mime_de,
    nome_arquivo,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.jsf import parse_jsfcljs
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    cabecalho_turma_virtual,
    clean,
    extract_messages,
    separar_titulo_data,
    soup_of,
)

ARQUIVO, LINK, VIDEO = "arquivo", "link", "video"

# Itens de tópico que são atividades (cobertas por outras ferramentas), não materiais.
_ATIVIDADES = ("tarefa", "questionario", "forum", "enquete", "chat")
_ICONES_VIDEO = ("video",)
_ICONES_LINK = ("link", "site", "url", "referencia")
_HOSTS_VIDEO = (
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "eduplay.rnp.br",
    "video.rnp.br",
    "dailymotion.com",
)


@dataclass
class Material:
    """Arquivo ou link publicado na turma virtual."""

    nome: str
    tipo: str  # "arquivo" | "link" | "video"
    topico: str | None = None  # título do tópico de aula (sem a data)
    data: str | None = None  # data do tópico ("dd/mm/aaaa" ou "dd/mm/aaaa - dd/mm/aaaa")
    url: str | None = None  # URL externa (links/vídeos fora do SIGAA)
    descricao: str | None = None
    origem: str = "topico"  # "topico" (página principal) ou "arquivos" (menu Arquivos)


@dataclass
class Materiais:
    turma: str
    materiais: list[Material] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers


def codigo_turma(html: str) -> str | None:
    """Código da turma no cabeçalho da turma virtual (``#linkCodigoTurma``)."""
    return cabecalho_turma_virtual(html)["codigo"]


def _icone(a: Tag) -> str:
    """Nome do ícone (``.../icones/pdf.png`` -> 'pdf') do ``div.item`` que contém o link."""
    item = a.find_parent("div", class_="item")
    if item is None:
        return ""
    img = item.find("img", src=re.compile(r"icones/"))
    if img is None:
        return ""
    return Path(urlparse(img["src"]).path).stem.casefold()


def _eh_atividade(a: Tag, icone: str) -> bool:
    if any(x in icone for x in _ATIVIDADES):
        return True
    acao = parse_jsfcljs(a.get("onclick", ""))
    chaves = " ".join(acao.params) if acao else ""
    return any(x in chaves.casefold() for x in _ATIVIDADES)


def _tipo_url(url: str) -> str:
    host = (urlparse(url).hostname or "").casefold()
    if any(host == h or host.endswith("." + h) for h in _HOSTS_VIDEO):
        return VIDEO
    return LINK


def _descricao_item(a: Tag) -> str | None:
    item = a.find_parent("div", class_="item")
    d = item.select_one(".descricao-item") if item else None
    return clean(d.get_text(" ")) or None if d else None


def materiais_topicos(html: str) -> list[tuple[Material, Tag | None]]:
    """Materiais dos tópicos de aula da página principal, com o ``<a>`` de cada arquivo
    (para baixar). Tarefas, questionários, fóruns e enquetes ficam de fora."""
    soup = soup_of(html)
    itens: list[tuple[Material, Tag | None]] = []
    for topico in soup.select(".topico-aula"):
        tit = topico.select_one(".titulo")
        nome_topico, data = separar_titulo_data(tit.get_text(" ") if tit else "")
        corpo = topico.select_one(".conteudotopico")
        if corpo is None:
            continue
        urls_vistas: set[str] = set()
        for a in corpo.find_all("a"):
            texto = clean(a.get_text(" "))
            href = (a.get("href") or "").strip()
            onclick = a.get("onclick") or ""
            base = {"topico": nome_topico or None, "data": data}
            if "jsfcljs" in onclick:
                if not texto:
                    continue
                icone = _icone(a)
                if _eh_atividade(a, icone):
                    continue
                if any(x in icone for x in _ICONES_VIDEO):
                    tipo = VIDEO
                elif any(x in icone for x in _ICONES_LINK):
                    tipo = LINK
                else:
                    tipo = ARQUIVO
                mat = Material(nome=texto, tipo=tipo, descricao=_descricao_item(a), **base)
                itens.append((mat, a if tipo == ARQUIVO else None))
            elif href.lower().startswith(("http://", "https://")):
                if href in urls_vistas:
                    continue
                urls_vistas.add(href)
                mat = Material(nome=texto or href, tipo=_tipo_url(href), url=href, **base)
                itens.append((mat, None))
    return itens


def arquivos_menu(html: str) -> list[tuple[Material, Tag | None]]:
    """Tabela do menu Materiais > Arquivos (com o link 'Baixar Arquivo' de cada linha)."""
    soup = soup_of(html)
    conteudo = soup.select_one("#conteudo") or soup
    tabela = conteudo.select_one("table.listing")
    if tabela is None:
        if conteudo.select_one(".empty-listing") or "Nenhum item foi encontrado" in html:
            return []
        legenda = conteudo.find("legend")
        if legenda is None or "arquivo" not in legenda.get_text().casefold():
            raise SigaaError("Página 'Arquivos' da turma em formato inesperado (o SIGAA mudou?).")
        return []
    cab = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]

    def col(*nomes: str) -> int | None:
        for i, c in enumerate(cab):
            if any(c.startswith(n) for n in nomes):
                return i
        return None

    i_tit, i_desc, i_top = col("título", "titulo", "nome"), col("descri"), col("tópico", "topico")
    itens: list[tuple[Material, Tag | None]] = []
    for tr in tabela.select("tbody tr"):
        tds = tr.find_all("td", recursive=False)
        textos = [clean(td.get_text(" ")) for td in tds]

        def val(i: int | None, textos: list[str] = textos) -> str | None:
            return (textos[i] or None) if i is not None and i < len(textos) else None

        nome = val(i_tit if i_tit is not None else 0)
        if not nome:
            continue
        link = next((a for a in tr.find_all("a") if "jsfcljs" in (a.get("onclick") or "")), None)
        topico = val(i_top)
        mat = Material(
            nome=nome,
            tipo=ARQUIVO,
            topico=separar_titulo_data(topico)[0] if topico else None,
            descricao=val(i_desc),
            origem="arquivos",
        )
        itens.append((mat, link))
    return itens


def mesclar(topicos: list[Material], arquivos: list[Material]) -> list[Material]:
    """Une as duas fontes; arquivos já presentes nos tópicos (mesmo nome e tópico) não se
    repetem, mas completam a descrição."""
    resultado = list(topicos)
    for arq in arquivos:
        igual = next(
            (
                m
                for m in resultado
                if m.tipo == ARQUIVO
                and m.nome.casefold() == arq.nome.casefold()
                and (not arq.topico or not m.topico or _norm(m.topico) == _norm(arq.topico))
            ),
            None,
        )
        if igual is None:
            resultado.append(arq)
        elif not igual.descricao and arq.descricao:
            igual.descricao = arq.descricao
    return resultado


# --------------------------------------------------------------------------- escolha / nomes


def _norm(texto: str) -> str:
    """Normaliza para comparação: sem acentos, sem caixa, espaços simples."""
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()


def escolher(
    candidatos: list[tuple[Material, Tag | None]], arquivo: str
) -> tuple[Material, Tag] | None:
    """Arquivo pelo nome exato ou por parte única do nome (sem diferenciar acentos/caixa).

    Devolve ``None`` se nada casar; lança ``SigaaError`` se o trecho for ambíguo."""
    alvo = _norm(arquivo)
    if not alvo:
        raise SigaaError("Informe o nome (ou parte do nome) do arquivo.")
    baixaveis = [(m, a) for m, a in candidatos if m.tipo == ARQUIVO and a is not None]
    exatos = [(m, a) for m, a in baixaveis if _norm(m.nome) == alvo]
    if exatos:
        return exatos[0]
    parciais = [(m, a) for m, a in baixaveis if alvo in _norm(m.nome)]
    if not parciais:
        return None
    nomes = list(dict.fromkeys(m.nome for m, _ in parciais))
    if len(nomes) > 1:
        raise SigaaError(
            f"Nome '{arquivo}' é ambíguo; corresponde a: {'; '.join(nomes)}. Use o nome completo."
        )
    return parciais[0]


# --------------------------------------------------------------------------- navegação


async def coletar_materiais(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> Materiais:
    """Página principal da turma + menu Materiais > Arquivos."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        res = Materiais(turma=codigo_turma(pagina.text) or turma)
        mats = [m for m, _ in materiais_topicos(pagina.text)]
        msgs = extract_messages(pagina.text)
        try:
            lista = await nav.clicar(pagina, "Arquivos")
        except SigaaError as e:
            msgs.append(f"Menu 'Arquivos' indisponível: {e}")
        else:
            mats = mesclar(mats, [m for m, _ in arquivos_menu(lista.text)])
            vazio = {clean(p.get_text(" ")) for p in soup_of(lista.text).select("p.empty-listing")}
            msgs += [
                m
                for m in extract_messages(lista.text)
                if m not in msgs and not (mats and m in vazio)  # "Nenhum item" só se vazio
            ]
    res.materiais = mats
    res.mensagens = msgs
    return res


async def baixar_arquivo(
    client: SigaaClient,
    turma: str,
    arquivo: str,
    pasta: str | None = None,
    periodo: str | None = None,
) -> dict[str, Any]:
    """Baixa um arquivo da turma (procura nos tópicos e, se preciso, no menu Arquivos)."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        codigo = codigo_turma(pagina.text) or turma
        escolhido = escolher(materiais_topicos(pagina.text), arquivo)
        if escolhido is None:
            pagina = await nav.clicar(pagina, "Arquivos")
            candidatos = arquivos_menu(pagina.text)
            escolhido = escolher(candidatos, arquivo)
            if escolhido is None:
                nomes = "; ".join(dict.fromkeys(m.nome for m, _ in candidatos)) or "nenhum"
                raise SigaaError(f"Arquivo '{arquivo}' não encontrado na turma. Arquivos: {nomes}")
        material, link = escolhido
        resp = await nav.clicar_link(pagina, link)
    if eh_pagina(resp):
        msgs = extract_messages(resp.text)
        raise SigaaError(
            "O SIGAA não devolveu o arquivo"
            + (f": {' '.join(msgs)}" if msgs else " (devolveu uma página HTML).")
        )
    destino = pasta_destino(pasta, codigo)
    caminho = salvar_sem_sobrescrever(destino, nome_arquivo(material.nome, resp), resp.content)
    return {
        "arquivo": material.nome,
        "caminho": str(caminho.resolve()),
        "tamanho": len(resp.content),
        "mime": mime_de(resp),
        "turma": codigo,
        "topico": material.topico,
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def listar_materiais(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Lista os materiais da turma virtual: arquivos anexados aos tópicos de aula, links
    externos e vídeos citados nos tópicos, e os arquivos do menu Materiais > Arquivos.

    Cada item traz nome, tipo ("arquivo", "link" ou "video"), tópico de aula de origem
    (título e data), URL externa (para links/vídeos), descrição e origem ("topico" ou
    "arquivos"). Tarefas e questionários não entram (veja as ferramentas de atividades).
    Para baixar um arquivo use baixar_material com o nome mostrado aqui.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores. Vazio =
            semestre atual (ou a única turma com esse código em "Ver turmas anteriores").
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await coletar_materiais(get_client(), turma, periodo))

    return await cached(chave_turma("materiais", turma, periodo), f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_material(
    turma: str, arquivo: str, pasta: str | None = None, periodo: str | None = None
) -> Any:
    """Baixa um arquivo da turma virtual para o computador local (não altera o SIGAA).

    Devolve o caminho salvo, o tamanho em bytes e o tipo MIME. Nunca sobrescreve: se já
    existir um arquivo com o mesmo nome, salva como 'nome (1).ext'.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        arquivo: nome do arquivo como aparece em listar_materiais, ou um trecho único dele
            (sem diferenciar maiúsculas/acentos). Se o trecho for ambíguo, nada é baixado
            e as opções são listadas.
        pasta: pasta de destino. Padrão: SIGAA_DOWNLOAD_DIR/<código da turma>
            (~/Downloads/sigaa/<código>).
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
    """
    return await baixar_arquivo(get_client(), turma, arquivo, pasta, periodo)
