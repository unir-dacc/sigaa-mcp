"""Feature matricula_online (Ensino > Matrícula On-Line > Realizar Matrícula...): ESCRITA.

HTML SINTÉTICO com a estrutura dos JSPs públicos do SIGAA (``graduacao/matricula/``:
``instrucoes_regular.jsp``, ``turmas_curriculo.jsp``, ``include/turmas_escolhidas.jsp``,
``resumo_solicitacoes.jsp``, ``WEB-INF/jsp/include/confirma_senha.jsp``,
``extraordinaria/*.jsp``, ``ferias/turmas_ferias.jsp``, ``flexibilizacao_pre_requisito/``):
tags, classes e ids copiados; todo o conteúdo é fictício. A execução confirmada só acontece
aqui, contra o FakeSigaa.
"""

import json
from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import matricula_online as mo
from sigaa_mcp.jsf import FormSubmission

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
INSTR = "/sigaa/graduacao/matricula/instrucoes/instrucoes_regular.jsf"
CURR = "/sigaa/graduacao/matricula/turmas_curriculo.jsf"
SEL = "/sigaa/graduacao/matricula/turmas_selecionadas.jsf"
RES = "/sigaa/graduacao/matricula/resumo_solicitacoes.jsf"
EXTRA = "/sigaa/graduacao/matricula/extraordinaria/matricula_extraordinaria.jsf"
EXTRA_CONF = "/sigaa/graduacao/matricula/extraordinaria/confirmacao.jsf"
COMPROVANTE = "/sigaa/graduacao/matricula/comprovante_solicitacoes.jsf"

MENU = {
    "Realizar Matrícula": "j_id_jsp_600_1",
    "Realizar Matrícula em Turma de Férias": "j_id_jsp_600_2",
    "Realizar Matrícula em Período Suplementar": "j_id_jsp_600_3",
    "Realizar Matrícula Extraordinária": "j_id_jsp_600_4",
    "Realizar Matrícula Extraordinária em Turma de Férias": "j_id_jsp_600_5",
    "Realizar Matrícula Extraordinária em Turma Suplementar": "j_id_jsp_600_6",
    "Realizar Matrícula com Flexibilização de Pré-requisito": "j_id_jsp_600_7",
    "Ver Comprovante de Matrícula": "j_id_jsp_600_10",
    "Ver Comprovante de Matrícula para Turmas Suplementares": "j_id_jsp_600_12",
}
POR_ID = {f"form:{j}": t for t, j in MENU.items()}

#: turmas fictícias: id -> dados
TURMAS = {
    "9001": {
        "cod": "TST00001",
        "nome": "Algoritmos Fictícios",
        "t": "01",
        "hor": "24M12",
        "ch": 60,
    },
    "9002": {"cod": "TST00002", "nome": "Cálculo Fictício", "t": "01", "hor": "35T12", "ch": 60},
    "9003": {"cod": "TST00003", "nome": "Física Fictícia", "t": "01", "hor": "24M12", "ch": 60},
    "9004": {"cod": "TST00004", "nome": "Química Fictícia", "t": "01", "hor": "6T12", "ch": 30},
    "9005": {"cod": "TST00002", "nome": "Cálculo Fictício", "t": "02", "hor": "6N12", "ch": 60},
}
NEGADA = "9004"  # sem checkbox: pré-requisito não cumprido


def _jsf(form: str, jid: str, texto: str, params: str = "", extra: str = "", attrs="") -> str:
    p = f",{params}" if params else ""
    return (
        f'<a href="#" {attrs} onclick="{extra}if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{'{form}:{jid}':'{form}:{jid}'{p}}},'');}}"
        f'return false">{texto}</a>'
    )


def _ops(msg: str) -> str:
    return f"""
<div class="alert alert-danger alert-dismissible" role="alert">
  <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar</span>
  </button><div class="conteudo"><p><b>Ops!</b></p><ul><li>{msg}</li></ul></div>
</div>"""


def portal(alerta: str = "") -> str:
    links = "".join(f"<li>{_jsf('form', j, t)}</li>" for t, j in MENU.items())
    return f"""<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div id="painel-mensagens">{_ops(alerta) if alerta else ""}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form">
<input type="hidden" name="javax.faces.ViewState" value="j_id1">
<ul><li><span>Ensino</span><ul><li><span>Matrícula On-Line</span><ul>{links}</ul></li></ul></li>
</ul></form></body></html>"""


def _cabecalho(titulo: str = "Turmas Abertas do Currículo do Aluno") -> str:
    return f"<h2>Portal do Discente &gt; Matrícula On-Line 2027.1 &gt; {titulo}</h2>"


def _info_discente() -> str:
    return """<div class="box-secao"><div class="titulo"><h3><span>Dados do discente</span></h3>
</div><form id="j_id_jsp_1_1" name="j_id_jsp_1_1" method="post" action="/x.jsf">
<dl class="dl-horizontal"><dt>Discente:</dt><dd>20990000001 - ALUNA FICTICIA</dd>
<dt> Matriz Curricular: </dt><dd> CURSO FICTICIO - BACHARELADO </dd></dl></form></div>"""


def instrucoes(concordancia: bool = False) -> str:
    chk = ""
    if concordancia:
        chk = """<div id="form:grupoConcordancia"><input type="checkbox"
        name="form:checkConcordancia" id="form:checkConcordancia" />
        <label for="form:checkConcordancia">Declaro que estou ciente</label></div>"""
    return f"""<html><body>{_cabecalho("Instruções de matrícula")}
<form id="form" name="form" method="post" action="{INSTR}">
<input type="hidden" name="form" value="form">
<div class="descricaoOperacao"><p><b>Caro(a) aluno(a),</b></p><p>O período de matrícula
on-line estende-se de <span class="periodo">01/02/2027 a <b>05/02/2027</b></span>.</p>
<p>Após a data final desse período você será automaticamente matriculado "EM ESPERA".</p>
{chk}</div>
<div class="box-geral"><center><input type="submit" name="form:btnIniciarSolicit"
value="Iniciar seleção de turmas" id="form:btnIniciarSolicit" class="btn btn-primary"
onclick="return prevenirDuploClique();" /></center></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id2"></form></body></html>"""


def _botoes_superiores(pagina: str) -> str:
    itens = []
    if pagina != "turmas_curriculo":
        itens.append(
            _jsf(
                "formBotoesSuperiores",
                "verTurmasEstCurricular",
                '<i class="fa fa-sitemap"></i> Ver as turmas da estr. curricular',
                attrs='class="btn"',
            )
        )
    if pagina != "turmas_selecionadas":
        itens.append(
            _jsf(
                "formBotoesSuperiores",
                "verTurmasSelecionadass",
                '<i class="fa fa-table"></i> Ver as turmas selecionadas',
            )
        )
    else:
        itens.append(
            _jsf(
                "formBotoesSuperiores",
                "sairSemSalvar",
                '<i class="fa fa-times"></i> Sair sem salvar',
                attrs='title="Sair sem salvar"',
            )
        )
        itens.append(
            _jsf(
                "formBotoesSuperiores",
                "linkSubmissao",
                '<i class="fa fa-check-circle"></i> Confirmar matrículas',
                extra="bloquearSubmissao();",
                attrs='title="Confirmar matrículas" class="btn btn-primary"',
            )
        )
    lis = "".join(f"<li>{i}</li>" for i in itens)
    return f"""<div class="box-secao"><form id="formBotoesSuperiores" name="formBotoesSuperiores"
method="post" action="{SEL if pagina == "turmas_selecionadas" else CURR}">
<input type="hidden" name="formBotoesSuperiores" value="formBotoesSuperiores">
<div class="menu-matricula"><ul>{lis}</ul></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"></form></div>"""


def curriculo(erro: str = "") -> str:
    por_nivel = {"1": ["9001", "9002", "9005"], "2": ["9003", NEGADA]}
    linhas = []
    for nivel, ids in por_nivel.items():
        linhas.append(
            f'<tr class="periodo no-hover destaque"><td width="2%"><a name="nivel_{nivel}"></a>'
            f'<input type="checkbox" id="{nivel}" class="noborder"/></td>'
            f'<td colspan="6"><b><label for="{nivel}">{nivel}</label></b></td></tr>'
        )
        atual = None
        for i in ids:
            t = TURMAS[i]
            pode = i != NEGADA
            if t["cod"] != atual:
                atual = t["cod"]
                if pode:
                    icone = (
                        '<img alt="É permitida a matrícula nesse componente" title="É '
                        'permitida a matrícula nesse componente" src="/sigaa/img/graduacao/'
                        'matriculas/matricula_permitida.png">'
                    )
                else:
                    icone = (
                        '<span class="help"><img src="/sigaa/img/graduacao/matriculas/'
                        'matricula_negada.png"/><div class="ajuda"><ul><li>Pré-requisito não '
                        "cumprido: TST00001</li></ul></div></span>"
                    )
                marca = "* " if pode else ""
                linhas.append(
                    f'<tr class="disciplina no-hover"><td>{icone}</td><td colspan="4">'
                    f'<a href="javascript:void(0);" onclick="PainelComponente.show(77{i}, '
                    f'\'#nivel_{nivel}\')" title="Ver Detalhes do Componente Curricular">'
                    f"{marca}{t['cod']} - {t['nome'].upper()}</a> <em>(OBRIGATÓRIA)</em>"
                    + ("" if pode else '<span title="exibir/esconder turmas">[ + ]</span>')
                    + '</td><td class="text-right" colspan="2"></td></tr>'
                )
            chk_id = f"cc_77{i}t_{t['t']}s_{nivel}CHK"
            chk = (
                f'<input type="checkbox" name="selecaoTurmas" value="{i}" id="{chk_id}" '
                'class="noborder" onclick="marcarTurma(this)"/>'
                if pode
                else ""
            )
            zoom = (
                f'<a href="javascript:void(0);" onclick="PainelTurma.show({i})" '
                'title="Ver Detalhes dessa turma"><img src="/sigaa/img/graduacao/matriculas/'
                'zoom.png" alt="" class="noborder" /></a>'
                if pode
                else ""
            )
            reserva = (
                '<span class="help"><img src="/sigaa/img/graduacao/matriculas/'
                'matricula_tem_reservas.png"/><div><ul><li>Essa turma possui vagas reservadas '
                "para seu curso</li></ul></div></span>"
                if i == "9001"
                else ""
            )
            obs = "<strong>TURMA PARA CALOUROS</strong> - " if i == "9005" else ""
            linhas.append(
                f'<tr class="linhaPar turmas77{i}" style="display: '
                f'{"table-row" if pode else "none"}" id="cc_77{i}t_{t["t"]}s_{nivel}TR">'
                f'<td>{reserva}</td><td width="2%">{zoom}</td><td width="2%">{chk}</td>'
                f'<td width="11%"><label for="{chk_id}">Turma {t["t"]}</label></td>'
                f'<td><label for="{chk_id}">{obs}DOCENTE FICTICIO {i}</label></td>'
                f'<td width="10%"><label for="{chk_id}">{t["hor"]}</label></td>'
                f'<td width="7%"><label for="{chk_id}">Sala {i}</label></td></tr>'
            )
    adicionar = _jsf(
        "formSelecionarTurmas",
        "btaoSelecionarTurmas",
        '<i class="fa fa-plus-circle"></i> Adicionar turmas selecionadas',
        extra="return prevenirDuploClique();",
        attrs='class="btn btn-primary"',
    )
    erros = f'<ul class="erros"><li>{erro}</li></ul>' if erro else ""
    return f"""<html><body>{erros}{_cabecalho()}
<div class="descricaoOperacao"><p>Selecione uma ou mais turmas da lista abaixo e confirme a
seleção através do botão <b>Adicionar Turmas</b>.</p></div>
<div class="box-geral">{_botoes_superiores("turmas_curriculo")}{_info_discente()}
<div class="box-secao"><div class="titulo"><h3><span>Turmas abertas para os componentes do
seu currículo</span></h3></div>
<form id="formSelecionarTurmas" name="formSelecionarTurmas" method="post" action="{CURR}">
<input type="hidden" name="formSelecionarTurmas" value="formSelecionarTurmas">
<table class="listagem" id="lista-turmas-curriculo"><thead><tr><th colspan="3"> </th>
<th> Turma </th><th width="30%"> Docente(s) </th><th width="20%"> Horário </th>
<th> Local </th></tr></thead><tbody>{"".join(linhas)}</tbody>
<tfoot><tr><td colspan="7" align="center">{adicionar}</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4"></form></div></div>
</body></html>"""


_SLOTS = {"M1": 101, "M2": 102, "T1": 201, "T2": 202, "N1": 301, "N2": 302}


def _quadro(ids: list[str]) -> str:
    linhas = "".join(
        f"<tr><td>{s}</td>"
        + "".join(
            f'<td class="text-center"><span id="{d}_{h}">---</span></td>' for d in range(2, 8)
        )
        + "</tr>"
        for s, h in _SLOTS.items()
    )
    js = []
    for i in ids:
        t = TURMAS[i]
        for d, turno, a in sorted(mo.slots_horario(t["hor"])):
            js.append(
                f"var elem = document.getElementById('{d}_{_SLOTS[turno + a]}');\nif (elem) {{\n"
                f'elem.innerHTML = \'<span class="label label-primary"><acronym title="x">'
                f"{t['cod']}</acronym></span>';\n}}"
            )
    return f"""<div class="box-secao"><div class="titulo"><h3><span>Quadro de horários</span>
</h3></div><table class="listagem" style="width:80%"><thead><tr><th width="1%"></th>
<th>Segunda-feira</th><th>Terça-feira</th><th>Quarta-feira</th><th>Quinta-feira</th>
<th>Sexta-feira</th><th>Sábado</th></tr></thead><tbody>{linhas}</tbody></table>
<script type="text/javascript">{"".join(js)}</script></div>"""


def selecionadas(ids: list[str], msg: str = "") -> str:
    linhas = []
    for k, i in enumerate(ids):
        t = TURMAS[i]
        rem = _jsf(
            f"j_id_jsp_9_{k}",
            "linkexcluirTurmas",
            '<i class="fa fa-trash"></i>',
            params=f"'idTurma':'{i}'",
            extra="if (!confirm('Tem certeza que não deseja mais se matricular nessa turma? "
            "')) return false;",
            attrs='title="Remover turma"',
        )
        linhas.append(
            f'<tr class="linhaPar"><td class="text-center"><a href="javascript:void(0);" '
            f'onclick="PainelTurma.show({i})" title="Ver detalhes da turma">{t["t"]}</a></td>'
            f'<td width="80px"><a href="#" onclick="PainelComponente.show(1)">{t["cod"]}</a></td>'
            f"<td><div><b>{t['nome'].upper()}</b></div><div><small>Docente(s): DOCENTE "
            f'FICTICIO {i}</small></div></td><td class="text-center"> {t["ch"]} </td>'
            f'<td class="text-center acoes">{rem}</td></tr>'
        )
    total = sum(TURMAS[i]["ch"] for i in ids)
    tabela = (
        f"""<form id="formTurmas" name="formTurmas" method="post" action="{SEL}">
<input type="hidden" name="formTurmas" value="formTurmas">
<table class="listagem"><thead><tr><th class="text-center">Turma</th>
<th colspan="2">Comp. Curricular</th><th>CH</th><th>Ações</th></tr></thead>
<tbody>{"".join(linhas)}</tbody><tfoot><tr><td colspan="2"></td><td colspan="2">
<div class="text-right">Total: <b>{total} horas</b></div></td><td></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"></form>"""
        if ids
        else '<div style="font-style: italic">Nenhuma turma foi selecionada.</div>'
    )
    # remove links precisam de forms com os ids usados nos jsfcljs
    forms = "".join(
        f'<form id="j_id_jsp_9_{k}" name="j_id_jsp_9_{k}" method="post" action="{SEL}">'
        f'<input type="hidden" name="j_id_jsp_9_{k}" value="j_id_jsp_9_{k}">'
        '<input type="hidden" name="javax.faces.ViewState" value="j_id5"></form>'
        for k in range(len(ids))
    )
    indef = """<table style="width: 80%"><thead><tr><th>Matrículas Indeferidas</th></tr></thead>
<tr><td><a href="javascript:void(0);" onclick="PainelTurma.show(8001)">Turma 03</a> -
<a href="javascript:void(0);">TST00009</a> - Estatística Fictícia (60h )</td></tr></table>"""
    info = f'<ul class="info"><li>{msg}</li></ul>' if msg else ""
    return f"""<html><body>{info}{_cabecalho("Turmas Selecionadas")}
<div class="descricaoOperacao"><p><b>Caro(a) Aluno(a),</b></p><p>Para efetivar sua
solicitação de matrícula é necessário pressionar o botão "Confirmar matrícula".</p></div>
<div class="box-geral">{_botoes_superiores("turmas_selecionadas")}{_info_discente()}
<div class="box-secao"><div class="titulo"><h3><span>Turmas selecionadas</span></h3></div>
{tabela}{indef}</div></div>{_quadro(ids)}{forms}</body></html>"""


def resumo(ids: list[str], extra_campo: str = "") -> str:
    linhas = "".join(
        f'<tr><td class="text-center"><a href="javascript:noop();" onclick="PainelTurma.show({i})"'
        f' title="Ver detalhes da turma">{TURMAS[i]["t"]}</a></td><td><a href="javascript:noop();"'
        f' title="Ver detalhes do componente curricular">{TURMAS[i]["cod"]}</a> - '
        f"{TURMAS[i]['nome'].upper()} ({TURMAS[i]['ch']}h )</td><td>Sala {i}</td>"
        f"<td>{TURMAS[i]['hor']}</td></tr>"
        for i in ids
    )
    campo = ""
    if extra_campo:
        campo = f"""<tr><th class="obrigatorio">{extra_campo}:</th><td align=left>
<input id="formConfirmacaoMatricula:cpf" name="formConfirmacaoMatricula:cpf" type="text"
value="" size="14" maxlength="14"/></td></tr>"""
    return f"""<html><body>
<ul class="warning"><li>Por favor, confirme a senha para fazer a solicitação de matrículas.</li>
</ul>{_cabecalho("Confirmação de solicitação de matrícula")}
<div class="descricaoOperacao"><p><b>Atenção!</b></p><p>Após a data final desse período o
discente será automaticamente matriculado "EM ESPERA" em todas as turmas escolhidas.</p></div>
<div class="box-geral">{_info_discente()}<div class="box-secao"><div class="titulo"><h3>
<span>Turmas selecionadas</span></h3></div>
<form id="formConfirmacaoMatricula" name="formConfirmacaoMatricula" method="post" action="{RES}">
<input type="hidden" name="formConfirmacaoMatricula" value="formConfirmacaoMatricula">
<table class="table table-striped listagem"><thead><tr><th width="2%">Turma</th>
<th>Componente Curricular</th><th width="10%">Local</th><th width="30%">Horário</th></tr></thead>
<tbody>{linhas}<tr class="no-hover"><td colspan="4"><div align="center">
<div class="confirmaSenha"><table class="subFormulario confirmacao"><caption>Confirme Seus Dados
</caption><tbody><input type="hidden" name="formConfirmacaoMatricula:inputHiddenOpcaoExibir"
id="formConfirmacaoMatricula:inputHiddenOpcaoExibir" value="2" />
<input type="hidden" id="apenasSenha" name="apenasSenha" value="" />{campo}
<tr><th class="obrigatorio">Senha: &nbsp;</th><td align=left>
<input id="formConfirmacaoMatricula:senha" name="formConfirmacaoMatricula:senha"
type="password" value="" size="20" /></td></tr></tbody></table></div></div></td></tr></tbody>
<tfoot><tr><td colspan="4" align="center">
<input id="formConfirmacaoMatricula:btnConfirmar" name="formConfirmacaoMatricula:btnConfirmar"
type="submit" value="Confirmar Matrículas" class="btn btn-primary" />
<input id="formConfirmacaoMatricula:btnCancelar" name="formConfirmacaoMatricula:btnCancelar"
type="submit" value="Cancelar" class="btn" /></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id6"></form></div></div>
</body></html>"""


def resumo_ok(ids: list[str]) -> str:
    return f"""<html><body>{_cabecalho("Confirmação de solicitação de matrícula")}
<div class="alert alert-success"><div class="icone"><i class="fa fa-check-circle"></i></div>
<div class="conteudo"><form id="j_id_jsp_7_1" name="j_id_jsp_7_1" method="post" action="{RES}">
<p><b>Confirmação da solicitação de matrícula</b></p><p>Solicitação de Matrícula
<b>N° 2027.000123</b> <a href="#" class="btn btn-primary">Imprimir comprovante</a></p>
</form></div></div><div class="box-geral"><div class="box-secao"><div class="titulo"><h3>
<span>Turmas selecionadas</span></h3></div><table class="table listagem"><thead><tr>
<th>Turma</th><th>Componente Curricular</th><th>Local</th><th>Horário</th></tr></thead><tbody>
{"".join(f"<tr><td>{TURMAS[i]['t']}</td><td>{TURMAS[i]['cod']} - X (60h )</td><td></td><td></td></tr>" for i in ids)}
</tbody></table></div></div></body></html>"""


def comprovante(ids: list[str]) -> str:
    linhas = "".join(
        f'<tr class="linhaPar"><td>{TURMAS[i]["cod"]} - {TURMAS[i]["nome"].upper()} - '
        f"{TURMAS[i]['ch']}h</td><td>Turma {TURMAS[i]['t']}</td><td>Sala {i}</td>"
        f"<td>SUBMETIDA</td></tr>"
        for i in ids
    )
    return f"""<html><body><div id="relatorio-container"><div id="relatorio-cabecalho">
<span class="dataAtual">Emitido em 01/02/2027 10:00</span></div>
<h3>Comprovante de Solicitação de Matrícula N° 123</h3><h4>Período 2027.1</h4>
<table class="listagem"><caption>Turmas selecionadas</caption><thead><tr>
<th>Componente Curricular</th><th>Turma</th><th>Local</th><th>Situação</th></tr></thead>
<tbody>{linhas}</tbody></table></div></body></html>"""


def _lista(req: httpx.Request, chave: str) -> list[str]:
    return [
        v for k, v in parse_qsl(req.content.decode("ascii"), keep_blank_values=True) if k == chave
    ]


class FakeMatricula:
    """Estado de uma matrícula no SIGAA falso (fluxo de solicitação regular)."""

    def __init__(
        self,
        selecionadas: list[str] | None = None,
        fora_periodo: bool = False,
        concordancia: bool = False,
        recusar_adicao: str = "",
        campo_extra: str = "",
        timeout_final: bool = False,
    ):
        self.sel = list(selecionadas or [])
        self.gravadas = list(self.sel)  # o que o comprovante mostra
        self.fora_periodo = fora_periodo
        self.concordancia = concordancia
        self.recusar_adicao = recusar_adicao
        self.campo_extra = campo_extra
        self.timeout_final = timeout_final
        self.confirmacoes: list[dict] = []
        self.adicoes: list[list[str]] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        h = lambda t: httpx.Response(200, html=t)
        if req.method == "GET":
            return h(portal()) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            item = next((POR_ID[k] for k in dados if k in POR_ID), None)
            if item is None:
                return None
            if item.startswith("Ver Comprovante"):
                return h(comprovante(self.gravadas))
            if self.fora_periodo or item != "Realizar Matrícula":
                return h(portal("Não está no período oficial de matrículas on-line."))
            return h(instrucoes(self.concordancia))
        if path == INSTR and "form:btnIniciarSolicit" in dados:
            assert "form:checkConcordancia" not in dados  # nunca declara ciência
            return h(selecionadas(self.sel) if self.sel else curriculo())
        if "formBotoesSuperiores:verTurmasEstCurricular" in dados:
            return h(curriculo())
        if "formBotoesSuperiores:verTurmasSelecionadass" in dados:
            return h(selecionadas(self.sel))
        if "formSelecionarTurmas:btaoSelecionarTurmas" in dados:
            ids = _lista(req, "selecaoTurmas")
            self.adicoes.append(ids)
            if self.recusar_adicao:
                return h(curriculo(erro=self.recusar_adicao))
            self.sel += [i for i in ids if i not in self.sel]
            return h(selecionadas(self.sel, "Turma(s) adicionada(s)."))
        if any(k.endswith(":linkexcluirTurmas") for k in dados):
            self.sel.remove(dados["idTurma"])
            return h(selecionadas(self.sel, "Turma(s) removida(s) com sucesso!"))
        if "formBotoesSuperiores:linkSubmissao" in dados:
            return h(resumo(self.sel, self.campo_extra))
        if path == RES and "formConfirmacaoMatricula:btnConfirmar" in dados:
            self.confirmacoes.append(dados)
            if self.timeout_final:
                raise httpx.ReadTimeout("lento", request=req)
            if dados.get("formConfirmacaoMatricula:senha") != "certa":
                return h('<html><body><ul class="erros"><li>Senha incorreta.</li></ul></body>')
            self.gravadas = list(self.sel)
            return h(resumo_ok(self.sel))
        return None


@pytest.fixture
def usar(monkeypatch):
    """Instala um FakeSigaa com as rotas dadas como cliente da aplicação."""
    clientes = []

    def _usar(*rotas):
        fake = FakeSigaa(rotas=list(rotas))
        client = make_client(fake)
        clientes.append(client)
        monkeypatch.setattr(app, "_client", client)
        app.invalidar_cache()
        return fake

    yield _usar
    app.invalidar_cache()


def _posts_de_escrita(fake: FakeSigaa) -> list[dict]:
    """POSTs que mexem na seleção ou confirmam (nunca podem acontecer na prévia)."""
    return [
        d
        for path, d in fake.posts
        if not path.startswith("/sigaa/logar.do")
        and any(
            k.endswith(
                ("btaoSelecionarTurmas", "linkexcluirTurmas", "linkSubmissao", "btnConfirmar")
            )
            or "senha" in k
            for k in d
        )
    ]


# --------------------------------------------------------------------------- unitários


def test_normalizar_tipo():
    assert mo.normalizar_tipo("Férias") == "ferias"
    assert mo.normalizar_tipo("extraordinária férias") == "extraordinaria_ferias"
    assert mo.normalizar_tipo("Extraordinaria-Suplementar") == "extraordinaria_suplementar"
    assert mo.normalizar_tipo(None) == "regular"
    assert mo.normalizar_tipo("flex") == "flexibilizacao"
    with pytest.raises(SigaaError, match="Tipo de matrícula inválido"):
        mo.normalizar_tipo("especial")


def test_horarios_e_turmas():
    assert mo.slots_horario("35T12 (05/08/2026 - 16/12/2026)") == {
        ("3", "T", "1"),
        ("3", "T", "2"),
        ("5", "T", "1"),
        ("5", "T", "2"),
    }
    assert mo.descrever_slots({("2", "M", "2"), ("2", "M", "1")}) == ["Seg M12"]
    assert mo.codigo_turma("Turma 01") == "01"
    assert mo.codigo_turma("T02") == "02"
    assert mo.separar_componente("* TST00001 - ALGORITMOS (60h )") == ("TST00001", "ALGORITMOS")


def test_parse_curriculo():
    tela = mo.parse_tela(curriculo())
    assert tela.tela == "selecao"
    assert tela.periodo == "2027.1"
    por_id = {t.id: t for t in tela.ofertadas}
    assert set(por_id) == {"9001", "9002", "9003", "9005", None}
    t1 = por_id["9001"]
    assert (t1.codigo, t1.componente, t1.turma, t1.horario, t1.local) == (
        "TST00001",
        "ALGORITMOS FICTÍCIOS",
        "01",
        "24M12",
        "Sala 9001",
    )
    assert t1.selecionavel and t1.reserva_para_o_curso and t1.nivel == "1"
    assert t1.obrigatoriedade == "OBRIGATÓRIA"
    t5 = por_id["9005"]
    assert t5.observacao == "TURMA PARA CALOUROS" and t5.docente == "DOCENTE FICTICIO 9005"
    negada = por_id[None]
    assert negada.codigo == "TST00004" and not negada.selecionavel
    assert negada.impedimentos == ["Pré-requisito não cumprido: TST00001"]
    assert "Adicionar Turmas" in tela.regras[0]


def test_parse_selecionadas_e_quadro():
    tela = mo.parse_tela(selecionadas(["9001", "9002"]))
    assert tela.tela == "selecionadas"
    assert [(t.id, t.codigo, t.turma, t.carga_horaria) for t in tela.selecionadas] == [
        ("9001", "TST00001", "01", 60),
        ("9002", "TST00002", "01", 60),
    ]
    assert tela.selecionadas[0].docente == "DOCENTE FICTICIO 9001"
    assert all(t.removivel for t in tela.selecionadas)
    assert tela.ch_total_selecionada == 120
    assert tela.quadro["TST00001"] == ["2M1", "2M2", "4M1", "4M2"]
    assert tela.selecionadas[1].horario == "3T1 3T2 5T1 5T2"
    assert tela.indeferidas and "TST00009" in tela.indeferidas[0]


def test_marcar_selecao_aponta_choque():
    tela = mo.juntar_telas(mo.parse_tela(selecionadas(["9001"])), mo.parse_tela(curriculo()))
    mo.marcar_selecao(tela)
    por_id = {t.id: t for t in tela.ofertadas}
    assert por_id["9001"].ja_selecionada
    assert por_id["9003"].choque_de_horario_com == ["TST00001"]
    assert por_id["9002"].choque_de_horario_com == []


def test_parse_form_confirmacao():
    f = mo.parse_form_confirmacao(resumo(["9001"]))
    assert f is not None and f.campo_senha == "formConfirmacaoMatricula:senha"
    assert f.desconhecidos == []
    assert f.botao == ("formConfirmacaoMatricula:btnConfirmar", "Confirmar Matrículas")
    assert "formConfirmacaoMatricula:btnCancelar" not in f.dados
    f2 = mo.parse_form_confirmacao(resumo(["9001"], extra_campo="CPF"))
    assert f2.desconhecidos == ["CPF"]
    turmas = mo.parse_turmas_confirmacao(resumo(["9001"]))
    assert turmas == [
        {
            "codigo": "TST00001",
            "componente": "ALGORITMOS FICTÍCIOS",
            "turma": "01",
            "local": "Sala 9001",
            "horario": "24M12",
            "carga_horaria": 60,
        }
    ]
    assert mo.numero_solicitacao(resumo_ok(["9001"])) == "2027.000123"


def test_tipo_de_tela_e_fora_do_periodo():
    tela = mo.parse_tela(portal("Não está no período oficial de matrículas on-line."))
    assert tela.tela == "portal" and tela.ofertadas == []
    assert tela.mensagens == ["Ops! Não está no período oficial de matrículas on-line."]
    assert mo.parse_tela(instrucoes()).tela == "instrucoes"
    assert mo.parse_tela(instrucoes(concordancia=True)).pendencias
    assert mo.parse_tela(resumo(["9001"])).tela == "confirmacao"
    with pytest.raises(SigaaError, match="não reconhecida"):
        mo.parse_tela("<html><body><p>Página nova</p></body></html>")


def test_eh_envio_de_navegacao():
    ok = FormSubmission(
        "u", {"form": "form", "form:btnIniciarSolicit": "Iniciar seleção de turmas"}
    )
    assert mo.eh_envio_de_navegacao(ok)
    assert mo.eh_envio_de_navegacao(FormSubmission("u", {"form:buscar": "Buscar"}))
    assert not mo.eh_envio_de_navegacao(
        FormSubmission("u", {"selecaoTurmas": ["1"], "form:buscar": "Buscar"})
    )
    assert not mo.eh_envio_de_navegacao(
        FormSubmission("u", {"f:btnConfirmar": "Confirmar Matrículas", "f:senha": "x"})
    )
    assert not mo.eh_envio_de_navegacao(FormSubmission("u", {"form:checkConcordancia": "on"}))
    assert not mo.eh_envio_de_navegacao(FormSubmission("u", {"f:x": "Confirmar"}))


def test_planejar_valida_localmente():
    tela = mo.juntar_telas(mo.parse_tela(selecionadas(["9001"])), mo.parse_tela(curriculo()))
    mo.marcar_selecao(tela)
    p = mo.planejar(tela, ["TST00002-T01"], remover=["TST00001"])
    assert p.problemas == [] and [n.id for n in p.novas] == ["9002"]
    assert [e.id for e in p.remover] == ["9001"] and p.permanecem == []
    p = mo.planejar(tela, ["TST00003-T01"])
    assert any("Choque de horário" in x for x in p.problemas)
    assert p.choques == [
        {"turmas": ["TST00001-T01", "TST00003-T01"], "horarios": ["Seg M12", "Qua M12"]}
    ]
    p = mo.planejar(tela, ["TST00004-01"])
    assert any("Pré-requisito não cumprido" in x for x in p.problemas)
    p = mo.planejar(tela, ["TST00002"])
    assert any("várias turmas" in x for x in p.problemas)
    p = mo.planejar(tela, ["TST00001-T01"])
    assert p.avisos and any("Informe ao menos" in x for x in p.problemas) is False
    p = mo.planejar(tela, ["TST99999-T01"])
    assert any("não está entre" in x for x in p.problemas)
    p = mo.planejar(tela, ["9002", "9005"])
    assert any("Mais de uma turma" in x for x in p.problemas)
    p = mo.planejar(tela, [], remover=["TST00002"])
    assert any("não está entre as turmas selecionadas" in x for x in p.problemas)


# ----------------------------------------------------- extraordinária / férias / flex (HTML)


def busca_extra(com_resultado: bool) -> str:
    resultado = ""
    if com_resultado:
        sel = _jsf(
            "form",
            "selecionarTurma",
            '<img src="/img/seta.gif" alt="Selecionar turma" title="Selecionar turma"/>',
            params="'idTurma':'9002'",
            attrs='title="Selecionar turma"',
        )
        resultado = f"""<table class="listagem" id="lista-turmas-extra">
<caption>Turmas Encontradas (1)</caption><thead><tr><th> </th><th> Turma </th>
<th> Docente(s) </th><th> Tipo </th><th> Horário </th><th> Local </th><th> Capacidade </th>
<th> Vagas </th><th style="width: 30px"> </th></tr></thead><tbody>
<tr class="destaque no-hover disciplina "><td colspan="9"><a href="javascript:void(0);"
onclick="PainelComponente.show(1);">TST00002 - CÁLCULO FICTÍCIO</a></td></tr>
<tr class="linhaPar" id="turma_9002TR"><td><a href="javascript:void(0);"
onclick="PainelTurma.show(9002);"><img src="zoom.png"/></a></td><td>Turma 01</td>
<td>DOCENTE FICTICIO</td><td>REGULAR</td><td class="small">35T12</td>
<td class="small">Sala 1</td><td>40 alunos</td><td>3 vagas</td><td>{sel}</td></tr>
</tbody></table>"""
    return f"""<html><body><h2>Portal do Discente &gt; Matrícula Extraordinária</h2>
<div class="descricaoOperacao"><p>O processamento da matrícula <b class="enfase">ocorrerá
imediatamente</b> após sua confirmação da escolha da turma.</p></div>
<form id="form" name="form" method="post" action="{EXTRA}">
<input type="hidden" name="form" value="form">
<table class="formulario"><caption>Buscar Turmas com Vagas Remanescentes</caption><tbody>
<tr><td><input type="checkbox" name="form:checkCodigo" id="form:checkCodigo" value="true"/></td>
<td><label for="form:checkCodigo">Código do Componente:</label></td><td><input type="text"
name="form:txtCodigo" id="form:txtCodigo" value=""/></td></tr>
<tr><td><input type="checkbox" name="form:checkNome" id="form:checkNome" value="true"/></td>
<td>Nome do Componente:</td><td><input type="text" name="form:txtNome" id="form:txtNome"/></td>
</tr></tbody><tfoot><tr><td colspan="3"><input type="submit" name="form:buscar" value="Buscar"
id="form:buscar"/><input type="submit" name="form:cancelar" value="Cancelar"/></td></tr>
</tfoot></table>{resultado}
<input type="hidden" name="javax.faces.ViewState" value="j_id8"></form></body></html>"""


def conf_extra(sucesso: bool = False) -> str:
    senha = (
        ""
        if sucesso
        else """<tr class="no-hover"><td colspan="3"><div class="confirmaSenha"><table
class="subFormulario confirmacao"><caption>Confirme Seus Dados</caption><tbody>
<tr><th class="obrigatorio">Senha: &nbsp;</th><td><input id="j_id_jsp_3_1:senha"
name="j_id_jsp_3_1:senha" type="password" value=""/></td></tr></tbody></table></div></td></tr>"""
    )
    botao = (
        ""
        if sucesso
        else """<input id="j_id_jsp_3_1:btnConfirmar" name="j_id_jsp_3_1:btnConfirmar"
type="submit" value="Confirmar Matrícula" onclick="return confirm('Deseja realmente?');"/>"""
    )
    ok = '<ul class="info"><li>Matrícula realizada com sucesso!</li></ul>' if sucesso else ""
    return f"""<html><body>{ok}<h2>Portal do Discente &gt; Matrícula Extraordinária &gt;
Confirmação</h2><form id="j_id_jsp_3_1" name="j_id_jsp_3_1" method="post" action="{EXTRA_CONF}">
<input type="hidden" name="j_id_jsp_3_1" value="j_id_jsp_3_1">
<table class="listagem"><caption>Turmas Selecionadas (1)</caption><thead><tr>
<th>Componente Curricular</th><th width="2%">Turma</th><th width="10%">Local</th></tr></thead>
<tbody><tr class="no-hover linhaPar"><td>TST00002 - CÁLCULO FICTÍCIO - 60h</td>
<td>Turma 01</td><td>Sala 1</td></tr><tr class="no-hover linhaPar"><td colspan="3">
Docente(s): DOCENTE FICTICIO</td></tr>{senha}</tbody><tfoot><tr><td colspan="3">{botao}
<input type="submit" name="j_id_jsp_3_1:btnRealizarNovaMatricula"
value="Realizar Outra Matrícula Extraordinária"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id9"></form></body></html>"""


class FakeExtra:
    def __init__(self):
        self.buscas: list[dict] = []
        self.confirmou = False

    def __call__(self, req: httpx.Request, dados: dict):
        h = lambda t: httpx.Response(200, html=t)
        path = req.url.path
        if req.method == "GET":
            return h(portal()) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            item = next((POR_ID[k] for k in dados if k in POR_ID), None)
            if item == "Realizar Matrícula Extraordinária":
                return h(busca_extra(False))
            if item == "Ver Comprovante de Matrícula":
                return h(comprovante(["9002"] if self.confirmou else []))
            return None
        if path == EXTRA and "form:buscar" in dados:
            self.buscas.append(dados)
            return h(busca_extra(True))
        if path == EXTRA and dados.get("idTurma") == "9002":
            return h(conf_extra())
        if path == EXTRA_CONF and "j_id_jsp_3_1:btnConfirmar" in dados:
            assert dados["j_id_jsp_3_1:senha"] == "certa"
            self.confirmou = True
            return h(conf_extra(sucesso=True))
        return None


def test_parse_busca_extraordinaria():
    tela = mo.parse_tela(busca_extra(True), "extraordinaria")
    assert tela.tela == "busca"
    [t] = tela.ofertadas
    assert (t.id, t.codigo, t.turma, t.tipo, t.capacidade, t.vagas, t.selecionavel) == (
        "9002",
        "TST00002",
        "01",
        "REGULAR",
        "40 alunos",
        "3 vagas",
        True,
    )
    assert "imediatamente" in tela.regras[0]


def test_parse_ferias_e_flexibilizacao():
    ferias = """<html><body><h2>Portal do Discente &gt; Matrícula em Turma de Férias</h2>
<form id="form" name="form" method="post" action="/f.jsf"><table class="listagem">
<caption>Turmas de Férias Abertas para período 2027.3 (1)</caption><thead><tr><th></th>
<th> Turma </th><th> Docente(s) </th><th> Situação </th><th> Horário </th><th> Local </th>
<th width="1%"></th><th width="1%"></th></tr></thead><tbody>
<tr class="periodo"><td colspan="8">DEPTO - DEPARTAMENTO FICTICIO</td></tr>
<tr class="disciplina"><td><a href="javascript:void(0);" onclick="PainelTurma.show(7001)">
<img src="zoom.png"/></a></td><td><a href="javascript:void(0);" title="Ver">TST00007 -
FÉRIAS FICTÍCIA - Turma 01 (Matrícula solicitada)</a></td><td>DOCENTE (60h)</td>
<td>ABERTA</td><td>2345M1234</td><td>Sala 2</td><td><a href="#" onclick="jsfcljs(document.getElementById('form'),{'form:a':'form:a','id':'7001'},'');return false"><img src="seta.gif" title="Solicitar Matrícula"/></a></td>
<td></td></tr></tbody></table></form></body></html>"""
    tela = mo.parse_tela(ferias, "ferias")
    assert tela.tela == "ferias"
    [t] = tela.ofertadas
    assert (t.id, t.codigo, t.componente, t.turma, t.situacao) == (
        "7001",
        "TST00007",
        "FÉRIAS FICTÍCIA",
        "01",
        "ABERTA",
    )
    assert t.selecionavel and t.ja_selecionada and t.nivel == "DEPTO - DEPARTAMENTO FICTICIO"
    flex = """<html><body><form id="form" name="form" method="post" action="/x.jsf">
<table class="listagem"><caption>Lista de turmas para solicitação de matrícula com
flexibilização de pré-requisito (1) </caption><thead><tr><th colspan="2"> </th><th> Turma </th>
<th> Docente(s) </th><th> Tipo </th><th> Horário </th><th> Local </th><th> Capacidade </th>
<th colspan="2"> Pré-Requisito(s) Flexibilizado(s) </th></tr></thead><tbody>
<tr class="disciplina"><td colspan="10"><a href="javascript:void(0);" title="Ver">TST00008 -
FLEX FICTÍCIA</a></td></tr><tr class="linhaPar" id="turma_6001TR"><td></td><td><a
onclick="PainelTurma.show(6001);"><img src="zoom.png"/></a></td><td>Turma 01</td><td>DOC</td>
<td>REGULAR</td><td>2T12</td><td>Sala 3</td><td>30 alunos</td><td>TST00001</td><td><input
type="image" src="/img/seta.gif" title="Selecionar Turma" name="form:0:btSelecionarTurma"/>
</td></tr></tbody></table></form></body></html>"""
    tela = mo.parse_tela(flex, "flexibilizacao")
    assert tela.tela == "flexibilizacao"
    [t] = tela.ofertadas
    assert (t.id, t.codigo, t.pre_requisitos_flexibilizados, t.selecionavel) == (
        "6001",
        "TST00008",
        "TST00001",
        True,
    )


# --------------------------------------------------------------------------- integração


async def test_listar_fora_do_periodo(usar):
    fake = usar(FakeMatricula(fora_periodo=True))
    res = await mo.turmas_para_matricula()
    assert res["tela"] == "portal" and res["ofertadas"] == []
    assert res["mensagens"] == ["Ops! Não está no período oficial de matrículas on-line."]
    assert len(fake.posts) == 2  # login + item do menu
    res = await mo.turmas_para_matricula(tipo="ferias")
    assert res["mensagens"]


async def test_listar_regular_sem_selecao(usar):
    fake = usar(FakeMatricula())
    res = await mo.turmas_para_matricula()
    assert res["tela"] == "selecao" and res["periodo"] == "2027.1"
    assert {t["id"] for t in res["ofertadas"]} == {"9001", "9002", "9003", "9005", None}
    assert "quadro" not in res
    assert _posts_de_escrita(fake) == []
    assert any("form:btnIniciarSolicit" in d for _, d in fake.posts)
    # cache + filtro por componente (sem acento/caixa) sem nova requisição
    n = len(fake.posts)
    res = await mo.turmas_para_matricula(componente="calculo")
    assert {t["id"] for t in res["ofertadas"]} == {"9002", "9005"}
    assert len(fake.posts) == n


async def test_listar_com_selecao_abre_curriculo(usar):
    fake = usar(FakeMatricula(selecionadas=["9001"]))
    res = await mo.turmas_para_matricula()
    assert res["tela"] == "selecionadas"
    assert [t["id"] for t in res["selecionadas"]] == ["9001"]
    assert res["ch_total_selecionada"] == 60
    por_id = {t["id"]: t for t in res["ofertadas"]}
    assert por_id["9001"]["ja_selecionada"]
    assert por_id["9003"]["choque_de_horario_com"] == ["TST00001"]
    assert any("formBotoesSuperiores:verTurmasEstCurricular" in d for _, d in fake.posts)
    assert _posts_de_escrita(fake) == []


async def test_listar_com_concordancia_pendente_nao_aperta_botao(usar):
    fake = usar(FakeMatricula(concordancia=True))
    res = await mo.turmas_para_matricula()
    assert res["tela"] == "instrucoes" and res["pendencias"]
    assert not any("form:btnIniciarSolicit" in d for _, d in fake.posts)
    previa = await mo.realizar_matricula(["TST00002-T01"])
    assert previa["token_confirmacao"] is None and previa["problemas"]


async def test_previa_nao_envia_nada(usar):
    fake = usar(FakeMatricula(selecionadas=["9001"]))
    res = await mo.realizar_matricula(["TST00002-T01"], remover=["TST00001-T01"])
    assert res["matriculado"] is False and res["problemas"] == []
    assert res["token_confirmacao"]
    p = res["previa"]
    assert [t["turma"] for t in p["turmas_solicitadas"]] == ["TST00002-T01"]
    assert p["turmas_solicitadas"][0]["horario"] == "35T12"
    assert [t["turma"] for t in p["turmas_removidas"]] == ["TST00001-T01"]
    assert p["turmas_que_permanecem"] == [] and p["choques_de_horario"] == []
    assert "ATO OFICIAL" in res["aviso"] and "ajuste" in res["aviso"]
    assert "senha" in p["confirmacao"]
    assert _posts_de_escrita(fake) == []
    assert fake.rotas[0].sel == ["9001"]  # seleção da sessão intacta


async def test_confirmar_sem_token_nao_envia(usar):
    fake = usar(FakeMatricula())
    res = await mo.realizar_matricula(["TST00002-T01"], confirmar=True)
    assert res["matriculado"] is False and res["erro"].startswith("NADA foi feito")
    assert res["token_confirmacao"]  # prévia nova
    res = await mo.realizar_matricula(["TST00002-T01"], confirmar=True, token_confirmacao="1.ab.cd")
    assert res["matriculado"] is False
    assert _posts_de_escrita(fake) == []


async def test_token_amarrado_as_turmas(usar):
    fake = usar(FakeMatricula())
    previa = await mo.realizar_matricula(["TST00002-T01"])
    res = await mo.realizar_matricula(
        ["TST00001-T01"], confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert res["matriculado"] is False and "parâmetros mudaram" in res["erro"]
    assert _posts_de_escrita(fake) == []


async def test_confirmacao_com_token(usar):
    estado = FakeMatricula(selecionadas=["9001"])
    fake = usar(estado)
    res = await confirmar(mo.realizar_matricula, ["TST00002-T01"], remover=["TST00001"])
    assert res["matriculado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["numero_solicitacao"] == "2027.000123"
    assert estado.adicoes == [["9002"]]  # selecaoTurmas no POST de "Adicionar"
    assert estado.sel == ["9002"] and estado.gravadas == ["9002"]
    [final] = estado.confirmacoes
    assert final["formConfirmacaoMatricula:senha"] == "certa"
    assert final["formConfirmacaoMatricula:btnConfirmar"] == "Confirmar Matrículas"
    assert "formConfirmacaoMatricula:btnCancelar" not in final
    comp = res["comprovante"]
    assert comp["lido"] and comp["adicionadas"] == ["TST00002-T1"]
    assert comp["removidas"] == ["TST00001-T1"] and comp["esperadas_ausentes"] == []
    texto = json.dumps(sem_token(res), ensure_ascii=False)
    assert "certa" not in texto and "20990000001" not in texto
    # um token só vale uma vez
    assert len([d for _, d in fake.posts if "formConfirmacaoMatricula:btnConfirmar" in d]) == 1


async def test_choque_de_horario_impede(usar):
    fake = usar(FakeMatricula(selecionadas=["9001"]))
    res = await mo.realizar_matricula(["TST00003-T01"])
    assert res["token_confirmacao"] is None
    assert any("Choque de horário" in p for p in res["problemas"])
    assert res["previa"]["choques_de_horario"][0]["turmas"] == ["TST00001-T01", "TST00003-T01"]
    res = await confirmar(mo.realizar_matricula, ["TST00003-T01"])
    assert res["matriculado"] is False and "Choque" in res["erro"]
    assert _posts_de_escrita(fake) == []


async def test_turma_negada_e_tipo_sem_escrita(usar):
    fake = usar(FakeMatricula())
    res = await mo.realizar_matricula(["TST00004-T01"])
    assert any("Pré-requisito não cumprido" in p for p in res["problemas"])
    res = await mo.realizar_matricula(["TST00002-T01"], tipo="ferias")
    assert res["token_confirmacao"] is None
    assert any("não conclui" in p for p in res["problemas"])
    assert _posts_de_escrita(fake) == []
    res = await mo.realizar_matricula(["X"], tipo="especial")
    assert "Tipo de matrícula inválido" in res["erro"]


async def test_campo_desconhecido_nao_confirma(usar):
    estado = FakeMatricula(campo_extra="CPF")
    usar(estado)
    res = await confirmar(mo.realizar_matricula, ["TST00002-T01"])
    assert res["matriculado"] is False
    assert "CPF" in res["erro"] and "nada foi gravado" in res["erro"]
    assert estado.confirmacoes == []  # botão final nunca enviado


async def test_sigaa_recusa_adicao(usar):
    estado = FakeMatricula(recusar_adicao="Não é possível matricular-se: choque de horário.")
    usar(estado)
    res = await confirmar(mo.realizar_matricula, ["TST00002-T01"])
    assert res["matriculado"] is False and "choque de horário" in res["erro"]
    assert estado.confirmacoes == []


async def test_timeout_no_post_final_resultado_incerto(usar):
    estado = FakeMatricula(timeout_final=True)
    usar(estado)
    res = await confirmar(mo.realizar_matricula, ["TST00002-T01"])
    assert res["matriculado"] is None and res["resultado_incerto"] is True
    assert "comprovante_matricula(atualizar=true)" in res["erro"]


async def test_extraordinaria_previa_e_confirmacao(usar):
    estado = FakeExtra()
    fake = usar(estado)
    res = await mo.turmas_para_matricula(tipo="extraordinaria")
    assert res["tela"] == "busca" and res["ofertadas"] == []
    assert any("informe componente" in m for m in res["mensagens"])
    previa = await mo.realizar_matricula(["TST00002-T01"], tipo="extraordinaria")
    assert previa["problemas"] == [] and "IMEDIATO" in previa["aviso"]
    assert previa["previa"]["turmas_solicitadas"][0]["vagas"] == "3 vagas"
    assert estado.buscas[-1]["form:txtCodigo"] == "TST00002"
    assert estado.buscas[-1]["form:checkCodigo"] == "true"
    assert not estado.confirmou and _posts_de_escrita(fake) == []
    res = await mo.realizar_matricula(["TST00002-T01", "TST00001-T01"], tipo="extraordinaria")
    assert any("UMA turma" in p for p in res["problemas"])
    res = await confirmar(mo.realizar_matricula, ["TST00002-T01"], tipo="extraordinaria")
    assert res["matriculado"] is True and estado.confirmou
    assert res["comprovante"]["adicionadas"] == ["TST00002-T1"]
