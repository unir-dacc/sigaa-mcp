"""Mobilidade (editais e inscrições): parsers e fluxo no FakeSigaa. HTML sintético com a
estrutura real (docs/features/mobilidade.md). A conta do mapeamento não tinha editais nem
inscrições: as listas com dados seguem o padrão ``table.listagem`` e o parser lê os
cabeçalhos dinamicamente."""

import json

import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import mobilidade as mb

from ..fake_sigaa import FakeSigaa, make_client
from . import sintetico_consultas as sc

URL_EDITAIS = "/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf"
URL_INSCRICOES = "/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf"
NAO_ENCONTRADO = "Não foram encontrados resultados para a busca com estes parâmetros."
OPS_NAO_ENCONTRADO = "Ops! " + NAO_ENCONTRADO  # como parsers.extract_messages devolve
TIPOS = """<option value="-1">-- SELECIONE --</option>
<option value="1">MOBILIDADE INTERNACIONAL - ESTUDANTES DESTA IES</option>
<option value="2">MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</option>"""


def _editais(tabela: str = "", ops: str = "", viewstate: str = "j_id2") -> str:
    return sc.interna(
        "Realizar Inscrição",
        f"""<div class="descricaoOperacao"><p>Caro Usuário,</p></div>
<form id="formListaEditais" name="formListaEditais" method="post" action="{URL_EDITAIS}">
<input type="hidden" name="formListaEditais" value="formListaEditais" />
<table class="formulario"><caption>Filtrar Editais de Moblidade</caption><tbody>
<tr><td><input type="checkbox" class="noborder" id="formListaEditais:checkPrograma"
 name="formListaEditais:checkPrograma" /></td><td>Programa de Mobilidade:</td>
<td><select id="formListaEditais:nivelTurma" name="formListaEditais:nivelTurma">
<option value="-1">-- SELECIONE --</option></select></td></tr>
<tr><td><input type="checkbox" id="formListaEditais:checkTipo" name="formListaEditais:checkTipo"/>
</td><td>Tipo de Mobilidade:</td><td><select id="formListaEditais:tipoMobilidade"
 name="formListaEditais:tipoMobilidade">{TIPOS}</select></td></tr>
<tr><td><input type="checkbox" checked="checked" id="formListaEditais:chkAno"
 name="formListaEditais:chkAno" /></td><td>Ano:</td><td><input type="text"
 id="formListaEditais:filtroAno" name="formListaEditais:filtroAno" value="2030" /></td></tr>
</tbody><tfoot><tr><td colspan="3">
<input type="submit" id="formListaEditais:buscarEdital" name="formListaEditais:buscarEdital"
 value="Buscar" /><input type="submit" id="formListaEditais:CancelarBusca"
 name="formListaEditais:CancelarBusca" value="Cancelar" /></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" /></form>
<form id="j_id_jsp_1_22" method="post" action="{URL_EDITAIS}">
<center><div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Edital
<img src="/sigaa/img/seta.gif"/>: Realizar Inscrição</div></center>{tabela}
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" /></form>""",
        ops=ops,
    )


TABELA_EDITAIS = (
    '<table class="listagem"><caption>Editais Encontrados (1)</caption><thead><tr>'
    "<th>Edital</th><th>Tipo de Mobilidade</th><th>Período de Inscrição</th><th></th><th></th>"
    '</tr></thead><tbody><tr class="linhaPar"><td>Edital Fictício 01/2030</td>'
    "<td>MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</td><td>01/03/2030 a 31/03/2030</td><td>"
    + sc.link("ver", '<img src="/sigaa/img/view.gif" title="Visualizar Edital"/>', "j_id_jsp_1_22")
    + "</td><td>"
    + sc.link("inscrever", '<img src="/sigaa/img/seta.gif" title="Realizar Inscrição"/>')
    + "</td></tr></tbody></table>"
)


def _inscricoes(tabela: str = "", ops: str = "", viewstate: str = "j_id9") -> str:
    return sc.interna(
        "Visualizar Inscrição/Processo de Mobilidade",
        f"""<form id="busca" name="busca" method="post" action="{URL_INSCRICOES}">
<input type="hidden" name="busca" value="busca" />
<table class="formulario"><caption>Informe os Critérios de Busca</caption><tbody>
<tr><td><input class="noborder" id="busca:filtrarPrograma" name="busca:filtrarPrograma"
 type="checkbox"/></td><td>Programa de Mobilidade:</td><td><select id="busca:programa"
 name="busca:programa"><option value="">-- SELECIONE --</option></select></td></tr>
<tr><td><input id="busca:filtrarTipo" name="busca:filtrarTipo" type="checkbox"/></td>
<td>Tipo de Mobilidade:</td><td><select id="busca:tipo" name="busca:tipo">
<option value="">-- SELECIONE --</option>
<option value="1">MOBILIDADE INTERNACIONAL - ESTUDANTES DESTA IES</option>
<option value="2">MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</option></select></td></tr>
<tr><td><input id="busca:filtrarStatus" name="busca:filtrarStatus" type="checkbox"/></td>
<td>Status da Inscrição:</td><td><select id="busca:status" name="busca:status">
<option value="">-- SELECIONE --</option><option value="1">INSCRIÇÃO SUBMETIDA</option>
<option value="2">INSCRIÇÃO DEFERIDA</option><option value="6">CANDIDATO SELECIONADO</option>
</select></td></tr>
<tr><td><input id="busca:filtrarAno" name="busca:filtrarAno" type="checkbox"/></td>
<td>Ano:</td><td><input id="busca:filtroAno" name="busca:filtroAno" type="text"/></td></tr>
</tbody><tfoot><tr><td colspan="3"><input id="busca:buscarInscricoes"
 name="busca:buscarInscricoes" type="submit" value="Buscar"/><input id="busca:CancelarBusca"
 name="busca:CancelarBusca" type="submit" value="Cancelar"/></td></tr></tfoot></table>{tabela}
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" /></form>""",
        ops=ops,
    )


TABELA_INSCRICOES = """<table class="listagem"><caption>Inscrições Encontradas (1)</caption>
<thead><tr><th>Discente</th><th>Edital</th><th>Instituição de Destino</th><th>Status</th>
<th></th></tr></thead><tbody><tr class="linhaPar"><td>FULANA DE TAL FICTÍCIA</td>
<td>Edital Fictício 02/2029</td><td>UNIVERSIDADE FICTÍCIA</td><td>INSCRIÇÃO DEFERIDA</td>
<td></td></tr></tbody></table>"""

# --------------------------------------------------------------------------- unitários


def test_parse_lista_vazia_e_com_dados():
    assert mb.parse_lista(_editais(ops=NAO_ENCONTRADO)) == ([], [OPS_NAO_ENCONTRADO])
    itens, msgs = mb.parse_lista(_editais(TABELA_EDITAIS))
    assert msgs == []
    assert itens == [
        {
            "Edital": "Edital Fictício 01/2030",
            "Tipo de Mobilidade": "MOBILIDADE NACIONAL - ESTUDANTES DESTA IES",
            "Período de Inscrição": "01/03/2030 a 31/03/2030",
        }
    ]
    itens, _ = mb.parse_lista(_inscricoes(TABELA_INSCRICOES))
    assert itens == [
        {
            "Edital": "Edital Fictício 02/2029",
            "Instituição de Destino": "UNIVERSIDADE FICTÍCIA",
            "Status": "INSCRIÇÃO DEFERIDA",
        }
    ]


def test_parse_lista_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        mb.parse_lista(sc.interna("Outra", "<p>nada</p>"))


# --------------------------------------------------------------------------- integração


async def test_editais_ano_atual_sem_busca():
    fake = FakeSigaa(rotas=sc.rotas({"realizar_inscricao": _editais(ops=NAO_ENCONTRADO)}))
    c = make_client(fake)
    r = await mb.buscar_editais(c)
    assert (r.itens, r.mensagens, r.filtros) == ([], [OPS_NAO_ENCONTRADO], {})
    assert [p for p, _ in fake.posts if "logar" not in p] == [sc.PORTAL_PATH]
    await c.aclose()


async def test_editais_com_filtros_envia_busca_e_nunca_inscreve():
    def busca(req, dados):
        assert dados["formListaEditais:chkAno"] == "on"
        assert dados["formListaEditais:filtroAno"] == "2029"
        assert dados["formListaEditais:checkTipo"] == "on"
        assert dados["formListaEditais:tipoMobilidade"] == "2"  # "nacional", não "internacional"
        assert dados["formListaEditais:buscarEdital"] == "Buscar"
        assert "formListaEditais:CancelarBusca" not in dados
        return _editais(TABELA_EDITAIS, viewstate="j_id3")

    fake = FakeSigaa(rotas=sc.rotas({"realizar_inscricao": _editais()}, {URL_EDITAIS: busca}))
    c = make_client(fake)
    r = await mb.buscar_editais(c, 2029, "nacional")
    assert r.filtros == {"ano": "2029", "tipo": "MOBILIDADE NACIONAL - ESTUDANTES DESTA IES"}
    assert r.itens[0]["Edital"] == "Edital Fictício 01/2030"
    assert not any("form:inscrever" in d for _, d in fake.posts)
    with pytest.raises(SigaaError, match="Ano inválido"):
        await mb.buscar_editais(c, "30")
    await c.aclose()


async def test_inscricoes_sem_filtro_consulta_cada_tipo():
    vistos = []

    def busca(req, dados):
        vistos.append((dados.get("busca:filtrarTipo"), dados.get("busca:tipo")))
        assert dados["busca:buscarInscricoes"] == "Buscar"
        assert "busca:filtrarAno" not in dados and "busca:CancelarBusca" not in dados
        if dados["busca:tipo"] == "1":
            return _inscricoes(TABELA_INSCRICOES, viewstate="j_id10")
        assert dados["javax.faces.ViewState"] == "j_id10"  # ViewState da resposta anterior
        return _inscricoes(ops=NAO_ENCONTRADO, viewstate="j_id11")

    fake = FakeSigaa(rotas=sc.rotas({"ver_inscricao": _inscricoes()}, {URL_INSCRICOES: busca}))
    c = make_client(fake)
    r = await mb.buscar_inscricoes(c)
    assert vistos == [("on", "1"), ("on", "2")]
    (item,) = r.itens
    assert item["Status"] == "INSCRIÇÃO DEFERIDA"
    assert item["Tipo de Mobilidade"] == "MOBILIDADE INTERNACIONAL - ESTUDANTES DESTA IES"
    assert r.mensagens == []  # o "não encontrado" do 2º tipo não vale
    assert "FULANA" not in json.dumps(mb.to_dict(r), ensure_ascii=False)
    await c.aclose()


async def test_inscricoes_com_ano_e_status():
    def busca(req, dados):
        assert (dados["busca:filtrarAno"], dados["busca:filtroAno"]) == ("on", "2029")
        assert (dados["busca:filtrarStatus"], dados["busca:status"]) == ("on", "6")
        assert "busca:filtrarTipo" not in dados
        return _inscricoes(ops=NAO_ENCONTRADO)

    fake = FakeSigaa(rotas=sc.rotas({"ver_inscricao": _inscricoes()}, {URL_INSCRICOES: busca}))
    c = make_client(fake)
    r = await mb.buscar_inscricoes(c, 2029, status="selecionado")
    assert r.itens == [] and r.mensagens == [OPS_NAO_ENCONTRADO]
    assert r.filtros == {"ano": "2029", "status": "CANDIDATO SELECIONADO"}
    await c.aclose()


async def test_pagina_volta_ao_portal_vira_erro():
    fake = FakeSigaa(rotas=sc.rotas({"ver_inscricao": sc.portal("Acesso não permitido.")}))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="Acesso não permitido"):
        await mb.buscar_inscricoes(c)
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(
        rotas=sc.rotas(
            {
                "realizar_inscricao": _editais(TABELA_EDITAIS),
                "ver_inscricao": _inscricoes(),
            },
            {URL_INSCRICOES: lambda req, dados: _inscricoes(ops=NAO_ENCONTRADO)},
        )
    )
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("mobilidade:")
    yield fake
    app.invalidar_cache("mobilidade:")


async def test_ferramentas(cliente_falso):
    r = await mb.editais_mobilidade()
    assert r["itens"][0]["Período de Inscrição"] == "01/03/2030 a 31/03/2030"
    r = await mb.minha_mobilidade()
    assert r["itens"] == [] and r["mensagens"] == [OPS_NAO_ENCONTRADO]
    assert r["filtros"]["tipo"].startswith("todos")
    n = len(cliente_falso.posts)
    await mb.minha_mobilidade()  # cache
    assert len(cliente_falso.posts) == n
    r = await mb.minha_mobilidade(tipo="lunar")
    assert set(r) == {"erro"} and "não encontrado" in r["erro"]
