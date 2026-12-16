"""Dossiê Eletrônico do Aluno: parser (HTML sintético) e fluxo no FakeSigaa."""

import json
import os

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import dossie

from ..fake_sigaa import FakeSigaa, make_client
from .portal_outros import html, interna, portal, rotas

VER_ARQUIVO = "/sigaa/verArquivo"


def _linha(nome: str, tipo: str, id_arquivo: str | None, classe: str = "linhaPar") -> str:
    icone = (
        f'<a href="{VER_ARQUIVO}?idArquivo={id_arquivo}&amp;key=abc{id_arquivo}" '
        'target="_blank" title="Visualizar Arquivo"><img src="/sigaa/img/view.gif" '
        'style="overflow: visible;"/></a>'
        if id_arquivo
        else ""
    )
    return (
        f'<tr class="{classe}"><td><img src="/sigaa/img/porta_arquivos/icones/pdf.png"/> '
        f"{nome}</td><td>{tipo}</td><td>{icone}</td></tr>"
    )


def _pagina(linhas: str) -> str:
    return interna(
        "Dossiê Eletrônico do Aluno",
        f"""<form action="/sigaa/ensino/discente/lista_documentos.jsf" enctype="multipart/form-data"
id="j_id_jsp_1_1" method="post" name="j_id_jsp_1_1">
<input name="j_id_jsp_1_1" type="hidden" value="j_id_jsp_1_1"/><br/>
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Arquivo<br/></div>
<table class="listagem"><caption>Documentos Digitalizados do Discente</caption>
<thead><tr><td>Documento</td><td>Tipo</td><td width="2%"></td></tr></thead>
<tbody>{linhas}</tbody></table><br/>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form>""",
    )


GRUPO = (
    '<tr><td class="subFormulario" colspan="3" style="background: #C8D5EC; font-weight: '
    'bold;">Dossiê Eletrônico</td></tr>'
)
DOSSIE = _pagina(
    GRUPO
    + _linha("FULANO FICTICIO dossie curso 2030.pdf", "Não Informado", "111")
    + _linha("Comprovante de residência.pdf", "Comprovante", "222", "linhaImpar")
    + '<tr><td class="subFormulario" colspan="3"><b>Outros</b></td></tr>'
    + _linha("Documento sem arquivo", "Declaração", None)
)
DOSSIE_VAZIO = _pagina(
    '<tr><td colspan="3" align="center"><i>Nenhum documento encontrado.</i></td></tr>'
)


# --------------------------------------------------------------------------- unitários


def test_parse_dossie_com_grupos_e_sem_urls():
    docs, msgs = dossie.parse_dossie(DOSSIE)
    assert msgs == []
    assert [(d.documento, d.tipo, d.categoria, d.tem_arquivo) for d in docs] == [
        ("FULANO FICTICIO dossie curso 2030.pdf", "Não Informado", "Dossiê Eletrônico", True),
        ("Comprovante de residência.pdf", "Comprovante", "Dossiê Eletrônico", True),
        ("Documento sem arquivo", "Declaração", "Outros", False),
    ]
    assert all(d.data is None and d.descricao is None for d in docs)
    # a URL com a chave de acesso nunca vai no retorno
    assert "key=" not in json.dumps([d.__dict__ for d in docs])


def test_parse_dossie_vazio_e_portal_com_ops():
    assert dossie.parse_dossie(DOSSIE_VAZIO) == ([], ["Nenhum documento encontrado."])
    docs, msgs = dossie.parse_dossie(portal("O discente não possui documentos."))
    assert docs == [] and msgs == ["Ops! O discente não possui documentos."]


def test_parse_dossie_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        dossie.parse_dossie(interna("Dossiê Eletrônico do Aluno", "<p>nada</p>"))


def test_parse_dossie_com_coluna_de_data():
    pagina = (
        _pagina("")
        .replace("<td>Tipo</td>", "<td>Tipo</td><td>Data</td><td>Descrição</td>")
        .replace(
            "<tbody></tbody>",
            '<tbody><tr class="linhaPar"><td>RG.pdf</td><td>Identidade</td><td>01/02/2030</td>'
            "<td>Cópia</td><td></td></tr></tbody>",
        )
    )
    (d,), _ = dossie.parse_dossie(pagina)
    assert (d.documento, d.data, d.descricao, d.tem_arquivo) == (
        "RG.pdf",
        "01/02/2030",
        "Cópia",
        False,
    )


# --------------------------------------------------------------------------- integração


def _rota_arquivo(req: httpx.Request, dados: dict):
    if req.method == "GET" and req.url.path == VER_ARQUIVO:
        if req.url.params.get("idArquivo") == "222":
            return httpx.Response(
                200,
                content=b"%PDF-1.4 ficticio",
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="arquivo.pdf"',
                },
            )
        return html(interna("Erro", '<ul class="erros"><li>Arquivo não encontrado.</li></ul>'))
    return None


@pytest.fixture
def fake():
    return FakeSigaa(rotas=[_rota_arquivo, *rotas({"Dossiê Eletrônico do Aluno": DOSSIE})])


async def test_listar_clica_no_menu(fake):
    c = make_client(fake)
    r = await dossie.listar(c)
    assert r["total"] == 3 and r["mensagens"] == []
    assert "form:dossie_eletronico_do_aluno" in fake.posts[-1][1]
    json.dumps(r)
    await c.aclose()


async def test_baixar_por_trecho_salva_sem_sobrescrever(fake, tmp_path):
    c = make_client(fake)
    r1 = await dossie.baixar(c, "residencia", str(tmp_path))
    r2 = await dossie.baixar(c, "Comprovante de residência.pdf", str(tmp_path))
    assert r1["documento"] == "Comprovante de residência.pdf"
    assert r1["mime"] == "application/pdf" and r1["tamanho"] == len(b"%PDF-1.4 ficticio")
    assert os.path.basename(r1["caminho"]) == "Comprovante de residência.pdf"
    assert os.path.basename(r2["caminho"]) == "Comprovante de residência (1).pdf"
    # posição na lista
    r3 = await dossie.baixar(c, "2", str(tmp_path))
    assert r3["documento"] == "Comprovante de residência.pdf"
    await c.aclose()


async def test_baixar_erros(fake, tmp_path):
    c = make_client(fake)
    with pytest.raises(SigaaError, match="ambíguo"):
        await dossie.baixar(c, ".pdf", str(tmp_path))
    with pytest.raises(SigaaError, match="não tem arquivo"):
        await dossie.baixar(c, "sem arquivo", str(tmp_path))
    with pytest.raises(SigaaError, match="Arquivo não encontrado"):
        await dossie.baixar(c, "FULANO", str(tmp_path))
    with pytest.raises(SigaaError, match="Nada corresponde"):
        await dossie.baixar(c, "histórico", str(tmp_path))
    assert list(tmp_path.iterdir()) == []
    await c.aclose()


async def test_baixar_dossie_vazio():
    fake = FakeSigaa(rotas=rotas({"Dossiê Eletrônico do Aluno": DOSSIE_VAZIO}))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="Nenhum documento encontrado"):
        await dossie.baixar(c, "x")
    await c.aclose()


async def test_ferramentas_pasta_padrao(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(app, "_client", make_client(fake))
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    app.invalidar_cache("dossie:")
    r = await dossie.documentos_dossie()
    assert r["total"] == 3
    r = await dossie.baixar_documento_dossie("residência")
    assert r["caminho"].startswith(str(tmp_path / "dossie"))
    r = await dossie.baixar_documento_dossie("nada disso")
    assert "erro" in r
