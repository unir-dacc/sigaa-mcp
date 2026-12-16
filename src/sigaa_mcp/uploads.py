"""Arquivos locais enviados ao SIGAA (upload): só o que o usuário pode querer enviar.

Uma ferramenta de escrita com upload (``enviar_tarefa``, ``registrar_aacc``...) lê um
arquivo do disco e o envia a terceiros (professor, coordenação). Um texto malicioso lido
pelo modelo (prompt injection em fórum, mensagem ou notícia) poderia pedir para "anexar"
``~/.ssh/id_rsa`` ou ``.env``. Por isso todo upload passa por ``validar_arquivo_upload``:

* resolve links simbólicos (vale o arquivo de destino);
* recusa arquivos ocultos ou dentro de pastas ocultas (``~/.ssh``, ``~/.config``...);
* recusa nomes de segredos (``.env*``, ``*.pem``, ``*.key``, ``id_rsa*``, ``.netrc``,
  ``.pgpass``, ``credentials*``, ``*.kdbx``...) e pastas do sistema (``/etc``, ``/proc``...);
* recusa qualquer arquivo dentro do próprio projeto sigaa-mcp (onde ficam ``.env`` e
  ``dumps/``);
* com ``SIGAA_UPLOAD_DIRS`` (pastas separadas por ``:``), só aceita arquivos dentro delas.
"""

from __future__ import annotations

import fnmatch
import hashlib
import mimetypes
import os
from dataclasses import dataclass, field
from pathlib import Path

from .erros import SigaaError

#: Nomes de arquivo que nunca são enviados (comparação sem caixa).
NOMES_PROIBIDOS = (
    ".env*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.kdbx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    ".netrc",
    "_netrc",
    ".pgpass",
    "credentials*",
)
#: Pastas (relativas à home) com chaves e segredos.
PASTAS_SEGREDOS = (".ssh", ".gnupg", ".config", ".aws", ".kube", ".docker", ".password-store")
#: Pastas do sistema que nunca têm arquivos do estudante.
PASTAS_SISTEMA = ("/etc", "/proc", "/sys", "/dev", "/boot", "/root", "/run")
#: Tamanho máximo lido para upload (``SIGAA_UPLOAD_MAX``, bytes; padrão 50 MB).
TAMANHO_MAXIMO = int(os.environ.get("SIGAA_UPLOAD_MAX", str(50 * 1024 * 1024)))


def _recusa(caminho: Path | str, motivo: str) -> SigaaError:
    return SigaaError(
        f"Por segurança, o arquivo '{caminho}' não pode ser enviado ao SIGAA: {motivo}. "
        "Se for mesmo o arquivo certo, copie-o para uma pasta comum de documentos (ex.: "
        "~/Documentos) e informe esse novo caminho."
    )


def _dentro(caminho: Path, pasta: Path) -> bool:
    try:
        caminho.relative_to(pasta)
    except ValueError:
        return False
    return True


def raiz_projeto() -> Path:
    """Pasta do projeto sigaa-mcp (com ``pyproject.toml``) ou, instalado, a do pacote."""
    pacote = Path(__file__).resolve().parent
    for pasta in pacote.parents:
        pyproject = pasta / "pyproject.toml"
        if pyproject.is_file() and 'name = "sigaa-mcp"' in pyproject.read_text("utf-8", "ignore"):
            return pasta
    return pacote


def pastas_permitidas() -> list[Path] | None:
    """Pastas de ``SIGAA_UPLOAD_DIRS`` (resolvidas) ou ``None`` se não definida."""
    valor = os.environ.get("SIGAA_UPLOAD_DIRS", "").strip()
    if not valor:
        return None
    return [Path(p).expanduser().resolve() for p in valor.split(os.pathsep) if p.strip()]


def validar_arquivo_upload(caminho: str | os.PathLike[str]) -> Path:
    """Caminho real (symlinks resolvidos) de um arquivo que pode ser enviado ao SIGAA.

    Lança ``SigaaError`` legível se o arquivo não existir ou for recusado (veja o módulo).
    """
    original = Path(caminho).expanduser()
    if not original.is_absolute():
        original = Path.cwd() / original
    if not original.exists():
        raise SigaaError(f"Arquivo não encontrado: {original}")
    real = original.resolve()
    if not real.is_file():
        raise SigaaError(f"Não é um arquivo comum: {original}")
    for nome in {original.name, real.name}:
        if any(fnmatch.fnmatch(nome.casefold(), p) for p in NOMES_PROIBIDOS):
            raise _recusa(original, "o nome indica uma chave, senha ou credencial")
        if nome.startswith("."):
            raise _recusa(original, "é um arquivo oculto")
    home = Path.home()
    caminhos = {real, Path(os.path.normpath(original))}  # o destino do link e o link
    for c in caminhos:
        for p in PASTAS_SEGREDOS:
            if _dentro(c, home / p) or _dentro(c, home.resolve() / p):
                raise _recusa(original, f"está em ~/{p}, pasta de chaves e configurações")
        for p in PASTAS_SISTEMA:
            if _dentro(c, Path(p)):
                raise _recusa(original, f"está em {p}, pasta do sistema")
        if _dentro(c, raiz_projeto()):
            raise _recusa(original, "está dentro da pasta do próprio sigaa-mcp")
    permitidas = pastas_permitidas()
    base = Path(real.anchor)
    if permitidas is not None:
        base = next((p for p in permitidas if _dentro(real, p)), None)  # type: ignore[assignment]
        if base is None:
            lista = ", ".join(str(p) for p in permitidas)
            raise _recusa(
                original, f"fica fora das pastas permitidas em SIGAA_UPLOAD_DIRS ({lista})"
            )
    ocultas = [parte for parte in real.relative_to(base).parts[:-1] if parte.startswith(".")]
    if ocultas:
        raise _recusa(original, f"está dentro de uma pasta oculta ({ocultas[0]})")
    return real


@dataclass
class ArquivoUpload:
    """Arquivo validado e lido para envio (o hash amarra a confirmação ao conteúdo)."""

    caminho: Path
    nome: str
    tamanho: int
    sha256: str
    mime: str
    conteudo: bytes = field(repr=False)


def preparar_upload(caminho: str | os.PathLike[str]) -> ArquivoUpload:
    """``validar_arquivo_upload`` + leitura (até ``SIGAA_UPLOAD_MAX`` bytes) + SHA-256."""
    real = validar_arquivo_upload(caminho)
    tamanho = real.stat().st_size
    if tamanho > TAMANHO_MAXIMO:
        raise SigaaError(
            f"O arquivo tem {tamanho} bytes, acima do máximo aceito para envio "
            f"({TAMANHO_MAXIMO} bytes; ajuste com SIGAA_UPLOAD_MAX)."
        )
    conteudo = real.read_bytes()
    return ArquivoUpload(
        caminho=real,
        nome=real.name,
        tamanho=len(conteudo),
        sha256=hashlib.sha256(conteudo).hexdigest(),
        mime=mimetypes.guess_type(real.name)[0] or "application/octet-stream",
        conteudo=conteudo,
    )
