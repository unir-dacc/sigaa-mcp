"""Questionários e enquetes: parsers (HTML sintético) e fluxo contra o FakeSigaa.

O estado vazio copia a página real; as listagens com itens seguem o padrão das outras
listagens da turma virtual (``fieldset > legend`` + ``table.listing``, ícones jsfcljs com
``title``), pois a conta usada no mapeamento não tinha questionários nem enquetes.
"""

from datetime import datetime

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import questionarios as Q

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

AGORA = datetime(2026, 6, 15, 12, 0, tzinfo=Q.FUSO_SIGAA)


def _menu_link(n: str, texto: str) -> str:
    return (
        f"""<a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document."""
        f"""getElementById('formMenu'),{{'formMenu:j_id_jsp_9_{n}':'formMenu:j_id_jsp_9_{n}'}},"""
        f"""'');}}return false"><div class="itemMenu">{texto}</div></a>"""
    )


TURMA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  {_menu_link("125", "Enquetes")}
  {_menu_link("128", "Questionários")}
</form>
</body></html>
"""


def _icone(form: str, n: str, id_: str, titulo: str, img: str = "seta.gif") -> str:
    return (
        f"""<a href="#" title="{titulo}" onclick="if(typeof jsfcljs == 'function'){{jsfcljs("""
        f"""document.getElementById('{form}'),{{'{form}:j_id_jsp_9_{n}':'{form}:j_id_jsp_9_{n}',"""
        f"""'id':'{id_}'}},'');}}return false"><img src="/sigaa/img/{img}" /></a>"""
    )


# ---------------------------------------------------------------- questionários

QUESTIONARIOS_VAZIO = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo"><div id="painel-erros"><ul class="warning"><li>Aviso geral.</li></ul></div>
<form action="/sigaa/ava/QuestionarioTurma/listarDiscente.jsf" id="formAva" method="post"
      name="formAva"><input name="formAva" type="hidden" value="formAva"/>
<fieldset><legend>Questionários</legend>
<p class="empty-listing">Nenhum item foi encontrado.</p></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

QUESTIONARIOS = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo">
<form action="/sigaa/ava/QuestionarioTurma/listarDiscente.jsf" id="formAva" method="post"
      name="formAva"><input name="formAva" type="hidden" value="formAva"/>
<fieldset><legend>Questionários</legend>
<table class="listing"><thead><tr>
  <th>Título</th><th>Início</th><th>Fim</th><th>Tentativas</th><th>Nota</th><th></th><th></th>
</tr></thead><tbody>
<tr class="even"><td class="first">Questionário 1 - Revisão</td>
  <td>01/06/2026 08:00</td><td>30/06/2026 23:59</td><td>2</td><td></td>
  <td class="icon">{_icone("formAva", "40", "501", "Responder Questionário")}</td><td></td></tr>
<tr class="even"><td colspan="7"><p>Leia o capítulo 2 antes.</p></td></tr>
<tr class="odd"><td class="first">Questionário 0 - Diagnóstico</td>
  <td>01/03/2026 08:00</td><td>10/03/2026</td><td>0</td><td>8,0</td>
  <td></td><td class="icon">{_icone("formAva", "41", "500", "Visualizar Respostas")}</td></tr>
<tr class="even"><td class="first">Questionário 2</td>
  <td>01/07/2026 08:00</td><td>10/07/2026 18:00</td><td>1</td><td>-</td><td></td><td></td></tr>
</tbody></table></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

QUESTIONARIOS_PERIODO = """
<html><body><div id="conteudo"><form id="formAva"><fieldset><legend>Questionários</legend>
<table class="listing"><thead><tr><th>Questionário</th><th>Período</th><th>Situação</th>
<th>Tempo limite</th></tr></thead><tbody>
<tr><td>Quiz A</td><td>de 10/06/2026 às 08h00 a 20/06/2026 às 23h59</td>
<td>Não respondido</td><td>30 min</td></tr>
<tr><td>Quiz B</td><td>de 01/06/2026 às 08h00 a 05/06/2026 às 23h59</td>
<td>Finalizado</td><td>30 min</td></tr>
</tbody></table></fieldset></form></div></body></html>
"""

# ---------------------------------------------------------------- enquetes

F_ENQ = "j_id_jsp_5_295"
ENQUETES_VAZIO = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<form action="/sigaa/ava/Enquete/listar.jsf" id="{F_ENQ}" method="post" name="{F_ENQ}">
<input name="{F_ENQ}" type="hidden" value="{F_ENQ}"/>
<fieldset><legend>Enquetes</legend><p class="empty-listing">Nenhum item foi encontrado</p>
</fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

ENQUETES = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<form action="/sigaa/ava/Enquete/listar.jsf" id="{F_ENQ}" method="post" name="{F_ENQ}">
<input name="{F_ENQ}" type="hidden" value="{F_ENQ}"/>
<fieldset><legend>Enquetes</legend>
<table class="listing"><thead><tr>
  <th>Pergunta</th><th>Prazo para Votação</th><th></th><th></th>
</tr></thead><tbody>
<tr class="even"><td class="first">Qual o melhor dia para a prova?</td>
  <td>01/06/2026 a 30/06/2026</td>
  <td class="icon">{_icone(F_ENQ, "30", "71", "Votar")}</td>
  <td class="icon">{_icone(F_ENQ, "31", "71", "Visualizar Resultado", "zoom.png")}</td></tr>
<tr class="odd"><td class="first">Prefere aula remota?</td>
  <td>01/06/2026 a 30/06/2026</td><td></td>
  <td class="icon">{_icone(F_ENQ, "31", "72", "Visualizar Resultado", "zoom.png")}</td></tr>
<tr class="even"><td class="first">Tema do seminário</td>
  <td>01/03/2026 a 10/03/2026</td><td></td><td></td></tr>
</tbody></table></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""

RESULTADO = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<fieldset><legend>Resultado da Enquete</legend>
<table class="listing"><thead><tr><th>Resposta</th><th>Votos</th><th>%</th></tr></thead>
<tbody><tr><td>Segunda</td><td>3</td><td>75,0%</td></tr>
<tr><td>Sexta</td><td>1</td><td>25,0%</td></tr></tbody></table>
</fieldset></div></body></html>
"""

F_VOTO = "formVoto"
VOTACAO = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<form id="{F_VOTO}" name="{F_VOTO}" method="post" action="/sigaa/ava/Enquete/votar.jsf">
<input type="hidden" name="{F_VOTO}" value="{F_VOTO}" />
<fieldset><legend>Votar na Enquete</legend><ul class="form">
<li><label>Pergunta:</label><div class="campo">Qual o melhor dia para a prova?</div></li>
<li><table id="{F_VOTO}:respostas"><tr>
  <td><input type="radio" name="{F_VOTO}:respostas" id="{F_VOTO}:respostas:0" value="901" />
      <label for="{F_VOTO}:respostas:0"> Segunda</label></td></tr>
  <tr><td><input type="radio" name="{F_VOTO}:respostas" id="{F_VOTO}:respostas:1" value="902" />
      <label for="{F_VOTO}:respostas:1"> Sexta-feira</label></td></tr>
  <tr><td><input type="radio" name="{F_VOTO}:respostas" id="{F_VOTO}:respostas:2" value="903" />
      <label for="{F_VOTO}:respostas:2"> Sábado</label></td></tr>
</table></li></ul>
<input type="submit" name="{F_VOTO}:votar" value="Votar" />
<input type="submit" name="{F_VOTO}:cancelar" value="Cancelar" />
</fieldset>
<input type="hidden" name="javax.faces.ViewState" value="j_id5" />
</form></div></body></html>
"""

# Variante: botão "Votar" é um commandLink (jsfcljs) em vez de input submit.
VOTACAO_LINK = VOTACAO.replace(
    f'<input type="submit" name="{F_VOTO}:votar" value="Votar" />',
    f"""<a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document."""
    f"""getElementById('{F_VOTO}'),{{'{F_VOTO}:lnkVotar':'{F_VOTO}:lnkVotar'}},'');}}"""
    f"""return false">Votar</a>""",
)

JA_VOTOU = ENQUETES.replace(
    '<div id="conteudo">',
    '<div id="conteudo"><div id="painel-erros"><ul class="erros">'
    "<li>Você já votou nesta enquete.</li></ul></div>",
)
SUCESSO = ENQUETES.replace(
    '<div id="conteudo">',
    '<div id="conteudo"><div id="painel-erros"><ul class="info">'
    "<li>Voto cadastrado com sucesso!</li></ul></div>",
)
RECUSADO = VOTACAO.replace(
    '<div id="conteudo">',
    '<div id="conteudo"><div id="painel-erros"><ul class="erros">'
    "<li>Resposta: Campo obrigatório não informado.</li></ul></div>",
)


# ----------------------------------------------------------------------------- unitários


def test_parse_questionarios():
    qs = Q.parse_questionarios(QUESTIONARIOS, agora=AGORA)
    assert [q.titulo for q in qs] == [
        "Questionário 1 - Revisão",
        "Questionário 0 - Diagnóstico",
        "Questionário 2",
    ]
    q1, q0, q2 = qs
    assert (q1.inicio, q1.fim) == ("2026-06-01T08:00-04:00", "2026-06-30T23:59-04:00")
    assert q1.periodo_original == "01/06/2026 08:00 a 30/06/2026 23:59"
    assert q1.aberto is True and q1.respondido is False and q1.nota is None
    assert q1.acoes == ["Responder Questionário"] and q1.descricao == "Leia o capítulo 2 antes."
    assert q1.outros == {"Tentativas": "2"}
    assert q0.fim == "2026-03-10T23:59-04:00"  # data sem hora: fim do dia
    assert q0.aberto is False and q0.respondido is True and q0.nota == "8,0"
    assert q2.aberto is False and q2.respondido is None and q2.nota is None and q2.acoes == []


def test_parse_questionarios_coluna_periodo_e_situacao():
    a, b = Q.parse_questionarios(QUESTIONARIOS_PERIODO, agora=AGORA)
    assert (a.titulo, a.inicio, a.fim) == (
        "Quiz A",
        "2026-06-10T08:00-04:00",
        "2026-06-20T23:59-04:00",
    )
    assert a.periodo_original.startswith("de 10/06/2026")
    assert a.aberto is True and a.respondido is False and a.situacao == "Não respondido"
    assert b.aberto is False and b.respondido is True
    assert a.outros == {"Tempo limite": "30 min"}


def test_parse_questionarios_vazio_e_layout_desconhecido():
    assert Q.parse_questionarios(QUESTIONARIOS_VAZIO) == []
    with pytest.raises(SigaaError, match="questionários não reconhecida"):
        Q.parse_questionarios(TURMA)


def test_parse_enquetes():
    e1, e2, e3 = Q.parse_enquetes(ENQUETES, agora=AGORA)
    assert e1.pergunta == "Qual o melhor dia para a prova?"
    assert (e1.inicio, e1.fim) == ("2026-06-01T00:00-04:00", "2026-06-30T23:59-04:00")
    assert e1.aberta is True and e1.pode_votar is True and e1.ja_votou is None
    assert e1.acoes == ["Votar", "Visualizar Resultado"]
    assert e2.aberta is True and e2.pode_votar is False and e2.ja_votou is True
    assert e3.aberta is False and e3.pode_votar is False and e3.ja_votou is None


def test_parse_enquetes_vazio_e_layout_desconhecido():
    assert Q.parse_enquetes(ENQUETES_VAZIO) == []
    with pytest.raises(SigaaError, match="enquetes não reconhecida"):
        Q.parse_enquetes(QUESTIONARIOS_VAZIO)


def test_parse_resultado_enquete():
    r = Q.parse_resultado_enquete(RESULTADO)
    assert [(o.opcao, o.votos, o.percentual) for o in r] == [
        ("Segunda", 3, 75.0),
        ("Sexta", 1, 25.0),
    ]
    assert Q.parse_resultado_enquete(ENQUETES_VAZIO) is None


def test_parse_formulario_voto():
    f = Q.parse_formulario_voto(VOTACAO)
    assert f.form_id == F_VOTO and f.action == "/sigaa/ava/Enquete/votar.jsf"
    assert f.pergunta == "Qual o melhor dia para a prova?"
    assert f.campo == f"{F_VOTO}:respostas"
    assert f.opcoes == [("901", "Segunda"), ("902", "Sexta-feira"), ("903", "Sábado")]
    assert f.botao == (f"{F_VOTO}:votar", "Votar") and f.link_acao is None
    fl = Q.parse_formulario_voto(VOTACAO_LINK)
    assert fl.botao is None and fl.link_acao == {f"{F_VOTO}:lnkVotar": f"{F_VOTO}:lnkVotar"}
    assert Q.parse_formulario_voto(JA_VOTOU) is None


def test_escolher_opcao():
    f = Q.parse_formulario_voto(VOTACAO)
    assert Q.escolher_opcao(f, "segunda") == ("901", "Segunda")
    assert Q.escolher_opcao(f, "3") == ("903", "Sábado")
    assert Q.escolher_opcao(f, "sexta") == ("902", "Sexta-feira")
    with pytest.raises(SigaaError, match="ambígua.*1. Segunda"):
        Q.escolher_opcao(f, "S")
    with pytest.raises(SigaaError, match="não encontrada"):
        Q.escolher_opcao(f, "Domingo")


def test_escolher_enquete():
    itens = Q._iter_enquetes(Q.soup_of(ENQUETES), AGORA)
    assert Q.escolher_enquete(itens, "melhor dia")[0].pergunta.startswith("Qual")
    with pytest.raises(SigaaError, match="não encontrada"):
        Q.escolher_enquete(itens, "inexistente")
    with pytest.raises(SigaaError, match="ambígua"):
        Q.escolher_enquete(itens, "e")


def test_interpretar_resultado_voto():
    assert Q.interpretar_resultado_voto(SUCESSO)["confirmado"] is True
    r = Q.interpretar_resultado_voto(RECUSADO)
    assert r["confirmado"] is False and "obrigatório" in r["mensagens"][0]
    assert Q.interpretar_resultado_voto(ENQUETES)["confirmado"] is None


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Turma virtual falsa: menu, listagens, telas de resultado/votação e o POST do voto."""

    def __init__(
        self,
        questionarios: str = QUESTIONARIOS,
        enquetes: str = ENQUETES,
        votacao: str = VOTACAO,
        resultado_voto: str = SUCESSO,
    ):
        self.questionarios = questionarios
        self.enquetes = enquetes
        self.votacao = votacao
        self.resultado_voto = resultado_voto
        self.votos: list[dict] = []
        self.cliques_questionario: list[dict] = []
        self.resultados_abertos: list[str] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method != "POST":
            return None
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in dados:
            return httpx.Response(200, text=TURMA)
        if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_9_128" in dados:
            return httpx.Response(200, text=self.questionarios)
        if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_9_125" in dados:
            return httpx.Response(200, text=self.enquetes)
        if path == "/sigaa/ava/QuestionarioTurma/listarDiscente.jsf":
            self.cliques_questionario.append(dados)
            return httpx.Response(500, text="questionário nunca deve ser aberto")
        if path == "/sigaa/ava/Enquete/listar.jsf":
            assert dados["javax.faces.ViewState"] == "j_id4"
            if f"{F_ENQ}:j_id_jsp_9_30" in dados:
                return httpx.Response(200, text=self.votacao)
            if f"{F_ENQ}:j_id_jsp_9_31" in dados:
                self.resultados_abertos.append(dados["id"])
                return httpx.Response(200, text=RESULTADO)
        if path == "/sigaa/ava/Enquete/votar.jsf":
            self.votos.append(dados)
            return httpx.Response(200, text=self.resultado_voto)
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


async def test_listar_questionarios_nao_abre_nenhum(ambiente):
    rotas, _ = ambiente()
    res = await Q.listar_questionarios("TST00001")
    assert res["questionarios"][0]["titulo"] == "Questionário 1 - Revisão"
    assert res["questionarios"][1]["nota"] == "8,0"
    assert rotas.cliques_questionario == []


async def test_listar_questionarios_vazio(ambiente):
    ambiente(questionarios=QUESTIONARIOS_VAZIO)
    res = await Q.listar_questionarios("TST00001")
    assert res["questionarios"] == [] and "Aviso geral." in res["mensagens"]


async def test_listar_enquetes_com_resultado(ambiente):
    rotas, fake = ambiente()
    res = await Q.listar_enquetes("TST00001")
    e1, e2, e3 = res["enquetes"]
    assert e1["resultado"] == [
        {"opcao": "Segunda", "votos": 3, "percentual": 75.0},
        {"opcao": "Sexta", "votos": 1, "percentual": 25.0},
    ]
    assert e2["resultado"] and e3["resultado"] is None
    assert rotas.resultados_abertos == ["71", "72"] and rotas.votos == []
    n = len(fake.posts)
    await Q.listar_enquetes("tst00001")
    assert len(fake.posts) == n  # cache


async def test_votar_previa_sem_confirmar_nao_vota(ambiente):
    rotas, _ = ambiente()
    res = await Q.votar_enquete("TST00001", "melhor dia", "sexta")
    assert res["votado"] is False and rotas.votos == []
    p = res["previa"]
    assert p["enquete"] == "Qual o melhor dia para a prova?"
    assert p["opcoes"] == ["Segunda", "Sexta-feira", "Sábado"]
    assert p["opcao_escolhida"] == "Sexta-feira" and p["aberta"] is not None
    assert res["problemas"] == []
    assert "confirmar=true" in res["aviso"] and "não pode ser alterado" in res["aviso"]


async def test_votar_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["enquetes:tst00001"] = (0.0, "velho")
    res = await confirmar(Q.votar_enquete, "TST00001", "melhor dia", "2")
    assert res["votado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Voto cadastrado com sucesso!" in res["mensagens"]
    (voto,) = rotas.votos
    assert voto[f"{F_VOTO}:respostas"] == "902"
    assert voto[f"{F_VOTO}:votar"] == "Votar" and f"{F_VOTO}:cancelar" not in voto
    assert voto["javax.faces.ViewState"] == "j_id5" and voto[F_VOTO] == F_VOTO
    assert "enquetes:tst00001" not in app._cache


async def test_votar_com_link_jsf(ambiente):
    rotas, _ = ambiente(votacao=VOTACAO_LINK)
    res = await confirmar(Q.votar_enquete, "TST00001", "melhor dia", "Sábado")
    assert res["votado"] is True
    assert rotas.votos[0][f"{F_VOTO}:lnkVotar"] == f"{F_VOTO}:lnkVotar"
    assert rotas.votos[0][f"{F_VOTO}:respostas"] == "903"


async def test_votar_recusado_pelo_sigaa(ambiente):
    ambiente(resultado_voto=RECUSADO)
    res = await confirmar(Q.votar_enquete, "TST00001", "melhor dia", "Segunda")
    assert res["votado"] is False and "obrigatório" in res["erro"]


async def test_votar_sem_formulario_ou_opcao_invalida(ambiente):
    rotas, _ = ambiente(votacao=JA_VOTOU)
    res = await confirmar(Q.votar_enquete, "TST00001", "melhor dia", "Segunda")
    assert res["votado"] is False and "já votou" in res["erro"]
    res = await confirmar(Q.votar_enquete, "TST00001", "remota", "Sim")
    assert "não oferece a opção de votar" in res["erro"]
    assert rotas.votos == []
    rotas, _ = ambiente()
    res = await confirmar(Q.votar_enquete, "TST00001", "melhor dia", "Domingo")
    assert "não encontrada" in res["erro"] and rotas.votos == []
    res = await Q.votar_enquete("TST00001", "melhor dia", "Domingo")
    assert res["votado"] is False and "Opções: 1. Segunda" in res["problemas"][0]


async def test_votar_sem_token_ou_com_outra_opcao_nao_vota(ambiente):
    rotas, _ = ambiente()
    res = await Q.votar_enquete("TST00001", "melhor dia", "Segunda", confirmar=True)
    assert res["votado"] is False and "token_confirmacao" in res["erro"]
    previa = await Q.votar_enquete("TST00001", "melhor dia", "Segunda")
    res = await Q.votar_enquete(
        "TST00001",
        "melhor dia",
        "Sábado",
        confirmar=True,
        token_confirmacao=previa["token_confirmacao"],
    )
    assert res["votado"] is False and "não corresponde" in res["erro"]
    assert rotas.votos == []
    # a mesma opção por número ou por texto é a mesma ação
    res = await Q.votar_enquete(
        "TST00001", "melhor dia", "1", confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert res["votado"] is True and len(rotas.votos) == 1


async def test_listar_com_periodo(ambiente):
    ambiente()
    res = await Q.listar_questionarios("TST00001", periodo="2026.2")
    assert res["questionarios"]
    assert "questionarios:tst00001:2026.2" in app._cache
