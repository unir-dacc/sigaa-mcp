"""Biblioteca: parsers (HTML sintético com a estrutura real) e fluxo contra o FakeSigaa.

Todos os dados abaixo são fictícios. A tabela de empréstimos ativos/renováveis não pôde ser
vista no SIGAA real (conta sem empréstimos): as fixtures ATIVOS/RENOVAR seguem o padrão das
outras páginas da circulação (``table.listagem`` com ``thead``) e o parser lê os
cabeçalhos dinamicamente. Veja ``docs/features/biblioteca.md``.
"""

from datetime import datetime

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import biblioteca as B

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
ACERVO_PATH = (
    "/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/buscaInternaAcervo.jsf"
)
AGORA = datetime(2026, 12, 15, 12, 0, tzinfo=B.FUSO_SIGAA)

# ----------------------------------------------------------------------------- fixtures


def _menu(chave: str, texto: str) -> str:
    return (
        f"""<li><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs("""
        f"""document.getElementById('form'),{{'form:{chave}':'form:{chave}'}},'');}}"""
        f"""return false">{texto}</a></li>"""
    )


PORTAL = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"><div class="alert alert-warning">× Fechar O sistema será
  reiniciado às 22:00.</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />
<ul>
 <li>Biblioteca<ul>
  {_menu("j_id_jsp_1_10", "Cadastrar para Utilizar os Serviços da Biblioteca")}
  {_menu("j_id_jsp_1_11", "Pesquisar Material no Acervo")}
  <li>Empréstimos<ul>
   {_menu("j_id_jsp_1_12", "Visualizar Empréstimos Ativos")}
   {_menu("j_id_jsp_1_13", "Renovar Meus Empréstimos")}
   {_menu("j_id_jsp_1_14", "Meu Histórico de Empréstimos")}
  </ul></li>
  {_menu("j_id_jsp_1_15", "Verificar minha Situação / Emitir Documento de Quitação")}
 </ul></li>
</ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" />
</form></body></html>
"""

PORTAL_OPS = PORTAL.replace(
    '<div class="alert alert-warning">',
    '<div class="alert alert-danger">× Fechar Ops! Usuário não cadastrado no sistema de '
    'bibliotecas.</div><div class="alert alert-warning">',
)

ATIVOS = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formulario" name="formulario" method="post"
      action="/sigaa/biblioteca/circulacao/visualizaMeusEmprestimos.jsf">
<input type="hidden" name="formulario" value="formulario" />
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Visualizar Meus
  Empr&#233;stimos em Aberto</h2>
<table class="listagem">
 <caption>Empr&#233;stimos em aberto (2)</caption>
 <thead><tr>
  <th>Material</th><th>Biblioteca</th><th>Data do Empr&#233;stimo</th>
  <th>Prazo para Devolu&#231;&#227;o</th><th>Renova&#231;&#245;es</th><th>Obs.</th>
 </tr></thead>
 <tbody>
  <tr class="linhaPar">
   <td>1111111 - Silva, Ana Exemplo Introdu&#231;&#227;o &#224; computa&#231;&#227;o</td>
   <td>Biblioteca Central Fict&#237;cia</td>
   <td>01/12/2026 10:00</td><td>31/12/2099 23:59</td><td>1/3</td><td>Livro</td>
  </tr>
  <tr class="linhaImpar">
   <td>2222222 - Souza, Beto Estruturas de dados de mentira</td>
   <td>Biblioteca Central Fict&#237;cia</td>
   <td>01/01/2020 09:00</td><td><span style="color:red">10/01/2020 23:59</span></td>
   <td>0/3</td><td></td>
  </tr>
 </tbody>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""

ATIVOS_VAZIO = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formulario" name="formulario" method="post"
      action="/sigaa/biblioteca/circulacao/visualizaMeusEmprestimos.jsf">
<input type="hidden" name="formulario" value="formulario" />
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Visualizar Meus
  Empr&#233;stimos em Aberto</h2>
<div style="margin-top: 30px; color: red; text-align: center; font-weight: bold;">
  Usu&#225;rio n&#227;o possui empr&#233;stimos ativos</div>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""


def _linha_renovar(i: int, material: str, prazo: str, renov: str, marcavel: bool) -> str:
    cb = (
        f'<input type="checkbox" name="formularioRenovamaMeusEmprestimos:tabela:{i}:'
        f'selecionado" id="formularioRenovamaMeusEmprestimos:tabela:{i}:selecionado" />'
        if marcavel
        else ""
    )
    return f"""
  <tr class="{"linhaPar" if i % 2 == 0 else "linhaImpar"}">
   <td>{cb}</td><td>{material}</td><td>01/12/2026 10:00</td><td>{prazo}</td>
   <td>{renov}</td><td>{"" if marcavel else "Material reservado"}</td>
  </tr>"""


RENOVAR = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formularioRenovamaMeusEmprestimos" name="formularioRenovamaMeusEmprestimos"
      method="post" action="/sigaa/biblioteca/circulacao/renovaMeusEmprestimos.jsf"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formularioRenovamaMeusEmprestimos"
       value="formularioRenovamaMeusEmprestimos" />
<input type="hidden" name="formularioRenovamaMeusEmprestimos:inputHiddenMensagemPaginaVisualiza"
       id="formularioRenovamaMeusEmprestimos:inputHiddenMensagemPaginaVisualiza" value="" />
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Renovar Empr&#233;stimos</h2>
<table class="listagem">
 <thead><tr>
  <th></th><th>Material</th><th>Data do Empr&#233;stimo</th><th>Prazo para Devolu&#231;&#227;o</th>
  <th>Renova&#231;&#245;es</th><th>Situa&#231;&#227;o</th>
 </tr></thead>
 <tbody>
  {_linha_renovar(0, "1111111 - Silva, Ana Exemplo Introdução à computação", "20/12/2026 23:59", "1/3", True)}
  {_linha_renovar(1, "2222222 - Souza, Beto Estruturas de dados de mentira", "18/12/2026 23:59", "0/3", True)}
  {_linha_renovar(2, "3333333 - Lima, Caio Cálculo imaginário", "16/12/2026 23:59", "3/3", False)}
 </tbody>
</table>
<input type="submit" name="formularioRenovamaMeusEmprestimos:botaoRenovar"
       value="Renovar Empr&#233;stimos Selecionados" />
<input type="submit" name="formularioRenovamaMeusEmprestimos:botaoCancelar" value="Cancelar" />
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id7" />
</form></body></html>
"""

RENOVAR_VAZIO = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formularioRenovamaMeusEmprestimos" name="formularioRenovamaMeusEmprestimos"
      method="post" action="/sigaa/biblioteca/circulacao/renovaMeusEmprestimos.jsf">
<input type="hidden" name="formularioRenovamaMeusEmprestimos"
       value="formularioRenovamaMeusEmprestimos" />
<div style="margin-top: 30px; color: red; text-align: center">
  Voc&#234; n&#227;o possui empr&#233;stimos ativos renov&#225;veis</div>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""

COMPROVANTE = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="info"><li>Empr&#233;stimo(s) renovado(s) com sucesso.</li>
</ul></div>
<h2>Comprovante de Renova&#231;&#227;o</h2>
<table class="listagem"><thead><tr>
 <th>Material</th><th>Data do Empr&#233;stimo</th><th>Prazo para Devolu&#231;&#227;o</th>
</tr></thead><tbody>
 <tr class="linhaPar"><td>1111111 - Silva, Ana Exemplo Introdu&#231;&#227;o &#224; computa&#231;&#227;o
 </td><td>01/12/2026 10:00</td><td>27/12/2026 23:59</td></tr>
</tbody></table></body></html>
"""

RECUSADO = RENOVAR.replace(
    "<h2>",
    '<div id="painel-erros"><ul class="erros"><li>O material 2222222 possui reserva e não '
    "pode ser renovado.</li></ul></div><h2>",
)

DADOS_CADASTRAIS = """
<table class="listagem tabelaRelatorio" style="width:80%;"><tbody><tr>
 <td><img src="https://sigaa.unir.br/sigaa/img/no_picture.png" /></td>
 <td><table style="width:100%;">
  <tr><th>MATR&#205;CULA:</th><td>20990000000</td></tr>
  <tr><th>Nome:</th><td>ALUNO EXEMPLO FICTICIO</td></tr>
  <tr><th>E-mail:</th><td>aluno@example.org</td></tr>
 </table></td>
</tr></tbody></table>
"""

HIST_FORM = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="j_id_jsp_5_1" name="j_id_jsp_5_1" method="post"
      action="/sigaa/biblioteca/circulacao/emiteHistoricoEmprestimos.jsf">
<input type="hidden" name="j_id_jsp_5_1" value="j_id_jsp_5_1" />
{DADOS_CADASTRAIS}
<table class="formulario"><caption>Per&#237;odo dos Empr&#233;stimos</caption>
<tr><th>Data Inicial:</th><td><input type="text" name="j_id_jsp_5_1:j_id_jsp_5_23"
  value="15/12/2025" maxlength="10" /></td>
<th>Data Final:</th><td><input type="text" name="j_id_jsp_5_1:j_id_jsp_5_24" /></td></tr>
<tfoot><tr><td colspan="4">
 <input type="submit" name="j_id_jsp_5_1:j_id_jsp_5_25" value="Emitir Hist&#243;rico" />
 <input type="submit" name="j_id_jsp_5_1:j_id_jsp_5_27" value="Cancelar"
        onclick="return confirm('Deseja cancelar a operação?');" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""


def _linha_hist(classe: str, datas: list[str], aberto: str, material: str, atraso: bool) -> str:
    emp, ren, prazo, dev = datas
    dev_html = f'<span style="color:red">{dev}</span>' if atraso else dev
    return f"""
  <tr class="{classe}"><td>NORMAL</td><td>{emp}</td><td>{ren}</td><td>{prazo}</td>
   <td>{dev_html}</td><td>{aberto}</td></tr>
  <tr class="{classe}"><td colspan="6">{material}<br/>
   <strong>Localiza&#231;&#227;o:</strong> 000.0 X000x ex.1</td></tr>
  <tr><td colspan="6" style="border:none;"></td></tr>"""


HISTORICO = f"""
<html><body>
<div id="relatorio-container"><div id="relatorio-cabecalho">
<span class="dataAtual">Emitido em 15/12/2026 20:37</span></div>
<div id="relatorio">
<form id="j_id_jsp_6_1" name="j_id_jsp_6_1" method="post"
      action="/sigaa/biblioteca/circulacao/historicoEmprestimos.jsf">
<h2>HIST&#211;RICO DE EMPR&#201;STIMOS DE UM USU&#193;RIO</h2>
{DADOS_CADASTRAIS}
<table id="parametrosRelatorio"><tr><th>Per&#237;odo:</th><td></td></tr></table>
<table class="tabelaRelatorioBorda" style="width:100%;">
 <thead><tr><th>Tipo do Empr&#233;stimo</th><th>Data de Empr&#233;stimo</th>
  <th>Data de Renova&#231;&#227;o</th><th>Prazo para Devolu&#231;&#227;o</th>
  <th>Data de Devolu&#231;&#227;o</th><th>Em Aberto</th></tr></thead>
 <tbody>
 {
    _linha_hist(
        "linhaPar",
        ["01/12/2026 10:00", "", "08/12/2026 23:59", ""],
        "SIM",
        "1111111 - Silva, Ana Exemplo Introdução à computação - Biblioteca Central Fictícia .",
        False,
    )
}
 {
    _linha_hist(
        "linhaImpar",
        ["01/03/2026 09:00", "10/03/2026 08:00", "17/03/2026 23:59", "20/03/2026 11:50"],
        "NÃO",
        "L0000099 - Souza, Beto Estruturas de dados de mentira - Biblioteca Central Fictícia .",
        True,
    )
}
 {
    _linha_hist(
        "linhaPar",
        ["01/02/2026 09:00", "", "08/02/2026 23:59", "05/02/2026 10:00"],
        "NÃO",
        "3333333 - Lima, Caio Cálculo imaginário - Biblioteca Central Fictícia .",
        False,
    )
}
 </tbody>
 <tfoot><tr><td colspan="6">Total de Empr&#233;stimos: 3</td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id10" />
</form></div></div></body></html>
"""

HISTORICO_VAZIO = (
    HISTORICO.split("<tbody>")[0]
    + "<tbody></tbody><tfoot><tr><td>Total de Empréstimos: 0</td></tr></tfoot></table></form>"
    "</div></div></body></html>"
)


def _linha_campo(chave: str, rotulo: str, n: int) -> str:
    return f"""
 <tr><td><input id="formBuscaInternaMultiCampo:{chave}" type="checkbox"
       name="formBuscaInternaMultiCampo:{chave}" class="noborder" /></td>
  <th>{rotulo}:</th>
  <td colspan="6"><input type="text" name="formBuscaInternaMultiCampo:j_id_jsp_9_{n}"
       onchange="marcarCheckBox(this, 'formBuscaInternaMultiCampo:{chave}');" /></td></tr>"""


ACERVO_FORM = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"></div>
<form id="formBuscaInternaSimples" name="formBuscaInternaSimples" method="post"
      action="{ACERVO_PATH}">
<input type="hidden" name="formBuscaInternaSimples" value="formBuscaInternaSimples" />
<input type="text" name="formBuscaInternaSimples:j_id_jsp_9_4" value="" />
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form>
<form id="formBuscaInternaMultiCampo" name="formBuscaInternaMultiCampo" method="post"
      action="{ACERVO_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formBuscaInternaMultiCampo" value="formBuscaInternaMultiCampo" />
<table id="tableDadosPesquisa" class="formulario">
 <caption>Selecione os campos para a busca</caption>
 {_linha_campo("checkTitulo", "T&#237;tulo", 32)}
 {_linha_campo("checkAutor", "Autor", 34)}
 {_linha_campo("checkAssunto", "Assunto", 36)}
 {_linha_campo("checkLocalPublicao", "Local de Publica&#231;&#227;o", 38)}
 {_linha_campo("checkEditora", "Editora", 40)}
 <tr><td></td><th>Ordena&#231;&#227;o:</th><td><select name="formBuscaInternaMultiCampo:j_id_jsp_9_45">
  <option value="1" selected="selected">T&iacute;tulo</option><option value="2">Autor</option>
 </select></td></tr>
 <tr><td></td><th>Registros por p&#225;gina:</th><td>
  <select name="formBuscaInternaMultiCampo:j_id_jsp_9_47">
  <option value="25" selected="selected">25</option><option value="50">50</option>
  <option value="100">100</option></select></td></tr>
 <tr><td><input id="formBuscaInternaMultiCampo:checkBiblioteca" type="checkbox"
       name="formBuscaInternaMultiCampo:checkBiblioteca" /></td><th>Biblioteca:</th>
  <td><select name="formBuscaInternaMultiCampo:j_id_jsp_9_50"><option value="-1">-- SELECIONE --
  </option><option value="1">BIB - Biblioteca Central Fictícia</option></select></td></tr>
 <tfoot><tr><td colspan="8">
  <input type="submit" name="formBuscaInternaMultiCampo:cmdPesquisaInternaMultiCampo"
         value="Pesquisar" onclick="ativaBotaoFalsoBuscaMultiCampo();" />
  <input type="submit" name="formBuscaInternaMultiCampo:fakeCmdPesquisaInternaMultiCampo"
         value="Aguarde ..." />
  <input type="submit" name="formBuscaInternaMultiCampo:cmdLimpaPesquisaInternaMultiCampo"
         value="Limpar" />
  <input type="submit" name="formBuscaInternaMultiCampo:cmdCancelaPesquisaInternaMultiCampo"
         value="Cancelar" />
 </td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form>
</body></html>
"""

ACERVO_VAZIO = ACERVO_FORM.replace(
    '<div id="painel-mensagens"></div>',
    '<div id="painel-mensagens"><div class="alert alert-danger">× Fechar Ops! Não foram '
    "encontrados resultados para a busca com estes parâmetros.</div>"
    '<div class="alert alert-warning">Manutenção às 22:00.</div></div>',
)


def _linha_acervo(
    classe: str, autor: str, titulo: str, ed: str, ano: str, qtd: int, id_titulo: str, j: str
) -> str:
    return f"""
 <tr class="{classe}" onmouseover="javascript:this.style.backgroundColor='#C4D2EB'">
  <td>{autor}</td><td>{titulo}</td><td>{ed}</td>
  <td><table width="100%"><tbody><tr><td>{ano}</td></tr></tbody></table></td>
  <td style="text-align: right"><div id="r:divQtdAtivos{j}">{qtd}</div></td>
  <td><a href="#" id="formBuscaInternaAcervoBibliotecaResultado:ClinkView{j}"
   onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('formBuscaInternaAcervoBibliotecaResultado'),{{'formBuscaInternaAcervoBibliotecaResultado:ClinkView{j}':'formBuscaInternaAcervoBibliotecaResultado:ClinkView{j}','idTitulo':'{id_titulo}','apenasSituacaoVisivelUsuarioFinal':'true'}},'');}}return false">
   <img src="/sigaa/img/view.gif" title="Visualizar Informações dos Materiais Informacionais" />
  </a></td>
  <td><div><img src="/sigaa/img/submenu.png" title="Opções" /></div></td><td></td>
 </tr>
 <tr class="{classe}"><td colspan="8" style="font-size: xx-small;"></td></tr>"""


ACERVO_RESULTADO = (
    ACERVO_FORM.replace("</body></html>", "")
    + f"""
<form id="formBuscaInternaAcervoBibliotecaResultado"
      name="formBuscaInternaAcervoBibliotecaResultado" method="post" action="{ACERVO_PATH}">
<input type="hidden" name="formBuscaInternaAcervoBibliotecaResultado"
       value="formBuscaInternaAcervoBibliotecaResultado" />
<table class="listagem tablesorter" id="listagem">
 <caption>T&#237;tulos Encontrados (  1 a 2 de 37 )</caption>
 <thead><tr><th>Autor</th><th>T&#237;tulo</th><th>Edi&#231;&#227;o</th><th>Ano</th>
  <th>Qtd.</th><th></th><th></th><th></th></tr></thead>
 {
        _linha_acervo(
            "linhaPar",
            "",
            "Algoritmos  teoria fictícia",
            "",
            "Editora Exemplo\n 2012",
            9,
            "1001",
            "",
        )
    }
 {
        _linha_acervo(
            "linhaImpar",
            "Souza, Beto",
            "Algoritmos de mentira/",
            "2. ed.",
            "2010.",
            3,
            "1002",
            "j_id_1",
        )
    }
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4" />
</form></body></html>
"""
)


def _exemplar(classe: str, local: str, colecao: str, status: str, situacao: str) -> str:
    return f"""
 <tr class="{classe}"><td colspan="1">{local}<i></i></td><td> Livro</td><td> {colecao}</td>
  <td> {status} </td><td style="color:green"> {situacao}</td><td></td></tr>
 <tr class="{classe}"><td colspan="6"><a href="#" onclick="A4J.AJAX.Submit('x');return false;">
  Mostrar Detalhes </a></td></tr>"""


DETALHE = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formDetalhesMateriaisInterno" name="formDetalhesMateriaisInterno" method="post"
 action="/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/paginaDetalhesMateriaisInterna.jsf">
<table class="visualizacao"><caption>Dados do T&#237;tulo</caption><tr><th>T&#237;tulo:</th>
 <td>Algoritmos teoria fictícia</td></tr></table>
<table class="visualizacao"><tr><td colspan="4">
<table class="subFormulario" width="100%">
 <caption>Exemplar(es) 1 a 4 de 4</caption>
 <thead>
  <tr><th colspan="3">Escolha a Biblioteca:</th><td><select name="x:combo">
   <option value="-2" selected="selected">-- TODAS --</option></select></td></tr>
  <tr><th colspan="3">Situa&#231;&#227;o do Material:</th><td><select name="x:situacao">
   <option value="-2">-- TODAS --</option></select></td></tr>
 </thead>
 <thead><tr align="center"><th> Localiza&#231;&#227;o</th><th> Tipo de Material</th>
  <th> Cole&#231;&#227;o</th><th> Status</th><th> Situa&#231;&#227;o</th><th></th></tr></thead>
 <tbody>
  <tr class="biblioteca"><td colspan="5">Biblioteca Central Fict&#237;cia</td>
   <td><a id="formDetalhesMateriaisInterno:linkSolicitarReserva" href="#"
    onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('formDetalhesMateriaisInterno'),{{'formDetalhesMateriaisInterno:linkSolicitarReserva':'formDetalhesMateriaisInterno:linkSolicitarReserva','idTitulo':'1001'}},'');}}return false">
    <img src="/sigaa/img/seta.gif" title="Solicitar Reserva" /></a></td></tr>
  {_exemplar("linhaPar", "CL 000.1 X1 ex.1", "Consulta Local", "CONSULTA LOCAL", "Dispon&#237;vel")}
  {_exemplar("linhaImpar", "000.1 X1 ex.2", "Acervo Circulante", "REGULAR", "Dispon&#237;vel")}
  {_exemplar("linhaPar", "000.1 X1 ex.3", "Acervo Circulante", "REGULAR", "Emprestado")}
  <tr class="biblioteca"><td colspan="5">Biblioteca Setorial Fict&#237;cia</td><td></td></tr>
  {_exemplar("linhaPar", "000.1 X1 ex.4", "Acervo Circulante", "REGULAR", "Emprestado")}
 </tbody>
</table></td></tr></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5" />
</form></body></html>
"""


# ----------------------------------------------------------------------------- unitários


def test_data_iso():
    assert B.data_iso("21/11/2023 23:59") == "2023-11-21T23:59"
    assert B.data_iso(" 05/02/2026 ") == "2026-02-05"
    assert B.data_iso("") is None and B.data_iso("--") is None
    assert B.data_iso("31/02/2026") is None


def test_parse_emprestimos_ativos():
    res = B.parse_emprestimos_ativos(ATIVOS, agora=AGORA)
    a, b = res["emprestimos"]
    assert a.codigo == "1111111" and a.material == "Silva, Ana Exemplo Introdução à computação"
    assert a.biblioteca == "Biblioteca Central Fictícia"
    assert a.data_emprestimo == "2026-12-01T10:00" and a.prazo_devolucao == "2099-12-31T23:59"
    assert (a.renovacoes, a.renovacoes_permitidas) == (1, 3)
    assert a.em_aberto is True and a.atrasado is False
    assert b.atrasado is True and (b.renovacoes, b.renovacoes_permitidas) == (0, 3)
    assert a.outros == {"Obs.": "Livro"} and b.outros is None
    assert res["mensagens"] == []


def test_parse_emprestimos_ativos_vazio_e_sem_vinculo():
    res = B.parse_emprestimos_ativos(ATIVOS_VAZIO)
    assert res == {"emprestimos": [], "mensagens": ["Usuário não possui empréstimos ativos"]}
    res = B.parse_emprestimos_ativos(PORTAL_OPS)
    assert res["emprestimos"] == []
    assert res["mensagens"] == ["Ops! Usuário não cadastrado no sistema de bibliotecas."]
    with pytest.raises(SigaaError, match="layout"):
        B.parse_emprestimos_ativos("<html><body><p>outra coisa</p></body></html>")


def test_parse_historico():
    res = B.parse_historico(HISTORICO, agora=AGORA)
    assert res["total"] == 3
    aberto, atrasado, ok = res["emprestimos"]
    assert aberto.em_aberto is True and aberto.atrasado is True  # prazo 08/12 < 15/12
    assert aberto.codigo == "1111111" and aberto.biblioteca == "Biblioteca Central Fictícia"
    assert aberto.material == "Silva, Ana Exemplo Introdução à computação"
    assert aberto.localizacao == "000.0 X000x ex.1"
    assert atrasado.codigo == "L0000099" and atrasado.tipo == "NORMAL"
    assert atrasado.em_aberto is False and atrasado.atrasado is False
    assert atrasado.devolvido_com_atraso is True
    assert atrasado.data_renovacao == "2026-03-10T08:00"
    assert atrasado.data_devolucao == "2026-03-20T11:50"
    assert ok.devolvido_com_atraso is False and ok.data_renovacao is None
    texto = str(res)
    assert "ALUNO EXEMPLO" not in texto and "20990000000" not in texto and "@" not in texto


def test_parse_historico_vazio():
    res = B.parse_historico(HISTORICO_VAZIO)
    assert res["emprestimos"] == [] and res["total"] == 0


def test_parse_renovaveis():
    res = B.parse_renovaveis(RENOVAR, agora=AGORA)
    itens = res["itens"]
    assert [i.emprestimo.codigo for i in itens] == ["1111111", "2222222", "3333333"]
    assert [i.emprestimo.renovavel for i in itens] == [True, True, False]
    assert itens[0].checkbox == ("formularioRenovamaMeusEmprestimos:tabela:0:selecionado", "on")
    assert itens[2].checkbox is None
    assert itens[0].emprestimo.prazo_devolucao == "2026-12-20T23:59"
    vazio = B.parse_renovaveis(RENOVAR_VAZIO)
    assert vazio["itens"] == []
    assert vazio["mensagens"] == ["Você não possui empréstimos ativos renováveis"]


def test_escolher_itens():
    itens = B.parse_renovaveis(RENOVAR)["itens"]
    sel, probs = B.escolher_itens(itens, ["1111111", "estruturas de dados"])
    assert [s.emprestimo.codigo for s in sel] == ["1111111", "2222222"] and probs == []
    sel, probs = B.escolher_itens(itens, ["todos"])
    assert [s.emprestimo.codigo for s in sel] == ["1111111", "2222222"]
    sel, probs = B.escolher_itens(itens, ["Física"])
    assert sel == [] and "não foi encontrado" in probs[0]
    sel, probs = B.escolher_itens(itens, ["a"])  # trecho presente em vários títulos
    assert "ambíguo" in probs[0]


def test_montar_renovacao_marca_so_os_selecionados():
    res = B.parse_renovaveis(RENOVAR)
    sel, _ = B.escolher_itens(res["itens"], ["2222222"])
    sub = B.montar_renovacao(res["form"], sel, "https://sigaa.exemplo/sigaa/x.jsf")
    assert sub.url.endswith(B.URL_RENOVAR)
    assert sub.data["formularioRenovamaMeusEmprestimos:tabela:1:selecionado"] == "on"
    assert "formularioRenovamaMeusEmprestimos:tabela:0:selecionado" not in sub.data
    assert sub.data["formularioRenovamaMeusEmprestimos:botaoRenovar"].startswith("Renovar")
    assert "formularioRenovamaMeusEmprestimos:botaoCancelar" not in sub.data
    assert sub.data["javax.faces.ViewState"] == "j_id7"


def test_interpretar_resultado_renovacao():
    ok = B.interpretar_resultado_renovacao(COMPROVANTE)
    assert ok["confirmado"] is True and "sucesso" in ok["mensagens"][0]
    rec = B.interpretar_resultado_renovacao(RECUSADO)
    assert rec["confirmado"] is False and "reserva" in rec["mensagens"][0]
    assert B.interpretar_resultado_renovacao(RENOVAR)["confirmado"] is None


def test_parse_resultados_acervo():
    res = B.parse_resultados_acervo(ACERVO_RESULTADO)
    assert res["total"] == 37
    t1, t2 = res["titulos"]
    assert t1.titulo == "Algoritmos teoria fictícia" and t1.autor is None
    assert (t1.editora, t1.ano, t1.quantidade, t1.id_titulo) == (
        "Editora Exemplo",
        "2012",
        9,
        "1001",
    )
    assert t2.titulo == "Algoritmos de mentira" and t2.autor == "Souza, Beto"
    assert (t2.edicao, t2.editora, t2.ano) == ("2. ed.", None, "2010")
    vazio = B.parse_resultados_acervo(ACERVO_VAZIO)
    assert vazio["titulos"] == [] and vazio["mensagens"] == [
        "Ops! Não foram encontrados resultados para a busca com estes parâmetros."
    ]


def test_parse_exemplares():
    central, setorial = B.parse_exemplares(DETALHE)
    assert central.biblioteca == "Biblioteca Central Fictícia"
    assert (central.total, central.disponiveis, central.consulta_local) == (3, 2, 1)
    assert central.situacoes == {"Disponível": 2, "Emprestado": 1}
    assert (setorial.total, setorial.disponiveis) == (1, 0)


def test_montar_busca_acervo():
    pagina = httpx.Response(200, text=ACERVO_FORM, request=httpx.Request("GET", "https://x/y"))
    sub = B.montar_busca_acervo(pagina, "cormen", "autor", 50)
    assert sub.data["formBuscaInternaMultiCampo:checkAutor"] == "on"
    assert sub.data["formBuscaInternaMultiCampo:j_id_jsp_9_34"] == "cormen"
    assert "formBuscaInternaMultiCampo:checkTitulo" not in sub.data
    assert sub.data["formBuscaInternaMultiCampo:j_id_jsp_9_47"] == "50"
    assert sub.data["formBuscaInternaMultiCampo:cmdPesquisaInternaMultiCampo"] == "Pesquisar"
    assert "formBuscaInternaMultiCampo:cmdCancelaPesquisaInternaMultiCampo" not in sub.data
    assert "formBuscaInternaSimples" not in sub.data


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Rotas do FakeSigaa para o menu Biblioteca; registra buscas e POSTs de renovação."""

    def __init__(
        self,
        portal: str = PORTAL,
        ativos: str = ATIVOS,
        renovar: str = RENOVAR,
        resultado_renovacao: str = COMPROVANTE,
        acervo: str = ACERVO_RESULTADO,
    ):
        self.portal = portal
        self.paginas = {
            "form:j_id_jsp_1_11": ACERVO_FORM,
            "form:j_id_jsp_1_12": ativos,
            "form:j_id_jsp_1_13": renovar,
            "form:j_id_jsp_1_14": HIST_FORM,
        }
        self.resultado_renovacao = resultado_renovacao
        self.acervo = acervo
        self.renovacoes: list[dict] = []
        self.historicos: list[dict] = []
        self.buscas: list[dict] = []
        self.detalhes: list[str] = []
        self.proibidos: list[str] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET":
            return httpx.Response(200, text=self.portal) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            if "form:j_id_jsp_1_10" in dados or "form:j_id_jsp_1_15" in dados:
                self.proibidos.append(path)  # cadastro / quitação: nunca deve acontecer
                return httpx.Response(500, text="proibido")
            for chave, html in self.paginas.items():
                if chave in dados:
                    return httpx.Response(200, text=self.portal if html is None else html)
        if path == "/sigaa/biblioteca/circulacao/emiteHistoricoEmprestimos.jsf":
            self.historicos.append(dados)
            return httpx.Response(200, text=HISTORICO)
        if path == ACERVO_PATH:
            if "formBuscaInternaMultiCampo" in dados:
                self.buscas.append(dados)
                return httpx.Response(200, text=self.acervo)
            if "idTitulo" in dados:
                self.detalhes.append(dados["idTitulo"])
                return httpx.Response(200, text=DETALHE)
        if path.endswith(B.URL_RENOVAR):
            self.renovacoes.append(dados)
            return httpx.Response(200, text=self.resultado_renovacao)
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


async def test_emprestimos_ativos(ambiente):
    rotas, _ = ambiente()
    res = await B.emprestimos_ativos()
    assert res["total"] == 2 and res["mensagens"] == []
    assert res["emprestimos"][0]["prazo_devolucao"] == "2099-12-31T23:59"
    assert res["emprestimos"][1]["atrasado"] is True
    assert rotas.proibidos == []


async def test_emprestimos_ativos_vazio(ambiente):
    ambiente(ativos=ATIVOS_VAZIO)
    res = await B.emprestimos_ativos()
    assert res["emprestimos"] == [] and res["total"] == 0
    assert res["mensagens"] == ["Usuário não possui empréstimos ativos"]


async def test_sem_vinculo_com_a_biblioteca(ambiente):
    """Sem cadastro na biblioteca o portal beta volta com 'Ops!': listas vazias + mensagem."""
    rotas, _ = ambiente(portal=PORTAL)
    for chave in rotas.paginas:
        rotas.paginas[chave] = PORTAL_OPS
    ops = "Ops! Usuário não cadastrado no sistema de bibliotecas."
    assert (await B.emprestimos_ativos())["mensagens"] == [ops]
    hist = await B.historico_emprestimos()
    assert hist["emprestimos"] == [] and hist["mensagens"] == [ops]
    acervo = await B.pesquisar_acervo("algoritmos")
    assert acervo["titulos"] == [] and acervo["mensagens"] == [ops]
    ren = await B.renovar_emprestimos(["todos"], confirmar=True)
    assert ren["renovado"] is False and ren["mensagens"] == [ops]
    assert rotas.renovacoes == [] and rotas.historicos == [] and rotas.buscas == []
    assert rotas.proibidos == []


async def test_historico_emprestimos(ambiente):
    rotas, _ = ambiente()
    res = await B.historico_emprestimos(limite=2)
    assert res["total"] == 3 and res["mostrando"] == 2 and len(res["emprestimos"]) == 2
    assert res["emprestimos"][0]["codigo"] == "1111111"
    # período vazio = histórico completo; só o botão "Emitir Histórico" foi enviado
    (dados,) = rotas.historicos
    assert dados["j_id_jsp_5_1:j_id_jsp_5_23"] == "" and dados["j_id_jsp_5_1:j_id_jsp_5_24"] == ""
    assert dados["j_id_jsp_5_1:j_id_jsp_5_25"] == "Emitir Histórico"
    assert "j_id_jsp_5_1:j_id_jsp_5_27" not in dados
    assert "ALUNO EXEMPLO" not in str(res)
    # o cache guarda o histórico completo: outro limite não refaz a consulta
    assert len((await B.historico_emprestimos(limite=10))["emprestimos"]) == 3
    assert len(rotas.historicos) == 1


async def test_pesquisar_acervo(ambiente):
    rotas, _ = ambiente()
    res = await B.pesquisar_acervo("algoritmos", limite=1)
    assert res["total_encontrado"] == 37 and res["mostrando"] == 1
    t = res["titulos"][0]
    assert t["titulo"] == "Algoritmos teoria fictícia" and t["exemplares"] is None
    (busca,) = rotas.buscas
    assert busca["formBuscaInternaMultiCampo:checkTitulo"] == "on"
    assert busca["formBuscaInternaMultiCampo:j_id_jsp_9_32"] == "algoritmos"
    assert rotas.detalhes == []


async def test_pesquisar_acervo_com_exemplares(ambiente):
    rotas, _ = ambiente()
    res = await B.pesquisar_acervo("algoritmos", campo="Título", exemplares=True)
    assert rotas.detalhes == ["1001", "1002"]
    ex = res["titulos"][0]["exemplares"]
    assert ex[0]["biblioteca"] == "Biblioteca Central Fictícia" and ex[0]["disponiveis"] == 2
    assert "linkSolicitarReserva" not in str(rotas.buscas)  # reserva nunca é clicada


async def test_pesquisar_acervo_sem_resultado_e_validacao(ambiente):
    ambiente(acervo=ACERVO_VAZIO)
    res = await B.pesquisar_acervo("xyzzy")
    assert res["titulos"] == [] and res["mensagens"][0].startswith("Ops! Não foram")
    assert "erro" in await B.pesquisar_acervo("x")
    assert "erro" in await B.pesquisar_acervo("algoritmos", campo="isbn")


async def test_renovar_previa_nao_envia(ambiente):
    rotas, fake = ambiente()
    res = await B.renovar_emprestimos(["1111111"])
    assert res["renovado"] is False and res["problemas"] == []
    (sel,) = res["previa"]["selecionados"]
    assert sel["codigo"] == "1111111" and sel["prazo_atual"] == "2026-12-20T23:59"
    assert sel["renovavel"] is True and sel["renovacoes"] == 1
    assert len(res["previa"]["disponiveis"]) == 3
    assert "confirmar=true" in res["aviso"]
    assert rotas.renovacoes == []
    assert not any(p.endswith(B.URL_RENOVAR) for p, _ in fake.posts)


async def test_renovar_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["biblioteca:ativos"] = (0.0, "velho")
    res = await confirmar(B.renovar_emprestimos, ["introdução", "2222222"])
    assert res["renovado"] is True and res["confirmado_pelo_sigaa"] is True
    assert "sucesso" in res["mensagens"][0]
    assert res["emprestimos"][0]["prazo_devolucao"] == "2026-12-27T23:59"
    (dados,) = rotas.renovacoes
    assert dados["formularioRenovamaMeusEmprestimos:tabela:0:selecionado"] == "on"
    assert dados["formularioRenovamaMeusEmprestimos:tabela:1:selecionado"] == "on"
    assert dados["javax.faces.ViewState"] == "j_id7"
    assert "formularioRenovamaMeusEmprestimos:botaoCancelar" not in dados
    assert "biblioteca:ativos" not in app._cache  # cache invalidado


async def test_renovar_item_nao_renovavel(ambiente):
    rotas, _ = ambiente()
    previa = await B.renovar_emprestimos(["3333333"])
    assert previa["previa"]["selecionados"][0]["renovavel"] is False
    assert "não pode ser renovado" in previa["problemas"][0]
    res = await B.renovar_emprestimos(["3333333"], confirmar=True)
    assert res["renovado"] is False and "não pode ser renovado" in res["erro"]
    assert rotas.renovacoes == []


async def test_renovar_item_inexistente_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await B.renovar_emprestimos(["1111111", "9999999"], confirmar=True)
    assert res["renovado"] is False and "9999999" in res["erro"]
    assert rotas.renovacoes == []
    assert "erro" in await B.renovar_emprestimos([])


async def test_renovar_recusado_pelo_sigaa(ambiente):
    ambiente(resultado_renovacao=RECUSADO)
    res = await confirmar(B.renovar_emprestimos, ["2222222"])
    assert res["renovado"] is False and "reserva" in res["erro"]


async def test_renovar_sem_renovaveis(ambiente):
    rotas, _ = ambiente(renovar=RENOVAR_VAZIO)
    res = await B.renovar_emprestimos(["todos"], confirmar=True)
    assert res["renovado"] is False and res["itens"] == []
    assert res["mensagens"] == ["Você não possui empréstimos ativos renováveis"]
    assert rotas.renovacoes == []


async def test_renovar_falha_http_vira_erro_legivel(ambiente):
    rotas, fake = ambiente()

    def com_falha(req, dados):
        if req.url.path.endswith(B.URL_RENOVAR):
            return httpx.Response(500, text="erro")
        return rotas(req, dados)

    fake.rotas = [com_falha]
    res = await confirmar(B.renovar_emprestimos, ["1111111"])
    assert res["renovado"] is None and res["resultado_incerto"] is True
    assert "HTTP 500" in res["erro"] and "emprestimos_ativos" in res["erro"]
    assert "NÃO repita" in res["erro"]


async def test_renovar_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await B.renovar_emprestimos(["1111111"], confirmar=True)
    assert res["renovado"] is False and "token_confirmacao" in res["erro"]
    outro = await B.renovar_emprestimos(["2222222"])
    res = await B.renovar_emprestimos(
        ["1111111"], confirmar=True, token_confirmacao=outro["token_confirmacao"]
    )
    assert res["renovado"] is False and "não corresponde" in res["erro"]
    assert rotas.renovacoes == []
