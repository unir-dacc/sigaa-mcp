"""``uploads.validar_arquivo_upload``: só arquivos comuns do usuário podem ir para o SIGAA."""

import hashlib
from pathlib import Path

import pytest

from sigaa_mcp import uploads
from sigaa_mcp.erros import SigaaError


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Home falsa com documentos, chaves e configurações."""
    h = tmp_path / "home"
    (h / "Documentos").mkdir(parents=True)
    (h / ".ssh").mkdir()
    (h / ".config" / "app").mkdir(parents=True)
    (h / "Documentos" / "certificado.pdf").write_bytes(b"%PDF-1.4 ok")
    (h / ".ssh" / "id_rsa").write_text("CHAVE")
    (h / ".ssh" / "config").write_text("Host x")
    (h / ".config" / "app" / "dados.txt").write_text("x")
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("SIGAA_UPLOAD_DIRS", raising=False)
    return h


def test_aceita_documento_comum(home):
    real = uploads.validar_arquivo_upload("~/Documentos/certificado.pdf")
    assert real == (home / "Documentos" / "certificado.pdf").resolve()
    arq = uploads.preparar_upload(str(real))
    assert arq.nome == "certificado.pdf" and arq.tamanho == 11
    assert arq.sha256 == hashlib.sha256(b"%PDF-1.4 ok").hexdigest()
    assert arq.mime == "application/pdf"


@pytest.mark.parametrize(
    ("relativo", "trecho"),
    [
        (".ssh/id_rsa", "chave"),
        (".ssh/config", "~/.ssh"),
        (".config/app/dados.txt", "~/.config"),
    ],
)
def test_recusa_pastas_de_segredos(home, relativo, trecho):
    with pytest.raises(SigaaError, match="Por segurança") as e:
        uploads.validar_arquivo_upload(home / relativo)
    assert trecho in str(e.value)


@pytest.mark.parametrize(
    "nome",
    [
        ".env",
        ".env.local",
        "producao.env",
        "servidor.pem",
        "privada.key",
        "id_ed25519.pub",
        ".netrc",
        ".pgpass",
        "credentials.json",
        "senhas.kdbx",
        ".oculto.pdf",
    ],
)
def test_recusa_nomes_de_segredos_e_ocultos(home, nome):
    arq = home / "Documentos" / nome
    arq.write_text("segredo")
    with pytest.raises(SigaaError, match="Por segurança"):
        uploads.validar_arquivo_upload(arq)


def test_recusa_pasta_oculta_qualquer(home):
    pasta = home / "Documentos" / ".privado"
    pasta.mkdir()
    (pasta / "a.pdf").write_text("x")
    with pytest.raises(SigaaError, match="pasta oculta"):
        uploads.validar_arquivo_upload(pasta / "a.pdf")


def test_symlink_para_segredo_e_recusado(home):
    link = home / "Documentos" / "comprovante.pdf"
    link.symlink_to(home / ".ssh" / "id_rsa")
    with pytest.raises(SigaaError, match="Por segurança"):
        uploads.validar_arquivo_upload(link)


def test_recusa_arquivos_do_proprio_projeto(home):
    raiz = uploads.raiz_projeto()
    assert (raiz / "pyproject.toml").is_file()
    with pytest.raises(SigaaError, match="sigaa-mcp"):
        uploads.validar_arquivo_upload(raiz / "pyproject.toml")


def test_recusa_sistema_e_inexistente(home):
    if Path("/etc/hostname").is_file():
        with pytest.raises(SigaaError, match="/etc"):
            uploads.validar_arquivo_upload("/etc/hostname")
    with pytest.raises(SigaaError, match="não encontrado"):
        uploads.validar_arquivo_upload(home / "nao.pdf")
    with pytest.raises(SigaaError, match="Não é um arquivo"):
        uploads.validar_arquivo_upload(home / "Documentos")


def test_sigaa_upload_dirs_restringe(home, monkeypatch, tmp_path):
    fora = tmp_path / "outro"
    fora.mkdir()
    (fora / "x.pdf").write_text("x")
    monkeypatch.setenv("SIGAA_UPLOAD_DIRS", f"{home / 'Documentos'}:{tmp_path / 'nada'}")
    assert uploads.validar_arquivo_upload(home / "Documentos" / "certificado.pdf")
    with pytest.raises(SigaaError, match="SIGAA_UPLOAD_DIRS"):
        uploads.validar_arquivo_upload(fora / "x.pdf")


def test_tamanho_maximo(home, monkeypatch):
    monkeypatch.setattr(uploads, "TAMANHO_MAXIMO", 5)
    with pytest.raises(SigaaError, match="SIGAA_UPLOAD_MAX"):
        uploads.preparar_upload(home / "Documentos" / "certificado.pdf")
