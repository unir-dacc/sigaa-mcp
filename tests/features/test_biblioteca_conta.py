"""Conta na biblioteca: parsers (HTML sintético com a estrutura real) e fluxos no FakeSigaa.

Todos os dados são fictícios. As telas de consulta seguem o HTML real (mapeado em 15/12/2026);
as telas de escrita (cadastro, termo, confirmação de reserva, formulário de agendamento,
documento de quitação) seguem os JSPs públicos do SIGAA, pois não podem ser abertas na conta
real. Veja ``docs/features/biblioteca_conta.md``.
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import biblioteca_conta as C

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from .test_biblioteca import ACERVO_FORM, ACERVO_PATH, ACERVO_RESULTADO, DETALHE

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
CIRC = "/sigaa/biblioteca/circulacao"
SITUACAO_PATH = f"{CIRC}/verificaSituacaoUsuarioBiblioteca.jsf"
RESERVAS_PATH = f"{CIRC}/visualizaReservasMaterialBibliotecaDeUmUsuario.jsf"
CONFIRMA_PATH = f"{CIRC}/confirmaReservaMaterialBiblioteca.jsf"
POLITICAS_PATH = f"{CIRC}/paginaMostraInformacoesPoliticasEmprestimos.jsf"
VINCULOS_PATH = f"{CIRC}/paginaMostraInforamacoesVinculosUsuario.jsf"
TERMO_PATH = f"{CIRC}/termoResponsabilidadeAdesaoBibliotecas.jsf"
CADASTRO_PATH = f"{CIRC}/criarSenhaUsuarioBiblioteca.jsf"
DETALHE_PATH = (
    "/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/"
    "paginaDetalhesMateriaisInterna.jsf"
)
AGEND = "/sigaa/biblioteca/informacao_referencia/solicitacao_emprestimo"
MINHAS_PATH = f"{AGEND}/minhasSolicitacoes.jsf"
NOVA_PATH = f"{AGEND}/novaSolicitacao.jsf"
RESUMO_PATH = f"{AGEND}/resumoSolicitacao.jsf"

SAIR = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
VS = '<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id7" />'


def _jsf(form: str, chave: str, extra: str = "") -> str:
    return (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{chave}':'{chave}'{extra}}},'');}}return false"
    )


MENU = {
    C.MENU_CADASTRO: "j_id_jsp_2_10",
    "Pesquisar Material no Acervo": "j_id_jsp_2_11",
    C.MENU_AGENDAMENTOS: "j_id_jsp_2_12",
    C.MENU_SITUACAO: "j_id_jsp_2_13",
    C.MENU_VINCULOS: "j_id_jsp_2_14",
    C.MENU_POLITICAS: "j_id_jsp_2_15",
    C.MENU_RESERVAS: "j_id_jsp_2_16",
}


def _portal(alerta: str = "") -> str:
    itens = "".join(
        f'<li><a href="#" onclick="{_jsf("form", "form:" + j)}">{t}</a></li>'
        for t, j in MENU.items()
    )
    return f"""<html><body>{SAIR}
<div id="painel-mensagens">{alerta}<div class="alert alert-warning">× Fechar O sistema será
 reiniciado às 22:00.</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" /><ul><li>Biblioteca<ul>{itens}</ul></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" /></form></body></html>"""


PORTAL = _portal()


def portal_alerta(texto: str, classe: str = "alert-danger") -> str:
    return _portal(f'<div class="alert {classe}">× Fechar {texto}</div>')


# ----------------------------------------------------------------------------- situação


DADOS_USUARIO = """
<table class="listagem tabelaRelatorio"><tbody><tr><td><img src="/sigaa/img/no_picture.png"/>
</td><td><table><tr><th>CPF:</th><td>000.000.000-00</td></tr><tr><th>Nome:</th>
<td>FULANO FICTÍCIO</td></tr><tr><th>E-mail:</th><td>fulano@exemplo.invalid</td></tr>
</table></td></tr></tbody></table>"""


def _botao_quitacao(sufixo: str = "") -> str:
    return (
        f'<input id="formVerificaSituacaoUsario:cmdEmiteQuitacaoComConfirmacaoEncerramento'
        f'{sufixo}" name="formVerificaSituacaoUsario:cmdEmiteQuitacaoComConfirmacaoEncerramento'
        f'{sufixo}" onclick="return confirm(\'Confirma o Encerramento deste Vínculo ? Não será '
        f'mais possível realizar empréstimos com ele ! \');" type="submit" '
        f'value="Emitir Quitação"/>'
    )


def _vinculo(nome: str, flags: str, botao: str, detalhe: str, corpo: str) -> str:
    return f"""
<tr style="background-color:#DEDFE3; font-weight: bold;">
 <td colspan="5" style=" color: blue; ">{nome} {flags}</td>
 <td colspan="2" style="text-align: right; ">{botao}</td></tr>
<tr style="background-color:#DEDFE3; font-weight: bold;"><td colspan="7" style=";">
 ( {detalhe} )  </td></tr>{corpo}"""


SEM_EMPRESTIMOS = (
    '<tr><td colspan="7" style="color:green; text-align: center;">Usuário não possui '
    "empréstimos ativos com esse vínculo</td></tr>"
)
COM_EMPRESTIMO = """
<tr style="background-color:#EEEEEE;"><th>Cód. Barras</th><th>Data de Empréstimo</th>
 <th>Data de Renovação</th><th>Prazo para Devolução</th><th>Biblioteca</th><th>Renovável</th></tr>
<tr class="linhaPar"><td style="text-align: center;">B000001</td>
 <td>01/11/2026 10:00</td><td>-</td><td style='text-align: center;color:#FF0000;'>10/11/2026 23:59</td>
 <td>Biblioteca Central Fictícia</td><td>NÃO</td></tr>"""


def situacao(ativos: str, inativos: str = "", status: str = "", tfoot: str = "") -> str:
    status = status or '<span style="color:green;">Usuário Sem Pendências</span> <br/>'
    return f"""<html><body>{SAIR}
<h2>Portal do Discente &gt; Verificar a Situação do Usuário</h2>
<div class="descricaoOperacao"><p>ATENÇÃO: Caso seja emitido o documento de quitação...</p></div>
<form id="formVerificaSituacaoUsario" name="formVerificaSituacaoUsario" method="post"
 action="{SITUACAO_PATH}">
<input type="hidden" name="formVerificaSituacaoUsario" value="formVerificaSituacaoUsario" />
<table class="visualizacao" style="width:100%;"><caption>Situação do Usuário nas Bibliotecas
</caption>
<tr><td colspan="2">{DADOS_USUARIO}</td></tr>
<tr><td colspan="2"><div style="font-weight:bold;text-align:center;">{status}</div></td></tr>
<tr><td colspan="2"><table class="subFormulario" style="width:100%;">
 <caption>Vínculos Ativos do Usuário</caption>{ativos}</table></td></tr>
<tr><td colspan="2"><table class="subFormulario" style="width:100%;">
 <caption>Vínculos Inativos do Usuário</caption>{inativos}</table></td></tr>
<tfoot><tr><td colspan="2" style="text-align:center;">{tfoot}</td></tr></tfoot>
</table>{VS}</form></body></html>"""


SITUACAO_OK = situacao(
    _vinculo(
        "ALUNO DE GRADUAÇÃO",
        "[ VÍNCULO ATUAL ]",
        _botao_quitacao(),
        "000000 - CURSO FICTÍCIO, UNIDADE FICTÍCIA",
        SEM_EMPRESTIMOS,
    ),
    _vinculo(
        "ALUNO DE PÓS-GRADUAÇÃO",
        " [ VÍNCULO QUITADO ]",
        "",
        "000001 - OUTRO CURSO, OUTRA UNIDADE",
        SEM_EMPRESTIMOS,
    ),
)
SITUACAO_DOIS_BOTOES = situacao(
    _vinculo("ALUNO DE GRADUAÇÃO", "[ VÍNCULO ATUAL ]", _botao_quitacao(), "1 - A", SEM_EMPRESTIMOS)
    + _vinculo("ALUNO ESPECIAL", "", _botao_quitacao("j_id_1"), "2 - B", SEM_EMPRESTIMOS)
)
SITUACAO_EMPRESTIMO = situacao(
    _vinculo("ALUNO DE GRADUAÇÃO", "[ VÍNCULO ATUAL ]", "", "1 - A", COM_EMPRESTIMO),
    status='<span style="color:red;">Usuário possui empréstimos em atraso</span> <br/>',
)
SITUACAO_SEM_VINCULO = situacao(
    "",
    tfoot='<input type="submit" name="formVerificaSituacaoUsario:j_id_jsp_1_40" '
    'value="Emitir Quitação" />',
).replace(
    "<tfoot>",
    '<tr><td colspan="2" style="color:green; text-align: center;">Usuário nunca utilizou, nem  '
    "possui vínculos para utilizar a biblioteca</td></tr><tfoot>",
)
QUITACAO_DOC = """<html><body><h3>DECLARAÇÃO DE QUITAÇÃO </h3>
<div id="divMensagemDeclaracao">Esse vínculo foi quitado e não poderá mais ser usado.</div>
<div id="divAutenticacao"><h4>ATENÇÃO</h4><p>informando o código de verificação
 <span>ab12cd34ef</span></p></div></body></html>"""


# ----------------------------------------------------------------------------- reservas


def _linha_reserva(i: int, titulo: str, status: str, cancelavel: bool = True) -> str:
    link = (
        f'<a href="#" id="formularioListaReservasDoUsuario:j_id_{i}:cmdLinkCancelarPropriaReserva"'
        f' onclick="{_jsf("formularioListaReservasDoUsuario", f"formularioListaReservasDoUsuario:j_id_{i}:cmdLinkCancelarPropriaReserva", f",'idReservaCancelamento':'90{i}'")}">'
        '<img src="/sigaa/img/delete_old.gif" style="border:none" title="Cancelar Reserva" /></a>'
        if cancelavel
        else ""
    )
    return f"""<tr class="linhaPar"><td style="text-align:center">0{i}/12/2026 10:00</td>
 <td>{titulo}</td><td>Biblioteca Central Fictícia</td><td>{status}</td>
 <td style="text-align: center">{i}°</td><td style="text-align:center">2{i}/12/2026</td>
 <td style="text-align:center"></td><td>{link}</td></tr>"""


def reservas(alerta: str = "") -> str:
    return f"""<html><body>{SAIR}<div id="painel-mensagens">{alerta}</div>
<h2>Portal do Discente &gt; Visualizar Minhas Reservas</h2>
<form id="formularioListaReservasDoUsuario" name="formularioListaReservasDoUsuario"
 method="post" action="{RESERVAS_PATH}">
<input type="hidden" name="formularioListaReservasDoUsuario"
 value="formularioListaReservasDoUsuario" />{DADOS_USUARIO}
<table class="listagem"><caption>Reservas do Usuário ( 2 )</caption>
<thead><tr><th>Data da Solicitação</th><th>Título Reservado</th><th>Biblioteca</th>
<th>Status</th><th>Posição</th><th>Previsão de Retirada</th><th>Data para Retirada</th>
<th></th></tr></thead>
{_linha_reserva(1, "Algoritmos teoria fictícia", "SOLICITADA")}
{_linha_reserva(2, "Cálculo de mentira", "EM ESPERA")}
<tfoot><tr><td colspan="8"><input type="submit" name="x:cancelar" value="Cancelar" /></td>
</tr></tfoot></table>{VS}</form></body></html>"""


RESERVAS = reservas()
SEM_RESERVAS = portal_alerta("Ops! O discente não possui solitações de reserva de materiais.")
CONFIRMA_RESERVA = f"""<html><body>{SAIR}
<h2>Portal do Discente &gt; Realizar Nova Reserva</h2>
<form id="formularioSolicitarReserva" name="formularioSolicitarReserva" method="post"
 action="{CONFIRMA_PATH}">
<input type="hidden" name="formularioSolicitarReserva" value="formularioSolicitarReserva" />
<table class="visualizacao"><tr><td>Algoritmos teoria fictícia</td></tr>
<tr><td style="text-align: center; font-size: 14px; font-weight: bold;"> Previsão para
 retirada do material: 20/01/2027 10:00 </td></tr></table>
<table class="formulario"><tfoot><tr><td colspan="6">
<input id="formularioSolicitarReserva:solicitarReservas" type="submit"
 name="formularioSolicitarReserva:solicitarReservas" value="Confirmar Reserva"
 onclick="return confirm('Confirma reserva do material ? ');" />
<input type="submit" name="formularioSolicitarReserva:cmdCancelar" value="Cancelar" />
</td></tr></tfoot></table>{VS}</form></body></html>"""

# ----------------------------------------------------------------------------- agendamentos


def agendamentos(com_novo: bool = True, linhas: bool = True, alerta: str = "") -> str:
    novo = (
        f'<img src="/sigaa/img/clock.png"/><a href="#" onclick="'
        f'{_jsf("j_id_jsp_3_1", "j_id_jsp_3_1:j_id_jsp_3_2")}">Novo Agendamento</a>'
        if com_novo
        else ""
    )
    corpo = (
        """<thead><tr><th>Número</th><th>Tipo de Agendamento</th>
<th>Biblioteca onde a solicitação se encontra</th><th>Horário agendado</th>
<th>Data da Solicitação</th><th>Situação</th><th></th><th></th></tr></thead>
<tr class="linhaPar"><td>15</td><td>Empréstimo</td><td>Biblioteca Central Fictícia</td>
<td>20/01/2027 14:00 - 15:00</td><td>10/12/2026</td><td>Solicitado</td>
<td><a href="#" title="Visualizar" onclick="x"><img src="/sigaa/img/view.gif"
 alt="Visualizar"/></a></td>
<td><a href="#" onclick="jsfcljs(document.getElementById('j_id_jsp_3_1'),{'j_id_jsp_3_1:j_id_9':'j_id_jsp_3_1:j_id_9','idSolicitacao':'77'},'');return false">
<img src="/sigaa/img/delete_old.gif" title="Cancelar" /></a></td></tr>"""
        if linhas
        else '<tr><td style="color:#FF0000;">Não há solicitações cadastradas.</td></tr>'
    )
    return f"""<html><body>{SAIR}<div id="painel-mensagens">{alerta}</div>
<h2>Portal do Discente &gt; Meus Agendamentos de Empréstimo</h2>
<form id="j_id_jsp_3_1" name="j_id_jsp_3_1" method="post" action="{MINHAS_PATH}">
<input type="hidden" name="j_id_jsp_3_1" value="j_id_jsp_3_1" />
<div class="infoAltRem">{novo}<img src="/sigaa/img/view.gif"/>: Visualizar
<img src="/sigaa/img/delete_old.gif"/>: Cancelar</div>
<table class="listagem"><caption class="listagem">Meus Agendamentos</caption>{corpo}</table>
{VS}</form></body></html>"""


def _a4j(form: str, n: str) -> str:
    return (
        f"A4J.AJAX.Submit('_viewRoot','{form}',event,{{'similarityGroupingId':'{form}:{n}',"
        f"'parameters':{{'{form}:{n}':'{form}:{n}'}} ,'actionUrl':'{NOVA_PATH}'}} )"
    )


def nova_solicitacao(etapa: int, com_titulo: bool = False) -> str:
    """Formulário de agendamento: 0 = inicial; 1 = biblioteca escolhida; 2 = data escolhida."""
    f = "formSolicitaAgendamento"
    sel = 'selected="selected" ' if etapa >= 1 else ""
    data = (
        f"""<tr><th></th><td>Período disponível para agendamento: <span>15/12/2026</span> até
<span>31/01/2027</span>.</td></tr>
<tr><th class="required">Data do Agendamento:</th><td><input type="text" name="{f}:j_id_40"
 value="{"20/01/2027" if etapa >= 2 else ""}" onchange="{_a4j(f, "j_id_41")}" /></td></tr>"""
        if etapa >= 1
        else ""
    )
    horario = (
        f"""<tr><th class="required">Horário do Agendamento:</th><td><div id="divHorario">
<select id="{f}:horarioSolicitacao" name="{f}:horarioSolicitacao" size="3">
<option value="5">14:00 - 15:00</option><option value="6">15:00 - 16:00</option></select>
</div></td></tr>"""
        if etapa >= 2
        else ""
    )
    titulos = (
        f"""<tr><th></th><td><table id="{f}:titulo"><thead><tr><th>Títulos adicionados</th></tr>
</thead><tbody><tr class="linhaPar"><td>Algoritmos teoria fictícia</td></tr></tbody></table>
</td></tr>"""
        if com_titulo
        else ""
    )
    return f"""<html><body>{SAIR}<h2>Portal do Discente &gt; Novo Agendamento de Empréstimo</h2>
<form id="{f}" name="{f}" method="post" action="{NOVA_PATH}">
<input type="hidden" name="{f}" value="{f}" />
<table class="formulario"><caption class="listagem">Novo Agendamento</caption>
<tr><th class="required">Tipo de Agendamento:</th><td><span style="font-weight: bold;">
Empréstimo</span></td></tr>
<tr><th class="required">Biblioteca de Envio da Solicitação:</th><td>
<select id="{f}:comBoxBibliotecas" name="{f}:comBoxBibliotecas" onchange="{_a4j(f, "j_id_30")}">
<option value="0">-- SELECIONE --</option>
<option {sel}value="11">Biblioteca Central Fictícia</option>
<option value="12">Biblioteca Setorial Fictícia</option></select></td></tr>
{data}{horario}
<tr><th class="required">Livro:</th><td><img src="/sigaa/img/buscar.gif"/>
<a href="#" onclick="{_jsf(f, f + ":j_id_50")}">Pesquisar no Acervo</a></td></tr>{titulos}
<tr><th>Comentários:</th><td><textarea name="{f}:txtComentarios"></textarea></td></tr>
<tfoot><tr><td colspan="3">
<input id="{f}:confirmButton" type="submit" name="{f}:confirmButton" value="Avançar &gt;&gt;" />
<input type="submit" name="{f}:voltar" value="Cancelar" /></td></tr></tfoot>
</table>{VS}</form></body></html>"""


BUSCA_SELECAO = ACERVO_RESULTADO.replace(
    '<img src="/sigaa/img/view.gif" title="Visualizar Informações dos Materiais Informacionais" />',
    '<img src="/sigaa/img/seta.gif" style="border:none" title="Selecionar" />',
)
RESUMO = f"""<html><body>{SAIR}<h2>Resumo da Solicitação</h2>
<form id="form" name="form" method="post" action="{RESUMO_PATH}">
<input type="hidden" name="form" value="form" /><table class="visualizacao"><tfoot><tr><td>
<input id="form:confirmButton" type="submit" name="form:confirmButton"
 value="Cadastrar Solicitação" onclick="return prevenirDuploClique();" />
<input type="submit" name="form:voltar" value="&lt;&lt; Voltar" /></td></tr></tfoot></table>
{VS}</form></body></html>"""

# ----------------------------------------------------------------------------- políticas/vínculos


def politicas(cadastrado: bool = True) -> str:
    f = "formVisualizarPoliticaPolitica"
    uso = (
        "<tr><th colspan='2'>O senhor(a) está utilizando a Política de Empréstimo de:</th></tr>"
        "<tr><th colspan='2'>ALUNO DE GRADUAÇÃO</th></tr>"
        if cadastrado
        else "<tr><th colspan='2'><span style='color: red;'>O senhor(a) está utilizando nenhuma "
        "Política de Empréstimo no momento</span></th></tr><tr><th colspan='2'></th></tr>"
    )

    def oc(n: str) -> str:
        return (
            f"A4J.AJAX.Submit('{f}',event,{{'similarityGroupingId':'{f}:{n}','parameters':"
            f"{{'{f}:{n}':'{f}:{n}'}} ,'containerId':'j_id_jsp_5_0'}} )"
        )

    return f"""<html><body>{SAIR}<h2>Portal do Discente &gt; Políticas de Empréstimo</h2>
<form id="{f}" name="{f}" method="post" action="{POLITICAS_PATH}">
<input type="hidden" name="{f}" value="{f}" />
<table class="formulario"><caption>Política de Empréstimo</caption>{uso}
<tr><th>Biblioteca:</th><td><select id="{f}:biblioteca" name="{f}:biblioteca"
 onchange="{oc("j_id_jsp_5_7")}"><option selected="selected" value="-1">-- Selecione --</option>
<option value="301">Biblioteca Central Fictícia</option></select></td></tr>
<tr><th>Vínculo do Usuário:</th><td><select disabled="disabled" id="{f}:selectTipoUsuario"
 name="{f}:selectTipoUsuario" onchange="{oc("j_id_jsp_5_11")}">
<option value="-1">-- Selecione --</option><option value="1">ALUNO DE GRADUAÇÃO</option>
<option value="2">ALUNO DE PÓS-GRADUAÇÃO</option></select></td></tr>
<tfoot><tr><td><input type="submit" name="{f}:cancelar" value="Cancelar" /></td></tr></tfoot>
</table>{VS}</form></body></html>"""


POLITICAS_R1 = (
    '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
    + politicas().split("<body>")[1].replace(' disabled="disabled"', "")
    + '<span id="ajax-view-state"><input type="hidden" name="javax.faces.ViewState" '
    'value="j_id8"/></span>'
)
POLITICAS_R2 = """<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>
<table id="formVisualizarPoliticaPolitica:dataTablePoliticas"><thead><tr>
<th>Tipo do Empréstimo</th><th>Status dos Materiais</th><th>Tipo dos Materiais</th>
<th>Quantidade de Materiais</th><th>Prazo do Empréstimo</th><th>Unidade</th>
<th>Quantidade de Renovações</th></tr></thead><tbody>
<tr><td>NORMAL</td><td>[REGULAR]</td><td>[Livro, DVD-ROM]</td><td>4</td><td>7</td><td>DIAS</td>
<td>3</td></tr>
<tr><td>ESPECIAL</td><td>[REGULAR]</td><td>TODOS</td><td>2</td><td>24</td><td>HORAS</td>
<td>0</td></tr></tbody></table>
<span id="ajax-view-state"><input type="hidden" name="javax.faces.ViewState" value="j_id9"/>
</span></body></html>"""

VINCULOS = f"""<html><body>{SAIR}
<h2>Portal do Discente &gt; Visualizar as Informações sobre os Vínculos do Usuário no Sistema</h2>
<form id="j_id_jsp_6_1" name="j_id_jsp_6_1" method="post" action="{VINCULOS_PATH}">
<input type="hidden" name="j_id_jsp_6_1" value="j_id_jsp_6_1" />
<table class="visualizacao"><caption>Informações dos Vínculos</caption>
<tr><td>{DADOS_USUARIO}</td></tr><tr><td>
<table class="subFormulario"><caption>Vínculos de Discente</caption>
<thead><tr><th>Matrícula</th><th>Nível de Ensino</th><th>Tipo de Discente</th>
<th>Status do Discente</th><th>Permite Empréstimos ? </th><th> </th></tr></thead>
<tr class="linhaPar"><td>000000</td><td>GRADUAÇÃO</td><td>REGULAR</td><td>ATIVO</td>
<td style="color:green;"> Sim </td><td></td></tr>
<tr class="linhaImpar"><td>000001</td><td>LATO SENSU</td><td>ESPECIAL</td><td>CONCLUÍDO</td>
<td style="color:red;"> Não </td><td>Vínculo inativo</td></tr>
</table></td></tr></table>
<input type="submit" name="j_id_jsp_6_1:botaoVoltarVerificaVinculosUsuarios" value="Voltar" />
{VS}</form></body></html>"""

# ----------------------------------------------------------------------------- cadastro


TERMO = f"""<html><body>{SAIR}
<h2>Portal do Discente &gt; Termo de Responsabilidade de Adesão às Bibliotecas</h2>
<form id="form" name="form" method="post" action="{TERMO_PATH}">
<input type="hidden" name="form" value="form" />
<div class="descricaoOperacao"><h4>Termo de Responsabilidade</h4>
<p>Comprometo-me a devolver os materiais no prazo (texto fictício).</p>
<input id="form:checkConcordancia" type="checkbox" name="form:checkConcordancia" />
<label for="form:checkConcordancia">Declaro que li e concordo com o Termo.</label></div>
<input id="form:btnIniciarSolicit" type="submit" name="form:btnIniciarSolicit"
 value="Iniciar Cadastro &gt;&gt;" />{VS}</form></body></html>"""


def form_cadastro(botao: str = "Cadastrar") -> str:
    return f"""<html><body>{SAIR}
<h2>Portal do Discente &gt; Cadastrar para Utilizar os Serviços da Biblioteca</h2>
<form id="form" name="form" method="post" action="{CADASTRO_PATH}">
<input type="hidden" name="form" value="form" />
<table class="formulario"><caption> Definir Senha de Utilização da Biblioteca </caption>
<tr><th colspan="2"><select id="form:listaComponentesCurriculares"
 name="form:listaComponentesCurriculares"><option value="D1">ALUNO DE GRADUAÇÃO - 000000</option>
<option value="D2">ALUNO ESPECIAL - 000001</option></select></th></tr>
<tr><th>Digite a senha para usar na biblioteca:</th><td><input type="password" id="senha1"
 name="senha1" maxlength="8" /></td></tr>
<tr><th>Confirme a senha:</th><td><input type="password" id="senha2" name="senha2" /></td></tr>
<tr><th>Entre com a sua senha do sistema para validação:</th><td>
<input type="password" id="senhaSigaa" name="senhaSigaa" /></td></tr>
<tfoot><tr><td colspan="2"><input type="submit" name="form:j_id_jsp_7_9" value="{botao}" />
<input type="submit" name="form:j_id_jsp_7_10" value="Cancelar" /></td></tr></tfoot>
</table>{VS}</form></body></html>"""


CADASTRADO = portal_alerta(
    "Usuário cadastrado para utilizar os serviços das bibliotecas do sistema.", "alert-success"
)

# ----------------------------------------------------------------------------- unitários


def test_parse_situacao():
    res = C.parse_situacao(SITUACAO_OK)
    assert res["cadastrado"] is True and res["sem_pendencias"] is True
    assert res["situacao"] == ["Usuário Sem Pendências"]
    atual, pos = res["vinculos"]
    assert (atual.vinculo, atual.ativo, atual.atual, atual.quitado) == (
        "ALUNO DE GRADUAÇÃO",
        True,
        True,
        False,
    )
    assert atual.pode_emitir_quitacao and atual.emprestimos_ativos == []
    assert atual.detalhe == "000000 - CURSO FICTÍCIO, UNIDADE FICTÍCIA"
    assert pos.ativo is False and pos.quitado and not pos.pode_emitir_quitacao
    assert len(res["_botoes"]) == 1
    assert "000.000.000-00" not in str(C._publico(res))  # dados cadastrais fora


def test_parse_situacao_com_emprestimo_e_sem_vinculo():
    res = C.parse_situacao(SITUACAO_EMPRESTIMO)
    assert res["sem_pendencias"] is False and res["_botoes"] == []
    (e,) = res["vinculos"][0].emprestimos_ativos
    assert e.codigo_barras == "B000001" and e.prazo_devolucao == "2026-11-10T23:59"
    assert e.atrasado is True and e.renovavel is False and e.data_renovacao is None
    sem = C.parse_situacao(SITUACAO_SEM_VINCULO)
    assert sem["sem_vinculo"] is True and sem["cadastrado"] is False
    assert [v for v, _ in sem["_botoes"]] == [None]


def test_parse_situacao_redireciona_para_cadastro_ou_ops():
    res = C.parse_situacao(form_cadastro())
    assert res["cadastrado"] is False and res["vinculos"] == [] and res["mensagens"]
    ops = C.parse_situacao(portal_alerta("Ops! Usuário não cadastrado no sistema de bibliotecas."))
    assert ops["mensagens"] == ["Ops! Usuário não cadastrado no sistema de bibliotecas."]
    with pytest.raises(SigaaError):
        C.parse_situacao(PORTAL)


def test_parse_reservas():
    res = C.parse_reservas(RESERVAS)
    r1, r2 = res["reservas"]
    assert r1.titulo == "Algoritmos teoria fictícia" and r1.status == "SOLICITADA"
    assert r1.data_solicitacao == "2026-12-01T10:00" and r1.posicao == 1
    assert r1.previsao_retirada == "2026-12-21" and r1.data_retirada is None
    assert r1.pode_cancelar and r2.posicao == 2
    vazio = C.parse_reservas(SEM_RESERVAS)
    assert vazio["reservas"] == [] and vazio["mensagens"] == [
        "Ops! O discente não possui solitações de reserva de materiais."
    ]


def test_parse_agendamentos():
    res = C.parse_agendamentos(agendamentos())
    (a,) = res["agendamentos"]
    assert (a.numero, a.situacao, a.horario) == ("15", "Solicitado", "20/01/2027 14:00 - 15:00")
    assert a.data_solicitacao == "2026-12-10" and a.pode_cancelar and res["novo_agendamento"]
    vazio = C.parse_agendamentos(agendamentos(com_novo=False, linhas=False))
    assert vazio["agendamentos"] == [] and vazio["novo_agendamento"] is False
    assert vazio["mensagens"] == ["Não há solicitações cadastradas."]


def test_parse_politicas():
    ini = C.parse_politicas_inicial(politicas())
    assert ini["vinculo_em_uso"] == "ALUNO DE GRADUAÇÃO"
    assert ini["bibliotecas"] == {"Biblioteca Central Fictícia": "301"}
    assert list(ini["vinculos"]) == ["ALUNO DE GRADUAÇÃO", "ALUNO DE PÓS-GRADUAÇÃO"]
    assert C.parse_politicas_inicial(politicas(cadastrado=False))["vinculo_em_uso"] is None
    normal, especial = C.parse_politicas(POLITICAS_R2)
    assert (normal.tipo_emprestimo, normal.quantidade_materiais, normal.prazo) == ("NORMAL", 4, 7)
    assert normal.unidade_prazo == "DIAS" and normal.renovacoes == 3
    assert especial.unidade_prazo == "HORAS" and especial.renovacoes == 0


def test_submissao_a4j():
    soup = C._sopa(politicas())
    form = soup.find("form")
    sel = form.find("select")
    sub = C.submissao_a4j(form, sel, "301", "https://sigaa.exemplo/x")
    assert sub.url.endswith(POLITICAS_PATH)
    assert sub.data["AJAXREQUEST"] == "j_id_jsp_5_0"
    assert sub.data["formVisualizarPoliticaPolitica:biblioteca"] == "301"
    k = "formVisualizarPoliticaPolitica:j_id_jsp_5_7"
    assert sub.data[k] == k and sub.data["javax.faces.ViewState"] == "j_id7"
    with pytest.raises(SigaaError):
        C.submissao_a4j(form, form.find("input"), "x", "https://sigaa.exemplo/x")


def test_parse_vinculos():
    res = C.parse_vinculos(VINCULOS)
    ativo, inativo = res["vinculos"]
    assert ativo.categoria == "Vínculos de Discente" and ativo.permite_emprestimos is True
    assert (ativo.matricula, ativo.nivel, ativo.tipo, ativo.status) == (
        "000000",
        "GRADUAÇÃO",
        "REGULAR",
        "ATIVO",
    )
    assert inativo.permite_emprestimos is False and inativo.outros == {
        "observação": "Vínculo inativo"
    }
    assert "fulano" not in str(res).casefold()


def test_analisar_cadastro():
    termo = C.analisar_cadastro(TERMO)
    assert termo["tipo"] == "termo" and "texto fictício" in termo["termo"]
    assert termo["botao"]["value"].startswith("Iniciar Cadastro")
    form = C.analisar_cadastro(form_cadastro())
    assert form["tipo"] == "formulario" and form["cadastrar"] is not None
    assert list(form["vinculos"]) == ["ALUNO DE GRADUAÇÃO - 000000", "ALUNO ESPECIAL - 000001"]
    alterar = C.analisar_cadastro(form_cadastro("Alterar"))
    assert alterar["cadastrar"] is None and alterar["alterar"] is not None
    assert C.analisar_cadastro(PORTAL)["tipo"] == "outro"


def test_interpretar_resultado():
    ok = C.interpretar_resultado(CADASTRADO, r"cadastrad")
    assert ok["confirmado"] is True
    erro = C.interpretar_resultado(portal_alerta("Ops! A senha do sistema está incorreta!"), "x")
    assert erro == {"confirmado": False, "mensagens": ["Ops! A senha do sistema está incorreta!"]}
    assert C.interpretar_resultado(PORTAL, "x")["confirmado"] is None


def test_escolher_titulo_e_texto():
    from sigaa_mcp.features.biblioteca import TituloAcervo

    ts = [TituloAcervo("Algoritmos", id_titulo="1"), TituloAcervo("Algoritmos II", id_titulo="2")]
    assert C.escolher_titulo(ts, "algoritmos", None)[0].id_titulo == "1"
    assert C.escolher_titulo(ts, "x", "2")[0].id_titulo == "2"
    t, probs = C.escolher_titulo(ts, "algo", None)
    assert t is None and "id_titulo" in probs[0]
    assert C.escolher_titulo([], "x", None)[1] == ["Nenhum título encontrado no acervo para 'x'."]
    assert C._escolher_texto(["A b", "C d"], "c", "biblioteca") == ("C d", None)
    assert C._escolher_texto(["A"], None, "horário") == ("A", None)
    assert C._escolher_texto(["A", "B"], None, "horário")[1].startswith("Informe horário")


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Rotas do FakeSigaa para a conta na biblioteca; registra cada POST de escrita."""

    def __init__(self, **paginas: str):
        self.portal = PORTAL
        self.paginas = {
            C.MENU_SITUACAO: SITUACAO_OK,
            C.MENU_RESERVAS: RESERVAS,
            C.MENU_AGENDAMENTOS: agendamentos(),
            C.MENU_POLITICAS: politicas(),
            C.MENU_VINCULOS: VINCULOS,
            C.MENU_CADASTRO: TERMO,
            "Pesquisar Material no Acervo": ACERVO_FORM,
        }
        self.paginas.update(paginas)
        self.cadastro_aberto = 0
        self.escritas: list[tuple[str, dict]] = []  # (tipo, dados do POST)
        self.a4j: list[dict] = []
        self.modo_agendamento = False

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET":
            return httpx.Response(200, text=self.portal) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            for texto, j in MENU.items():
                if f"form:{j}" in dados:
                    if texto == C.MENU_CADASTRO:
                        self.cadastro_aberto += 1
                    return httpx.Response(200, text=self.paginas[texto])
        if path == SITUACAO_PATH:
            self.escritas.append(("quitacao", dados))
            return httpx.Response(200, text=QUITACAO_DOC)
        if path == RESERVAS_PATH and "idReservaCancelamento" in dados:
            self.escritas.append(("cancelar_reserva", dados))
            return httpx.Response(200, text=reservas(_ok("Reserva cancelada com sucesso.")))
        if path == ACERVO_PATH:
            if "formBuscaInternaMultiCampo" in dados:
                return httpx.Response(
                    200, text=BUSCA_SELECAO if self.modo_agendamento else ACERVO_RESULTADO
                )
            if "idTitulo" in dados and self.modo_agendamento:
                return httpx.Response(200, text=nova_solicitacao(2, com_titulo=True))
            if "idTitulo" in dados:
                return httpx.Response(200, text=DETALHE)
        if path == DETALHE_PATH and "formDetalhesMateriaisInterno:linkSolicitarReserva" in dados:
            return httpx.Response(200, text=CONFIRMA_RESERVA)
        if path == CONFIRMA_PATH:
            self.escritas.append(("reserva", dados))
            return httpx.Response(
                200, text=reservas(_ok("Sua reserva foi confirmada com sucesso."))
            )
        if path == POLITICAS_PATH:
            self.a4j.append(dados)
            vinc = dados.get("formVisualizarPoliticaPolitica:selectTipoUsuario", "-1")
            return httpx.Response(200, text=POLITICAS_R1 if vinc == "-1" else POLITICAS_R2)
        if path == TERMO_PATH:
            self.escritas.append(("termo", dados))
            return httpx.Response(200, text=form_cadastro())
        if path == CADASTRO_PATH:
            self.escritas.append(("cadastro", dados))
            return httpx.Response(200, text=CADASTRADO)
        if path == MINHAS_PATH and "j_id_jsp_3_1:j_id_jsp_3_2" in dados:
            return httpx.Response(200, text=nova_solicitacao(0))
        if path == NOVA_PATH:
            if "AJAXREQUEST" in dados:
                self.a4j.append(dados)
                etapa = 2 if dados.get("formSolicitaAgendamento:j_id_40") else 1
                return httpx.Response(200, text=nova_solicitacao(etapa))
            if "formSolicitaAgendamento:j_id_50" in dados:
                self.modo_agendamento = True
                self.escritas.append(("agendamento_dados", dados))
                return httpx.Response(200, text=ACERVO_FORM)
            if "formSolicitaAgendamento:confirmButton" in dados:
                self.escritas.append(("agendamento_avancar", dados))
                return httpx.Response(200, text=RESUMO)
        if path == RESUMO_PATH:
            self.escritas.append(("agendamento", dados))
            return httpx.Response(
                200,
                text=agendamentos(alerta=_ok("Solicitação de agendamento cadastrada com sucesso.")),
            )
        return None


def _ok(texto: str) -> str:
    return f'<div class="alert alert-success">× Fechar {texto}</div>'


@pytest.fixture
def ambiente(monkeypatch):
    def criar(**paginas):
        rotas = Rotas(**paginas)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


def _tipos(rotas: Rotas) -> list[str]:
    return [t for t, _ in rotas.escritas]


async def test_consultas(ambiente):
    rotas, fake = ambiente()
    sit = await C.situacao_biblioteca()
    assert sit["cadastrado"] is True and sit["vinculos"][0]["pode_emitir_quitacao"] is True
    assert "_botoes" not in sit
    res = await C.minhas_reservas()
    assert res["total"] == 2 and res["reservas"][0]["pode_cancelar"] is True
    ag = await C.meus_agendamentos()
    assert ag["total"] == 1 and ag["novo_agendamento"] is True
    vin = await C.vinculos_biblioteca()
    assert [v["permite_emprestimos"] for v in vin["vinculos"]] == [True, False]
    pol = await C.politicas_emprestimo()
    assert pol["biblioteca"] == "Biblioteca Central Fictícia"
    assert pol["vinculo"] == "ALUNO DE GRADUAÇÃO" and len(pol["politicas"]) == 2
    a1, a2 = rotas.a4j
    assert (
        a1["AJAXREQUEST"] == "j_id_jsp_5_0"
        and a1["formVisualizarPoliticaPolitica:biblioteca"] == "301"
    )
    assert a2["formVisualizarPoliticaPolitica:selectTipoUsuario"] == "1"
    assert a2["javax.faces.ViewState"] == "j_id8"  # ViewState da resposta AJAX anterior
    assert rotas.escritas == [] and rotas.cadastro_aberto == 0
    # cache: nenhuma nova requisição
    n = len(fake.posts)
    await C.situacao_biblioteca()
    await C.politicas_emprestimo()
    assert len(fake.posts) == n


async def test_politicas_vinculo_invalido(ambiente):
    ambiente()
    res = await C.politicas_emprestimo(vinculo="docente")
    assert "não foi encontrado" in res["erro"]


async def test_sem_cadastro_na_biblioteca(ambiente):
    ops = portal_alerta("Ops! Usuário não cadastrado no sistema de bibliotecas.")
    rotas, _ = ambiente(
        **{
            C.MENU_SITUACAO: ops,
            C.MENU_RESERVAS: ops,
            C.MENU_AGENDAMENTOS: ops,
            C.MENU_VINCULOS: ops,
            C.MENU_POLITICAS: ops,
        }
    )
    msg = ["Ops! Usuário não cadastrado no sistema de bibliotecas."]
    assert (await C.situacao_biblioteca())["mensagens"] == msg
    assert (await C.minhas_reservas())["reservas"] == []
    assert (await C.meus_agendamentos())["mensagens"] == msg
    assert (await C.vinculos_biblioteca())["vinculos"] == []
    assert (await C.politicas_emprestimo())["mensagens"] == msg
    quit = await C.emitir_quitacao(confirmar=True, confirmar_encerramento_vinculo=True)
    assert quit["executado"] is False and "Quitação indisponível" in quit["erro"]
    assert rotas.escritas == [] and rotas.cadastro_aberto == 0


# ---------------------------------------------------------------- emitir_quitacao


async def test_quitacao_previa_tem_aviso_e_nao_envia(ambiente):
    rotas, _ = ambiente()
    sem = await C.emitir_quitacao()  # sem o 2º confirmador: problema e nenhum token
    assert sem["executado"] is False and sem["token_confirmacao"] is None
    assert "confirmar_encerramento_vinculo=true" in sem["problemas"][0]
    res = await C.emitir_quitacao(confirmar_encerramento_vinculo=True)
    assert next(iter(res)) == "ATENCAO" and "ENCERRA O VÍNCULO" in res["ATENCAO"]
    assert res["executado"] is False and res["problemas"] == []
    assert res["token_confirmacao"]
    assert res["previa"]["vinculo_a_quitar"] == "ALUNO DE GRADUAÇÃO"
    assert res["previa"]["sem_pendencias"] is True and res["previa"]["emprestimos_ativos"] == []
    assert "confirmar_encerramento_vinculo=true" in res["aviso"]
    assert rotas.escritas == []


async def test_quitacao_exige_os_dois_confirmadores(ambiente):
    rotas, _ = ambiente()
    res = await C.emitir_quitacao(confirmar=True)
    assert res["executado"] is False and "confirmar_encerramento_vinculo" in res["erro"]
    previa = await C.emitir_quitacao(confirmar_encerramento_vinculo=True)  # sem confirmar
    assert previa["executado"] is False and "previa" in previa
    # o token da prévia com os dois confirmadores não vale sem confirmar_encerramento_vinculo
    res = await C.emitir_quitacao(confirmar=True, token_confirmacao=previa["token_confirmacao"])
    assert res["executado"] is False and "confirmar_encerramento_vinculo" in res["erro"]
    assert rotas.escritas == []


async def test_quitacao_confirmada(ambiente):
    rotas, _ = ambiente()
    await C.situacao_biblioteca()  # popula o cache, que deve ser invalidado
    res = await confirmar(C.emitir_quitacao, confirmar_encerramento_vinculo=True)
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Código de verificação: ab12cd34ef" in res["mensagens"]
    ((tipo, dados),) = rotas.escritas
    botao = "formVerificaSituacaoUsario:cmdEmiteQuitacaoComConfirmacaoEncerramento"
    assert tipo == "quitacao" and dados[botao] == "Emitir Quitação"
    assert "biblioteca:situacao" not in app._cache


async def test_quitacao_com_emprestimo_e_ambiguidade(ambiente):
    rotas, _ = ambiente(**{C.MENU_SITUACAO: SITUACAO_EMPRESTIMO})
    res = await C.emitir_quitacao(confirmar=True, confirmar_encerramento_vinculo=True)
    assert res["executado"] is False and "empréstimos ativos" in res["erro"]
    assert res["previa"]["emprestimos_ativos"][0]["atrasado"] is True
    rotas, _ = ambiente(**{C.MENU_SITUACAO: SITUACAO_DOIS_BOTOES})
    res = await C.emitir_quitacao(confirmar=True, confirmar_encerramento_vinculo=True)
    assert res["executado"] is False and "Informe vínculo" in res["erro"]
    assert rotas.escritas == []
    res = await confirmar(
        C.emitir_quitacao, vinculo="especial", confirmar_encerramento_vinculo=True
    )
    assert res["executado"] is True
    ((_, dados),) = rotas.escritas
    assert "formVerificaSituacaoUsario:cmdEmiteQuitacaoComConfirmacaoEncerramentoj_id_1" in dados


# ---------------------------------------------------------------- cadastrar_biblioteca


async def test_cadastro_previa_nao_toca_no_item(ambiente):
    rotas, _ = ambiente(**{C.MENU_POLITICAS: politicas(cadastrado=False)})
    res = await C.cadastrar_biblioteca("123456")
    assert res["executado"] is False and res["problemas"] == []
    assert res["previa"]["senha_biblioteca"] == "******" and "123456" not in str(res)
    assert rotas.cadastro_aberto == 0 and rotas.escritas == []
    sem_senha = await C.cadastrar_biblioteca(confirmar=True)
    assert sem_senha["executado"] is False and "senha_biblioteca" in sem_senha["erro"]
    curta = await C.cadastrar_biblioteca("12a4", confirmar=True)
    assert "6 a 8 dígitos" in curta["erro"]
    assert rotas.cadastro_aberto == 0 and rotas.escritas == []


async def test_cadastro_ja_cadastrado_recusa(ambiente):
    rotas, _ = ambiente()  # políticas mostra vínculo em uso = já cadastrado
    res = await C.cadastrar_biblioteca("123456", confirmar=True)
    assert res["executado"] is False and "já está cadastrado" in res["erro"]
    assert rotas.cadastro_aberto == 0


async def test_cadastro_exige_aceitar_termo(ambiente):
    rotas, _ = ambiente(**{C.MENU_POLITICAS: politicas(cadastrado=False)})
    res = await confirmar(C.cadastrar_biblioteca, "123456")
    assert res["executado"] is False and "aceitar_termo=true" in res["erro"]
    assert "texto fictício" in res["erro"]
    assert rotas.cadastro_aberto == 1 and rotas.escritas == []


async def test_cadastro_confirmado(ambiente):
    rotas, _ = ambiente(**{C.MENU_POLITICAS: politicas(cadastrado=False)})
    res = await confirmar(
        C.cadastrar_biblioteca, "12345678", vinculo="especial", aceitar_termo=True
    )
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Vínculo usado: ALUNO ESPECIAL - 000001" in res["mensagens"]
    (_, termo), (_, cad) = rotas.escritas
    assert termo["form:checkConcordancia"] == "on" and "form:btnIniciarSolicit" in termo
    assert cad["senha1"] == cad["senha2"] == "12345678" and cad["senhaSigaa"] == "certa"
    assert cad["form:listaComponentesCurriculares"] == "D2" and cad["form:j_id_jsp_7_9"]
    assert "form:j_id_jsp_7_10" not in cad  # "Cancelar" não é enviado


async def test_cadastro_so_alterar_nao_envia(ambiente):
    rotas, _ = ambiente(
        **{C.MENU_POLITICAS: politicas(cadastrado=False), C.MENU_CADASTRO: form_cadastro("Alterar")}
    )
    res = await confirmar(C.cadastrar_biblioteca, "123456")
    assert res["executado"] is False and "já possui cadastro" in res["erro"]
    assert rotas.escritas == []


# ---------------------------------------------------------------- reservas


async def test_reserva_previa_e_confirmada(ambiente):
    rotas, _ = ambiente()
    previa = await C.solicitar_reserva("Algoritmos teoria fictícia")
    assert previa["executado"] is False and previa["problemas"] == []
    assert previa["previa"]["biblioteca"] == "Biblioteca Central Fictícia"
    assert previa["previa"]["id_titulo"] == "1001" and "aviso_disponivel" in previa["previa"]
    assert rotas.escritas == []
    ambiguo = await C.solicitar_reserva("algoritmos", confirmar=True)
    assert ambiguo["executado"] is False and "id_titulo" in ambiguo["erro"]
    res = await confirmar(C.solicitar_reserva, "algoritmos", id_titulo="1001")
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Previsão para retirada: 2027-01-20T10:00" in res["mensagens"]
    ((tipo, dados),) = rotas.escritas
    assert tipo == "reserva" and dados["formularioSolicitarReserva:solicitarReservas"]
    assert "formularioSolicitarReserva:cmdCancelar" not in dados


async def test_reserva_biblioteca_sem_reserva(ambiente):
    rotas, _ = ambiente()
    res = await C.solicitar_reserva("Algoritmos teoria fictícia", biblioteca="setorial")
    assert "não foi encontrado" in res["problemas"][0]
    assert rotas.escritas == []


async def test_cancelar_reserva(ambiente):
    rotas, _ = ambiente()
    previa = await C.cancelar_reserva("cálculo")
    assert previa["executado"] is False and previa["previa"]["reserva"]["posicao"] == 2
    erro = await C.cancelar_reserva("inexistente", confirmar=True)
    assert erro["executado"] is False and "não foi encontrada" in erro["erro"]
    assert rotas.escritas == []
    # token amarrado à reserva escolhida: o da reserva 1 não cancela a 2
    outra = await C.cancelar_reserva("1")
    res = await C.cancelar_reserva(
        "2", confirmar=True, token_confirmacao=outra["token_confirmacao"]
    )
    assert res["executado"] is False and "não corresponde" in res["erro"]
    assert rotas.escritas == []
    res = await confirmar(C.cancelar_reserva, "2")
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True
    ((_, dados),) = rotas.escritas
    assert dados["idReservaCancelamento"] == "902"


async def test_cancelar_sem_reservas(ambiente):
    rotas, _ = ambiente(**{C.MENU_RESERVAS: SEM_RESERVAS})
    res = await C.cancelar_reserva("1", confirmar=True)
    assert res["executado"] is False and res["reservas"] == []
    assert rotas.escritas == []


# ---------------------------------------------------------------- agendamento


async def test_agendamento_indisponivel(ambiente):
    rotas, _ = ambiente(**{C.MENU_AGENDAMENTOS: agendamentos(com_novo=False, linhas=False)})
    res = await C.agendar_emprestimo("Algoritmos", "Central", "20/01/2099", confirmar=True)
    assert res["executado"] is False and "Novo Agendamento" in res["erro"]
    assert rotas.escritas == []


async def test_agendamento_previa_e_validacoes(ambiente):
    rotas, _ = ambiente()
    res = await C.agendar_emprestimo("Algoritmos", "central", "20/01/2099")
    assert res["executado"] is False and res["problemas"] == []
    assert res["previa"]["biblioteca"] == "Biblioteca Central Fictícia"
    assert res["previa"]["bibliotecas_disponiveis"] == [
        "Biblioteca Central Fictícia",
        "Biblioteca Setorial Fictícia",
    ]
    ruim = await C.agendar_emprestimo("A", "x", "31/02/2020", comentarios="c" * 101)
    assert len(ruim["problemas"]) == 4
    assert rotas.escritas == [] and rotas.a4j == []


async def test_agendamento_confirmado(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        C.agendar_emprestimo,
        "Algoritmos teoria fictícia",
        "central",
        "20/01/2027",
        horario="15:00",
        comentarios="Obrigado",
    )
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True, res
    bib, data = rotas.a4j
    assert bib["formSolicitaAgendamento:comBoxBibliotecas"] == "11"
    assert bib["AJAXREQUEST"] == "_viewRoot" and "formSolicitaAgendamento:j_id_30" in bib
    assert data["formSolicitaAgendamento:j_id_40"] == "20/01/2027"
    assert data["formSolicitaAgendamento:comBoxBibliotecas"] == "11"
    assert _tipos(rotas) == ["agendamento_dados", "agendamento_avancar", "agendamento"]
    avancar = rotas.escritas[1][1]
    assert avancar["formSolicitaAgendamento:horarioSolicitacao"] == "6"
    assert avancar["formSolicitaAgendamento:txtComentarios"] == "Obrigado"


async def test_agendamento_horario_ambiguo_nao_cadastra(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(C.agendar_emprestimo, "Algoritmos", "central", "20/01/2027")
    assert res["executado"] is False and "Informe horário" in res["erro"]
    assert "agendamento" not in _tipos(rotas)


# ---------------------------------------------------------------- token de confirmação


@pytest.mark.parametrize(
    ("ferramenta", "args", "kwargs", "paginas"),
    [
        (
            C.cadastrar_biblioteca,
            ("12345678",),
            {"aceitar_termo": True},
            {C.MENU_POLITICAS: politicas(cadastrado=False)},
        ),
        (C.solicitar_reserva, ("algoritmos",), {"id_titulo": "1001"}, {}),
        (C.cancelar_reserva, ("2",), {}, {}),
        (
            C.agendar_emprestimo,
            ("Algoritmos teoria fictícia", "central", "20/01/2027"),
            {"horario": "15:00"},
            {},
        ),
        (C.emitir_quitacao, (), {"confirmar_encerramento_vinculo": True}, {}),
    ],
)
@pytest.mark.parametrize("token", [None, "", "1.ab.cd"])
async def test_escrita_sem_token_valido_nao_executa(
    ambiente, ferramenta, args, kwargs, paginas, token
):
    rotas, _ = ambiente(**paginas)
    res = await ferramenta(*args, confirmar=True, token_confirmacao=token, **kwargs)
    assert res["executado"] is False and res["erro"].startswith("NADA foi feito")
    assert res["token_confirmacao"]  # devolve a prévia com um token novo
    assert rotas.escritas == [] and rotas.cadastro_aberto == 0 and rotas.a4j == []


async def test_token_de_uso_unico(ambiente):
    rotas, _ = ambiente()
    previa = await C.cancelar_reserva("2")
    tok = previa["token_confirmacao"]
    assert (await C.cancelar_reserva("2", confirmar=True, token_confirmacao=tok))["executado"]
    de_novo = await C.cancelar_reserva("2", confirmar=True, token_confirmacao=tok)
    assert de_novo["executado"] is False and "já foi usado" in de_novo["erro"]
    assert len(rotas.escritas) == 1
