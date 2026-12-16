"""Plano de matrículas (escrita): parsers e fluxo da matrícula on-line contra o FakeSigaa.

HTML sintético com a estrutura das páginas do SIGAA (``plano.jsp``, ``instrucoes_regular.jsp``,
``turmas_curriculo.jsp``, ``turmas_selecionadas.jsp``/``turmas_escolhidas.jsp``,
``resumo_solicitacoes.jsp`` + ``confirma_senha.jsp``): tags, classes e ids copiados; todo o
conteúdo é fictício. Veja ``docs/features/plano_matriculas_escrita.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import matricula as mat
from sigaa_mcp.features import plano_matriculas_escrita as P

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
INSTRUCOES_PATH = "/sigaa/graduacao/matricula/instrucoes/instrucoes_regular.jsf"
CURRICULO_PATH = "/sigaa/graduacao/matricula/turmas_curriculo.jsf"
SELECIONADAS_PATH = "/sigaa/graduacao/matricula/turmas_selecionadas.jsf"
RESUMO_PATH = "/sigaa/graduacao/matricula/resumo_solicitacoes.jsf"

MENU = {"Realizar Matrícula": "j_id_jsp_500_1", "Meu Plano de Matrículas": "j_id_jsp_500_15"}
OPS_FORA = (
    "Não está no período oficial de matrículas on-line.<br/>Período de Renovação de Matrícula: "
    "das 00:01 do dia 23/07/2099 até 26/07/2099"
)
DATA_FICTICIA = "01/02/2000"
CPF_FICTICIO = "529.982.247-25"  # dígitos verificadores válidos; exemplo de documentação


# --------------------------------------------------------------------------- HTML sintético


def _jsf(form: str, chave: str, extra: str = "") -> str:
    return (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{chave}':'{chave}'{extra}}},'');}}return false"
    )


def portal(alerta: str = "") -> str:
    painel = (
        f'<div class="alert alert-danger alert-dismissible" role="alert"><div class="conteudo">'
        f"<p><b>Ops!</b></p><ul><li>{alerta}</li></ul></div></div>"
        if alerta
        else ""
    )
    links = "".join(
        f'<li><a href="#" onclick="{_jsf("form", f"form:{j}")}">{t}</a></li>'
        for t, j in MENU.items()
    )
    return f"""<html><body>
<div id="painel-mensagens">{painel}
<div class="alert alert-warning">O sistema será reiniciado às 22:00.</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form"/>
<input type="hidden" name="javax.faces.ViewState" value="j_id1"/>
<ul>{links}</ul></form></body></html>"""


def instrucoes(concordancia: bool = False) -> str:
    chk = (
        '<input id="form:checkConcordancia" type="checkbox" name="form:checkConcordancia" />'
        if concordancia
        else ""
    )
    return f"""<html><body>
<h2>Portal do Discente &gt; Matrícula On-Line 2099.1 &gt; Instruções de matrícula</h2>
<form id="form" name="form" method="post" action="{INSTRUCOES_PATH}">
<input type="hidden" name="form" value="form"/>
<div class="descricaoOperacao"><p><b>Caro(a) aluno(a),</b></p>
<p>O período de matrícula on-line estende-se de
<span class="periodo">01/02/2099 a <b>10/02/2099</b>.</span></p>
<span id="form:grupoConcordancia">{chk}</span></div>
<div class="box-geral"><center>
<input id="form:btnIniciarSolicit" type="submit" name="form:btnIniciarSolicit"
 value="Iniciar seleção de turmas" class="btn btn-primary" onclick="return prevenirDuploClique();"/>
</center></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id2"/>
</form></body></html>"""


def botoes_superiores(pagina: str, ha_selecionadas: bool) -> str:
    links = []
    f = "formBotoesSuperiores"
    if pagina != "curriculo":
        links.append(
            f'<a href="#" onclick="{_jsf(f, f"{f}:verTurmasEstCurricular")}" class="btn">'
            '<i class="fa fa-sitemap"></i> Ver as turmas da estr. curricular</a>'
        )
    if pagina != "equivalentes":
        links.append(
            f'<a href="#" onclick="{_jsf(f, f"{f}:verEquivEstCurricualar")}" class="btn">'
            '<i class="fa fa-sitemap"></i> Ver equivalentes a estr. curricular</a>'
        )
    if ha_selecionadas and pagina != "selecionadas":
        links.append(
            f'<a href="#" onclick="{_jsf(f, f"{f}:verTurmasSelecionadass")}" class="btn">'
            '<i class="fa fa-table"></i> Ver as turmas selecionadas</a>'
        )
    if pagina == "selecionadas":
        links.append(
            f'<a href="#" title="Sair sem salvar" onclick="return confirm(\'Deseja cancelar?\');'
            f'{_jsf(f, f"{f}:sairSemSalvar")}" class="btn"><i class="fa fa-times"></i> Sair sem '
            "salvar</a>"
        )
        links.append(
            f'<a href="#" title="Confirmar matrículas" onclick="bloquearSubmissao();'
            f'{_jsf(f, f"{f}:linkSubmissao")}" class="btn btn-primary">'
            '<i class="fa fa-check-circle"></i> Confirmar matrículas</a>'
        )
    acao = {
        "curriculo": CURRICULO_PATH,
        "equivalentes": CURRICULO_PATH,
        "selecionadas": SELECIONADAS_PATH,
    }[pagina]
    return f"""<div class="box-secao"><form id="{f}" name="{f}" method="post" action="{acao}">
<input type="hidden" name="{f}" value="{f}"/><div class="menu-matricula"><ul>
{"".join(f"<li>{a}</li>" for a in links)}</ul></div>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"/></form></div>"""


@dataclass
class Turma:
    id: str
    codigo: str
    nome: str
    turma: str
    horario: str = "2M12"
    docente: str = "DOCENTE FICTÍCIO"


def lista_oferta(turmas: list[Turma], pagina: str = "curriculo") -> str:
    form = "formSelecionarTurmas" if pagina == "curriculo" else "j_id_jsp_77_9"
    botao = "btaoSelecionarTurmas" if pagina == "curriculo" else "btnaddTurmas"
    linhas = []
    atual = None
    for t in turmas:
        if t.codigo != atual:
            atual = t.codigo
            linhas.append(
                '<tr class="disciplina no-hover"><td><img alt="É permitida a matrícula nesse '
                'componente" src="/sigaa/img/graduacao/matriculas/matricula_permitida.png"></td>'
                '<td colspan="4"><a href="javascript:void(0);" onclick="PainelComponente.show(1)"'
                f' title="Ver Detalhes do Componente Curricular">* {t.codigo} - {t.nome}</a></td>'
                '<td class="text-right" colspan="2"></td></tr>'
            )
        chk = f"cc_1t_{t.turma}s_1CHK"
        linhas.append(
            f'<tr class="linhaPar turmas1" id="cc_1t_{t.turma}s_1TR"><td></td>'
            '<td width="2%"><a href="javascript:void(0);" onclick="PainelTurma.show(1)" '
            'title="Ver Detalhes dessa turma"><img src="/sigaa/img/graduacao/matriculas/zoom.png"'
            ' alt="" class="noborder" /></a></td>'
            f'<td width="2%"><input type="checkbox" name="selecaoTurmas" value="{t.id}" '
            f'id="{chk}" class="noborder" onclick="marcarTurma(this)"/></td>'
            f'<td width="11%"><label for="{chk}">Turma {t.turma}</label></td>'
            f'<td><label for="{chk}">{t.docente}</label></td>'
            f'<td width="10%"><label for="{chk}">{t.horario}</label></td>'
            f'<td width="7%"><label for="{chk}">SALA 1</label></td></tr>'
        )
    if not turmas:
        linhas.append(
            '<tr class="no-hover"><td colspan="7"><center>Não foi possível encontrar sugestões '
            "de matrícula para esse discente.<br></center></td></tr>"
        )
    return f"""<form id="{form}" name="{form}" method="post" action="{CURRICULO_PATH}">
<input type="hidden" name="{form}" value="{form}"/>
<table class="listagem" id="lista-turmas-curriculo"><thead><tr><th colspan="3"> </th>
<th> Turma </th><th width="30%"> Docente(s) </th><th width="20%"> Horário </th><th> Local </th>
</tr></thead><tbody>{"".join(linhas)}
<tfoot><tr><td colspan="7" align="center">
<a href="#" onclick="return prevenirDuploClique();{_jsf(form, f"{form}:{botao}")}"
 class="btn btn-primary"><i class="fa fa-plus-circle"></i> Adicionar turmas selecionadas</a>
</td></tr></tfoot></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4"/></form>"""


def pagina_oferta(turmas: list[Turma], ha_selecionadas: bool, pagina: str, msg: str = "") -> str:
    erro = f'<ul class="erros"><li>{msg}</li></ul>' if msg else ""
    return f"""<html><body>{erro}
<h2>Portal do Discente &gt; Matrícula On-Line 2099.1 &gt; Turmas do currículo</h2>
<div class="box-geral">{botoes_superiores(pagina, ha_selecionadas)}{lista_oferta(turmas, pagina)}
</div></body></html>"""


def pagina_selecionadas(
    sel: list[Turma], matriculadas: list[Turma] = (), msg: str = "", erro: str = ""
) -> str:
    form = "j_id_jsp_88_1"
    linhas = "".join(
        f"""<tr class="linhaPar"><td class="text-center">
<a href="javascript:void(0);" onclick="PainelTurma.show({t.id})" title="Ver detalhes da turma">
{t.turma}</a></td>
<td width="80px"><a href="#" onclick="PainelComponente.show(1)"
 title="Ver detalhes do componente curricular">{t.codigo}</a></td>
<td><div><b>{t.nome}</b></div><div><small>Docente(s): {t.docente}</small></div></td>
<td class="text-center"> 60 </td>
<td class="text-center acoes"><a href="#" title="Remover turma"
 onclick="if (!confirm('Tem certeza?')) return false;{
            _jsf(form, f"{form}:linkexcluirTurmas", f",'idTurma':'{t.id}'")
        }"><i class="fa fa-trash"></i></a></td></tr>"""
        for t in sel
    )
    corpo = (
        f"""<div class="infoAltRem"><i class="fa fa-trash"></i>: Remover Turma</div>
<form id="{form}" name="{form}" method="post" action="{SELECIONADAS_PATH}">
<input type="hidden" name="{form}" value="{form}"/>
<table class="listagem"><thead><tr><th class="text-center">Turma</th>
<th colspan="2">Comp. Curricular</th><th>CH</th><th>Ações</th></tr></thead>
<tbody>{linhas}</tbody><tfoot><tr><td colspan="2"></td><td colspan="2">
<div class="text-right">Total: <b>{60 * len(sel)} horas</b></div></td>
<td class="text-center acoes"><a href="#" title="Remover Todas as Turmas"
 onclick="{_jsf(form, f"{form}:linkexcluirTodasTurmas")}">
<img src="/sigaa/ava/img/cancel.png" /></a></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/></form>"""
        if sel
        else '<div style="font-style: italic; text-align:center">Nenhuma turma foi '
        "selecionada.</div>"
    )
    mats = "".join(
        f"""<tr style="font-size: xx-small;"><td>
<a href="javascript:void(0);" onclick="PainelTurma.show({t.id})"
 title="Ver Detalhes dessa turma">Turma {t.turma}</a> -
<a href="javascript:void(0);" onclick="PainelComponente.show(1)"
 title="Ver Detalhes do Componente Curricular">{t.codigo}</a> - {t.nome} (60h )</td>
<td><form id="j_id_jsp_88_{t.id}" name="j_id_jsp_88_{t.id}" method="post"
 action="{SELECIONADAS_PATH}"><input type="hidden" name="j_id_jsp_88_{t.id}"
 value="j_id_jsp_88_{t.id}"/><a href="#" title="Remover Turma Matriculada" onclick="{
            _jsf(
                f"j_id_jsp_88_{t.id}",
                f"j_id_jsp_88_{t.id}:linkexcluirTurmasMatriculadas",
                f",'idTurma':'{t.id}'",
            )
        }"><img src="/sigaa/img/delete.gif"/></a>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/></form></td></tr>"""
        for t in matriculadas
    )
    tabela_mats = (
        f'<table class="listagem"><thead><tr><td colspan="2">Turmas já Matriculadas</td></tr>'
        f"</thead>{mats}</table>"
        if matriculadas
        else ""
    )
    erros = f'<ul class="erros"><li>{erro}</li></ul>' if erro else ""
    info = f'<ul class="info"><li>{msg}</li></ul>' if msg else ""
    return f"""<html><body>{erros}{info}
<h2>Portal do Discente &gt; Matrícula On-Line 2099.1 &gt; Turmas selecionadas</h2>
<div class="box-geral">{botoes_superiores("selecionadas", True)}
<div class="box-secao"><div class="titulo"><h3><span>Turmas selecionadas</span></h3></div>
{corpo}{tabela_mats}</div></div></body></html>"""


#: Linha extra de "Confirme Seus Dados" por variante.
LINHA_CONFIRMACAO = {
    "data": '<tr><th width="35%" class="obrigatorio" id="Data" nowrap="nowrap">Data de '
    'Nascimento:</th><td align = left><input id="formConfirmacaoMatricula:Data" '
    'name="formConfirmacaoMatricula:Data" type="text" maxlength="10" size="10" '
    'title="Data de Nascimento" /></td></tr>',
    "cpf": '<tr><th class="obrigatorio">CPF:</th><td align = left><input '
    'id="formConfirmacaoMatricula:cpf" type="text" name="formConfirmacaoMatricula:cpf" '
    'maxlength="14" size="14" /></td></tr>',
    "senha": "",
}


def resumo(sel: list[Turma], variante: str = "senha", sucesso: str = "", erro: str = "") -> str:
    linhas = "".join(
        f"<tr><td class='text-center'><a href='javascript:noop();' "
        f"title='Ver detalhes da turma'>{t.turma}</a></td><td>{t.codigo} - {t.nome} (60h )</td>"
        f"<td>SALA 1</td><td>{t.horario}</td></tr>"
        for t in sel
    )
    ok = (
        f"""<div class="alert alert-success"><div class="icone"><i class="fa fa-check-circle"></i>
</div><div class="conteudo"><form id="j_id_jsp_9_1" name="j_id_jsp_9_1" method="post"
 action="{RESUMO_PATH}"><p><b>Confirmação da solicitação de matrícula</b></p>
<p>Solicitação de Matrícula <b>N° {sucesso}</b> <a href="#" class="btn btn-primary">
<i class="fa fa-print"></i> Imprimir comprovante</a></p></form></div></div>"""
        if sucesso
        else ""
    )
    confirmacao = (
        ""
        if sucesso
        else f"""<tr class="no-hover"><td colspan="4"><div align="center">
<div class="confirmaSenha"><table class="subFormulario confirmacao"><caption>Confirme Seus Dados
</caption><tbody>
<input id="formConfirmacaoMatricula:inputHiddenOpcaoExibir" type="hidden"
 name="formConfirmacaoMatricula:inputHiddenOpcaoExibir" value="1" />
<input type="hidden" id="apenasSenha" name="apenasSenha" value="" />
{LINHA_CONFIRMACAO[variante]}
<tr><th class="obrigatorio">Senha: &nbsp;</th><td align = left>
<input id="formConfirmacaoMatricula:senha" type="password" name="formConfirmacaoMatricula:senha"
 value="" size="20" /></td></tr></tbody></table></div></div></td></tr>"""
    )
    botoes = (
        ""
        if sucesso
        else """<tfoot><tr><td colspan="4" align="center">
<input id="formConfirmacaoMatricula:btnConfirmar" type="submit"
 name="formConfirmacaoMatricula:btnConfirmar" value="Confirmar Matrículas"
 class="btn btn-primary" />
<input id="formConfirmacaoMatricula:btnCancelar" type="submit"
 name="formConfirmacaoMatricula:btnCancelar" value="Cancelar" class="btn" />
</td></tr></tfoot>"""
    )
    erros = f'<ul class="erros"><li>{erro}</li></ul>' if erro else ""
    aviso = (
        ""
        if sucesso
        else '<ul class="warning"><li>Por favor, confirme a senha para fazer a solicitação de '
        "matrículas.</li></ul>"
    )
    return f"""<html><body>{erros}{aviso}
<h2>Portal do Discente &gt; Matrícula On-Line 2099.1 &gt; Confirmação</h2>{ok}
<div class="box-geral"><div class="box-secao"><div class="titulo"><h3><span>Turmas selecionadas
</span></h3></div>
<form id="formConfirmacaoMatricula" name="formConfirmacaoMatricula" method="post"
 action="{RESUMO_PATH}"><input type="hidden" name="formConfirmacaoMatricula"
 value="formConfirmacaoMatricula"/>
<table class="table table-striped listagem"><thead><tr><th>Turma</th><th>Componente Curricular
</th><th>Local</th><th>Horário</th></tr></thead><tbody>{linhas}{confirmacao}</tbody>{botoes}
</table><input type="hidden" name="javax.faces.ViewState" value="j_id6"/></form></div></div>
</body></html>"""


@dataclass
class ItemFake:
    secao: str
    codigo: str
    nome: str
    turma: str | None
    situacao: str = "SUBMETIDA"
    resultado: str = ""


def plano(itens: list[ItemFake]) -> str:
    secoes: dict[str, list[ItemFake]] = {}
    for it in itens:
        secoes.setdefault(it.secao, []).append(it)
    corpo = ""
    for secao, lista in secoes.items():
        corpo += f'<tr><td colspan="6" class="subFormulario"> {secao} </td></tr>'
        for it in lista:
            turma = (
                f'<a href="javascript:void(0);" onclick="PainelTurma.show(1)" '
                f'title="Ver Detalhes dessa turma">Turma {it.turma}</a>'
                if it.turma
                else ""
            )
            if secao.startswith("Solicitações"):
                sit = (
                    f'<td style="text-align: center;"><span class="statusProcessamento">'
                    f"{it.situacao} <br /></span>{it.resultado}</td>"
                )
            else:
                sit = f'<td style="text-align: center">{it.situacao}</td>'
            corpo += f"""<tr class="linhaPar" style="font-size: xx-small">
<td align="center">{turma}</td>
<td><b><a href="javascript:void(0);" onclick="PainelComponente.show(1)"
 title="Ver Detalhes do Componente Curricular">{it.codigo}</a> - {it.nome}</b></td>
<td>01/02/2099 10:00</td>{sit}<td></td><td></td></tr>"""
    vazio = (
        ""
        if itens
        else '<div id="painel-mensagens"><ul class="warning"><li>Não foram encontradas '
        "solicitações de matrícula ou de ensino individual para o período 2099.1</li></ul></div>"
    )
    return f"""<html><body>{vazio}
<h2> Portal do Discente &gt; Plano de Matrícula 2099.1</h2>
<table class="visualizacao"><tr><th>Curso:</th><td>CURSO FICTÍCIO</td></tr></table>
<table class="listagem" style="width: 100%"><caption>Plano de Matrícula</caption>
<thead style="font-size: xx-small;"><tr><th width="8%">Turma</th><th>Componente Curricular</th>
<th width="10%" nowrap="nowrap">Cadastrada em</th><th width="20%">Situação</th>
<th width="10%" nowrap="nowrap">Analisada em</th><th>Analisada por</th></tr></thead>
<tbody>{corpo}</tbody></table><br>
<form id="j_id_jsp_300_1" name="j_id_jsp_300_1" method="post"
 action="/sigaa/graduacao/matricula/plano_matricula/plano.jsf"><center>
<input id="j_id_jsp_300_1:cancelarOp" type="submit" name="j_id_jsp_300_1:cancelarOp"
 value="Cancelar" onclick="return confirm('Deseja cancelar a operação?');" /></center>
<input type="hidden" name="javax.faces.ViewState" value="j_id7" /></form></body></html>"""


# --------------------------------------------------------------------------- SIGAA falso

SOLIC = "Solicitações de Matrícula"
CALC = Turma("901", "TST00001", "Cálculo Fictício", "01")
ALGO = Turma("902", "TST00002", "Algoritmos Fictícios", "01")
ALGO_LAB = Turma("903", "TST00003", "Laboratório de Algoritmos", "01")
FISICA_1 = Turma("911", "TST00010", "Física Fictícia", "01", horario="3T12")
FISICA_2 = Turma("912", "TST00010", "Física Fictícia", "02", horario="5N34")
CHOQUE = Turma("920", "TST00020", "Química Fictícia", "01")
EQUIV = Turma("930", "TST00030", "Equivalente Fictícia", "01")


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


@dataclass
class Matricula:
    """Estado do SIGAA falso: solicitações gravadas, seleção da sessão e configurações."""

    gravadas: list[Turma] = field(default_factory=lambda: [ALGO])
    matriculadas: list[Turma] = field(default_factory=list)
    oferta: list[Turma] = field(
        default_factory=lambda: [CALC, ALGO, ALGO_LAB, FISICA_1, FISICA_2, CHOQUE]
    )
    equivalentes: list[Turma] = field(default_factory=lambda: [EQUIV])
    aberto: bool = True
    concordancia: bool = False
    variantes: list[str] = field(default_factory=lambda: ["senha"])
    corequisitos: dict[str, str] = field(default_factory=dict)  # id removido -> id junto
    extras_plano: list[ItemFake] = field(default_factory=list)
    timeout_confirmar: bool = False
    sessao: list[Turma] = field(default_factory=list)
    confirmacoes: list[dict] = field(default_factory=list)
    _variante: int = 0
    numero: int = 4242

    def itens_plano(self) -> list[ItemFake]:
        return [
            ItemFake(SOLIC, t.codigo, t.nome, t.turma, "SUBMETIDA") for t in self.gravadas
        ] + self.extras_plano

    def _resumo(self) -> str:
        v = self.variantes[min(self._variante, len(self.variantes) - 1)]
        self._variante += 1
        self._variante_atual = v
        return resumo(self.sessao, v)

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(portal())
        if req.method != "POST":
            return None
        todas = {t.id: t for t in self.oferta + self.equivalentes + self.matriculadas}
        if path == PORTAL_PATH:
            if f"form:{MENU['Meu Plano de Matrículas']}" in dados:
                return _html(plano(self.itens_plano()))
            if f"form:{MENU['Realizar Matrícula']}" in dados:
                if not self.aberto:
                    return _html(portal(OPS_FORA))
                return _html(instrucoes(self.concordancia))
            return None
        if path == INSTRUCOES_PATH and "form:btnIniciarSolicit" in dados:
            assert "form:checkConcordancia" not in dados, "ciência do regulamento marcada!"
            self.sessao = list(self.gravadas)
            if self.sessao or self.matriculadas:
                return _html(pagina_selecionadas(self.sessao, self.matriculadas))
            return _html(pagina_oferta(self.oferta, False, "curriculo"))
        sup = "formBotoesSuperiores"
        if f"{sup}:verTurmasEstCurricular" in dados:
            return _html(pagina_oferta(self.oferta, bool(self.sessao), "curriculo"))
        if f"{sup}:verEquivEstCurricualar" in dados:
            return _html(pagina_oferta(self.equivalentes, bool(self.sessao), "equivalentes"))
        if f"{sup}:verTurmasSelecionadass" in dados:
            return _html(pagina_selecionadas(self.sessao, self.matriculadas))
        if any(k.endswith(("btaoSelecionarTurmas", "btnaddTurmas")) for k in dados):
            t = todas[dados["selecaoTurmas"]]
            if t is CHOQUE:
                return _html(
                    pagina_oferta(self.oferta, bool(self.sessao), "curriculo", "Choque de horário.")
                )
            self.sessao.append(t)
            return _html(pagina_selecionadas(self.sessao, self.matriculadas))
        if any(k.endswith(("linkexcluirTurmas", "linkexcluirTurmasMatriculadas")) for k in dados):
            rem = {dados["idTurma"]} | (
                {self.corequisitos[dados["idTurma"]]}
                if dados["idTurma"] in self.corequisitos
                else set()
            )
            self.sessao = [t for t in self.sessao if t.id not in rem]
            self.matriculadas = [t for t in self.matriculadas if t.id not in rem]
            return _html(pagina_selecionadas(self.sessao, self.matriculadas))
        if f"{sup}:linkSubmissao" in dados:
            return _html(self._resumo())
        if path == RESUMO_PATH and "formConfirmacaoMatricula:btnCancelar" in dados:
            return _html(pagina_selecionadas(self.sessao, self.matriculadas))
        if path == RESUMO_PATH and "formConfirmacaoMatricula:btnConfirmar" in dados:
            if self.timeout_confirmar:
                raise httpx.ReadTimeout("lento", request=req)
            self.confirmacoes.append(dict(dados))
            v = self._variante_atual
            if dados.get("formConfirmacaoMatricula:senha") != "certa" or (
                v == "data" and dados.get("formConfirmacaoMatricula:Data") != DATA_FICTICIA
            ):
                return _html(
                    resumo(self.sessao, v, erro="Dados Incorretos, a operação não foi realizada.")
                )
            self.gravadas = list(self.sessao)
            return _html(resumo(self.sessao, sucesso=f"2099/{self.numero}"))
        return None


@pytest.fixture
def sigaa(monkeypatch):
    def _usar(**kw) -> tuple[FakeSigaa, Matricula]:
        estado = Matricula(**kw)
        fake = FakeSigaa(rotas=[estado])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache("matricula:")
        return fake, estado

    yield _usar
    app.invalidar_cache("matricula:")


def _gravou(fake: FakeSigaa) -> bool:
    return any("formConfirmacaoMatricula:btnConfirmar" in d for _, d in fake.posts)


def _iniciou(fake: FakeSigaa) -> bool:
    return any("form:btnIniciarSolicit" in d for _, d in fake.posts)


# --------------------------------------------------------------------------- unitários


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("3", (3, None, None, None)),
        ("#2", (2, None, None, None)),
        ("DIN00001", (None, "DIN00001", None, None)),
        ("din00001 turma 02", (None, "DIN00001", "02", None)),
        ("DIN00001-02", (None, "DIN00001", "02", None)),
        ("DIN00001 / 3", (None, "DIN00001", "3", None)),
        ("DIN00001 - Algoritmos", (None, "DIN00001", None, None)),
        ("Cálculo I turma 1", (None, None, "1", "Cálculo I")),
        ("física", (None, None, None, "física")),
    ],
)
def test_interpretar_alvo(texto, esperado):
    a = P.interpretar_alvo(texto)
    assert (a.indice, a.codigo, a.turma, a.nome) == esperado


def test_interpretar_alvo_sem_indice_e_vazio():
    assert P.interpretar_alvo("3", aceitar_indice=False).nome == "3"
    with pytest.raises(SigaaError, match="Informe"):
        P.interpretar_alvo("  ")


def _itens(*itens: ItemFake) -> list[mat.ItemPlano]:
    return mat.parse_plano(plano(list(itens))).itens


ITENS = [
    ItemFake(SOLIC, "TST00001", "Cálculo Fictício", "01"),
    ItemFake(SOLIC, "TST00010", "Física Fictícia", "02"),
    ItemFake("Matrículas em Turmas de Férias", "TST00010", "Física Fictícia", "01", "MATRICULADO"),
]


def test_escolher_item_plano():
    itens = _itens(*ITENS)
    assert P.escolher_item_plano(itens, "1")[1].codigo == "TST00001"
    assert P.escolher_item_plano(itens, "tst00001")[0] == 1
    assert P.escolher_item_plano(itens, "TST00010 turma 2")[0] == 2
    assert P.escolher_item_plano(itens, "cálculo")[0] == 1
    assert P.escolher_item_plano(itens, "TST09999") is None  # pode estar só na seleção


def test_escolher_item_plano_ambiguo_lista_opcoes():
    itens = _itens(*ITENS)
    with pytest.raises(SigaaError, match="mais de um item") as e:
        P.escolher_item_plano(itens, "TST00010")
    assert "2: TST00010 turma 02" in str(e.value) and "3: TST00010 turma 01" in str(e.value)
    with pytest.raises(SigaaError, match="mais de um item"):
        P.escolher_item_plano(itens, "física")


def test_escolher_item_plano_inexistente_e_vazio():
    itens = _itens(*ITENS)
    with pytest.raises(SigaaError, match="Índice 9 inexistente.*1: TST00001"):
        P.escolher_item_plano(itens, "9")
    with pytest.raises(SigaaError, match="não está no plano"):
        P.escolher_item_plano(itens, "química")
    with pytest.raises(SigaaError, match="vazio"):
        P.escolher_item_plano([], "1")


def test_parse_periodo_fechado_le_mensagem_do_sigaa():
    per = P.parse_periodo_matricula(portal(OPS_FORA))
    assert not per.aberto
    assert per.mensagens == [
        (
            "Ops! Não está no período oficial de matrículas on-line. Período de Renovação de "
            "Matrícula: das 00:01 do dia 23/07/2099 até 26/07/2099"
        )
    ]


def test_parse_periodo_aberto():
    per = P.parse_periodo_matricula(instrucoes())
    assert (per.aberto, per.periodo, per.inicio, per.fim) == (
        True,
        "2099.1",
        "01/02/2099",
        "10/02/2099",
    )
    assert not per.exige_ciencia_regulamento
    assert P.parse_periodo_matricula(instrucoes(concordancia=True)).exige_ciencia_regulamento
    pagina_estranha = "<html><body><h2>Portal do Discente &gt; Dados pessoais</h2></body></html>"
    assert not P.parse_periodo_matricula(pagina_estranha).aberto


def test_parse_turmas_ofertadas():
    ofertas = P.parse_turmas_ofertadas(
        pagina_oferta([CALC, FISICA_1, FISICA_2], False, "curriculo")
    )
    assert [(t.id, t.codigo, t.componente, t.turma, t.horario) for t in ofertas] == [
        ("901", "TST00001", "Cálculo Fictício", "01", "2M12"),
        ("911", "TST00010", "Física Fictícia", "01", "3T12"),
        ("912", "TST00010", "Física Fictícia", "02", "5N34"),
    ]
    assert ofertas[0].docentes == "DOCENTE FICTÍCIO" and ofertas[0].local == "SALA 1"
    assert P.parse_turmas_ofertadas(pagina_oferta([], False, "curriculo")) == []
    assert P.parse_turmas_ofertadas(plano([])) == []


def test_linhas_selecionadas_e_matriculadas():
    html = pagina_selecionadas([CALC, ALGO], matriculadas=[FISICA_1])
    sel = P.parse_turmas_selecionadas(html)
    assert [(s.codigo, s.componente, s.turma, s.matriculada) for s in sel] == [
        ("TST00001", "Cálculo Fictício", "01", False),
        ("TST00002", "Algoritmos Fictícios", "01", False),
        ("TST00010", "Física Fictícia", "01", True),
    ]
    assert P.parse_turmas_selecionadas(pagina_selecionadas([])) == []  # "Remover todas" fora


def test_confirmacao_e_numero():
    soup = P.soup_of(resumo([CALC], "data"))
    form, botao = P.form_confirmacao(soup)
    assert botao["name"] == "formConfirmacaoMatricula:btnConfirmar"
    campos = [(c.rotulo, c.tipo) for c in P.campos_confirmacao(form)]
    assert campos == [("Data de Nascimento", "data_nascimento"), ("Senha", "senha")]
    valores, faltam = P._valores_confirmacao(P.campos_confirmacao(form), "s3nha", {})
    assert faltam == ["Data de Nascimento"] and valores == {
        "formConfirmacaoMatricula:senha": "s3nha"
    }
    valores, faltam = P._valores_confirmacao(
        P.campos_confirmacao(form), "s3nha", {"data_nascimento": "2000-02-01"}
    )
    assert not faltam and valores["formConfirmacaoMatricula:Data"] == DATA_FICTICIA
    assert P.form_confirmacao(P.soup_of(resumo([CALC], sucesso="2099/1"))) is None
    assert P.numero_solicitacao(resumo([CALC], sucesso="2099/1")) == "2099/1"
    assert P.numero_solicitacao(resumo([CALC])) is None


def test_diferenca_planos():
    antes = _itens(ITENS[0], ITENS[1])
    depois = _itens(
        ItemFake(SOLIC, "TST00001", "Cálculo Fictício", "1", "SUBMETIDA", "DEFERIDA"),
        ItemFake(SOLIC, "TST00002", "Algoritmos Fictícios", "01"),
    )
    d = P.diferenca_planos(antes, depois)
    assert [i["codigo"] for i in d["adicionados"]] == ["TST00002"]
    assert [i["codigo"] for i in d["removidos"]] == ["TST00010"]
    assert d["alterados"] == [
        {"codigo": "TST00001", "turma": "1", "antes": "SUBMETIDA", "depois": "SUBMETIDA/DEFERIDA"}
    ]


# --------------------------------------------------------------------------- adicionar


async def test_adicionar_previa_nao_envia_nada(sigaa):
    fake, estado = sigaa()
    r = await P.adicionar_ao_plano("TST00001 turma 01")
    assert r["adicionado"] is False and r["problemas"] == [] and r["token_confirmacao"]
    p = r["previa"]
    assert p["turma_pedida"]["codigo"] == "TST00001" and p["turma_pedida"]["turma"] == "01"
    assert p["periodo_matricula"]["aberto"] and p["periodo_matricula"]["fim"] == "10/02/2099"
    assert [i["codigo"] for i in p["plano_atual"]] == ["TST00002"]
    assert [i["codigo"] for i in p["plano_depois"]] == ["TST00002", "TST00001"]
    assert any("processamento" in a for a in r["avisos"])
    assert not _iniciou(fake) and not _gravou(fake)
    assert estado.gravadas == [ALGO]


async def test_adicionar_confirmado(sigaa):
    fake, estado = sigaa()
    r = await confirmar(P.adicionar_ao_plano, "tst00001")
    assert r["adicionado"] is True and r["confirmado_pelo_sigaa"] is True, r
    assert r["numero_solicitacao"] == "2099/4242"
    assert r["turma_adicionada"]["codigo"] == "TST00001" and "id" not in r["turma_adicionada"]
    assert [i["codigo"] for i in r["diferenca"]["adicionados"]] == ["TST00001"]
    assert r["diferenca"]["removidos"] == []
    assert [i["codigo"] for i in r["plano_depois"]] == ["TST00002", "TST00001"]
    assert estado.gravadas == [ALGO, CALC]
    # corpo dos POSTs: turma marcada no "Adicionar" e senha do servidor na confirmação
    add = next(d for _, d in fake.posts if "formSelecionarTurmas:btaoSelecionarTurmas" in d)
    assert add["selecaoTurmas"] == "901"
    conf = estado.confirmacoes[0]
    assert conf["formConfirmacaoMatricula:senha"] == "certa"
    assert conf["formConfirmacaoMatricula:btnConfirmar"] == "Confirmar Matrículas"
    assert "certa" not in json.dumps(sem_token(r), ensure_ascii=False)


async def test_adicionar_procura_nos_equivalentes(sigaa):
    _, estado = sigaa()
    r = await confirmar(P.adicionar_ao_plano, "TST00030")
    assert r["adicionado"] is True, r
    assert estado.gravadas == [ALGO, EQUIV]


async def test_adicionar_sem_seleção_previa_vai_direto_ao_curriculo(sigaa):
    _, estado = sigaa(gravadas=[])
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert r["adicionado"] is True and estado.gravadas == [CALC]
    assert r["previa"]["plano_atual"] == [] and r["previa"]["mensagens_plano"]


async def test_adicionar_confirmar_sem_token_nao_envia(sigaa):
    fake, estado = sigaa()
    r = await P.adicionar_ao_plano("TST00001", confirmar=True)
    assert r["adicionado"] is False and r["erro"].startswith("NADA foi feito")
    assert r["token_confirmacao"]  # nova prévia
    r = await P.adicionar_ao_plano("TST00001", confirmar=True, token_confirmacao="x.y.z")
    assert r["adicionado"] is False
    assert not _iniciou(fake) and not _gravou(fake) and estado.gravadas == [ALGO]


async def test_adicionar_token_de_outra_turma_e_recusado(sigaa):
    fake, _ = sigaa()
    previa = await P.adicionar_ao_plano("TST00001")
    r = await P.adicionar_ao_plano(
        "TST00010 turma 01", confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert r["adicionado"] is False and "NADA foi feito" in r["erro"]
    assert not _iniciou(fake)


async def test_adicionar_fora_do_periodo(sigaa):
    fake, _ = sigaa(aberto=False)
    r = await P.adicionar_ao_plano("TST00001")
    assert r["token_confirmacao"] is None
    assert r["problemas"][0].startswith("Fora do período de matrícula on-line")
    assert "Não está no período oficial" in r["problemas"][0]
    assert r["previa"]["periodo_matricula"]["aberto"] is False
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert r["adicionado"] is False and "Fora do período" in r["erro"]
    assert not _iniciou(fake) and not _gravou(fake)


async def test_adicionar_exige_ciencia_do_regulamento(sigaa):
    fake, _ = sigaa(concordancia=True)
    r = await P.adicionar_ao_plano("TST00001")
    assert r["token_confirmacao"] is None and "regulamento" in r["problemas"][0]
    assert not _iniciou(fake)


async def test_adicionar_componente_ja_no_plano(sigaa):
    _fake, _ = sigaa()
    r = await P.adicionar_ao_plano("TST00002")
    assert r["token_confirmacao"] is None
    assert "já está no plano (item 1, turma 01)" in r["problemas"][0]


async def test_adicionar_varias_turmas_lista_opcoes_sem_gravar(sigaa):
    fake, estado = sigaa()
    r = await confirmar(P.adicionar_ao_plano, "TST00010")
    assert r["adicionado"] is False
    assert "NADA foi gravado" in r["erro"] and "mais de uma turma" in r["erro"]
    assert "TST00010 turma 01 (3T12" in r["erro"] and "TST00010 turma 02 (5N34" in r["erro"]
    assert not _gravou(fake) and estado.gravadas == [ALGO]
    r = await confirmar(P.adicionar_ao_plano, "TST00010 turma 2")
    assert r["adicionado"] is True and estado.gravadas == [ALGO, FISICA_2]


async def test_adicionar_turma_nao_ofertada(sigaa):
    fake, _ = sigaa()
    r = await confirmar(P.adicionar_ao_plano, "TST09999")
    assert r["adicionado"] is False and "não está entre as turmas" in r["erro"]
    assert "TST00001" in r["erro"] and "TST00030" in r["erro"]
    assert not _gravou(fake)


async def test_adicionar_recusado_pelo_sigaa(sigaa):
    fake, estado = sigaa()
    r = await confirmar(P.adicionar_ao_plano, "TST00020")
    assert r["adicionado"] is False
    assert r["erro"] == "O SIGAA recusou a turma (nada foi gravado): Choque de horário."
    assert not _gravou(fake) and estado.gravadas == [ALGO]


async def test_adicionar_pede_data_de_nascimento(sigaa):
    fake, estado = sigaa(variantes=["data", "data", "data"])
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert r["adicionado"] is False and "Data de Nascimento" in r["erro"]
    assert "NADA foi gravado" in r["erro"] and not _gravou(fake)
    r = await confirmar(P.adicionar_ao_plano, "TST00001", data_nascimento=DATA_FICTICIA)
    assert r["adicionado"] is True and r["previa"]["data_nascimento"] == "informada"
    assert estado.confirmacoes[-1]["formConfirmacaoMatricula:Data"] == DATA_FICTICIA
    assert DATA_FICTICIA not in json.dumps(sem_token(r), ensure_ascii=False)


async def test_adicionar_reabre_resumo_ate_variante_so_senha(sigaa):
    fake, _estado = sigaa(variantes=["cpf", "senha"])
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert r["adicionado"] is True, r
    assert sum("formConfirmacaoMatricula:btnCancelar" in d for _, d in fake.posts) == 1


async def test_adicionar_dados_invalidos_e_dados_incorretos(sigaa):
    _fake, _ = sigaa(variantes=["data"])
    r = await P.adicionar_ao_plano("TST00001", data_nascimento="31/02/2000", cpf="123")
    assert r["token_confirmacao"] is None
    assert any("data_nascimento" in p for p in r["problemas"])
    assert any("cpf" in p for p in r["problemas"])
    r = await confirmar(P.adicionar_ao_plano, "TST00001", data_nascimento="02/02/2000")
    assert r["adicionado"] is False and "Dados Incorretos" in r["erro"]


async def test_adicionar_timeout_na_confirmacao_e_resultado_incerto(sigaa):
    _, _ = sigaa(timeout_confirmar=True)
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert r["adicionado"] is None and r["resultado_incerto"] is True
    assert "plano_matriculas(atualizar=true)" in r["erro"]
    assert "tente novamente" not in r["erro"].casefold()


async def test_adicionar_timeout_antes_de_gravar_nao_e_incerto(sigaa, monkeypatch):
    fake, _ = sigaa()
    original = fake.__call__

    def lento(req):
        if req.url.path == INSTRUCOES_PATH:
            raise httpx.ReadTimeout("lento", request=req)
        return original(req)

    monkeypatch.setattr(app, "_client", make_client(lento))  # type: ignore[arg-type]
    r = await confirmar(P.adicionar_ao_plano, "TST00001")
    assert "resultado_incerto" not in r and "NADA foi gravado" in r["erro"]


# --------------------------------------------------------------------------- remover


async def test_remover_previa(sigaa):
    fake, estado = sigaa(gravadas=[CALC, ALGO])
    r = await P.remover_do_plano("2")
    assert r["removido"] is False and r["token_confirmacao"] and r["problemas"] == []
    assert r["previa"]["item"]["codigo"] == "TST00002" and r["previa"]["item"]["indice"] == 2
    assert [i["codigo"] for i in r["previa"]["plano_depois"]] == ["TST00001"]
    assert not _iniciou(fake) and estado.gravadas == [CALC, ALGO]


async def test_remover_confirmado(sigaa):
    fake, estado = sigaa(gravadas=[CALC, ALGO])
    r = await confirmar(P.remover_do_plano, "algoritmos")
    assert r["removido"] is True and r["confirmado_pelo_sigaa"] is True, r
    assert r["turma_removida"]["codigo"] == "TST00002"
    assert [i["codigo"] for i in r["diferenca"]["removidos"]] == ["TST00002"]
    assert [i["codigo"] for i in r["plano_depois"]] == ["TST00001"]
    assert estado.gravadas == [CALC]
    rem = next(d for _, d in fake.posts if "j_id_jsp_88_1:linkexcluirTurmas" in d)
    assert rem["idTurma"] == "902"


async def test_remover_matriculada_avisa_desistencia(sigaa):
    extra = ItemFake(
        "Matrículas sem Solicitação pelo Discente",
        "TST00010",
        "Física Fictícia",
        "01",
        "MATRICULADO",
    )
    _fake, estado = sigaa(gravadas=[], matriculadas=[FISICA_1], extras_plano=[extra])
    r = await P.remover_do_plano("TST00010")
    assert any("DESISTÊNCIA" in a for a in r["avisos"])
    r = await confirmar(P.remover_do_plano, "TST00010")
    assert r["removido"] is True, r
    assert estado.matriculadas == []


async def test_remover_item_ambiguo_e_inexistente(sigaa):
    ferias = ItemFake(
        "Matrículas em Turmas de Férias", "TST00002", "Algoritmos", "02", "MATRICULADO"
    )
    fake, _ = sigaa(extras_plano=[ferias])
    r = await P.remover_do_plano("TST00002")
    assert "mais de um item" in r["erro"] and "1: TST00002 turma 01" in r["erro"]
    r = await P.remover_do_plano("química")
    assert "não está no plano" in r["erro"]
    r = await P.remover_do_plano("2")
    assert r["token_confirmacao"] is None and "Férias" in r["problemas"][0]
    assert not _iniciou(fake)


async def test_remover_plano_vazio(sigaa):
    fake, _ = sigaa(gravadas=[])
    r = await P.remover_do_plano("1")
    assert "vazio" in r["erro"] and "removido" not in r
    assert not any("form:j_id_jsp_500_1" in d for _, d in fake.posts)  # nem abriu a matrícula


async def test_remover_fora_do_periodo(sigaa):
    fake, _ = sigaa(aberto=False)
    r = await P.remover_do_plano("1")
    assert r["token_confirmacao"] is None and "Fora do período" in r["problemas"][0]
    r = await confirmar(P.remover_do_plano, "1")
    assert r["removido"] is False and not _iniciou(fake)


async def test_remover_codigo_fora_do_plano_procura_na_selecao(sigaa):
    fake, _estado = sigaa()
    r = await P.remover_do_plano("TST09999 turma 01")
    assert r["token_confirmacao"] and any("não aparece no plano" in a for a in r["avisos"])
    r = await confirmar(P.remover_do_plano, "TST09999 turma 01")
    assert r["removido"] is False and "não está entre as turmas selecionadas" in r["erro"]
    assert "TST00002 turma 01" in r["erro"] and not _gravou(fake)


async def test_remover_corequisito_nao_grava(sigaa):
    fake, estado = sigaa(gravadas=[CALC, ALGO, ALGO_LAB], corequisitos={"902": "903"})
    r = await confirmar(P.remover_do_plano, "TST00002")
    assert r["removido"] is False and "removeria também TST00003 turma 01" in r["erro"]
    assert not _gravou(fake) and estado.gravadas == [CALC, ALGO, ALGO_LAB]


async def test_remover_timeout_na_confirmacao(sigaa):
    sigaa(timeout_confirmar=True)
    r = await confirmar(P.remover_do_plano, "1")
    assert r["removido"] is None and r["resultado_incerto"] is True


async def test_previa_nao_vaza_senha_nem_cpf(sigaa):
    sigaa()
    r = await P.adicionar_ao_plano("TST00001", cpf=CPF_FICTICIO)
    texto = json.dumps(sem_token(r), ensure_ascii=False)
    assert "certa" not in texto and "529" not in texto and r["previa"]["cpf"] == "informado"
