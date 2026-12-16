"""Utilitários de download (``sigaa_mcp.downloads``): nomes, gravação segura e tipo MIME."""

from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app, downloads
from sigaa_mcp.erros import SigaaError


@pytest.mark.parametrize(
    ("entrada", "saida"),
    [
        ("../x", "x"),
        ("../../etc/passwd", "passwd"),
        ("..\\..\\win.ini", "win.ini"),
        ("..", "arquivo"),
        ("", "arquivo"),
        (None, "arquivo"),
        (".oculto", "oculto"),
        ('a<b>:c"d|e?f*.pdf', "a_b__c_d_e_f_.pdf"),
        ("nome\x00com\nnulo.txt", "nome_com_nulo.txt"),
        ("Exercícios  de   revisão.pdf", "Exercícios de revisão.pdf"),
    ],
)
def test_sanitizar_nome(entrada, saida):
    assert downloads.sanitizar_nome(entrada) == saida


def test_sanitizar_nome_longo_preserva_extensao():
    nome = downloads.sanitizar_nome("a" * 300 + ".pdf")
    assert len(nome) == downloads.MAX_NOME and nome.endswith(".pdf")


def test_nome_content_disposition():
    nome_cd = downloads.nome_content_disposition
    assert nome_cd('attachment; filename="Aula.pdf"') == "Aula.pdf"
    assert nome_cd("attachment; filename*=UTF-8''Exerc%C3%ADcios.pdf") == "Exercícios.pdf"
    assert nome_cd("attachment") is None
    assert nome_cd(None) is None


def _resp(conteudo: bytes = b"", **headers: str) -> httpx.Response:
    return httpx.Response(200, content=conteudo, headers=headers)


def test_nome_arquivo_completa_extensao():
    cd = 'attachment; filename="L.pdf"'
    r = _resp(**{"content-type": "application/pdf", "content-disposition": cd})
    assert downloads.nome_arquivo("Leitura complementar", r) == "Leitura complementar.pdf"
    r2 = _resp(**{"content-type": "application/pdf"})
    assert downloads.nome_arquivo("Leitura", r2) == "Leitura.pdf"
    assert downloads.nome_arquivo("Aula 01.pdf", r2) == "Aula 01.pdf"
    assert downloads.nome_arquivo(None, r) == "L.pdf"


def test_salvar_sem_sobrescrever(tmp_path: Path):
    destino = tmp_path / "sub"
    p = [downloads.salvar_sem_sobrescrever(destino, "a.pdf", bytes([i])) for i in range(3)]
    assert [x.name for x in p] == ["a.pdf", "a (1).pdf", "a (2).pdf"]
    assert p[0].read_bytes() == b"\x00" and p[2].read_bytes() == b"\x02"
    s = [downloads.salvar_sem_sobrescrever(destino, "sem extensao", b"x") for _ in range(2)]
    assert [x.name for x in s] == ["sem extensao", "sem extensao (1)"]


def test_salvar_sem_sobrescrever_nao_sai_da_pasta(tmp_path: Path):
    p = downloads.salvar_sem_sobrescrever(tmp_path, "../../fora.txt", b"x")
    assert p.parent == tmp_path and p.name == "fora.txt"


def test_salvar_sem_nome_livre(tmp_path: Path, monkeypatch):
    def sempre_existe(*a, **k):
        raise FileExistsError

    monkeypatch.setattr("builtins.open", sempre_existe)
    with pytest.raises(SigaaError, match="nome livre"):
        downloads.salvar_sem_sobrescrever(tmp_path, "a.pdf", b"x")


def test_tipo_da_resposta():
    pdf = _resp(b"%PDF-1.4 ...", **{"content-type": "application/octet-stream"})
    assert downloads.eh_pdf(pdf.content)
    assert downloads.mime_de(pdf) == "application/pdf"
    assert downloads.extensao_de(pdf) == ".pdf"
    assert not downloads.eh_html(pdf)

    pagina = _resp(b"<html>erro</html>", **{"content-type": "text/html;charset=ISO-8859-1"})
    assert downloads.eh_html(pagina) and downloads.eh_pagina(pagina)
    assert downloads.mime_de(pagina) == "text/html"
    assert downloads.extensao_de(pagina) == ".html"

    anexo_html = _resp(
        b"<html></html>",
        **{"content-type": "text/html", "content-disposition": 'attachment; filename="a.html"'},
    )
    assert downloads.eh_anexo(anexo_html) and not downloads.eh_pagina(anexo_html)

    sem_tipo = _resp(b"  <html></html>")
    assert downloads.eh_html(sem_tipo)
    assert downloads.mime_de(_resp(b"x")) == "application/octet-stream"

    zip_cd = _resp(
        b"PK",
        **{
            "content-type": "application/x-foo",
            "content-disposition": 'attachment; filename="x.ZIP"',
        },
    )
    assert downloads.extensao_de(zip_cd) == ".zip"
    assert downloads.extensao_de(_resp(b"x", **{"content-type": "application/x-foo"})) == ".bin"


def test_pasta_padrao_e_destino(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    assert downloads.pasta_padrao("DIN00059") == tmp_path / "DIN00059"
    assert downloads.pasta_padrao("../x") == tmp_path / "x"
    assert downloads.pasta_destino(None, "documentos") == tmp_path / "documentos"
    assert downloads.pasta_destino(str(tmp_path / "outra"), "ignorada") == tmp_path / "outra"
    assert downloads.pasta_destino("~/x") == Path("~/x").expanduser()


def test_html_autonomo():
    html = downloads.html_autonomo(b"<html><head><title>t", "https://s/", "ISO-8859-1")
    assert html == b'<html><head><meta charset="ISO-8859-1"><base href="https://s/"><title>t'
    sem_head = downloads.html_autonomo(b"<p>x</p>", "https://s/", None)
    assert sem_head == b'<base href="https://s/"><p>x</p>'
    pronto = b'<head><meta charset="utf-8"><base href="https://o/"></head>'
    assert downloads.html_autonomo(pronto, "https://s/", "ISO-8859-1") == pronto


def test_texto_pdf():
    from tests.features.test_extensao import pdf_sintetico

    assert downloads.texto_pdf(pdf_sintetico("Carga   horaria:", "20 horas")) == (
        "Carga horaria: 20 horas"
    )
    assert downloads.texto_pdf(b"%PDF-1.4 lixo") == ""
    with pytest.raises(SigaaError, match=r"^Não li o PDF \(\w+\)\.$"):
        downloads.texto_pdf(b"%PDF-1.4 lixo", erro="Não li o PDF")
