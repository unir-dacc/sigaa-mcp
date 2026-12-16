"""Links úteis externos ao SIGAA que aparecem no portal do discente (somente consulta).

Origem: o próprio portal do discente (mapeamento em ``docs/features/links_externos.md``):
atalho "Regulamento da graduação", menu *Biblioteca* ("Biblioteca Digital" e "Repositório
Institucional"), "Abrir Chamado" (suporte) e o botão de manifestação na Ouvidoria. Os
endereços são lidos do HTML do portal (uma requisição; nada é clicado). O "Repositório
Institucional" é um link JSF que redireciona para fora; como o endereço não está no HTML,
usa-se o destino observado no SIGAA da UNIR (o mesmo que a página de Produções Acadêmicas
exibe).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.features import _consultas_portal as cp
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, soup_of

#: Destino do link JSF "Repositório Institucional" (redirecionamento 302 observado em
#: 15/12/2026; também citado na página de Produções Acadêmicas).
REPOSITORIO_UNIR = "http://www.ri.unir.br"

#: Links conhecidos do portal: título exibido -> (título devolvido, descrição).
_CONHECIDOS = {
    "regulamento da graduacao": (
        "Regulamento da graduação",
        "Regulamento dos cursos de graduação (PDF genérico distribuído com o SIGAA).",
    ),
    "biblioteca digital": (
        "Biblioteca Digital",
        "Coleções digitais (e-books e bases) da biblioteca; pede login institucional.",
    ),
    "repositorio institucional": (
        "Repositório Institucional",
        "Produções acadêmicas da UNIR (TCCs, dissertações, teses, artigos).",
    ),
    "abrir chamado": ("Abrir chamado (suporte de TI)", "Sistema de chamados da DTI/UNIR."),
    "ouvidoria": (
        "Ouvidoria (Fala.BR)",
        "Registro de manifestação na plataforma federal de ouvidoria.",
    ),
}
_WINDOW_OPEN_RE = re.compile(r"window\.open\(\s*['\"](https?://[^'\"]+)['\"]")


@dataclass
class LinkExterno:
    titulo: str
    url: str
    descricao: str | None = None
    origem: str = "portal"  # "portal" (lido do HTML) ou "conhecido" (destino observado)


def _externo(url: str, host_sigaa: str | None) -> bool:
    p = urlparse(url)
    return p.scheme in {"http", "https"} and bool(p.netloc) and p.netloc != host_sigaa


def _adicionar(out: list[LinkExterno], vistos: set[str], link: LinkExterno) -> None:
    chave = link.url.rstrip("/").casefold()
    if chave not in vistos:
        vistos.add(chave)
        out.append(link)


def parse_links(html: str, host_sigaa: str | None = "sigaa.unir.br") -> list[LinkExterno]:
    """Links externos do portal: ``<a href="http...">`` (fora do SIGAA), ``window.open``
    de "Abrir Chamado" e da Ouvidoria e o "Repositório Institucional" (JSF)."""
    soup: BeautifulSoup = soup_of(html)
    out: list[LinkExterno] = []
    vistos: set[str] = set()
    for a in soup.find_all("a"):
        texto = clean(a.get_text(" "))
        chave = cp.norm(texto)
        href = (a.get("href") or "").strip()
        url = href if _externo(href, host_sigaa) else None
        if url is None and (m := _WINDOW_OPEN_RE.search(a.get("onclick") or "")):
            url = m.group(1)
        if url is None and chave == "repositorio institucional":
            url_conhecida = REPOSITORIO_UNIR
            titulo, desc = _CONHECIDOS[chave]
            _adicionar(out, vistos, LinkExterno(titulo, url_conhecida, desc, "conhecido"))
            continue
        if url is None or not texto:
            continue
        titulo, desc = _CONHECIDOS.get(chave, (texto, None))
        _adicionar(out, vistos, LinkExterno(titulo, url, desc))
    # botão da Ouvidoria: função JS com window.open (sem <a> com o endereço)
    for script in soup.find_all("script"):
        txt = script.string or ""
        if "ouvidoria" in txt.casefold():
            for url in re.findall(r"window\.open\(\s*['\"](https?://[^'\"]+)['\"]", txt):
                if "ouvidoria" in url.casefold():
                    titulo, desc = _CONHECIDOS["ouvidoria"]
                    _adicionar(out, vistos, LinkExterno(titulo, url, desc))
    return out


async def buscar_links(client: SigaaClient) -> list[LinkExterno]:
    async with client.navegar() as nav:
        portal = await nav.portal()
    host = urlparse(str(portal.url)).netloc or None
    links = parse_links(portal.text, host)
    if not links:
        raise SigaaError("Nenhum link externo encontrado no portal (o layout do SIGAA mudou?).")
    return links


@ferramenta(SOMENTE_LEITURA)
async def links_uteis(atualizar: bool = False) -> Any:
    """Links úteis externos citados no portal do discente: regulamento da graduação,
    Biblioteca Digital, Repositório Institucional, abertura de chamado de suporte, Ouvidoria
    e outros endereços externos do portal.

    Retorna ``links`` (``titulo``, ``url``, ``descricao`` e ``origem``: "portal" = lido do
    HTML; "conhecido" = destino de um link do SIGAA que só redireciona). Uma requisição
    (o portal); nenhum link é aberto.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return {"links": [to_dict(x) for x in await buscar_links(get_client())]}

    return await cached("links_externos", f, atualizar)
