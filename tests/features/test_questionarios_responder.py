"""responder_questionario: parsers e fluxo contra o FakeSigaa.

HTML SINTÉTICO montado a partir dos JSPs públicos do AVA do SIGAA
(``ava/QuestionarioTurma/listarDiscente.jsp``, ``visualizarQuestionario.jsp`` e
``formResponderQuestionario.jsp``) e da renderização padrão do JSF 1.2/RichFaces 3.3
(``h:selectOneRadio`` = ``table`` + ``input[type=radio]`` + ``label[for]``). A conta usada no
mapeamento não tinha questionários: nada aqui foi visto no SIGAA real.
"""

from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import questionarios as Q

from .. import fixtures as fx
from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

URL_LISTA = "/sigaa/ava/QuestionarioTurma/listarDiscente.jsf"
URL_INTRO = "/sigaa/ava/QuestionarioTurma/visualizarQuestionario.jsf"
URL_FORM = "/sigaa/ava/QuestionarioTurma/formResponderQuestionario.jsf"
MENU_QUESTIONARIOS = f"formMenu:{fx.MENU_TURMA['Atividades']['Questionários']}"


def _icone(n: str, id_: str, titulo: str, img: str) -> str:
    # h:commandLink com h:graphicImage title=... (o título fica só na imagem)
    return (
        f"""<a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document."""
        f"""getElementById('formAva'),{{'formAva:j_id_jsp_7_{n}':'formAva:j_id_jsp_7_{n}',"""
        f"""'id':'{id_}'}},'');}}return false"><img src="{img}" title="{titulo}" /></a>"""
    )


def _linha(titulo: str, ini: str, fim: str, id_: str, responder: bool, classe: str) -> str:
    resp = _icone("40", id_, "Responder", "/sigaa/ava/img/corrigir.png") if responder else ""
    ver = _icone("41", id_, "Visualizar resposta submetida", "/sigaa/img/view.gif")
    return f"""<tr class="{classe}"><td class="first" style="text-align:left;">{titulo}</td>
<td style="text-align:center;">{ini}</td><td style="text-align:center;">{fim}</td>
<td>{resp}</td><td>{ver}</td></tr>"""


LISTA = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<form action="{URL_LISTA}" id="formAva" method="post" name="formAva">
<input name="formAva" type="hidden" value="formAva"/>
<fieldset><legend>Questionários</legend>
<div class="infoAltRem"><img src="/sigaa/ava/img/corrigir.png" title="Responder" />: Responder
<img src="/sigaa/img/view.gif" />: Visualizar resposta submetida</div>
<table class="listing" style="width:80%;"><thead><tr>
<th style="text-align:left;">Título</th><th style="text-align:center;">Início</th>
<th style="text-align:center;">Fim</th><th style="width:20px;">&nbsp;</th>
<th style="width:20px;">&nbsp;</th></tr></thead>
{_linha("Questionário Fictício 1", "01/12/2026 08:00", "31/12/2026 23:59", "501", True, "even")}
{_linha("Questionário Encerrado", "01/11/2026 08:00", "02/11/2026 23:59", "500", False, "odd")}
</table></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""


def intro_html(
    restantes: int = 1, em_andamento: bool = False, pode: bool = True, botao: bool = True
) -> str:
    if not pode:
        situacao = "Você não pode responder este questionário."
    elif em_andamento:
        situacao = "Você iniciou uma resposta mas não a finalizou. Ainda há tempo de enviá-la."
    else:
        situacao = (
            f"Este questionário permite 2 tentativa(s) e você ainda tem {restantes} "
            "tentativa(s) restante(s)."
        )
    acessar = (
        '<input type="submit" name="j_id_jsp_5_1:j_id_jsp_5_9" value="Acessar Questionário" '
        'onclick="return prevenirDuploClique();" />'
        if botao
        else ""
    )
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<h2>Portal do Discente &gt; Questionário</h2>
<form id="j_id_jsp_5_1" name="j_id_jsp_5_1" method="post" action="{URL_INTRO}">
<input type="hidden" name="j_id_jsp_5_1" value="j_id_jsp_5_1" />
<div class="descricaoOperacao"><p>Ao clicar no botão <b>'Acessar Questionário'</b> sua tentativa
já será <b>contabilizada</b>.</p></div>
<div style="text-align:center;font-weight:bold;font-size:12pt;">Questionário Fictício 1</div>
<div style='margin:0px 30px 30px 30px;border:1px solid #CCC;padding:10px;'>Leia o capítulo 1.</div>
<div style="text-align: center; border: 1px solid #DEDEDE;">O questionário está configurado
para que a nota do aluno seja a nota de sua <b>melhor tentativa</b>. </b></div>
<div style="text-align:center;"><p>Inicia em 01/12/2026 às 8h0 e finaliza em 31/12/2026 às 23h59</p>
<p>{situacao}</p>
<p style="margin-top:10px;">{acessar}
<input type="submit" name="j_id_jsp_5_1:j_id_jsp_5_10" value="&lt;&lt; Voltar aos Questionários" />
</p></div>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id5" />
</form></div></body></html>
"""


def _radios(i: int, campo: str, tipo: str, opcoes: list[tuple[str, str]]) -> str:
    nome = f"form:dataTableQuestionario:{i}:{campo}"
    linhas = "".join(
        f'<tr><td><input type="{tipo}" name="{nome}" id="{nome}:{k}" value="{v}" />'
        f'<label for="{nome}:{k}"> {rotulo}</label></td></tr>'
        for k, (v, rotulo) in enumerate(opcoes)
    )
    return f'<table id="{nome}" class="teste">{linhas}</table>'


def _celula(i: int, numero: int, titulo: str, enunciado: str, campo: str) -> str:
    return f"""<tr class="rich-table-row linhaPar"><td class="rich-table-cell"
 id="form:dataTableQuestionario:{i}:j_id_jsp_6_20"><span class="pergunta">{numero}. {titulo}</span><span
 class="descricaoPergunta"><p>{enunciado}</p></span><div class="rich-panel dr-pnl"><div
 class="rich-panel-body dr-pnl-b">{campo}</div></div></td></tr>"""


Q_UNICA = (
    "Capital fictícia",
    "Qual a capital do país fictício?",
    lambda i: _radios(
        i,
        "unicaEscolha",
        "radio",
        [("9001", "Cidade Alfa"), ("9002", "Cidade Beta"), ("9003", "Vila Gama")],
    ),
)
Q_MULTIPLA = (
    "Cores primárias",
    "Marque as cores primárias.",
    lambda i: _radios(
        i,
        "multiplaEscolha",
        "checkbox",
        [("8001", "Azul"), ("8002", "Verde-limão"), ("8003", "Vermelho")],
    ),
)
Q_VF = (
    "Afirmação",
    "O céu fictício é verde.",
    lambda i: _radios(i, "respostaVf", "radio", [("true", "Verdadeiro"), ("false", "Falso")]),
)
Q_DISSERTATIVA = (
    "Justifique",
    "Explique em poucas palavras.",
    lambda i: (
        f'<textarea name="form:dataTableQuestionario:{i}:respostaDissertativaLimiteCaracteres"'
        ' rows="4"></textarea><p>Número máximo de caracteres da resposta: <span id="form:'
        f'dataTableQuestionario:{i}:limiteCampoCaracteres">40</span></p>'
    ),
)
Q_NUMERICA = (
    "Conta",
    "Quanto é dois mais dois?",
    lambda i: (
        f'<input type="text" name="form:dataTableQuestionario:{i}:respostaNumerica" size="5" />'
    ),
)


def form_html(questoes: list[tuple], botoes: str, tempo: int = 3540, inicio: int = 1) -> str:
    linhas = "".join(
        _celula(i, inicio + i, t, e, campo(i)) for i, (t, e, campo) in enumerate(questoes)
    )
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
<div style="text-align:center;font-weight:bold;">Questionário Fictício 1</div>
<div id="relogio"><p><strong>Tempo restante:</strong></p><span id="relogioh"></span> horas</div>
<form id="form" name="form" method="post" action="{URL_FORM}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" />
<table class="rich-table tabelaQuestionario" id="form:dataTableQuestionario" width="100%">
<tbody id="form:dataTableQuestionario:tb">{linhas}</tbody></table>
<table class="formulario" width="100%"><tfoot><tr><td colspan="6">{botoes}</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id6" />
</form>
<script type="text/javascript">var formSubmetido = false;
var tempoRestante = {tempo};
</script></div></body></html>
"""


BOTAO_ENVIAR = (
    '<input type="submit" name="form:enviarRespostas" id="form:enviarRespostas" value="Enviar" '
    "onclick=\"onSubmitButton(); return confirm('Deseja enviar o questionário?')\" />"
)
BOTAO_SAIR = (
    '<input type="submit" name="form:botaoListarQuestionarios" value="Sair do Questionário" />'
)
BOTAO_PROXIMA = (
    '<input type="submit" name="form:proximaPergunta" value="Próxima Questão &gt;&gt;" />'
)
BOTAO_ULTIMA = '<input type="submit" name="form:botaoUltimaQuestao" value="Última Questão" />'
BOTAO_ANTERIOR = (
    '<input type="submit" name="form:anteriorPergunta" value="&lt;&lt; Questão Anterior" />'
)
BOTAO_ENVIAR_ULT = (
    '<input type="submit" name="form:enviarRespostasUlt" id="form:enviarRespostasUlt" '
    'value="Enviar" />'
)

FORM_TODAS = form_html(
    [Q_UNICA, Q_MULTIPLA, Q_VF, Q_DISSERTATIVA, Q_NUMERICA], BOTAO_ENVIAR + BOTAO_SAIR
)
PAGINA_1 = form_html([Q_UNICA], BOTAO_SAIR + BOTAO_ULTIMA + BOTAO_PROXIMA)
PAGINA_2 = form_html([Q_VF], BOTAO_ANTERIOR + BOTAO_ENVIAR_ULT + BOTAO_SAIR, inicio=2)

SUCESSO = """<html><body><div id="conteudo"><div id="painel-erros"><ul class="info"><li>Suas
respostas foram enviadas com sucesso!</li></ul></div><h2>Resultado</h2></div></body></html>"""
LIMITE = fx.turma_virtual().replace(
    '<div id="conteudo">',
    '<div id="conteudo"><div id="painel-erros"><ul class="erros"><li>Você já enviou o limite de '
    "tentativas para este questionário.</li></ul></div>",
)

RESPOSTAS_OK = {
    "capital do país fictício": "Cidade Beta",
    "Cores primárias": ["Azul", "c"],
    "3": "F",
    "Justifique": "Porque sim.",
    "Questão 5": "4",
}


# ----------------------------------------------------------------------------- unitários


def test_listagem_estrutura_do_jsp():
    q1, q2 = Q.parse_questionarios(LISTA)
    assert q1.acoes == ["Responder", "Visualizar resposta submetida"]
    assert q1.respondido is False  # só "Responder": ainda não respondido
    # "Visualizar resposta submetida" aparece em toda linha: não indica resposta
    assert q2.respondido is None and q2.acoes == ["Visualizar resposta submetida"]


def test_parse_intro():
    i = Q.parse_intro_questionario(intro_html())
    assert (i.tentativas_permitidas, i.tentativas_restantes) == (2, 1)
    assert i.periodo_texto == "Inicia em 01/12/2026 às 8h0 e finaliza em 31/12/2026 às 23h59"
    assert i.pode_responder and not i.tentativa_em_andamento
    assert i.regra_nota == "nota da melhor tentativa" and i.descricao == "Leia o capítulo 1."
    assert i.botao_acessar == ("j_id_jsp_5_1:j_id_jsp_5_9", "Acessar Questionário")
    assert i.form_id == "j_id_jsp_5_1"
    assert Q.parse_intro_questionario(intro_html(em_andamento=True)).tentativa_em_andamento
    nao = Q.parse_intro_questionario(intro_html(pode=False))
    assert nao.pode_responder is False and nao.tentativas_restantes is None


def test_parse_formulario_todas():
    f = Q.parse_formulario_questionario(FORM_TODAS)
    assert [q.tipo for q in f.questoes] == [
        "unica_escolha",
        "multipla_escolha",
        "verdadeiro_falso",
        "dissertativa",
        "numerica",
    ]
    u, m, vf, d, n = f.questoes
    assert (u.numero, u.titulo, u.enunciado) == (
        1,
        "Capital fictícia",
        "Qual a capital do país fictício?",
    )
    assert u.alternativas == ["Cidade Alfa", "Cidade Beta", "Vila Gama"]
    assert u.valores == ["9001", "9002", "9003"]
    assert m.campo == "form:dataTableQuestionario:1:multiplaEscolha"
    assert vf.alternativas == ["Verdadeiro", "Falso"] and d.limite == "40 caracteres"
    assert n.campo.endswith(":respostaNumerica") and n.limite is None
    assert set(f.botoes) == {"enviar", "sair"} and f.uma_por_vez is False
    assert f.tempo_restante == 3540 and f.form_id == "form"
    assert Q.parse_formulario_questionario(intro_html()) is None


def test_parse_formulario_uma_por_vez():
    f = Q.parse_formulario_questionario(PAGINA_1)
    assert f.uma_por_vez and set(f.botoes) == {"proxima", "ultima", "sair"}
    f2 = Q.parse_formulario_questionario(PAGINA_2)
    assert f2.questoes[0].numero == 2 and f2.botoes["enviar"][0] == "form:enviarRespostasUlt"


def test_casar_respostas_ok():
    f = Q.parse_formulario_questionario(FORM_TODAS)
    preench, problemas = Q.casar_respostas(f.questoes, RESPOSTAS_OK)
    assert problemas == []
    assert preench == {0: ["9002"], 1: ["8001", "8003"], 2: ["false"], 3: ["Porque sim."], 4: ["4"]}
    # letras, "a; c" e V/F por extenso, sem acento
    outras = {"1": "b)", "2": "a; c", "afirmacao": "verdadeiro", "4": "Ok", "5": "-1,5"}
    preench, problemas = Q.casar_respostas(f.questoes, outras)
    assert problemas == [] and preench[0] == ["9002"] and preench[1] == ["8001", "8003"]
    assert preench[2] == ["true"] and preench[4] == ["-1,5"]


def test_casar_respostas_problemas():
    f = Q.parse_formulario_questionario(FORM_TODAS)
    _, p = Q.casar_respostas(f.questoes, {"inexistente": "x", "1": "Cidade Delta"})
    assert "'inexistente' não corresponde a nenhuma questão." in p
    assert "Questão 1: alternativa 'Cidade Delta' não encontrada." in p
    assert any("Sem resposta para a(s) questão(ões) 2, 3, 4, 5" in x for x in p)
    _, p = Q.casar_respostas(f.questoes, {"1": "Cidade", "capital": "Vila Gama"})
    assert "Questão 1: alternativa 'Cidade' ambígua." in p
    assert any("recebeu duas respostas" in x for x in p)
    _, p = Q.casar_respostas(f.questoes, {"?": "a", "Justifique": "x" * 41, "5": "quatro"})
    assert any("mais de uma questão" in x for x in p)  # "?" está em vários enunciados
    assert any("passa do limite de 40 caracteres" in x for x in p)
    assert "Questão 5: a resposta deve ser um número." in p
    _, p = Q.casar_respostas(f.questoes, {"3": "talvez", "1": ["a", "b"]})
    assert "Questão 3: responda Verdadeiro ou Falso (V/F)." in p
    assert "Questão 1: informe uma única resposta." in p


def test_validar_respostas():
    assert Q.validar_respostas({}) and Q.validar_respostas("1: a")
    assert Q.validar_respostas({"1": " "}) == ["A resposta da questão '1' está vazia."]
    assert Q.validar_respostas({"1": []}) and Q.validar_respostas({"1": "a"}) == []


def test_montar_respostas_repete_checkbox():
    f = Q.parse_formulario_questionario(FORM_TODAS)
    preench, _ = Q.casar_respostas(f.questoes, RESPOSTAS_OK)
    pagina = httpx.Response(
        200, html=FORM_TODAS, request=httpx.Request("GET", "https://x" + URL_FORM)
    )
    sub = Q.montar_respostas(pagina, f, preench, "enviar")
    pares = list(sub.data.items())
    campo = "form:dataTableQuestionario:1:multiplaEscolha"
    assert [v for k, v in pares if k == campo] == ["8001", "8003"]
    assert ("form:enviarRespostas", "Enviar") in pares
    assert not any(k == "form:botaoListarQuestionarios" for k, _ in pares)
    assert sub.url == "https://x" + URL_FORM


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, intro: str | None = None, paginas: list[str] | None = None, final=SUCESSO):
        self.intro = intro or intro_html()
        self.paginas = list(paginas or [FORM_TODAS])
        self.final = final
        self.intros: list[dict] = []
        self.inicios: list[dict] = []
        self.navegacao: list[dict] = []
        self.envios: list[tuple[dict, list]] = []

    def __call__(self, req: httpx.Request, dados: dict):
        if req.method != "POST":
            return None
        path = req.url.path
        if path == "/sigaa/ava/index.jsf" and MENU_QUESTIONARIOS in dados:
            return httpx.Response(200, html=LISTA)
        if path == URL_LISTA and "formAva:j_id_jsp_7_40" in dados:
            self.intros.append(dados)
            return httpx.Response(200, html=self.intro)
        if path == URL_INTRO and "j_id_jsp_5_1:j_id_jsp_5_9" in dados:
            self.inicios.append(dados)
            return httpx.Response(200, html=self.paginas.pop(0))
        if path == URL_FORM:
            pares = parse_qsl(req.content.decode("ascii"), encoding="iso-8859-1")
            if "form:proximaPergunta" in dados:
                self.navegacao.append(dados)
                return httpx.Response(200, html=self.paginas.pop(0))
            if dados.get("form:enviarRespostas") == "Enviar" or "form:enviarRespostasUlt" in dados:
                self.envios.append((dados, pares))
                return httpx.Response(200, html=self.final)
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


async def test_previa_nao_inicia_nem_envia(ambiente):
    rotas, _ = ambiente()
    res = await Q.responder_questionario("TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is False and res["problemas"] == []
    p = res["previa"]
    assert p["questionario"] == "Questionário Fictício 1"
    assert (p["tentativas_permitidas"], p["tentativas_restantes"]) == (2, 1)
    assert p["regra_nota"] == "nota da melhor tentativa"
    assert p["respostas_a_enviar"][1] == {"questao": "Cores primárias", "resposta": ["Azul", "c"]}
    assert "botao_acessar" not in p and "form_id" not in p
    assert "NENHUMA tentativa foi iniciada" in res["aviso"] and "INICIAR" in res["aviso"]
    assert len(rotas.intros) == 1  # tela de instruções (só leitura)
    assert rotas.inicios == [] and rotas.envios == []


async def test_previa_fora_do_periodo(ambiente):
    rotas, _ = ambiente()
    res = await Q.responder_questionario("TST00001", "Encerrado", {"1": "a"})
    assert "fora do período" in res["problemas"][0]
    assert rotas.intros == [] and rotas.inicios == []
    res = await confirmar(Q.responder_questionario, "TST00001", "Encerrado", {"1": "a"})
    assert res["enviado"] is False and "fora do período" in res["erro"] and rotas.inicios == []


async def test_sem_tentativas_recusa_sem_iniciar(ambiente):
    for intro in (intro_html(pode=False), intro_html(restantes=0), intro_html(botao=False)):
        rotas, _ = ambiente(intro=intro)
        res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
        assert res["enviado"] is False and "erro" in res
        assert rotas.inicios == [] and rotas.envios == []


async def test_respostas_vazias_recusa_sem_iniciar(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", {})
    assert "Informe as respostas" in res["erro"] and rotas.inicios == []


async def test_questionario_inexistente(ambiente):
    ambiente()
    res = await Q.responder_questionario("TST00001", "Prova Final", {"1": "a"})
    assert "não encontrado" in res["erro"] and "Questionário Fictício 1" in res["erro"]


async def test_envio_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["questionarios:tst00001"] = (0.0, {"velho": True})
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Suas respostas foram enviadas com sucesso!" in res["mensagens"][0].replace("\n", " ")
    assert len(rotas.inicios) == 1
    assert rotas.inicios[0]["javax.faces.ViewState"] == "j_id5"
    assert "j_id_jsp_5_1:j_id_jsp_5_10" not in rotas.inicios[0]  # só o botão "Acessar"
    ((dados, pares),) = rotas.envios
    assert dados["form:dataTableQuestionario:0:unicaEscolha"] == "9002"
    assert [v for k, v in pares if k.endswith(":1:multiplaEscolha")] == ["8001", "8003"]
    assert dados["form:dataTableQuestionario:2:respostaVf"] == "false"
    assert dados["form:dataTableQuestionario:3:respostaDissertativaLimiteCaracteres"] == (
        "Porque sim."
    )
    assert dados["form:dataTableQuestionario:4:respostaNumerica"] == "4"
    assert (
        dados["javax.faces.ViewState"] == "j_id6" and "form:botaoListarQuestionarios" not in dados
    )
    assert "questionarios:tst00001" not in app._cache


async def test_respostas_nao_casam_nao_envia(ambiente):
    rotas, _ = ambiente()
    respostas = dict(RESPOSTAS_OK)
    respostas["capital do país fictício"] = "Cidade Delta"
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", respostas)
    assert res["enviado"] is False and res["tentativa_iniciada"] is True
    assert "NADA foi enviado" in res["erro"]
    assert res["problemas"] == ["Questão 1: alternativa 'Cidade Delta' não encontrada."]
    assert res["questoes"][0]["alternativas"] == [
        "a) Cidade Alfa",
        "b) Cidade Beta",
        "c) Vila Gama",
    ]
    assert res["questoes"][3]["limite"] == "40 caracteres"
    assert res["tempo_restante_segundos"] == 3540 and "INICIADA" in res["aviso"]
    assert len(rotas.inicios) == 1 and rotas.envios == []


async def test_tempo_esgotado_nao_envia(ambiente):
    rotas, _ = ambiente(paginas=[FORM_TODAS.replace("tempoRestante = 3540", "tempoRestante = 0")])
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is False and "tempo" in res["problemas"][0] and rotas.envios == []


async def test_sigaa_recusa_ao_acessar(ambiente):
    rotas, _ = ambiente(paginas=[LIMITE])
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is False and "limite de tentativas" in res["erro"]
    assert rotas.envios == []


async def test_sigaa_recusa_envio(ambiente):
    erro = '<html><body><ul class="erros"><li>O tempo para enviar esta resposta está expirado.'
    erro += "</li></ul></body></html>"
    ambiente(final=erro)
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is False and "expirado" in res["erro"]


async def test_uma_questao_por_vez(ambiente):
    rotas, _ = ambiente(paginas=[PAGINA_1, PAGINA_2])
    respostas = {"Capital fictícia": "Vila Gama", "céu fictício": "V"}
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", respostas)
    assert res["enviado"] is True
    ((nav1,),) = [rotas.navegacao]
    assert nav1["form:dataTableQuestionario:0:unicaEscolha"] == "9003"
    ((dados, _),) = rotas.envios
    assert dados["form:dataTableQuestionario:0:respostaVf"] == "true"
    assert dados["form:enviarRespostasUlt"] == "Enviar"


async def test_uma_questao_por_vez_nao_casa(ambiente):
    rotas, _ = ambiente(paginas=[PAGINA_1, PAGINA_2])
    respostas = {"Capital fictícia": "Vila Gama", "Pergunta inexistente": "V"}
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", respostas)
    assert res["enviado"] is False and res["tentativa_iniciada"] is True
    assert [q["numero"] for q in res["questoes"]] == [1, 2]
    assert len(rotas.navegacao) == 1 and rotas.envios == []  # percorreu, mas não enviou


async def test_confirmar_sem_token_nao_inicia(ambiente):
    rotas, _ = ambiente()
    res = await Q.responder_questionario("TST00001", "Fictício 1", RESPOSTAS_OK, confirmar=True)
    assert res["enviado"] is False and "falta o token_confirmacao" in res["erro"]
    assert res["token_confirmacao"]  # nova prévia com token
    res = await Q.responder_questionario(
        "TST00001", "Fictício 1", RESPOSTAS_OK, confirmar=True, token_confirmacao="1.ab.cd"
    )
    assert res["enviado"] is False and "NADA foi feito" in res["erro"]
    assert rotas.inicios == [] and rotas.envios == []


async def test_token_amarrado_as_respostas(ambiente):
    rotas, _ = ambiente()
    previa = await Q.responder_questionario("TST00001", "Fictício 1", RESPOSTAS_OK)
    outras = RESPOSTAS_OK | {"3": "V"}
    token = previa["token_confirmacao"]
    res = await Q.responder_questionario(
        "TST00001", "Fictício 1", outras, confirmar=True, token_confirmacao=token
    )
    assert res["enviado"] is False and "parâmetros mudaram" in res["erro"]
    assert rotas.inicios == [] and rotas.envios == []


async def test_timeout_no_envio_e_resultado_incerto(ambiente):
    rotas, fake = ambiente()

    def lento(req: httpx.Request, dados: dict):
        if req.url.path == URL_FORM:
            raise httpx.ReadTimeout("lento", request=req)

    fake.rotas.insert(0, lento)
    res = await confirmar(Q.responder_questionario, "TST00001", "Fictício 1", RESPOSTAS_OK)
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "listar_questionarios" in res["erro"] and len(rotas.inicios) == 1
