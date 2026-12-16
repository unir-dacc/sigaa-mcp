"""Diploma digital, aptos a colar grau, pós-TCC e produções acadêmicas: parsers e fluxo no
FakeSigaa. HTML sintético com a estrutura real (docs/features/diploma.md); a conta usada no
mapeamento não tinha diploma, lista de concluintes nem produções, então as páginas com dados
seguem o padrão ``table.listagem`` das páginas vazias e os parsers leem os cabeçalhos
dinamicamente."""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import _consultas_portal as cp
from sigaa_mcp.features import diploma as dp

from ..fake_sigaa import FakeSigaa, make_client
from . import sintetico_consultas as sc

FORM_DIPLOMA = (
    '<form id="form" name="form" method="post" action="/sigaa/diplomas/diploma_digital/lista.jsf">'
    '<input type="hidden" name="form" value="form" />'
    '<div class="infoAltRem"><img src="/sigaa/img/view.gif" />: Visualizar Diploma</div>{}'
    '<input type="hidden" name="javax.faces.ViewState" value="j_id3" /></form>'
)

DIPLOMA_VAZIO = sc.interna(
    "Registros de Diplomas Digitais Emitidos pela Instituição",
    FORM_DIPLOMA.format(
        '<table class="listagem" id="listagem"><caption>Diploma Digital Válido</caption>'
        '<tr><td style="font-style: italic; text-align:center">Nenhum diploma digital '
        "encontrado.</td></tr></table>"
    ),
)

DIPLOMA = sc.interna(
    "Registros de Diplomas Digitais Emitidos pela Instituição",
    FORM_DIPLOMA.format(
        '<table class="listagem" id="listagem"><caption>Diploma Digital Válido</caption>'
        "<thead><tr><th>Matrícula</th><th>Curso</th><th>Data de Colação</th>"
        "<th>Número do Registro</th><th></th></tr></thead><tbody>"
        '<tr class="linhaPar"><td>209900001</td><td>CURSO FICTÍCIO</td><td>01/02/2031</td>'
        "<td>REG-0001</td><td>"
        + sc.link("visualizarDiploma", '<img src="/sigaa/img/view.gif" title="Visualizar"/>')
        + "</td></tr></tbody></table>"
        '<p><a href="https://diplomas.exemplo.br/verificar">Verificar autenticidade</a></p>'
    ),
)

APTOS = sc.interna(
    "Alunos Aptos a Colar Grau",
    """<table class="listagem"><caption>Concluintes (3)</caption><thead><tr><th>Matrícula</th>
<th>Nome</th><th>Curso</th></tr></thead><tbody>
<tr class="linhaPar"><td>209900001</td><td>BELTRANO FICTÍCIO</td><td>CURSO FICTÍCIO</td></tr>
<tr class="linhaImpar"><td>209900002</td><td>Fulana de Tal Ficticia</td><td>CURSO FICTÍCIO</td></tr>
<tr class="linhaPar"><td>209900003</td><td>CICRANO FICTÍCIO</td><td>CURSO FICTÍCIO</td></tr>
</tbody></table>""",
)

APTOS_FORM = sc.interna(
    "Alunos Aptos a Colar Grau",
    """<form id="formConcluintes" method="post" action="/sigaa/graduacao/concluintes/lista.jsf">
<input type="hidden" name="formConcluintes" value="formConcluintes" />
<table class="formulario"><tr><th>Curso:</th><td><select name="formConcluintes:curso">
<option value="0">-- SELECIONE --</option><option value="11">CURSO FICTÍCIO A</option>
<option value="12">OUTRO CURSO FICTÍCIO</option></select></td></tr>
<tfoot><tr><td><input type="submit" name="formConcluintes:buscar" value="Buscar" />
<input type="submit" name="formConcluintes:cancelar" value="Cancelar" /></td></tr></tfoot>
</table><input type="hidden" name="javax.faces.ViewState" value="j_id5" /></form>""",
)

OPS_APTOS = [
    (
        "Apenas é possível acessar a funcionalidade caso a lista tenha sido divulgada/enviada "
        "pelo órgão responsável."
    ),
    "Não está no período de divulgação da lista de concluíntes para este Ano-Período.",
]
OPS_TCC = (
    "Não está no Período Oficial de Implantação do Fluxo de Acompanhar Procedimentos de "
    "Trabalho de Conclusão de Curso."
)
#: Como ``parsers.extract_messages`` devolve os itens do alerta "Ops!" do portal beta.
MSG_APTOS = ["Ops! " + m for m in OPS_APTOS]
MSG_TCC = "Ops! " + OPS_TCC

TCC = sc.interna(
    "Acompanhar Procedimentos após Defesa de TCC",
    """<table class="visualizacao"><tr><th>Matrícula:</th><td>209900001</td></tr>
<tr><th>Discente:</th><td>FULANA DE TAL FICTÍCIA</td></tr>
<tr><th>Título do Trabalho:</th><td>Um estudo fictício</td></tr></table>
<table class="listagem"><caption>Etapas</caption><thead><tr><th>Etapa</th><th>Data</th>
<th>Situação</th></tr></thead><tbody><tr class="linhaPar"><td>Entrega da versão final</td>
<td>10/03/2031</td><td>PENDENTE</td></tr></tbody></table>""",
)


def _producoes(linhas: str, n: int) -> str:
    return sc.interna(
        "Emissão de Termos de Autorização de Produções Acadêmicas",
        f"""<div class="descricaoOperacao"><p>Caro Discente,</p><ul><li>
<a href="http://ri.exemplo.br" target="_blanck">http://ri.exemplo.br</a></li></ul></div>
<form id="formListaTermosAutorizacaoPublicacoes" method="post"
 action="/sigaa/biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsf">
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Termo de Autorização
<img src="/sigaa/img/check.png"/>: Assinar Termo de Autorização</div>
<table class="listagem" style="width: 100%;"><caption>Produções Acadêmicas ( {n} )</caption>
{linhas}<tfoot><tr><td colspan="7"><input type="submit" value="Cancelar"
 name="formListaTermosAutorizacaoPublicacoes:btcancelar"/></td></tr></tfoot></table></form>""",
    )


PRODUCOES_VAZIO = _producoes(
    '<tr><td colspan="6" style="text-align: center; color: red;">Não existem Publicações '
    "Acadêmicas</td></tr>",
    0,
)
PRODUCOES = _producoes(
    "<thead><tr><th>Título</th><th>Tipo</th><th>Ano</th><th></th><th></th></tr></thead>"
    '<tr class="linhaPar"><td>Um TCC fictício</td><td>TCC</td><td>2031</td><td>'
    + sc.link("ver", '<img src="/sigaa/img/view.gif" title="Visualizar Termo de Autorização"/>')
    + "</td><td>"
    + sc.link("assinar", '<img src="/sigaa/img/check.png" title="Assinar Termo de Autorização"/>')
    + "</td></tr>",
    1,
)

# --------------------------------------------------------------------------- unitários


def test_mensagens_le_alerta_ops_real_sem_aviso_global():
    html = sc.portal(OPS_APTOS)
    assert cp.mensagens(html) == MSG_APTOS
    assert cp.eh_portal(html)
    assert not cp.eh_portal(DIPLOMA_VAZIO)


def test_parse_diploma_vazio():
    d, links = dp.parse_diploma_digital(DIPLOMA_VAZIO)
    assert d.disponivel is False and d.diplomas == [] and links == []
    assert d.mensagens == ["Nenhum diploma digital encontrado."]


def test_parse_diploma_com_dados_sem_matricula():
    d, (link,) = dp.parse_diploma_digital(DIPLOMA)
    assert d.disponivel is True
    (dip,) = d.diplomas
    assert dip.pode_visualizar
    assert dip.campos == {
        "Curso": "CURSO FICTÍCIO",
        "Data de Colação": "01/02/2031",
        "Número do Registro": "REG-0001",
    }
    assert "visualizarDiploma" in link["onclick"]
    assert d.links_verificacao == [
        {"titulo": "Verificar autenticidade", "url": "https://diplomas.exemplo.br/verificar"}
    ]


def test_parse_diploma_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        dp.parse_diploma_digital(sc.interna("Outra", "<p>nada</p>"))


def test_nome_estudante():
    assert dp.nome_estudante(sc.portal()) == sc.NOME_ESTUDANTE
    assert dp.nome_estudante("<html><body></body></html>") is None


def test_parse_aptos_fora_do_periodo():
    r = dp.parse_aptos(sc.portal(OPS_APTOS), sc.NOME_ESTUDANTE)
    assert r == {
        "divulgada": False,
        "na_lista": None,
        "total_na_lista": None,
        "mensagens": MSG_APTOS,
    }


def test_parse_aptos_so_contagem_e_presenca():
    r = dp.parse_aptos(APTOS, sc.NOME_ESTUDANTE)
    assert r["divulgada"] is True and r["na_lista"] is True and r["total_na_lista"] == 3
    assert dp.parse_aptos(APTOS, "OUTRA PESSOA")["na_lista"] is False
    assert dp.parse_aptos(APTOS, None)["na_lista"] is None
    texto = json.dumps(r, ensure_ascii=False)
    assert "FICTÍCIO" not in texto and "2099" not in texto  # nenhum nome/matrícula


def test_parse_pos_tcc():
    assert dp.parse_pagina_generica(sc.portal(OPS_TCC)) == {
        "disponivel": False,
        "mensagens": [MSG_TCC],
    }
    r = dp.parse_pagina_generica(TCC)
    assert r["disponivel"] and r["titulo"] == "Acompanhar Procedimentos após Defesa de TCC"
    assert r["dados"] == {"Título do Trabalho": "Um estudo fictício"}  # sem matrícula/nome
    assert r["tabelas"] == [
        {
            "titulo": "Etapas",
            "linhas": [
                {"Etapa": "Entrega da versão final", "Data": "10/03/2031", "Situação": "PENDENTE"}
            ],
        }
    ]


def test_parse_producoes():
    p = dp.parse_producoes(PRODUCOES_VAZIO)
    assert (p.total, p.producoes, p.repositorio) == (0, [], "http://ri.exemplo.br")
    assert p.mensagens == ["Não existem Publicações Acadêmicas"]
    p = dp.parse_producoes(PRODUCOES)
    assert p.total == 1
    (prod,) = p.producoes
    assert prod.campos == {"Título": "Um TCC fictício", "Tipo": "TCC", "Ano": "2031"}
    assert prod.acoes_disponiveis == [
        "Assinar Termo de Autorização",
        "Visualizar Termo de Autorização",
    ]


# --------------------------------------------------------------------------- integração


async def test_buscar_diploma_vazio_e_pos_tcc():
    fake = FakeSigaa(rotas=sc.rotas({"diploma": DIPLOMA_VAZIO, "tcc": sc.portal(OPS_TCC)}))
    c = make_client(fake)
    d = await dp.buscar_diploma(c)
    assert d.disponivel is False
    r = await dp.buscar_pos_tcc(c)
    assert r == {"disponivel": False, "mensagens": [MSG_TCC]}
    cliques = [d for p, d in fake.posts if p == sc.PORTAL_PATH]
    assert [f"form:{sc.JID['diploma']}" in d for d in cliques] == [True, False]
    await c.aclose()


async def test_baixar_diploma_salva_pdf_sem_sobrescrever(tmp_path):
    pdf = b"%PDF-1.4 diploma ficticio"

    def visualizar(req, dados):
        assert "form:visualizarDiploma" in dados
        return httpx.Response(
            200,
            content=pdf,
            headers={
                "content-type": "application/pdf",
                "content-disposition": 'attachment; filename="diploma.pdf"',
            },
        )

    fake = FakeSigaa(
        rotas=sc.rotas(
            {"diploma": DIPLOMA}, {"/sigaa/diplomas/diploma_digital/lista.jsf": visualizar}
        )
    )
    c = make_client(fake)
    r1 = await dp.baixar_diploma(c, 1, str(tmp_path))
    r2 = await dp.baixar_diploma(c, 1, str(tmp_path))
    assert r1.caminho.endswith("diploma.pdf") and r2.caminho.endswith("diploma (1).pdf")
    assert r1.mime == "application/pdf" and r1.tamanho == len(pdf)
    assert r1.diploma["Número do Registro"] == "REG-0001"
    with pytest.raises(SigaaError, match="Índice inválido"):
        await dp.baixar_diploma(c, 2, str(tmp_path))
    await c.aclose()


async def test_baixar_diploma_sem_diploma(tmp_path):
    fake = FakeSigaa(rotas=sc.rotas({"diploma": DIPLOMA_VAZIO}))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="Nenhum diploma digital encontrado"):
        await dp.baixar_diploma(c, 1, str(tmp_path))
    assert list(tmp_path.iterdir()) == []
    await c.aclose()


async def test_buscar_aptos_lista_e_formulario_de_curso():
    def lista(req, dados):
        assert dados["formConcluintes:curso"] == "12"
        assert dados["formConcluintes:buscar"] == "Buscar"
        assert "formConcluintes:cancelar" not in dados
        return APTOS

    fake = FakeSigaa(
        rotas=sc.rotas({"aptos": APTOS_FORM}, {"/sigaa/graduacao/concluintes/lista.jsf": lista})
    )
    c = make_client(fake)
    r = await dp.buscar_aptos(c)
    assert r["precisa_curso"] and r["cursos"] == ["CURSO FICTÍCIO A", "OUTRO CURSO FICTÍCIO"]
    r = await dp.buscar_aptos(c, "outro curso")
    assert r["na_lista"] is True and r["total_na_lista"] == 3
    assert r["curso"] == "OUTRO CURSO FICTÍCIO"
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(
        rotas=sc.rotas(
            {
                "diploma": DIPLOMA_VAZIO,
                "aptos": sc.portal(OPS_APTOS, "j_id30"),
                "tcc": TCC,
                "termo": PRODUCOES,
            }
        )
    )
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("diploma:")
    yield fake
    app.invalidar_cache("diploma:")


async def test_ferramentas(cliente_falso, tmp_path):
    r = await dp.diploma_digital()
    assert r["disponivel"] is False and r["mensagens"] == ["Nenhum diploma digital encontrado."]
    r = await dp.aptos_colar_grau()
    assert r["divulgada"] is False and r["mensagens"] == MSG_APTOS
    r = await dp.procedimentos_pos_tcc()
    assert r["tabelas"][0]["linhas"][0]["Situação"] == "PENDENTE"
    r = await dp.producoes_academicas()
    assert r["total"] == 1 and r["producoes"][0]["campos"]["Tipo"] == "TCC"
    # o ícone "Assinar" nunca é clicado
    assert not any("form:assinar" in d for _, d in cliente_falso.posts)
    n = len(cliente_falso.posts)
    await dp.producoes_academicas()  # cache
    assert len(cliente_falso.posts) == n
    r = await dp.baixar_diploma_digital(pasta=str(tmp_path))
    assert set(r) == {"erro"} and "Nenhum diploma" in r["erro"]
