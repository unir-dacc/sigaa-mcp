"""Consultas gerais: parsers (HTML sintético com a estrutura real) e fluxos no FakeSigaa.

Todos os dados são fictícios; tags, classes e ids copiados das páginas reais (veja
docs/features/consultas_gerais.md). A estrutura curricular reaproveita as fixtures de
tests/features/test_integralizacao.py.
"""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import consultas_gerais as cg

from ..fake_sigaa import FakeSigaa, make_client
from . import test_integralizacao as tig

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
COMP_BUSCA_PATH = "/sigaa/geral/componente_curricular/busca_geral.jsf"
COMP_LISTA_PATH = "/sigaa/graduacao/componente/lista.jsf"
TURMA_PATH = "/sigaa/ensino/turma/busca_turma.jsf"
CURSO_PATH = "/sigaa/geral/curso/busca_geral.jsf"
UNIDADE_PATH = "/sigaa/geral/unidade/busca_geral.jsf"

AVISO_GLOBAL = (
    "<li>O sistema será reiniciado às 22:00 para fins de atualização de funcionalidades.</li>"
)


def _link(jid: str, texto: str) -> str:
    return tig._link(jid, texto)


PORTAL = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
{tig.CABECALHO_BETA}
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <ul>
    {_link("j_id_jsp_900_1", "Consultar Minhas Notas")}
    <li><a href="#">Consultas Gerais</a><ul>
      {_link("j_id_jsp_900_3", "Consultar Curso")}
      {_link("j_id_jsp_900_4", "Consultar Componente Curricular")}
      {_link("j_id_jsp_900_2", "Consultar Estrutura Curricular")}
      {_link("j_id_jsp_900_5", "Consultar Turma")}
      {_link("j_id_jsp_900_6", "Consultar Unidades Acadêmicas")}
    </ul></li>
  </ul>
  <input type="hidden" name="javax.faces.ViewState" value="j_id1">
</form>
</body></html>
"""

LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'


def _pagina(corpo: str, mensagens: str = "") -> str:
    painel = f'<div id="painel-mensagens">{mensagens}</div>'
    return f"<html><body>{LOGOFF}{painel}<div class='ufrn-container'>{corpo}</div></body></html>"


def _alerta(classe: str, *itens: str) -> str:
    lis = "".join(f"<li>{i}</li>" for i in itens)
    return f"""
<div class="alert alert-{classe} alert-dismissible" role="alert">
  <button type="button" class="close" data-dismiss="alert"><span aria-hidden="true">&times;
  </span><span class="sr-only">Fechar</span></button>
  <div class="icone"><span class="glyphicon"></span></div>
  <div class="conteudo"><ul>{lis}{AVISO_GLOBAL}</ul></div>
</div>"""


# --------------------------------------------------------------------------- componente

BUSCA_COMPONENTE = _pagina(f"""
<h2>Portal do Discente &gt; Consulta geral de componentes curriculares</h2>
<form id="formBusca" name="formBusca" method="post" action="{COMP_BUSCA_PATH}">
<input type="hidden" name="formBusca" value="formBusca" />
<table class="formulario"><caption>Informe os Critérios de Consulta</caption>
<tr><td><input type="checkbox" name="formBusca:checkNivel" checked="checked" /></td>
  <td>Nível:</td><td><select name="formBusca:j_id_jsp_111_1009">
  <option value="M">MÉDIO</option><option value="G" selected="selected">GRADUAÇÃO</option>
  </select></td></tr>
<tr><td><input type="checkbox" name="formBusca:checkCodigo" /></td><td>Código:</td>
  <td><input type="text" name="formBusca:j_id_jsp_111_1012" /></td></tr>
<tr><td><input type="checkbox" name="formBusca:checkNome" /></td><td>Nome da disciplina:</td>
  <td><input type="text" name="formBusca:j_id_jsp_111_1014" /></td></tr>
<tr><td><input type="checkbox" name="formBusca:checkUnidade" /></td>
  <td>Unidade responsável:</td><td><select name="formBusca:unidades">
  <option value="0">--&gt; SELECIONE &lt;--</option><option value="10">UNIDADE X</option>
  </select></td></tr>
<tr><td><input type="checkbox" name="formBusca:checkRel" /></td>
  <td>Exibir resultado da consulta em formato de relatório</td></tr>
<tr><td><input type="submit" name="formBusca:btnBuscar" value="Buscar" />
  <input type="submit" name="formBusca:btnCancelar" value="Cancelar" /></td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id2" />
</form>""")


def _linha_componente(codigo: str, nome: str, idc: str, programa: bool = True) -> str:
    prog = (
        f"""<div><td><a href="#" title="Programa Atual do Componente" onclick="if(typeof
        jsfcljs == 'function'){{jsfcljs(document.getElementById('detalharComponenteCurricular'),
        {{'detalharComponenteCurricular:j_id_jsp_222_231':'detalharComponenteCurricular:j_id_jsp_222_231',
        'idComponente':'{idc}'}},'');}}return false"><img src="/sigaa/img/report.png"
        alt="Programa Atual do Componente" /></a></td></div>"""
        if programa
        else ""
    )
    return f"""
<tr class="linhaPar"><td>{codigo}</td><td>{nome}</td><td style="text-align: right;">60 h</td>
  <td>DISCIPLINA</td><td>Presencial</td><td align="center">Sim</td>
  <td style="text-align: right;"><a id="detalharComponenteCurricular:Detalhes" href="#"
  title="Detalhar Componente Curricular" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(
  document.getElementById('detalharComponenteCurricular'),{{'detalharComponenteCurricular:Detalhes':
  'detalharComponenteCurricular:Detalhes','id':'{idc}'}},'');}}return false"><img
  src="/sigaa/img/view.gif" alt="Detalhes" /></a></td>{prog}
</tr>"""


def _lista_componentes(*linhas: str) -> str:
    return _pagina(f"""
<table class="listagem">
<caption class="listagem">Componentes Curriculares Encontrados ({len(linhas)})</caption>
<thead><tr><td>C&#243;digo</td><td>Nome</td><td>CH<br/>Total</td><td>Tipo</td>
  <td>Mod.<br/>Educa&#231;&#227;o</td><td>Ativo</td><td colspan="6"/></tr></thead>
<tbody>
<form id="detalharComponenteCurricular" name="detalharComponenteCurricular" method="post"
  action="{COMP_LISTA_PATH}">
<input type="hidden" name="detalharComponenteCurricular" value="detalharComponenteCurricular" />
{"".join(linhas)}
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form>
</tbody></table>""")


LISTA_UM = _lista_componentes(_linha_componente("TST0001", "Algoritmos Fictícios", "501"))
LISTA_TRES = _lista_componentes(
    _linha_componente("TST0001", "Algoritmos Fictícios", "501"),
    _linha_componente("TST0101", "Algoritmos Fictícios", "502"),
    _linha_componente("TST0177", "ALGORITMOS FICTÍCIOS (OPTATIVA)", "503", programa=False),
)
LISTA_VAZIA = _pagina(
    "<h2>Consulta</h2>",
    '<div class="alert alert-danger"><div class="conteudo"><ul class="erros"><li>Não foram '
    "encontrados resultados para a busca com estes parâmetros.</li></ul></div></div>",
)


def _ajuda(n: int) -> str:
    return (
        f'<img src="/shared/img/geral/ajuda.gif" border="0"><span style="position: absolute;">'
        f'<div class="popUp" id="ajuda{n}">Texto de ajuda fictício.</div></span>'
    )


# O SIGAA serve esta página sem alguns acentos ("Cdigo:", "Pr-Requisitos:"): reproduzido.
DETALHE = _pagina(f"""
<h2>Resumo do Componente Curricular</h2>
<table class="visualizacao" width="100%">
<caption>Dados Gerais do Componente Curricular</caption>
<tr><th>Tipo do Componente Curricular: </th><td>DISCIPLINA</td></tr>
<tr><th width="295px;"><b>Modalidade de Educao:</b></th><td>Presencial</tr>
<tr><th>Unidade Responsvel:</th><td>COORDENAÇÃO FICTÍCIA - CIDADE - 11.00.01</td></tr>
<tr><th width="30%">Cdigo:</th><td>TST0001</td></tr>
<tr><th>Nome:</th><td>Algoritmos Fictícios</td></tr>
<tr><th>Pr-Requisitos:</th><td>( ( <ACRONYM title='TST0000 - Introdução Fictícia'>TST0000
  </ACRONYM> ) E ( <ACRONYM title='TST0002 - Lógica Fictícia'>TST0002</ACRONYM> ) ) </td></tr>
<tr><th>Co-Requisitos:</th><td>
-
</td></tr>
<tr><th>Equivalncias:</th><td>( ( <ACRONYM title='TST0101 - Algoritmos Fictícios'>TST0101
  </ACRONYM> ) OU ( <ACRONYM title='TST0177 - ALGORITMOS FICTÍCIOS   (OPTATIVA)'>TST0177
  </ACRONYM> ) ) </td></tr>
<tr><th>Matriculvel On-Line:</th><td>Sim</td></tr>
<tr><th>Necessita de Orientador:</th><td>N&#227;o</td></tr>
<tr><th valign="top">Quantidade de Avaliaes:</th><td>3</td></tr>
<tr><th valign="top">Ementa/Descrio:</th><td>Ementa fictícia do componente.</td></tr>
<tr><td colspan="2"><table class="subFormulario" style="width:100%;">
  <caption>Cargas Hor&#225;rias</caption>
  <tr class="infoaltrem"><td colspan="5">Aula</td></tr>
  <tr class="linhaPar"><td class="box">Carga Hor&#225;ria de Aula Te&#243;rica - Presencial
    {_ajuda(1)}</td><td>40h</td></tr>
  <tr class="linhaImpar"><td class="box">Carga Hor&#225;ria de Aula Pr&#225;tica - Presencial
    {_ajuda(2)}</td><td>20h</td></tr>
  <tr class="linhaPar"><td class="box">Carga Hor&#225;ria de Aula Extensionista - Presencial
    {_ajuda(3)}</td><td>0h</td></tr>
  <tr class="linhaImpar"><td class="box"><b>Subtotal de Carga Hor&#225;ria de Aula -
    Presencial</b>{_ajuda(4)}</td><td><b>60h</b></td></tr>
  <tr class="linhaImpar"><td class="box"><b> Total de Carga Hor&#225;ria do Componente</b>
    {_ajuda(5)}</td><td><b>60h</b></td></tr>
</table></td></tr>
<tr><td colspan="2"><table class="subFormulario table table-striped" width="100%">
  <caption>Outros componentes que tm esse componente como equivalente</caption><tbody>
  <tr class="linhaPar"><td>TST0101 - Algoritmos Fictícios</td></tr>
</tbody></table></td></tr>
<tr><td colspan="2"><table class="subFormulario table table-striped" width="100%">
  <caption>Histrico de Pr-Requisitos</caption>
  <thead><tr><th>Expresso de Pr-Requisito</th><th>Status</th></tr></thead>
  <tbody><tr class="linhaPar"><td>( ( TST0000 ) )</td><td> ATIVO</td></tr></tbody>
</table></td></tr>
<tr><td colspan="2"><table id="listaCurriculosComponente" class="subFormulario" width="100%">
  <caption>Currculos</caption><thead><tr>
  <th class="colCodigo">Cdigo</th><th class="colCodigo">Ano.Perodo de Implementao</th>
  <th class="colMatriz">Matriz Curricular</th><th class="colObg">Obrigatria</th>
  <th class="colPeriodo">Perodo</th><th class="colAtivo">Ativo</th></tr></thead>
  <tbody>
  <tr class="linhaPar"><td class="colCodigo">90001</td><td class="colCodigo">2020.1</td>
    <td class="colMatriz">CURSO FICTÍCIO - CIDADE - BACHARELADO - Presencial - MT</td>
    <td class="colObg">Sim</td><td class="colPeriodo">2</td><td class="colAtivo">Sim</td></tr>
  <tr class="linhaImpar"><td class="colCodigo">90002</td><td class="colCodigo">2010.1</td>
    <td class="colMatriz">CURSO FICTÍCIO - CIDADE - LICENCIATURA - Presencial - N</td>
    <td class="colObg">No</td><td class="colPeriodo">0</td><td class="colAtivo">No</td></tr>
  </tbody></table></td></tr>
</table>""")

PROGRAMA = _pagina("""
<table class="visualizacao"><tr><th>Componente Curricular:</th>
  <td>TST0001 - Algoritmos Fictícios</td></tr>
  <tr><th>Ementa:</th><td>ementa não cadastrada</td></tr></table>
<table class="programaRelatorio" width="100%;">
  <tr><td><b>Ano-Período:</b> 2024.1</td></tr>
  <tr><th>Objetivos:</th></tr><tr><td class="itemPrograma">Objetivo fictício.</td></tr>
  <tr><th>Conteúdo:</th></tr><tr><td class="itemPrograma">Conteúdo fictício.</td></tr>
</table>
<table class="rich-table" id="listaIndicacoesBasicas"><thead><tr>
  <th class="rich-table-subheadercell">Tipo de material</th>
  <th class="rich-table-subheadercell">Descrição</th></tr></thead>
  <tbody><tr class="rich-table-row"><td class="rich-table-cell">Livro</td>
  <td class="rich-table-cell">AUTOR, A. Livro Fictício. Editora, 2000.</td></tr></tbody>
</table>""")


# --------------------------------------------------------------------------- turmas


def _form_turma(ano: str = "2030", periodo: str = "2") -> str:
    return f"""
<form id="form" name="form" method="post" action="{TURMA_PATH}">
<input type="hidden" name="form" value="form" />
<table class="formulario"><caption>Informe os critérios de busca das turmas</caption>
<tr><td><input type="checkbox" name="form:checkNivel" checked="checked" /></td><td>Nível:</td>
  <td><select name="form:selectNivelTurma"><option value="0">-- SELECIONE --</option>
  <option value="G" selected="selected">GRADUAÇÃO</option></select></td></tr>
<tr><td><input type="checkbox" name="form:checkAnoPeriodo" checked="checked" /></td>
  <td>Ano -Período :</td><td><input type="text" name="form:inputAno" value="{ano}" />.
  <input type="text" name="form:inputPeriodo" value="{periodo}" /></td></tr>
<tr><td><input type="checkbox" name="form:checkCodigo" /></td><td>Código do componente:</td>
  <td><input type="text" name="form:inputCodDisciplina" value="" /></td></tr>
<tr><td><input type="checkbox" name="form:checkLocal" /></td><td>Local:</td>
  <td><input type="text" name="form:inputLocal" /></td></tr>
<tr><td><input type="checkbox" name="form:checkHorario" /></td><td>Horário:</td>
  <td><input type="text" name="form:inputHorario" /></td></tr>
<tr><td><input type="checkbox" name="form:checkDisciplina" /></td><td>Nome do componente:</td>
  <td><input type="text" name="form:inputNomeDisciplina" value="" /></td></tr>
<tr><td><input type="checkbox" name="form:checkDocente" /></td><td>Nome do docente :</td>
  <td><input type="text" name="form:inputNomeDocente" value="" /></td></tr>
<tr><td><input type="checkbox" name="form:checkCurso" /></td><td>Ofertadas ao curso:</td>
  <td><select name="form:selectCurso"><option value="0">-- SELECIONE --</option>
  <option value="701">CURSO FICTÍCIO/DXX - CIDADE - BACHARELADO</option>
  <option value="702">CURSO FICTÍCIO/DXX - CIDADE - LICENCIATURA</option>
  <option value="703">OUTRO CURSO/DYY - CIDADE - BACHARELADO</option></select></td></tr>
<tr><td><input type="checkbox" name="form:checkSituacao" /></td><td>Situação :</td>
  <td><select name="form:selectSituacaoTurma"><option value="0">-- SELECIONE --</option>
  <option value="2">A DEFINIR DOCENTE</option><option value="1" selected="selected">ABERTA
  </option><option value="3">CONSOLIDADA</option></select></td></tr>
<tr><td><input type="checkbox" name="form:checkTipo" /></td><td>Tipo :</td>
  <td><select name="form:selectTipoTurma"><option value="0">TODAS</option>
  <option value="1">REGULAR</option><option value="2">F&#201;RIAS</option></select></td></tr>
<tr><td><input type="checkbox" name="form:checkRel" /></td><td>Relatório</td></tr>
<tr><td><input type="checkbox" name="form:checkOrdenacao" /></td><td>Ordenar por :</td>
  <td><select name="form:selectOpcaoOrdenacao"><option value="1">Componente</option>
  </select></td></tr>
<input type="hidden" name="turmasEAD" value="false" />
<tr><td><input type="submit" name="form:buttonBuscar" value="Buscar" />
  <input type="submit" name="form:buttonCancelar" value="Cancelar" /></td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4" />
"""


BUSCA_TURMA = _pagina(
    "<h2>Portal do Discente &gt; Consulta geral de turmas</h2>" + _form_turma() + "</form>"
)


def _turma(idt: str, periodo: str, docentes: str, horario: str, matcap: str) -> str:
    return f"""
<tr class="linhaPar"><td style="text-align: center;">{periodo}</td>
  <td align="center"><a href="javascript:void(0);" onclick="PainelTurma.show({idt})"
  title="Ver detalhes dessa turma">Turma 01</a></td>
  <td id="colDocente">{docentes}</td><td>REGULAR</td><td>Presencial</td><td>ABERTA</td>
  <td id="colHorario">{horario}</td><td>Sala Fictícia 1</td>
  <td style="text-align: right;"> {matcap}</td>
  <td><img src="/sigaa/img/biblioteca/emprestimos_ativos.png" onclick="exibirOpcoes({idt});"
  title="Visualizar Menu"/></td></tr>
<tr class="linhaPar no-hover" style="display: none" id="trOpcoes{idt}"><td colspan="10">
  <ul class="listaOpcoes"><li><a href="#" onclick="window.open('/x')">Processamento da
  Matr&#237;cula</a></li></ul></td></tr>"""


def _resultado_turmas(*grupos: tuple[str, list[str]]) -> str:
    corpo = "".join(
        f"""<tr class="destaque no-hover"><td colspan="17">{comp}
        <small>(GRADUA&#199;&#195;O)</small></td></tr>{"".join(turmas)}"""
        for comp, turmas in grupos
    )
    n = sum(len(t) for _, t in grupos)
    return _pagina(
        "<h2>Portal do Discente &gt; Consulta geral de turmas</h2>"
        + _form_turma()
        + f"""
<table class="listagem table-striped" id="lista-turmas"><caption>Turmas Encontradas ({n})
</caption><thead><tr><th>Ano Per&iacute;odo</th><th></th><th id="colDocente">Docente(s)</th>
<th>Tipo</th><th>Modalidade</th><th>Situa&#231;&#227;o</th><th id="colHorario">Hor&#225;rio</th>
<th>Local</th><th><abbr title="Nº de Matrículas/Capacidade">Mat./Cap.</abbr></th><th></th>
</tr></thead><tbody>{corpo}</tbody></table></form>"""
    )


TURMAS = _resultado_turmas(
    (
        "TST0001 - Algoritmos Fictícios",
        [
            _turma(
                "8001",
                "2030.2",
                "DOCENTE FICTÍCIO UM (60h)",
                "24M12 (01/08/2030 - 15/12/2030)\n",
                "30/40 alunos",
            ),
        ],
    ),
    (
        "TST00090 - Optativa Fictícia",
        [
            _turma(
                "8002",
                "2030.2",
                "DOCENTE FICTÍCIO DOIS (40h)<br/>DOCENTE FICTÍCIO TRÊS (40h)",
                "35T34",
                "45/40 alunos",
            )
        ],
    ),
)
TURMAS_VAZIO = _pagina(
    "<h2>Portal do Discente &gt; Consulta geral de turmas</h2>" + _form_turma() + "</form>",
    _alerta("warning", "Nenhuma turma encontrada de acordo com os crit&#233;rios de busca."),
)

# --------------------------------------------------------------------------- cursos/unidades

BUSCA_CURSO = _pagina(f"""
<form id="busca" name="busca" method="post" action="{CURSO_PATH}">
<input type="hidden" name="busca" value="busca" />
<table class="formulario"><caption>Informe os critérios de consulta</caption>
<tr><td></td><td>Nível:</td><td><select name="busca:niveis"><option value="G"
  selected="selected">GRADUAÇÃO</option></select></td></tr>
<tr><td><input type="radio" name="paramBusca" value="nome" /></td><td>Nome do curso:</td>
  <td><input type="text" name="busca:param1" /></td></tr>
<tr><td><input type="radio" name="paramBusca" value="todos" checked="checked" /></td>
  <td>Todos</td></tr>
<tr><td><input type="submit" name="busca:j_id_jsp_333_837" value="Buscar" />
  <input type="submit" name="busca:j_id_jsp_333_838" value="Cancelar" /></td></tr>
</table><input type="hidden" name="javax.faces.ViewState" value="j_id5" /></form>""")

CURSOS = _pagina("""
<table class="listagem table-striped"><caption class="listagem">Lista de cursos encontrados
</caption><thead><tr><th>Curso</th><th>N&#237;vel</th><th>Coordenador</th><th></th></tr></thead>
<tr class="linhaPar"><td>CURSO FICT&#205;CIO/DXX</td><td>GRADUA&#199;&#195;O</td>
  <td> COORDENADOR FICTÍCIO <br /></td><td></td></tr>
<tr class="linhaImpar"><td>OUTRO CURSO/DYY</td><td>GRADUA&#199;&#195;O</td><td> </td><td></td>
</tr></table>""")

BUSCA_UNIDADE = _pagina(f"""
<form id="formBuscaUnidade" name="formBuscaUnidade" method="post" action="{UNIDADE_PATH}">
<input type="hidden" name="formBuscaUnidade" value="formBuscaUnidade" />
<table class="formulario"><caption>Buscar Unidade Acadêmica</caption>
<tr><td><input type="radio" name="paramBusca" value="nome" /></td><td>Nome:</td>
  <td><input type="text" name="paramNome" value="" /></td></tr>
<tr><td><input type="radio" name="paramBusca" value="tipo" /></td><td>Tipo:</td>
  <td><select name="tipo"><option value="0">--SELECIONE--</option>
  <option value="1">Departamento</option><option value="6">Coordenação de Curso</option>
  <option value="8">Coordenação de Curso (Lato Sensu)</option></select></td></tr>
<tr><td><input type="checkbox" name="checkAtivo" checked="checked" /></td><td>Ativa:</td>
  <td><input type="radio" name="j_id_jsp_444_981" value="true" checked="checked" />Sim
  <input type="radio" name="j_id_jsp_444_981" value="false" />Não</td></tr>
<tr><td><input type="checkbox" name="paramRelatorio" value="gerar" /></td>
  <td>Formato Relatório</td></tr>
<tr><td><input type="submit" name="btnBuscar" value="Buscar" />
  <input type="submit" name="btnCancelar" value="Cancelar" /></td></tr>
</table><input type="hidden" name="javax.faces.ViewState" value="j_id6" /></form>""")

UNIDADES = _pagina("""
<table class="listagem"><caption>Lista de Unidades Acadêmicas (2)</caption>
<thead><tr><td>C&#243;digo</td><td>Unidade</td><td>Sigla</td><td>Tipo</td><td>Ativa</td>
<td></td></tr></thead>
<tr class="linhaPar"><td>11000001</td><td>DEPARTAMENTO FICTÍCIO</td><td>DFIC</td>
  <td>Departamento</td><td>SIM</td><td></td></tr>
<tr class="linhaImpar"><td>11000002</td><td>COORDENAÇÃO FICTÍCIA</td><td></td>
  <td>Coordenação de Curso</td><td>NÃO</td><td></td></tr>
</table>""")


# --------------------------------------------------------------------------- FakeSigaa


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(
    lista_componentes: str = LISTA_UM,
    turmas: str = TURMAS,
    por_codigo: dict[str, str] | None = None,
):
    ig_rota = tig._rotas()[0]

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL)
        if req.method == "POST" and path == PORTAL_PATH:
            for jid, pagina in (
                ("900_3", BUSCA_CURSO),
                ("900_4", BUSCA_COMPONENTE),
                ("900_5", BUSCA_TURMA),
                ("900_6", BUSCA_UNIDADE),
            ):
                if f"form:j_id_jsp_{jid}" in dados:
                    return _html(pagina)
        if req.method == "POST" and path == COMP_BUSCA_PATH and "formBusca:btnBuscar" in dados:
            return _html(lista_componentes)
        if req.method == "POST" and path == COMP_LISTA_PATH:
            if "detalharComponenteCurricular:Detalhes" in dados:
                return _html(DETALHE)
            if "idComponente" in dados:
                return _html(PROGRAMA)
        if req.method == "POST" and path == TURMA_PATH and "form:buttonBuscar" in dados:
            if por_codigo is not None:
                return _html(por_codigo.get(dados.get("form:inputCodDisciplina", ""), TURMAS_VAZIO))
            return _html(turmas)
        if req.method == "POST" and path == CURSO_PATH:
            return _html(CURSOS)
        if req.method == "POST" and path == UNIDADE_PATH and "btnBuscar" in dados:
            return _html(UNIDADES)
        return ig_rota(req, dados)

    return [rota]


def _posts(fake: FakeSigaa, path: str) -> list[dict]:
    return [d for p, d in fake.posts if p == path]


# --------------------------------------------------------------------------- unitários


def test_mensagens_inclui_lista_sem_classe_do_alerta_e_ignora_aviso_global():
    assert cg.mensagens(TURMAS_VAZIO) == [
        "Nenhuma turma encontrada de acordo com os critérios de busca."
    ]
    assert cg.mensagens(LISTA_VAZIA) == [
        "Não foram encontrados resultados para a busca com estes parâmetros."
    ]


def test_parse_lista_componentes():
    comps, linhas = cg.parse_lista_componentes(LISTA_TRES)
    assert [c.codigo for c in comps] == ["TST0001", "TST0101", "TST0177"]
    assert comps[0].ch_total == "60 h" and comps[0].ativo is True
    assert comps[0].modalidade == "Presencial" and comps[0].tipo == "DISCIPLINA"
    assert set(linhas) == {"TST0001", "TST0101", "TST0177"}
    assert cg.parse_lista_componentes(LISTA_VAZIA) == ([], {})


def test_escolher_componente():
    comps, _ = cg.parse_lista_componentes(LISTA_TRES)
    assert cg.escolher_componente("tst0101", comps).codigo == "TST0101"
    assert cg.escolher_componente("TST9999", comps) is None
    # dois com o mesmo nome: ambíguo
    assert cg.escolher_componente("algoritmos ficticios", comps) is None
    um, _ = cg.parse_lista_componentes(LISTA_UM)
    assert cg.escolher_componente("algoritmos", um).codigo == "TST0001"


def test_parse_detalhe_componente():
    d = cg.parse_detalhe_componente(DETALHE)
    assert (d.codigo, d.nome, d.tipo, d.modalidade) == (
        "TST0001",
        "Algoritmos Fictícios",
        "DISCIPLINA",
        "Presencial",
    )
    assert d.unidade.startswith("COORDENAÇÃO FICTÍCIA")
    assert d.ch_total == 60
    assert d.cargas_horarias == {
        "Carga Horária de Aula Teórica - Presencial": 40,
        "Carga Horária de Aula Prática - Presencial": 20,
    }
    assert d.ementa == "Ementa fictícia do componente."
    assert d.quantidade_avaliacoes == 3
    assert d.pre_requisitos.expressao == "( ( TST0000 ) E ( TST0002 ) )"
    assert [(c.codigo, c.nome) for c in d.pre_requisitos.componentes] == [
        ("TST0000", "Introdução Fictícia"),
        ("TST0002", "Lógica Fictícia"),
    ]
    assert d.co_requisitos is None
    assert [c.codigo for c in d.equivalencias.componentes] == ["TST0101", "TST0177"]
    assert d.equivalencias.componentes[1].nome == "ALGORITMOS FICTÍCIOS (OPTATIVA)"
    assert [c.codigo for c in d.equivalente_de] == ["TST0101"]
    assert [(c.codigo, c.obrigatoria, c.periodo_sugerido, c.ativo) for c in d.curriculos] == [
        ("90001", True, 2, True),
        ("90002", False, 0, False),
    ]
    # rótulo sem acento no SIGAA é restaurado; os demais ficam como vieram
    assert d.outros == {"Matriculável On-Line": "Sim", "Necessita de Orientador": "Não"}


def test_parse_detalhe_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecidos"):
        cg.parse_detalhe_componente(_pagina("<p>outra coisa</p>"))


def test_programa_reaproveita_parser_do_plano_de_curso():
    p = cg._programa(PROGRAMA)
    assert p["ano_periodo"] == "2024.1"
    assert p["objetivos"] == "Objetivo fictício." and p["conteudo"] == "Conteúdo fictício."
    assert p["referencias_basicas"][0]["descricao"].startswith("AUTOR, A.")


def test_parse_turmas():
    t = cg.parse_turmas(TURMAS)
    assert len(t) == 2
    a, b = t
    assert (a.componente_codigo, a.componente_nome, a.nivel) == (
        "TST0001",
        "Algoritmos Fictícios",
        "GRADUAÇÃO",
    )
    assert (a.periodo, a.turma, a.tipo, a.modalidade, a.situacao) == (
        "2030.2",
        "Turma 01",
        "REGULAR",
        "Presencial",
        "ABERTA",
    )
    assert a.docentes == ["DOCENTE FICTÍCIO UM (60h)"]
    assert (a.horario, a.datas, a.local) == ("24M12", "01/08/2030 - 15/12/2030", "Sala Fictícia 1")
    assert (a.matriculados, a.capacidade, a.vagas) == (30, 40, 10)
    assert b.componente_codigo == "TST00090" and len(b.docentes) == 2
    assert b.horario == "35T34" and b.datas is None
    assert b.vagas == 0  # lotada (45/40) nunca dá vaga negativa
    assert cg.parse_turmas(TURMAS_VAZIO) == []


def test_parse_cursos_e_unidades():
    c = cg.parse_cursos(CURSOS)
    assert [(x.nome, x.nivel, x.coordenador) for x in c] == [
        ("CURSO FICTÍCIO/DXX", "GRADUAÇÃO", "COORDENADOR FICTÍCIO"),
        ("OUTRO CURSO/DYY", "GRADUAÇÃO", None),
    ]
    u = cg.parse_unidades(UNIDADES)
    assert [(x.codigo, x.sigla, x.tipo, x.ativa) for x in u] == [
        ("11000001", "DFIC", "Departamento", True),
        ("11000002", None, "Coordenação de Curso", False),
    ]


def test_organizar_estrutura_por_periodo():
    est = tig.ig.parse_estrutura_curricular(tig._relatorio("50001"))
    o = cg.organizar_estrutura(est)
    assert [(p["periodo"], p["ch_total"]) for p in o["periodos"]] == [(1, 160), (8, 140)]
    assert [c["codigo"] for c in o["periodos"][0]["componentes"]] == ["TST00001", "TST00002"]
    assert [c["codigo"] for c in o["optativos"]] == ["TST00090"]
    assert o["totais"] == {
        "obrigatorios": 4,
        "ch_obrigatorios": 300,
        "optativos": 1,
        "complementares": 0,
    }
    assert o["curriculo"]["ch_optativa_minima"] == 320
    assert "integralizacao_do_estudante" not in o


def test_situacao_nas_notas():
    notas = [
        tig._periodo("2030.1", ("TST1", "--"), ("TST2", "REPROVADO")),
        tig._periodo("2029.2", ("TST2", "REPROVADO"), ("TST3", "APROVADO")),
    ]
    assert cg.situacao_nas_notas("TST1", notas) == "em_andamento"
    assert cg.situacao_nas_notas("tst2", notas) == "sem_aprovacao"
    assert cg.situacao_nas_notas("TST3", notas) == "aprovado"
    assert cg.situacao_nas_notas("TST4", notas) == "nao_cursado"


def _resp(html: str) -> httpx.Response:
    return httpx.Response(200, html=html, request=httpx.Request("POST", f"https://x{TURMA_PATH}"))


def test_montar_busca_turmas_filtros():
    sub, per = cg.montar_busca_turmas(
        _resp(BUSCA_TURMA),
        componente="tst0001",
        periodo="2029/1",
        docente=" fulano ",
        curso="fictício/dxx - cidade - bach",
        situacao="aberta",
        tipo="ferias",
    )
    d = sub.data
    assert per == "2029.1" and sub.url.endswith(TURMA_PATH)
    assert (d["form:inputAno"], d["form:inputPeriodo"]) == ("2029", "1")
    assert d["form:checkCodigo"] == "on" and d["form:inputCodDisciplina"] == "TST0001"
    assert d["form:checkDocente"] == "on" and d["form:inputNomeDocente"] == "fulano"
    assert d["form:selectCurso"] == "701" and d["form:selectSituacaoTurma"] == "1"
    assert d["form:selectTipoTurma"] == "2"
    assert d["form:checkNivel"] == "on" and d["form:buttonBuscar"] == "Buscar"
    assert "form:buttonCancelar" not in d and "form:checkRel" not in d
    assert "form:checkDisciplina" not in d


def test_montar_busca_turmas_nome_periodo_padrao_e_erros():
    sub, per = cg.montar_busca_turmas(_resp(BUSCA_TURMA), componente="algoritmos")
    assert per == "2030.2"
    assert sub.data["form:inputNomeDisciplina"] == "algoritmos"
    assert "form:checkCodigo" not in sub.data
    with pytest.raises(SigaaError, match="vários cursos"):
        cg.montar_busca_turmas(_resp(BUSCA_TURMA), curso="fictício")
    with pytest.raises(SigaaError, match="não encontrado"):
        cg.montar_busca_turmas(_resp(BUSCA_TURMA), curso="inexistente")
    with pytest.raises(SigaaError, match="Período inválido"):
        cg.montar_busca_turmas(_resp(BUSCA_TURMA), componente="X", periodo="ontem")


# --------------------------------------------------------------------------- integração


async def test_buscar_componente_por_codigo_com_programa():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await cg.buscar_componente(c, "tst0001")
    assert r["encontrados"] == 1
    assert r["componente"]["codigo"] == "TST0001" and r["componente"]["ch_total"] == 60
    assert r["componente"]["pre_requisitos"]["componentes"][0]["codigo"] == "TST0000"
    assert r["programa"]["objetivos"] == "Objetivo fictício."
    busca = _posts(fake, COMP_BUSCA_PATH)[0]
    assert busca["formBusca:checkCodigo"] == "on"
    assert busca["formBusca:j_id_jsp_111_1012"] == "TST0001"
    assert busca["formBusca:checkNivel"] == "on"
    assert busca["formBusca:j_id_jsp_111_1009"] == "G"
    assert "formBusca:checkNome" not in busca and "formBusca:btnCancelar" not in busca
    detalhe, programa = _posts(fake, COMP_LISTA_PATH)
    assert detalhe["id"] == "501" and programa["idComponente"] == "501"
    assert detalhe["javax.faces.ViewState"] == "j_id3"
    json.dumps(r)
    await c.aclose()


async def test_buscar_componente_por_nome_ambiguo_devolve_lista():
    fake = FakeSigaa(rotas=_rotas(lista_componentes=LISTA_TRES))
    c = make_client(fake)
    r = await cg.buscar_componente(c, "Algoritmos Fictícios")
    assert r["encontrados"] == 3 and "aviso" in r
    assert [x["codigo"] for x in r["componentes"]] == ["TST0001", "TST0101", "TST0177"]
    assert _posts(fake, COMP_LISTA_PATH) == []  # nada de detalhe
    busca = _posts(fake, COMP_BUSCA_PATH)[0]
    assert busca["formBusca:checkNome"] == "on"
    assert busca["formBusca:j_id_jsp_111_1014"] == "Algoritmos Fictícios"
    await c.aclose()


async def test_buscar_componente_sem_programa_e_vazio():
    fake = FakeSigaa(rotas=_rotas(lista_componentes=LISTA_TRES))
    c = make_client(fake)
    r = await cg.buscar_componente(c, "TST0177")
    assert r["programa"] is None and "aviso_programa" in r
    assert len(_posts(fake, COMP_LISTA_PATH)) == 1
    assert "TST0001 - Algoritmos Fictícios" in r["outros_encontrados"]
    r2 = await cg.buscar_componente(c, "TST0001", incluir_programa=False)
    assert r2["programa"] is None and "aviso_programa" not in r2
    await c.aclose()
    c = make_client(FakeSigaa(rotas=_rotas(lista_componentes=LISTA_VAZIA)))
    r = await cg.buscar_componente(c, "ZZZ0000")
    assert r == {
        "encontrados": 0,
        "componentes": [],
        "mensagens": ["Não foram encontrados resultados para a busca com estes parâmetros."],
    }
    with pytest.raises(SigaaError, match="Informe o código"):
        await cg.buscar_componente(c, "  ")
    await c.aclose()


async def test_buscar_turmas():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await cg.buscar_turmas(c, componente="TST0001", periodo="2030.2")
    assert r["periodo"] == "2030.2" and r["total"] == 2
    assert r["turmas"][0]["vagas"] == 10
    assert r["filtros"] == {"componente": "TST0001", "periodo": "2030.2"}
    busca = _posts(fake, TURMA_PATH)[0]
    assert busca["form:inputCodDisciplina"] == "TST0001"
    with pytest.raises(SigaaError, match="ao menos um filtro"):
        await cg.buscar_turmas(c, periodo="2030.2", situacao="ABERTA")
    await c.aclose()
    c = make_client(FakeSigaa(rotas=_rotas(turmas=TURMAS_VAZIO)))
    r = await cg.buscar_turmas(c, docente="ninguém")
    assert r["total"] == 0 and r["turmas"] == []
    assert r["mensagens"] == ["Nenhuma turma encontrada de acordo com os critérios de busca."]
    await c.aclose()


async def test_buscar_cursos_e_unidades():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await cg.buscar_cursos(c, "fictício")
    assert r["total"] == 2
    busca = _posts(fake, CURSO_PATH)[0]
    assert busca["paramBusca"] == "nome" and busca["busca:param1"] == "fictício"
    assert busca["busca:j_id_jsp_333_837"] == "Buscar" and "busca:j_id_jsp_333_838" not in busca
    await cg.buscar_cursos(c)
    assert _posts(fake, CURSO_PATH)[1]["paramBusca"] == "todos"

    u = await cg.buscar_unidades(c, "fictício")
    assert u["total"] == 2 and u["unidades"][0]["sigla"] == "DFIC"
    busca = _posts(fake, UNIDADE_PATH)[0]
    assert busca["paramBusca"] == "nome" and busca["paramNome"] == "fictício"
    assert busca["checkAtivo"] == "on" and busca["j_id_jsp_444_981"] == "true"
    assert "paramRelatorio" not in busca and busca["btnBuscar"] == "Buscar"
    await cg.buscar_unidades(c, tipo="departamento", somente_ativas=False)
    busca = _posts(fake, UNIDADE_PATH)[1]
    assert busca["paramBusca"] == "tipo" and busca["tipo"] == "1"
    assert "checkAtivo" not in busca
    with pytest.raises(SigaaError, match="vários tipos"):
        await cg.buscar_unidades(c, tipo="coordenação")
    await c.aclose()


async def test_buscar_optativas_cruza_com_notas_e_oferta():
    por_codigo = {"TST00090": TURMAS}
    fake = FakeSigaa(rotas=_rotas(por_codigo=por_codigo))
    c = make_client(fake)
    r = await cg.buscar_optativas(c)
    # TST00090 aprovada nas notas fictícias de test_integralizacao
    assert [x["codigo"] for x in r["aprovadas"]] == ["TST00090"]
    assert r["disponiveis"] == [] and r["ch_aprovada_nas_optativas_listadas"] == 80
    assert r["ch_optativa_pendente"] == 60 and r["curriculo"]["ch_optativa_minima"] == 320
    assert "oferta" not in r
    assert _posts(fake, TURMA_PATH) == []
    await c.aclose()

    notas = tig._notas(("2030.1", [("TST00008", "--")]))
    rotas = _rotas(por_codigo=por_codigo)
    ig_rota = tig._rotas(notas=notas)[0]

    def rota(req, dados):  # mesmas rotas, mas sem a optativa aprovada nas notas
        if req.method == "POST" and "form:j_id_jsp_900_1" in dados:
            return ig_rota(req, dados)
        return rotas[0](req, dados)

    fake = FakeSigaa(rotas=[rota])
    c = make_client(fake)
    r = await cg.buscar_optativas(c, verificar_oferta=True, periodo="2030.2")
    (opt,) = r["disponiveis"]
    assert opt["situacao"] == "nao_cursado"
    assert [t["docentes"] for t in opt["turmas_ofertadas"]] == [
        ["DOCENTE FICTÍCIO DOIS (40h)", "DOCENTE FICTÍCIO TRÊS (40h)"]
    ]
    assert r["oferta"]["componentes_com_turma"] == 1
    assert r["oferta"]["periodo"] == "2030.2"
    (busca,) = _posts(fake, TURMA_PATH)
    assert busca["form:inputCodDisciplina"] == "TST00090"
    assert (busca["form:inputAno"], busca["form:inputPeriodo"]) == ("2030", "2")
    await c.aclose()


async def test_turmas_por_codigo_reaproveita_formulario_do_resultado(monkeypatch):
    fake = FakeSigaa(rotas=_rotas(por_codigo={"TST0001": TURMAS}))
    c = make_client(fake)
    async with c.navegar() as nav:
        per, r = await cg.turmas_por_codigo(nav, ["TST0001", "TST0090", "TST9999"], None)
    assert per == "2030.2"
    assert [len(r[k]) for k in ("TST0001", "TST0090", "TST9999")] == [1, 0, 0]
    # 1 clique no menu + 1 POST por código (sem voltar ao portal)
    assert len(_posts(fake, TURMA_PATH)) == 3
    assert len([d for p, d in fake.posts if p == PORTAL_PATH]) == 1
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=_rotas())
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("consultas:")
    yield fake
    app.invalidar_cache("consultas:")


async def test_ferramentas(cliente_falso):
    r = await cg.consultar_componente("TST0001")
    assert r["componente"]["nome"] == "Algoritmos Fictícios"
    n = len(cliente_falso.posts)
    await cg.consultar_componente("tst0001")  # cache (chave normalizada)
    assert len(cliente_falso.posts) == n
    e = await cg.estrutura_curricular()
    assert e["curriculo"]["codigo"] == "50001" and len(e["periodos"]) == 2
    assert e["integralizacao_do_estudante"]["ch_optativa_pendente"] == 60
    o = await cg.optativas_disponiveis()
    assert o["total"] == 1
    t = await cg.consultar_turmas_ofertadas(componente="TST0001")
    assert t["total"] == 2
    assert (await cg.consultar_curso())["total"] == 2
    assert (await cg.unidades_academicas(nome="x"))["total"] == 2
    for x in (r, e, o, t):
        json.dumps(x)


async def test_ferramentas_erro_legivel(cliente_falso):
    r = await cg.consultar_turmas_ofertadas()
    assert set(r) == {"erro"} and "filtro" in r["erro"]
    r = await cg.consultar_turmas_ofertadas(componente="X", periodo="abc")
    assert set(r) == {"erro"} and "Período inválido" in r["erro"]
