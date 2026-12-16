"""Solicitações da biblioteca (DSI, ficha catalográfica, empréstimo entre bibliotecas e
compra de livros): parsers com HTML SINTÉTICO e fluxos contra o FakeSigaa.

Todo o HTML é fictício, com a estrutura (tags, classes, ids e rótulos) das páginas reais
mapeadas em 15/12/2026 (``docs/features/biblioteca_solicitacoes.md``). As telas depois de
"Selecionar" (empréstimo entre bibliotecas) e os passos 2+ do assistente do SIPAC NÃO foram
vistos no SIGAA real (abri-los cria solicitações): aqui são modelos plausíveis.
"""

from __future__ import annotations

from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import biblioteca_solicitacoes as S

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from .test_biblioteca import ACERVO_FORM, ACERVO_PATH, ACERVO_RESULTADO, DETALHE

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
DSI_PATH = "/sigaa/biblioteca/disseminacao_seletiva_informacao/listaMeuPerfilDeInteresse.jsf"
FICHA_LISTA_PATH = (
    "/sigaa/biblioteca/informacao_referencia/normalizacao_catalogacao/minhasSolicitacoes.jsf"
)
FICHA_FORM_PATH = "/sigaa/biblioteca/informacao_referencia/normalizacao_catalogacao/novaSolicitacaoCatalogacao.jsf"
EEB_LISTA_PATH = (
    "/sigaa/biblioteca/informacao_referencia/outras_operacoes/"
    "paginaListaMinhasSolicitacoesEmprestimosEntreBibliotecas.jsf"
)
EEB_FORM_PATH = "/sigaa/biblioteca/informacao_referencia/outras_operacoes/formSolicitacaoEEB.jsf"
SAIR = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = '<div class="alert alert-warning">× Fechar O sistema será reiniciado às 22:00.</div>'

# ----------------------------------------------------------------------------- portal


def _menu(chave: str, texto: str) -> str:
    return (
        f"""<li><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs("""
        f"""document.getElementById('form'),{{'form:{chave}':'form:{chave}'}},'');}}"""
        f"""return false">{texto}</a></li>"""
    )


PORTAL = f"""
<html><body>{SAIR}
<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />
<ul><li>Biblioteca<ul>
 {_menu("j_id_jsp_1_10", "Cadastrar para Utilizar os Serviços da Biblioteca")}
 <li>Disseminação Seletiva da Informação<ul>{_menu("j_id_jsp_1_20", "Cadastrar Interesse")}
 </ul></li>
 <li>Serviços ao Usuário<ul><li>Serviços Diretos<ul>
  {_menu("j_id_jsp_1_21", "Ficha Catalogr&aacute;fica")}
  {_menu("j_id_jsp_1_22", "Solicitar Empr&eacute;stimo entre Bibliotecas")}
 </ul></li></ul></li>
 <li>Compras de Livro<ul>
  <li><a href="/sigaa/entrarSistema.do?sistema=sipac&amp;vinculoDiscente=true&amp;discenteEspecial=false&amp;url=listaReqBiblioteca.do%3Facao=474">Solicitar Compra de Livros</a></li>
  <li><a href="/sigaa/entrarSistema.do?sistema=sipac&amp;vinculoDiscente=true&amp;url=manipulaReqBiblioteca.do%3Facao=480">Acompanhar Solicitações de Compra de Livros</a></li>
 </ul></li>
</ul></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" />
</form></body></html>
"""

PORTAL_OPS = PORTAL.replace(
    AVISO_GLOBAL,
    '<div class="alert alert-danger">× Fechar Ops! Usuário não cadastrado no sistema de '
    "bibliotecas.</div>" + AVISO_GLOBAL,
)

# ----------------------------------------------------------------------------- DSI

F = "formMeuPerfilDeInteresse"
CONTAINER = "j_id_jsp_9_0"


def _sugestao_js(campo: str, sug: str, sel: str) -> str:
    return (
        f"""<script type="text/javascript">Richfaces.onAvailable('{F}:{campo}', function() {{ """
        f"""new RichFaces.Suggestion('{F}','{F}:{campo}','{F}:{sug}',{{'minChars':'4',"""
        f"""'onselect':function(suggestion,event){{A4J.AJAX.Submit('{F}',event,{{'oncomplete':"""
        f"""function(request,event,data){{clickLink();}},'similarityGroupingId':'{F}:{sug}:{sel}',"""
        f"""'parameters':{{'{F}:{sug}:{sel}':'{F}:{sug}:{sel}'}} ,'containerId':'{CONTAINER}'}} )"""
        f"""}},'width':'500','parameters':{{'{F}:{sug}':'{F}:{sug}','ajaxSingle':'{F}:{sug}'}} ,"""
        f"""'containerId':'{CONTAINER}'}} );}});</script>"""
    )


def _link_add(classe: str, ident: str) -> str:
    return (
        f"""<a class="{classe}" href="#" id="{F}:{ident}" name="{F}:{ident}" """
        f"""onclick="A4J.AJAX.Submit('{F}',event,{{'oncomplete':function(request,event,data)"""
        f"""{{limpar();}},'similarityGroupingId':'{F}:{ident}','parameters':{{'{F}:{ident}':"""
        f"""'{F}:{ident}'}} ,'containerId':'{CONTAINER}'}} );return false;"></a>"""
    )


def tabela_dsi(sufixo: str, itens: list[str], vazio: str) -> str:
    linhas = "".join(
        f'<tr><td class="numeracao">{i + 1}.</td><td>{t}</td><td><a href="#" '
        f"onclick=\"A4J.AJAX.Submit('{F}',event,{{}});return false;\">"
        f'<img src="/sigaa/img/delete.gif" title="Remover" /></a></td></tr>'
        for i, t in enumerate(itens)
    )
    aviso = "" if itens else f'<div style="color:red;">{vazio}</div>'
    return (
        f'<span id="{F}:span_{sufixo}">{aviso}<table id="{F}:{sufixo}" class="pintarLinha">'
        f'<tbody id="{F}:{sufixo}:tbody_element">{linhas}</tbody></table></span>'
    )


def _bib(valor: str, nome: str, marcada: bool = False) -> str:
    chk = ' checked="checked"' if marcada else ""
    return (
        f'<td><label><input type="checkbox" name="{F}:checkBibliotecaEspecifica" '
        f'value="{valor}"{chk} onclick="deselecionarCheckTodasBibliotecas();" />&#160;{nome}'
        "</label></td>"
    )


def pagina_dsi(assuntos: list[str] | None = None, informativo: bool = False) -> str:
    assuntos = ["Algoritmos (Ficticio)"] if assuntos is None else assuntos
    info = ' checked="checked"' if informativo else ""
    combo = "" if informativo else ' disabled="disabled"'
    return f"""
<html><body>{SAIR}
<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<h2>Portal do Discente &gt; Visualizar Meu Perfil de Interesse</h2>
<form id="{F}" name="{F}" method="post" action="{DSI_PATH}"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="{F}" value="{F}" />
<table id="tablePerfilInteresseUsuario" class="formulario">
<caption> Perfil de Interesse do Usuário FULANO FICTICIO </caption>
<tbody><tr><td colspan="2">
 <table class="subFormulario"><caption> Assuntos de Interesse </caption><tr><td><div>
  <input id="{F}:idAutoridadeAssuntoSelecionada" type="hidden"
         name="{F}:idAutoridadeAssuntoSelecionada" value="0" />
  Digite os Assuntos de seu Interesse:
  <input id="{F}:descricaoAutoridadeAssuntoBuscada" type="text"
         name="{F}:descricaoAutoridadeAssuntoBuscada" onkeyup="CAPS(this);" size="60" />
  <div id="{F}:suggestionAssunto_script" style="display:none;">
   {_sugestao_js("descricaoAutoridadeAssuntoBuscada", "suggestionAssunto", "j_id_jsp_9_13")}
  </div>
  <input type="hidden" autocomplete="off" id="{F}:suggestionAssunto_selection"
         name="{F}:suggestionAssunto_selection" />
  <span>{_link_add("botaoAdicionarAutoridadeAssunto", "cmdLinkAdicionaAutoridadeAssuntoSelecionada")}</span>
 </div>
 {tabela_dsi("dtTblAutoridadesAssuntoDoUsuario", assuntos, "Sem Assuntos de seu Interesse.")}
 </td></tr></table>
 <table class="subFormulario"><caption> Autores de Interesse </caption><tr><td><div>
  <input id="{F}:idAutoridadeAutorSelecionado" type="hidden"
         name="{F}:idAutoridadeAutorSelecionado" value="0" />
  <input id="{F}:descricaoAutoridadeAutorBuscada" type="text"
         name="{F}:descricaoAutoridadeAutorBuscada" onkeyup="CAPS(this);" size="60" />
  <div id="{F}:suggestionAutor_script" style="display:none;">
   {_sugestao_js("descricaoAutoridadeAutorBuscada", "suggestionAutor", "j_id_jsp_9_30")}
  </div>
  <input type="hidden" autocomplete="off" id="{F}:suggestionAutor_selection"
         name="{F}:suggestionAutor_selection" />
  <span>{_link_add("botaoAdicionarAutoridadeAutor", "cmdAdicionaAssuntoAutorSelecionado")}</span>
 </div>
 {tabela_dsi("dtTblAutoresAutorDoUsuario", [], "Sem Autores de seu Interesse.")}
 </td></tr></table>
 <table class="subFormulario"><caption> Receber Informações sobre Materiais das Bibliotecas
  TODAS <input id="{F}:checkBoxTodasBibliotecas" type="checkbox"
  name="{F}:checkBoxTodasBibliotecas" checked="checked" onclick="deselecionarBibliotecas(this);" />
  </caption><tr><td>
  <table id="{F}:checkBibliotecaEspecifica"><tr>
   {_bib("901", "BIB-A - Biblioteca Ficticia A")}{_bib("902", "BIB-B - Biblioteca Ficticia B")}
   {_bib("903", "BIB-C - Biblioteca Ficticia C")}
  </tr></table></td></tr></table>
</td></tr>
<tr><td colspan="2"><table class="subFormulario"><tr><td>
 <input id="{F}:checkReceberInformativoMensal" type="checkbox"
  name="{F}:checkReceberInformativoMensal"{info} onclick="A4J.AJAX.Submit('{F}',event,{{'oncomplete':function(request,event,data){{marcar();}},'similarityGroupingId':'{F}:j_id_jsp_9_47','parameters':{{'{F}:j_id_jsp_9_47':'{F}:j_id_jsp_9_47'}} ,'containerId':'{CONTAINER}'}} )" />
 </td><td> Desejo receber o Informativo de Novas Aquisi&#231;&#245;es </td></tr>
 <tr><td> &#193;reas de Conhecimento do Informativo: </td><td>
 <select id="{F}:comboAreaConhecimntoInformativo" name="{F}:comboAreaConhecimntoInformativo"
  size="1"{combo}><option value="-1" selected="selected">Todas</option>
  <option value="10000003">Ci&ecirc;ncias Exatas e da Terra</option>
  <option value="30000009">Engenharias</option></select></td></tr></table></td></tr>
</tbody>
<tfoot><tr><td colspan="6">
 <input id="{F}:cmdAtualizarPerfil" type="submit" name="{F}:cmdAtualizarPerfil"
  value="Atualizar Perfil de Interesse" onclick="if (!confirm('Confirma?')) return false" />
 <input id="{F}:cmdCancelarAtualizacaoPerfil" type="submit"
  name="{F}:cmdCancelarAtualizacaoPerfil" value="Cancelar" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""


CATALOGO_ASSUNTOS = [
    "Computação",
    "Computação gráfica",
    "Computação móvel",
    "Redes neurais (Computação)",
    "Algoritmos (Ficticio)",
]
CATALOGO_AUTORES = ["Fulano, Ficticio 1900-1980", "Fulano, Outro Ficticio"]


def xml_sugestoes(sug: str, itens: list[str]) -> str:
    linhas = "".join(
        f'<tr class="rich-sb-int richfaces_suggestionEntry"><td style="display: none;">{t}'
        f'</td><td nowrap="nowrap" class="rich-sb-cell-padding">{t}</td></tr>'
        for t in itens
    )
    return (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
        f'<table id="{F}:{sug}:suggest" class="rich-sb-int-decor-table"><tbody>{linhas}'
        '</tbody></table><span id="ajax-view-state"><input type="hidden" '
        'name="javax.faces.ViewState" value="j_id3" /></span></body></html>'
    )


def _sem_acento(s: str) -> str:
    return S._norm(s)


SUCESSO = f"""<html><body>{SAIR}<div id="painel-erros"><ul class="info">
<li>Operação realizada com sucesso!</li></ul></div></body></html>"""
RECUSA = f"""<html><body>{SAIR}<div id="painel-erros"><ul class="erros">
<li>Erro fictício de validação.</li></ul></div></body></html>"""

# ----------------------------------------------------------------------------- ficha catalográfica

FL = "j_id_jsp_5_7"
FICHA_LISTA_VAZIA = f"""
<html><body>{SAIR}<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<h2>Portal do Discente &gt; Minhas Solicitações de Normalização e Ficha Catalográfica</h2>
<form id="{FL}" name="{FL}" method="post" action="{FICHA_LISTA_PATH}">
<input type="hidden" name="{FL}" value="{FL}" />
<div class="infoAltRem">
 <img src="/sigaa/img/adicionar.gif" /><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{FL}'),{{'{FL}:j_id_jsp_5_8':'{FL}:j_id_jsp_5_8'}},'');}}return false">Solicitar Normaliza&ccedil;&atilde;o</a>
 <img src="/sigaa/img/adicionar.gif" /><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{FL}'),{{'{FL}:j_id_jsp_5_10':'{FL}:j_id_jsp_5_10'}},'');}}return false">Solicitar Ficha Catalogr&aacute;fica</a>
 <img src="/sigaa/img/view.gif" />: Visualizar
</div>
<table class=listagem><caption class="listagem">Minhas Solicita&#231;&#245;es de
 Normaliza&#231;&#227;o e Ficha Catalogr&#225;fica</caption>
 __LINHAS__
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""
FICHA_LISTA = FICHA_LISTA_VAZIA.replace(
    "__LINHAS__",
    """<thead><tr><th>Número</th><th>Tipo</th><th>Data da Solicitação</th><th>Situação</th>
 <th></th></tr></thead><tbody>
 <tr class="linhaPar"><td>12</td><td>Ficha Catalográfica</td><td>01/12/2026</td>
  <td>ATENDIDA</td><td><a href="#" onclick="jsfcljs(document.getElementById('x'),{},'')">
  <img src="/sigaa/img/view.gif" title="Visualizar" /></a></td></tr>
 <tr class="linhaImpar"><td>13</td><td>Normalização</td><td>05/12/2026</td>
  <td>SOLICITADA</td><td></td></tr></tbody>""",
)
FICHA_LISTA_VAZIA = FICHA_LISTA_VAZIA.replace(
    "__LINHAS__",
    '<tr><td style="color: #FF0000;">N&#227;o h&#225; solicita&#231;&#245;es cadastradas.'
    "</td></tr>",
)

FF = "formSolicitaCatalogacao"


def _a4j_add(ident: str, titulo: str) -> str:
    return (
        f"""<a href="#" id="{FF}:{ident}" name="{FF}:{ident}" onclick="A4J.AJAX.Submit('{FF}',"""
        f"""event,{{'similarityGroupingId':'{FF}:{ident}','parameters':{{'{FF}:{ident}':"""
        f"""'{FF}:{ident}'}} ,'containerId':'j_id_jsp_7_0'}} );return false;">"""
        f'<img src="/sigaa/img/adicionar.gif" title="{titulo}" /></a>'
    )


def linhas_dinamicas(tabela: str, campo: str, n: int) -> str:
    linhas = "".join(
        f'<tr><td>{i + 1}.</td><td><input type="text" name="{FF}:{tabela}:{i}:{campo}" '
        f'value="" maxlength="200" /></td></tr>'
        for i in range(n)
    )
    return (
        f'<table id="{FF}:{tabela}"><tbody id="{FF}:{tabela}:tbody_element">{linhas}'
        "</tbody></table>"
    )


def form_ficha(extra_obrigatorio: str = "") -> str:
    return f"""
<html><body>{SAIR}<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<h2>Portal do Discente &gt; Solicitação de Ficha Catalográfica</h2>
<form id="{FF}" name="{FF}" method="post" action="{FICHA_FORM_PATH}" enctype="multipart/form-data">
<input type="hidden" name="{FF}" value="{FF}" />
<table class="formulario" width="98%">
 <caption class="listagem">Nova Solicita&#231;&#227;o de Ficha Catalogr&#225;fica</caption>
 <tr><th class="required">Biblioteca de Envio da Solicita&#231;&#227;o:</th><td>
  <select id="{FF}:comBoxBibliotecas" name="{FF}:comBoxBibliotecas" size="1">
   <option value="0">-- SELECIONE --</option><option value="901">Biblioteca Ficticia A</option>
   <option value="902">Biblioteca Ficticia B</option></select></td></tr>
 <tr><th class="obrigatorio">Tipo de Obra:</th><td>
  <select id="{FF}:tipoDocumento" name="{FF}:tipoDocumento" onchange="mudarTipoDocumento()">
   <option value="-1">-- SELECIONE --</option><option value="5">Monografia</option>
   <option value="1">Outro</option><option value="2">Tese</option></select></td></tr>
 <tr id="trTipoOutro"><th class="obrigatorio">Especifique o Tipo do Trabalho:</th><td>
  <input id="{FF}:tipoOutro" type="text" name="{FF}:tipoOutro" maxlength="100" /></td></tr>
 <tr><th class="obrigatorio">Arquivo do Trabalho: <img src="/sigaa/img/txt.png" /></th><td>
  <input type="file" id="{FF}:ifuArquivoObra" name="{FF}:ifuArquivoObra" /></td></tr>
 {extra_obrigatorio}
 <tr><td colspan="2"><span id="{FF}:j_id_jsp_7_17">
 <table id="tabelaFicha" class="subFormulario">
  <tr><th class="obrigatorio">T&#237;tulo de Obra:</th><td>
   <input type="text" name="{FF}:txtTitulo" maxlength="300" /></td></tr>
  <tr><th>Autor:</th><td><input type="text" name="{FF}:txtAutor" value="Ficticio, Fulano" />
   </td></tr>
  <tr><th class="obrigatorio">Ano:</th><td><input type="text" name="{FF}:txtAno" value="2026" />
   </td></tr>
  <tr><th class="obrigatorio">Local de Publica&#231;&#227;o:</th><td>
   <input type="text" name="{FF}:txtLocalPublicacao" value="Cidade Ficticia" /></td></tr>
  <tr><th class="obrigatorio">N&#186; de P&#225;ginas:</th><td>
   <input type="text" name="{FF}:txtDescricaoFisica" value="0f" /></td></tr>
  <tr><th>ISBN:</th><td><input type="text" name="{FF}:txtIsbn" /></td></tr>
  <tr><th>Orientadores: <span class="obrigatorio"></span></th><td>
   <span id="{FF}:j_id_jsp_7_30">{linhas_dinamicas("dtTblAutoresSecundarios", "j_id_jsp_7_35", 1)}
   </span><span>{_a4j_add("j_id_jsp_7_40", "Clique aqui para adicionar um orientador.")}</span>
  </td></tr>
  <tr><th>Tipo de Trabalho </th><td><input type="text" name="{FF}:j_id_jsp_7_43" /></td></tr>
  <tr><th>Coordena&#231;&#227;o e Faculdade </th><td>
   <input type="text" name="{FF}:j_id_jsp_7_46" /></td></tr>
  <tr><th>Institui&#231;&#227;o: </th><td>
   <input type="text" name="{FF}:j_id_jsp_7_49" value="Universidade Ficticia" /></td></tr>
  <tr><th>Palavras-chave (de 3 a 6): <span class="obrigatorio"></span></th><td>
   <span id="{FF}:j_id_jsp_7_51">{linhas_dinamicas("dtTblAssuntos", "j_id_jsp_7_56", 3)}</span>
   <span>{_a4j_add("j_id_jsp_7_61", "Clique aqui para adicionar uma palavra-chave.")}</span>
  </td></tr>
 </table></span></td></tr>
 <tfoot><tr><td colspan="2">
  <input id="{FF}:confirmButton" type="submit" name="{FF}:confirmButton"
   value="Cadastrar Solicita&ccedil;&atilde;o" onclick="return confirm('Confirma?');" />
  <input id="{FF}:voltar" type="submit" name="{FF}:voltar" value="&lt;&lt; Voltar" />
  <input id="{FF}:cancelar" type="submit" name="{FF}:cancelar" value="Cancelar" />
 </td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4" />
</form></body></html>
"""


def xml_linhas(tabela: str, campo: str, n: int) -> str:
    return (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
        f"<span>{linhas_dinamicas(tabela, campo, n)}</span></body></html>"
    )


# ----------------------------------------------------------------------------- empréstimo entre bibliotecas

FE = "formPesquisaMaterialMovimentacao"
EEB_LISTA_VAZIA = f"""
<html><body>{SAIR}<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<h2>Portal do Discente &gt; Minhas Solicitações de Empréstimo entre Bibliotecas</h2>
<form id="{FE}" name="{FE}" method="post" action="{EEB_LISTA_PATH}">
<input type="hidden" name="{FE}" value="{FE}" />
<table class="formulario"><caption> Filtros </caption><tr><th>Status: </th><td>
 <select id="{FE}:valorStatusComboBox" name="{FE}:valorStatusComboBox" size="1">
  <option value="-1">TODOS</option><option value="-2" selected="selected">ATIVOS</option>
  <option value="0">SOLICITADO</option><option value="6">FINALIZADO</option></select>
 </td></tr><tfoot><tr><td colspan="2">
 <input type="submit" name="{FE}:j_id_jsp_6_4" value="Buscar" /></td></tr></tfoot></table>
<div class="infoAltRem"><img src="/sigaa/img/adicionar.gif" />
 <a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{FE}'),{{'{FE}:j_id_jsp_6_6':'{FE}:j_id_jsp_6_6'}},'');}}return false">Solicitar Empr&eacute;stimo entre Bibliotecas</a>
 : Cancelar Solicita&#231;&#227;o</div>
<table class="listagem"><caption> Minhas Solicita&#231;&#245;es de Empr&#233;stimos entre
 Bibliotecas </caption>
 __LINHAS__
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""
EEB_LISTA = EEB_LISTA_VAZIA.replace(
    "__LINHAS__",
    """<thead><tr><th>Material</th><th>Biblioteca de Origem</th><th>Data</th><th>Status</th>
 <th></th></tr></thead><tbody><tr class="linhaPar"><td>Algoritmos de mentira</td>
 <td>Biblioteca Ficticia B</td><td>02/12/2026</td><td>SOLICITADO</td><td><a href="#"
 onclick="jsfcljs(document.getElementById('{FE}'),{},'')"><img src="/sigaa/img/cancelar.gif"
 title="Cancelar Solicitação" /></a></td></tr></tbody>""",
)
EEB_LISTA_VAZIA = EEB_LISTA_VAZIA.replace(
    "__LINHAS__",
    '<tr><td style="color:#FF0000">N&#227;o h&#225; solicita&#231;&#245;es de '
    "empr&#233;stimos entre bibliotecas.</td></tr>",
)

_SUBMENU = '<td><div><img src="/sigaa/img/submenu.png" title="Opções" /></div></td>'


def _selecionar(id_titulo: str) -> str:
    r = "formBuscaInternaAcervoBibliotecaResultado"
    return (
        f"""<td><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document."""
        f"""getElementById('{r}'),{{'{r}:j_id_jsp_8_147':'{r}:j_id_jsp_8_147','idTitulo':"""
        f"""'{id_titulo}'}},'');}}return false"><img src="/sigaa/img/seta.gif" """
        f'title="Selecionar" /></a></td>'
    )


EEB_RESULTADO = ACERVO_RESULTADO.replace(_SUBMENU, _selecionar("1001"), 1).replace(
    _SUBMENU, _selecionar("1002"), 1
)

FS = "formSolicitacaoEEB"


def form_eeb(extra: str = "") -> str:
    return f"""
<html><body>{SAIR}<h2>Portal do Discente &gt; Solicitar Empréstimo entre Bibliotecas</h2>
<form id="{FS}" name="{FS}" method="post" action="{EEB_FORM_PATH}">
<input type="hidden" name="{FS}" value="{FS}" />
<table class="formulario"><caption>Dados da Solicitação</caption>
 <tr><th>Título:</th><td>Algoritmos teoria fictícia</td></tr>
 <tr><th class="obrigatorio">Biblioteca de Origem:</th><td><select name="{FS}:origem">
  <option value="-1">-- SELECIONE --</option><option value="901">Biblioteca Central Fictícia
  </option><option value="902">Biblioteca Setorial Fictícia</option></select></td></tr>
 <tr><th>Observação:</th><td><textarea name="{FS}:obs"></textarea></td></tr>
 {extra}
 <tfoot><tr><td colspan="2"><input type="submit" name="{FS}:solicitar"
  value="Solicitar Empréstimo" /><input type="submit" name="{FS}:cancelar" value="Cancelar" />
 </td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7" />
</form></body></html>
"""


# ----------------------------------------------------------------------------- SIPAC (compra)

SIPAC_TOPO = """<html><body><div id="painel-erros"><ul class="warning">
<li>O sistema será reiniciado às 22:00.</li></ul></div><h3>Sistema Integrado de Patrimônio,
Administração e Contratos</h3>"""


def sipac_lista(linhas: str = "") -> str:
    vazio = (
        '<tr style="color:red;"><td colspan="6">Nenhuma Requisição Cadastrada ou Enviada</td></tr>'
    )
    return f"""{SIPAC_TOPO}<h2> &gt; Requisição de Materiais Informacionais</h2>
<ul class="menu-bank">
 <li><a href="/sipac/manipulaReqBiblioteca.do?voltar=true&amp;subsistema=1700&amp;acao=471">
  <h5>Cadastrar Nova Requisição de Material Informacional</h5></a></li>
 <li><a href="/sipac/manipulaReqBiblioteca.do?acao=480&amp;tipoMaterialInformacional=-1">
  <h5>Requisição de Material Informacional</h5></a></li></ul>
<table width="100%" border="0" class="listagem">
 <caption> Lista de Requisições Cadastradas ou Enviadas ({1 if linhas else 0})</caption>
 <thead class="listagem"><tr><td> Requisição</td><td> <b>Unidade de Requisitante </b></td>
  <td> <b>Fonte Orçamentária </b></td><td><b>Status </b></td><td> <strong>Valor</strong></td>
  <td>&nbsp;</td></tr></thead>
 <tbody class="listagem">{linhas or vazio}</tbody></table>
<table width="100%" border="0" class="listagem">
 <caption class="listagem"> Lista de Requisições Compartilhadas (0)</caption>
 <thead class="listagem"><tr><td> Requisição</td><td> <b>Unidade de Requisitante </b></td>
  <td><b>Fonte Orçamentária </b></td><td><b>Usuário </b></td><td><b>Status </b></td>
  <td> <strong>Valor</strong></td><td>&nbsp;</td></tr></thead>
 <tbody class="listagem"><tr style="color:red;"><td colspan="7">Nenhuma Requisição
  Compartilhada</td></tr></tbody></table></body></html>"""


LINHA_REQ = """<tr><td>77/2026</td><td>BIBLIOTECA FICTICIA (11.99)</td><td>TESOURO</td>
<td>CADASTRADA</td><td>R$ 0,00</td><td><a href="/sipac/x.do?id=1"><img
src="/sipac/img/alterar.gif" title="Alterar Requisição" /></a></td></tr>"""


def sipac_atendidos(erro: str | None = None, linhas: str = "") -> str:
    msg = f'<div id="painel-erros"><ul class="erros"><li>{erro}</li></ul></div>' if erro else ""
    tabela = (
        f"""<table class="listagem"><caption>Materiais Atendidos</caption><thead><tr>
<th>Título</th><th>Autor</th><th>Quantidade Solicitada</th><th>Quantidade Analisada</th>
</tr></thead><tbody>{linhas}</tbody></table>"""
        if linhas
        else ""
    )
    return f"""{SIPAC_TOPO}{msg}<h2> &gt; Lista de Materiais Informacionais Atendidos</h2>
<form name="reqBibliotecaForm" method="post" action="/sipac/manipulaReqBiblioteca.do">
<table class="formulario listagem"><caption>Filtro de Materiais Informacionais</caption>
<tr><th>Tipo de Material Informacional:</th><td><select name="tipoMaterialInformacional">
 <option value="-1">--SELECIONE--</option><option value="1">LIVRO</option>
 <option value="2">PERIÓDICO</option></select></td></tr>
<tr><th>Biblioteca de Destino:</th><td><select name="bibliotecaDestino.id">
 <option value="-1">--SELECIONE--</option><option value="108">BIBLIOTECA FICTICIA</option>
</select></td></tr>
<tfoot><tr><td><input type="hidden" name="cadastro" value=""/>
<input type="submit" value="   Filtrar   "><input type="hidden" name="acao" value="480">
<input type="hidden" name="novaBusca" value="true"></td></tr></tfoot></table></form>
{tabela}</body></html>"""


SIPAC_PASSO1 = f"""{SIPAC_TOPO}<h2> &gt; Dados Gerais da Requisição</h2>
<form name="reqBibliotecaForm" method="post" action="/sipac/manipulaRequisicaoBiblioteca.do">
<table class="formulario"><caption>Informações do Pedido</caption>
<tr><td colspan="2"><b>Escolha se o pedido será de livros nacionais ou internacionais:</b></td></tr>
<tr><td><input type="radio" name="tipoNacionalidade" value="N" checked="checked" id="brasil">
<label for="brasil"><img src="/sipac/img/brasil.gif" alt="Material Nacional" /></label></td>
<td><input type="radio" name="tipoNacionalidade" value="I" id="mundo"><label for="mundo">
<img src="/sipac/img/mundo.gif" alt="Material Internacional" /></label></td></tr>
<tfoot><tr><td colspan="2">
<input type="button" onclick="location.href='/sipac/manipulaReqBiblioteca.do?acao=412'"
 value="Cancelar"><input type="submit" value="Continuar >>">
<input type="hidden" name="acao" value="400"></td></tr></tfoot></table></form></body></html>"""

SIPAC_PASSO2 = f"""{SIPAC_TOPO}<h2> &gt; Dados do Material Informacional</h2>
<form name="reqBibliotecaForm" method="post" action="/sipac/manipulaRequisicaoBiblioteca.do">
<table class="formulario"><caption>Material</caption>
<tr><th class="obrigatorio">Título:</th><td><input type="text" name="material.titulo"></td></tr>
<tr><th class="obrigatorio">Autor:</th><td><input type="text" name="material.autor"></td></tr>
<tr><th>Editora:</th><td><input type="text" name="material.editora"></td></tr>
<tr><th>Edição:</th><td><input type="text" name="material.edicao"></td></tr>
<tr><th class="obrigatorio">Quantidade:</th><td><input type="text" name="material.qtd"
 value="1"></td></tr>
<tr><th class="obrigatorio">Justificativa:</th><td><textarea name="material.justificativa">
</textarea></td></tr>
<tfoot><tr><td colspan="2"><input type="hidden" name="acao" value="0">
<input type="submit" value="Adicionar Material" onclick="document.forms[0].acao.value=401">
<input type="button" value="&lt;&lt; Voltar" onclick="history.back()">
</td></tr></tfoot></table></form></body></html>"""

SIPAC_PASSO3 = f"""{SIPAC_TOPO}<h2> &gt; Materiais da Requisição</h2>
<form name="reqBibliotecaForm" method="post" action="/sipac/manipulaRequisicaoBiblioteca.do">
<table class="listagem"><tr><td>Livro fictício</td><td>1</td></tr></table>
<input type="hidden" name="acao" value="0">
<input type="submit" value="Gravar" onclick="document.forms[0].acao.value=404">
<input type="submit" value="Gravar e Enviar" onclick="document.forms[0].acao.value=405">
<input type="submit" value="Cancelar" onclick="document.forms[0].acao.value=412">
</form></body></html>"""

SIPAC_SUCESSO = f"""{SIPAC_TOPO}<div id="painel-erros"><ul class="info">
<li>Requisição enviada com sucesso!</li></ul></div></body></html>"""


# ============================================================================= unitários


def test_parse_perfil_interesse():
    res = S.parse_perfil_interesse(pagina_dsi())
    p = res["perfil"]
    assert p["assuntos"] == ["Algoritmos (Ficticio)"]
    assert p["autores"] == []
    assert p["todas_as_bibliotecas"] is True and p["bibliotecas"] == []
    assert p["informativo_novas_aquisicoes"] is False
    assert p["area_conhecimento_informativo"] is None
    assert res["bibliotecas_disponiveis"][0] == "BIB-A - Biblioteca Ficticia A"
    assert "Engenharias" in res["areas_conhecimento"]
    assert res["mensagens"] == []  # aviso global ignorado


def test_parse_perfil_interesse_sem_cadastro():
    res = S.parse_perfil_interesse(PORTAL_OPS)
    assert res["perfil"] is None
    assert any("não cadastrado" in m for m in res["mensagens"])
    with pytest.raises(SigaaError):
        S.parse_perfil_interesse(f"<html><body>{SAIR}</body></html>")


def test_parse_form_perfil_e_sugestoes():
    fp = S.parse_form_perfil(pagina_dsi(), "https://sigaa.exemplo" + DSI_PATH)
    assert fp.sugestao == {"assunto": f"{F}:suggestionAssunto", "autor": f"{F}:suggestionAutor"}
    assert f"{F}:suggestionAssunto:j_id_jsp_9_13" in fp.selecao["assunto"]
    assert fp.botao[0] == f"{F}:cmdAtualizarPerfil"
    assert [n for _, n in fp.bibliotecas][2] == "BIB-C - Biblioteca Ficticia C"
    xml = xml_sugestoes("suggestionAssunto", ["Computação", "Computação gráfica"])
    assert S.parse_sugestoes(xml) == ["Computação", "Computação gráfica"]
    assert S.parse_sugestoes("<html></html>") == []


def test_escolher_sugestao():
    assert S._escolher_sugestao("computacao", ["Computação", "Computação gráfica"]) == (
        "Computação",
        None,
    )
    assert S._escolher_sugestao("gráfica", ["Computação gráfica"])[0] == "Computação gráfica"
    valor, prob = S._escolher_sugestao("comp", ["Computação gráfica", "Computação móvel"])
    assert valor is None and "Computação móvel" in prob
    assert "não foi encontrado" in S._escolher_sugestao("xyzw", [])[1]


def test_parse_minhas_solicitacoes_ficha():
    vazio = S.parse_minhas_solicitacoes_ficha(FICHA_LISTA_VAZIA)
    assert vazio == {
        "solicitacoes": [],
        "total": 0,
        "mensagens": ["Não há solicitações cadastradas."],
    }
    res = S.parse_minhas_solicitacoes_ficha(FICHA_LISTA)
    assert res["total"] == 2
    assert res["solicitacoes"][0] == {
        "numero": "12",
        "tipo": "Ficha Catalográfica",
        "data_da_solicitacao": "01/12/2026",
        "situacao": "ATENDIDA",
        "acoes": ["Visualizar"],
    }
    assert "acoes" not in res["solicitacoes"][1]
    sem = S.parse_minhas_solicitacoes_ficha(PORTAL_OPS)
    assert sem["solicitacoes"] == [] and sem["mensagens"]


def test_parse_form_ficha():
    ff = S.parse_form_ficha(form_ficha(), "https://sigaa.exemplo" + FICHA_FORM_PATH)
    assert ff.campos["biblioteca"] == f"{FF}:comBoxBibliotecas"
    assert ff.campos["arquivo"] == f"{FF}:ifuArquivoObra"
    assert ff.campos["coordenacao"] == f"{FF}:j_id_jsp_7_46"
    assert len(ff.orientadores) == 1 and len(ff.palavras) == 3
    assert {"biblioteca", "tipo_obra", "arquivo", "titulo", "paginas", "palavras_chave"} <= (
        ff.obrigatorios
    )
    assert "isbn" not in ff.obrigatorios
    assert ff.add_palavra and ff.add_orientador
    assert ff.desconhecidos_obrigatorios == []
    extra = (
        '<tr><th class="obrigatorio">CPF do Orientador:</th><td><input name="x:cpf" /></td></tr>'
    )
    ff2 = S.parse_form_ficha(form_ficha(extra), "https://sigaa.exemplo/")
    assert ff2.desconhecidos_obrigatorios == ["CPF do Orientador"]


def test_nomes_linhas():
    xml = xml_linhas("dtTblAssuntos", "j_id_jsp_7_56", 4)
    nomes = S.nomes_linhas(xml, f"{FF}:dtTblAssuntos:0:j_id_jsp_7_56")
    assert nomes[-1] == f"{FF}:dtTblAssuntos:3:j_id_jsp_7_56" and len(nomes) == 4
    assert S.nomes_linhas(xml, "sem_indice") == []


def test_parse_solicitacoes_eeb():
    assert S.parse_solicitacoes_eeb(EEB_LISTA_VAZIA)["mensagens"] == [
        "Não há solicitações de empréstimos entre bibliotecas."
    ]
    res = S.parse_solicitacoes_eeb(EEB_LISTA)
    assert res["solicitacoes"] == [
        {
            "material": "Algoritmos de mentira",
            "biblioteca_de_origem": "Biblioteca Ficticia B",
            "data": "02/12/2026",
            "status": "SOLICITADO",
            "acoes": ["Cancelar Solicitação"],
        }
    ]
    sub = S.montar_filtro_eeb(EEB_LISTA, "https://sigaa.exemplo" + EEB_LISTA_PATH, "todos")
    assert sub.data[f"{FE}:valorStatusComboBox"] == "-1"
    assert sub.data[f"{FE}:j_id_jsp_6_4"] == "Buscar"
    with pytest.raises(SigaaError):
        S.montar_filtro_eeb(EEB_LISTA, "https://x/", "inexistente")


def test_parse_requisicoes_e_atendidos_sipac():
    vazio = S.parse_requisicoes_compra(sipac_lista())
    assert vazio["requisicoes"] == [] and vazio["compartilhadas"] == []
    assert "Nenhuma Requisição Cadastrada ou Enviada" in vazio["mensagens"]
    assert not any("reiniciado" in m for m in vazio["mensagens"])
    res = S.parse_requisicoes_compra(sipac_lista(LINHA_REQ))
    assert res["requisicoes"] == [
        {
            "requisicao": "77/2026",
            "unidade_de_requisitante": "BIBLIOTECA FICTICIA (11.99)",
            "fonte_orcamentaria": "TESOURO",
            "status": "CADASTRADA",
            "valor": "R$ 0,00",
            "acoes": ["Alterar Requisição"],
        }
    ]
    at = S.parse_atendidos(sipac_atendidos("Não existem materiais informacionais atendidos."))
    assert at == {"atendidos": [], "mensagens": ["Não existem materiais informacionais atendidos."]}
    at2 = S.parse_atendidos(
        sipac_atendidos(linhas="<tr><td>Livro X</td><td>Autor Y</td><td>2</td><td>1</td></tr>")
    )
    assert at2["atendidos"][0]["quantidade_analisada"] == "1"
    sub = S.montar_filtro_atendidos(sipac_atendidos(), "https://sipac.exemplo/sipac/x.do")
    assert sub.data["tipoMaterialInformacional"] == "1" and sub.data["acao"] == "480"


def test_formulario_generico():
    soup = S.soup_of(form_eeb())
    form = soup.find("form")
    campos = {c.rotulo: c for c in S.campos_formulario(form)}
    assert campos["Biblioteca de Origem"].obrigatorio is True
    assert campos["Observação"].tipo == "textarea"
    dados, faltando, problemas = S.preencher(form, S._regras_eeb(None, None, None))
    assert faltando == ["Biblioteca de Origem"] and problemas == []
    dados, faltando, problemas = S.preencher(form, S._regras_eeb("setorial", None, "urgente"))
    assert faltando == [] and dados[f"{FS}:origem"] == "902" and dados[f"{FS}:obs"] == "urgente"
    _, _, problemas = S.preencher(form, S._regras_eeb("Inexistente", None, None))
    assert "não é uma opção válida" in problemas[0]
    assert S.escolher_botao(form, r"solicitar")["name"] == f"{FS}:solicitar"
    assert S.escolher_botao(form, r"cancelar") is None  # nunca escolhe cancelar


# ============================================================================= integração


class Rotas:
    """FakeSigaa para o menu Biblioteca > serviços; registra cada POST de escrita."""

    def __init__(self, portal: str = PORTAL):
        self.portal = portal
        self.dsi = pagina_dsi()
        self.ficha_lista = FICHA_LISTA_VAZIA
        self.ficha_form = form_ficha()
        self.eeb_lista = EEB_LISTA_VAZIA
        self.eeb_form = form_eeb()
        self.sipac_lista = sipac_lista()
        self.atendidos = sipac_atendidos("Não existem materiais informacionais atendidos.")
        self.sipac_passo2 = SIPAC_PASSO2
        self.resposta_final = SUCESSO
        self.escritas: list[tuple[str, dict]] = []  # POSTs que alteram algo
        self.consultas: list[tuple[str, dict]] = []  # POSTs de consulta (busca/filtro)
        self.brutos: list[bytes] = []
        self.linhas = {"dtTblAssuntos": 3, "dtTblAutoresSecundarios": 1}

    def _escrita(self, path: str, dados: dict, req: httpx.Request) -> None:
        self.escritas.append((path, dados))
        self.brutos.append(req.read())

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET":
            if path == PORTAL_PATH:
                return httpx.Response(200, text=self.portal)
            if path == "/sigaa/entrarSistema.do":
                url = req.url.params.get("url", "")
                if url.startswith("listaReqBiblioteca"):
                    return httpx.Response(200, text=self.sipac_lista)
                if url.startswith("manipulaReqBiblioteca"):
                    return httpx.Response(200, text=sipac_atendidos())
            if path == "/sipac/manipulaReqBiblioteca.do" and req.url.params.get("acao") == "471":
                return httpx.Response(200, text=SIPAC_PASSO1)
            return None
        if path == PORTAL_PATH:
            if "form:j_id_jsp_1_10" in dados:
                self.escritas.append((path, dados))  # cadastro na biblioteca: nunca!
                return httpx.Response(500, text="proibido")
            menus = {
                "form:j_id_jsp_1_20": self.dsi,
                "form:j_id_jsp_1_21": self.ficha_lista,
                "form:j_id_jsp_1_22": self.eeb_lista,
            }
            for chave, html in menus.items():
                if chave in dados:
                    return httpx.Response(200, text=html)
        if path == DSI_PATH:
            return self._dsi(req, dados)
        if path == FICHA_LISTA_PATH and f"{FL}:j_id_jsp_5_10" in dados:
            return httpx.Response(200, text=self.ficha_form)
        if path == FICHA_FORM_PATH:
            return self._ficha(req, dados)
        if path == EEB_LISTA_PATH:
            if f"{FE}:j_id_jsp_6_6" in dados:
                return httpx.Response(200, text=ACERVO_FORM)
            self.consultas.append((path, dados))
            return httpx.Response(200, text=self.eeb_lista)
        if path == ACERVO_PATH:
            if "formBuscaInternaMultiCampo" in dados:
                self.consultas.append((path, dados))
                return httpx.Response(200, text=EEB_RESULTADO)
            if any(k.endswith("j_id_jsp_8_147") for k in dados):
                self._escrita(path, dados, req)
                return httpx.Response(200, text=self.eeb_form)
            if "idTitulo" in dados:
                self.consultas.append((path, dados))
                return httpx.Response(200, text=DETALHE)
        if path == EEB_FORM_PATH:
            self._escrita(path, dados, req)
            return httpx.Response(200, text=self.resposta_final)
        if path == "/sipac/manipulaReqBiblioteca.do":
            self.consultas.append((path, dados))
            return httpx.Response(200, text=self.atendidos)
        if path == "/sipac/manipulaRequisicaoBiblioteca.do":
            self._escrita(path, dados, req)
            passos = {"400": self.sipac_passo2, "401": SIPAC_PASSO3, "405": SIPAC_SUCESSO}
            return httpx.Response(200, text=passos.get(dados.get("acao"), RECUSA))
        return None

    def _dsi(self, req: httpx.Request, dados: dict) -> httpx.Response:
        if "ajaxSingle" in dados:
            self.consultas.append((DSI_PATH, dados))
            tipo = "Assunto" if dados["ajaxSingle"].endswith("Assunto") else "Autor"
            catalogo = CATALOGO_ASSUNTOS if tipo == "Assunto" else CATALOGO_AUTORES
            termo = _sem_acento(dados["inputvalue"])
            itens = [c for c in catalogo if termo in _sem_acento(c)]
            return httpx.Response(200, text=xml_sugestoes(f"suggestion{tipo}", itens))
        self._escrita(DSI_PATH, dados, req)
        if any("cmdLinkAdiciona" in k or "cmdAdicionaAssuntoAutor" in k for k in dados):
            tipo = (
                "Assunto"
                if f"{F}:cmdLinkAdicionaAutoridadeAssuntoSelecionada" in dados
                else ("Autor")
            )
            campo = f"{F}:descricaoAutoridade{tipo}Buscada"
            tabela = (
                "dtTblAutoridadesAssuntoDoUsuario"
                if tipo == "Assunto"
                else ("dtTblAutoresAutorDoUsuario")
            )
            xml = f'<?xml version="1.0"?><html><body>{tabela_dsi(tabela, [dados[campo]], "")}'
            return httpx.Response(200, text=xml + "</body></html>")
        if f"{F}:cmdAtualizarPerfil" in dados:
            return httpx.Response(200, text=self.resposta_final)
        return httpx.Response(200, text='<?xml version="1.0"?><html><body></body></html>')

    def _ficha(self, req: httpx.Request, dados: dict) -> httpx.Response:
        if "AJAXREQUEST" in dados:
            self._escrita(FICHA_FORM_PATH, dados, req)
            tabela, campo = (
                ("dtTblAssuntos", "j_id_jsp_7_56")
                if f"{FF}:j_id_jsp_7_61" in dados
                else ("dtTblAutoresSecundarios", "j_id_jsp_7_35")
            )
            self.linhas[tabela] += 1
            return httpx.Response(200, text=xml_linhas(tabela, campo, self.linhas[tabela]))
        self._escrita(FICHA_FORM_PATH, {}, req)  # multipart: corpo bruto em self.brutos
        return httpx.Response(200, text=self.resposta_final)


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


def _sem_escrita(rotas: Rotas) -> None:
    assert rotas.escritas == [], rotas.escritas


# ----------------------------------------------------------------------------- DSI


async def test_interesses_dsi(ambiente):
    rotas, _ = ambiente()
    res = await S.interesses_dsi()
    assert res["perfil"]["assuntos"] == ["Algoritmos (Ficticio)"]
    _sem_escrita(rotas)


async def test_interesses_dsi_sem_cadastro(ambiente):
    rotas, _ = ambiente()
    rotas.dsi = PORTAL_OPS
    res = await S.interesses_dsi()
    assert res["perfil"] is None and "não cadastrado" in res["mensagens"][0]


async def test_cadastrar_interesse_dsi_previa_nao_altera(ambiente):
    rotas, _ = ambiente()
    res = await S.cadastrar_interesse_dsi(
        assuntos=["computacao", "algoritmos (ficticio)"],
        autores=["Fulano, Ficticio 1900"],
        bibliotecas=["Ficticia B", "Ficticia C"],
    )
    assert res["executado"] is False and res["problemas"] == []
    assert "confirmar=true" in res["aviso"] and res["token_confirmacao"]
    p = res["previa"]
    assert p["incluir_assuntos"] == [{"pedido": "computacao", "no_catalogo": "Computação"}]
    assert p["incluir_autores"][0]["no_catalogo"] == "Fulano, Ficticio 1900-1980"
    assert p["perfil_resultante"]["bibliotecas"] == [
        "BIB-B - Biblioteca Ficticia B",
        "BIB-C - Biblioteca Ficticia C",
    ]
    assert p["perfil_resultante"]["assuntos"] == ["Algoritmos (Ficticio)", "Computação"]
    _sem_escrita(rotas)
    # a busca no autocomplete foi feita em maiúsculas, como o campo do SIGAA
    assert rotas.consultas[0][1]["inputvalue"] == "COMPUTACAO"


async def test_cadastrar_interesse_dsi_ambiguo_e_inexistente(ambiente):
    rotas, _ = ambiente()
    res = await S.cadastrar_interesse_dsi(assuntos=["com", "computação g", "zzzzzz"])
    probs = " ".join(res["problemas"])
    assert "ao menos 4 letras" in probs and "não foi encontrado" in probs
    assert res["previa"]["incluir_assuntos"][0]["no_catalogo"] == "Computação gráfica"
    res = await S.cadastrar_interesse_dsi(assuntos=["zzzzzz"], confirmar=True)
    assert res["executado"] is False and "não foi encontrado" in res["erro"]
    _sem_escrita(rotas)
    res = await S.cadastrar_interesse_dsi()
    assert "Informe o que incluir" in res["erro"]


async def test_cadastrar_interesse_dsi_confirmado(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        S.cadastrar_interesse_dsi,
        assuntos=["Computação móvel"],
        bibliotecas=["Ficticia A", "Ficticia C"],
        informativo_novas_aquisicoes=True,
        area_conhecimento="Engenharias",
    )
    assert res["executado"] is True and res["confirmado_pelo_sigaa"] is True
    chaves = [set(d) for _, d in rotas.escritas]
    sel, add, info, final = chaves
    assert (
        f"{F}:suggestionAssunto:j_id_jsp_9_13" in sel and f"{F}:suggestionAssunto_selection" in sel
    )
    assert f"{F}:cmdLinkAdicionaAutoridadeAssuntoSelecionada" in add
    assert f"{F}:j_id_jsp_9_47" in info
    assert f"{F}:cmdAtualizarPerfil" in final
    dados_sel = rotas.escritas[0][1]
    assert dados_sel[f"{F}:descricaoAutoridadeAssuntoBuscada"] == "Computação móvel"
    assert dados_sel[f"{F}:suggestionAssunto_selection"] == "0"
    corpo = parse_qsl(rotas.brutos[-1].decode("ascii"), encoding="iso-8859-1")
    assert [v for k, v in corpo if k.endswith("checkBibliotecaEspecifica")] == ["901", "903"]
    assert (f"{F}:checkReceberInformativoMensal", "on") in corpo
    assert (f"{F}:comboAreaConhecimntoInformativo", "30000009") in corpo
    assert not any(k.endswith("checkBoxTodasBibliotecas") for k, _ in corpo)


async def test_cadastrar_interesse_dsi_recusado(ambiente):
    rotas, _ = ambiente()
    rotas.resposta_final = RECUSA
    res = await confirmar(S.cadastrar_interesse_dsi, bibliotecas=["todas"])
    assert res["executado"] is False and "Erro fictício" in res["erro"]
    corpo = dict(parse_qsl(rotas.brutos[-1].decode("ascii")))
    assert corpo[f"{F}:checkBoxTodasBibliotecas"] == "on"


# ----------------------------------------------------------------------------- ficha


async def test_minhas_fichas(ambiente):
    rotas, _ = ambiente()
    rotas.ficha_lista = FICHA_LISTA
    res = await S.minhas_fichas_catalograficas()
    assert res["total"] == 2 and res["solicitacoes"][1]["situacao"] == "SOLICITADA"
    _sem_escrita(rotas)


DADOS_FICHA = {
    "biblioteca": "Ficticia B",
    "tipo_obra": "Monografia",
    "titulo": "Um estudo fictício",
    "paginas": 85,
    "orientadores": ["Prof. Dr. Orientador Ficticio", "Prof. Me. Coorientador Ficticio"],
    "palavras_chave": ["um", "dois", "três", "quatro"],
    "tipo_trabalho": "Monografia (Graduação)",
}


async def test_ficha_previa_lista_faltando_e_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await S.solicitar_ficha_catalografica(titulo="Só o título")
    assert res["enviado"] is False
    falt = res["problemas"][0]
    for rot in ("Biblioteca de Envio", "Tipo de Obra", "Arquivo do Trabalho", "Páginas"):
        assert rot in falt
    assert "Orientadores" in falt
    assert any("palavras-chave" in p for p in res["problemas"])
    assert "não pode ser desfeita" in res["aviso"].replace("NÃO", "não")
    _sem_escrita(rotas)


async def test_ficha_previa_completa(ambiente, tmp_path):
    rotas, _ = ambiente()
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF-1.4 ficticio")
    res = await S.solicitar_ficha_catalografica(**DADOS_FICHA, arquivo=str(arq))
    assert res["problemas"] == []
    campos = res["previa"]["campos"]
    assert campos["Biblioteca de Envio da Solicitação"] == "Biblioteca Ficticia B"
    assert campos["Nº de Páginas"] == "85f"
    assert campos["Autor"] == "Ficticio, Fulano"  # mantido o valor do SIGAA
    arquivo = campos["Arquivo do Trabalho"]
    assert arquivo["nome"] == "tcc.pdf" and arquivo["tamanho_bytes"] == 17
    assert len(arquivo["sha256"]) == 64 and res["token_confirmacao"]
    assert "Especifique o Tipo do Trabalho" not in campos
    _sem_escrita(rotas)


async def test_ficha_confirmada_envia_multipart(ambiente, tmp_path):
    rotas, _ = ambiente()
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF-1.4 ficticio")
    res = await confirmar(
        S.solicitar_ficha_catalografica, **DADOS_FICHA, arquivo=str(arq), tipo_outro="ignorado"
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    # 1 "+" de orientador, 1 "+" de palavra-chave e o envio final
    assert len(rotas.escritas) == 3
    corpo = rotas.brutos[-1]
    assert b"%PDF-1.4 ficticio" in corpo and b'filename="tcc.pdf"' in corpo
    for esperado in (
        f'name="{FF}:dtTblAssuntos:3:j_id_jsp_7_56"\r\n\r\nquatro',
        f'name="{FF}:dtTblAutoresSecundarios:1:j_id_jsp_7_35"\r\n\r\nProf. Me. Coorientador',
        f'name="{FF}:comBoxBibliotecas"\r\n\r\n902',
        f'name="{FF}:txtDescricaoFisica"\r\n\r\n85f',
        f'name="{FF}:confirmButton"\r\n\r\nCadastrar Solicita',
    ):
        assert esperado.encode("iso-8859-1") in corpo, esperado
    assert f'name="{FF}:tipoOutro"\r\n\r\n\r\n'.encode() in corpo  # só vale com "Outro"


async def test_ficha_confirmada_com_problema_nao_envia(ambiente, tmp_path):
    rotas, _ = ambiente()
    arq = tmp_path / "tcc.txt"
    arq.write_text("x")
    res = await S.solicitar_ficha_catalografica(
        **{**DADOS_FICHA, "biblioteca": "Inexistente"}, arquivo=str(arq), confirmar=True
    )
    assert res["enviado"] is False
    assert "não é uma opção válida" in res["erro"] and ".pdf" in res["erro"]
    _sem_escrita(rotas)


async def test_ficha_campo_obrigatorio_desconhecido(ambiente, tmp_path):
    rotas, _ = ambiente()
    rotas.ficha_form = form_ficha(
        '<tr><th class="obrigatorio">CPF do Orientador:</th><td><input name="x:cpf" /></td></tr>'
    )
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF")
    res = await S.solicitar_ficha_catalografica(**DADOS_FICHA, arquivo=str(arq), confirmar=True)
    assert res["enviado"] is False and "CPF do Orientador" in res["erro"]
    _sem_escrita(rotas)


async def test_ficha_sem_cadastro(ambiente):
    rotas, _ = ambiente()
    rotas.ficha_lista = PORTAL_OPS
    res = await S.solicitar_ficha_catalografica(**DADOS_FICHA)
    assert "não cadastrado" in res["erro"]


# ----------------------------------------------------------------------------- empréstimo entre bibliotecas


async def test_emprestimos_entre_bibliotecas(ambiente):
    rotas, _ = ambiente()
    rotas.eeb_lista = EEB_LISTA
    res = await S.emprestimos_entre_bibliotecas()
    assert res["situacao"] == "todos" and res["total"] == 1
    assert rotas.consultas[0][1][f"{FE}:valorStatusComboBox"] == "-1"
    _sem_escrita(rotas)
    assert "Situação inválida" in (await S.emprestimos_entre_bibliotecas("xyz"))["erro"]


async def test_eeb_previa_varios_titulos_pede_id(ambiente):
    rotas, _ = ambiente()
    res = await S.solicitar_emprestimo_entre_bibliotecas("algoritmos")
    assert res["enviado"] is False
    assert "id_titulo=1001" in res["problemas"][0] and "id_titulo=1002" in res["problemas"][0]
    _sem_escrita(rotas)


async def test_eeb_previa_com_titulo(ambiente):
    rotas, _ = ambiente()
    res = await S.solicitar_emprestimo_entre_bibliotecas(
        "algoritmos", id_titulo="1001", biblioteca_origem="Setorial"
    )
    assert res["problemas"] == []
    p = res["previa"]
    assert p["titulo"]["id_titulo"] == "1001"
    assert [e["biblioteca"] for e in p["exemplares_por_biblioteca"]] == [
        "Biblioteca Central Fictícia",
        "Biblioteca Setorial Fictícia",
    ]
    _sem_escrita(rotas)
    res = await S.solicitar_emprestimo_entre_bibliotecas(
        "algoritmos", id_titulo="1001", biblioteca_origem="Inexistente"
    )
    assert "Nenhum exemplar" in res["problemas"][0]
    _sem_escrita(rotas)


async def test_eeb_confirmado(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        S.solicitar_emprestimo_entre_bibliotecas,
        "algoritmos",
        id_titulo="1002",
        biblioteca_origem="Setorial",
        observacao="Para estudo",
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    (p1, d1), (p2, d2) = rotas.escritas
    assert p1 == ACERVO_PATH and d1["idTitulo"] == "1002"
    assert p2 == EEB_FORM_PATH
    assert d2[f"{FS}:origem"] == "902" and d2[f"{FS}:obs"] == "Para estudo"
    assert d2[f"{FS}:solicitar"] == "Solicitar Empréstimo" and f"{FS}:cancelar" not in d2


async def test_eeb_confirmado_campo_desconhecido_nao_envia(ambiente):
    rotas, _ = ambiente()
    rotas.eeb_form = form_eeb(
        '<tr><th class="obrigatorio">Telefone:</th><td><input name="x:fone" /></td></tr>'
    )
    res = await confirmar(
        S.solicitar_emprestimo_entre_bibliotecas,
        "algoritmos",
        id_titulo="1001",
        biblioteca_origem="Central",
    )
    assert res["enviado"] is False and "Telefone" in res["erro"]
    assert [p for p, _ in rotas.escritas] == [ACERVO_PATH]  # só o "Selecionar"


async def test_eeb_validacao(ambiente):
    ambiente()
    assert "Campo inválido" in (await S.solicitar_emprestimo_entre_bibliotecas("x", "isbn"))["erro"]
    assert "2 caracteres" in (await S.solicitar_emprestimo_entre_bibliotecas(" a "))["erro"]


# ----------------------------------------------------------------------------- compra de livros


async def test_solicitacoes_compra_livros(ambiente):
    rotas, _ = ambiente()
    rotas.sipac_lista = sipac_lista(LINHA_REQ)
    res = await S.solicitacoes_compra_livros()
    assert res["requisicoes"][0]["status"] == "CADASTRADA"
    assert res["livros_atendidos"] == []
    assert "Não existem materiais informacionais atendidos." in res["mensagens"]
    assert rotas.consultas[0][1]["tipoMaterialInformacional"] == "1"
    _sem_escrita(rotas)


async def test_compra_previa(ambiente):
    rotas, _ = ambiente()
    res = await S.solicitar_compra_livro("Livro fictício", "Autor Ficticio", quantidade=2)
    assert res["enviado"] is False and res["problemas"] == []
    assert res["previa"]["livro"]["quantidade"] == 2
    assert res["previa"]["material"] == "nacional"
    _sem_escrita(rotas)
    res = await S.solicitar_compra_livro(" ", "", quantidade=0, confirmar=True)
    assert "título e autor" in res["erro"] and "pelo menos 1" in res["erro"]
    _sem_escrita(rotas)


async def test_compra_confirmada_percorre_assistente(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        S.solicitar_compra_livro,
        "Livro fictício",
        "Autor Ficticio",
        editora="Editora X",
        justificativa="Bibliografia básica",
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    acoes = [d.get("acao") for _, d in rotas.escritas]
    assert acoes == ["400", "401", "405"]  # Continuar, Adicionar, Gravar e Enviar
    assert rotas.escritas[0][1]["tipoNacionalidade"] == "N"
    item = rotas.escritas[1][1]
    assert item["material.titulo"] == "Livro fictício" and item["material.qtd"] == "1"
    assert item["material.justificativa"] == "Bibliografia básica"


async def test_compra_confirmada_falta_obrigatorio(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        S.solicitar_compra_livro, "Livro fictício", "Autor Ficticio", importado=True
    )
    assert res["enviado"] is False and "Justificativa" in res["erro"]
    assert [d.get("acao") for _, d in rotas.escritas] == ["400"]  # parou no passo 2
    assert rotas.escritas[0][1]["tipoNacionalidade"] == "I"


async def test_compra_sem_opcao_de_cadastro(ambiente):
    rotas, _ = ambiente()
    rotas.sipac_lista = sipac_lista().replace("Cadastrar Nova Requisição", "Outra coisa")
    res = await S.solicitar_compra_livro("Livro", "Autor", confirmar=True)
    assert "Cadastrar Nova Requisição" in res["erro"]
    _sem_escrita(rotas)


async def test_nunca_clica_em_cadastro_da_biblioteca(ambiente):
    rotas, _ = ambiente()
    await S.interesses_dsi()
    await S.minhas_fichas_catalograficas()
    await S.emprestimos_entre_bibliotecas()
    await S.solicitacoes_compra_livros()
    assert not any(p == PORTAL_PATH for p, _ in rotas.escritas)


async def test_previas_nunca_chamam_escrever(ambiente, monkeypatch, tmp_path):
    """As prévias só consultam: o único ponto de escrita do módulo nunca é chamado."""
    ambiente()

    async def proibido(*a, **kw):
        raise AssertionError("prévia não pode escrever")

    monkeypatch.setattr(S, "_escrever", proibido)
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF")
    resultados = [
        await S.cadastrar_interesse_dsi(assuntos=["Computação"], informativo_novas_aquisicoes=True),
        await S.solicitar_ficha_catalografica(**DADOS_FICHA, arquivo=str(arq)),
        await S.solicitar_emprestimo_entre_bibliotecas("algoritmos", id_titulo="1001"),
        await S.solicitar_compra_livro("Livro", "Autor"),
    ]
    for res in resultados:
        assert "erro" not in res, res
        assert res.get("executado", res.get("enviado")) is False
        assert res["problemas"] == []


async def test_falha_http_na_escrita_e_resultado_incerto(ambiente, tmp_path):
    """Timeout DURANTE o envio: a solicitação pode ter sido registrada; não repetir."""
    rotas, _ = ambiente()

    def cai(req: httpx.Request, dados: dict):
        if req.url.path == FICHA_FORM_PATH and req.method == "POST":
            raise httpx.ReadTimeout("lento", request=req)

    app._client = make_client(FakeSigaa(rotas=[cai, rotas]))
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF")
    dados = {**DADOS_FICHA, "orientadores": ["Prof. Ficticio"], "palavras_chave": ["a", "b", "c"]}
    res = await confirmar(S.solicitar_ficha_catalografica, **dados, arquivo=str(arq))
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "NÃO repita" in res["erro"]
    assert "minhas_fichas_catalograficas(atualizar=true)" in res["erro"]


def _pedidos(arq: str) -> list[tuple]:
    return [
        (S.cadastrar_interesse_dsi, (), {"assuntos": ["Computação móvel"]}, "executado"),
        (S.solicitar_ficha_catalografica, (), {**DADOS_FICHA, "arquivo": arq}, "enviado"),
        (
            S.solicitar_emprestimo_entre_bibliotecas,
            ("algoritmos",),
            {"id_titulo": "1001", "biblioteca_origem": "Central"},
            "enviado",
        ),
        (S.solicitar_compra_livro, ("Livro fictício", "Autor Ficticio"), {}, "enviado"),
    ]


async def test_confirmar_sem_token_ou_com_token_alheio_nao_envia(ambiente, tmp_path):
    """confirmar=true sem token (ou com token de outros parâmetros) NUNCA escreve: devolve a
    prévia de novo, com um token novo."""
    rotas, _ = ambiente()
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF-1.4 ficticio")
    alheio = "1.ab.cd"  # formato válido, assinatura errada; depois, o token de outra ferramenta
    for ferramenta, args, kw, chave in _pedidos(str(arq)):
        res = await ferramenta(*args, **kw, confirmar=True)
        assert res[chave] is False and "falta o token_confirmacao" in res["erro"], res
        assert res["token_confirmacao"] and "previa" in res
        novo = res["token_confirmacao"]
        res = await ferramenta(*args, **kw, confirmar=True, token_confirmacao=alheio)
        assert res[chave] is False and "não corresponde" in res["erro"]
        alheio = novo
    _sem_escrita(rotas)


async def test_token_amarrado_ao_conteudo_do_arquivo(ambiente, tmp_path):
    rotas, _ = ambiente()
    arq = tmp_path / "tcc.pdf"
    arq.write_bytes(b"%PDF-1.4 ficticio")
    previa = await S.solicitar_ficha_catalografica(**DADOS_FICHA, arquivo=str(arq))
    arq.write_bytes(b"%PDF-1.4 outro conteudo")  # trocado depois da prévia
    res = await S.solicitar_ficha_catalografica(
        **DADOS_FICHA,
        arquivo=str(arq),
        confirmar=True,
        token_confirmacao=previa["token_confirmacao"],
    )
    assert res["enviado"] is False and "parâmetros mudaram" in res["erro"]
    _sem_escrita(rotas)


async def test_ficha_recusa_arquivo_sensivel(ambiente, tmp_path):
    """Upload passa por ``uploads.preparar_upload``: arquivos ocultos/segredos viram problema."""
    rotas, _ = ambiente()
    segredo = tmp_path / ".env"
    segredo.write_text("SENHA=x")
    res = await S.solicitar_ficha_catalografica(**DADOS_FICHA, arquivo=str(segredo))
    assert res["token_confirmacao"] is None
    assert any("Por segurança" in p for p in res["problemas"])
    res = await S.solicitar_ficha_catalografica(
        **DADOS_FICHA, arquivo=str(tmp_path / "nao_existe.pdf")
    )
    assert any("não encontrado" in p for p in res["problemas"])
    _sem_escrita(rotas)
