"""Participantes e Ver Grupo: parsers (HTML sintético com a estrutura real) e integração."""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import participantes as P

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client

# ----------------------------------------------------------------------------- HTML sintético
# Estrutura copiada das páginas reais (15/12/2026); nomes, logins e ids são fictícios.

F = "j_id_jsp_900_295"


def _docente(nome: str, login: str) -> str:
    return f"""
<tr class="odd">
<td align="center" width="72"><img height="75" src="/shared/verFoto?idFoto=1&amp;key=x" width="60"/></td>
<td valign="top">
<img src="/sigaa/img/portal_turma/offline.png" title="Usuário Off-Line no SIGAA"/>
<strong> <a href="/sigaa/public/RedirectDocente?login={login}" target="_blank"
 title="Acesse a página pública deste docente">{nome}</a> </strong> <br/>
Departamento: <em>DEPARTAMENTO FICTÍCIO</em> <br/>
Formação: <em>DOUTORADO</em> <br/>
</td>
<td width="20"><a class="naoImprimir" href="javascript://nop/"
 onclick="Mensagem.show(1, '{login}','TST00001 - Disciplina Exemplo - Turma: 01',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td>
</tr>"""


def _discente(nome: str, login: str, n: int, foto: bool = False) -> str:
    img = "/shared/verFoto?idFoto=2&amp;key=y" if foto else "/sigaa/img/no_picture.png"
    return f"""
<td width="47"><img height="60" src="{img}" width="48"/></td>
<td valign="top">
<img src="/sigaa/img/portal_turma/offline.png" title="Usuário Off-Line no SIGAA"/>
<strong> {nome} <a class="naoImprimir" href="#" id="{F}:j_id_jsp_900_309j_id_{n}"
 onclick="A4J.AJAX.Submit('{F}',event,{{'similarityGroupingId':'{F}:x{n}','parameters':{{'idPessoa':{n},'{F}:x{n}':'{F}:x{n}'}} ,'containerId':'{F}:j_id_jsp_900_308'}} );return false;"
 title="Visualizar Perfil"><img alt="(Perfil)" src="/sigaa/img/comprovante.png" title="Visualizar Perfil"/></a>
</strong><br/>
Curso: <em>CURSO FICTÍCIO </em><br/>
Matrícula: <em>20990000{n:03d}</em> <br/>
</td>
<td width="20"><a class="naoImprimir" href="javascript://nop/"
 onclick="Mensagem.show(1, '{login}',null,'false');"><img alt="Enviar Mensagem"
 src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td>"""


PARTICIPANTES = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo"><div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às
22:00 para fins de atualização de funcionalidades.</li></ul></div>
<form action="/sigaa/ava/participantes.jsf" id="{F}" method="post" name="{F}">
<input name="{F}" type="hidden" value="{F}"/>
<fieldset><legend> Docentes (1)</legend></fieldset>
<table class="participantes">{_docente("PROFESSORA FICTÍCIA", "99999999901")}</table>
<br/>
<fieldset><legend> Discentes (3)</legend></fieldset>
<table class="participantes">
<tr><td class="subFormulario" colspan="8"> </td></tr>
<tr class="odd">{_discente("ALUNA UM", "99999999902", 1, foto=True)}{_discente("ALUNO DOIS", "99999999903", 2)}</tr>
<tr class="even">{_discente("ALUNO TRÊS", "99999999904", 3)}</tr>
</table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

LINK_ALTERAR = """<a href="#" id="formAva:j_id_jsp_1_10" onclick="A4J.AJAX.Submit('formAva',event,
{'oncomplete':function(request,event,data){document.getElementById('bVisualizarInformacoesGrupo').onclick();},
'parameters':{'formAva:j_id_jsp_1_10':'formAva:j_id_jsp_1_10'} ,'containerId':'j_id_jsp_1_0'} );return false;"
 title="Alterar Nome do Grupo"><img src="/sigaa/ava/img/group_edit.png"/></a>"""

DIALOGO_GRUPO = """
<input id="bVisualizarInformacoesGrupo" onclick="dialogInfoGrupo.show();return false;"
 style="display:none;" type="submit"/>
<div id="formAva:panelGrupo" title="ALTERAR NOME DO GRUPO "> <br/>
<ul class="form"><li><label>Nome:</label>
<input id="formAva:nome" maxlength="55" name="formAva:nome" onblur="processObjects();" size="50"
 type="text" value="{nome}"/></li></ul><br/>
<div align="center"><input id="formAva:j_id_jsp_1_304" name="formAva:j_id_jsp_1_304"
 onclick="dialogInfoGrupo.hide();;A4J.AJAX.Submit('formAva',event,{{'similarityGroupingId':'formAva:j_id_jsp_1_304','parameters':{{'formAva:j_id_jsp_1_304':'formAva:j_id_jsp_1_304'}} ,'containerId':'j_id_jsp_1_0'}} );return false;"
 type="button" value="Alterar"/></div></div>"""


def ver_grupo_html(nome: str = "Grupo Fictício", permite: bool = False) -> str:
    legenda = (
        '<div class="infoAltRem"><img src="/sigaa/ava/img/group_edit.png">: Alterar Nome do '
        "Grupo</div>"
        if permite
        else ""
    )
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<form action="/sigaa/ava/GrupoDiscentes/ver_grupo.jsf" id="formAva" method="post" name="formAva">
<input name="formAva" type="hidden" value="formAva"/>
<fieldset><div class="descricaoOperacao"><b>Caro discente,</b> ...</div>{legenda}
<legend>Grupo</legend>
<input id="formAva:idNomeGrupo" name="formAva:idNomeGrupo" type="hidden" value="{nome}"/>
<span id="formAva:grupo"><table class="formAva">
<tr><th id="tituloTh" width="30%">Nome do Grupo:</th><td> {nome} {LINK_ALTERAR if permite else ""}</td></tr>
<tr><th id="numeroTh" width="30%">Número de Participantes:</th><td>2</td></tr>
</table></span></fieldset>
<fieldset><br/><table class="participantes"><tr class="odd">
<td width="47"><img height="60" src="/sigaa/img/no_picture.png" width="48"/></td>
<td valign="top"><strong> ALUNA UM </strong><br/> Curso: <em>CURSO FICTÍCIO </em><br/>
Matrícula: <em>20990000001</em> <br/> Usuário: <em>99999999902 </em><br/>
E-mail: <em>aluna.um@example.org</em></td>
<td width="20"><a href="javascript://nop/" onclick="Mensagem.show(1, '99999999902',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td>
<td width="47"><img height="60" src="/sigaa/img/no_picture.png" width="48"/></td>
<td valign="top"><strong> ALUNO DOIS </strong><br/> Curso: <em>OUTRO CURSO </em><br/>
Matrícula: <em>20990000002</em> <br/> Usuário: <em>99999999903 </em><br/>
E-mail: <em>aluno.dois@example.org</em></td>
<td width="20"><a href="javascript://nop/" onclick="Mensagem.show(1, '99999999903',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td>
</tr></table>
{DIALOGO_GRUPO.format(nome=nome)}
</fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""


SEM_GRUPO = f"""
<html><body><div id="conteudo">
<form action="/sigaa/ava/GrupoDiscentes/ver_grupo.jsf" id="formAva" method="post" name="formAva">
<input name="formAva" type="hidden" value="formAva"/>
<fieldset><p class="empty-listing">Caro aluno, você ainda não foi cadastrado em nenhum grupo.</p>
</fieldset><fieldset><br/>{DIALOGO_GRUPO.format(nome="")}</fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

DADOS_SENSIVEIS = ("9999999990", "20990000", "@example.org", "RedirectDocente", "idPessoa")


# ----------------------------------------------------------------------------- unitários


def test_parse_participantes_turma():
    p = P.parse_participantes_turma(PARTICIPANTES, "TST00001")
    assert (p.total_docentes, p.total_discentes) == (1, 3)
    (d,) = p.docentes
    assert d.nome == "PROFESSORA FICTÍCIA" and d.departamento == "DEPARTAMENTO FICTÍCIO"
    assert d.formacao == "DOUTORADO" and d.pagina_publica and d.tem_foto
    assert [a.nome for a in p.discentes] == ["ALUNA UM", "ALUNO DOIS", "ALUNO TRÊS"]
    assert p.discentes[0].curso == "CURSO FICTÍCIO" and p.discentes[0].tem_foto
    assert not p.discentes[1].tem_foto
    assert p.mensagens == []  # aviso global de reinício ignorado
    texto = json.dumps(P.to_dict(p), ensure_ascii=False)
    assert not any(s in texto for s in DADOS_SENSIVEIS)


def test_parse_participantes_layout_desconhecido():
    with pytest.raises(SigaaError, match="participantes não reconhecida"):
        P.parse_participantes_turma("<html><body><p>outra página</p></body></html>")


def test_parse_participantes_so_mensagem():
    html = '<html><body><ul class="erros"><li>Turma não encontrada.</li></ul></body></html>'
    p = P.parse_participantes_turma(html)
    assert p.docentes == [] and p.mensagens == ["Turma não encontrada."]


def test_parse_grupo():
    g = P.parse_grupo(ver_grupo_html())
    assert g.nome == "Grupo Fictício" and g.numero_participantes == 2
    assert [m.nome for m in g.membros] == ["ALUNA UM", "ALUNO DOIS"]
    assert g.membros[1].curso == "OUTRO CURSO" and g.pode_alterar_nome is False
    assert P.parse_grupo(ver_grupo_html(permite=True)).pode_alterar_nome is True
    texto = json.dumps(P.to_dict(g), ensure_ascii=False)
    assert not any(s in texto for s in DADOS_SENSIVEIS)


def test_parse_grupo_vazio_e_layout_desconhecido():
    assert P.parse_grupo(SEM_GRUPO) is None
    with pytest.raises(SigaaError, match="Ver Grupo"):
        P.parse_grupo("<html><body><form id='formAva'></form></body></html>")


# ----------------------------------------------------------------------------- integração


def _menu(item: str) -> str:
    for itens in fx.MENU_TURMA.values():
        if item in itens:
            return f"formMenu:{itens[item]}"
    raise KeyError(item)


class Rotas:
    def __init__(self, grupo: str | None = None):
        self.grupo = grupo or ver_grupo_html()
        self.cliques: list[str] = []

    def __call__(self, req: httpx.Request, dados: dict):
        if req.method != "POST" or req.url.path != "/sigaa/ava/index.jsf":
            return None
        for item, html in (("Participantes", PARTICIPANTES), ("Ver Grupo", self.grupo)):
            if _menu(item) in dados:
                self.cliques.append(item)
                return httpx.Response(200, html=html)
        return None


@pytest.fixture
def ambiente(monkeypatch):
    def criar(**kw):
        rotas = Rotas(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


async def test_participantes_turma(ambiente):
    rotas, _ = ambiente()
    res = await P.participantes_turma("TST00001")
    assert res["total_discentes"] == 3 and res["docentes"][0]["nome"] == "PROFESSORA FICTÍCIA"
    assert set(res["discentes"][0]) == {"nome", "curso", "tem_foto"}
    assert not any(s in json.dumps(res) for s in DADOS_SENSIVEIS)
    await P.participantes_turma("TST00001")  # cache
    assert rotas.cliques == ["Participantes"]


async def test_participantes_turma_anterior(ambiente):
    rotas, fake = ambiente()
    res = await P.participantes_turma("TST00009", periodo="2026.1")
    assert res["total_docentes"] == 1 and rotas.cliques == ["Participantes"]
    assert any(d.get("frontEndIdTurma") == "ID09" for _, d in fake.posts)


async def test_ver_grupo(ambiente):
    ambiente(grupo=ver_grupo_html(permite=True))
    res = await P.ver_grupo("TST00001")
    assert res["tem_grupo"] and res["grupo"]["nome"] == "Grupo Fictício"
    assert res["grupo"]["pode_alterar_nome"] is True
    assert not any(s in json.dumps(res) for s in DADOS_SENSIVEIS)


async def test_ver_grupo_sem_grupo(ambiente):
    ambiente(grupo=SEM_GRUPO)
    res = await P.ver_grupo("TST00001")
    assert res["tem_grupo"] is False and res["grupo"] is None
    assert res["mensagens"] == ["Caro aluno, você ainda não foi cadastrado em nenhum grupo."]


async def test_erro_de_layout_vira_mensagem(ambiente):
    ambiente(grupo="<html><body><form id='formAva'></form></body></html>")
    res = await P.ver_grupo("TST00001")
    assert "Ver Grupo" in res["erro"]
