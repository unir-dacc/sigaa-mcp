"""Utilitários para salvar arquivos baixados do SIGAA no disco local.

Padrão único do projeto (ferramentas com ``annotations=DOWNLOAD_LOCAL``):

* destino: ``pasta`` informada pelo usuário ou ``pasta_padrao(...)`` dentro de
  ``SIGAA_DOWNLOAD_DIR`` (padrão ``~/Downloads/sigaa``);
* nome: ``sanitizar_nome`` (sem diretórios, ``..``, caracteres de controle/reservados);
* **nunca sobrescreve**: ``salvar_sem_sobrescrever`` grava com ``open(..., "xb")`` e, se o
  nome existir, usa ``nome (1).ext``, ``nome (2).ext``... (como os navegadores);
* tipo: ``mime_de`` / ``extensao_de`` (PDF reconhecido pelo conteúdo ``%PDF-``);
* página de erro: ``eh_html`` + ``eh_anexo`` distinguem "o SIGAA devolveu o arquivo" de
  "o SIGAA devolveu uma página" (em geral com mensagem de erro).
"""

from __future__ import annotations

import io
import mimetypes
import os
import re
import unicodedata
from email.message import Message
from pathlib import Path
from urllib.parse import unquote

import httpx

from .erros import SigaaError

_EXT_RE = re.compile(r"^\.[A-Za-z0-9]{1,8}$")
_PROIBIDOS_RE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
MAX_NOME = 150


def pasta_padrao(*partes: str) -> Path:
    """``SIGAA_DOWNLOAD_DIR/<partes...>`` (cada parte sanitizada). Lido a cada chamada."""
    from . import app  # tardio: app importa o cliente; evita ciclo e respeita monkeypatch

    pasta = Path(app.DOWNLOAD_DIR).expanduser()
    for p in partes:
        pasta /= sanitizar_nome(p, "sigaa")
    return pasta


def pasta_destino(pasta: str | None, *partes: str) -> Path:
    """Pasta escolhida pelo usuário (``~`` expandido) ou ``pasta_padrao(*partes)``."""
    return Path(pasta).expanduser() if pasta else pasta_padrao(*partes)


def sanitizar_nome(nome: str | None, padrao: str = "arquivo") -> str:
    """Nome de arquivo seguro: sem diretórios (``../``), caracteres de controle ou
    reservados, sem começar com ponto e com no máximo 150 caracteres (preserva a extensão)."""
    nome = unicodedata.normalize("NFC", nome or "")
    nome = nome.replace("\\", "/").split("/")[-1]
    nome = _PROIBIDOS_RE.sub("_", nome)
    nome = re.sub(r"\s+", " ", nome).strip().lstrip(". ").rstrip(". ")
    if not nome or set(nome) <= {"_", "."}:
        nome = padrao
    if len(nome) > MAX_NOME:
        raiz, ext = os.path.splitext(nome)
        nome = raiz[: MAX_NOME - len(ext)] + ext if _EXT_RE.match(ext) else nome[:MAX_NOME]
    return nome


def salvar_sem_sobrescrever(pasta: Path | str, nome: str, conteudo: bytes) -> Path:
    """Grava ``conteudo`` em ``pasta/nome`` sem nunca sobrescrever.

    Se ``nome`` existir, usa ``nome (1).ext``, ``nome (2).ext``... ``nome`` é sanitizado e o
    caminho final é conferido para ficar dentro de ``pasta`` (defesa contra path traversal).
    """
    pasta = Path(pasta).expanduser()
    pasta.mkdir(parents=True, exist_ok=True)
    pasta_real = pasta.resolve()
    nome = sanitizar_nome(nome)
    raiz, ext = os.path.splitext(nome)
    if not _EXT_RE.match(ext):
        raiz, ext = nome, ""
    for n in range(1000):
        candidato = pasta / (nome if n == 0 else f"{raiz} ({n}){ext}")
        if candidato.resolve().parent != pasta_real:
            raise SigaaError("Nome de arquivo inválido.")
        try:
            with open(candidato, "xb") as f:
                f.write(conteudo)
            return candidato
        except FileExistsError:
            continue
    raise SigaaError(f"Não foi possível escolher um nome livre para '{nome}' em {pasta}.")


def nome_content_disposition(valor: str | None) -> str | None:
    """Nome em ``Content-Disposition`` (``filename*=UTF-8''...`` tem preferência)."""
    if not valor:
        return None
    msg = Message()
    msg["content-disposition"] = valor
    nome = msg.get_filename()
    if nome:
        return unquote(nome) if "%" in nome else nome
    return None


def eh_pdf(conteudo: bytes) -> bool:
    return conteudo[:5] == b"%PDF-"


def eh_anexo(r: httpx.Response) -> bool:
    """``Content-Disposition: attachment`` (o SIGAA manda assim os arquivos para baixar)."""
    return "attachment" in r.headers.get("content-disposition", "").casefold()


def eh_html(r: httpx.Response) -> bool:
    """Conteúdo HTML (pelo ``content-type`` ou, sem ele, pelo início do corpo); PDF nunca."""
    if eh_pdf(r.content):
        return False
    ct = r.headers.get("content-type", "").casefold()
    return "html" in ct or (not ct and r.content.lstrip()[:1] == b"<")


def eh_pagina(r: httpx.Response) -> bool:
    """Página HTML para exibir (não um arquivo para baixar): HTML sem ``attachment``."""
    return eh_html(r) and not eh_anexo(r)


def mime_de(r: httpx.Response) -> str:
    """Tipo MIME (sem parâmetros); PDF reconhecido pelo conteúdo."""
    if eh_pdf(r.content):
        return "application/pdf"
    ct = r.headers.get("content-type", "").split(";")[0].strip().casefold()
    return ct or "application/octet-stream"


def extensao_de(r: httpx.Response, mime: str | None = None) -> str:
    """Extensão (com ponto): pelo MIME (PDF/HTML), pelo ``Content-Disposition`` ou
    ``mimetypes``; ``.bin`` se nada servir."""
    mime = mime or mime_de(r)
    if mime == "application/pdf":
        return ".pdf"
    if mime == "text/html":
        return ".html"
    ext = os.path.splitext(nome_content_disposition(r.headers.get("content-disposition")) or "")[1]
    if _EXT_RE.match(ext):
        return ext.lower()
    return mimetypes.guess_extension(mime) or ".bin"


def nome_arquivo(nome_preferido: str | None, r: httpx.Response) -> str:
    """Nome para salvar a resposta ``r``.

    Usa o nome mostrado no SIGAA (mantém acentos, que o ``Content-Disposition`` do SIGAA
    perde); a extensão vem dele, do ``Content-Disposition`` ou do tipo MIME.
    """
    nome_cd = nome_content_disposition(r.headers.get("content-disposition"))
    nome = sanitizar_nome(nome_preferido or nome_cd or "")
    if not _EXT_RE.match(os.path.splitext(nome)[1]):
        ext = os.path.splitext(nome_cd or "")[1]
        if not _EXT_RE.match(ext):
            mime = r.headers.get("content-type", "").split(";")[0].strip()
            ext = mimetypes.guess_extension(mime) or ""
        nome = sanitizar_nome(nome + ext)
    return nome


def html_autonomo(html: bytes, base: str, charset: str | None) -> bytes:
    """Prepara uma página do SIGAA salva em disco para abrir fora dele.

    Insere ``<meta charset>`` (o SIGAA só informa o charset no cabeçalho HTTP) e
    ``<base href>`` (CSS e imagens com caminho relativo ao servidor), se faltarem. Ex.:
    ``html_autonomo(r.content, f"{r.url.scheme}://{r.url.host}/", r.charset_encoding)``.
    """
    tags = b""
    if charset and not re.search(rb"<meta[^>]+charset", html, re.IGNORECASE):
        tags += f'<meta charset="{charset}">'.encode("ascii")
    if not re.search(rb"<base\b", html, re.IGNORECASE):
        tags += f'<base href="{base}">'.encode("ascii")
    if m := re.search(rb"<head\b[^>]*>", html, re.IGNORECASE):
        return html[: m.end()] + tags + html[m.end() :]
    return tags + html


def texto_pdf(conteudo: bytes, *, erro: str | None = None) -> str:
    """Texto de um PDF em memória (``pypdf``, puro Python), com espaços simples.

    PDF ilegível: ``""`` ou, com ``erro``, ``SigaaError(f"{erro} (<tipo do erro>).")``."""
    import logging

    from pypdf import PdfReader  # tardio: só quem lê PDF paga a importação

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        return re.sub(r"\s+", " ", " ".join(p.extract_text() or "" for p in leitor.pages)).strip()
    except Exception as e:
        if erro:
            raise SigaaError(f"{erro} ({type(e).__name__}).") from e
        return ""
