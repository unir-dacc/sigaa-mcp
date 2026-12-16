"""Calendário acadêmico: parsers (HTML sintético com a estrutura real) e navegação (FakeSigaa)."""

from datetime import date

import httpx
import pytest

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import calendario as cal
from sigaa_mcp.models import to_dict

from ..fake_sigaa import FakeSigaa, make_client

_JS = "if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{{p}}},'');}}return false"


def _onclick(params: str) -> str:
    return _JS.format(p=params)


# Portal sintético com o link do menu Ensino (o fx.PORTAL do núcleo não o tem).
PORTAL_CAL = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="painel-usuario-identificacao">
  <div class="matricula"><small>Semestre atual: <span>2030.2</span></small></div>
</div>
<form id="form" name="form" method="post" action="/sigaa/portais/discente/beta/discente.jsf">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul><li><a href="#" onclick="{_onclick("'form:j_id_jsp_555_99':'form:j_id_jsp_555_99'")}">
    Calend&#225;rio Acad&#234;mico </a></li></ul>
</form>
</body></html>
"""

LISTA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="painel-usuario-identificacao">
  <div class="matricula"><small>Semestre atual: <span>2030.2</span></small></div>
</div>
<h2 class="title">Portal do Discente > Consulta de Calend&#225;rio Acad&#234;mico</h2>
<form id="form" name="form" method="post"
      action="/sigaa/administracao/calendario_academico/consulta.jsf"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" />
<table style="width: 100%" class="listagem">
  <caption class="listagem">Lista de Calend&#225;rios</caption>
  <tbody>
    <thead><tr class="secao"><td colspan="2">Calend&#225;rio 2031.1</td></tr></thead>
    <tr class="linhaPar">
      <td> CALEND&#193;RIO GERAL </td>
      <td align="right"><a id="form:visualizar" href="#" title="Visualizar"
        onclick="{_onclick("'form:visualizar':'form:visualizar','id':'111'")}"><img
        src="/sigaa/img/view.gif" /></a></td>
    </tr>
    <thead><tr class="secao"><td colspan="2">Calend&#225;rio 2030.2</td></tr></thead>
    <tr class="linhaImpar">
      <td> ENSINO A DIST&#194;NCIA </td>
      <td align="right"><a id="form:visualizarj_id_1" href="#"
        onclick="{_onclick("'form:visualizarj_id_1':'form:visualizarj_id_1','id':'221'")}"><img
        src="/sigaa/img/view.gif" /></a></td>
    </tr>
    <tr class="linhaPar">
      <td> CALEND&#193;RIO GERAL </td>
      <td align="right"><a id="form:visualizarj_id_2" href="#"
        onclick="{_onclick("'form:visualizarj_id_2':'form:visualizarj_id_2','id':'222'")}"><img
        src="/sigaa/img/view.gif" /></a></td>
    </tr>
  </tbody>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form>
</body></html>
"""

DETALHE = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2 class="title">Portal do Discente > Visualiza&#231;&#227;o do Calend&#225;rio Acad&#234;mico</h2>
<form id="form" name="form" method="post" action="/sigaa/administracao/calendario_academico/view.jsf">
<table class="visualizacao" width="80%">
  <caption>Dados do Calend&#225;rio Acad&#234;mico</caption>
  <tr><th>Unidade Respons&#225;vel:</th><td> UNIVERSIDADE FICT&Iacute;CIA </td></tr>
  <tr><th>N&#237;vel de Ensino:</th><td> GRADUA&#199;&#195;O </td></tr>
  <tr><th>Ano/Semestre:</th><td> 2030/2 </td></tr>
  <tr><th> Vigente: </th><td>Sim</td></tr>
  <tr><th>Ano - Per&#237;odo de F&#233;rias Vigente:</th><td> 2030-4 </td></tr>
  <tr><th width="50%">Per&#237;odo Letivo:</th>
      <td> De 05/08/2030
           at&#233; 16/12/2030 </td></tr>
  <tr><th>Per&#237;odo de F&#233;rias:</th><td> De 05/01/2031 at&#233; 25/02/2031 </td></tr>
  <tr><td colspan="2" class="subFormulario"> Datas para Turmas Regulares </td></tr>
  <tr><th>Consolida&#231;&#227;o de Turmas:</th><td> De 13/11/2030 at&#233; 23/12/2030 </td></tr>
  <tr><th>Trancamento de Turmas:</th><td> De 23/07/2030 at&#233; 05/09/2030 </td></tr>
  <tr><th>Trancamento de Programa</th><td> De 23/07/2030 at&#233; 05/09/2030 </td></tr>
  <tr><th>Trancamento de Programa a Posteriori</th><td> N&#227;o Definido </td></tr>
  <tr><td colspan="2" class="subFormulario"> Datas para Turmas de F&#233;rias </td></tr>
  <tr>
    <th>Requerimento de Turmas de F&#233;rias:</th><td> N&#227;o Definido </td>
    <tr><th>Matr&#237;cula em Turmas de F&#233;rias:</th><td> N&#227;o Definido </td></tr>
  </tr>
  <tr><td colspan="2" class="subFormulario">
    Datas para Per&#237;odos de Matr&#237;culas, Rematr&#237;cula e Processamentos </td></tr>
  <tr><th>Matr&#237;cula OnLine:</th><td> De 23/07/2030 at&#233; 26/07/2030 </td></tr>
  <tr><th>Matr&#237;cula Extraordin&#225;ria:</th><td> N&#227;o Defindo </td></tr>
  <tr><th>Rematr&#237;cula:</th><td> De 30/07/2030 at&#233; 02/08/2030 </td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id4" />
</form>
</body></html>
"""


# --------------------------------------------------------------------------- datas


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("05/08/2030", "2030-08-05"),
        ("De 5/8/2030", "2030-08-05"),
        ("31/02/2030", None),
        ("Não Definido", None),
        ("", None),
    ],
)
def test_data_iso(texto, esperado):
    assert parsers.data_iso(texto) == esperado


def test_intervalo_iso():
    assert parsers.intervalo_iso("De 05/08/2030 até 16/12/2030") == ("2030-08-05", "2030-12-16")
    assert parsers.intervalo_iso("Em 10/10/2030") == ("2030-10-10", "2030-10-10")
    assert parsers.intervalo_iso("A partir de 10/10/2030") == ("2030-10-10", None)
    assert parsers.intervalo_iso("Não Definido") == (None, None)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("2030/2", "2030.2"), ("2030-1", "2030.1"), ("Calendário 2030.2", "2030.2"), ("x", None)],
)
def test_normalizar_periodo(texto, esperado):
    assert parsers.normalizar_periodo(texto) == esperado


def test_filtrar_futuros():
    evs = [
        cal.EventoCalendario("passado", "2030-01-01", "2030-01-10", ""),
        cal.EventoCalendario("hoje", "2030-01-01", "2030-02-01", ""),
        cal.EventoCalendario("futuro", "2030-03-01", "2030-03-02", ""),
        cal.EventoCalendario("aberto", "2029-01-01", None, ""),
    ]
    nomes = [e.evento for e in cal.filtrar_futuros(evs, date(2030, 2, 1))]
    assert nomes == ["hoje", "futuro", "aberto"]


# --------------------------------------------------------------------------- parsers


def test_parse_lista_e_escolha():
    itens = cal.parse_lista_calendarios(LISTA)
    assert [(c.periodo, c.descricao) for c, _ in itens] == [
        ("2031.1", "CALENDÁRIO GERAL"),
        ("2030.2", "ENSINO A DISTÂNCIA"),
        ("2030.2", "CALENDÁRIO GERAL"),
    ]
    escolhido, link = cal.escolher_calendario(itens, "2030.2")
    assert escolhido.descricao == "CALENDÁRIO GERAL"  # prefere o geral ao EaD
    assert "'id':'222'" in link["onclick"]
    assert cal.escolher_calendario(itens, "1999.1") is None
    assert parsers.semestre_atual(LISTA) == "2030.2"


def test_parse_calendario():
    c = cal.parse_calendario(DETALHE)
    assert c.periodo == "2030.2"
    assert c.vigente is True
    assert c.nivel == "GRADUAÇÃO"
    assert c.periodo_letivo.inicio == "2030-08-05"
    assert c.periodo_letivo.fim == "2030-12-16"
    assert c.periodo_letivo.texto == "De 05/08/2030 até 16/12/2030"
    por_nome = {e.evento: e for e in c.eventos}
    assert por_nome["Consolidação de Turmas"].secao == "Datas para Turmas Regulares"
    assert por_nome["Trancamento de Programa"].fim == "2030-09-05"  # rótulo sem ':'
    assert por_nome["Rematrícula"].inicio == "2030-07-30"
    assert por_nome["Período de Férias"].secao is None
    assert "Matrícula em Turmas de Férias" in c.nao_definidos  # <tr> aninhado
    assert "Matrícula Extraordinária" in c.nao_definidos  # "Não Defindo" (typo do SIGAA)
    assert c.informacoes == {"Ano - Período de Férias Vigente": "2030-4"}
    for e in c.eventos:
        assert date.fromisoformat(e.inicio) <= date.fromisoformat(e.fim)


def test_parse_calendario_layout_desconhecido():
    with pytest.raises(SigaaError, match="formato inesperado"):
        cal.parse_calendario("<html><body><p>nada</p></body></html>")


# --------------------------------------------------------------------------- integração


def _rota(req: httpx.Request, dados: dict) -> httpx.Response | None:
    path = req.url.path
    if req.method == "GET" and path == "/sigaa/portais/discente/beta/discente.jsf":
        return httpx.Response(200, text=PORTAL_CAL)
    if path == "/sigaa/portais/discente/beta/discente.jsf" and "form:j_id_jsp_555_99" in dados:
        return httpx.Response(200, text=LISTA)
    if path == "/sigaa/administracao/calendario_academico/consulta.jsf" and dados.get("id"):
        if dados["id"] == "222":
            return httpx.Response(200, text=DETALHE)
        return httpx.Response(200, text=DETALHE.replace("2030/2", "2031/1"))
    return None


async def test_fluxo_calendario_semestre_atual():
    fake = FakeSigaa(rotas=[_rota])
    c = make_client(fake)
    resultado = await cal.obter_calendario(c)
    assert resultado["periodo"] == "2030.2"
    assert resultado["descricao"] == "CALENDÁRIO GERAL"
    assert resultado["eventos"]
    post = fake.posts[-1][1]
    assert fake.posts[-1][0] == "/sigaa/administracao/calendario_academico/consulta.jsf"
    assert post["id"] == "222"
    assert post["javax.faces.ViewState"] == "j_id3"
    assert post["form:visualizarj_id_2"] == "form:visualizarj_id_2"
    await c.aclose()


async def test_fluxo_calendario_periodo_explicito_e_inexistente():
    c = make_client(FakeSigaa(rotas=[_rota]))
    assert (await cal.obter_calendario(c, "2031.1"))["periodo"] == "2031.1"
    with pytest.raises(SigaaError, match="não encontrado"):
        await cal.obter_calendario(c, "1999.1")
    await c.aclose()


async def test_ferramenta_mcp(monkeypatch):
    from sigaa_mcp import app

    c = make_client(FakeSigaa(rotas=[_rota]))
    monkeypatch.setattr(cal, "get_client", lambda: c)
    monkeypatch.setattr(cal, "hoje_sigaa", lambda: date(2030, 9, 1))
    app.invalidar_cache("calendario:")
    tudo = await cal.calendario_academico()
    futuros = await cal.calendario_academico(apenas_futuros=True)
    assert len(futuros["eventos"]) < len(tudo["eventos"])
    assert futuros["referencia"] == "2030-09-01"
    assert all(e["fim"] >= "2030-09-01" for e in futuros["eventos"])
    assert "Rematrícula" not in {e["evento"] for e in futuros["eventos"]}
    assert (await cal.calendario_academico(periodo="abc"))["erro"].startswith("Período inválido")
    assert "erro" in await cal.calendario_academico(periodo="1999.1")
    app.invalidar_cache("calendario:")
    await c.aclose()


def test_to_dict_sem_traco():
    d = to_dict(cal.parse_calendario(DETALHE))
    assert "--" not in str(d)


async def test_calendario_como_pdf():
    def rota_pdf(req: httpx.Request, dados: dict) -> httpx.Response | None:
        if req.url.path.endswith("/consulta.jsf") and dados.get("id"):
            return httpx.Response(
                200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"}
            )
        return _rota(req, dados)

    c = make_client(FakeSigaa(rotas=[rota_pdf]))
    resultado = await cal.obter_calendario(c)
    assert "aviso" in resultado and "application/pdf" in resultado["aviso"]
    await c.aclose()


def test_arquivos_na_pagina():
    html = '<a href="/sigaa/verArquivo?id=1">Calendário 2030</a><a href="#">x</a>'
    assert cal.arquivos_na_pagina(html) == [
        {"texto": "Calendário 2030", "url": "/sigaa/verArquivo?id=1"}
    ]
