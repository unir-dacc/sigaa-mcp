"""Trancamento (parcial, suplementar e geral): parsers e fluxos de escrita no FakeSigaa.

HTML sintético com a estrutura real (tela "Trancar" vista na UNIR em 16/12/2026 fora do
prazo; resumo, confirmação, andamento, trancamento geral e cancelamento pelas JSPs públicas
do SIGAA; veja docs/features/trancamento.md). Nenhum teste fala com o SIGAA real.
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import trancamento as T

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .portal_ensino import Roteador, confirma_senha, erros, info, interna, portal

TR_PATH = "/sigaa/ensino/trancamento_matricula/solicitacao.jsf"
RESUMO_PATH = "/sigaa/ensino/trancamento_matricula/resumo_solicitacao.jsf"
ANDAMENTO_PATH = "/sigaa/ensino/trancamento_matricula/meus_trancamentos.jsf"
CANC_PATH = "/sigaa/ensino/trancamento_matricula/resumo_cancelamento.jsf"
INSTR_PATH = "/sigaa/ensino/trancamento_programa/instrucoes.jsf"
GERAL_PATH = "/sigaa/ensino/trancamento_programa/solicitacao.jsf"
LISTA_GERAL_PATH = "/sigaa/ensino/trancamento_programa/lista_trancamentos.jsf"

BOTAO_SOLICITAR = "j_id_jsp_1_279:cmdButtonSolicitarTrancamento"
BOTAO_CONFIRMAR = "j_id_jsp_2_10:cmdButtonConfirmarSolicitacaoTracamento"
MOTIVOS = [
    ("1", "DIFICULDADES DE ACOMPANHAMENTO DA DISCIPLINA"),
    ("2", "SEMESTRE COM CARGA HORÁRIA EXCESSIVA"),
    ("6", "OUTROS"),
    ("8", "PERDEU O INTERESSE PELA DISCIPLINA"),
]
TURMAS = [
    ("101", "TST0001", "DISCIPLINA FICTÍCIA A", True, False),
    ("102", "TST0002", "DISCIPLINA FICTÍCIA B", True, False),
    ("103", "TST0003", "DISCIPLINA FICTÍCIA C", False, False),
    ("104", "TST0004", "DISCIPLINA FICTÍCIA D", False, True),
]


def _radios(mid: str) -> str:
    out = []
    for v, d in MOTIVOS:
        if v == "6":
            out.append(
                f'<input type="radio" id="motivo{mid}_6" name="motivo{mid}" value="6" '
                f"onclick=\"javascript: getEl('observacao{mid}').setDisplayed(true); "
                f'getEl(\'txtMotivo{mid}\').focus()"/> <label for="motivo{mid}_6"> {d} </label>'
                f'<div id="observacao{mid}" style="display: none;"><br>Especifique o motivo:'
                f'<input type="text" size="80" name="txtMotivo{mid}" id="txtMotivo{mid}"/></div>'
            )
        else:
            out.append(
                f'<input type="radio" id="motivo{mid}_{v}" name="motivo{mid}" value="{v}" '
                f"onclick=\"javascript: getEl('observacao{mid}').setDisplayed(false)\"/> "
                f'<label for="motivo{mid}_{v}"> {d} </label>'
            )
    return " <br>".join(out)


def form_trancamento(turmas=TURMAS, aviso: str = "") -> str:
    linhas = []
    for i, (mid, cod, nome, trancavel, solicitado) in enumerate(turmas):
        par = "linhaPar" if i % 2 == 0 else "linhaImpar"
        abre = (
            f'<tr class="{par}" style=""><td><input type="checkbox" name="matriculas" '
            f'value="{mid}" id="mat{mid}" onclick="showTRs(this)" class="noborder"></td>'
            if trancavel
            else f'<tr class="{par}" style="background-color:  #FEEAC5"><td></td>'
            if solicitado
            else '<tr class="desabilitado" title="Não é permitido trancar este componente. '
            'Prazo expirado."><td></td>'
        )
        italico = "<br><i>Trancamento realizado em 01/03/2030 às 10:00</i>" if solicitado else ""
        linhas.append(
            f"""{abre}<td style="text-align: center"> 2030.1 </td><td width="20"> {cod} </td>
<td> <label for="mat{mid}"> {nome}</label>{italico}</td><td style="text-align: right;">01</td>
<td style="text-align: center">MATRICULADO</td>
<td style="text-align: center"> 01/02/2030 - 30/06/2030</td>
<td style="text-align: center"> 15/04/2030 </td></tr>
<tr class="esconder {par}" id="tr_justificativa_{mid}"><td colspan="7"><table width="100%">
<tr><td colspan="2" align="center"><span class="obrigatorio"></span><i><b>Informe o motivo do
seu trancamento para fins de avaliação da instituição:</b></i></td></tr>
<tr><td>{_radios(mid)}</td></tr></table></td><td></td></tr>"""
        )
    corpo = f"""<div class="descricaoOperacao"><p>Caro Aluno(a),</p><br/><p>Nesta operação você
irá solicitar o trancamento nas matrículas que desejar. Ao selecionar para trancamento uma
disciplina que possui co-requisitos, estes serão trancados automaticamente.</p>
<p>A matrícula em uma disciplina só é trancada depois de passar 7 dias corridos após a
solicitação. É possível cancelar a solicitação até o fim destes 7 dias.</p></div>
<form id="j_id_jsp_1_279" name="j_id_jsp_1_279" method="post" action="{TR_PATH}"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="j_id_jsp_1_279" value="j_id_jsp_1_279" />
<table class="listagem"><caption>Selecione as matrículas que deseja trancar</caption>
<thead><tr><th width="2%"> </th><th> Ano-Período </th><th colspan="2"> Componente Curricular</th>
<th> Turma</th><th> Status</th><th> Período Letivo</th><th> Data Limite de Trancamento</th></tr>
</thead><tbody>{"".join(linhas)}</tbody><tfoot><tr><td colspan="8" align="center">
<input type="submit" name="{BOTAO_SOLICITAR}" value="Solicitar Trancamento &gt;&gt;" />
<input type="submit" name="j_id_jsp_1_279:cmdButtonCancelarSolicitacaoTrancamento"
 value="Cancelar" /></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5" /></form>"""
    msgs = (
        f'<ul class="warning"><li>{aviso}</li></ul>'
        if aviso
        else '<ul class="warning"><li> O período oficial para trancamento da matrícula estende-se '
        "de 01/02/2030 a 15/04/2030.</li></ul>"
    )
    return interna("Solicitação de Trancamento de Matrícula", corpo, msgs)


def resumo_trancamento(itens, opcao: int = 2, sucesso: bool = False) -> str:
    linhas = "".join(
        f"""<tr class="linhaPar" style=" font-weight: bold"><td> {desc} </td>
<td align="center">01</td></tr><tr class="linhaPar"><td colspan="2"
 style="font-style: italic;">Motivo: {motivo} </b></td></tr>"""
        for desc, motivo in itens
    )
    confirmacao = (
        ""
        if sucesso
        else confirma_senha("j_id_jsp_2_10", opcao)
        + f"""<div align="center"><input type="submit" name="{BOTAO_CONFIRMAR}"
 value="Confirmar Solicitação" /><input id="inputVoltarTrancamento" type="button"
 value="&lt;&lt; Voltar" onclick="javascript:history.go(-1)"/><input type="submit"
 name="j_id_jsp_2_10:cmdButtonCancelarSolicitacaoTracamento" value="Cancelar" /></div>"""
    )
    corpo = f"""<div class="descricaoOperacao"><p>Confirme as disciplinas que deseja trancar e
observe se não foram adicionados nenhum co-requisito para o trancamento.</p></div>
<form id="j_id_jsp_2_10" name="j_id_jsp_2_10" method="post" action="{RESUMO_PATH}">
<input type="hidden" name="j_id_jsp_2_10" value="j_id_jsp_2_10" />
<table class="listagem" style="width: 90%;"><caption>Disciplinas com Trancamento Solicitado
</caption><thead><tr><th> Componente </th><th> Turma</th></tr></thead><tbody>{linhas}</tbody>
</table>{confirmacao}<input type="hidden" name="javax.faces.ViewState" value="j_id6" /></form>"""
    msgs = info("Trancamento(s) solicitado(s) com sucesso!") if sucesso else ""
    return interna("Solicitação de Trancamento de Matrícula", corpo, msgs)


ITEM_A = ("TST0001 - DISCIPLINA FICTÍCIA A - 60h", "SEMESTRE COM CARGA HORÁRIA EXCESSIVA")
ITEM_B = ("TST0002 - DISCIPLINA FICTÍCIA B - 60h", "SEMESTRE COM CARGA HORÁRIA EXCESSIVA")
ITEM_COREQ = ("TST0009 - LABORATÓRIO FICTÍCIO - 30h", "TRANCOU CO-REQUISITO")


def andamento(cancelavel: bool = True, vazio: bool = False) -> str:
    if vazio:
        return portal(ops="Você não realizou nenhuma solicitação de trancamento.")
    botao = (
        f"""<form id="j_id_jsp_3_5" name="j_id_jsp_3_5" method="post" action="{ANDAMENTO_PATH}">
<input type="hidden" name="j_id_jsp_3_5" value="j_id_jsp_3_5" /><input type="hidden"
 value="777" name="id"><input type="image" src="/sigaa/img/cronograma/remover.gif"
 name="j_id_jsp_3_5:j_id_jsp_3_9" class="noborder" title="Cancelar Solicitação"
 value="Cancelar Solicitação" onclick="return prevenirDuploClique();" />
<input type="hidden" name="javax.faces.ViewState" value="j_id7" /></form>"""
        if cancelavel
        else ""
    )
    corpo = f"""<div class="infoAltRem"><img src="/sigaa/img/cronograma/remover.gif"/>: Cancelar
Solicitação de Trancamento</div><table class="listagem"><caption>Solicitações de Trancamento
Realizadas</caption><thead><tr><th width="15%"> Ano.Periodo </th><th> Componente </th>
<th> Turma</th><th> Status</th><th> Data Solicitação</th><th width="10%"> Data Visto
Coordenador</th><td width="3%"></td></tr></thead><tbody>
<tr class="linhaPar"><td> 2030.1 </td><td> TST0001 - DISCIPLINA FICTÍCIA A </td>
<td align="center">01</td><td align="center">SOLICITADO</td><td>01/03/2030</td><td></td>
<td>{botao}</td></tr><tr class="linhaPar"><td colspan="7"><b>Motivo do Trancamento:</b>
SEMESTRE COM CARGA HORÁRIA EXCESSIVA</td></tr><tr class="linhaPar"></tr></tbody></table>"""
    return interna("Solicitação de Trancamento de Matrícula", corpo)


def resumo_cancelamento(itens=("TST0001 - DISCIPLINA FICTÍCIA A",), opcao: int = 2) -> str:
    linhas = "".join(
        f"<tr><td> 2030.1 </td><td> {d} </td><td align='center'>01</td>"
        "<td align='center'>MATRICULADO</td><td>01/03/2030</td></tr>"
        for d in itens
    )
    corpo = f"""<div class="descricaoOperacao"><p>Confirme se realmente deseja cancelar a
solicitação de trancamento desta disciplina.</p></div>
<form id="form2" name="form2" method="post" action="{CANC_PATH}">
<input type="hidden" name="form2" value="form2" /><table class="listagem"><caption>Solicitações
de Trancamento que Serão Canceladas</caption><thead><tr><th> Ano.Periodo </th><th> Componente
</th><th> Turma</th><th> Status</th><th> Data Solicitação</th></tr></thead><tbody>{linhas}
</tbody></table>{confirma_senha("form2", opcao)}<div align="center">
<input type="submit" id="form2:gravarCancelamentoSolicitacao"
 name="form2:gravarCancelamentoSolicitacao" value="Cancelar Solicitação" />
<input type="button" value="&lt;&lt; Voltar" onclick="javascript:history.go(-1)" />
<input type="submit" id="form2:desistirCancelamentoSolicitacao"
 name="form2:desistirCancelamentoSolicitacao" value="Cancelar" /></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id8" /></form>"""
    return interna("Cancelar Solicitação de Trancamento de Matrícula", corpo)


def portal_sucesso(texto: str) -> str:
    return portal().replace(
        '<div id="painel-mensagens">',
        '<div id="painel-mensagens"><div class="alert alert-info"><div class="conteudo"><ul>'
        f"<li>{texto}</li></ul></div></div>",
    )


INSTRUCOES = f"""<div class="descricaoOperacao"><p style="font-weight:bold">Caro Aluno(a),</p>
<p>Nesta operação você irá solicitar o trancamento geral do seu programa atual. A suspensão
valerá apenas para o período letivo atual.</p><p style="font-weight:bold;">I- Limite máximo de 4
períodos letivos regulares consecutivos ou não;</p><p>A suspensão de programa do período 2030.1
somente será efetivada depois de passados 30 dias corridos após a solicitação.</p></div>
<form id="form" name="form" method="post" action="{INSTR_PATH}">
<input type="hidden" name="form" value="form" /><div align="center">
<input type="checkbox" name="form:estaCienteGradPosteri" id="form:estaCienteGradPosteri" />
<label for="form:estaCienteGradPosteri">Estou ciente das condições acima e desejo prosseguir
com a solicitação de suspensão de programa para o período 2030.1.</label></div>
<div align="center"><input type="submit" name="form:j_id_jsp_4_9" value="Continuar &gt;&gt;"
 onclick="return prevenirDuploClique();" /></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id9" /></form>"""


def solicitacao_geral(opcao: int = 2, extra: str = "") -> str:
    corpo = f"""<form id="form" name="form" method="post" action="{GERAL_PATH}">
<input type="hidden" name="form" value="form" /><table class="formulario" style="width: 70%;">
<caption>Confirme a Suspensão</caption><tr><th style="font-weight: bold">Ano-Período:</th>
<td>2030.1</td></tr>{extra}<tr><td colspan="2">{confirma_senha("form", opcao)}</td></tr>
<tfoot><tr><td align="center" colspan="2"><input type="submit" name="form:j_id_jsp_5_3"
 value="Confirmar Solicitação" /><input type="submit" name="form:j_id_jsp_5_4" value="Cancelar"
 /></td></tr></tfoot></table><input type="hidden" name="javax.faces.ViewState" value="j_id10"/>
</form><table class="listagem"><caption> Histórico de Solicitações </caption><thead><tr>
<th> Matrícula </th><th> Nome </th><th> Curso </th><th> Ano-Período </th><th> Status </th></tr>
</thead><tbody><tr><td colspan="5"><i>Nenhuma Solicitação de Suspensão de Programa Cadastrada.
</i></td></tr></tbody></table>"""
    return interna("Solicitação de Trancamento de Programa", corpo)


def lista_geral(status: str = "SOLICITADO", mensagem: str = "", cancelavel: bool = True) -> str:
    cancelar = (
        '<input type="image" src="/sigaa/img/graduacao/cancelar16.png" '
        'name="form:j_id_jsp_6_1:0:j_id_jsp_6_8" title="Cancelar Solicitação" class="noborder" '
        "onclick=\"return confirm('Desejar cancelar a solicitação de trancamento de programa?')\""
        " />"
        if cancelavel
        else ""
    )
    corpo = f"""<form id="form" name="form" method="post" action="{LISTA_GERAL_PATH}">
<input type="hidden" name="form" value="form" /><table class="listagem" style="width:80%">
<caption> Solicitações Cadastradas </caption><thead><tr><th>Data de Cadastro</th>
<th> Ano-Período </th><th> Status </th><th colspan="4"></th></tr></thead><tbody>
<tr class="linhaPar"><td> 01/03/2030 </td><td> 2030.1 </td><td> {status} </td>
<td><input type="image" src="/sigaa/img/view.gif" name="form:j_id_jsp_6_1:0:j_id_jsp_6_5"
 title="Visualizar Solicitação" class="noborder" /></td><td>{cancelar}</td><td></td><td></td>
</tr></tbody></table><input type="hidden" name="javax.faces.ViewState" value="j_id11" /></form>"""
    return interna("Solicitações de Trancamento Geral", corpo, info(mensagem) if mensagem else "")


# --------------------------------------------------------------------------- unitários


def test_parse_formulario_trancamento():
    f = T.parse_formulario_trancamento(form_trancamento())
    assert f.aberto and f.form_id == "j_id_jsp_1_279" and f.botao == BOTAO_SOLICITAR
    assert [t.codigo for t in f.turmas] == ["TST0001", "TST0002", "TST0003", "TST0004"]
    a = f.turmas[0]
    assert (a.componente, a.turma, a.ano_periodo, a.status) == (
        "DISCIPLINA FICTÍCIA A",
        "01",
        "2030.1",
        "MATRICULADO",
    )
    assert (a.data_limite, a.periodo_letivo, a.trancavel, a.id_matricula) == (
        "15/04/2030",
        "01/02/2030 - 30/06/2030",
        True,
        "101",
    )
    c, d = f.turmas[2], f.turmas[3]
    assert not c.trancavel and "Prazo expirado" in c.motivo_bloqueio
    assert d.trancamento_solicitado_em == "01/03/2030 às 10:00"
    assert [(m.valor, m.exige_justificativa) for m in f.motivos] == [
        ("1", False),
        ("2", False),
        ("6", True),
        ("8", False),
    ]
    assert f.prazo == {"inicio": "01/02/2030", "fim": "15/04/2030"}
    assert f.dias_para_efetivar == 7
    assert any("co-requisitos" in t for t in f.instrucoes)
    assert not any("Caro Aluno" in t for t in f.instrucoes)
    assert f.mensagens and "estende-se" in f.mensagens[0]  # aviso global ignorado


def test_parse_formulario_portal_e_layout_estranho():
    f = T.parse_formulario_trancamento(
        portal(ops="Não foi possível identificar o calendário acadêmico vigente para iniciar")
    )
    assert not f.aberto and "calendário" in f.mensagens[0]
    with pytest.raises(SigaaError, match="não reconhecida"):
        T.parse_formulario_trancamento(
            "<html><body><a href='/sigaa/logar.do?dispatch=logOff'>x</a><h2>Outra</h2></body>"
        )


def test_escolher_turmas_e_motivo():
    f = T.parse_formulario_trancamento(form_trancamento())
    ok, probs = T.escolher_turmas(f, ["tst0001", "Disciplina Fictícia B"])
    assert [t.codigo for t in ok] == ["TST0001", "TST0002"] and probs == []
    _, probs = T.escolher_turmas(f, ["TST0003", "TST0004", "XYZ999", "fictícia"])
    assert "Prazo expirado" in probs[0] and "já solicitado em 01/03/2030" in probs[1]
    assert "não está entre as matrículas" in probs[2] and "várias turmas" in probs[3]
    m, prob = T.escolher_motivo(f.motivos, "semestre com carga")
    assert m.valor == "2" and prob is None
    assert T.escolher_motivo(f.motivos, "6")[0].descricao == "OUTROS"
    assert "não está entre as opções" in T.escolher_motivo(f.motivos, "viagem")[1]
    assert "ambíguo" in T.escolher_motivo(f.motivos, "disciplina")[1]


def test_parse_resumo():
    itens = T.parse_resumo(
        resumo_trancamento([ITEM_A, ITEM_COREQ]), "Disciplinas com Trancamento Solicitado"
    )
    assert [(i.codigo, i.turma) for i in itens] == [("TST0001", "01"), ("TST0009", "01")]
    assert itens[0].motivo == "SEMESTRE COM CARGA HORÁRIA EXCESSIVA"
    assert T.parse_resumo(portal(), "Disciplinas com Trancamento Solicitado") is None


def test_parse_instrucoes_geral():
    info_g, chk, botao = T.parse_instrucoes_geral(interna("Solicitação", INSTRUCOES))
    assert info_g.aberto and chk["name"] == "form:estaCienteGradPosteri"
    assert botao["name"] == "form:j_id_jsp_4_9" and info_g.dias_para_efetivar == 30
    assert "Estou ciente" in info_g.ciente and any("Limite" in t for t in info_g.instrucoes)
    fora = portal(
        ops="O período oficial para Trancamento Geral estende-se de 23/07/2030 a 05/09/2030."
    )
    info_f, chk_f, _ = T.parse_instrucoes_geral(fora)
    assert not info_f.aberto and chk_f is None
    assert info_f.prazo == {"inicio": "23/07/2030", "fim": "05/09/2030"}


def test_parse_solicitacoes_cancelaveis():
    sols, _ = T.parse_solicitacoes_cancelaveis(andamento(), "parcial")
    assert len(sols) == 1
    s = sols[0]
    assert (s.codigo, s.turma, s.status, s.data, s.cancelavel) == (
        "TST0001",
        "01",
        "SOLICITADO",
        "01/03/2030",
        True,
    )
    geral, _ = T.parse_solicitacoes_cancelaveis(lista_geral(), "geral")
    assert geral[0].ano_periodo == "2030.1" and geral[0].cancelavel
    assert geral[0].descricao == "Trancamento geral 2030.1"
    vazio, msgs = T.parse_solicitacoes_cancelaveis(andamento(vazio=True), "parcial")
    assert vazio == [] and "nenhuma solicitação" in msgs[0]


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


def _fluxo_parcial(resumos=None, final=None):
    """Rotas do trancamento parcial: "Solicitar Trancamento >>" devolve os ``resumos`` em
    sequência e "Confirmar Solicitação" devolve ``final``."""
    seq = list(resumos or [resumo_trancamento([ITEM_A])])
    n = {"i": 0}

    def resumir(req, dados):
        pag = seq[min(n["i"], len(seq) - 1)]
        n["i"] += 1
        return pag

    return {
        "paginas": {"Trancar": form_trancamento()},
        "posts": {
            (TR_PATH, BOTAO_SOLICITAR): resumir,
            (RESUMO_PATH, BOTAO_CONFIRMAR): final or resumo_trancamento([ITEM_A], sucesso=True),
        },
    }


async def test_turmas_trancaveis(ambiente):
    rot, _fake = ambiente(paginas={"Trancar": form_trancamento()})
    res = await T.turmas_trancaveis()
    assert res["aberto"] and res["pode_trancar"] and res["dias_para_efetivar"] == 7
    assert [t["codigo"] for t in res["turmas"] if t["trancavel"]] == ["TST0001", "TST0002"]
    assert "id_matricula" not in res["turmas"][0]
    assert res["motivos"][2] == {"descricao": "OUTROS", "valor": "6", "exige_justificativa": True}
    assert rot.envios == [] and rot.menu == ["Trancar"]
    assert "209900001" not in str(res) and "FULANO" not in str(res)


async def test_turmas_trancaveis_suplementar_fora_do_periodo(ambiente):
    ops = "Não foi possível identificar o calendário acadêmico vigente para iniciar esta operação"
    rot, _ = ambiente(paginas={"Trancar Matrícula em Período Suplementar": portal(ops=ops)})
    res = await T.turmas_trancaveis(suplementar=True)
    assert res["aberto"] is False and res["turmas"] == [] and ops in res["mensagens"][0]
    assert rot.menu == ["Trancar Matrícula em Período Suplementar"]


async def test_previa_trancar_nao_envia(ambiente):
    rot, _fake = ambiente(**_fluxo_parcial())
    res = await T.trancar_turmas(["TST0001"], "carga horária excessiva")
    assert res["solicitado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert "IRREVERSÍVEL" in p["ATENCAO"] and [t["codigo"] for t in p["turmas"]] == ["TST0001"]
    assert p["motivo"] == "SEMESTRE COM CARGA HORÁRIA EXCESSIVA" and p["dias_para_efetivar"] == 7
    assert rot.envios == []
    assert "FULANO" not in str(res) and "certa" not in str(res)


async def test_confirmar_sem_token_nao_envia(ambiente):
    rot, _ = ambiente(**_fluxo_parcial())
    res = await T.trancar_turmas(["TST0001"], "carga horária excessiva", confirmar=True)
    assert res["solicitado"] is False and "token_confirmacao" in res["erro"]
    assert rot.envios == []


async def test_problemas_impedem_token(ambiente):
    rot, _ = ambiente(**_fluxo_parcial())
    res = await T.trancar_turmas(["TST0003"], "OUTROS")
    assert res["token_confirmacao"] is None
    assert any("Prazo expirado" in p for p in res["problemas"])
    assert any("exige justificativa" in p for p in res["problemas"])
    res = await T.trancar_turmas(["TST0001"], "carga horária", justificativa="x")
    assert any("só é usada com o motivo 'OUTROS'" in p for p in res["problemas"])
    res = await confirmar(T.trancar_turmas, ["TST0003"], "carga horária")
    assert res["solicitado"] is False and "Prazo expirado" in res["erro"]
    assert rot.envios == []


async def test_trancamento_confirmado(ambiente):
    rot, _ = ambiente(**_fluxo_parcial())
    app._cache["solicitacoes:"] = (0.0, "velho")
    res = await confirmar(
        T.trancar_turmas, ["TST0001"], "OUTROS", justificativa="Motivo fictício de saúde"
    )
    assert res["solicitado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Trancamento(s) solicitado(s) com sucesso!" in res["mensagens"]
    (p1, d1), (p2, d2) = rot.envios
    assert p1 == TR_PATH and d1["matriculas"] == "101" and d1["motivo101"] == "6"
    assert d1["txtMotivo101"] == "Motivo fictício de saúde" and d1["txtMotivo102"] == ""
    assert d1[BOTAO_SOLICITAR] == "Solicitar Trancamento >>"
    assert "j_id_jsp_1_279:cmdButtonCancelarSolicitacaoTrancamento" not in d1
    assert d1["javax.faces.ViewState"] == "j_id5"
    assert p2 == RESUMO_PATH and d2["j_id_jsp_2_10:senha"] == "certa"
    assert d2[BOTAO_CONFIRMAR] == "Confirmar Solicitação"
    assert "j_id_jsp_2_10:cmdButtonCancelarSolicitacaoTracamento" not in d2
    assert "solicitacoes:" not in app._cache
    assert "certa" not in str(sem_token(res))


async def test_duas_turmas_mesmo_motivo(ambiente):
    rot, _ = ambiente(**_fluxo_parcial([resumo_trancamento([ITEM_A, ITEM_B])]))
    res = await confirmar(T.trancar_turmas, ["TST0002", "TST0001"], "2")
    assert res["solicitado"] is True
    pares = rot.brutos[0]
    assert sorted(v for k, v in pares if k == "matriculas") == ["101", "102"]
    dados = rot.envios[0][1]
    assert dados["motivo101"] == dados["motivo102"] == "2"


async def test_corequisito_extra_nao_confirma(ambiente):
    rot, _ = ambiente(**_fluxo_parcial([resumo_trancamento([ITEM_A, ITEM_COREQ])]))
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is False and "NADA foi enviado" in res["erro"]
    assert "TST0009" in res["erro"]
    assert [p for p, _ in rot.envios] == [TR_PATH]  # só o resumo (não grava)


async def test_sigaa_recusa_selecao_no_resumo(ambiente):
    recusa = form_trancamento(aviso="Ao menos uma matrícula deve ser escolhida.").replace(
        'class="warning"', 'class="erros"'
    )
    rot, _ = ambiente(**_fluxo_parcial([recusa]))
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is False and "Ao menos uma matrícula" in res["erro"]
    assert [p for p, _ in rot.envios] == [TR_PATH]


async def test_variante_com_data_de_nascimento(ambiente):
    # sem data: 3 resumos pedindo data e nada é confirmado
    rot, _ = ambiente(**_fluxo_parcial([resumo_trancamento([ITEM_A], opcao=1)]))
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is False and "Data de Nascimento" in res["erro"]
    assert [p for p, _ in rot.envios] == [TR_PATH] * 3
    # com a data informada, ela vai no POST e nunca é ecoada
    rot, _ = ambiente(**_fluxo_parcial([resumo_trancamento([ITEM_A], opcao=1)]))
    res = await confirmar(
        T.trancar_turmas, ["TST0001"], "carga horária", data_nascimento="2001-02-01"
    )
    assert res["solicitado"] is True
    final = rot.envios[-1][1]
    assert final["j_id_jsp_2_10:Data"] == "01/02/2001" and final["j_id_jsp_2_10:senha"] == "certa"
    assert "01/02/2001" not in str(res) and "2001-02-01" not in str(res)


async def test_recarrega_resumo_ate_variante_so_senha(ambiente):
    rot, _ = ambiente(
        **_fluxo_parcial([resumo_trancamento([ITEM_A], 3), resumo_trancamento([ITEM_A], 2)])
    )
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is True
    assert [p for p, _ in rot.envios] == [TR_PATH, TR_PATH, RESUMO_PATH]
    assert "j_id_jsp_2_10:cpf" not in rot.envios[-1][1]


async def test_senha_recusada(ambiente):
    final = resumo_trancamento([ITEM_A]).replace(
        '<div id="painel-mensagens">', f'<div id="painel-mensagens">{erros("Senha inválida.")}'
    )
    _rot, _ = ambiente(**_fluxo_parcial(final=final))
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is False and "recusou o trancamento" in res["erro"]
    assert "Senha inválida" in res["erro"]


async def test_timeout_no_resumo_nada_registrado(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    fluxo = _fluxo_parcial()
    fluxo["posts"][(TR_PATH, BOTAO_SOLICITAR)] = lento
    ambiente(**fluxo)
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert "nada foi registrado" in res["erro"] and "resultado_incerto" not in res


async def test_timeout_na_confirmacao_resultado_incerto(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    ambiente(**_fluxo_parcial(final=lento))
    res = await confirmar(T.trancar_turmas, ["TST0001"], "carga horária")
    assert res["solicitado"] is None and res["resultado_incerto"] is True
    assert "andamento_solicitacoes" in res["erro"]


async def test_trancar_fora_do_periodo(ambiente):
    ops = "Não é permitido o trancamento da matrícula fora do período definido no calendário."
    rot, _ = ambiente(paginas={"Trancar": portal(ops=ops)})
    res = await T.trancar_turmas(["TST0001"], "carga horária", confirmar=True)
    assert res["solicitado"] is False and ops in res["erro"]
    assert rot.envios == []


async def test_dados_invalidos_recusados_localmente(ambiente):
    _rot, _ = ambiente(**_fluxo_parcial())
    res = await T.trancar_turmas(["TST0001"], "carga horária", cpf="123")
    assert res["token_confirmacao"] is None and any("cpf inválido" in p for p in res["problemas"])


# --------------------------------------------------------------------------- trancamento geral


def _fluxo_geral(final=None, solicitacao=None, instrucoes=None):
    return {
        "paginas": {
            "Iniciar Solicitação de Trancamento Geral": instrucoes
            or interna("Solicitação de Suspensão de Programa", INSTRUCOES),
        },
        "posts": {
            (INSTR_PATH, "form:j_id_jsp_4_9"): solicitacao or solicitacao_geral(),
            (GERAL_PATH, "form:j_id_jsp_5_3"): final
            or lista_geral(mensagem="Operação realizada com sucesso!"),
        },
    }


async def test_geral_previa_exige_segundo_confirmador(ambiente):
    rot, _ = ambiente(**_fluxo_geral())
    res = await T.trancamento_geral()
    assert res["solicitado"] is False and res["token_confirmacao"] is None
    assert "TODAS as disciplinas" in res["ATENCAO"]
    assert any("confirmar_trancamento_geral=true" in p for p in res["problemas"])
    assert any("Limite" in t for t in res["previa"]["condicoes_do_sigaa"])
    assert res["previa"]["dias_para_efetivar"] == 30
    res = await T.trancamento_geral(confirmar=True)  # sem o 2º confirmador: nada
    assert res["solicitado"] is False and "confirmar_trancamento_geral" in res["erro"]
    assert rot.envios == []


async def test_geral_previa_com_confirmador_traz_token(ambiente):
    rot, _ = ambiente(**_fluxo_geral())
    res = await T.trancamento_geral(confirmar_trancamento_geral=True)
    assert res["token_confirmacao"] and res["problemas"] == []
    assert "confirmar_trancamento_geral=true" in res["aviso"]
    res2 = await T.trancamento_geral(confirmar=True, confirmar_trancamento_geral=True)
    assert res2["solicitado"] is False and "token_confirmacao" in res2["erro"]
    assert rot.envios == []


async def test_geral_confirmado(ambiente):
    rot, _ = ambiente(**_fluxo_geral())
    res = await confirmar(T.trancamento_geral, confirmar_trancamento_geral=True)
    assert res["solicitado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["motivo_enviado"] is False and "ATENCAO" in res
    (p1, d1), (p2, d2) = rot.envios
    assert p1 == INSTR_PATH and d1["form:estaCienteGradPosteri"] == "on"
    assert d1["form:j_id_jsp_4_9"] == "Continuar >>"
    assert p2 == GERAL_PATH and d2["form:senha"] == "certa"
    assert d2["form:j_id_jsp_5_3"] == "Confirmar Solicitação" and "form:j_id_jsp_5_4" not in d2
    assert res["conferencia"]["solicitacoes"][0]["situacao"] == "SOLICITADO"


async def test_geral_campo_desconhecido_nao_confirma(ambiente):
    extra = (
        '<tr><th class="obrigatorio">Número de Meses:</th><td><input type="text" '
        'name="form:numeroMeses" id="form:numeroMeses" size="2"/></td></tr>'
    )
    rot, _ = ambiente(**_fluxo_geral(solicitacao=solicitacao_geral(extra=extra)))
    res = await confirmar(T.trancamento_geral, confirmar_trancamento_geral=True)
    assert res["solicitado"] is False and "Número de Meses" in res["erro"]
    assert [p for p, _ in rot.envios] == [INSTR_PATH]


MOTIVO_SELECT = """<tr><th class="obrigatorio">Motivo:</th><td><select name="form:motivoCombo"
 id="form:motivoCombo"><option value="0">-- SELECIONE --</option><option value="1">PROBLEMAS DE
SAÚDE</option><option value="5">OUTROS</option></select></td></tr><tr><th>Outro motivo:</th>
<td><textarea name="form:observacao" id="form:observacao"></textarea></td></tr>"""


async def test_geral_com_campo_motivo(ambiente):
    rot, _ = ambiente(**_fluxo_geral(solicitacao=solicitacao_geral(extra=MOTIVO_SELECT)))
    res = await confirmar(T.trancamento_geral, confirmar_trancamento_geral=True)
    assert res["solicitado"] is False and "informe motivo" in res["erro"]
    assert [p for p, _ in rot.envios] == [INSTR_PATH]
    rot, _ = ambiente(**_fluxo_geral(solicitacao=solicitacao_geral(extra=MOTIVO_SELECT)))
    res = await confirmar(
        T.trancamento_geral, "saúde", "Texto fictício", confirmar_trancamento_geral=True
    )
    assert res["solicitado"] is True and res["motivo_enviado"] is True
    final = rot.envios[-1][1]
    assert final["form:motivoCombo"] == "1" and final["form:observacao"] == "Texto fictício"


async def test_geral_fora_do_periodo(ambiente):
    ops = "O período oficial para Trancamento Geral estende-se de 23/07/2030 a 05/09/2030."
    rot, _ = ambiente(**_fluxo_geral(instrucoes=portal(ops=ops)))
    res = await T.trancamento_geral(confirmar_trancamento_geral=True)
    assert res["token_confirmacao"] is None and any(ops in p for p in res["problemas"])
    assert res["previa"]["prazo"] == {"inicio": "23/07/2030", "fim": "05/09/2030"}
    res = await T.trancamento_geral(confirmar=True, confirmar_trancamento_geral=True)
    assert res["solicitado"] is False and rot.envios == []


async def test_geral_timeout_resultado_incerto(ambiente):
    def lento(req, dados):
        raise httpx.ReadTimeout("lento", request=req)

    ambiente(**_fluxo_geral(final=lento))
    res = await confirmar(T.trancamento_geral, confirmar_trancamento_geral=True)
    assert res["solicitado"] is None and res["resultado_incerto"] is True


# --------------------------------------------------------------------------- cancelamento


async def test_cancelar_parcial_confirmado(ambiente):
    rot, _ = ambiente(
        paginas={"Exibir Andamento do Trancamento Parcial": andamento()},
        posts={
            (ANDAMENTO_PATH, "j_id_jsp_3_5:j_id_jsp_3_9.x"): resumo_cancelamento(),
            (CANC_PATH, "form2:gravarCancelamentoSolicitacao"): portal_sucesso(
                "Solicitação de trancamento de matrícula cancelado com sucesso!"
            ),
        },
    )
    previa = await T.cancelar_trancamento("parcial", "TST0001")
    assert previa["token_confirmacao"] and previa["previa"]["solicitacao"]["codigo"] == "TST0001"
    assert rot.envios == []
    res = await confirmar(T.cancelar_trancamento, "parcial", "TST0001")
    assert res["cancelado"] is True and res["confirmado_pelo_sigaa"] is True
    (_p1, d1), (_p2, d2) = rot.envios
    assert d1["id"] == "777" and d1["j_id_jsp_3_5:j_id_jsp_3_9.y"] == "1"
    assert d2["form2:senha"] == "certa" and "form2:desistirCancelamentoSolicitacao" not in d2


async def test_cancelar_parcial_com_corequisito_nao_confirma(ambiente):
    rot, _ = ambiente(
        paginas={"Exibir Andamento do Trancamento Parcial": andamento()},
        posts={
            (ANDAMENTO_PATH, "j_id_jsp_3_5:j_id_jsp_3_9.x"): resumo_cancelamento(
                ("TST0001 - DISCIPLINA FICTÍCIA A", "TST0009 - LABORATÓRIO FICTÍCIO")
            ),
        },
    )
    res = await confirmar(T.cancelar_trancamento, "parcial", "TST0001")
    assert res["cancelado"] is False and "TST0009" in res["erro"]
    assert [p for p, _ in rot.envios] == [ANDAMENTO_PATH]


async def test_cancelar_sem_opcao(ambiente):
    _rot, _ = ambiente(paginas={"Exibir Andamento do Trancamento Parcial": andamento(False)})
    res = await T.cancelar_trancamento("parcial", "TST0001")
    assert (
        res["token_confirmacao"] is None and "Nenhuma solicitação cancelável" in res["problemas"][0]
    )
    res = await T.cancelar_trancamento("parcial")
    assert "Informe a turma" in res["problemas"][0]
    assert (await T.cancelar_trancamento("outro"))["erro"].startswith("Tipo inválido")


async def test_cancelar_geral_direto(ambiente):
    rot, _ = ambiente(
        paginas={"Exibir Solicitações de Trancamento Geral": lista_geral()},
        posts={
            (LISTA_GERAL_PATH, "form:j_id_jsp_6_1:0:j_id_jsp_6_8.x"): lista_geral(
                "CANCELADO", "Operação realizada com sucesso!", cancelavel=False
            )
        },
    )
    res = await confirmar(T.cancelar_trancamento, "geral")
    assert res["cancelado"] is True
    ((path, dados),) = rot.envios
    assert path == LISTA_GERAL_PATH and "form:j_id_jsp_6_1:0:j_id_jsp_6_5.x" not in dados


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["turmas_trancaveis"].annotations.read_only_hint is True
    for nome in ("trancar_turmas", "trancamento_geral", "cancelar_trancamento"):
        t = tools[nome]
        assert t.annotations.read_only_hint is False
        assert {"confirmar", "token_confirmacao"} <= set(t.input_schema["properties"])
    assert "confirmar_trancamento_geral" in tools["trancamento_geral"].input_schema["properties"]
