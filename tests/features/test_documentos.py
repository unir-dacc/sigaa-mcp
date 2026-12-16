"""Feature documentos: índices acadêmicos, histórico, atestado e declaração de vínculo.

HTML sintético com a mesma estrutura das páginas reais (veja docs/features/documentos.md).
"""

from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import documentos as doc

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
PDF = b"%PDF-1.4\n% documento ficticio\n%%EOF\n"


def pdf_com_texto(linhas: list[str]) -> bytes:
    """PDF sintético mínimo (uma página, Helvetica) com as ``linhas`` de texto."""
    texto = " ".join(
        f"({ln.replace(chr(92), chr(92) * 2).replace('(', chr(92) + '(').replace(')', chr(92) + ')')})"
        " Tj 0 -14 Td"
        for ln in linhas
    )
    stream = f"BT /F1 9 Tf 40 800 Td {texto} ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


#: Rodapé como o dos PDFs reais do SIGAA/UNIR (dados fictícios).
PDF_AUTENTICADO = pdf_com_texto(
    [
        "DECLARAÇÃO DE VÍNCULO - DOCUMENTO FICTÍCIO",
        "Para verificar a autenticidade deste documento acesse",
        "https://sigaa.exemplo.br/sigaa/public, informando a matrícula, data de",
        "emissão e o código de verificação: 12A3456B7C",
    ]
)


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f"{texto}</a></li>"
    )


PORTAL_DOCS = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<table><tr><td>
  <ul class="detalhes-usuario-indices">
    <li><abbr title="Índice de Eficiência Acadêmica">IEA</abbr>: 1.234</li>
  </ul></td></tr>
  <tr><td><a href="/sigaa/portal/discente/detalhar_indices">Detalhar índices</a></td></tr>
</table>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul>
    {_link("j_id_jsp_900_6", "Consultar Índices Acadêmicos")}
    {_link("j_id_jsp_900_7", "Emitir Atestado de Matrícula")}
    {_link("j_id_jsp_900_8", "Emitir Atestado de Matrícula para Período Suplementar")}
    {_link("j_id_jsp_900_9", "Emitir Histórico")}
    {_link("j_id_jsp_900_12", "Emitir Declaração de Vínculo")}
  </ul>
</form>
</body></html>
"""

CABECALHO_RELATORIO = """
<div id="relatorio-container">
<div id="relatorio-cabecalho">
  <div id="texto">Universidade Fictícia<br/>
  <span class="dataAtual"> Emitido em
      01/02/2026 10:30
  </span></div>
</div>
<div id="relatorio">
"""

INDICES = f"""
<html><head><title>SIGAA</title></head><body>
{CABECALHO_RELATORIO}
<table id="identificacao">
  <tr><th style="font-weight: bold">Período Letivo:</th><td> 2026.2</td>
      <th style="font-weight: bold">Nível:</th><td> GRADUAÇÃO</td></tr>
  <tr><th>Matrícula:</th><td> 00000000000</td><th>Vínculo:</th><td> </td></tr>
  <tr><th>Nome:</th><td colspan="3"> ALUNO FICTICIO</td></tr>
</table>
<h2 style="width: 100%">Índices Acadêmicos</h2>
<table class="tabelaRelatorio" width="100%">
<thead><tr><th align="left">Sigla</th><th align="left">Índice</th>
<th style="text-align: right">Valor</th></tr></thead>
<tbody>
<tr><td align="left">MC</td><td align="left">Média de Conclusão</td>
<td style="text-align: right">7.5000</td></tr>
<tr><td align="left">IRA</td><td align="left">Índice de Rendimento Acadêmico</td>
<td style="text-align: right">7.2500</td></tr>
<tr><td align="left">MCN</td><td align="left">Média de Conclusão Normalizada</td>
<td style="text-align: right">-0.5000</td></tr>
<tr><td align="left">IECHP</td><td align="left">Índice de Eficiência em Carga Horária por
Período</td><td style="text-align: right">1.0</td></tr>
<tr><td align="left">XYZ</td><td align="left">Índice Sem Valor</td>
<td style="text-align: right">--</td></tr>
</tbody></table>
<h2>Gráfico da Média de Conclusão Normalizada</h2>
<table width="100%"><tr><td><img src="/sigaa/cewolf?img=1"/></td><td>
  <table width="100%">
    <tr><td><strong>Média das MCs:</strong></td><td>7,0000</td></tr>
    <tr><td><strong>Maior MC:</strong></td><td>9,5000</td></tr>
  </table>
  <center>
    Você está entre as <strong><em>40,00%</em></strong>
    melhores MCs do seu curso.
  </center>
</td></tr></table>
<h2>Descrição dos Índices Acadêmicos</h2>
<table class="tabelaRelatorio" id="tabelaDescricao" width="100%"><tbody>
<tr><td align="left"><b>MC</b></td><td align="left">A Média de Conclusão (MC) é a média.</td></tr>
<tr><td align="left"><b>IRA</b></td><td align="left">O IRA é outra média.</td></tr>
</tbody></table>
<div id="autenticacao">
<h2>ATENÇÃO</h2>
<p>Para verificar a autenticidade deste documento acesse
<span class="autenticacao">https://sigaa.exemplo.br/sigaa/documentos/</span> informando o número
do documento <span class="autenticacao">123456</span>, a data de emissão e o código de verificação
<span class="autenticacao">abc123def0</span></p>
</div>
</div></div>
</body></html>
"""

ATESTADO = f"""
<html><head><link href="/sigaa/css/atestado_matricula.css" rel="stylesheet"/></head><body>
{CABECALHO_RELATORIO}
<h3>Atestado de Matrícula</h3>
<table id="identificacao"><tr><td>Período Letivo:</td><td><strong>2026.2</strong></td></tr></table>
<table id="matriculas"><tbody><tr><td class="codigo">TST00001</td></tr></tbody></table>
<div id="autenticacao">
<h4>ATENÇÃO</h4>
<p>Para verificar a autenticidade deste documento acesse
<span>https://sigaa.exemplo.br/sigaa/documentos/</span> informando a matrícula, a data de emissão e
o código de verificação <span>0f0f0f0f0f</span></p>
</div>
</div></div>
</body></html>
"""

INTERMEDIARIA = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<p>Seu documento foi gerado.</p>
<a href="/sigaa/documento/declaracao.pdf">Baixar PDF</a>
</body></html>
"""

COM_FORMULARIO = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="f" method="post" action="{PORTAL_PATH}">
  <select name="f:finalidade"><option value="1">Estágio</option></select>
  <input type="submit" value="Confirmar">
</form></body></html>
"""

COM_MENSAGEM = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="erros"><li>Não há matrículas no período.</li></ul></div>
</body></html>
"""


def _pdf_resp() -> httpx.Response:
    return httpx.Response(
        200,
        content=PDF,
        headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="historico_000.pdf"',
        },
    )


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(declaracao: str = INTERMEDIARIA, atestado: str = ATESTADO, pdf: bytes = PDF):
    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL_DOCS)
        if req.method == "GET" and path == "/sigaa/documento/declaracao.pdf":
            return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})
        if req.method == "GET" and path == "/sigaa/portal/discente/detalhar_indices":
            return _html(INDICES)
        if req.method == "POST" and path == PORTAL_PATH:
            if "form:j_id_jsp_900_6" in dados:
                return _html(INDICES)
            if "form:j_id_jsp_900_9" in dados:
                return _pdf_resp()
            if "form:j_id_jsp_900_7" in dados:
                return _html(atestado)
            if "form:j_id_jsp_900_12" in dados:
                return _html(declaracao)
        return None

    return [rota]


# --------------------------------------------------------------------------- unitários


def test_autenticacao_no_texto_do_pdf():
    a = doc.parse_autenticacao_pdf(PDF_AUTENTICADO)
    assert a is not None
    assert a.codigo_verificacao == "12A3456B7C"
    assert a.url_verificacao == "https://sigaa.exemplo.br/sigaa/public"
    assert a.numero_documento is None and a.emitido_em is None
    # sem código (ou PDF sem texto/corrompido): None, sem exceção
    assert doc.parse_autenticacao_pdf(pdf_com_texto(["Sem autenticação aqui"])) is None
    assert doc.parse_autenticacao_pdf(PDF) is None
    assert doc.parse_autenticacao_pdf(b"%PDF-1.4 lixo") is None


async def test_baixar_declaracao_pdf_com_autenticacao(tmp_path: Path):
    c = make_client(FakeSigaa(rotas=_rotas(pdf=PDF_AUTENTICADO)))
    r = await doc.baixar_documento(c, "declaracao_vinculo", "a declaração", str(tmp_path))
    assert r.mime == "application/pdf"
    assert r.autenticacao.codigo_verificacao == "12A3456B7C"
    await c.aclose()


def test_parse_indices():
    r = doc.parse_indices(INDICES)
    assert r.periodo == "2026.2"
    assert r.nivel == "GRADUAÇÃO"
    siglas = [i.sigla for i in r.indices]
    assert siglas == ["MC", "IRA", "MCN", "IECHP", "XYZ"]
    mc = r.indices[0]
    assert mc.nome == "Média de Conclusão"
    assert mc.valor == 7.5 and mc.valor_texto == "7.5000"
    assert mc.descricao.startswith("A Média de Conclusão")
    assert r.indices[2].valor == -0.5
    assert r.indices[3].nome == "Índice de Eficiência em Carga Horária por Período"
    assert r.indices[4].valor is None and r.indices[4].descricao is None
    assert r.estatisticas == {"Média das MCs": 7.0, "Maior MC": 9.5}
    assert r.posicao == ["Você está entre as 40,00% melhores MCs do seu curso."]
    assert r.autenticacao.codigo_verificacao == "abc123def0"
    assert r.autenticacao.numero_documento == "123456"
    assert r.autenticacao.url_verificacao == "https://sigaa.exemplo.br/sigaa/documentos/"
    assert r.autenticacao.emitido_em == "01/02/2026 10:30"


def test_parse_indices_sem_tabela():
    assert doc.parse_indices(COM_MENSAGEM).mensagens == ["Não há matrículas no período."]
    with pytest.raises(SigaaError, match="layout"):
        doc.parse_indices("<html><body><p>nada</p></body></html>")


def test_parse_autenticacao_atestado():
    a = doc.parse_autenticacao(ATESTADO)
    assert a.codigo_verificacao == "0f0f0f0f0f"
    assert a.numero_documento is None
    assert a.emitido_em == "01/02/2026 10:30"
    assert doc.parse_autenticacao("<html><body></body></html>") is None


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("7.1234", 7.1234),
        ("7,5", 7.5),
        ("1.234,5", 1234.5),
        ("40%", 40.0),
        ("--", None),
        ("", None),
    ],
)
def test_numero(texto, esperado):
    assert doc._numero(texto) == esperado


def test_html_autonomo():
    html = doc._html_autonomo(b"<html><head><title>t", "https://s/", "ISO-8859-1")
    assert html.startswith(b'<html><head><meta charset="ISO-8859-1"><base href="https://s/">')
    assert (
        doc._html_autonomo(b"<p>x</p>", "https://s/", None) == b'<base href="https://s/"><p>x</p>'
    )
    ja = b'<head><meta charset="utf-8"><base href="x">'
    assert doc._html_autonomo(ja, "https://s/", "ISO-8859-1") == ja


# --------------------------------------------------------------------------- integração


async def test_indices_via_menu():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    html = await doc.html_indices(c)
    assert doc.parse_indices(html).indices[0].sigla == "MC"
    assert any("form:j_id_jsp_900_6" in d for _, d in fake.posts)
    await c.aclose()


async def test_baixar_historico_pdf_direto(tmp_path: Path):
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await doc.baixar_documento(c, "historico", "o histórico", str(tmp_path))
    assert r.mime == "application/pdf"
    assert r.tamanho == len(PDF)
    caminho = Path(r.caminho)
    assert caminho.parent == tmp_path
    assert caminho.name.startswith("historico_") and caminho.suffix == ".pdf"
    assert caminho.read_bytes().startswith(b"%PDF")
    assert r.autenticacao is None
    assert any("form:j_id_jsp_900_9" in d for _, d in fake.posts)
    # segunda emissão no mesmo dia não sobrescreve
    r2 = await doc.baixar_documento(c, "historico", "o histórico", str(tmp_path))
    assert r2.caminho != r.caminho and Path(r2.caminho).name.endswith(" (1).pdf")
    assert len(list(tmp_path.iterdir())) == 2
    await c.aclose()


async def test_baixar_declaracao_via_pagina_intermediaria(tmp_path: Path):
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await doc.baixar_documento(c, "declaracao_vinculo", "a declaração", str(tmp_path))
    assert r.mime == "application/pdf"
    assert Path(r.caminho).read_bytes() == PDF
    await c.aclose()


async def test_baixar_atestado_html_com_autenticacao(tmp_path: Path):
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await doc.baixar_documento(c, "atestado_matricula", "o atestado", str(tmp_path))
    assert r.mime == "text/html"
    assert r.caminho.endswith(".html")
    assert r.autenticacao.codigo_verificacao == "0f0f0f0f0f"
    salvo = Path(r.caminho).read_text(encoding="utf-8")
    assert (
        '<meta charset="utf-8"><base href="https://sigaa.unir.br/">' in salvo
        and "Atestado de Matrícula" in salvo
    )
    # o link "para Período Suplementar" não pode ser confundido com o principal
    assert not any("form:j_id_jsp_900_8" in d for _, d in fake.posts)
    await c.aclose()


async def test_emissao_que_pede_formulario_nao_e_suportada(tmp_path: Path):
    fake = FakeSigaa(rotas=_rotas(declaracao=COM_FORMULARIO))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="formulário"):
        await doc.baixar_documento(c, "declaracao_vinculo", "a declaração", str(tmp_path))
    assert list(tmp_path.iterdir()) == []
    # nada foi enviado além do clique no menu
    assert not any("f:finalidade" in d for _, d in fake.posts)
    await c.aclose()


async def test_emissao_com_mensagem_do_sigaa(tmp_path: Path):
    fake = FakeSigaa(rotas=_rotas(atestado=COM_MENSAGEM))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="Não há matrículas"):
        await doc.baixar_documento(c, "atestado_matricula", "o atestado", str(tmp_path))
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    monkeypatch.setattr(app, "_client", c)
    app.invalidar_cache("documentos:")
    yield fake
    app.invalidar_cache("documentos:")


async def test_ferramentas(cliente_falso, tmp_path: Path, monkeypatch):
    r = await doc.indices_academicos()
    assert r["periodo"] == "2026.2" and r["indices"][0]["valor"] == 7.5
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    h = await doc.baixar_historico()
    assert Path(h["caminho"]).parent == tmp_path / "documentos"
    assert h["mime"] == "application/pdf"
    a = await doc.baixar_atestado_matricula(pasta=str(tmp_path / "outra"))
    assert a["autenticacao"]["codigo_verificacao"] == "0f0f0f0f0f"
    d = await doc.baixar_declaracao_vinculo(pasta=str(tmp_path))
    assert d["caminho"].endswith(".pdf")


async def test_ferramenta_erro_legivel(monkeypatch, tmp_path: Path):
    def portal_sem_links(req, dados):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            html = fx.PORTAL.replace("Emitir Histórico", "Outro item")
            return httpx.Response(200, text=html)

    c = make_client(FakeSigaa(rotas=[portal_sem_links]))
    monkeypatch.setattr(app, "_client", c)
    r = await doc.baixar_historico(pasta=str(tmp_path))
    assert "erro" in r and "Emitir Histórico" in r["erro"]


async def test_timeout_estendido_e_restaurado():
    vistos = []

    def espia(req, dados):
        vistos.append(req.extensions["timeout"]["read"])

    c = make_client(FakeSigaa(rotas=[espia, *_rotas()]))
    antes = c._http.timeout
    await doc.html_indices(c)
    assert vistos[-1] == doc.TIMEOUT_INDICES  # o clique nos índices usou o timeout longo
    assert vistos[0] == antes.read  # o portal, não
    assert c._http.timeout == antes
    await c.aclose()


async def test_ferramenta_timeout_vira_erro_legivel(monkeypatch):
    def lento(req, dados):
        if "form:j_id_jsp_900_6" in dados:
            raise httpx.ReadTimeout("lento", request=req)

    c = make_client(FakeSigaa(rotas=[lento, *_rotas()]))
    monkeypatch.setattr(app, "_client", c)
    r = await doc.indices_academicos(atualizar=True)
    assert r == {"erro": "O SIGAA demorou demais para responder; tente novamente mais tarde."}
    assert c._http.timeout.read != doc.TIMEOUT_INDICES  # restaurado mesmo com erro
    app.invalidar_cache("documentos:")
