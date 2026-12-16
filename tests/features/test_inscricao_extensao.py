"""Inscrição on-line em ações de extensão: parsers (HTML sintético com a estrutura dos JSPs
públicos do SIGAA e da lista pública real da UNIR) e fluxo de escrita no FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import _formulario_inscricao as fi
from sigaa_mcp.features import inscricao_extensao as E

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .inscricoes_html import (
    PORTAL_PATH,
    campos_multipart,
    onclick,
    ops,
    pagina,
    portal,
    questionario,
    tempo_esgotado,
    texto,
)

LISTA_PATH = "/sigaa/public/extensao/paginaListaPeriodosInscricoesAbertosAtividades.jsf"
FORM_PATH = "/sigaa/public/extensao/paginaRealizaInscricaoCursosEventosExtensao.jsf"
LOGIN_PATH = "/sigaa/public/servicos_digitais/extensao/loginCursosEventosExtensao.jsf"
F = "formRealizaInscricaoCursoEventoExtensao"
L = "formListaCursosEventosExtensao"

PORTAL = portal({"Extensão": [("Consultar Ações", "j_id_jsp_1_40"), (E.MENU, "j_id_jsp_1_45")]})

CABECALHO = """<thead><tr><th rowspan="2" style="width: 50%;">Título</th>
<th rowspan="2" width="10%">Tipo</th><th rowspan="2">Inscrições até</th>
<th colspan="4" style="text-align:center;">Vagas</th><th rowspan="2" width="1%" />
<th rowspan="2" width="1%" /><th rowspan="2" width="1%" /></tr>
<tr><th>Total</th><th>Aprovadas</th><th>Pendentes</th><th>Restantes</th></tr></thead>"""


def _linha(
    titulo, tipo, ate, vagas, id_acao, id_periodo=None, inscrito=False, publica=False
) -> str:
    verde = "color:green;" if inscrito else ""
    total, aprov, pend, rest = vagas
    inscrever = (
        '<a title="Inscrever-se" href="/sigaa/link/public/extensao/acessarAreaInscrito">'
        '<img src="/sigaa/img/seta.gif"/></a>'
        if publica
        else f'<a href="#" title="Inscrever-se" onclick="'
        f"{onclick(L, 'j_id_jsp_2_31', idPeriodoAbertoSelecionado=id_periodo)}"
        '"><img src="/sigaa/img/seta.gif"/></a>'
    )
    detalhe = (
        f'<a href="#" title="Ver Detalhes do Curso ou Evento de Extensão. " onclick="'
        f"{onclick(L, 'j_id_jsp_2_30', idAtividadeExtensaoSelecionada=id_acao)}"
        '"><img src="/sigaa/img/view.gif"/></a>'
    )
    return f"""<tr class="linhaPar">
<td><span style="font-weight: bold; {verde}">{titulo}</span> <br/>
<font style="font-size: x-small;"> <i>Coordenação: PESSOA COORDENADORA FICTÍCIA</i> </font></td>
<td>{tipo}</td><td style="text-align:center">{ate}</td>
<td style="text-align:right">{total}</td><td style="text-align:right">{aprov}</td>
<td style="text-align:right">{pend}</td><td style="text-align:right">{rest}</td>
<td align="center">{detalhe}</td><td align="center">{inscrever}</td><td></td></tr>"""


MINI = """<tr id="atividade501" class="linhaPar" style="display: none"><td colspan="10">
<table class="subFormulario"><caption>Mini Atividades</caption><thead><tr>
<th>Título</th><th>Data Realização</th><th>Hora</th><th>Local</th></tr></thead>
<tr><td>Oficina de Testes</td><td>21/01/2027</td><td>14:00</td><td>Sala 1</td></tr>
</table></td></tr>"""


def lista(linhas: str, publica: bool = False, form_id: str = L) -> str:
    acao = "/sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf"
    return pagina(
        f"""<h2>Lista de Cursos e Eventos de Extensão com Períodos de Inscrição Abertos</h2>
<form id="{form_id}" name="{form_id}" method="post" action="{acao if publica else LISTA_PATH}">
<input type="hidden" name="{form_id}" value="{form_id}"/>
<table class="formulario"><caption>Busca por Ações de Extensão</caption>
<tr><td><input type="checkbox" name="{form_id}:selectBuscaTitulo"/></td><td>Título:</td>
<td><input type="text" name="{form_id}:buscaTitulo"/></td></tr></table>
<table class="listagem" style="width:100%;"><caption class="listagem">Inscrições Abertas
( 3 ) </caption>{CABECALHO}<tbody>{linhas}</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/></form>""",
        "Lista de Cursos e Eventos",
    )


def linhas_internas(inscrito_python: bool = False) -> str:
    return (
        _linha(
            "Curso Fictício de Python", "CURSO", "20/01/2027", (40, 10, 2, 28), "501",
            "9001", inscrito_python,
        )
        + MINI
        + _linha("Evento Lotado", "EVENTO", "15/01/2027", (10, 10, 0, 0), "502", "9002")
        + _linha("Semana de Testes", "EVENTO", "18/01/2027", (5, 1, 0, 4), "503", "9003", True)
    )  # fmt: skip


LISTA_INTERNA = lista(linhas_internas())
LISTA_INTERNA_INSCRITO = lista(linhas_internas(True))
LISTA_PUBLICA = lista(
    _linha("Curso Fictício de Python", "CURSO", "20/01/2027", (40, 10, 2, 28), "501", publica=True)
    + MINI
    + _linha("Evento Lotado", "EVENTO", "15/01/2027", (10, 10, 0, 0), "502", publica=True),
    publica=True,
)
LISTA_VAZIA = pagina(
    f'<form id="{L}" name="{L}" method="post" action="{LISTA_PATH}">'
    '<center style="color:red;"><i>Nenhum Curso ou Evento de Extensão com período de inscrição '
    "aberto </i></center></form>",
    "Lista",
)
LOGIN_GOV = """<html><body><div class="login"><h1>Acesso ao sistema</h1>
<form id="form-login" name="form-login" method="post" action="/sigaa/public/servicos_digitais/extensao/loginCursosEventosExtensao.jsf">
<input type="hidden" name="form-login" value="form-login"/>
<a href="#" onclick="jsfcljs(document.getElementById('form-login'),{'form-login:j_id_1':'x'},'');return false">Entrar com gov.br</a>
<input type="hidden" name="javax.faces.ViewState" value="j_id2"/></form></div></body></html>"""


def formulario(extra: str = "", taxa: bool = False, arquivo_obrigatorio: bool = True) -> str:
    req = "required" if arquivo_obrigatorio else ""
    taxa_html = (
        f"""<tr><td colspan="4" class="subFormulario">Taxa de Matrícula</td></tr>
<tr><td colspan="4"><div class="descricaoOperacao"><p><strong>IMPORTANTE: Antes de realizar a
inscrição esteja ciente de que em nenhuma hipótese será possível devolver o valor pago.</strong></p>
<p><input type="checkbox" name="{F}:j_id_jsp_3_20"/> Concordo com os termos acima descritos</p>
</div></td></tr><tr><th class="obrigatorio">Modalidade de Participação:</th><td>
<select name="{F}:comboModalidades"><option value="-1">-- SELECIONE --</option>
<option value="1">ESTUDANTE</option></select></td></tr>"""
        if taxa
        else ""
    )
    return pagina(
        f"""<div class="descricaoOperacao"><p>Caro Usuário,</p><p>Abaixo o formulário de
inscrição no CURSO <b><i>Curso Fictício de Python</i></b></p></div>
<form id="{F}" name="{F}" method="post" action="{FORM_PATH}" enctype="multipart/form-data">
<input type="hidden" name="{F}" value="{F}"/>
<table class="formulario" style="width: 100%;"><caption>Formulário de Inscrição</caption>
<tr><td colspan="4" class="subFormulario">Dados da Atividade</td></tr>
<tr><td colspan="4" style="font-weight: bold;">Curso Fictício de Python</td></tr>
<tr><th>Coordenador:</th><td>PESSOA COORDENADORA FICTÍCIA</td></tr>
<tr><th>Vagas Restantes:</th><td style="font-weight: bold;">28</td></tr>
<tr><th>Unidade Proponente:</th><td>DEPARTAMENTO FICTÍCIO</td></tr>
<tr><td colspan="4" style="color: green;">Essa inscrição exige a confirmação do coordenador
para que seja efetivada</td></tr>
<tr><td colspan="4" class="subFormulario">Instruções</td></tr>
<tr><td colspan="4"><div class="descricaoOperacao" style="width: 97%;"><div>Traga um notebook
carregado.</div></div></td></tr>
<tr><td colspan="4" class="subFormulario">Vínculo</td></tr>
<tr><th class="obrigatorio">Instituição:</th><td colspan="3"><input id="{F}:instituicao"
type="text" name="{F}:instituicao" value="" maxlength="60"/></td></tr>{taxa_html}
<tr><td colspan="4" class="subFormulario">Arquivo</td></tr>
<tr><th class="{req}"> Descrição do Arquivo:</th><td colspan="3"><input id="{F}:descricao"
type="text" name="{F}:descricao" maxlength="90"/></td></tr>
<tr><th class="{req}">Arquivo:</th><td colspan="3"><input id="{F}:uFile" type="file"
name="{F}:uFile"/></td></tr>{extra}
<tr><td colspan="6" class="subFormulario"> Questionário para Inscrição: Perfil</td></tr>
<tr><td colspan="6">{questionario(F)}</td></tr>
<tfoot><tr><td colspan="4"><input type="submit" name="{F}:cmdButRealizarInscricao"
value="Confirmar Inscrição" onclick="return confirm('Confirma a inscrição nessa Atividade ?');"/>
<input type="submit" name="{F}:cmdButCancelar" value="Cancelar"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7"/></form>""",
        "Inscreve-se no curso ou evento de extensão selecionado",
    )


FORMULARIO = formulario()
SUCESSO = pagina(
    '<div id="painel-mensagens"><div class="alert alert-info">Inscrição submetida com sucesso!'
    "</div></div><p>Minhas inscrições</p>",
    "Área de Inscritos",
)
RECUSA = pagina(ops("O período de inscrição foi encerrado."), "Formulário de Inscrição")
RESPOSTAS = {"1": "verdadeiro", "nível": "intermediario", "3": ["Python", "C"], "4": "Aprender"}


# ----------------------------------------------------------------------------- unitários


def test_parse_lista_publica_real():
    linhas, msgs = E.parse_acoes_abertas(LISTA_PUBLICA)
    assert msgs == [] and len(linhas) == 2
    a = linhas[0].acao
    assert (a.numero, a.id, a.titulo, a.tipo) == (1, "501", "Curso Fictício de Python", "CURSO")
    assert a.coordenacao == "PESSOA COORDENADORA FICTÍCIA"
    assert a.inscricoes_ate == "2027-01-20"
    assert (a.vagas_total, a.vagas_aprovadas, a.vagas_pendentes, a.vagas_restantes) == (
        40,
        10,
        2,
        28,
    )
    assert a.mini_atividades == [
        {"Título": "Oficina de Testes", "Data Realização": "21/01/2027", "Hora": "14:00",
         "Local": "Sala 1"}
    ]  # fmt: skip
    assert a.inscrito is None and linhas[0].link_inscricao is None  # link público (GET)
    assert linhas[1].acao.vagas_restantes == 0


def test_parse_lista_interna():
    linhas, _ = E.parse_acoes_abertas(LISTA_INTERNA)
    assert [li.acao.inscrito for li in linhas] == [False, False, True]
    assert all(li.link_inscricao is not None for li in linhas)
    assert [li.acao.id for li in linhas] == ["501", "502", "503"]


def test_parse_lista_vazia_e_layout():
    linhas, msgs = E.parse_acoes_abertas(LISTA_VAZIA)
    assert linhas == []
    assert msgs == ["Nenhum Curso ou Evento de Extensão com período de inscrição aberto"]
    with pytest.raises(SigaaError, match="não reconhecida"):
        E.parse_acoes_abertas("<html><body><p>Página nova</p></body></html>")


def test_eh_login_externo():
    req = httpx.Request("GET", f"https://sigaa.exemplo{LOGIN_PATH}")
    assert E.eh_login_externo(httpx.Response(200, html=LOGIN_GOV, request=req))
    req2 = httpx.Request("POST", f"https://sigaa.exemplo{LISTA_PATH}")
    assert not E.eh_login_externo(httpx.Response(200, html=LISTA_INTERNA, request=req2))


def test_parse_formulario():
    f = E.parse_formulario(FORMULARIO)
    assert f is not None and f.botao["name"] == f"{F}:cmdButRealizarInscricao"
    assert f.titulo == "Curso Fictício de Python"
    assert f.dados == {
        "Coordenador": "PESSOA COORDENADORA FICTÍCIA",
        "Vagas Restantes": "28",
        "Unidade Proponente": "DEPARTAMENTO FICTÍCIO",
    }
    assert f.instrucoes == "Traga um notebook carregado."
    assert f.exige_confirmacao_coordenador and f.arquivo_obrigatorio and not f.cobra_taxa
    assert f.desconhecidos == []
    assert [(p.numero, p.tipo, p.obrigatoria) for p in f.perguntas] == [
        (1, fi.VF, True),
        (2, fi.UNICA, True),
        (3, fi.MULTIPLA, False),
        (4, fi.DISSERTATIVA, False),
        (5, fi.NUMERICA, False),
        (6, fi.ARQUIVO, False),
    ]
    assert [a.rotulo for a in f.perguntas[1].alternativas] == [
        "Básico",
        "Intermediário",
        "Avançado",
    ]
    assert E.parse_formulario(LISTA_INTERNA) is None


def test_parse_formulario_taxa_e_desconhecidos():
    f = E.parse_formulario(formulario(taxa=True))
    assert f.cobra_taxa and any("IMPORTANTE" in t for t in f.termos) and f.desconhecidos == []
    extra = f'<tr><th>Senha:</th><td><input type="password" name="{F}:senha"/></td></tr>'
    f = E.parse_formulario(formulario(extra=extra))
    assert f.desconhecidos == ["Senha"]


def test_resolver_respostas():
    perguntas = E.parse_formulario(FORMULARIO).perguntas
    r = fi.resolver_respostas(perguntas, RESPOSTAS)
    t = f"{F}:dataTableQuestionario"
    assert r.problemas == []
    assert r.dados == {
        f"{t}:0:respostaVf": "true",
        f"{t}:1:unicaEscolha": "12",
        f"{t}:2:multiplaEscolha": ["21", "23"],
        f"{t}:3:respostaDissertativa": "Aprender",
    }
    assert r.previa[1]["resposta"] == "Intermediário"
    assert r.previa[2]["resposta"] == ["Python", "C"]
    r = fi.resolver_respostas(perguntas, {"1": "talvez", "5": "dez", "9": "x", "3": "Python; C"})
    assert any("verdadeiro/falso" in p for p in r.problemas)
    assert any("número inteiro" in p for p in r.problemas)
    assert any("'9' não existe" in p for p in r.problemas)
    assert any("pergunta 2" in p and "obrigatória" in p for p in r.problemas)
    assert r.dados[f"{t}:2:multiplaEscolha"] == ["21", "23"]
    r = fi.resolver_respostas(perguntas, {"6": "/tmp/x.pdf", "2": "Mestre", "1": "falso"})
    assert any("documentos" in p for p in r.problemas)
    assert any("única alternativa" in p for p in r.problemas)


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, modo: str = "interna", formulario_html: str = FORMULARIO):
        self.modo = modo  # interna | gov | vazia | recusa | timeout
        self.form = formulario_html
        self.inscrito = False
        self.cliques_inscrever: list[dict] = []
        self.envios: list[dict] = []
        self.gets_publicos = 0

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=PORTAL)
        if req.method == "GET" and path.endswith("AtividadesPublico.jsf"):
            self.gets_publicos += 1
            return httpx.Response(200, html=LISTA_PUBLICA)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_45" in dados:
            if self.modo == "gov":
                return httpx.Response(200, html=LOGIN_GOV)
            if self.modo == "vazia":
                return httpx.Response(200, html=LISTA_VAZIA)
            return httpx.Response(
                200, html=LISTA_INTERNA_INSCRITO if self.inscrito else LISTA_INTERNA
            )
        if path == LISTA_PATH and f"{L}:j_id_jsp_2_31" in dados:
            self.cliques_inscrever.append(dados)
            return httpx.Response(200, html=self.form)
        if path == FORM_PATH:
            self.envios.append(campos_multipart(req))
            if self.modo == "timeout":
                return tempo_esgotado(req)
            if self.modo == "recusa":
                return httpx.Response(200, html=RECUSA)
            self.inscrito = True
            return httpx.Response(200, html=SUCESSO)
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


@pytest.fixture
def anexo(tmp_path):
    p = tmp_path / "comprovante.pdf"
    p.write_bytes(b"%PDF-1.4 ficticio")
    return p


async def test_acoes_com_inscricao_aberta(ambiente):
    rotas, fake = ambiente()
    res = await E.acoes_com_inscricao_aberta()
    assert res["total"] == 2 and res["acoes"][0]["titulo"] == "Curso Fictício de Python"
    assert "inscrever_acao_extensao" in res["observacao"]
    res = await E.acoes_com_inscricao_aberta(termo="lotado")
    assert [a["id"] for a in res["acoes"]] == ["502"]
    assert rotas.gets_publicos == 1  # cache
    assert not [p for p, _ in fake.posts if not p.startswith("/sigaa/logar.do")]


async def test_previa_gov_br_sem_token(ambiente, anexo):
    rotas, _fake = ambiente(modo="gov")
    res = await E.inscrever_acao_extensao("python", arquivo=str(anexo))
    assert res["inscrito"] is False and res["token_confirmacao"] is None
    assert any("gov.br" in p for p in res["problemas"])
    p = res["previa"]
    assert p["acao"] == "Curso Fictício de Python" and p["arquivo"]["nome"] == "comprovante.pdf"
    assert "NÃO pode ser desfeita" in p["compromisso"]
    res = await confirmar(E.inscrever_acao_extensao, "python")
    assert res["inscrito"] is False and "gov.br" in res["erro"]
    assert rotas.cliques_inscrever == [] and rotas.envios == []


async def test_previa_nao_envia(ambiente, anexo):
    rotas, _ = ambiente()
    res = await E.inscrever_acao_extensao(
        "1", respostas=RESPOSTAS, arquivo=str(anexo), descricao_arquivo="Comprovante"
    )
    assert res["inscrito"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["instituicao"] == E.INSTITUICAO_PADRAO and p["descricao_arquivo"] == "Comprovante"
    assert p["arquivo"]["tamanho_bytes"] == 17 and len(p["arquivo"]["sha256"]) == 16
    assert p["exige_confirmacao_do_coordenador"] is True
    assert p["questionario"][1]["resposta"] == "Intermediário"
    assert p["dados_da_acao"]["Vagas Restantes"] == "28"
    assert len(rotas.cliques_inscrever) == 1  # só abriu o formulário
    assert rotas.cliques_inscrever[0]["idPeriodoAbertoSelecionado"] == "9001"
    assert rotas.envios == []


async def test_confirmar_sem_token_nao_envia(ambiente, anexo):
    rotas, _ = ambiente()
    res = await E.inscrever_acao_extensao(
        "python", respostas=RESPOSTAS, arquivo=str(anexo), confirmar=True
    )
    assert res["inscrito"] is False and res["erro"].startswith("NADA foi feito")
    assert res["token_confirmacao"] and rotas.envios == []


async def test_inscricao_confirmada(ambiente, anexo):
    rotas, _ = ambiente()
    app._cache["extensao:acoes:x"] = (0.0, "velho")
    res = await confirmar(
        E.inscrever_acao_extensao,
        "python",
        respostas=RESPOSTAS,
        arquivo=str(anexo),
        instituicao="Universidade Fictícia",
    )
    assert res["inscrito"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Inscrição submetida com sucesso!"]
    assert res["verificacao"] == {"inscrito": True}
    assert "extensao:acoes:x" not in app._cache
    (env,) = rotas.envios
    t = f"{F}:dataTableQuestionario"
    assert texto(env, f"{F}:instituicao") == "Universidade Fictícia"
    assert texto(env, f"{F}:descricao") == "comprovante.pdf"
    assert env[f"{F}:uFile"] == [("comprovante.pdf", b"%PDF-1.4 ficticio")]
    assert env[f"{t}:5:j_id_jsp_9_40"][0][1] == b""  # arquivo vazio, como o navegador
    assert texto(env, f"{t}:0:respostaVf") == "true"
    assert texto(env, f"{t}:1:unicaEscolha") == "12"
    assert [v for _, v in env[f"{t}:2:multiplaEscolha"]] == [b"21", b"23"]
    assert texto(env, f"{F}:cmdButRealizarInscricao") == "Confirmar Inscrição"
    assert f"{F}:cmdButCancelar" not in env
    assert texto(env, "javax.faces.ViewState") == "j_id7"


async def test_problemas_ja_inscrito_sem_vagas(ambiente):
    rotas, _ = ambiente()
    res = await E.inscrever_acao_extensao("Semana de Testes")
    assert any("já está inscrito" in p for p in res["problemas"])
    res = await confirmar(E.inscrever_acao_extensao, "Evento Lotado")
    assert res["inscrito"] is False and "esgotadas" in res["erro"]
    assert rotas.cliques_inscrever == [] and rotas.envios == []


async def test_campos_obrigatorios_taxa_e_desconhecidos(ambiente):
    extra = f'<tr><th>Senha:</th><td><input type="password" name="{F}:senha"/></td></tr>'
    rotas, _ = ambiente(formulario_html=formulario(extra=extra, taxa=True))
    res = await E.inscrever_acao_extensao("python")
    probs = " | ".join(res["problemas"])
    assert "exige um arquivo" in probs and "pergunta 1" in probs and "pergunta 2" in probs
    assert "cobra taxa" in probs and "Senha" in probs
    assert res["token_confirmacao"] is None
    res = await confirmar(E.inscrever_acao_extensao, "python")
    assert res["inscrito"] is False and rotas.envios == []


async def test_upload_recusado_antes_do_sigaa(ambiente, tmp_path):
    rotas, fake = ambiente()
    segredo = tmp_path / ".env"
    segredo.write_text("SEGREDO=1")
    res = await E.inscrever_acao_extensao("python", arquivo=str(segredo))
    assert "não pode ser enviado" in res["erro"]
    res = await E.inscrever_acao_extensao("python", documentos={"6": str(segredo)})
    assert "não pode ser enviado" in res["erro"]
    assert fake.posts == [] and rotas.envios == []


async def test_sem_acoes_abertas(ambiente):
    rotas, _ = ambiente(modo="vazia")
    res = await E.inscrever_acao_extensao("python")
    assert "Nenhum Curso ou Evento" in res["erro"]
    assert rotas.cliques_inscrever == []


async def test_acao_inexistente(ambiente):
    _, _ = ambiente()
    res = await E.inscrever_acao_extensao("Astronomia")
    assert "não encontrado" in res["erro"]


async def test_recusa_do_sigaa(ambiente, anexo):
    rotas, _ = ambiente(modo="recusa")
    res = await confirmar(
        E.inscrever_acao_extensao, "python", respostas=RESPOSTAS, arquivo=str(anexo)
    )
    assert res["inscrito"] is False and "período de inscrição foi encerrado" in res["erro"]
    assert len(rotas.envios) == 1 and "verificacao" not in res


async def test_timeout_resultado_incerto(ambiente, anexo):
    rotas, _ = ambiente(modo="timeout")
    res = await confirmar(
        E.inscrever_acao_extensao, "python", respostas=RESPOSTAS, arquivo=str(anexo)
    )
    assert res["inscrito"] is None and res["resultado_incerto"] is True
    assert "acoes_com_inscricao_aberta" in res["erro"] and len(rotas.envios) == 1


async def test_sem_dados_pessoais(ambiente, anexo):
    ambiente()
    res = await E.inscrever_acao_extensao("python", respostas=RESPOSTAS, arquivo=str(anexo))
    assert "@" not in str(sem_token(res))
