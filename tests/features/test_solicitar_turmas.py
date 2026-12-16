"""Solicitações de turma (específica, férias e pós-graduação): parsers e fluxos de escrita no
FakeSigaa.

HTML sintético com a estrutura real (telas iniciais e lista de turmas da pós vistas na UNIR
em 16/12/2026; busca, confirmação, conclusão e cancelamento pelas JSPs públicas do SIGAA;
veja docs/features/solicitar_turmas.md). Nenhum teste fala com o SIGAA real.
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import solicitar_turmas as S

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .portal_ensino import Roteador, confirma_senha, info, interna, link, portal

FORM_PATH = "/sigaa/graduacao/solicitacao_ensino_individual/form.jsf"
CONF_PATH = "/sigaa/graduacao/solicitacao_ensino_individual/confirma_solicitacao.jsf"
LISTA_PATH = "/sigaa/graduacao/solicitacao_ensino_individual/lista.jsf"
OPCOES_PATH = "/sigaa/graduacao/matricula/pos/opcoes_programas_pos.jsf"
TURMAS_PATH = "/sigaa/graduacao/matricula/pos/turmas_abertas.jsf"
SEL_PATH = "/sigaa/graduacao/matricula/pos/turmas_selecionadas.jsf"
RESUMO_PATH = "/sigaa/graduacao/matricula/pos/resumo_solicitacoes.jsf"

BOTAO_BUSCAR = "formBusca:buscarComponente"
BOTAO_SELECIONAR = "selecionarTurma:j_id_jsp_8_3"
BOTAO_CONFIRMAR = "j_id_jsp_9_1:comprovante"


# --------------------------------------------------------------------------- HTML sintético


def form_busca(tipo: str = "Específica", resultados: str = "") -> str:
    corpo = f"""<table width="100%" class="subFormulario"></table>
<div id="ajuda" class="descricaoOperacao"><p>Regra fictícia: apenas componentes obrigatórios do
currículo, com 75% do curso integralizado.</p></div><br>
<form id="formBusca" name="formBusca" method="post" action="{FORM_PATH}"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formBusca" value="formBusca" />
<input type="hidden" name="formBusca:j_id_jsp_7_1" value="false" />
<table class="formulario" width="75%"><caption>Buscar Componente Curricular</caption>
<tr><td><input type="radio" id="checkCodigo" name="paramBusca" value="codigo" class="noborder"
 title="Código"></td><td><label for="checkCodigo">Código:</label></td><td><input type="text"
 name="formBusca:codigo" id="formBusca:codigo" size="10" maxlength="7"/></td></tr>
<tr><td><input type="radio" id="checkNome" name="paramBusca" value="nome" class="noborder"
 title="Nome"></td><td><label for="checkNome">Nome:</label></td><td><input type="text"
 name="formBusca:nome" id="formBusca:nome" size="60"/></td></tr>
<tfoot><tr><td colspan="3"><input type="submit" name="{BOTAO_BUSCAR}" id="{BOTAO_BUSCAR}"
 value="Buscar" /><input type="submit" name="formBusca:cancelar" value="Cancelar" /></td></tr>
</tfoot></table><input type="hidden" name="javax.faces.ViewState" value="j_id20" /></form>
{resultados}"""
    return interna(f"Solicitação de Turma {tipo}", corpo)


def resultados(*componentes: tuple[str, str, bool], cumpre: str = "") -> str:
    linhas = []
    for i, (cod, nome, ativo) in enumerate(componentes):
        dis = "" if ativo else ' disabled="disabled"'
        linhas.append(
            f"""<tr class="linhaPar"><td>{cod}</td><td>{nome} - 60h</td>
<td align="center">{"Sim" if ativo else "Não"}</td><td><input type="image"
 name="{BOTAO_SELECIONAR}{"" if i == 0 else f"j_id_{i}"}" src="/sigaa/img/seta.gif"
 title="Selecionar Turma"{dis} /></td></tr>"""
        )
        if cumpre and i == 0:
            linhas.append(
                f'<tr class="linhaImpar"><td colspan="6"><i>Cumpre {cumpre}</i></td></tr>'
            )
    return f"""<div class="descricaoOperacao"><p>Caro Aluno,</p><p>Selecione abaixo o componente
curricular que deseja cursar como Turma Específica.</p><p><strong>Atenção!</strong> Se a
solicitação for aceita você será matriculado automaticamente na turma.</p></div>
<div class="infoAltRem"><img src="/sigaa/img/seta.gif" />: Selecionar Turma</div>
<table class="listagem"><caption class="listagem">Componentes Curriculares Encontrados</caption>
<thead><tr><td width="10%">Código</td><td>Nome</td><td>Ativo</td><td width="2%"></td></tr></thead>
<tbody><form id="selecionarTurma" name="selecionarTurma" method="post" action="{FORM_PATH}">
<input type="hidden" name="selecionarTurma" value="selecionarTurma" />{"".join(linhas)}
<input type="hidden" name="javax.faces.ViewState" value="j_id21" /></form></tbody></table>"""


def confirma(codigo: str = "TST0001", extra: str = "") -> str:
    corpo = f"""<div class="descricaoOperacao"><p>Caro Discente,</p><P>Por favor, confirme com
calma os dados abaixo de sua solicitação antes de prosseguir.</P></div>
<form id="j_id_jsp_9_1" name="j_id_jsp_9_1" method="post" action="{CONF_PATH}">
<input type="hidden" name="j_id_jsp_9_1" value="j_id_jsp_9_1" />
<table class="listagem" style="width: 100%"><tbody><tr><td colspan="2">
<table class="listagem" style="width:100%"><caption>Dados Gerais do Componente Curricular
</caption><tr><th width="30%">Código:</th><td align="left">{codigo}</td></tr>
<tr><th>Nome:</th><td>DISCIPLINA FICTÍCIA A</td></tr>
<tr><th>Tipo do Componente Curricular:</th><td>DISCIPLINA</td></tr>
<tr><th>Programa:</th><td><input type="hidden" value="5" name="idComponente" />
<input type="image" name="j_id_jsp_9_1:j_id_jsp_9_4" src="/sigaa/img/report.png"
 title="Ver Componente Curricular" /><input type="submit" name="j_id_jsp_9_1:j_id_jsp_9_5"
 value="Consultar Programa do Componente" /></td></tr>
<tr><th>Carga Horária Teórica:</th><td>60 h.</td></tr></table></td></tr>{extra}
<tr><th class="rotulo" width="35%">Data Solicitação:</th><td>16/12/2030</td></tr></tbody>
<tfoot><tr><td colspan="2"><input type="submit" name="{BOTAO_CONFIRMAR}"
 id="{BOTAO_CONFIRMAR}" value="Confirmar Solicitação" /><input type="submit"
 name="j_id_jsp_9_1:voltar" value="&lt;&lt; Voltar" /><input type="submit"
 name="j_id_jsp_9_1:cancelar" value="Cancelar" /></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id22" /></form>"""
    return interna("Solicitação de Turma Específica", corpo)


CONCLUIDO = interna(
    "Solicitação de Turma Específica",
    """<form id="j_id_jsp_9_9" name="j_id_jsp_9_9" method="post" action="/x.jsf">
<table class="listagem" style="width: 100%"><caption>Solicitações de turma Específica</caption>
<tbody><tr><th class="rotulo">Nº Solicitação:</th><td>4321</td></tr>
<tr><th class="rotulo">Componente:</th><td>TST0001 - DISCIPLINA FICTÍCIA A</td></tr>
<tr><th class="rotulo">Data Solicitação:</th><td>16/12/2030</td></tr>
<tr><th class="rotulo">Situação:</th><td>SOLICITADA</td></tr></tbody></table></form>""",
    info("Solicitação cadastrada com sucesso!"),
)


def lista_enviadas(situacao: str = "SOLICITADA", mensagem: str = "", cancelavel=True) -> str:
    botao = (
        f"""<form id="j_id_jsp_10_1" name="j_id_jsp_10_1" method="post" action="{LISTA_PATH}">
<input type="hidden" name="j_id_jsp_10_1" value="j_id_jsp_10_1" /><input type="hidden"
 value="55" name="id" /><input type="image" src="/sigaa/img/cronograma/remover.gif"
 name="j_id_jsp_10_1:j_id_jsp_10_3" alt="Cancelar Solicitação" title="Cancelar Solicitação"
 onclick="if (!confirm('Tem certeza que deseja cancelar?')) return false" />
<input type="hidden" name="javax.faces.ViewState" value="j_id23" /></form>"""
        if cancelavel
        else ""
    )
    corpo = f"""<div class="descricaoOperacao"><p>Aqui você pode acompanhar o andamento.</p></div>
<table class="listagem" style="width: 100%"><caption class="listagem">Solicitações de Turma
Específica Realizadas</caption><thead><tr><td>Componente</td><td width="15%">Data Solicitação
</td><td width="18%">Situação</td><td width="2%"></td></tr></thead>
<tr class="linhaPar"><td>TST0001 - DISCIPLINA FICTÍCIA A</td><td>01/03/2030</td>
<td>{situacao}</td><td>{botao}</td></tr></table>"""
    return interna("Solicitações de Turma Específica", corpo, info(mensagem) if mensagem else "")


PROGRAMAS = interna(
    "Solicitar Matrícula em Turma de Pós-graduação &gt; Tela Inicial",
    f"""<div class="descricaoOperacao"><p><b>Caro(a) Aluno(a),</b></p><p>Vale lembrar que a
efetivação das solicitações de matrícula estão sujeitas a aprovação do seu Coordenador.</p></div>
<div class="box-geral"><form id="j_id_jsp_11_1" name="j_id_jsp_11_1" method="post"
 action="{OPCOES_PATH}"><input type="hidden" name="j_id_jsp_11_1" value="j_id_jsp_11_1" />
<table class="listagem"><caption>Lista de Programas com Matrículas Abertas</caption>
<thead><tr><th></th><th></th></tr></thead>
<tr class="linhaPar"><td>{link("j_id_jsp_11_1", "j_id_jsp_11_2", "PROGRAMA FICTÍCIO DE PÓS EM COMPUTAÇÃO", "'idUnidade':'2054'", **{"class": "linkTurma"})}</td>
<td>{link("j_id_jsp_11_1", "j_id_jsp_11_3", '<img src="/sigaa/img/avancar.gif"/>', "'idUnidade':'2054'", **{"class": "linkTurma"})}</td></tr>
<tr class="linhaImpar"><td>{link("j_id_jsp_11_1", "j_id_jsp_11_2j_id_1", "PROGRAMA FICTÍCIO DE PÓS EM FILOSOFIA", "'idUnidade':'919'", **{"class": "linkTurma"})}</td>
<td></td></tr></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id24" /></form></div>""",
)


def _turma_pos(tid: str, cod: str, nome: str, estado: str = "livre") -> str:
    chk = {
        "livre": f'<input type="checkbox" name="selecaoTurmas" onclick="markCheck(this)" '
        f'value="{tid}" id="turma_{tid}CHK" class="noborder" />',
        "ja": f'<input type="checkbox" name="selecaoTurmas" value="{tid}" id="turma_{tid}CHK" '
        'class="noborder" checked="checked" disabled="true" />',
        "negada": "",
    }[estado]
    return f"""<tr class="disciplina no-hover"><td colspan="10"><a href="javascript:void(0);"
 onclick="PainelComponente.show(1);" title="Ver Detalhes do Componente Curricular">{cod} -
{nome}</a></td></tr><tr class="linhaPar" style="font-size: xx-small" id="turma_{tid}TR">
<td width="2%"><a href="javascript:void(0);" onclick="PainelTurma.show({tid});"><img
 src="/sigaa/img/graduacao/matriculas/zoom.png" /></a></td><td width="2%">{chk}</td>
<td><label for="turma_{tid}CHK">Turma 01</label></td><td><label>DOCENTE FICTÍCIO</label></td>
<td><label>REGULAR</label></td><td><label>24T12 (01/03/2030 - 30/06/2030)</label></td>
<td><label>Sala 1</label></td><td><label>3/20 alunos</label></td></tr>"""


TURMAS_POS = interna(
    "Solicitar Matrícula em Turma de Pós-graduação &gt; Turmas Abertas do Programa",
    f"""<div class="descricaoOperacao"><p>Selecione uma ou mais turmas da lista abaixo.</p></div>
<div class="box-secao"><form id="formBotoesSuperiores" name="formBotoesSuperiores" method="post"
 action="{TURMAS_PATH}"><input type="hidden" name="formBotoesSuperiores"
 value="formBotoesSuperiores" />{link("formBotoesSuperiores", "btaoVoltarTelaInicial", "Voltar à tela inicial")}
<input type="hidden" name="javax.faces.ViewState" value="j_id25" /></form></div>
<form id="form" name="form" method="post" action="{TURMAS_PATH}"><input type="hidden"
 name="form" value="form" /><table class="listagem" id="lista-turmas-extra"><caption>Turmas
Abertas Encontradas</caption><thead><tr><th colspan="2"> </th><th> Turma </th>
<th> Docente(s) </th><th> Tipo </th><th> Horário </th><th> Local </th><th> Capacidade</th></tr>
</thead><tbody><tr class="periodo no-hover"><td colspan="10"><b>PROGRAMA FICTÍCIO DE PÓS EM
COMPUTAÇÃO</b></td></tr>{_turma_pos("9001", "PPGX001", "TÓPICOS FICTÍCIOS")}
{_turma_pos("9002", "PPGX002", "SEMINÁRIO FICTÍCIO", "ja")}
{_turma_pos("9003", "PPGX003", "ESTÁGIO FICTÍCIO", "negada")}</tbody><tfoot><tr><td colspan="10">
<input type="image" name="form:cmdTurmas" src="/sigaa/img/graduacao/matriculas/adicionar.gif"
 title="Adicionar as turmas selecionadas à solicitação de matrícula" /><br/>
{link("form", "botaoAdiiconarTurmas", "Adicionar Turmas", id="form:botaoAdiiconarTurmas")}
</td></tr></tfoot></table><input type="hidden" name="javax.faces.ViewState" value="j_id25" />
</form>""",
)


def _linhas_sel(*turmas: tuple[str, str]) -> str:
    return "".join(
        f"""<tr class="linhaPar"><td class="text-center">01</td><td width="80px"><a href="#">{c}
</a></td><td><div><b>{n}</b></div><div><small>Docente(s): DOCENTE FICTÍCIO</small></div></td>
<td class="text-center"> 45 </td><td class="text-center acoes"></td></tr>"""
        for c, n in turmas
    )


def selecionadas(*turmas: tuple[str, str]) -> str:
    return interna(
        "Solicitar Matrícula em Turma de Pós-graduação",
        f"""<div class="box-secao"><form id="formBotoesSuperiores" name="formBotoesSuperiores"
 method="post" action="{SEL_PATH}"><input type="hidden" name="formBotoesSuperiores"
 value="formBotoesSuperiores" /><ul><li>{link("formBotoesSuperiores", "btaoVoltarTelaInicial", "Voltar à tela inicial")}</li>
<li class="item-confirmacao">{link("formBotoesSuperiores", "linkSubmissao", "<i></i> <p>Confirmar seleção</p>", title="Confirmar seleção")}</li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id26" /></form></div>
<div class="box-secao"><h3><span>Turmas selecionadas</span></h3><form id="j_id_jsp_12_1"
 name="j_id_jsp_12_1" method="post" action="{SEL_PATH}"><table class="listagem"><thead><tr>
<th>Turma</th><th colspan="2">Comp. Curricular</th><th>CH</th><th>Ações</th></tr></thead>
<tbody>{_linhas_sel(*turmas)}</tbody></table></form></div>""",
    )


def resumo_pos(*turmas: tuple[str, str], opcao: int = 2, sucesso: bool = False) -> str:
    linhas = "".join(
        f"""<tr><td class="text-center"><a href="javascript:noop();">01</a></td><td><a
 href="javascript:noop();">{c}</a> - {n} (45h )</td><td>Sala 1</td><td>24T12</td></tr>"""
        for c, n in turmas
    )
    alerta = (
        """<div class="alert alert-success"><div class="conteudo"><p><b>Confirmação da
solicitação de matrícula</b></p><p>Solicitação de Matrícula <b>N° 00012</b></p></div></div>"""
        if sucesso
        else ""
    )
    confirmacao = (
        ""
        if sucesso
        else f"""<tr class="no-hover"><td colspan="4"><div align="center">
{confirma_senha("formConfirmacaoMatricula", opcao)}</div></td></tr>"""
    )
    botoes = (
        ""
        if sucesso
        else """<tfoot><tr><td colspan="4"><input type="submit"
 name="formConfirmacaoMatricula:btnConfirmar" value="Confirmar Solicitação" /><input
 type="submit" name="formConfirmacaoMatricula:btnCancelar" value="Cancelar" /></td></tr></tfoot>"""
    )
    return interna(
        "Solicitar Matrícula em Turma de Pós-graduação",
        f"""{alerta}<div class="box-secao"><form id="formConfirmacaoMatricula"
 name="formConfirmacaoMatricula" method="post" action="{RESUMO_PATH}"><input type="hidden"
 name="formConfirmacaoMatricula" value="formConfirmacaoMatricula" /><table class="table
 table-striped listagem"><thead><tr><th>Turma</th><th>Componente Curricular</th><th>Local</th>
<th>Horário</th></tr></thead><tbody>{linhas}{confirmacao}</tbody>{botoes}</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id27" /></form></div>""",
    )


NOVA = ("PPGX001", "TÓPICOS FICTÍCIOS")
JA = ("PPGX002", "SEMINÁRIO FICTÍCIO")


# --------------------------------------------------------------------------- unitários


def test_normalizar_tipo():
    assert S.normalizar_tipo("Turma Específica") == "especifica"
    assert S.normalizar_tipo("férias") == "ferias"
    assert S.normalizar_tipo("pós-graduação") == "pos_graduacao"
    with pytest.raises(SigaaError, match="Tipo inválido"):
        S.normalizar_tipo("extraordinaria")


def test_parse_formulario_busca():
    f = S.parse_formulario_busca(form_busca())
    assert f.aberto and f.titulo == "Solicitação de Turma Específica"
    assert f.campos == ["busca por código", "busca por nome"]
    assert any("obrigatórios" in r for r in f.regras)
    fora = S.parse_formulario_busca(
        portal(ops="O período oficial para Solicitação de Ensino Individualizado é de à")
    )
    assert not fora.aberto and "Ensino Individualizado" in fora.mensagens[0]
    with pytest.raises(SigaaError, match="não reconhecida"):
        S.parse_formulario_busca("<html><body><h2>Outra</h2></body></html>")


def test_parse_componentes_encontrados():
    html = form_busca(
        resultados=resultados(
            ("TST0001", "DISCIPLINA FICTÍCIA A", True),
            ("TST0002", "DISCIPLINA FICTÍCIA B", False),
            cumpre="TST0099 - EQUIVALENTE FICTÍCIA",
        )
    )
    comps, _ = S.parse_componentes_encontrados(html)
    assert [c.publico() for c in comps] == [
        {
            "codigo": "TST0001",
            "nome": "DISCIPLINA FICTÍCIA A",
            "carga_horaria": "60h",
            "ativo": True,
            "cumpre": "Cumpre TST0099 - EQUIVALENTE FICTÍCIA",
            "selecionavel": True,
        },
        {
            "codigo": "TST0002",
            "nome": "DISCIPLINA FICTÍCIA B",
            "carga_horaria": "60h",
            "ativo": False,
            "cumpre": None,
            "selecionavel": False,
        },
    ]
    assert S.parse_componentes_encontrados(form_busca()) == ([], [])


def test_parse_confirma_e_numero():
    c = S.parse_confirma_solicitacao(confirma())
    assert (c.codigo, c.nome) == ("TST0001", "DISCIPLINA FICTÍCIA A")
    assert c.botao["name"] == BOTAO_CONFIRMAR and c.form["id"] == "j_id_jsp_9_1"
    assert S.parse_confirma_solicitacao(form_busca()) is None
    assert S.numero_solicitacao(CONCLUIDO) == "4321"
    assert S.numero_solicitacao(resumo_pos(NOVA, sucesso=True)) == "00012"


def test_parse_pos():
    progs, _ = S.parse_programas_pos(PROGRAMAS)
    assert [n for n, _ in progs] == [
        "PROGRAMA FICTÍCIO DE PÓS EM COMPUTAÇÃO",
        "PROGRAMA FICTÍCIO DE PÓS EM FILOSOFIA",
    ]
    vazio = PROGRAMAS.replace("<tr class", "<tr hidden class").split("<thead>")[0]
    assert S.parse_programas_pos(vazio + "</table></form>") == ([], [])
    turmas, _ = S.parse_turmas_pos(TURMAS_POS)
    assert [(t.codigo, t.turma, t.selecionavel, t.ja_selecionada) for t in turmas] == [
        ("PPGX001", "01", True, False),
        ("PPGX002", "01", False, True),
        ("PPGX003", "01", False, False),
    ]
    t = turmas[0]
    assert t.programa == "PROGRAMA FICTÍCIO DE PÓS EM COMPUTAÇÃO" and t.id_turma == "9001"
    assert (t.componente, t.horario, t.local, t.capacidade) == (
        "TÓPICOS FICTÍCIOS",
        "24T12 (01/03/2030 - 30/06/2030)",
        "Sala 1",
        "3/20 alunos",
    )
    assert S.turmas_listadas(selecionadas(NOVA, JA)) == [("PPGX001", "01"), ("PPGX002", "01")]
    assert S.turmas_listadas(resumo_pos(NOVA)) == [("PPGX001", "01")]


def test_escolher_turma_pos():
    turmas, _ = S.parse_turmas_pos(TURMAS_POS)
    assert S.escolher_turma_pos(turmas, "ppgx001", None)[0].id_turma == "9001"
    assert "já está na sua solicitação" in S.escolher_turma_pos(turmas, "PPGX002", None)[1]
    assert "não permite selecionar" in S.escolher_turma_pos(turmas, "estágio", None)[1]
    assert "Nenhuma turma aberta" in S.escolher_turma_pos(turmas, "PPGX001", "02")[1]
    assert "Mais de uma" in S.escolher_turma_pos(turmas, "fictício", None)[1]


def test_parse_solicitacoes_enviadas():
    sols, _ = S.parse_solicitacoes_enviadas(lista_enviadas())
    assert [s.publico() for s in sols] == [
        {
            "componente": "TST0001 - DISCIPLINA FICTÍCIA A",
            "codigo": "TST0001",
            "data": "01/03/2030",
            "situacao": "SOLICITADA",
            "cancelavel": True,
        }
    ]


# --------------------------------------------------------------------------- integração


@pytest.fixture
def ambiente(monkeypatch):
    def criar(**kw):
        rot = Roteador(**kw)
        fake = FakeSigaa(rotas=[rot])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rot, fake

    yield criar
    app.invalidar_cache()


def _fluxo_especifica(res=None, conf=None, final=None):
    return {
        "paginas": {
            "Solicitar Turma Específica": form_busca(),
            "Visualizar Solicitações Enviadas": lista_enviadas(),
        },
        "posts": {
            (FORM_PATH, BOTAO_BUSCAR): res
            or form_busca(resultados=resultados(("TST0001", "DISCIPLINA FICTÍCIA A", True))),
            (FORM_PATH, f"{BOTAO_SELECIONAR}.x"): conf or confirma(),
            (CONF_PATH, BOTAO_CONFIRMAR): final or CONCLUIDO,
        },
    }


async def test_formulario_especifica_com_busca(ambiente):
    rot, _ = ambiente(**_fluxo_especifica())
    res = await S.formulario_solicitacao_turma("especifica", componente="tst0001")
    assert res["disponivel"] and res["campos"] == ["busca por código", "busca por nome"]
    assert res["componentes_encontrados"][0]["codigo"] == "TST0001"
    ((_, busca),) = rot.envios
    assert busca["paramBusca"] == "codigo" and busca["formBusca:codigo"] == "TST0001"
    assert "FULANO" not in str(res) and "209900001" not in str(res)


async def test_formulario_ferias_fora_do_periodo(ambiente):
    ops = "O período para solicitação de turma de férias não esta definido no calendário acadêmico"
    rot, _ = ambiente(paginas={"Solicitar Turma de Férias": portal(ops=ops)})
    res = await S.formulario_solicitacao_turma("ferias", componente="TST0001")
    assert res["disponivel"] is False and ops in res["mensagens"][0]
    assert "componentes_encontrados" not in res and rot.envios == []


async def test_formulario_pos(ambiente):
    rot, _ = ambiente(
        paginas={"Solicitar Matrícula": PROGRAMAS},
        posts={(OPCOES_PATH, "j_id_jsp_11_1:j_id_jsp_11_2"): TURMAS_POS},
    )
    res = await S.formulario_solicitacao_turma("pos_graduacao")
    assert res["disponivel"] and len(res["programas"]) == 2 and "turmas" not in res
    res = await S.formulario_solicitacao_turma(
        "pós", componente="PPGX001", programa="computação", atualizar=True
    )
    assert res["programa"] == "PROGRAMA FICTÍCIO DE PÓS EM COMPUTAÇÃO"
    assert [t["codigo"] for t in res["turmas"]] == ["PPGX001"]
    assert rot.envios[-1][1]["idUnidade"] == "2054"


async def test_previa_especifica_nao_envia(ambiente):
    rot, _ = ambiente(**_fluxo_especifica())
    res = await S.solicitar_turma("especifica", "tst0001")
    assert res["solicitado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["componente"] == "TST0001" and "OFICIAL" in p["aviso"]
    assert rot.envios == []


async def test_especifica_exige_codigo(ambiente):
    _rot, _ = ambiente(**_fluxo_especifica())
    res = await S.solicitar_turma("especifica", "Disciplina fictícia")
    assert res["token_confirmacao"] is None and "CÓDIGO" in res["problemas"][0]


async def test_especifica_sem_token_nao_envia(ambiente):
    rot, _ = ambiente(**_fluxo_especifica())
    res = await S.solicitar_turma("especifica", "TST0001", confirmar=True)
    assert res["solicitado"] is False and "token_confirmacao" in res["erro"]
    assert rot.envios == []


async def test_especifica_confirmada(ambiente):
    rot, _ = ambiente(**_fluxo_especifica())
    app._cache["solicitacoes:"] = (0.0, "velho")
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001", justificativa="Formando")
    assert res["solicitado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["numero_solicitacao"] == "4321" and res["justificativa_enviada"] is False
    assert res["componente_confirmado"] == {"codigo": "TST0001", "nome": "DISCIPLINA FICTÍCIA A"}
    (_p1, d1), (_p2, d2), (p3, d3) = rot.envios
    assert d1["paramBusca"] == "codigo" and d1[BOTAO_BUSCAR] == "Buscar"
    assert d2[f"{BOTAO_SELECIONAR}.y"] == "1" and d2["selecionarTurma"] == "selecionarTurma"
    assert d2["javax.faces.ViewState"] == "j_id21"
    assert p3 == CONF_PATH and d3[BOTAO_CONFIRMAR] == "Confirmar Solicitação"
    assert "j_id_jsp_9_1:cancelar" not in d3 and "j_id_jsp_9_1:j_id_jsp_9_5" not in d3
    assert res["conferencia"]["solicitacoes"][0]["situacao"] == "SOLICITADA"
    assert "solicitacoes:" not in app._cache


async def test_especifica_componente_nao_encontrado_ou_inativo(ambiente):
    rot, _ = ambiente(**_fluxo_especifica(res=form_busca()))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert res["solicitado"] is False and "não encontrou" in res["erro"]
    inativo = form_busca(resultados=resultados(("TST0001", "DISCIPLINA FICTÍCIA A", False)))
    rot, _ = ambiente(**_fluxo_especifica(res=inativo))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert "não está disponível" in res["erro"] and len(rot.envios) == 1


async def test_especifica_outro_componente_nao_confirma(ambiente):
    rot, _ = ambiente(**_fluxo_especifica(conf=confirma("TST0002")))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert res["solicitado"] is False and "TST0002" in res["erro"]
    assert [p for p, _ in rot.envios] == [FORM_PATH, FORM_PATH]


async def test_especifica_campo_desconhecido_nao_confirma(ambiente):
    extra = (
        '<tr><th class="rotulo">Sugestão de Horário:</th><td><input type="text" '
        'name="j_id_jsp_9_1:horario" id="j_id_jsp_9_1:horario"/></td></tr>'
    )
    rot, _ = ambiente(**_fluxo_especifica(conf=confirma(extra=extra)))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert res["solicitado"] is False and "Sugestão de Horário" in res["erro"]
    assert [p for p, _ in rot.envios] == [FORM_PATH, FORM_PATH]


async def test_especifica_com_campo_justificativa(ambiente):
    extra = (
        '<tr><th class="rotulo">Justificativa:</th><td><textarea '
        'name="j_id_jsp_9_1:justificativa" id="j_id_jsp_9_1:justificativa"></textarea></td></tr>'
    )
    rot, _ = ambiente(**_fluxo_especifica(conf=confirma(extra=extra)))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001", justificativa="Formando")
    assert res["solicitado"] is True and res["justificativa_enviada"] is True
    assert rot.envios[-1][1]["j_id_jsp_9_1:justificativa"] == "Formando"


async def test_especifica_fora_do_periodo(ambiente):
    ops = (
        "O período oficial para Solicitação de Ensino Individualizado é de 01/02/2030 à 10/02/2030"
    )
    rot, _ = ambiente(paginas={"Solicitar Turma Específica": portal(ops=ops)})
    res = await S.solicitar_turma("especifica", "TST0001")
    assert res["token_confirmacao"] is None and ops in res["problemas"][0]
    res = await S.solicitar_turma("especifica", "TST0001", confirmar=True)
    assert res["solicitado"] is False and rot.envios == []


async def test_especifica_timeout_resultado_incerto(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    ambiente(**_fluxo_especifica(final=lento))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert res["solicitado"] is None and res["resultado_incerto"] is True
    assert "andamento_solicitacoes" in res["erro"]


async def test_especifica_timeout_na_busca_nada_registrado(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    ambiente(**_fluxo_especifica(res=lento))
    res = await confirmar(S.solicitar_turma, "especifica", "TST0001")
    assert "nada foi registrado" in res["erro"] and "resultado_incerto" not in res


def _fluxo_pos(resumo=None, final=None, sel=None):
    return {
        "paginas": {"Solicitar Matrícula": PROGRAMAS},
        "posts": {
            (OPCOES_PATH, "j_id_jsp_11_1:j_id_jsp_11_2"): TURMAS_POS,
            (TURMAS_PATH, "form:botaoAdiiconarTurmas"): sel or selecionadas(NOVA, JA),
            (SEL_PATH, "formBotoesSuperiores:linkSubmissao"): resumo or resumo_pos(NOVA, JA),
            (RESUMO_PATH, "formConfirmacaoMatricula:btnConfirmar"): final
            or resumo_pos(NOVA, JA, sucesso=True),
        },
    }


async def test_pos_previa(ambiente):
    rot, _ = ambiente(**_fluxo_pos())
    res = await S.solicitar_turma("pos_graduacao", "PPGX001", programa="computação")
    assert res["token_confirmacao"] and res["problemas"] == []
    p = res["previa"]
    assert p["turma"]["codigo"] == "PPGX001" and p["turma"]["horario"].startswith("24T12")
    assert [t["codigo"] for t in p["turmas_ja_solicitadas_neste_programa"]] == ["PPGX002"]
    assert "aprovação" in p["aviso"]
    assert [p for p, _ in rot.envios] == [OPCOES_PATH]  # só o clique no programa (consulta)
    sem_prog = await S.solicitar_turma("pos_graduacao", "PPGX001")
    assert any("Informe o programa" in x for x in sem_prog["problemas"])


async def test_pos_confirmada(ambiente):
    rot, _ = ambiente(**_fluxo_pos())
    res = await confirmar(S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação")
    assert res["solicitado"] is True and res["numero_solicitacao"] == "00012"
    assert res["confirmado_pelo_sigaa"] is True
    paths = [p for p, _ in rot.envios]
    assert paths == [OPCOES_PATH, OPCOES_PATH, TURMAS_PATH, SEL_PATH, RESUMO_PATH]
    adicionar = rot.envios[2][1]
    assert adicionar["selecaoTurmas"] == "9001" and adicionar["form"] == "form"
    final = rot.envios[-1][1]
    assert final["formConfirmacaoMatricula:senha"] == "certa"
    assert "formConfirmacaoMatricula:btnCancelar" not in final
    assert "certa" not in str(sem_token(res))


async def test_pos_resumo_diferente_nao_confirma(ambiente):
    extra = ("PPGX777", "OUTRA FICTÍCIA")
    rot, _ = ambiente(**_fluxo_pos(resumo=resumo_pos(NOVA, JA, extra)))
    res = await confirmar(S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação")
    assert res["solicitado"] is False and "turmas diferentes" in res["erro"]
    assert RESUMO_PATH not in [p for p, _ in rot.envios]


async def test_pos_sigaa_nao_adiciona(ambiente):
    rot, _ = ambiente(**_fluxo_pos(sel=selecionadas(JA)))
    res = await confirmar(S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação")
    assert res["solicitado"] is False and "não adicionou" in res["erro"]
    assert SEL_PATH not in [p for p, _ in rot.envios]


async def test_pos_cpf_pedido(ambiente):
    rot, _ = ambiente(**_fluxo_pos(resumo=resumo_pos(NOVA, JA, opcao=3)))
    res = await confirmar(S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação")
    assert res["solicitado"] is False and "CPF" in res["erro"]
    assert RESUMO_PATH not in [p for p, _ in rot.envios]
    rot, _ = ambiente(**_fluxo_pos(resumo=resumo_pos(NOVA, JA, opcao=3)))
    res = await confirmar(
        S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação", cpf="52998224725"
    )
    assert res["solicitado"] is True
    assert rot.envios[-1][1]["formConfirmacaoMatricula:cpf"] == "529.982.247-25"
    assert "52998224725" not in str(sem_token(res)) and "529.982" not in str(sem_token(res))


async def test_pos_timeout_resultado_incerto(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    ambiente(**_fluxo_pos(final=lento))
    res = await confirmar(S.solicitar_turma, "pos_graduacao", "PPGX001", programa="computação")
    assert res["solicitado"] is None and res["resultado_incerto"] is True
    assert "comprovante_solicitacao_pos_graduacao" in res["erro"]


async def test_cancelar_solicitacao_turma(ambiente):
    rot, _ = ambiente(
        paginas={"Visualizar Solicitações Enviadas": lista_enviadas()},
        posts={
            (LISTA_PATH, "j_id_jsp_10_1:j_id_jsp_10_3.x"): lista_enviadas(
                "CANCELADA",
                "A solicitação de turma de ensino individual foi cancelada com sucesso!",
                cancelavel=False,
            )
        },
    )
    previa = await S.cancelar_solicitacao_turma("especifica", "TST0001")
    assert previa["token_confirmacao"] and previa["previa"]["solicitacao"]["codigo"] == "TST0001"
    assert rot.envios == []
    res = await confirmar(S.cancelar_solicitacao_turma, "especifica", "TST0001")
    assert res["cancelado"] is True and res["confirmado_pelo_sigaa"] is True
    ((_, dados),) = rot.envios
    assert dados["id"] == "55" and dados["j_id_jsp_10_1:j_id_jsp_10_3.x"] == "1"


async def test_cancelar_solicitacao_sem_opcao(ambiente):
    ambiente(
        paginas={"Visualizar Solicitações Enviadas": lista_enviadas("NEGADA", cancelavel=False)}
    )
    res = await S.cancelar_solicitacao_turma("especifica", "TST0001")
    assert (
        res["token_confirmacao"] is None and "Nenhuma solicitação cancelável" in res["problemas"][0]
    )
    res = await S.cancelar_solicitacao_turma("pos_graduacao", "PPGX001")
    assert "não é feito pelo sigaa-mcp" in res["erro"]


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["formulario_solicitacao_turma"].annotations.read_only_hint is True
    for nome in ("solicitar_turma", "cancelar_solicitacao_turma"):
        t = tools[nome]
        assert t.annotations.read_only_hint is False
        assert {"confirmar", "token_confirmacao"} <= set(t.input_schema["properties"])
