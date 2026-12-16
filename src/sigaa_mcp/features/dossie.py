"""Dossiê Eletrônico do Aluno: documentos digitalizados do discente (consulta + download).

Origem: portal do discente > Outros > "Dossiê Eletrônico do Aluno"
(``/sigaa/ensino/discente/lista_documentos.jsf``; mapeamento em ``docs/features/dossie.md``).
A página lista "Documentos Digitalizados do Discente" em ``table.listagem`` (Documento, Tipo
e o ícone "Visualizar Arquivo", um GET ``/sigaa/verArquivo?idArquivo=...&key=...``), com
linhas de agrupamento (``td.subFormulario``, ex.: "Dossiê Eletrônico").

Somente leitura: o formulário da página (``multipart``) nunca é enviado. A URL de cada
arquivo (com a chave de acesso) não é devolvida, só usada para baixar.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_pagina,
    mime_de,
    nome_arquivo,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import soup_of

from . import _outros

MENU = "Dossiê Eletrônico do Aluno"


@dataclass
class DocumentoDossie:
    """Um documento do dossiê. ``data`` só existe se o SIGAA mostrar uma coluna de data
    (a página da UNIR mostra apenas Documento e Tipo)."""

    documento: str
    tipo: str | None = None
    categoria: str | None = None
    data: str | None = None
    descricao: str | None = None
    tem_arquivo: bool = False


@dataclass
class _Item:
    doc: DocumentoDossie
    href: str | None


# --------------------------------------------------------------------------- parsers


def _itens(html: str) -> tuple[list[_Item], list[str]]:
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        return [], msgs
    if soup.select_one("table.listagem") is None:
        if msgs:
            return [], msgs
        raise SigaaError(
            "Página do Dossiê Eletrônico sem lista de documentos (o layout do SIGAA mudou?)."
        )
    linhas, vazias = _outros.linhas_listagem(soup)
    itens: list[_Item] = []
    for ln in linhas:
        c = ln.campos
        nome = _outros.atalho(c, r"^documento", r"^arquivo", r"^nome", r"^descri")
        if not nome:
            continue
        link = None
        for a in ln.tr.find_all("a", href=True):
            if "verArquivo" in a["href"] or _outros.norm(a.get("title")).startswith("visualizar"):
                link = a["href"]
                break
        doc = DocumentoDossie(
            documento=nome,
            tipo=_outros.atalho(c, r"^tipo"),
            categoria=ln.grupo,
            data=_outros.atalho(c, r"^data"),
            descricao=_outros.atalho(c, r"^descri", r"^observa") if nome else None,
            tem_arquivo=link is not None,
        )
        if doc.descricao == doc.documento:
            doc.descricao = None
        itens.append(_Item(doc, link))
    return itens, msgs + [m for m in vazias if m not in msgs]


def parse_dossie(html: str) -> tuple[list[DocumentoDossie], list[str]]:
    """Documentos do dossiê (sem as URLs) e mensagens do SIGAA."""
    itens, msgs = _itens(html)
    return [i.doc for i in itens], msgs


# --------------------------------------------------------------------------- navegação


async def listar(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, MENU)
    docs, msgs = parse_dossie(pagina.text)
    return {
        "total": len(docs),
        "documentos": to_dict(docs),
        "mensagens": msgs,
        "observacao": (
            "Nenhum documento no dossiê; veja as mensagens do SIGAA."
            if not docs
            else "Use baixar_documento_dossie com o nome do documento para salvá-lo."
        ),
    }


async def baixar(client: SigaaClient, documento: str, pasta: str | None = None) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, MENU)
        itens, msgs = _itens(pagina.text)
        if not itens:
            raise SigaaError(
                "O dossiê não tem documentos" + (f": {' '.join(msgs)}" if msgs else ".")
            )
        item = _outros.escolher(itens, documento, lambda i: i.doc.documento, "documento")
        if item.href is None:
            raise SigaaError(f"O documento '{item.doc.documento}' não tem arquivo para baixar.")
        resp = await nav.get(item.href)
    if eh_pagina(resp):
        m = _outros.mensagens(resp.text)
        raise SigaaError(
            "O SIGAA não devolveu o arquivo"
            + (f": {' '.join(m)}" if m else " (devolveu uma página HTML).")
        )
    destino = pasta_destino(pasta, "dossie")
    caminho = salvar_sem_sobrescrever(destino, nome_arquivo(item.doc.documento, resp), resp.content)
    return {
        "documento": item.doc.documento,
        "caminho": str(caminho.resolve()),
        "tamanho": len(resp.content),
        "mime": mime_de(resp),
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def documentos_dossie(atualizar: bool = False) -> Any:
    """Lista os documentos digitalizados do Dossiê Eletrônico do Aluno (menu Outros do
    portal do discente): nome do documento, tipo, categoria (agrupamento do SIGAA), data e
    descrição quando exibidas, e se há arquivo para baixar. Lista vazia + mensagens = o
    dossiê não tem documentos. Para salvar um arquivo use baixar_documento_dossie.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await listar(get_client())

    return await cached("dossie:lista", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_documento_dossie(documento: str, pasta: str | None = None) -> Any:
    """Baixa um documento do Dossiê Eletrônico do Aluno para o computador local (não altera
    o SIGAA). Devolve o caminho salvo, o tamanho em bytes e o tipo MIME. Nunca sobrescreve:
    se o nome já existir, salva como 'nome (1).ext'.

    Args:
        documento: nome do documento como aparece em documentos_dossie, um trecho único do
            nome (sem diferenciar maiúsculas/acentos) ou a posição na lista ("1" = primeiro).
        pasta: pasta de destino. Padrão: SIGAA_DOWNLOAD_DIR/dossie (~/Downloads/sigaa/dossie).
    """
    return await baixar(get_client(), documento, pasta)
