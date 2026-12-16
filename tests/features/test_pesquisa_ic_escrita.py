"""Escritas de Pesquisa/IC: parsers (HTML SINTÉTICO) e fluxos no FakeSigaa.

O HTML copia a estrutura das JSPs públicas do SIGAA (``RelatorioBolsa{Parcial,Final}/
lista_planos.jsp`` e ``form_envio.jsp``, ``congresso_iniciacao_cientifica/
lista_plano_trabalho.jsp``, ``submeter_trabalho_completo.jsp`` e ``view.jsp``,
``justificativa_ausencia_cic/formDiscente.jsp``) e da lista real de planos do CIC; todo o
conteúdo (nomes, códigos, títulos, ids) é fictício.
"""

from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import pesquisa_ic_escrita as E

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
PARCIAL_PATH = "/sigaa/pesquisa/relatorioBolsaParcial.do"
FINAL_PATH = "/sigaa/pesquisa/relatorioBolsaFinal.do"
LISTA_CIC_PATH = "/sigaa/pesquisa/congresso_iniciacao_cientifica/lista_plano_trabalho.jsf"
FORM_CIC_PATH = "/sigaa/pesquisa/congresso_iniciacao_cientifica/submeter_trabalho_completo.jsf"
VIEW_CIC_PATH = "/sigaa/pesquisa/congresso_iniciacao_cientifica/view.jsf"
JUST_PATH = "/sigaa/pesquisa/justificativa_ausencia_cic/formDiscente.jsf"
TRABALHOS_PATH = "/sigaa/pesquisa/resumoCongresso.do"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    '<div class="alert alert-warning alert-dismissible"><div class="conteudo"><ul>'
    "<li>O sistema será reiniciado às 22:00 para fins de atualização.</li></ul></div></div>"
)
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def jsf_link(form: str, jid: str, texto: str, extra: str = "", title: str = "") -> str:
    tit = f' title="{title}"' if title else ""
    return (
        f'<a href="#"{tit} onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{'{jid}':'{jid}'{extra}}},'');}}return false\">"
        f"{texto}</a>"
    )


def _m(jid: str, texto: str) -> str:
    return f"<li>{jsf_link('form', f'form:{jid}', texto)}</li>"


def _sub(titulo: str, *itens: str) -> str:
    return f'<li><a href="#">{titulo}</a><ul>{"".join(itens)}</ul></li>'


MENU = f"""
<ul><li><span>Pesquisa</span><ul>
 {
    _sub(
        "Relatórios de Iniciação Científica",
        _sub(
            "Relatórios Parciais",
            f'<li><a href="{PARCIAL_PATH}?dispatch=listarPlanos">Enviar</a></li>',
            f'<li><a href="{PARCIAL_PATH}?dispatch=listarRelatorios">Consultar</a></li>',
        ),
        _sub(
            "Relatórios Finais",
            f'<li><a href="{FINAL_PATH}?dispatch=listarPlanos">Enviar</a></li>',
            f'<li><a href="{FINAL_PATH}?dispatch=listarRelatorios">Consultar</a></li>',
        ),
    )
}
 {
    _sub(
        "Congresso de Iniciação Científica",
        _m("j_c1", "Submeter Trabalho Completo"),
        f'<li><a href="{TRABALHOS_PATH}?dispatch=listarResumosAutor">Meus Trabalhos</a></li>',
        _m("j_c2", "Certificados"),
        _m("j_c3", "Justificar Ausência - Autor"),
        _m("j_c4", "Justificar Ausência - Avaliador de Apresentação"),
    )
}
</ul></li>
<li><span>Extensão</span><ul>{_m("j_e1", "Submeter Trabalho Completo")}</ul></li></ul>"""


def portal(ops: str = "", sucesso: str = "") -> str:
    alerta = ""
    if ops:
        alerta = (
            '<div class="alert alert-danger alert-dismissible" role="alert"><div class="conteudo">'
            f"<p><b>Ops!</b></p><ul><li>{ops}</li></ul></div></div>"
        )
    if sucesso:
        alerta = f'<div class="alert alert-success" role="alert">{sucesso}</div>'
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form"><input type="hidden" name="javax.faces.ViewState" value="j_id1">
{MENU}
</form></body></html>"""


def interna(titulo: str, corpo: str, msgs: str = "") -> str:
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<div id="conteudo"><h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt;
{titulo}</h2>{msgs}{corpo}</div></body></html>"""


# ----------------------------------------------------------------------------- relatórios


def lista_planos(tipo: str, submetido: str = "Não") -> str:
    path = PARCIAL_PATH if tipo == "parcial" else FINAL_PATH
    linhas = ""
    for i, (pid, titulo, projeto) in enumerate(
        [
            ("701", "Plano Fictício de Redes", "PVN0001-2026"),
            ("702", "Plano Fictício de Compiladores", "PVN0001-2026"),
        ]
    ):
        cls = "linhaPar" if i % 2 == 0 else "linhaImpar"
        linhas += f"""
<tr class="{cls}"><td colspan="4"><em> {titulo} </em></td>
<td rowspan="2" align="center"> {submetido} </td>
<td nowrap="nowrap" rowspan="2"><a href="/sigaa{path[6:]}?dispatch=popularEnvio&amp;obj.planoTrabalho.id={pid}">
<img src="/sigaa/img/seta.gif" alt="Enviar Relatório" title="Enviar Relatório"/></a></td></tr>
<tr class="{cls}"><td style="font-variant: small-caps;"> Projeto
<a href="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=view&amp;id=9"> {projeto} </a></td>
<td> PROFESSORA EXEMPLO </td><td> PIBIC2026/2027 (01/09/2026 a 31/08/2027) </td><td> PIBIC </td></tr>"""
    return interna(
        f"Envio de Relatório {tipo.capitalize()} de Iniciação à Pesquisa",
        f"""
<div class="descricaoOperacao"><p><strong>Bem-vindo ao envio de relatórios.</strong></p></div>
<div class="infoAltRem"><img src="/sigaa/img/seta.gif" alt="Enviar Relatório"/>: Enviar Relatório</div>
<table class="listagem"><caption>Meus Planos de Trabalho</caption>
<thead><tr><th> Título </th><th> Orientador </th><th> Cota </th><th> Modalidade </th>
<th> Relatório submetido? </th><th> </th></tr></thead>
<tbody>{linhas}</tbody>
<tfoot><tr><td colspan="6"> 2 plano(s) de trabalho encontrado(s) </td></tr></tfoot></table>""",
    )


CABECALHO_RELATORIO = """
<tr><th> <b>Discente:</b> </th><td colspan="2"> 2099000001 - ALUNO FICTICIO </td></tr>
<tr><th> <b>Orientador:</b> </th><td colspan="2"> PROFESSORA EXEMPLO </td></tr>
<tr><th nowrap="nowrap"> <b>Título do Plano de Trabalho:</b> </th><td colspan="2"> Plano Fictício de Redes </td></tr>
<tr><th> <b>Projeto:</b> </th><td colspan="2"> PVN0001-2026 - Projeto Fictício </td></tr>"""

BOTOES = """
<tfoot><tr><td colspan="3">
<input type="button" value="Apenas Gravar (Rascunho)" onclick=" submitMethod('gravar', this); "/>
<input type="button" value="Gravar e Enviar" onclick=" submitMethod('enviar', this); "/>
<input type="button" value="Cancelar" onclick="if (confirm('Deseja cancelar a operação?')) {  submitMethod('cancelar', this);  } "/>
</td></tr></tfoot>"""


def form_parcial(atividades: str = "Rascunho de atividades.", extra: str = "") -> str:
    def aba(div: str, nome: str, texto: str = "") -> str:
        return (
            f'<div id="{div}"><p class="descricao">Descrição.<img src="/sigaa/img/required.gif"/>'
            f'</p><textarea name="obj.{nome}" rows="10">{texto}</textarea></div>'
        )

    return interna(
        "Relatório Parcial de Bolsa",
        f"""
<div id="ajuda" class="descricaoOperacao"><p>Qual a diferença entre <em>Apenas Gravar</em> e
<em>Gravar e Enviar</em>?</p>
<p><center><strong>Muito cuidado para não perder o prazo de envio que é até 30/03/2099.</strong></center></p></div>
<form name="formRelatorioBolsaParcial" method="post" action="/sigaa/pesquisa/relatorioBolsaParcial.do">
<input type="hidden" name="obj.id" value="0">
<input type="hidden" name="obj.planoTrabalho.id" value="701">
<input type="hidden" name="obj.planoTrabalho.membroProjetoDiscente.id" value="55">
<table class="formulario" width="95%"><caption>Preencha os campos do relatório</caption><tbody>
{CABECALHO_RELATORIO}
<tr><td colspan="2"><div id="abas-relatorio">
{aba("atividades-relatorio", "atividadesRealizadas", atividades)}
{aba("comparacao-relatorio", "comparacaoOriginalExecutado")}
{aba("outras-relatorio", "outrasAtividades")}
{aba("resultado-preliminares", "resultadosPreliminares")}
{extra}
</div></td></tr></tbody>{BOTOES}</table></form>""",
    )


ODS = [
    ("1", "Erradicação da Pobreza"),
    ("4", "Educação de Qualidade"),
    ("9", "Indústria, Inovação e Infraestrutura"),
    ("16", "Paz, Justiça e Instituições Eficazes"),
    ("17", "Parcerias e Meios de Implementação"),
]


def form_final(concluida_bloqueada: bool = False) -> str:
    dis = ' disabled="disabled"' if concluida_bloqueada else ""
    conc = ' checked="checked"' if concluida_bloqueada else ""
    and_ = "" if concluida_bloqueada else ' checked="checked"'
    ods = "".join(
        f'<input type="checkbox" name="objetivosSustentaveisSelecionados" value="{v}"'
        f"{' checked=' + chr(34) + 'checked' + chr(34) if v == '4' else ''}>\n {r}</br>"
        for v, r in ODS
    )

    def area(div: str, nome: str, limite: int, texto: str = "") -> str:
        return (
            f'<div id="{div}"><p class="descricao">Descrição.</p>'
            f'<textarea name="obj.{nome}" rows="14" maxlength="{limite}" id="txt-{div}">'
            f"{texto}</textarea></div>"
        )

    return interna(
        "Relatório Final de Iniciação Científica",
        f"""
<form name="formRelatorioBolsaFinal" method="post" action="/sigaa/pesquisa/relatorioBolsaFinal.do">
<table class="formulario" width="95%"><caption> Relatório Final de Iniciação Científica </caption><tbody>
{CABECALHO_RELATORIO}
<tr><td style="text-align: right">Tipo de Pesquisa:<img src="/sigaa/img/required.gif"/></td><td>
<input type="radio" name="obj.pesquisaCientifica" value="true" checked="checked">Pesquisa Científica
<input type="radio" name="obj.pesquisaCientifica" value="false">Pesquisa Tecnológica</td></tr>
<tr><td style="text-align: right">Progresso da Pesquisa:</td><td colspan="2">
<input type="radio" name="obj.pesquisaConcluida" value="false"{and_}{dis}>Em andamento
<input type="radio" name="obj.pesquisaConcluida" value="true"{conc}{dis}>Concluída</td></tr>
<tr><td colspan="3" class="subFormulario">Objetivos de Desenvolvimento Sustentável da Agenda 2030 da ONU</td></tr>
<tr><td colspan="3"><table width="99.9%"><tr><td>{ods}</td></tr></table></td></tr>
<tr><td colspan="3" class="subFormulario"> Português </td></tr>
<tr><td colspan="3">Resumo:<span class="info">(Este campo será utilizado como base para o resumo do CIC)</span></td></tr>
<tr><td colspan="3"><textarea name="obj.resumo" rows="8" id="resumo" maxlength="1500">
Resumo do rascunho.</textarea></td></tr>
<tr><td colspan="3">Palavras-Chave:</td></tr>
<tr><td colspan="3"><textarea name="obj.palavrasChave" maxlength="70" id="palavrasChave">redes</textarea></td></tr>
<tr><td colspan="3">Title:</td></tr>
<tr><td colspan="3"><textarea name="obj.title" rows="2" maxlength="200" id="title"></textarea></td></tr>
<tr><td colspan="3">Abstract:</td></tr>
<tr><td colspan="3"><textarea name="obj.abstracts" rows="12" maxlength="1500" id="abstract"></textarea></td></tr>
<tr><td colspan="3">Keywords:</td></tr>
<tr><td colspan="3"><textarea name="obj.keywords" maxlength="70" id="keywords"></textarea></td></tr>
<tr><td colspan="3"><div id="abas-relatorio">
{area("introducao-relatorio", "introducao", 4000)}
{area("metodologia-relatorio", "metodologia", 6000)}
{area("resultados-discussao-relatorio", "resultadosDiscussao", 20000)}
{area("conclusoes-relatorio", "conclusoes", 3000)}
{area("bibliografia-relatorio", "bibliografia", 8000)}
</div></td></tr></tbody>{BOTOES}</table></form>""",
    )


SECOES_FINAL = {
    "resumo": "Resumo fictício.",
    "palavras_chave": "redes; testes",
    "title": "Fictitious title",
    "abstract": "Fictitious abstract.",
    "keywords": "networks; tests",
    "introducao": "Introdução fictícia.",
    "metodologia": "Metodologia fictícia.",
    "resultados": "Resultados fictícios.",
    "conclusoes": "Conclusões fictícias.",
    "referencias": "Referência fictícia.",
}
SECOES_PARCIAL = {
    "atividades_realizadas": "Participei de reuniões semanais.\nApresentei seminário.",
    "comparacao_plano": "O plano foi executado sem mudanças.",
    "outras_atividades": "Monitoria.",
    "resultados_preliminares": "Protótipo funcional.",
}


def resultado_relatorio(tipo: str, acao: str) -> str:
    verbo = "enviado" if acao == "enviar" else "gravado"
    return interna(
        f"Relatório {tipo}",
        "<table class='visualizacao'><tr><td>...</td></tr></table>",
        f'<ul class="info"><li>Relatório {tipo.capitalize()} de Bolsa {verbo} com sucesso!</li></ul>',
    )


# ----------------------------------------------------------------------------- CIC

FORM_P1, FORM_P2 = "j_id_jsp_900_1", "j_id_jsp_900_1j_id_1"


def linha_cic(form: str, pid: str, cls: str) -> str:
    return f"""
<tr class="{cls}"><td><a href="/sigaa/pesquisa/projetoPesquisa/criarProjetoPesquisa.do?&dispatch=view&id=9">PVN0001-2026</a></td>
<td> ALUNO FICTICIO </td><td> VOLUNTÁRIO (IT) </td><td>FINALIZADO</td>
<td nowrap="nowrap"><a href="/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=view&obj.id={pid}"><img src="/sigaa/img/pesquisa/view.gif" alt="Visualizar Plano de Trabalho" title="Visualizar Plano de Trabalho"/></a></td>
<td><form id="{form}" name="{form}" method="post" action="{LISTA_CIC_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="{form}" value="{form}" />
<input type="hidden" value="{pid}" name="idPlano" />
<input id="{form}:enviarTrabalho" type="image" src="/sigaa/img/seta.gif" name="{form}:enviarTrabalho" onclick="submit()" title="Enviar Trabalho Completo" /><input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id6" />
</form></td></tr>"""


LISTA_CIC = interna(
    "Submissão de Trabalho Completo para Congresso de Iniciação Científica",
    f"""
<div class="descricaoOperacao">
<h3 style="text-align: center;"> 99º Congresso de Iniciação Científica </h3>
<p><b>Período do Congresso:</b> 10/11/2099 a 20/11/2099 </p>
<p> Selecione um plano de trabalho a partir do qual você deseja submeter seu resumo para o CIC. </p>
<ul><li>Planos finalizados há mais de um ano</li></ul></div>
<div class="infoAltRem"><img src="/sigaa/img/seta.gif"/> : Enviar Trabalho Completo</div>
<table class="listagem"><caption>Planos de Trabalho</caption>
<thead><tr><th> Projeto de Pesquisa </th><th> Discente Ativo</th><th> Modalidade da Bolsa </th>
<th> Status </th><th> </th><th> </th></tr></thead>
<tbody>
<tr class="orientador"><td colspan="6"><b>Orientador:</b> PROFESSORA EXEMPLO</td></tr>
{linha_cic(FORM_P1, "801", "linhaPar")}
{linha_cic(FORM_P2, "802", "linhaImpar")}
</tbody></table>""",
)


def detalhe_plano(titulo: str) -> str:
    return interna(
        "Plano de Trabalho",
        f"""<table class="formulario"><tbody>
<tr><th>Projeto de Pesquisa:</th><td>PVN0001-2026 - Projeto Fictício</td></tr>
<tr><th>Discente:</th><td>2099000001 - ALUNO FICTICIO</td></tr>
<tr><th colspan="2">Título</th></tr><tr><td colspan="2">{titulo}</td></tr></tbody></table>""",
    )


def area_cic(ident: str, limite: int, texto: str = "", rico: bool = True) -> str:
    cls = ' class="mceEditor"' if rico else ""
    return (
        f'<textarea id="form:{ident}" name="form:{ident}"{cls} rows="14">{texto}</textarea>'
        f'<span id="form:{ident}QuantidadeCaracteres">0</span>/'
        f'<span id="form:{ident}MaxCaracteres">{limite}</span>'
    )


def form_cic(
    coautores: tuple[str, ...] = ("COAUTORA FICTICIA",),
    video: bool = False,
    msgs: str = "",
    extra: str = "",
    periodo: str = "01/10/2099 a 30/10/2099",
) -> str:
    ods = "".join(
        f'<tr><td><input name="form:j_id_jsp_1_40" id="form:j_id_jsp_1_40:{i}" value="{v}" '
        f'type="checkbox"{" checked=" + chr(34) + "checked" + chr(34) if v == "9" else ""} />'
        f'<label for="form:j_id_jsp_1_40:{i}"> {r}</label></td></tr>'
        for i, (v, r) in enumerate(ODS)
    )
    lis = "".join(f'<li><span class="nome">{n}</span></li>' for n in coautores)
    anexado = (
        """<table class="listagem" id="form:tbImagens"><caption>Arquivos já adicionados</caption>
<thead><tr><th>Nome do Arquivo</th><th>Data de Cadastro</th><th>Tipo Arquivo</th><th></th></tr></thead>
<tbody><tr class="linhaPar"><td>Vídeo fictício</td><td>01/10/2099</td><td>video/mp4</td><td></td></tr></tbody></table>"""
        if video
        else ""
    )
    return interna(
        "Submissão de Trabalho Completo para Congresso de Iniciação Científica",
        f"""
<form id="form" name="form" method="post" action="{FORM_CIC_PATH}" enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<div class="descricaoOperacao"><h3> 99º Congresso de Iniciação Científica </h3>
<p><b>Período do Congresso:</b> 10/11/2099 a 20/11/2099</p>
<p><b>Período para submissão dos trabalhos:</b> {periodo}</p></div>
<table class="formulario" width="95%"><caption> Trabalho Completo </caption><tbody>
<tr><th><b>Autor:</b>&nbsp;</th><td colspan="2"> ALUNO FICTICIO </td></tr>
<tr><th><b>Orientador:</b>&nbsp;</th><td colspan="2"> PROFESSORA EXEMPLO </td></tr>
<tr><th><b>Coautores:</b></th><td colspan="2">
<input type="hidden" name="form:indiceCoAutorRemocao" id="form:indiceCoAutorRemocao" />
<input type="submit" name="form:btnRemoveCoAutor" id="form:btnRemoveCoAutor" style="display:none" />
<ul id="coAutores">{lis}</ul>
<div id="form-autores" style="display: none;">
<input type="hidden" id="form:idDiscente" name="form:idDiscente" />
<input type="text" id="form:paramAjaxDiscente" name="form:paramAjaxDiscente" size="60" />
<input type="submit" name="form:adicionaCoAutor" id="form:adicionaCoAutor" value="Adicionar Coautor" />
</div></td></tr>
<input type="hidden" value="77" name="areaConhecimentoCnpq" />
<tr><th><b>Grande Área:</b>&nbsp;</th><td colspan="2">Ciências Exatas e da Terra</td></tr>
<tr><td style="text-align: right">Tipo de Pesquisa:</td><td>
<table id="form:j_id_jsp_1_30"><tr>
<td><input type="radio" name="form:j_id_jsp_1_30" id="form:j_id_jsp_1_30:0" value="true" checked="checked" /><label for="form:j_id_jsp_1_30:0"> Pesquisa Científica</label></td>
<td><input type="radio" name="form:j_id_jsp_1_30" id="form:j_id_jsp_1_30:1" value="false" /><label for="form:j_id_jsp_1_30:1"> Pesquisa Tecnológica</label></td>
</tr></table></td><td></td></tr>
<tr><td style="text-align: right">Progresso da Pesquisa:</td><td>
<table id="form:j_id_jsp_1_33"><tr>
<td><input type="radio" name="form:j_id_jsp_1_33" id="form:j_id_jsp_1_33:0" value="false" checked="checked" /><label for="form:j_id_jsp_1_33:0"> Em andamento</label></td>
<td><input type="radio" name="form:j_id_jsp_1_33" id="form:j_id_jsp_1_33:1" value="true" /><label for="form:j_id_jsp_1_33:1"> Concluída</label></td>
</tr></table></td><td></td></tr>
<tr><td colspan="3"><table>{ods}</table></td></tr>
<tr><td colspan="3" class="subFormulario"> Português </td></tr>
<tr><td style="text-align:left" colspan="2">Título:<img src="/sigaa/img/required.gif"/></td></tr>
<tr><td colspan="3"><textarea name="form:j_id_jsp_1_45" rows="2" onkeyup="textCounter(this, 'quantidadeTitulo', 200);">Plano Fictício de Redes</textarea>
<span id="quantidadeTitulo">22</span>/200</td></tr>
<tr><td colspan="2">Resumo:</td></tr>
<tr><td colspan="3">{area_cic("resumo", 1500, "Resumo copiado do relat&amp;oacute;rio.")}</td></tr>
<tr><td colspan="2">Palavras-Chave:</td></tr>
<tr><td colspan="3"><textarea id="form:palavrasChave" name="form:palavrasChave" onkeyup="textCounter(this, 'quantidadePalavrasChave', 70);">redes</textarea></td></tr>
<tr><td colspan="2">Title:</td></tr>
<tr><td colspan="3"><textarea id="form:title" name="form:title" onkeyup="textCounter(this, 'quantidadeTitle', 200);">Fictitious title</textarea></td></tr>
<tr><td colspan="2">Abstract:</td></tr>
<tr><td colspan="3">{area_cic("abstracts", 1500, "Fictitious abstract.")}</td></tr>
<tr><td colspan="2">Keywords:</td></tr>
<tr><td colspan="3"><textarea id="form:keywords" name="form:keywords" onkeyup="textCounter(this, 'quantidadeKeywords', 70);">networks</textarea></td></tr>
<tr><td colspan="3"><div id="abas-resumo">
<div id="introducao-resumo">{area_cic("txt-introducao", 4000, "Introdução do relatório.")}</div>
<div id="metodologia-resumo">{area_cic("txt-metodologia", 6000, "Metodologia do relatório.")}</div>
<div id="resultados-discussao-resumo">{area_cic("txt-resultados-discussao", 20000, "Resultados.")}</div>
<div id="conclusoes-resumo">{area_cic("txt-conclusoes", 3000, "Conclusões.")}</div>
<div id="bibliografia-resumo">{area_cic("txt-bibliografia", 8000, "Referências.")}</div>
<div id="anexos-resumo"><table>
<tr><th class="required">Legenda:</th><td><input id="form:descricaoImagem" type="text" name="form:descricaoImagem" maxlength="255" /></td></tr>
<tr><th class="required">Arquivo:</th><td><input type="file" id="form:uFileImagem" name="form:uFileImagem" />
{jsf_link("form", "form:j_id_jsp_1_60", '<img src="/sigaa/img/adicionar.gif" title="Adicionar Imagem"/>')}</td></tr>
</table></div></div></td></tr>
<tr><td colspan="3"><div class="descricaoOperacao">Você deve inserir o vídeo de divulgação científica
do seu trabalho, em formato MP4, com no máximo 1MB e duração de até 2 minutos.</div></td></tr>
<tr><th class="required">Título:</th><td colspan="2"><input id="form:descricaoVideo" type="text" name="form:descricaoVideo" maxlength="255" /></td></tr>
<tr><th class="required">Arquivo:</th><td colspan="2"><input type="file" id="form:uFileVideo" name="form:uFileVideo" />
{jsf_link("form", "form:j_id_jsp_1_70", '<img src="/sigaa/img/adicionar.gif" title="Adicionar Arquivo"/>')}</td></tr>
<tr><td colspan="3">{anexado}</td></tr>
{extra}
</tbody>
<tfoot><tr><td colspan="3">
<input type="submit" name="form:j_id_jsp_1_80" value="&lt;&lt; Voltar" />
<input type="submit" name="form:btnCancel" id="form:btnCancel" value="Cancelar" onclick="return confirm('Deseja cancelar?');" />
<input type="submit" name="form:j_id_jsp_1_82" value="Avançar &gt;&gt;" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id7" />
</form>""",
        msgs,
    )


VIEW_CIC = interna(
    "Submissão de Trabalho Completo para Congresso de Iniciação Científica",
    f"""
<form id="viewResumo" name="viewResumo" method="post" action="{VIEW_CIC_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="viewResumo" value="viewResumo" />
<table class="formulario"><caption> Corpo do Trabalho </caption><tbody>
<tr><td colspan="3" class="subFormulario"><b>TERMO DE AUTORIZAÇÃO DO USO DE IMAGEM, VOZ E VÍDEO</b></td></tr>
<tr><td colspan="2"><div class="descricaoOperacao"><p><strong>Autorizo a utilização...</strong></p>
<p><input type="checkbox" name="viewResumo:j_id_jsp_2_30" /> Li os termos acima e firmo o documento.</p></div></td></tr>
</tbody><tfoot><tr><td colspan="2">
<input type="submit" name="viewResumo:j_id_jsp_2_31" value="Submeter Resumo" />
<input type="button" value="&lt;&lt; Voltar" onclick="javascript:history.go(-1)" />
<input type="submit" name="viewResumo:btnCancel" value="Cancelar" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id8" />
</form>""",
)

COMPROVANTE_CIC = interna(
    "Comprovante de Submissão",
    "<div class='descricaoOperacao'>Comprovante de envio do resumo.</div>",
    '<ul class="info"><li>Operação realizada com sucesso!</li></ul>',
)

TRABALHOS_CIC = interna(
    "Resumos para Congresso de Iniciação Científica",
    """
<table class="listagem"><caption>Trabalhos para Congressos de Iniciação Científica</caption>
<thead><tr><th> Código </th><th> Título </th><th> Minha Participação </th><th> Data de Envio </th>
<th> Status </th><th> Painel Nº </th><th></th></tr></thead>
<tbody><tr><td class="subFormulario" colspan="7"> 99º CIC (2099) </td></tr>
<tr class="linhaPar"><td> XX0099 </td><td> Trabalho Fictício Final </td><td> AUTOR </td>
<td> 15/10/2099 10:00</td><td> SUBMETIDO </td><td></td><td></td></tr></tbody></table>""",
)

# ----------------------------------------------------------------------------- justificativa


def form_justificativa(titulo: str = "Trabalho Fictício Final") -> str:
    return interna(
        "Justificativa de Ausência - Autor",
        f"""
<div class="descricaoOperacao">Informe abaixo o motivo da ausência no Congresso de Iniciação Cientifica.</div>
<form id="form" name="form" method="post" action="{JUST_PATH}" enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<table class="formulario"><caption>Dados</caption><tbody>
<tr><th style="font-weight:bold;">Edição do Congresso:</th><td>99º</td></tr>
<tr><th style="font-weight:bold;">Título do Resumo:</th><td> {titulo} </td></tr>
<tr><th style="font-weight:bold;">Autor: </th><td>ALUNO FICTICIO</td></tr>
<tr><th class="required">Justificativa da Ausência: </th><td>
<textarea id="form:observacao" name="form:observacao" rows="8" cols="80"
 onkeyup="if (this.value.length &gt; 1000) this.value = this.value.substring(0, 1000);"></textarea><br/>
Você pode digitar <input id="form:observacao_count" type="text" name="form:observacao_count" value="1000" size="3" disabled="disabled" /> caracteres.</td></tr>
<tr><th>Arquivo:</th><td><input type="file" name="form:j_id_jsp_3_20" /></td></tr>
<tfoot><tr><td colspan="2">
<input type="submit" name="form:j_id_jsp_3_22" value="Cadastrar" />
<input type="submit" name="form:j_id_jsp_3_23" value="Cancelar" onclick="return confirm('Deseja cancelar?');" />
</td></tr></tfoot></tbody></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id9" />
</form>""",
    )


# ============================================================================= unitários


def test_parse_planos_relatorio():
    planos, msgs = E.parse_planos_relatorio(lista_planos("parcial"))
    assert msgs == []
    assert [
        (p.id, p.titulo, p.projeto, p.modalidade, p.relatorio_submetido) for p, _ in planos
    ] == [
        ("701", "Plano Fictício de Redes", "PVN0001-2026", "PIBIC", False),
        ("702", "Plano Fictício de Compiladores", "PVN0001-2026", "PIBIC", False),
    ]
    assert planos[0][0].orientador == "PROFESSORA EXEMPLO"
    assert planos[0][0].cota.startswith("PIBIC2026/2027")
    assert "dispatch=popularEnvio" in planos[0][1]


def test_parse_planos_relatorio_vazio():
    planos, msgs = E.parse_planos_relatorio(portal(ops="Não foram encontrados planos."))
    assert planos == [] and msgs == ["Ops! Não foram encontrados planos."]


def test_escolher_plano():
    planos = [p for p, _ in E.parse_planos_relatorio(lista_planos("final"))[0]]
    assert E.escolher_plano(planos, "702").id == "702"
    assert E.escolher_plano(planos, "compiladores").id == "702"
    with pytest.raises(E.SigaaError, match="mais de um plano"):
        E.escolher_plano(planos, "PVN0001-2026")  # mesmo projeto em dois planos
    with pytest.raises(E.SigaaError, match="não encontrado.*id 701"):
        E.escolher_plano(planos, "astronomia")


def test_parse_formulario_parcial():
    f = E.parse_formulario(form_parcial(), "parcial", "https://sigaa.exemplo")
    assert f.action == "https://sigaa.exemplo/sigaa/pesquisa/relatorioBolsaParcial.do"
    assert [(c.chave, c.limite, c.obrigatorio) for c in f.campos] == [
        ("atividades_realizadas", 5000, True),
        ("comparacao_plano", 5000, True),
        ("outras_atividades", 5000, True),
        ("resultados_preliminares", 5000, True),
    ]
    assert f.campos[0].valor == "Rascunho de atividades."
    assert f.acoes == ["gravar", "enviar", "cancelar"]
    assert f.desconhecidos == [] and f.anexos == [] and not f.multipart
    # identificação do estudante fora; demais dados do cabeçalho
    assert "Discente" not in f.info and f.info["Orientador"] == "PROFESSORA EXEMPLO"
    assert f.info["Título do Plano de Trabalho"] == "Plano Fictício de Redes"


def test_parse_formulario_final_opcoes():
    f = E.parse_formulario(form_final(), "final", "https://sigaa.exemplo")
    assert [c.chave for c in f.campos] == list(E.CAMPOS_FORMULARIO["final"])
    lim = {c.chave: c.limite for c in f.campos}
    assert (lim["resumo"], lim["palavras_chave"], lim["resultados"]) == (1500, 70, 20000)
    assert f.campos[0].valor == "Resumo do rascunho."  # sem a 1ª quebra de linha
    papeis = {E._tipo_grupo(g): g for g in f.grupos}
    assert set(papeis) == {"tipo_pesquisa", "progresso", "ods"}
    assert papeis["tipo_pesquisa"].opcoes == [
        ("true", "Pesquisa Científica"),
        ("false", "Pesquisa Tecnológica"),
    ]
    assert papeis["ods"].marcados == ["4"]
    assert ("16", "Paz, Justiça e Instituições Eficazes") in papeis["ods"].opcoes
    d = E.descrever_formulario(f)
    assert d["opcoes"]["progresso"]["marcado"] == ["Em andamento"]
    assert d["campos"][0]["caracteres_atuais"] == len("Resumo do rascunho.")


def test_formulario_ausente_devolve_none():
    assert E.parse_formulario(lista_planos("parcial"), "parcial", "https://x") is None


def test_campo_desconhecido_no_formulario():
    extra = '<div id="novo"><textarea name="obj.impactoSocial"></textarea></div>'
    f = E.parse_formulario(form_parcial(extra=extra), "parcial", "https://x")
    assert f.desconhecidos == ["texto 'obj.impactoSocial'"]
    envio = E.montar_envio(f, SECOES_PARCIAL, exigir_completo=True)
    assert any("não conhece" in p for p in envio.problemas)


def test_caracteres_como_o_sigaa():
    assert E.caracteres_sigaa("  abc\r\ndef  ", rico=False) == 7
    # fora do ISO-8859-1 vira &#8212; (7 caracteres) no campo simples
    assert E.caracteres_sigaa("a—b", rico=False) == len("a&#8212;b")
    # no editor rico o SIGAA tira as tags e decodifica as entidades
    enviado = E.para_envio("x < y\nfim — ok", rico=True)
    assert enviado == "x &lt; y<br />fim — ok"
    assert E.caracteres_sigaa(enviado, rico=True) == len("x < yfim — ok")
    assert E.texto_visivel("Relat&oacute;rio<br/>dois", rico=True) == "Relatório\ndois"
    assert E.fora_do_charset("aspas “curvas” e ç") == ["“", "”"]


def test_montar_envio_limite_e_campos():
    f = E.parse_formulario(form_parcial(), "parcial", "https://x")
    secoes = {**SECOES_PARCIAL, "outras_atividades": "x" * 5001, "conclusao": "?"}
    envio = E.montar_envio(f, secoes, exigir_completo=True)
    assert any("5001 caracteres, acima do limite de 5000" in p for p in envio.problemas)
    assert any("Campo 'conclusao' não existe" in p for p in envio.problemas)
    item = next(c for c in envio.previa["campos"] if c["chave"] == "outras_atividades")
    assert item["excede_em"] == 1 and item["origem"] == "informado"


def test_montar_envio_mantem_rascunho_e_exige_completo():
    f = E.parse_formulario(form_parcial(), "parcial", "https://x")
    envio = E.montar_envio(f, {"comparacao_plano": "Executado."}, exigir_completo=True)
    origem = {c["chave"]: c["origem"] for c in envio.previa["campos"]}
    assert origem == {
        "atividades_realizadas": "mantido do SIGAA",
        "comparacao_plano": "informado",
        "outras_atividades": "vazio",
        "resultados_preliminares": "vazio",
    }
    assert sum("campo obrigatório vazio" in p for p in envio.problemas) == 2
    # rascunho aceita campos vazios
    assert E.montar_envio(f, {}, exigir_completo=False).problemas == []
    assert envio.dados["obj.atividadesRealizadas"] == "Rascunho de atividades."


def test_montar_envio_final_opcoes():
    f = E.parse_formulario(form_final(), "final", "https://x")
    envio = E.montar_envio(
        f,
        SECOES_FINAL,
        exigir_completo=True,
        tipo_pesquisa="tecnológica",
        pesquisa_concluida=True,
        objetivos_ods=["ODS 9", "paz, justiça"],
    )
    assert envio.problemas == []
    assert envio.dados["obj.pesquisaCientifica"] == "false"
    assert envio.dados["obj.pesquisaConcluida"] == "true"
    assert envio.dados["objetivosSustentaveisSelecionados"] == ["9", "16"]
    assert envio.previa["opcoes"] == {
        "tipo_pesquisa": "Pesquisa Tecnológica",
        "progresso_pesquisa": "Concluída",
        "objetivos_ods": [
            "Indústria, Inovação e Infraestrutura",
            "Paz, Justiça e Instituições Eficazes",
        ],
    }
    ruim = E.montar_envio(f, SECOES_FINAL, exigir_completo=True, objetivos_ods=["42"])
    assert any("ODS '42' não encontrado" in p for p in ruim.problemas)
    ruim = E.montar_envio(f, SECOES_FINAL, exigir_completo=True, tipo_pesquisa="aplicada")
    assert any("tipo_pesquisa" in p for p in ruim.problemas)


def test_progresso_bloqueado_nao_e_enviado():
    f = E.parse_formulario(form_final(concluida_bloqueada=True), "final", "https://x")
    envio = E.montar_envio(f, SECOES_FINAL, exigir_completo=True)
    assert "obj.pesquisaConcluida" not in envio.dados  # o navegador não envia campo desabilitado
    assert envio.previa["opcoes"]["progresso_pesquisa"] == "Concluída"
    envio = E.montar_envio(f, SECOES_FINAL, exigir_completo=True, pesquisa_concluida=False)
    assert any("bloqueado" in p for p in envio.problemas)


def test_parse_planos_cic():
    congresso, planos, msgs = E.parse_planos_cic(LISTA_CIC)
    assert msgs == []
    assert congresso.edicao == "99º Congresso de Iniciação Científica"
    assert congresso.periodo == "10/11/2099 a 20/11/2099"
    assert congresso.restricoes == ["Planos finalizados há mais de um ano"]
    assert [(p.id, p.projeto, p.status, p.orientador) for p, _ in planos] == [
        ("801", "PVN0001-2026", "FINALIZADO", "PROFESSORA EXEMPLO"),
        ("802", "PVN0001-2026", "FINALIZADO", "PROFESSORA EXEMPLO"),
    ]
    assert "ALUNO" not in str([E.to_dict(p) for p, _ in planos])  # coluna "Discente Ativo" fora
    sub = E.submissao_abrir_plano_cic(planos[1][1], "https://x/sigaa/portal")
    assert sub.url == "https://x" + LISTA_CIC_PATH
    assert sub.data["idPlano"] == "802" and sub.data[f"{FORM_P2}:enviarTrabalho.x"] == "1"
    vazio = E.parse_planos_cic(portal(ops="Não há Congresso de Iniciação Científica ativo."))
    assert vazio[1] == [] and "Não há Congresso" in vazio[2][0]


def test_parse_formulario_cic():
    html = form_cic()
    f = E.parse_formulario(html, "cic", "https://x")
    assert [c.chave for c in f.campos] == list(E.CAMPOS_FORMULARIO["cic"])
    por = {c.chave: c for c in f.campos}
    assert por["titulo"].limite == 200 and not por["titulo"].rico
    assert por["resumo"].rico and por["resumo"].limite == 1500
    assert por["resultados"].limite == 20000 and por["referencias"].limite == 8000
    assert f.multipart and f.desconhecidos == []
    assert [(a.tipo, a.descricao_nome) for a in f.anexos] == [
        ("imagem", "form:descricaoImagem"),
        ("video", "form:descricaoVideo"),
    ]
    assert f.anexos[1].link_adicionar is not None
    assert "Autor" not in f.info and f.info["Orientador"] == "PROFESSORA EXEMPLO"
    extra = E.parse_extra_cic(f, html)
    assert extra["coautores"] == ["COAUTORA FICTICIA"]
    assert extra["congresso"].periodo_submissao == "01/10/2099 a 30/10/2099"
    assert extra["tamanho_maximo_video_mb"] == 1
    assert extra["cpf_campo"] is None and extra["area_select"] is None
    assert extra["arquivos_existentes"] == []
    com_video = form_cic(video=True)
    f2 = E.parse_formulario(com_video, "cic", "https://x")
    assert E.parse_extra_cic(f2, com_video)["arquivos_existentes"] == [
        {"nome": "Vídeo fictício", "data": "01/10/2099", "tipo": "video/mp4"}
    ]


def test_parse_formulario_justificativa():
    f = E.parse_formulario(form_justificativa(), "justificativa", "https://x")
    assert [(c.chave, c.limite) for c in f.campos] == [("justificativa", 1000)]
    assert "form:observacao_count" in f.desabilitados
    assert f.info == {"Edição do Congresso": "99º", "Título do Resumo": "Trabalho Fictício Final"}
    envio = E.montar_envio(f, {"justificativa": "Doença."}, exigir_completo=True)
    assert "form:observacao_count" not in envio.dados
    assert envio.dados["form:observacao"] == "Doença."


# ============================================================================= integração


class Rotas:
    """SIGAA falso de Pesquisa: portal com menu, relatórios, CIC e justificativa."""

    def __init__(self, **kw):
        self.paginas = {
            "lista_parcial": lista_planos("parcial"),
            "lista_final": lista_planos("final"),
            "form_parcial": form_parcial(),
            "form_final": form_final(),
            "lista_cic": LISTA_CIC,
            "form_cic": form_cic(),
            "form_cic_com_video": form_cic(
                video=True, msgs='<ul class="info"><li>Arquivo inserido com sucesso!</li></ul>'
            ),
            "view_cic": VIEW_CIC,
            "comprovante": COMPROVANTE_CIC,
            "justificativa": form_justificativa(),
            "trabalhos": TRABALHOS_CIC,
            "resultado_justificativa": portal(sucesso="Operação realizada com sucesso!"),
            "resultado_relatorio": None,
        }
        self.paginas.update(kw)
        self.envios: list[tuple[str, dict | httpx.Request]] = []  # POSTs de escrita
        self.aberturas: list[dict] = []  # POSTs que só abrem telas
        self.timeout_em: str | None = None

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path = req.url.path
        q = dict(req.url.params)
        if req.method == "GET":
            if path == PORTAL_PATH:
                return _html(portal())
            if path in (PARCIAL_PATH, FINAL_PATH):
                tipo = "parcial" if path == PARCIAL_PATH else "final"
                if q.get("dispatch") == "listarPlanos":
                    return _html(self.paginas[f"lista_{tipo}"])
                if q.get("dispatch") == "popularEnvio":
                    return _html(self.paginas[f"form_{tipo}"])
                if q.get("dispatch") == "listarRelatorios":
                    return _html(portal(ops=f"Não foram encontrados relatórios {tipo}s."))
            if path == TRABALHOS_PATH:
                return _html(self.paginas["trabalhos"])
            if path == "/sigaa/pesquisa/planoTrabalho/wizard.do":
                titulos = {"801": "Plano Fictício de Redes", "802": "Plano Fictício de Grafos"}
                return _html(detalhe_plano(titulos[q["obj.id"]]))
            return None
        if self.timeout_em and path == self.timeout_em:
            raise httpx.ReadTimeout("lento", request=req)
        if path == PORTAL_PATH:
            if "form:j_c1" in dados:
                return _html(self.paginas["lista_cic"])
            if "form:j_c3" in dados:
                return _html(self.paginas["justificativa"])
            return None
        if path in (PARCIAL_PATH, FINAL_PATH):
            self.envios.append((path, dados))
            self.corpo_cru = req.content.decode("ascii")
            tipo = "parcial" if path == PARCIAL_PATH else "final"
            return _html(
                self.paginas["resultado_relatorio"] or resultado_relatorio(tipo, dados["dispatch"])
            )
        if path == LISTA_CIC_PATH:
            self.aberturas.append(dados)
            return _html(self.paginas["form_cic"])
        if path == FORM_CIC_PATH:
            campos = campos_multipart(req)
            self.envios.append((path, req))
            if "form:j_id_jsp_1_70" in campos:  # "Adicionar Arquivo" (vídeo)
                return _html(self.paginas["form_cic_com_video"])
            if "form:j_id_jsp_1_82" in campos:  # "Avançar >>"
                return _html(self.paginas["view_cic"])
            return None
        if path == VIEW_CIC_PATH:
            self.envios.append((path, dados))
            return _html(self.paginas["comprovante"])
        if path == JUST_PATH:
            self.envios.append((path, req))
            return _html(self.paginas["resultado_justificativa"])
        return None


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, html=texto)


def campos_multipart(req: httpx.Request) -> dict[str, list[tuple[str | None, bytes]]]:
    """{nome: [(filename, conteúdo), ...]} de um POST multipart (chaves repetidas em lista)."""
    cab = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
    msg = BytesParser(policy=HTTP).parsebytes(cab + req.content)
    out: dict[str, list[tuple[str | None, bytes]]] = {}
    for p in msg.iter_parts():
        nome = p.get_param("name", header="content-disposition")
        out.setdefault(nome, []).append((p.get_filename(), p.get_payload(decode=True)))
    return out


def texto(campos: dict, nome: str) -> str:
    return campos[nome][0][1].decode("iso-8859-1")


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
def video(tmp_path):
    p = tmp_path / "video divulgação.mp4"
    p.write_bytes(MP4)
    return p


# ----------------------------------------------------------------------------- relatórios


async def test_formulario_relatorio_lista_e_abre(ambiente):
    rotas, fake = ambiente()
    res = await E.formulario_relatorio_ic(tipo="parcial")
    assert [p["id"] for p in res["planos"]] == ["701", "702"] and res["mensagens"] == []
    res = await E.formulario_relatorio_ic("redes", "parcial")
    assert res["plano"]["id"] == "701"
    assert res["acoes"] == {"rascunho": True, "enviar": True}
    assert res["prazo_envio"] == "30/03/2099"
    assert res["campos"][0]["chave"] == "atividades_realizadas"
    assert res["campos"][0]["texto_atual"] == "Rascunho de atividades."
    assert rotas.envios == [] and not [
        p for p, _ in fake.posts if not p.startswith("/sigaa/logar.do")
    ]


async def test_formulario_relatorio_sem_planos(ambiente):
    ambiente(lista_final=portal(ops="Não foram encontrados planos de trabalho em andamento."))
    res = await E.formulario_relatorio_ic(tipo="final")
    assert res["planos"] == [] and "Não foram encontrados planos" in res["mensagens"][0]
    res = await E.enviar_relatorio_ic("701", "final", SECOES_FINAL)
    assert "Nenhum plano disponível" in res["erro"]


async def test_previa_relatorio_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await E.enviar_relatorio_ic("701", "parcial", SECOES_PARCIAL)
    assert res["enviado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["acao"].startswith("Gravar e Enviar") and p["prazo_envio"] == "30/03/2099"
    assert p["campos"][0]["texto"] == SECOES_PARCIAL["atividades_realizadas"]
    assert p["campos"][0]["caracteres"] == len(SECOES_PARCIAL["atividades_realizadas"])
    assert p["campos"][0]["limite"] == 5000
    assert "orientador" in res["aviso"] and "NÃO pode mais ser editado" in res["aviso"]
    assert "2099000001" not in str(sem_token(res))  # matrícula do cabeçalho não vaza
    assert rotas.envios == []


async def test_relatorio_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await E.enviar_relatorio_ic("701", "parcial", SECOES_PARCIAL, confirmar=True)
    assert res["enviado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.envios == []


async def test_relatorio_envio_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["pesquisa_ic:relatorios"] = (0.0, "velho")
    res = await confirmar(E.enviar_relatorio_ic, "701", "parcial", SECOES_PARCIAL)
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Relatório Parcial de Bolsa enviado com sucesso!"]
    assert res["relatorios_apos_envio"] == []
    [(path, dados)] = rotas.envios
    assert path == PARCIAL_PATH and dados["dispatch"] == "enviar"
    assert dados["obj.atividadesRealizadas"] == SECOES_PARCIAL["atividades_realizadas"]
    assert dados["obj.planoTrabalho.id"] == "701"
    assert "pesquisa_ic:relatorios" not in app._cache


async def test_relatorio_rascunho(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        E.enviar_relatorio_ic, "701", "parcial", {"outras_atividades": "Só isto."}, finalizar=False
    )
    assert res["gravado"] is True and "gravado com sucesso" in res["mensagens"][0]
    [(_, dados)] = rotas.envios
    assert dados["dispatch"] == "gravar"
    assert dados["obj.atividadesRealizadas"] == "Rascunho de atividades."  # mantido
    assert dados["obj.outrasAtividades"] == "Só isto."
    assert dados["obj.comparacaoOriginalExecutado"] == ""


async def test_relatorio_final_opcoes_e_ods_no_post(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        E.enviar_relatorio_ic,
        "compiladores",
        "final",
        SECOES_FINAL,
        tipo_pesquisa="cientifica",
        pesquisa_concluida=False,
        objetivos_ods=["4", "17"],
    )
    assert res["enviado"] is True
    [(path, _)] = rotas.envios
    assert path == FINAL_PATH
    # o FakeSigaa decodifica em dict (última chave); conferimos a lista no corpo cru
    corpo = parse_qsl(_ultimo_corpo(rotas), encoding="iso-8859-1")
    assert [v for k, v in corpo if k == "objetivosSustentaveisSelecionados"] == ["4", "17"]
    assert ("obj.pesquisaCientifica", "true") in corpo and ("dispatch", "enviar") in corpo


def _ultimo_corpo(rotas: Rotas) -> str:
    return rotas.corpo_cru


async def test_texto_acima_do_limite_recusado(ambiente):
    rotas, _ = ambiente()
    secoes = {**SECOES_PARCIAL, "atividades_realizadas": "a" * 5001}
    res = await confirmar(E.enviar_relatorio_ic, "701", "parcial", secoes)
    assert res["enviado"] is False and "acima do limite de 5000" in res["erro"]
    assert rotas.envios == []


async def test_campo_desconhecido_recusado(ambiente):
    rotas, _ = ambiente()
    res = await E.enviar_relatorio_ic("701", "parcial", {**SECOES_PARCIAL, "anexos": "x"})
    assert res["token_confirmacao"] is None
    assert any("Campo 'anexos' não existe" in p for p in res["problemas"])
    extra = '<div id="x"><textarea name="obj.novoCampo"></textarea></div>'
    ambiente(form_parcial=form_parcial(extra=extra))
    res = await confirmar(E.enviar_relatorio_ic, "701", "parcial", SECOES_PARCIAL)
    assert res["enviado"] is False and "não conhece" in res["erro"]
    assert rotas.envios == []


async def test_upload_recusado_antes_do_sigaa(ambiente, tmp_path):
    _, fake = ambiente()
    segredo = tmp_path / ".env"
    segredo.write_text("SENHA=x")
    res = await E.enviar_relatorio_ic("701", "parcial", SECOES_PARCIAL, arquivo=str(segredo))
    assert "Por segurança" in res["erro"]
    res = await E.justificar_ausencia_cic("Trabalho", "Doença.", arquivo=str(segredo))
    assert "Por segurança" in res["erro"]
    assert fake.posts == [] and fake.gets == []


async def test_relatorio_sem_campo_de_anexo(ambiente, tmp_path):
    rotas, _ = ambiente()
    pdf = tmp_path / "relatorio.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    res = await E.enviar_relatorio_ic("701", "parcial", SECOES_PARCIAL, arquivo=str(pdf))
    assert any("não tem campo de anexo" in p for p in res["problemas"])
    assert res["previa"]["anexo"]["arquivo"] == "relatorio.pdf" and rotas.envios == []


async def test_relatorio_recusado_pelo_sigaa(ambiente):
    erro = interna(
        "Relatório Parcial de Bolsa",
        "",
        '<ul class="erros"><li>O prazo de envio terminou.</li></ul>',
    )
    rotas, _ = ambiente(resultado_relatorio=erro)
    res = await confirmar(E.enviar_relatorio_ic, "701", "parcial", SECOES_PARCIAL)
    assert res["enviado"] is False and "prazo de envio terminou" in res["erro"]
    assert len(rotas.envios) == 1


async def test_relatorio_timeout_resultado_incerto(ambiente):
    rotas, _ = ambiente()
    rotas.timeout_em = PARCIAL_PATH
    res = await confirmar(E.enviar_relatorio_ic, "701", "parcial", SECOES_PARCIAL)
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "relatorios_ic(atualizar=true)" in res["erro"]


async def test_token_amarrado_ao_rascunho_do_sigaa(ambiente):
    rotas, _ = ambiente()
    previa = await E.enviar_relatorio_ic(
        "701", "parcial", {"outras_atividades": "x"}, finalizar=False
    )
    assert previa["token_confirmacao"]
    rotas.paginas["form_parcial"] = form_parcial(atividades="Rascunho alterado no navegador.")
    res = await E.enviar_relatorio_ic(
        "701",
        "parcial",
        {"outras_atividades": "x"},
        finalizar=False,
        confirmar=True,
        token_confirmacao=previa["token_confirmacao"],
    )
    assert res["gravado"] is False and "parâmetros mudaram" in res["erro"]
    assert rotas.envios == []


async def test_tipo_invalido():
    res = await E.formulario_relatorio_ic(tipo="anual")
    assert "tipo 'anual' inválido" in res["erro"]


# ----------------------------------------------------------------------------- CIC


SECOES_CIC = {"abstract": "New abstract < 1500.", "introducao": "Introdução nova.\nDuas linhas."}


async def test_formulario_trabalho_cic_lista(ambiente):
    rotas, _ = ambiente()
    res = await E.formulario_trabalho_cic()
    assert res["congresso"]["edicao"] == "99º Congresso de Iniciação Científica"
    assert [(p["id"], p["titulo"]) for p in res["planos"]] == [
        ("801", "Plano Fictício de Redes"),
        ("802", "Plano Fictício de Grafos"),
    ]
    assert rotas.aberturas == [] and rotas.envios == []
    res = await E.formulario_trabalho_cic(evento="2077")
    assert "não '2077'" in res["erro"]
    assert (await E.formulario_trabalho_cic(evento="99º"))["planos"]


async def test_formulario_trabalho_cic_abre_plano(ambiente):
    rotas, _ = ambiente()
    res = await E.formulario_trabalho_cic(plano="grafos")
    assert res["plano"]["id"] == "802" and rotas.aberturas[-1]["idPlano"] == "802"
    assert res["coautores"] == ["COAUTORA FICTICIA"]
    assert res["anexos_aceitos"] == ["imagem", "video"] and res["tamanho_maximo_video_mb"] == 1
    resumo = next(c for c in res["campos"] if c["chave"] == "resumo")
    assert resumo["texto_atual"] == "Resumo copiado do relatório."
    assert res["termo_imagem"] and rotas.envios == []


async def test_previa_cic_nao_envia(ambiente, video):
    rotas, _ = ambiente()
    res = await E.submeter_trabalho_cic(
        "801",
        "Título Fictício",
        "Resumo fictício.",
        "redes",
        secoes=SECOES_CIC,
        arquivo=str(video),
        descricao_arquivo="Vídeo do trabalho",
        aceitar_termo_imagem=True,
    )
    assert res["submetido"] is False and res["problemas"] == [], res["problemas"]
    p = res["previa"]
    campos = {c["chave"]: c for c in p["campos"]}
    assert campos["titulo"]["origem"] == "informado" and campos["title"]["origem"] == (
        "mantido do SIGAA"
    )
    assert campos["introducao"]["texto"] == "Introdução nova.\nDuas linhas."
    assert campos["introducao"]["caracteres"] == len("Introdução nova.Duas linhas.")
    assert p["anexo"]["arquivo"] == "video divulgação.mp4" and p["anexo"]["titulo"]
    assert p["coautores"] == ["COAUTORA FICTICIA"] and p["termo_aceito"] is True
    assert "comissão" in res["aviso"]
    assert len(rotas.aberturas) == 1 and rotas.envios == []


async def test_cic_problemas_termo_video_coautor(ambiente):
    rotas, _ = ambiente()
    res = await E.submeter_trabalho_cic(
        "801", "T", "R", "p", autores=["OUTRA PESSOA"], confirmar=True
    )
    assert res["submetido"] is False
    erro = res["erro"]
    assert "termo de autorização" in erro and "vídeo de divulgação" in erro
    assert "coautores informados não batem" in erro
    assert rotas.envios == []


async def test_cic_upload_nao_video(ambiente, tmp_path):
    rotas, _ = ambiente(form_cic=form_cic(video=True))
    pdf = tmp_path / "trabalho.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    res = await E.submeter_trabalho_cic(
        "801", "T", "R", "p", arquivo=str(pdf), descricao_arquivo="x", aceitar_termo_imagem=True
    )
    assert any("deve ser um vídeo" in p for p in res["problemas"])
    grande = tmp_path / "grande.mp4"
    grande.write_bytes(MP4 + b"\x00" * (1024 * 1024))
    res = await E.submeter_trabalho_cic(
        "801", "T", "R", "p", arquivo=str(grande), aceitar_termo_imagem=True
    )
    assert any("máximo do SIGAA é 1 MB" in p for p in res["problemas"])
    assert any("descricao_arquivo" in p for p in res["problemas"])
    assert rotas.envios == []


async def test_cic_submissao_confirmada(ambiente, video):
    rotas, _ = ambiente()
    res = await confirmar(
        E.submeter_trabalho_cic,
        "redes",
        "Trabalho Fictício Final",
        "Resumo <fictício>.",
        "redes; grafos",
        secoes=SECOES_CIC,
        arquivo=str(video),
        descricao_arquivo="Vídeo do trabalho",
        objetivos_ods=["4"],
        aceitar_termo_imagem=True,
    )
    assert res["submetido"] is True and res["confirmado_pelo_sigaa"] is True, res
    assert res["trabalho_registrado"]["codigo"] == "XX0099"
    (p1, up), (p2, avancar), (p3, view) = rotas.envios
    assert (p1, p2, p3) == (FORM_CIC_PATH, FORM_CIC_PATH, VIEW_CIC_PATH)
    c = campos_multipart(up)
    assert c["form:uFileVideo"] == [("video divulgacao.mp4", MP4)]
    assert texto(c, "form:descricaoVideo") == "Vídeo do trabalho"
    assert "form:j_id_jsp_1_70" in c and "form:j_id_jsp_1_82" not in c
    c = campos_multipart(avancar)
    assert texto(c, "form:j_id_jsp_1_82") == "Avançar >>"
    assert texto(c, "form:j_id_jsp_1_45") == "Trabalho Fictício Final"
    assert texto(c, "form:resumo") == "Resumo &lt;fictício&gt;."  # editor rico: HTML escapado
    assert texto(c, "form:txt-introducao") == "Introdução nova.<br />Duas linhas."
    assert texto(c, "form:title") == "Fictitious title"  # mantido
    assert [v.decode() for _, v in c["form:j_id_jsp_1_40"]] == ["4"]
    assert texto(c, "form:j_id_jsp_1_30") == "true" and "form:btnCancel" not in c
    assert "form:uFileVideo" not in c or c["form:uFileVideo"] == []
    assert view["viewResumo:j_id_jsp_2_30"] == "on"
    assert view["viewResumo:j_id_jsp_2_31"] == "Submeter Resumo"
    assert "viewResumo:btnCancel" not in view


async def test_cic_video_ja_anexado_sem_arquivo(ambiente):
    rotas, _ = ambiente(form_cic=form_cic(video=True))
    res = await confirmar(
        E.submeter_trabalho_cic,
        "801",
        "Trabalho Fictício Final",
        "Resumo.",
        "redes",
        aceitar_termo_imagem=True,
    )
    assert res["submetido"] is True
    assert [p for p, _ in rotas.envios] == [FORM_CIC_PATH, VIEW_CIC_PATH]


async def test_cic_dados_recusados_nada_submetido(ambiente):
    volta = form_cic(
        video=True,
        msgs='<ul class="erros"><li>Selecione uma das grandes áreas de conhecimento.</li></ul>',
    )
    rotas, _ = ambiente(form_cic=form_cic(video=True), view_cic=volta)
    res = await confirmar(E.submeter_trabalho_cic, "801", "T", "R", "p", aceitar_termo_imagem=True)
    assert "NADA foi submetido" in res["erro"] and "grandes áreas" in res["erro"]
    assert "resultado_incerto" not in res
    assert [p for p, _ in rotas.envios] == [FORM_CIC_PATH]  # não chegou ao "Submeter Resumo"


async def test_cic_video_recusado_ou_formulario_diferente(ambiente, video):
    args = ("801", "T", "R", "p")
    kw = {"arquivo": str(video), "descricao_arquivo": "Vídeo", "aceitar_termo_imagem": True}
    recusa = form_cic(msgs='<ul class="erros"><li>Aquivo de Vídeo: formato inválido.</li></ul>')
    rotas, _ = ambiente(form_cic_com_video=recusa)
    res = await confirmar(E.submeter_trabalho_cic, *args, **kw)
    assert "não aceitou o vídeo; NADA foi submetido" in res["erro"]
    assert "formato inválido" in res["erro"] and len(rotas.envios) == 1
    novo_campo = '<tr><td colspan="3"><textarea name="form:j_id_jsp_1_99"></textarea></td></tr>'
    rotas, _ = ambiente(form_cic_com_video=form_cic(video=True, extra=novo_campo))
    res = await confirmar(E.submeter_trabalho_cic, *args, **kw)
    assert "voltou diferente" in res["erro"] and len(rotas.envios) == 1


async def test_cic_timeout_na_submissao_final(ambiente):
    rotas, _ = ambiente(form_cic=form_cic(video=True))
    rotas.timeout_em = VIEW_CIC_PATH
    res = await confirmar(E.submeter_trabalho_cic, "801", "T", "R", "p", aceitar_termo_imagem=True)
    assert res["submetido"] is None and res["resultado_incerto"] is True
    assert "trabalhos_cic(atualizar=true)" in res["erro"]


async def test_cic_timeout_antes_da_submissao_final(ambiente):
    rotas, _ = ambiente(form_cic=form_cic(video=True))
    rotas.timeout_em = FORM_CIC_PATH
    res = await confirmar(E.submeter_trabalho_cic, "801", "T", "R", "p", aceitar_termo_imagem=True)
    assert "NADA foi submetido" in res["erro"] and "resultado_incerto" not in res


async def test_cic_periodo_encerrado_e_cpf(ambiente):
    cpf = (
        '<tr><th>CPF do Autor:</th><td><input type="text" name="form:j_id_jsp_1_9" value="" />'
        "</td></tr>"
    )
    ambiente(form_cic=form_cic(video=True, periodo="01/10/2001 a 30/10/2001", extra=cpf))
    res = await E.submeter_trabalho_cic("801", "T", "R", "p", aceitar_termo_imagem=True)
    assert any("terminou em 30/10/2001" in p for p in res["problemas"])
    assert any("CPF" in p for p in res["problemas"]) and res["token_confirmacao"] is None


async def test_cic_sem_congresso(ambiente):
    rotas, _ = ambiente(lista_cic=portal(ops="Não há Congresso de Iniciação Científica ativo."))
    res = await E.formulario_trabalho_cic()
    assert res["planos"] == [] and res["congresso"] is None
    assert "Não há Congresso" in res["mensagens"][0]
    res = await E.submeter_trabalho_cic("801", "T", "R", "p", aceitar_termo_imagem=True)
    assert "Nenhum plano disponível" in res["erro"] and rotas.aberturas == []


async def test_cic_plano_inexistente_nao_abre(ambiente):
    rotas, _ = ambiente()
    res = await E.submeter_trabalho_cic("astronomia", "T", "R", "p")
    assert "não encontrado" in res["erro"] and "id 801" in res["erro"]
    assert rotas.aberturas == [] and rotas.envios == []


# ----------------------------------------------------------------------------- justificativa


async def test_previa_justificativa(ambiente, tmp_path):
    rotas, _ = ambiente()
    atestado = tmp_path / "atestado.pdf"
    atestado.write_bytes(b"%PDF-1.4\n%%EOF\n")
    res = await E.justificar_ausencia_cic("fictício final", "Estava doente.", str(atestado))
    assert res["justificado"] is False and res["problemas"] == []
    p = res["previa"]
    assert p["trabalho"] == "Trabalho Fictício Final" and p["congresso"] == "99º"
    assert p["campos"] == [
        {
            "chave": "justificativa",
            "rotulo": "Justificativa da Ausência",
            "texto": "Estava doente.",
            "caracteres": 14,
            "limite": 1000,
            "origem": "informado",
        }
    ]
    assert p["anexo"]["arquivo"] == "atestado.pdf" and rotas.envios == []
    assert "ALUNO" not in str(res)


async def test_justificativa_confirmada(ambiente, tmp_path):
    rotas, _ = ambiente()
    atestado = tmp_path / "atestado.pdf"
    atestado.write_bytes(b"%PDF-1.4\n%%EOF\n")
    res = await confirmar(
        E.justificar_ausencia_cic, "XX0099", "Estava doente.", str(atestado)
    )  # pelo código (Meus Trabalhos)
    assert res["justificado"] is True and res["confirmado_pelo_sigaa"] is True
    [(path, req)] = rotas.envios
    c = campos_multipart(req)
    assert path == JUST_PATH
    assert texto(c, "form:observacao") == "Estava doente."
    assert c["form:j_id_jsp_3_20"] == [("atestado.pdf", b"%PDF-1.4\n%%EOF\n")]
    assert texto(c, "form:j_id_jsp_3_22") == "Cadastrar" and "form:j_id_jsp_3_23" not in c
    assert "form:observacao_count" not in c


async def test_justificativa_trabalho_errado_limite_e_sem_token(ambiente):
    rotas, _ = ambiente()
    res = await E.justificar_ausencia_cic("Outro trabalho", "x" * 1001)
    assert any("não corresponde" in p for p in res["problemas"])
    assert any("acima do limite de 1000" in p for p in res["problemas"])
    res = await E.justificar_ausencia_cic("Final", "Doença.", confirmar=True)
    assert res["justificado"] is False and "token_confirmacao" in res["erro"]
    assert rotas.envios == []


async def test_justificativa_fora_do_periodo(ambiente):
    msg = (
        "Não é permitido realizar justificativa de ausência fora do período determinado no "
        "calendário do Congresso de Iniciação Científica e Tecnológica."
    )
    ambiente(justificativa=portal(ops=msg))
    res = await E.justificar_ausencia_cic("Final", "Doença.")
    assert "fora do período" in res["erro"] and "justificado" not in res


async def test_justificativa_timeout(ambiente):
    rotas, _ = ambiente()
    rotas.timeout_em = JUST_PATH
    res = await confirmar(E.justificar_ausencia_cic, "Final", "Doença.")
    assert res["justificado"] is None and res["resultado_incerto"] is True
