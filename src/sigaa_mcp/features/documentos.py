"""Documentos do discente: índices acadêmicos, histórico, atestado e declaração de vínculo.

Origem: portal do discente, menu *Ensino* (links ``jsfcljs`` localizados pelo texto) e os
atalhos do portal. Mapeamento em ``docs/features/documentos.md``.

* *Consultar Índices Acadêmicos* → página HTML ``relatorio_indices_discente.jsf``.
* *Emitir Histórico* e *Emitir Declaração de Vínculo* → PDF direto (``attachment``).
* *Emitir Atestado de Matrícula* → documento HTML imprimível (com código de verificação).

Emitir esses documentos é leitura: não gera solicitação no SIGAA. Se o SIGAA pedir um
formulário para emitir algo, a ferramenta não o preenche e devolve erro explicativo.
"""

from __future__ import annotations

import mimetypes
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    DOWNLOAD_DIR,
    DOWNLOAD_LOCAL,
    SOMENTE_LEITURA,
    cached,
    erro,
    get_client,
    mcp,
)
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

# --------------------------------------------------------------------------- modelos


@dataclass
class Autenticacao:
    """Dados para verificar a autenticidade em ``/sigaa/documentos/``."""

    codigo_verificacao: str | None = None
    numero_documento: str | None = None
    url_verificacao: str | None = None
    emitido_em: str | None = None


@dataclass
class Indice:
    sigla: str
    nome: str | None
    valor: float | None
    valor_texto: str
    descricao: str | None = None


@dataclass
class IndicesAcademicos:
    periodo: str | None = None
    nivel: str | None = None
    indices: list[Indice] = field(default_factory=list)
    # ex.: {"Média das MCs": 7.5, "Maior MC": 9.8} (estatísticas do curso)
    estatisticas: dict[str, float | str] = field(default_factory=dict)
    # ex.: "Você está entre as 10,00% melhores MCs do seu curso."
    posicao: list[str] = field(default_factory=list)
    autenticacao: Autenticacao | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class DocumentoBaixado:
    documento: str
    caminho: str
    tamanho: int
    mime: str
    autenticacao: Autenticacao | None = None


# --------------------------------------------------------------------------- parsers

_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def _numero(texto: str) -> float | None:
    """'7.1234' ou '7,1234' -> 7.1234; '1.234,5' -> 1234.5; vazio/'--' -> None."""
    t = clean(texto).replace("%", "").strip()
    if not t or t in {"-", "--"}:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _rotulo_valor_identificacao(soup: BeautifulSoup) -> dict[str, str]:
    """``table#identificacao``: pares 'Rótulo:' → valor (th/td ou td/td)."""
    pares: dict[str, str] = {}
    tabela = soup.select_one("table#identificacao")
    if tabela is None:
        return pares
    for tr in tabela.find_all("tr"):
        celulas = tr.find_all(["th", "td"], recursive=False)
        for rot, val in zip(celulas[::2], celulas[1::2], strict=False):
            r = clean(rot.get_text(" "))
            if r.endswith(":"):
                pares[r.rstrip(":").strip()] = clean(val.get_text(" "))
    return pares


def parse_autenticacao(html: str | BeautifulSoup) -> Autenticacao | None:
    """Bloco ``#autenticacao`` (código de verificação) e data de emissão (``.dataAtual``)."""
    soup = soup_of(html) if isinstance(html, str) else html
    bloco = soup.select_one("#autenticacao")
    data = soup.select_one(".dataAtual")
    emitido = None
    if data and (m := re.search(r"\d{2}/\d{2}/\d{4}(?:\s+\d{2}:\d{2})?", data.get_text(" "))):
        emitido = clean(m.group(0))
    if bloco is None:
        return Autenticacao(emitido_em=emitido) if emitido else None
    texto = clean(bloco.get_text(" "))
    codigo = re.search(
        r"c[óo]digo de verifica[çc][ãa]o\s*:?\s*([0-9A-Za-z]+)", texto, re.IGNORECASE
    )
    numero = re.search(r"n[úu]mero do documento\s*:?\s*(\d+)", texto, re.IGNORECASE)
    url = re.search(r"https?://\S+", texto)
    return Autenticacao(
        codigo_verificacao=codigo.group(1) if codigo else None,
        numero_documento=numero.group(1) if numero else None,
        url_verificacao=url.group(0).rstrip(".,;") if url else None,
        emitido_em=emitido,
    )


def _tabela_indices(soup: BeautifulSoup) -> Tag | None:
    for tabela in soup.select("table.tabelaRelatorio"):
        cab = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]
        if "sigla" in cab and "valor" in cab:
            return tabela
    return None


def parse_indices(html: str) -> IndicesAcademicos:
    """'Ensino > Consultar Índices Acadêmicos' (``relatorio_indices_discente.jsf``)."""
    soup = soup_of(html)
    res = IndicesAcademicos(mensagens=extract_messages(soup))
    ident = _rotulo_valor_identificacao(soup)
    res.periodo = ident.get("Período Letivo") or None
    if res.periodo and (m := re.match(r"\d{4}\.\d", res.periodo)):
        res.periodo = m.group(0)
    res.nivel = ident.get("Nível") or None

    tabela = _tabela_indices(soup)
    if tabela is None:
        if res.mensagens:
            return res
        raise SigaaError("Tabela de índices acadêmicos não encontrada (o layout do SIGAA mudou?).")
    cab = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]
    descricoes: dict[str, str] = {}
    for tr in soup.select("table#tabelaDescricao tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) >= 2:
            descricoes[clean(tds[0].get_text(" "))] = clean(tds[1].get_text(" "))
    for tr in tabela.select("tbody tr"):
        celulas = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
        if len(celulas) < 2:
            continue
        linha = dict(zip(cab, celulas, strict=False))
        sigla = linha.get("sigla", celulas[0])
        texto = linha.get("valor", celulas[-1])
        res.indices.append(
            Indice(
                sigla=sigla,
                nome=linha.get("índice") or linha.get("indice") or None,
                valor=_numero(texto),
                valor_texto=texto,
                descricao=descricoes.get(sigla),
            )
        )

    # Estatísticas do curso: <td><strong>Média das MCs:</strong></td><td>7,1234</td>
    for strong in soup.find_all("strong"):
        rotulo = clean(strong.get_text(" "))
        td = strong.find_parent("td")
        if not rotulo.endswith(":") or td is None:
            continue
        prox = td.find_next_sibling("td")
        if prox is None:
            continue
        valor = clean(prox.get_text(" "))
        num = _numero(valor)
        res.estatisticas[rotulo.rstrip(":").strip()] = num if num is not None else valor
    for center in soup.find_all("center"):
        t = clean(center.get_text(" "))
        if t.casefold().startswith("você está entre"):
            res.posicao.append(t)
    res.autenticacao = parse_autenticacao(soup)
    return res


# --------------------------------------------------------------------------- navegação

#: documento -> textos dos links no portal (menu Ensino e atalhos), em ordem de preferência.
LINKS: dict[str, tuple[str, ...]] = {
    "indices": ("Consultar Índices Acadêmicos",),
    "historico": ("Emitir Histórico", "Histórico acadêmico"),
    "atestado_matricula": ("Emitir Atestado de Matrícula", "Atestado de matrícula"),
    "declaracao_vinculo": ("Emitir Declaração de Vínculo", "Declaração de vínculo"),
}
#: links de páginas intermediárias que levam ao arquivo (seguidos uma única vez).
_LINK_ARQUIVO_RE = re.compile(r"\bpdf\b|baixar|download|visualizar documento", re.IGNORECASE)


async def _clicar_menu(nav: Navegador, portal: httpx.Response, textos: tuple[str, ...]):
    soup = soup_of(portal.text)
    for texto in textos:
        if (a := jsf.find_link(soup, texto)) is not None:
            return await nav.clicar_link(portal, a)
    raise SigaaError(f"Link '{textos[0]}' não encontrado no portal do discente.")


#: A página de índices leva ~10-20 s para ser gerada (já estourou os 30 s padrão).
TIMEOUT_INDICES = float(os.environ.get("SIGAA_TIMEOUT_INDICES", "90"))


@contextmanager
def _timeout(client: SigaaClient, segundos: float) -> Iterator[None]:
    """Aumenta o timeout do httpx durante um passo lento.

    Seguro porque só é usado dentro de ``client.navegar()`` (lock: nenhuma outra requisição
    concorre). Acessa ``client._http`` por falta de um timeout por requisição no
    ``Navegador`` (sugestão para o núcleo).
    """
    http = client._http
    anterior = http.timeout
    http.timeout = httpx.Timeout(max(segundos, anterior.read or 0))
    try:
        yield
    finally:
        http.timeout = anterior


async def html_indices(client: SigaaClient) -> str:
    async with client.navegar() as nav:
        portal = await nav.portal()
        soup = soup_of(portal.text)
        with _timeout(client, TIMEOUT_INDICES):
            if jsf.find_link(soup, LINKS["indices"][0]) is None:
                # Alternativa: link "Detalhar índices" (GET) do quadro do perfil.
                a = soup.find("a", href=re.compile(r"detalhar_indices"))
                if a is not None:
                    return (await nav.get(urljoin(str(portal.url), a["href"]))).text
            return (await _clicar_menu(nav, portal, LINKS["indices"])).text


def _eh_html(r: httpx.Response) -> bool:
    ct = r.headers.get("content-type", "").lower()
    if r.content[:5] == b"%PDF-":
        return False
    return "html" in ct or (not ct and r.content.lstrip()[:1] == b"<")


def _mime(r: httpx.Response) -> str:
    if r.content[:5] == b"%PDF-":
        return "application/pdf"
    return r.headers.get("content-type", "application/octet-stream").split(";")[0].strip()


def _extensao(r: httpx.Response, mime: str) -> str:
    if mime == "application/pdf":
        return ".pdf"
    if mime == "text/html":
        return ".html"
    cd = r.headers.get("content-disposition", "")
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd, re.IGNORECASE)
    if m and (suf := Path(m.group(1)).suffix):
        return suf.lower()
    return mimetypes.guess_extension(mime) or ".bin"


def _eh_documento_html(soup: BeautifulSoup) -> bool:
    """Documento imprimível do SIGAA (cabeçalho de relatório ou bloco de autenticação)."""
    return bool(soup.select_one("#relatorio-container, #autenticacao"))


def _link_arquivo(soup: BeautifulSoup) -> Tag | None:
    for a in soup.find_all("a"):
        texto = clean(a.get_text(" ")) + " " + (a.get("title") or "")
        href = a.get("href") or ""
        aponta_arquivo = ".pdf" in href.lower() or _LINK_ARQUIVO_RE.search(texto)
        navegavel = (href and not href.startswith(("#", "javascript:"))) or "jsfcljs" in (
            a.get("onclick") or ""
        )
        if aponta_arquivo and navegavel:
            return a
    return None


async def _resolver_documento(
    nav: Navegador, r: httpx.Response, rotulo: str, seguir: bool = True
) -> httpx.Response:
    """Devolve a resposta com o documento (PDF ou HTML imprimível).

    Se vier uma página intermediária com link para o arquivo, segue o link uma vez. Nunca
    envia formulários com campos a preencher (poderia gerar uma solicitação oficial).
    """
    if not _eh_html(r):
        return r
    soup = soup_of(r.text)
    if _eh_documento_html(soup):
        return r
    if seguir and (a := _link_arquivo(soup)) is not None:
        if "jsfcljs" in (a.get("onclick") or ""):
            prox = await nav.clicar_link(r, a)
        else:
            prox = await nav.get(urljoin(str(r.url), a["href"]))
        return await _resolver_documento(nav, prox, rotulo, seguir=False)
    if msgs := extract_messages(soup):
        raise SigaaError(f"O SIGAA não emitiu {rotulo}: " + " | ".join(msgs))
    for form in soup.find_all("form"):
        visiveis = form.find_all(["select", "textarea"]) + [
            i
            for i in form.find_all("input")
            if (i.get("type") or "text").lower() not in {"hidden", "submit", "button", "image"}
        ]
        if visiveis:
            raise SigaaError(
                f"A emissão de {rotulo} pede o preenchimento de um formulário no SIGAA; "
                "isso não é suportado por esta ferramenta. Emita pelo navegador."
            )
    raise SigaaError(f"Resposta inesperada ao emitir {rotulo} (o layout do SIGAA mudou?).")


def _html_autonomo(html: bytes, base: str, charset: str | None) -> bytes:
    """Prepara o HTML salvo para abrir fora do SIGAA.

    Insere ``<meta charset>`` (o SIGAA só informa o charset no cabeçalho HTTP) e
    ``<base href>`` (CSS e imagens com caminho relativo ao servidor).
    """
    tags = b""
    if charset and not re.search(rb"<meta[^>]+charset", html, re.IGNORECASE):
        tags += f'<meta charset="{charset}">'.encode("ascii")
    if not re.search(rb"<base\b", html, re.IGNORECASE):
        tags += f'<base href="{base}">'.encode("ascii")
    if m := re.search(rb"<head\b[^>]*>", html, re.IGNORECASE):
        return html[: m.end()] + tags + html[m.end() :]
    return tags + html


def salvar_sem_sobrescrever(pasta: Path, nome: str, ext: str, conteudo: bytes) -> Path:
    """Salva ``<nome><ext>`` (ou ``<nome>_2<ext>``, ``_3``...) sem sobrescrever nada."""
    pasta.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        caminho = pasta / (f"{nome}{ext}" if n == 1 else f"{nome}_{n}{ext}")
        try:
            with open(caminho, "xb") as f:
                f.write(conteudo)
            return caminho
        except FileExistsError:
            n += 1


def _pasta_destino(pasta: str | None) -> Path:
    if pasta:
        return Path(os.path.expanduser(pasta))
    return Path(DOWNLOAD_DIR) / "documentos"


async def baixar_documento(
    client: SigaaClient, documento: str, rotulo: str, pasta: str | None = None
) -> DocumentoBaixado:
    """Emite o documento pelo portal e salva em ``pasta`` (ou ``DOWNLOAD_DIR/documentos``)."""
    async with client.navegar() as nav:
        portal = await nav.portal()
        r = await _clicar_menu(nav, portal, LINKS[documento])
        r = await _resolver_documento(nav, r, rotulo)
    mime = _mime(r)
    ext = _extensao(r, mime)
    conteudo = r.content
    autenticacao = None
    if mime == "text/html":
        autenticacao = parse_autenticacao(r.text)
        url = httpx.URL(str(r.url))
        conteudo = _html_autonomo(conteudo, f"{url.scheme}://{url.host}/", r.charset_encoding)
    nome = f"{documento}_{date.today():%Y-%m-%d}"
    caminho = salvar_sem_sobrescrever(_pasta_destino(pasta), nome, ext, conteudo)
    return DocumentoBaixado(
        documento=documento,
        caminho=str(caminho),
        tamanho=len(conteudo),
        mime=mime,
        autenticacao=autenticacao,
    )


# --------------------------------------------------------------------------- ferramentas


@mcp.tool(annotations=SOMENTE_LEITURA)
async def indices_academicos(atualizar: bool = False) -> Any:
    """Índices acadêmicos do estudante (Ensino > Consultar Índices Acadêmicos).

    Retorna cada índice exibido pelo SIGAA (ex.: MC, IRA, MCN, IECH, IEPL, IEA, IEAN,
    IECHP) com sigla, nome por extenso, valor numérico (``valor``), texto original e
    descrição; o período letivo de referência; estatísticas do curso (média, desvio padrão,
    maior e menor MC/IEAN) e a posição relativa ("Você está entre as X% melhores...").
    O SIGAA não detalha os índices por período (o IECHP já é o do período de referência).

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            return to_dict(parse_indices(await html_indices(get_client())))

        return await cached("documentos:indices", f, atualizar)
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)


def _erro_http(e: httpx.HTTPError) -> dict[str, str]:
    if isinstance(e, httpx.TimeoutException):
        return {"erro": "O SIGAA demorou demais para responder; tente novamente mais tarde."}
    return {"erro": f"Falha de comunicação com o SIGAA ({type(e).__name__})."}


async def _baixar(documento: str, rotulo: str, pasta: str | None) -> Any:
    try:
        return to_dict(await baixar_documento(get_client(), documento, rotulo, pasta))
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)
    except OSError as e:
        return {"erro": f"Não foi possível salvar o arquivo: {e}"}


@mcp.tool(annotations=DOWNLOAD_LOCAL)
async def baixar_historico(pasta: str | None = None) -> Any:
    """Emite o histórico acadêmico (Ensino > Emitir Histórico) e salva o PDF localmente.

    Retorna caminho, tamanho (bytes), mime e, se disponível, dados de autenticação. O
    arquivo é salvo como ``historico_AAAA-MM-DD.pdf`` (sem sobrescrever: acrescenta _2, _3...).

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/documentos``
            (``~/Downloads/sigaa/documentos``).
    """
    return await _baixar("historico", "o histórico", pasta)


@mcp.tool(annotations=DOWNLOAD_LOCAL)
async def baixar_atestado_matricula(pasta: str | None = None) -> Any:
    """Emite o atestado de matrícula do período atual (Ensino > Emitir Atestado de
    Matrícula) e salva localmente.

    No SIGAA da UNIR o atestado é um documento HTML imprimível (salvo como ``.html``; abra
    no navegador e imprima/salve em PDF). Retorna caminho, tamanho, mime e o código de
    verificação de autenticidade (com a URL de verificação e a data de emissão).

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/documentos``.
    """
    return await _baixar("atestado_matricula", "o atestado de matrícula", pasta)


@mcp.tool(annotations=DOWNLOAD_LOCAL)
async def baixar_declaracao_vinculo(pasta: str | None = None) -> Any:
    """Emite a declaração de vínculo (Ensino > Emitir Declaração de Vínculo) e salva o PDF.

    Retorna caminho, tamanho (bytes), mime e, se disponível, dados de autenticação. O
    arquivo é salvo como ``declaracao_vinculo_AAAA-MM-DD.pdf`` sem sobrescrever outros.

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/documentos``.
    """
    return await _baixar("declaracao_vinculo", "a declaração de vínculo", pasta)
