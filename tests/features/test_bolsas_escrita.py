"""Escritas da assistência estudantil (bolsas_escrita): parsers e fluxos no FakeSigaa.

HTML SINTÉTICO com a estrutura das telas reais (iniciais) e dos JSPs públicos do SIGAA
(etapas seguintes): mesmas tags, classes e ids, conteúdo fictício. Nenhuma confirmação foi
feita no SIGAA real; a execução só é exercitada aqui.
"""

import json
import re
from datetime import datetime
from email.parser import BytesParser
from email.policy import default as politica_email

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import bolsas as b
from sigaa_mcp.features import bolsas_escrita as be
from sigaa_mcp.parsers import FUSO_SIGAA, soup_of

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .test_bolsas import ADESOES, MENU, _portal

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
DECL_PATH = "/sigaa/sae/DeclaracaoNaoAcumuloBolsas/declaracao.jsf"
DESB_PATH = "/sigaa/sae/desbloqueioAcessoRU/form.jsf"
SOLIC_PATH = "/sigaa/sae/BolsaAuxilio/solicitacao.jsf"
FORM_AUX_PATH = "/sigaa/sae/BolsaAuxilio/form.jsf"
RENOVAR_PATH = "/sigaa/sae/BolsaAuxilio/renovar_bolsa.jsf"
CU = "/sigaa/sae/cadastro_unico/adesao"
BUSCA_PATH = "/sigaa/graduacao/agregador_bolsa/busca.jsf"
INSCR_PATH = "/sigaa/graduacao/agregador_bolsa/inscricao_oportunidade.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
CPF_FICTICIO = "529.982.247-25"
MATRICULA_FICTICIA = "203099912345"
NOME_FICTICIO = "FULANA DE TAL EXEMPLO"


def _jsf(form: str, jid: str, extra: str = "") -> str:
    return (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{jid}':'{jid}'{extra}}},'');}}return false"
    )


def _pagina(titulo: str, corpo: str, msgs: str = "") -> str:
    return f"""<html><body>{LOGOFF}
<div id="painel-erros">{msgs}</div>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
{corpo}</body></html>"""


def _erros(*itens: str) -> str:
    return '<ul class="erros">' + "".join(f"<li>{i}</li>" for i in itens) + "</ul>"


def _info(*itens: str) -> str:
    return '<ul class="info">' + "".join(f"<li>{i}</li>" for i in itens) + "</ul>"


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _multipart(req: httpx.Request) -> tuple[dict[str, list[str]], dict[str, tuple[str, bytes]]]:
    """Campos de texto e arquivos (com conteúdo) de um POST multipart."""
    ct = req.headers["content-type"].encode()
    msg = BytesParser(policy=politica_email).parsebytes(
        b"Content-Type: " + ct + b"\r\n\r\n" + req.content
    )
    campos: dict[str, list[str]] = {}
    arquivos: dict[str, tuple[str, bytes]] = {}
    for parte in msg.iter_parts():
        nome = parte.get_param("name", header="content-disposition")
        arquivo = parte.get_param("filename", header="content-disposition")
        dados = parte.get_payload(decode=True) or b""
        if arquivo is not None:
            arquivos[nome] = (arquivo, dados)
        else:
            campos.setdefault(nome, []).append(dados.decode("iso-8859-1"))
    return campos, arquivos


def _campos(req: httpx.Request, dados: dict) -> dict:
    if req.headers.get("content-type", "").startswith("multipart/"):
        campos, _ = _multipart(req)
        return {k: v[0] if len(v) == 1 else v for k, v in campos.items()}
    return dados


# --------------------------------------------------------------------------- HTML sintético

CONFIRMACAO_DATA = """
<tr><th class="obrigatorio">Data de Nascimento:</th>
<td><input type="text" name="formConfirmacaoMatricula:Data" id="formConfirmacaoMatricula:Data"/>
</td></tr>"""


def _termo(confirmacao: str = CONFIRMACAO_DATA) -> str:
    return _pagina(
        "Assinar Termo",
        f"""
<form id="formConfirmacaoMatricula" name="formConfirmacaoMatricula" method="post"
 action="{DECL_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formConfirmacaoMatricula" value="formConfirmacaoMatricula"/>
<table class="table table-striped listagem"><caption>Assinar Termo</caption>
<tr><th class="tituloDecl"><b>TERMO DE COMPROMISSO</b></th></tr>
<tr><td class="corpoDecl"><div><br/> Pelo presente instrumento, a <b>UNIVERSIDADE FICTÍCIA</b>
 - UF, firma compromisso com o(a) discente: <b>{NOME_FICTICIO}</b>, matrícula n°
 <b>{MATRICULA_FICTICIA}</b>, CPF nº <b>{CPF_FICTICIO}</b>, cabendo observar:<br/><br/>
 I. Manter frequência regular mínima de 75%;<br/> II. Não acumular auxílios.<br/>
 <br/><center>Cidade Exemplo, 16 de Dezembro de 2030.</center></div></td></tr>
<tr class="no-hover"><td><div align="center"><div class="confirmaSenha">
<table align="center" class="subFormulario confirmacao"><caption>Confirme Seus Dados</caption>
<tbody>
<input type="hidden" name="formConfirmacaoMatricula:inputHiddenOpcaoExibir" value="1"/>
{confirmacao}
<tr><th class="obrigatorio">Senha: </th><td><input type="password"
 name="formConfirmacaoMatricula:senha" id="formConfirmacaoMatricula:senha"/></td></tr>
</tbody></table></div></div></td></tr>
<tfoot><tr><td align="center">
<input type="submit" name="formConfirmacaoMatricula:btnConfirmar" value="Confirmar"/>
<input type="submit" name="formConfirmacaoMatricula:btnCancelar" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/>
</form>""",
    )


def _desbloqueio(msgs: str = "") -> str:
    return _pagina(
        "Cadastrar Desbloqueio",
        f"""
<form id="form" name="form" method="post" action="{DESB_PATH}" enctype="multipart/form-data">
<input type="hidden" name="form" value="form"/>
<div class="infoAltRem"><img src="/sigaa/img/adicionar.gif"/>: Anexar Documento</div>
<table class="formulario"><caption>Dados da Solicitação</caption>
<tr><th class="obrigatorio">Período de Referência: </th><td><select name="form:j_id_1_5">
<option value="0">--SELECIONE--</option><option value="77" selected="selected">2030.2</option>
</select></td></tr>
<tr><th width="20%"><b> Discente Solicitante: </b></th><td> {NOME_FICTICIO} </td></tr>
<tr><th><b> Bolsa: </b></th><td>AUXÍLIO ALIMENTAÇÃO - CONTEMPLADO - CIDADE EXEMPLO</td></tr>
<tr><th class="obrigatorio"> Solicitação de Desbloqueio: </th><td>
<input type="text" name="form:dataInicio" id="form:dataInicio"/> a
<input type="text" name="form:dataFim" id="form:dataFim"/></td></tr>
<tr><th class="obrigatorio">Justificativa: </th><td colspan="5">
<textarea id="form:resultados" name="form:resultados" rows="10"></textarea></td></tr>
<tr><th> Documento: </th><td>
<input type="file" id="form:uploadArquivo" name="form:uploadArquivo"/>
<a href="#" id="form:btAnexarArquivo" title="Anexar Documento"
 onclick="{_jsf("form", "form:btAnexarArquivo")}"><img src="/sigaa/img/adicionar.gif"/></a>
</td></tr>
<tfoot><tr><td colspan="6">
<input type="submit" id="form:submeter" name="form:submeter" value="Cadastrar"/>
<input type="submit" id="form:cancelarOperacao" name="form:cancelarOperacao" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7"/>
</form>""",
        msgs,
    )


ACOMPANHAR_DESBLOQUEIO = _pagina(
    "Solicitações de desbloqueio de Acesso ao RU",
    f"""<form id="form" name="form" method="post" action="/sigaa/sae/x.jsf">
<table class="listagem"><caption> Solicitações de Desbloqueio do RU </caption>
<thead><tr><th>Ano-Período</th><th>Nome do Discente</th>
<th>Data de Cadastro da solicitação</th><th>Status da Solicitação</th>
<th>Período de Desbloqueio Solicitado</th></tr></thead>
<tr class="linhaPar"><td>2030.2</td><td>{NOME_FICTICIO}</td><td>16/12/2030</td>
<td>CADASTRADA</td><td>20/12/2030 a 10/01/2031</td></tr></table></form>""",
)


def _tela_auxilio(inicio: str = "01/12/2030", fim: str = "31/12/2030") -> str:
    return _pagina(
        "Solicitação de Bolsa Auxílio",
        f"""
<form id="formAviso" name="formAviso" method="post" action="{SOLIC_PATH}"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formAviso" value="formAviso"/>
<div class="descricaoOperacao"><div align="center"><b>POR FAVOR, LEIA AS INSTRUÇÕES</b></div>
<p>Instruções fictícias do edital.</p></div>
<table align="center" class="listagem" width="350"><caption class="listagem">PERÍODOS DE
 INSCRIÇÃO</caption><thead><tr><td><b>Tipo da Bolsa</b></td><td> </td>
<td><b>Início</b></td><td> </td><td><b>Fim</b></td><td> </td><td><b>Hora término</b></td>
<td> </td><td><b>Município</b></td><td> </td><td><b>Discentes permitidos</b></td></tr></thead>
<tr><td>AUXILIO EXEMPLO</td><td> </td><td>{inicio} </td><td> </td><td>{fim} </td><td> </td>
<td> 00:00 </td><td> </td><td>CIDADE EXEMPLO</td><td> </td><td>Discentes veteranos</td></tr>
</table>
<table class="subFormulario" style="width: 100%"><caption class="listagem">Dados da
 Solicitação</caption>
<tr><td style="width:20%;">  </td></tr>
<tr><th class="obrigatorio" scope="row">Ano e Período da Solicitação:</th><td>
<select name="formAviso:j_id_jsp_1_7" size="1"><option selected="selected" value="901">2030.2
</option></select></td></tr>
<tr><th class="obrigatorio" scope="row">Tipo de Bolsa:</th><td>
<select name="formAviso:j_id_jsp_1_10" size="1"><option selected="selected" value="0">--
 SELECIONE -- </option><option value="12">AUXILIO EXEMPLO</option>
<option value="13">AUXILIO CRECHE</option></select></td></tr>
<tr id="formAviso:linhaTermoConcordancia"><th id="formAviso:j_15"><input
 id="formAviso:idTermoConcordancia" name="formAviso:idTermoConcordancia" type="checkbox"/></th>
<td id="formAviso:j_21"><label for="formAviso:idTermoConcordancia">
Eu li e compreendi as instruções e prazos informados acima.</label></td></tr>
<tfoot><tr><td colspan="2">
<input id="formAviso:cancelarOperacao" name="formAviso:cancelarOperacao" type="submit"
 value="Cancelar"/><input name="formAviso:j_id_jsp_1_24" type="submit"
 value="Continuar &gt;&gt;&gt;"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"/>
</form>""",
    )


def _form_auxilio(msgs: str = "", confirmar: str = "Cadastrar") -> str:
    return _pagina(
        "Solicitação de Bolsa Auxílio",
        f"""
<form id="form" name="form" method="post" action="{FORM_AUX_PATH}" enctype="multipart/form-data">
<input type="hidden" name="form" value="form"/>
<table class="formulario" id="tabela"><caption>Solicitação de Bolsa Auxílio</caption>
<tr><th><b>Matrícula: </b></th><td>{MATRICULA_FICTICIA}</td></tr>
<tr><th><b>CPF: </b></th><td>{CPF_FICTICIO}</td></tr>
<tr><td colspan="4" class="subFormulario">Dados da Solicitação</td></tr>
<tr><th><b>Tipo da Bolsa Auxílio: </b></th><td colspan="3">AUXILIO EXEMPLO</td></tr>
<tr><th class="obrigatorio"> Atividades Acadêmicas em Turnos Consecutivos: </th><td colspan="3">
<select id="form:turno" name="form:turno"><option value="">-- SELECIONE --</option>
<option value="1">APENAS UM TURNO</option><option value="2">DOIS TURNOS</option></select>
</td></tr>
<tr><th class="obrigatorio"> Meio de Transporte Utilizado: </th><td>
<select id="form:tranportes" name="form:tranportes" multiple="multiple" size="6">
<option value="1">ÔNIBUS</option><option value="2">BICICLETA</option>
<option value="3">A PÉ</option></select></td></tr>
<tr><td colspan="4" class="subFormulario">Documentos a serem enviados </td></tr>
<tr><td colspan="4"><table class="subFormulario" style="width: 100%">
<tr><th class="obrigatorio"> Tipo de Documento: </th><td>
<select id="form:tranportesaa" name="form:tranportesaa"><option value="0">-- SELECIONE --
</option><option value="31">COMPROVANTE DE RESIDÊNCIA</option>
<option value="32">COMPROVANTE DE RENDA</option></select></td></tr>
<tr><th class="obrigatorio"> Documento: </th><td>
<input id="form:uFile" name="form:uFile" type="file"/></td></tr>
<tfoot><tr><td colspan="2"><input id="form:btAnexarArqui" name="form:btAnexarArqui"
 type="submit" value="Anexar Arquivo"/></td></tr></tfoot></table></td></tr>
<tr><td colspan="4" class="subFormulario"><span class="obrigatorio"> Justificativa de
 Requerimento:</span></td></tr>
<tr><td colspan="4" align="center"><textarea id="form:justificativa" name="form:justificativa"
 cols="118" rows="10"></textarea><br/>Você pode digitar <input readonly="readonly" type="text"
 id="justificativa_count" size="4" value="50000"/> caracteres.</td></tr>
<tr><td colspan="4" class="subFormulario"> Selecionar os dias de alimentação: </td></tr>
<tr><td colspan="4"><div class="rich-panel" id="form:j_1"><div class="rich-panel-header">CAFÉ
</div><div class="rich-panel-body"><table id="form:cafe"><tr>
<td><input name="form:cafe" id="form:cafe:0" value="2" type="checkbox"/><label
 for="form:cafe:0"> Segunda</label></td>
<td><input name="form:cafe" id="form:cafe:1" value="3" type="checkbox"/><label
 for="form:cafe:1"> Terça</label></td></tr></table></div></div></td></tr>
<tfoot><tr><td colspan="4" align="center">
<input id="form:cadastrar" name="form:cadastrar" type="submit" value="{confirmar}"/>
<input id="form:voltar" name="form:voltar" type="submit" value="&lt;&lt; Voltar"/>
<input id="form:cancelarOperacao" name="form:cancelarOperacao" type="submit" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id9"/>
</form>""",
        msgs,
    )


COMPROVANTE = _pagina(
    "Comprovante de Solicitação",
    "<div><b>Número do Comprovante: <span id='comprovante'>2030000123</span></b></div>",
)

RENOVAVEIS = _pagina(
    "Buscar Bolsa Auxílio por Aluno",
    f"""
<div class="descricaoOperacao">Caro discente, nesta tela são listadas suas bolsas passíveis
 de renovação.</div>
<form id="form" name="form" method="post" action="{RENOVAR_PATH}">
<input type="hidden" name="form" value="form"/>
<table class="listagem" width="100"><caption> Bolsas Passíveis de Renovação </caption>
<thead><tr><th>Ano Período</th><th>Tipo Bolsa</th><th>Situação da Bolsa</th><th></th><th></th>
</tr></thead><tbody>
<tr class="linhaPar"><td>2030.1</td><td>AUXILIO ALIMENTACAO</td><td>BOLSA ATIVA</td>
<td><a href="#" id="form:j_1:solicitar-renovacao" onclick="{
        _jsf("form", "form:j_1:solicitar-renovacao", ",'id':'501','idCalendario':'9'")
    }"><img src="/sigaa/img/flag_green.png" title="Solicitar Renovação da Bolsa"/></a></td>
<td><a href="#" id="form:j_1:nao-solicitar-renovacao" onclick="if(confirm('Tem certeza?'))
 {_jsf("form", "form:j_1:nao-solicitar-renovacao", ",'id':'501'")}"><img
 src="/sigaa/img/flag_red.png" title="Não Solicitar Renovação da Bolsa"/></a></td></tr>
</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4"/>
</form>""",
)


def _form_cu(acao: str, corpo: str, botoes: str, multipart: bool = False) -> str:
    enc = "multipart/form-data" if multipart else "application/x-www-form-urlencoded"
    return f"""<form id="form" name="form" method="post" action="{CU}/{acao}" enctype="{enc}">
<input type="hidden" name="form" value="form"/>{corpo}{botoes}
<input type="hidden" name="javax.faces.ViewState" value="j_id{len(acao)}"/></form>"""


APRESENTACAO = _pagina(
    "Cadastro Único de Bolsistas &gt; Apresentação",
    '<div class="descricaoOperacao" style="text-align: justify;">A INSCRIÇÃO NO CADASTRO ÚNICO'
    " É A PORTA DE ENTRADA (texto fictício).</div>"
    + _form_cu(
        "aprensentacao_programa.jsf",
        """<table style="width:100%"><caption></caption><tbody align="center">
<tr><th scope="row"><input id="form:checkConcorda" name="form:checkConcorda" type="checkbox"/>
</th><td><label for="form:checkConcorda"><strong>Declaro que as informações prestadas neste
 cadastro são todas verdadeiras.</strong></label></td></tr>
<tr><td colspan="2">&nbsp;</td></tr>
<tr><th>&nbsp;</th><td style="text-align: left;">Ano/Período da Solicitação:
<select name="form:j_id_jsp_9_4" size="1"><option value="991">2031.1</option></select></td></tr>
<tr><td colspan="2">""",
        '<input type="submit" name="form:j_id_jsp_9_7" value="Continuar &gt;&gt;"/>'
        "</td></tr></tbody></table>",
    ),
)

PERFIL = _pagina(
    "Informe seu Perfil",
    _form_cu(
        "form_perfil.jsf",
        """<table class="formulario"><caption> Dados do perfil </caption>
<tr><td style="font-weight:bolder;">Descrição Pessoal:<span class="required"></span></td></tr>
<tr><td align="center"><textarea id="form:descricaoPessoal" name="form:descricaoPessoal">
Texto atual do perfil</textarea></td></tr>
<tr><td style="font-weight:bolder;">Áreas de Interesse:<span class="required"></span></td></tr>
<tr><td align="center"><textarea id="form:areasInteresse" name="form:areasInteresse">
Programação</textarea></td></tr>
<tr><td style="font-weight:bolder;">Currículo Lattes:</td></tr>
<tr><td align="center"><input type="text" id="form:curriculoLattes"
 name="form:curriculoLattes" value=""/></td></tr>
<tfoot><tr><td>""",
        '<input type="submit" id="form:gravar-perfil" name="form:gravar-perfil"'
        ' value="Gravar Perfil"/><input type="submit" id="form:cancelar" name="form:cancelar"'
        ' value="Cancelar"/></td></tr></tfoot></table>',
    ),
)

ENDERECO = _pagina(
    "Cadastro Único de Bolsistas &gt; Endereço da Família e Contatos",
    _form_cu(
        "form_endereco_familia.jsf",
        """<table class="visualizacao"><tbody><tr><th>CEP:</th><td>76000-000</td>
<th>Bairro:</th><td>CENTRO FICTÍCIO</td></tr></tbody></table>
<table width="100%"><tbody align="center"><tr><td><div class="descricaoOperacao">
O Endereço da Família e Contatos são diferentes do apresentado acima?
<table id="form:checkMesmaMoradia"><tr>
<td><input type="radio" name="form:checkMesmaMoradia" id="form:checkMesmaMoradia:0"
 value="true"/><label for="form:checkMesmaMoradia:0"> Sim</label></td>
<td><input type="radio" name="form:checkMesmaMoradia" id="form:checkMesmaMoradia:1"
 value="false" checked="checked"/><label for="form:checkMesmaMoradia:1"> Não</label></td>
</tr></table></div></td></tr>
<tr id="trPrimeiraTabela"><td>
<input type="submit" id="form:continuar" name="form:continuar" value="Continuar &gt;&gt;"/>
</td></tr></tbody></table>
<table id="tblEndereco" class="formulario"><caption>Endereço da Família e Contatos</caption>
<tbody>
<tr class="linhaCep"><th>CEP: <span class="required"></span></th><td colspan="5">
<input type="text" id="form:endCEP" name="form:endCEP" value=""/></td></tr>
<tr><th>Logradouro: <span class="required"></span></th><td colspan="4">
<select id="form:tipoLogradouro" name="form:tipoLogradouro"><option value="1">RUA</option>
<option value="2">AVENIDA</option></select>
<input type="text" id="form:logradouro" name="form:logradouro"/></td></tr>
<tr><th>N.&deg;:</th><td><input type="text" id="form:endNumero" name="form:endNumero"/></td>
<th>Bairro: <span class="required"></span></th><td><input type="text" id="form:endBairro"
 name="form:endBairro"/></td></tr>
<tr><th>Tel. Celular: <span class="required"></span></th><td>(<input type="text"
 id="form:telCelDDD" name="form:telCelDDD"/>) <input type="text" id="form:telCelNumero"
 name="form:telCelNumero"/></td></tr>
<tr><th> E-mail: <span class="required"></span></th><td><input type="text"
 id="form:emailAluno" name="form:emailAluno" value="pessoa@example.com"/></td></tr>
</tbody><tfoot><tr><td colspan="7">""",
        '<input type="submit" name="form:j_id_9" value="Continuar &gt;&gt;&gt;"/>'
        "</td></tr></tfoot></table>",
    ),
)


def _q_radio(i: int, opcoes: list[tuple[str, str]], marcado: str | None = None) -> str:
    nome = f"form:dataTableQuestionario:{i}:unicaEscolha"
    celulas = "".join(
        f'<tr><td><input type="radio" name="{nome}" id="{nome}:{k}" value="{v}"'
        + (' checked="checked"' if v == marcado else "")
        + f'/><label for="{nome}:{k}"> {t}</label></td></tr>'
        for k, (v, t) in enumerate(opcoes)
    )
    return f'<table id="{nome}">{celulas}</table>'


QUESTIONARIO = _pagina(
    "Cadastro Único",
    _form_cu(
        "form_questionario.jsf",
        f"""<table class="formulario"><caption>Adesão ao Cadastro Único</caption><tbody>
<tr><td class="subFormulario">Questionário Sócio Econômico</td></tr>
<tr><td><table id="form:dataTableQuestionario" class="dr-table rich-table"><tbody>
<tr class="linhaPar"><td class="dr-table-cell"><b> 1. Com quem você mora? </b>
<span class="required" style="font-size: small"></span>
<div class="rich-panel"><div class="rich-panel-body">
{_q_radio(0, [("11", "Com os pais"), ("12", "Sozinho(a)")], marcado="11")}
</div></div></td></tr>
<tr class="linhaImpar"><td class="dr-table-cell"><b> 2. Quais benefícios sua família
 recebe? </b><div class="rich-panel"><div class="rich-panel-body">
<table id="form:dataTableQuestionario:1:multiplaEscolha"><tr><td><input type="checkbox"
 name="form:dataTableQuestionario:1:multiplaEscolha"
 id="form:dataTableQuestionario:1:multiplaEscolha:0" value="21"/><label
 for="form:dataTableQuestionario:1:multiplaEscolha:0"> Nenhum</label></td></tr>
<tr><td><input type="checkbox" name="form:dataTableQuestionario:1:multiplaEscolha"
 id="form:dataTableQuestionario:1:multiplaEscolha:1" value="22"/><label
 for="form:dataTableQuestionario:1:multiplaEscolha:1"> Programa social</label></td></tr>
</table></div></div></td></tr>
<tr class="linhaPar"><td class="dr-table-cell"><b> 3. Quantas pessoas moram com você? </b>
<span class="required"></span><div class="rich-panel"><div class="rich-panel-body">
<input type="text" name="form:dataTableQuestionario:2:respostaNumerica" value=""/>
</div></div></td></tr></tbody></table></td></tr>
<tr><td class="subFormulario">Itens do conforto familiar</td></tr>
<tr><td><table id="form:itens-conforto"><tbody>
<tr class="linhaPar"><td style="text-align: right;">Geladeira</td><td><select
 name="form:itens-conforto:0:quantidade"><option value="0" selected="selected">Nenhum</option>
<option value="1">1</option><option value="2">2</option><option value="3">3</option>
</select></td></tr>
<tr class="linhaImpar"><td style="text-align: right;">Computador</td><td><select
 name="form:itens-conforto:1:quantidade"><option value="0" selected="selected">Nenhum</option>
<option value="1">1</option><option value="2">2</option><option value="3">3</option>
</select></td></tr></tbody></table></td></tr>
</tbody><tfoot><tr><td>""",
        '<input type="submit" name="form:cancelar" value="Cancelar"/>'
        '<input type="submit" name="form:continuar" value="Continuar &gt;&gt;"/>'
        "</td></tr></tfoot></table>",
        multipart=True,
    ),
)


def _grupo(msgs: str = "") -> str:
    return _pagina(
        "Cadastro Único",
        _form_cu(
            "grupo_familiar.jsf",
            """<table class="formulario"><caption>Adesão ao Cadastro Único</caption><tbody>
<tr><td><table class="subFormulario"><caption>Participantes da Renda Familiar</caption>
<tr><th class="obrigatorio">CPF:</th><td><input type="text" id="form:cpfParticipante"
 name="form:cpfParticipante"/></td></tr>
<tr><th class="obrigatorio">Nome:</th><td><input type="text" id="form:nomeParticipante"
 name="form:nomeParticipante"/></td></tr>
<tr><th class="obrigatorio">Ocupação:</th><td><input type="text" id="form:ocupacaoParticipante"
 name="form:ocupacaoParticipante"/></td></tr>
<tr><th class="obrigatorio">Valor da Renda Bruta:</th><td><input type="text"
 id="form:rendabrutaParticipante" name="form:rendabrutaParticipante"/></td></tr>
<tr><th class="obrigatorio">Sexo:</th><td><table id="form:sexo"><tr>
<td><input type="radio" name="form:sexo" id="form:sexo:0" value="M"/><label
 for="form:sexo:0">Masculino</label></td>
<td><input type="radio" name="form:sexo" id="form:sexo:1" value="F"/><label
 for="form:sexo:1">Feminino</label></td></tr></table></td></tr>
<tr><th class="obrigatorio">Grau de Parentesco:</th><td><select id="form:grauParentesco"
 name="form:grauParentesco"><option value="-1">-- SELECIONE --</option>
<option value="1">MÃE</option><option value="2">PAI</option></select></td></tr>
<tr><td colspan="2"><input type="submit" id="form:addParticipante" name="form:addParticipante"
 value="Adicionar Participante"/></td></tr></table></td></tr>
<tr><td><table class="listagem"><tr><td>PARTICIPANTE JÁ LISTADO FICTÍCIO</td>
<td>111.444.777-35</td></tr></table></td></tr>
<tr><td><table class="subFormulario">
<tr><th class="obrigatorio">Tipo de Comprovação:</th><td>
<table id="form:tipoComprovacaoDocumentoAuxilio"><tr>
<td><input type="radio" name="form:tipoComprovacaoDocumentoAuxilio"
 id="form:tipoComprovacaoDocumentoAuxilio:0" value="DISCENTE" checked="checked"/><label
 for="form:tipoComprovacaoDocumentoAuxilio:0">Discente</label></td>
<td><input type="radio" name="form:tipoComprovacaoDocumentoAuxilio"
 id="form:tipoComprovacaoDocumentoAuxilio:1" value="MEMBRO"/><label
 for="form:tipoComprovacaoDocumentoAuxilio:1">Membro do Grupo Familiar</label></td>
</tr></table></td></tr>
<tr><th class="obrigatorio">Tipo de Documento:</th><td><select id="form:tipoDocumento"
 name="form:tipoDocumento"><option value="0">-- SELECIONE --</option>
<option value="41">COMPROVANTE DE RENDA</option><option value="42">COMPROVANTE DE MATRÍCULA
</option></select></td></tr>
<tr><th class="obrigatorio">Descrição:</th><td><input type="text" id="form:descricaoDocumento"
 name="form:descricaoDocumento"/></td></tr>
<tr><th class="obrigatorio">Documento:</th><td><input type="file" id="form:documento"
 name="form:documento"/></td></tr>
<tr><td colspan="2"><input type="submit" id="form:AddDocumento" name="form:AddDocumento"
 value="Adicionar Documento"/></td></tr></table></td></tr>
</tbody><tfoot><tr><td>""",
            '<input type="submit" id="form:confirmar-inscricao" name="form:confirmar-inscricao"'
            ' value="Confirmar Inscrição"/></td></tr></tfoot></table>',
            multipart=True,
        ),
        msgs,
    )


def _oportunidades() -> str:
    def acoes(i: int) -> str:
        return (
            f'<td><a href="#" title="Detalhes do projeto" onclick="{_jsf("listagemResultado", f"listagemResultado:j_{i}:ver")}">'
            '<img src="v.gif"/></a>'
            f'<a href="#" title="Cadastrar Interesse" onclick="{_jsf("listagemResultado", f"listagemResultado:j_{i}:cadastrarInteresseParticipacao", ",'idOportunidade':'7" + str(i) + "'")}">'
            '<img src="a.png"/></a></td>'
        )

    return f"""<html><body>{LOGOFF}
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Vagas de Bolsas</h2>
<form id="busca" name="busca" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="busca" value="busca"/>
<select id="busca:tipo" name="busca:tipo"><option value="-1">-- SELECIONE --</option>
<option value="3">PESQUISA</option><option value="2">EXTENSÃO</option></select>
<input id="busca:buscaAnoAtividade" name="busca:buscaAnoAtividade" type="text" value="2030"/>
<input id="busca:btaoBuscar" name="busca:btaoBuscar" type="submit" value="Buscar"/>
<input type="hidden" name="javax.faces.ViewState" value="j_id6"/></form>
<form id="listagemResultado" name="listagemResultado" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="listagemResultado" value="listagemResultado"/>
<table class="listagem"><caption>Oportunidades encontradas(2)</caption>
<thead><tr><th> Descrição da Bolsa </th><th> Unidade </th><th> </th></tr></thead><tbody>
<tr><td class="responsavelBolsa" colspan="6"> DOCENTE FICTÍCIO: <small> 2 vaga(s)
 remunerada(s) </small></td></tr>
<tr class="linhaPar"><td> Projeto de IA fictício </td><td>DEX</td>{acoes(1)}</tr>
<tr class="linhaImpar"><td> Projeto de redes fictício </td><td>DEX</td>{acoes(2)}</tr>
</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id8"/></form></body></html>"""


INSCRICAO = _pagina(
    "Inscrição em Oportunidade",
    f"""<form id="formInscricao" name="formInscricao" method="post" action="{INSCR_PATH}">
<input type="hidden" name="formInscricao" value="formInscricao"/>
<table class="formulario"><caption>Inscrição em Oportunidade</caption>
<tr><td><b>Descrição Pessoal:</b><span class="obrigatorio"></span></td></tr>
<tr><td><textarea id="formInscricao:descricaoPessoal" name="formInscricao:descricaoPessoal">
Perfil atual</textarea></td></tr>
<tr><td><b>Áreas de Interesse:</b><span class="obrigatorio"></span></td></tr>
<tr><td><textarea id="formInscricao:areasInteresse" name="formInscricao:areasInteresse">
Redes</textarea></td></tr>
<tr><td><b>Currículo Lattes: </b><span class="obrigatorio"></span></td></tr>
<tr><td><input type="text" id="formInscricao:curriculoLattes"
 name="formInscricao:curriculoLattes" value="http://lattes.cnpq.br/0"/></td></tr>
<tr><td><b>Qualificações:</b><span class="obrigatorio"></span></td></tr>
<tr><td><textarea id="formInscricao:qualificacoes" name="formInscricao:qualificacoes">
</textarea></td></tr>
<tfoot><tr><td><input type="submit" id="formInscricao:inscreverse"
 name="formInscricao:inscreverse" value="Inscrever-se"/><input type="submit"
 id="formInscricao:cancelOperation" name="formInscricao:cancelOperation" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id11"/></form>""",
)

OPS_DESBLOQUEIO = (
    "Ops! Não é possível solicitar desbloqueio de acesso ao RU, pois o período de solicitação "
    "de desbloqueio ainda não foi definido."
)


# --------------------------------------------------------------------------- FakeSigaa


class Sae:
    """Estado do SIGAA falso da assistência estudantil."""

    def __init__(self, **paginas):
        # texto do menu -> HTML (ou Response) devolvido pelo clique no portal
        self.menu: dict[str, object] = {
            be.ASSINAR: _termo(),
            be.SOLICITAR_DESBLOQUEIO: _desbloqueio(),
            be.SOLICITAR_AUXILIO: _tela_auxilio(),
            be.RENOVAR: RENOVAVEIS,
            be.ADERIR: APRESENTACAO,
            b.CONSULTAR_ADESOES: ADESOES,
            b.OPORTUNIDADES: _oportunidades(),
        }
        self.menu.update(paginas)
        self.escritas: list[tuple[str, dict]] = []  # POSTs de escrita (sem os de navegação)
        self.arquivos: list[tuple[str, str, bytes]] = []
        self.timeout_em: str | None = None
        self.resposta_final: dict[str, str] = {}

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(_portal())
        if req.method != "POST":
            return None
        campos = _campos(req, dados)
        if req.headers.get("content-type", "").startswith("multipart/"):
            for nome, (arq, conteudo) in _multipart(req)[1].items():
                if arq:
                    self.arquivos.append((nome, arq, conteudo))
        if self.timeout_em and self.timeout_em in str(campos):
            raise httpx.ReadTimeout("lento", request=req)
        if path == PORTAL_PATH:
            for texto, pagina in self.menu.items():
                if f"form:{MENU[texto]}" in campos:
                    return pagina if isinstance(pagina, httpx.Response) else _html(pagina)
            return None
        if path == DECL_PATH and "formConfirmacaoMatricula:btnConfirmar" in campos:
            self.escritas.append((path, campos))
            return _html(_portal("Operação realizada com sucesso!"))
        if path == DESB_PATH:
            if "form:btAnexarArquivo" in campos:
                return _html(_desbloqueio(_info("Documento anexado com sucesso!")))
            if "form:submeter" in campos:
                self.escritas.append((path, campos))
                return _html(self.resposta_final.get("desbloqueio", ACOMPANHAR_DESBLOQUEIO))
        if path == SOLIC_PATH and "formAviso:j_id_jsp_1_24" in campos:
            if campos.get("formAviso:idTermoConcordancia") != "on":
                return _html(_tela_auxilio())
            return _html(_form_auxilio())
        if path == FORM_AUX_PATH:
            if "form:btAnexarArqui" in campos:
                return _html(_form_auxilio(_info("Arquivo Adicionado com Sucesso!")))
            if "form:cadastrar" in campos:
                self.escritas.append((path, campos))
                return _html(self.resposta_final.get("auxilio", COMPROVANTE))
        if path == RENOVAR_PATH:
            if any("nao-solicitar" in k for k in campos):
                raise AssertionError("'Não Solicitar Renovação' nunca pode ser clicado")
            if any("solicitar-renovacao" in k for k in campos):
                return _html(self.resposta_final.get("renovar", _form_auxilio(confirmar="Renovar")))
        if path.startswith(CU):
            return self._cadastro(path.rsplit("/", 1)[-1], campos)
        if path == BUSCA_PATH:
            if "busca:btaoBuscar" in campos:
                return _html(_oportunidades())
            if any(k.endswith("cadastrarInteresseParticipacao") for k in campos):
                return _html(INSCRICAO)
        if path == INSCR_PATH and "formInscricao:inscreverse" in campos:
            self.escritas.append((path, campos))
            return _html(_portal("Sua inscrição foi realizada com sucesso."))
        return None

    def _cadastro(self, pagina: str, campos: dict):
        self.escritas.append((pagina, campos))
        if pagina == "aprensentacao_programa.jsf":
            if campos.get("form:checkConcorda") != "on":
                return _html(
                    _pagina(
                        "x", "", _erros("Para continuar é necessário concordar com os termos.")
                    ).replace("</body>", APRESENTACAO.split("<body>", 1)[1])
                )
            return _html(PERFIL)
        if pagina == "form_perfil.jsf":
            return _html(ENDERECO)
        if pagina == "form_endereco_familia.jsf":
            return _html(QUESTIONARIO)
        if pagina == "form_questionario.jsf":
            if not campos.get("form:dataTableQuestionario:2:respostaNumerica"):
                return _html(
                    QUESTIONARIO.replace("<h2>", _erros("Pergunta 3: obrigatória.") + "<h2>")
                )
            return _html(_grupo())
        if pagina == "grupo_familiar.jsf":
            if "form:addParticipante" in campos:
                return _html(
                    _grupo(_info("Participante de renda familiar adicionado com sucesso."))
                )
            if "form:AddDocumento" in campos:
                return _html(_grupo(_info("Documento adicionado com sucesso!")))
            if "form:confirmar-inscricao" in campos:
                return _html(
                    _portal(
                        "Adesão ao Cadastro Único efetuada com sucesso. Agora é possível "
                        "inscrever-se em processos seletivos de bolsas."
                    )
                )
        return None


@pytest.fixture
def sae(monkeypatch):
    estado = Sae()
    fake = FakeSigaa(rotas=[estado])
    estado.fake = fake
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("bolsas")
    yield estado
    app.invalidar_cache("bolsas")


@pytest.fixture
def arquivos(tmp_path):
    pasta = tmp_path / "docs"
    pasta.mkdir()
    pdf = pasta / "comprovante renda.pdf"
    pdf.write_bytes(b"%PDF-1.4 ficticio")
    exe = pasta / "programa.exe"
    exe.write_bytes(b"MZ")
    vazio = pasta / "vazio.pdf"
    vazio.write_bytes(b"")
    oculto = pasta / ".segredo.pdf"
    oculto.write_bytes(b"%PDF")
    return {"pdf": str(pdf), "exe": str(exe), "vazio": str(vazio), "oculto": str(oculto)}


def _sem_dados_pessoais(obj) -> None:
    texto = json.dumps(sem_token(obj), ensure_ascii=False)
    assert CPF_FICTICIO not in texto and "52998224725" not in texto
    assert MATRICULA_FICTICIA not in texto and NOME_FICTICIO not in texto
    assert "111.444.777-35" not in texto and "PARTICIPANTE JÁ LISTADO" not in texto


# --------------------------------------------------------------------------- unitários: formulário


def _form(html: str):
    return soup_of(html).find("form", id="form")


def test_ler_campos_formulario_auxilio():
    campos = {c.rotulo: c for c in be.ler_campos(_form(_form_auxilio()))}
    assert set(campos) == {
        "Atividades Acadêmicas em Turnos Consecutivos",
        "Meio de Transporte Utilizado",
        "Tipo de Documento",
        "Documento",
        "Justificativa de Requerimento",
        "CAFÉ",
    }
    turno = campos["Atividades Acadêmicas em Turnos Consecutivos"]
    assert (turno.tipo, turno.obrigatorio, turno.secao) == ("selecao", True, "Dados da Solicitação")
    assert [t for _, t in turno.opcoes] == ["APENAS UM TURNO", "DOIS TURNOS"]
    assert campos["Meio de Transporte Utilizado"].tipo == "multipla"
    just = campos["Justificativa de Requerimento"]
    assert (just.tipo, just.obrigatorio) == ("area", True)
    cafe = campos["CAFÉ"]
    assert cafe.tipo == "caixas" and [t for _, t in cafe.opcoes] == ["Segunda", "Terça"]
    assert campos["Documento"].tipo == "arquivo"
    # dados pessoais exibidos como texto nunca viram campo
    assert not any("cpf" in r.casefold() or "matr" in r.casefold() for r in campos)


def test_ler_campos_questionario_conforto_e_rotulos_repetidos():
    campos = be.ler_campos(_form(QUESTIONARIO))
    rotulos = [c.rotulo for c in campos]
    assert rotulos == [
        "1. Com quem você mora?",
        "2. Quais benefícios sua família recebe?",
        "3. Quantas pessoas moram com você?",
        "Geladeira",
        "Computador",
    ]
    q1, q2, q3, geladeira, _ = campos
    assert (q1.tipo, q1.obrigatorio, q1.preenchido) == ("radio", True, True)
    assert (q2.tipo, q2.obrigatorio) == ("caixas", False)
    assert q3.obrigatorio and not q3.preenchido
    assert geladeira.secao == "Itens do conforto familiar"
    assert [t for _, t in geladeira.opcoes] == ["Nenhum", "1", "2", "3"]
    end = [c.rotulo for c in be.ler_campos(_form(ENDERECO))]
    assert end == [
        "O Endereço da Família e Contatos são diferentes do apresentado acima?",
        "CEP",
        "Logradouro (tipoLogradouro)",
        "Logradouro (logradouro)",
        "N.°",
        "Bairro",
        "Tel. Celular (telCelDDD)",
        "Tel. Celular (telCelNumero)",
        "E-mail",
    ]
    # os rótulos do endereço batem com os conhecidos dos fontes públicos (validação na prévia)
    assert all(not be.validar_respostas_cadastro({"endereco": {r: "x"}}) for r in end)
    assert [c.rotulo for c in be.ler_campos(_form(PERFIL))] == be.ROTULOS_PERFIL


def test_publico_nao_expoe_valores_nem_opcoes_pessoais():
    campos = {c.rotulo: c for c in be.ler_campos(_form(_grupo()))}
    assert campos["CPF"].sensivel and campos["Nome"].sensivel
    assert campos["Grau de Parentesco"].publico()["opcoes"] == ["MÃE", "PAI"]
    membro = be.Campo("Membro do Grupo Familiar", "x", "selecao", opcoes=[("1", "MÃE FULANA")])
    assert membro.sensivel and "opcoes" not in membro.publico()
    publico = json.dumps([c.publico() for c in campos.values()], ensure_ascii=False)
    assert "pessoa@example.com" not in json.dumps(
        [c.publico() for c in be.ler_campos(_form(ENDERECO))]
    )
    assert "111.444.777-35" not in publico


def test_casar_campo_e_preencher():
    campos = be.ler_campos(_form(QUESTIONARIO))
    assert be.casar_campo(campos, "3")[0].rotulo.startswith("3.")
    assert be.casar_campo(campos, "com quem voce mora")[0].rotulo.startswith("1.")
    assert be.casar_campo(campos, "computador")[0].rotulo == "Computador"
    assert be.casar_campo(campos, "Renda per capita")[1].startswith("Campo desconhecido")
    data: dict = {}
    probs = be.preencher(
        data,
        campos,
        {"1": "sozinho", "2": ["programa social"], "3": 4, "Geladeira": "2", "Computador": "9"},
    )
    assert data["form:dataTableQuestionario:0:unicaEscolha"] == "12"
    assert data["form:dataTableQuestionario:1:multiplaEscolha"] == ["22"]
    assert data["form:dataTableQuestionario:2:respostaNumerica"] == "4"
    assert data["form:itens-conforto:0:quantidade"] == "2"
    assert probs == [
        "A resposta de 'Computador' não corresponde a nenhuma opção. Opções: Nenhum; 1; 2; 3"
    ]
    # opção inexistente em campo pessoal: não lista opções nem ecoa o valor
    membro = be.Campo("Membro do Grupo Familiar", "x", "selecao", opcoes=[("1", "MÃE FULANA")])
    probs = be.preencher({}, [membro], {"Membro": "valor-secreto"})
    assert probs == ["A resposta de 'Membro do Grupo Familiar' não corresponde a nenhuma opção."]
    probs = be.preencher({}, be.ler_campos(_form(_grupo())), {"Grau": "valor-secreto"})
    assert probs[0].endswith("Opções: MÃE; PAI") and "valor-secreto" not in probs[0]
    amb = be.casar_campo(be.ler_campos(_form(ENDERECO)), "Logradouro")[1]
    assert "vários campos" in amb


def test_faltando_e_marcar():
    campos = be.ler_campos(_form(_form_auxilio()))
    data = {}
    assert be.faltando(campos, data) == [
        "Atividades Acadêmicas em Turnos Consecutivos",
        "Meio de Transporte Utilizado",
        "Tipo de Documento",
        "Justificativa de Requerimento",
    ]
    termo = be.ler_campos(soup_of(_tela_auxilio()).find("form"))
    marcar = next(c for c in termo if c.tipo == "marcar")
    data = {}
    assert be.preencher(data, termo, {marcar.rotulo: True}) == []
    assert data[marcar.nome] == "on"
    be.preencher(data, termo, {marcar.rotulo: "não"})
    assert marcar.nome not in data


# --------------------------------------------------------------------------- unitários: telas


def test_parse_termo_omite_nome_matricula_e_cpf():
    t = be.parse_termo_bolsista(_termo())
    assert t.titulo == "TERMO DE COMPROMISSO"
    assert "discente: [seu nome], matrícula n° [sua matrícula], CPF nº [seu CPF]" in t.texto
    assert "UNIVERSIDADE FICTÍCIA" in t.texto and "I. Manter frequência" in t.texto
    assert NOME_FICTICIO not in t.texto and CPF_FICTICIO not in t.texto
    assert MATRICULA_FICTICIA not in t.texto
    assert [c.tipo for c in t.confirmacao] == ["data_nascimento", "senha"]
    assert t.botao == ("formConfirmacaoMatricula:btnConfirmar", "Confirmar")


def test_tela_auxilio_e_periodo_de_inscricao():
    tela = be.parse_tela_auxilio(_tela_auxilio())
    assert tela.ano_periodo == "2030.2"
    assert tela.tipos == [("12", "AUXILIO EXEMPLO"), ("13", "AUXILIO CRECHE")]
    assert tela.termo.startswith("Eu li e compreendi")
    assert tela.periodos_inscricao[0]["Tipo da Bolsa"] == "AUXILIO EXEMPLO"
    dentro = datetime(2030, 12, 31, 20, 0, tzinfo=FUSO_SIGAA)
    fora = datetime(2031, 1, 1, 0, 1, tzinfo=FUSO_SIGAA)
    assert be.problemas_tipo(tela, "exemplo", dentro) == (("12", "AUXILIO EXEMPLO"), [])
    _, probs = be.problemas_tipo(tela, "auxilio exemplo", fora)
    assert probs and probs[0].startswith("Fora do período de inscrição de 'AUXILIO EXEMPLO'")
    # tipo sem linha na tabela: o SIGAA decide no "Continuar"
    assert be.problemas_tipo(tela, "creche", fora)[1] == []
    _, probs = be.problemas_tipo(tela, "moradia", dentro)
    assert probs[0].startswith("Tipo de bolsa 'moradia' não disponível")
    _, probs = be.problemas_tipo(tela, "auxilio", dentro)
    assert "vários tipos" in probs[0]
    sem = _tela_auxilio().replace(
        '<div class="descricaoOperacao">',
        '<div align="center" style="color: red"><b>Ainda não foram cadastrados períodos de '
        "solicitação para bolsas auxílio no seu nível de ensino no ano selecionado.</b></div>"
        '<div class="descricaoOperacao">',
    )
    assert be.problemas_tipo(be.parse_tela_auxilio(sem), "exemplo")[1][0].startswith(
        "Fora do período: Ainda não foram cadastrados"
    )


def test_parse_formulario_auxilio_e_desbloqueio():
    f = be.parse_formulario_auxilio(_form_auxilio())
    assert f.tipo_bolsa == "AUXILIO EXEMPLO"
    assert f.campo_arquivo == "form:uFile" and f.campo_tipo_documento == "form:tranportesaa"
    assert [t for _, t in f.tipos_documento] == [
        "COMPROVANTE DE RESIDÊNCIA",
        "COMPROVANTE DE RENDA",
    ]
    assert f.botao_anexar == ("form:btAnexarArqui", "Anexar Arquivo")
    assert f.botao_enviar == ("form:cadastrar", "Cadastrar")
    assert "Tipo de Documento" not in [c.rotulo for c in f.campos]
    d = be.parse_formulario_desbloqueio(_desbloqueio())
    assert d.periodo == "2030.2"
    assert d.bolsas == ["AUXÍLIO ALIMENTAÇÃO - CONTEMPLADO - CIDADE EXEMPLO"]
    assert (d.campo_inicio, d.campo_fim, d.campo_justificativa, d.campo_arquivo) == (
        "form:dataInicio",
        "form:dataFim",
        "form:resultados",
        "form:uploadArquivo",
    )
    assert d.botao_enviar == ("form:submeter", "Cadastrar") and d.link_anexar is not None
    assert be.resultado_desbloqueio(ACOMPANHAR_DESBLOQUEIO)["confirmado"] is True
    assert be.resultado_auxilio(COMPROVANTE)["confirmado"] is True


def test_bolsas_renovaveis_nunca_guarda_nao_solicitar():
    (bolsa,) = be.parse_bolsas_renovaveis(RENOVAVEIS)
    assert bolsa.descricao() == "2030.1 - AUXILIO ALIMENTACAO - BOLSA ATIVA"
    assert "solicitar-renovacao" in bolsa.link["id"] and "nao-" not in bolsa.link["id"]
    assert be.escolher_bolsa([bolsa], "alimentacao 2030.1")[0] is bolsa
    assert "não está entre" in be.escolher_bolsa([bolsa], "moradia")[1]


def test_validar_respostas_cadastro_e_etapas():
    assert be.validar_respostas_cadastro({"perfil": {"Descrição Pessoal": "x"}}) == []
    probs = be.validar_respostas_cadastro(
        {
            "saude": {},
            "perfil": {"Hobbies": "x"},
            "grupo_familiar": [{"Nome": "Mãe"}, {"CPF": "123", "Altura": "1"}],
        }
    )
    assert probs[0].startswith("Seção desconhecida em 'respostas': 'saude'")
    assert any("Campo desconhecido: 'Hobbies'" in p for p in probs)
    assert "Participante 1: falta o CPF." in probs
    assert "Participante 2: CPF inválido." in probs
    assert any(p.startswith("Participante 2: Campo desconhecido: 'Altura'") for p in probs)
    assert be.validar_respostas_cadastro("texto")[0].startswith("'respostas' deve ser")
    assert [be.etapa_cadastro(h) for h in (APRESENTACAO, PERFIL, ENDERECO, QUESTIONARIO)] == [
        "apresentacao",
        "perfil",
        "endereco",
        "questionario",
    ]
    assert be.etapa_cadastro(_grupo()) == "grupo_familiar"
    assert be.etapa_cadastro(_portal()) is None


def test_apresentacao_e_oportunidade():
    ap = be.parse_apresentacao(APRESENTACAO)
    assert ap["periodos"] == ["2031.1"] and ap["periodo_selecionado"] == "2031.1"
    assert ap["termo"].startswith("Declaro que as informações")
    assert ap["texto_informativo"].startswith("A INSCRIÇÃO NO CADASTRO ÚNICO")
    info, link, prob = be.achar_oportunidade(_oportunidades(), "redes")
    assert prob is None and info["titulo"] == "Projeto de redes fictício"
    assert info["responsavel"] == "DOCENTE FICTÍCIO" and "cadastrarInteresse" in link["onclick"]
    assert "várias" in be.achar_oportunidade(_oportunidades(), "projeto")[2]
    assert "não encontrada" in be.achar_oportunidade(_oportunidades(), "química")[2]


def test_mascarar_cpf_na_previa():
    previa = be._previa_respostas({"grupo_familiar": [{"CPF": CPF_FICTICIO, "Nome": "Mãe"}]})
    assert previa == {"grupo_familiar": [{"CPF": "***.***.***-25", "Nome": "Mãe"}]}


# --------------------------------------------------------------------------- integração: declaração


async def test_assinar_previa_mostra_texto_sem_dados_pessoais(sae):
    r = await be.assinar_declaracao_bolsista(data_nascimento="01/02/2003")
    assert r["assinado"] is False and r["problemas"] == [] and r["token_confirmacao"]
    assert r["previa"]["declaracao"] == "TERMO DE COMPROMISSO"
    assert "[seu nome]" in r["previa"]["texto"]
    assert r["previa"]["confirmacao_pedida_pelo_sigaa"] == ["Data de Nascimento", "Senha"]
    assert "COMPROMISSO OFICIAL" in r["aviso"]
    assert sae.escritas == []
    _sem_dados_pessoais(r)
    assert "01/02/2003" not in json.dumps(sem_token(r))


async def test_assinar_sem_token_nao_envia(sae):
    r = await be.assinar_declaracao_bolsista(data_nascimento="01/02/2003", confirmar=True)
    assert r["assinado"] is False and r["erro"].startswith("NADA foi feito")
    assert sae.escritas == []


async def test_assinar_confirmado(sae):
    r = await confirmar(be.assinar_declaracao_bolsista, data_nascimento="1/2/2003")
    assert r["assinado"] is True and r["confirmado_pelo_sigaa"] is True
    ((_, corpo),) = sae.escritas
    assert corpo["formConfirmacaoMatricula:senha"] == "certa"
    assert corpo["formConfirmacaoMatricula:Data"] == "01/02/2003"
    assert corpo["formConfirmacaoMatricula:btnConfirmar"] == "Confirmar"


async def test_assinar_problemas_sem_data_e_declaracao_errada(sae):
    r = await be.assinar_declaracao_bolsista(declaracao="não acúmulo de bolsas")
    assert r["token_confirmacao"] is None
    assert any("Data de Nascimento" in p for p in r["problemas"])
    assert any("não corresponde a 'não acúmulo de bolsas'" in p for p in r["problemas"])
    r = await confirmar(be.assinar_declaracao_bolsista)
    assert r["assinado"] is False and "erro" in r
    assert sae.escritas == []


async def test_assinar_ja_assinada_volta_ao_portal(sae):
    sae.menu[be.ASSINAR] = _portal(
        "Ops! Caro discente, você já preencheu a declaração de não acúmulo de bolsas em 2030.2."
    )
    r = await be.assinar_declaracao_bolsista()
    assert r["token_confirmacao"] is None
    assert "já preencheu a declaração" in r["problemas"][0]


async def test_assinar_timeout_resultado_incerto(sae):
    sae.timeout_em = "btnConfirmar"
    r = await confirmar(be.assinar_declaracao_bolsista, data_nascimento="01/02/2003")
    assert r["assinado"] is None and r["resultado_incerto"] is True
    assert "declaracao_bolsista(atualizar=true)" in r["erro"]


# --------------------------------------------------------------------------- integração: RU


async def test_desbloqueio_fora_do_periodo(sae):
    sae.menu[be.SOLICITAR_DESBLOQUEIO] = _portal(OPS_DESBLOQUEIO)
    r = await be.solicitar_desbloqueio_ru("Recesso", "20/12/2030", "10/01/2031")
    assert r["token_confirmacao"] is None
    assert r["problemas"] == ["O SIGAA não abriu a solicitação: " + OPS_DESBLOQUEIO]


async def test_desbloqueio_previa_e_validacoes(sae, arquivos):
    r = await be.solicitar_desbloqueio_ru(None, "31/02/2030", "01/01/2030", [arquivos["exe"]])
    assert r["token_confirmacao"] is None
    assert "Informe a justificativa (obrigatória no SIGAA)." in r["problemas"]
    assert "data_inicio inválida; use dd/mm/aaaa." in r["problemas"]
    assert any("só aceita anexos" in p for p in r["problemas"])
    r = await be.solicitar_desbloqueio_ru("Recesso", "20/12/2030", "10/01/2031", [arquivos["pdf"]])
    assert r["problemas"] == [] and r["token_confirmacao"]
    assert r["previa"]["periodo_referencia"] == "2030.2"
    assert r["previa"]["bolsas_que_dao_direito"] == [
        "AUXÍLIO ALIMENTAÇÃO - CONTEMPLADO - CIDADE EXEMPLO"
    ]
    assert r["previa"]["documentos"] == [
        {"tipo": None, "arquivo": "comprovante renda.pdf", "tamanho_bytes": 17}
    ]
    assert "SOLICITAÇÃO OFICIAL" in r["aviso"]
    _sem_dados_pessoais(r)
    assert sae.escritas == [] and sae.arquivos == []


async def test_desbloqueio_upload_recusado(sae, arquivos):
    r = await be.solicitar_desbloqueio_ru(
        "Recesso", "20/12/2030", "10/01/2031", [arquivos["oculto"]]
    )
    assert r["token_confirmacao"] is None and r["problemas"][0].startswith("Arquivo recusado")
    r = await be.solicitar_desbloqueio_ru(
        "Recesso", "20/12/2030", "10/01/2031", [arquivos["vazio"]]
    )
    assert "O arquivo 'vazio.pdf' está vazio." in r["problemas"]


async def test_desbloqueio_confirmado_com_anexo(sae, arquivos):
    r = await confirmar(
        be.solicitar_desbloqueio_ru,
        "Viajo só em janeiro",
        "20/12/2030",
        "10/01/2031",
        [arquivos["pdf"]],
    )
    assert r["solicitado"] is True and r["confirmado_pelo_sigaa"] is True
    assert sae.arquivos == [("form:uploadArquivo", "comprovante renda.pdf", b"%PDF-1.4 ficticio")]
    ((_, corpo),) = sae.escritas
    assert corpo["form:dataInicio"] == "20/12/2030" and corpo["form:dataFim"] == "10/01/2031"
    assert corpo["form:resultados"] == "Viajo só em janeiro"
    assert corpo["form:submeter"] == "Cadastrar" and corpo["form:j_id_1_5"] == "77"


async def test_desbloqueio_recusado_pelo_sigaa(sae):
    sae.resposta_final["desbloqueio"] = _desbloqueio(
        _erros("A Solicitação de Desbloqueio não está dentro do recesso definido pelo RU.")
    )
    r = await confirmar(be.solicitar_desbloqueio_ru, "Recesso", "20/12/2030", "10/01/2031")
    assert r["solicitado"] is False and "não está dentro do recesso" in r["erro"]


# --------------------------------------------------------------------------- integração: auxílio


@pytest.fixture
def dentro_do_periodo(monkeypatch):
    real = be.problemas_tipo

    def fixo(tela, tipo, agora=None):
        return real(tela, tipo, datetime(2030, 12, 16, 12, tzinfo=FUSO_SIGAA))

    monkeypatch.setattr(be, "problemas_tipo", fixo)


RESPOSTAS_AUX = {
    "Turnos Consecutivos": "apenas um",
    "Meio de Transporte": ["ônibus", "a pé"],
    "Justificativa de Requerimento": "Preciso do auxílio (texto fictício).",
    "CAFÉ": ["segunda"],
}


async def test_auxilio_fora_do_periodo_nao_continua(sae):
    sae.menu[be.SOLICITAR_AUXILIO] = _tela_auxilio("18/08/2026", "15/09/2026")
    r = await be.solicitar_bolsa_auxilio("AUXILIO EXEMPLO", RESPOSTAS_AUX)
    assert r["token_confirmacao"] is None
    assert r["problemas"][0].startswith("Fora do período de inscrição de 'AUXILIO EXEMPLO'")
    assert not [p for p, _ in sae.fake.posts if p == SOLIC_PATH]  # "Continuar" não foi clicado
    f = await be.formulario_bolsa_auxilio("exemplo")
    assert f["tipos"] == ["AUXILIO EXEMPLO", "AUXILIO CRECHE"] and "formulario" not in f
    assert f["problemas"][0].startswith("Fora do período")


async def test_auxilio_formulario_leitura(sae, dentro_do_periodo):
    f = await be.formulario_bolsa_auxilio("exemplo")
    assert f["aberto"] is True and f["ano_periodo"] == "2030.2"
    rotulos = [c["rotulo"] for c in f["formulario"]["campos"]]
    assert "Justificativa de Requerimento" in rotulos and "CAFÉ" in rotulos
    assert f["formulario"]["tipos_documento"] == [
        "COMPROVANTE DE RESIDÊNCIA",
        "COMPROVANTE DE RENDA",
    ]
    _sem_dados_pessoais(f)
    assert sae.escritas == []


async def test_auxilio_campo_desconhecido_e_obrigatorio(sae, dentro_do_periodo, arquivos):
    r = await be.solicitar_bolsa_auxilio(
        "exemplo", {"Renda familiar": "1000"}, {"Carteira de trabalho": arquivos["pdf"]}
    )
    assert r["token_confirmacao"] is None
    assert any(p.startswith("Campo desconhecido: 'Renda familiar'") for p in r["problemas"])
    assert any(p.startswith("Campos obrigatórios sem resposta") for p in r["problemas"])
    assert any("Tipo de documento 'Carteira de trabalho' inválido" in p for p in r["problemas"])
    r = await confirmar(be.solicitar_bolsa_auxilio, "exemplo", {"Renda familiar": "1000"})
    assert r["solicitado"] is False and sae.escritas == []


async def test_auxilio_confirmado_com_documento(sae, dentro_do_periodo, arquivos):
    docs = {"comprovante de renda": arquivos["pdf"]}
    previa = await be.solicitar_bolsa_auxilio("exemplo", RESPOSTAS_AUX, docs)
    assert previa["problemas"] == [] and previa["previa"]["tipo"] == "AUXILIO EXEMPLO"
    assert previa["previa"]["termo_aceito"].startswith("Eu li e compreendi")
    assert previa["previa"]["periodo_inscricao"]["Fim"] == "31/12/2030"
    _sem_dados_pessoais(previa)
    r = await confirmar(be.solicitar_bolsa_auxilio, "exemplo", RESPOSTAS_AUX, docs)
    assert r["solicitado"] is True and r["confirmado_pelo_sigaa"] is True
    assert sae.arquivos == [("form:uFile", "comprovante renda.pdf", b"%PDF-1.4 ficticio")]
    ((_, corpo),) = sae.escritas
    assert corpo["form:turno"] == "1" and corpo["form:tranportes"] == ["1", "3"]
    assert corpo["form:cafe"] == "2" and corpo["form:cadastrar"] == "Cadastrar"
    assert corpo["form:justificativa"] == "Preciso do auxílio (texto fictício)."


async def test_auxilio_timeout_no_envio(sae, dentro_do_periodo):
    sae.timeout_em = "form:cadastrar"
    r = await confirmar(be.solicitar_bolsa_auxilio, "exemplo", RESPOSTAS_AUX)
    assert r["solicitado"] is None and r["resultado_incerto"] is True
    assert "acompanhar_bolsa_auxilio(atualizar=true)" in r["erro"]


async def test_auxilio_recusado_pelo_sigaa(sae, dentro_do_periodo):
    sae.resposta_final["auxilio"] = _form_auxilio(
        _erros("Atenção: o discente não possui conta bancária cadastrada no SIGAA.")
    )
    r = await confirmar(be.solicitar_bolsa_auxilio, "exemplo", RESPOSTAS_AUX)
    assert r["solicitado"] is False and "conta bancária" in r["erro"]


async def test_renovar_previa_e_confirmado(sae):
    r = await be.renovar_bolsa_auxilio("alimentacao", RESPOSTAS_AUX)
    assert r["problemas"] == [] and r["token_confirmacao"]
    assert r["previa"]["bolsa"] == {
        "ano_periodo": "2030.1",
        "tipo": "AUXILIO ALIMENTACAO",
        "situacao": "BOLSA ATIVA",
    }
    r = await confirmar(be.renovar_bolsa_auxilio, "alimentacao", RESPOSTAS_AUX)
    assert r["solicitado"] is True
    ((_, corpo),) = sae.escritas
    assert corpo["form:cadastrar"] == "Renovar"


async def test_renovar_exige_cadastro_unico_e_sem_bolsas(sae):
    sae.resposta_final["renovar"] = APRESENTACAO
    r = await be.renovar_bolsa_auxilio("alimentacao")
    assert r["token_confirmacao"] is None and "aderir_cadastro_unico" in r["problemas"][0]
    sae.menu[be.RENOVAR] = _portal("Ops! Não foi encontrada nenhuma bolsa passível de renovação.")
    r = await be.renovar_bolsa_auxilio("alimentacao")
    assert "nenhuma bolsa passível de renovação" in r["problemas"][0]
    assert sae.escritas == []


# --------------------------------------------------------------------------- integração: Cadastro Único

RESPOSTAS_CU = {
    "perfil": {"Descrição Pessoal": "Estudante fictício", "Áreas de Interesse": "Redes"},
    "endereco": {"diferentes do apresentado": "Não"},
    "questionario": {"1": "Sozinho(a)", "3": "2"},
    "conforto_familiar": {"Geladeira": "1"},
    "grupo_familiar": [
        {
            "CPF": CPF_FICTICIO,
            "Nome": "MÃE FICTÍCIA",
            "Ocupação": "Autônoma",
            "Valor da Renda Bruta": "1.000,00",
            "Sexo": "Feminino",
            "Grau de Parentesco": "Mãe",
        }
    ],
}


async def test_formulario_cadastro_unico(sae):
    r = await be.formulario_cadastro_unico()
    assert r["aberto"] is True and r["periodos"] == ["2031.1"]
    assert r["termo"].startswith("Declaro") and r["etapas"][1]["etapa"] == "perfil"
    assert "campo_termo" not in r and sae.escritas == []
    sae.menu[be.ADERIR] = _portal("Ops! SAE ainda não abriu o Cadastro Único.")
    r = await be.formulario_cadastro_unico(atualizar=True)
    assert r["aberto"] is False and r["mensagens"] == ["Ops! SAE ainda não abriu o Cadastro Único."]


async def test_aderir_previa_privacidade(sae, arquivos):
    r = await be.aderir_cadastro_unico(RESPOSTAS_CU, {"comprovante de renda": arquivos["pdf"]})
    assert r["aderido"] is False and r["problemas"] == [] and r["token_confirmacao"]
    p = r["previa"]
    assert p["periodo"] == "2031.1" and p["termo_aceito"].startswith("Declaro")
    assert p["respostas_informadas"]["grupo_familiar"][0]["CPF"] == "***.***.***-25"
    assert p["respostas_informadas"]["questionario"] == {"1": "Sozinho(a)", "3": "2"}
    _sem_dados_pessoais(r)
    texto = json.dumps(r, ensure_ascii=False)
    assert "Texto atual do perfil" not in texto and "pessoa@example.com" not in texto
    # só a apresentação foi aberta (nada enviado)
    assert sae.escritas == []


async def test_aderir_problemas(sae, arquivos):
    r = await be.aderir_cadastro_unico(
        {"periodo": "2030.2", "perfil": {"Hobbies": "x"}}, {"x": arquivos["exe"]}
    )
    assert r["token_confirmacao"] is None
    probs = " | ".join(r["problemas"])
    assert "Campo desconhecido: 'Hobbies'" in probs
    assert "só aceita anexos pdf, png, jpg, zip, rar" in probs
    assert "Período '2030.2' indisponível" in probs
    sae.menu[be.ADERIR] = _portal("Ops! SAE ainda não abriu o Cadastro Único.")
    r = await be.aderir_cadastro_unico({})
    assert r["problemas"] == [
        "O SIGAA não permite aderir agora: Ops! SAE ainda não abriu o Cadastro Único."
    ]
    sae.menu[be.ADERIR] = APRESENTACAO.replace("2031.1", "2030.2")
    r = await be.aderir_cadastro_unico({})
    assert "Já existe adesão ao Cadastro Único em 2030.2 (cadastro_unico)." in r["problemas"]


async def test_aderir_confirmado_percorre_etapas(sae, arquivos):
    docs = {"comprovante de renda": arquivos["pdf"]}
    r = await confirmar(be.aderir_cadastro_unico, RESPOSTAS_CU, docs)
    assert r["aderido"] is True and r["confirmado_pelo_sigaa"] is True
    etapas = [p for p, _ in sae.escritas]
    assert etapas == [
        "aprensentacao_programa.jsf",
        "form_perfil.jsf",
        "form_endereco_familia.jsf",
        "form_questionario.jsf",
        "grupo_familiar.jsf",
        "grupo_familiar.jsf",
        "grupo_familiar.jsf",
    ]
    ap, perfil, end, quest, part, doc, final = (c for _, c in sae.escritas)
    assert ap["form:checkConcorda"] == "on" and ap["form:j_id_jsp_9_4"] == "991"
    assert perfil["form:descricaoPessoal"] == "Estudante fictício"
    assert perfil["form:curriculoLattes"] == "" and "form:gravar-perfil" in perfil
    assert end["form:checkMesmaMoradia"] == "false"
    assert quest["form:dataTableQuestionario:0:unicaEscolha"] == "12"
    assert quest["form:dataTableQuestionario:2:respostaNumerica"] == "2"
    assert quest["form:itens-conforto:0:quantidade"] == "1"
    assert part["form:cpfParticipante"] == CPF_FICTICIO and part["form:sexo"] == "F"
    assert part["form:grauParentesco"] == "1" and "form:addParticipante" in part
    assert (
        doc["form:tipoDocumento"] == "41" and doc["form:descricaoDocumento"] == "comprovante renda"
    )
    assert doc["form:tipoComprovacaoDocumentoAuxilio"] == "DISCENTE"
    assert "form:confirmar-inscricao" in final
    assert sae.arquivos == [("form:documento", "comprovante renda.pdf", b"%PDF-1.4 ficticio")]


async def test_aderir_pergunta_desconhecida_para_antes_de_confirmar(sae):
    respostas = {**RESPOSTAS_CU, "questionario": {"Qual sua religião?": "x"}}
    r = await confirmar(be.aderir_cadastro_unico, respostas)
    assert r["aderido"] is False
    assert "etapa 'questionario'" in r["erro"] and "Campo desconhecido" in r["erro"]
    assert "perfil" in r["erro"] and "NÃO foi concluída" in r["erro"]
    paginas = [p for p, _ in sae.escritas]
    assert "form_questionario.jsf" not in paginas and "grupo_familiar.jsf" not in paginas


async def test_aderir_sigaa_recusa_obrigatoria(sae):
    respostas = {**RESPOSTAS_CU, "questionario": {"1": "Sozinho(a)"}}
    r = await confirmar(be.aderir_cadastro_unico, respostas)
    assert r["aderido"] is False and "Pergunta 3: obrigatória." in r["erro"]
    assert "grupo_familiar.jsf" not in [p for p, _ in sae.escritas]


async def test_aderir_timeout_resultado_incerto(sae):
    sae.timeout_em = "form:confirmar-inscricao"
    r = await confirmar(be.aderir_cadastro_unico, RESPOSTAS_CU)
    assert r["aderido"] is None and r["resultado_incerto"] is True
    assert "cadastro_unico(atualizar=true)" in r["erro"]


# --------------------------------------------------------------------------- integração: interesse


async def test_interesse_previa_e_confirmado(sae):
    resp = {"Qualificações": "Python e redes (fictício)"}
    r = await be.registrar_interesse_bolsa("redes", "pesquisa", resp)
    assert r["problemas"] == [] and r["token_confirmacao"]
    assert r["previa"]["oportunidade"]["titulo"] == "Projeto de redes fictício"
    rotulos = [c["rotulo"] for c in r["previa"]["campos_do_formulario"]]
    assert rotulos == [
        "Descrição Pessoal",
        "Áreas de Interesse",
        "Currículo Lattes",
        "Qualificações",
    ]
    assert "Perfil atual" not in json.dumps(r, ensure_ascii=False)
    assert sae.escritas == []
    r = await confirmar(be.registrar_interesse_bolsa, "redes", "pesquisa", resp)
    assert r["registrado"] is True and r["confirmado_pelo_sigaa"] is True
    ((_, corpo),) = sae.escritas
    assert corpo["formInscricao:qualificacoes"] == "Python e redes (fictício)"
    assert corpo["formInscricao:descricaoPessoal"] == "Perfil atual"
    assert corpo["formInscricao:inscreverse"] == "Inscrever-se"


async def test_interesse_problemas(sae):
    r = await be.registrar_interesse_bolsa("química", "pesquisa")
    assert r["token_confirmacao"] is None and "não encontrada" in r["problemas"][0]
    r = await be.registrar_interesse_bolsa("redes", "pesquisa", {"Pretensão salarial": "x"})
    assert any(p.startswith("Campo desconhecido") for p in r["problemas"])
    assert any("Qualificações" in p for p in r["problemas"])  # obrigatório em branco
    assert set(await be.registrar_interesse_bolsa("redes", "estágio")) == {"erro"}
    assert sae.escritas == []


def test_nenhum_link_proibido_e_seguido():
    assert be._PROIBIDOS.search("Não Solicitar Renovação da Bolsa")
    assert be._PROIBIDOS.search("Detalhes do Cadastro Único")
    assert not be._PROIBIDOS.search("Solicitar Renovação da Bolsa")


async def test_respostas_nao_vao_para_o_log(sae, caplog):
    caplog.set_level("DEBUG")
    respostas = {**RESPOSTAS_CU, "questionario": {"Pergunta inexistente": "resposta-sigilosa"}}
    await confirmar(be.aderir_cadastro_unico, respostas)
    await confirmar(be.solicitar_desbloqueio_ru, "justificativa-sigilosa", "20/12/2030", "1/1/2031")
    sae.timeout_em = "btnConfirmar"
    await confirmar(be.assinar_declaracao_bolsista, data_nascimento="01/02/2003")
    log = caplog.text
    for sigiloso in ("resposta-sigilosa", "justificativa-sigilosa", CPF_FICTICIO, "01/02/2003"):
        assert sigiloso not in log
    assert re.search(r"assinar_declaracao_bolsista: resultado incerto", log)
