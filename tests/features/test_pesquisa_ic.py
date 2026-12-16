"""Pesquisa / Iniciação Científica: parsers (HTML sintético) e fluxos no FakeSigaa.

O HTML copia a estrutura real (tags, classes, ids, legendas) mapeada em
docs/features/pesquisa_ic.md; todo o conteúdo (nomes, códigos, títulos, ids) é fictício.
"""

from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import pesquisa_ic as p
from sigaa_mcp.parsers import soup_of

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    '<div class="alert alert-warning alert-dismissible"><div class="conteudo"><ul>'
    "<li>O sistema será reiniciado às 22:00 para fins de atualização.</li></ul></div></div>"
)
PDF = b"%PDF-1.4\n% certificado ficticio\n%%EOF\n"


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
<ul>
 <li><span>Pesquisa</span><ul>
  {
    _sub(
        "Projeto de Pesquisa",
        '<li><a href="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta'
        '&popular=true">Consultar Projetos</a></li>',
        _m("j_p1", "Projetos que Participo"),
    )
}
  {
    _sub(
        "Plano de Trabalho",
        '<li><a href="/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente">'
        "Meus Planos de Trabalho</a></li>",
    )
}
  {_sub("Certificados e Declarações", _m("j_p2", "Iniciação Científica"))}
  {
    _sub(
        "Congresso de Iniciação Científica",
        _m("j_p3", "Submeter Trabalho Completo"),
        '<li><a href="/sigaa/pesquisa/resumoCongresso.do?dispatch=listarResumosAutor">'
        "Meus Trabalhos</a></li>",
        _m("j_p4", "Certificados"),
        _m("j_p5", "Justificar Ausência - Autor"),
    )
}
 </ul></li>
 <li><span>Extensão</span><ul>
  {_m("j_e1", "Meus Planos de Trabalho")}
  {_m("j_e2", "Certificados e Declarações")}
 </ul></li>
 <li><span>Monitoria</span><ul>
  {_m("j_m1", "Consultar Projetos")}
  {_sub("Meus Certificados", _m("j_m2", "Certificados de Projetos"))}
 </ul></li>
 <li><span>Ações Associadas</span><ul>
  {_m("j_a1", "Consultar Ações Associadas")}
  {_m("j_a2", "Meus Planos de Trabalho")}
  {_m("j_a3", "Certificados e Declaracões")}
 </ul></li>
</ul>"""


def portal(ops: str = "") -> str:
    """Portal beta com o menu (seções Pesquisa, Extensão, Monitoria, Ações Associadas).
    ``ops``: mensagem "Ops!" (o SIGAA volta ao portal quando não há dados)."""
    alerta = (
        '<div class="alert alert-danger alert-dismissible" role="alert">'
        '<button type="button" class="close"><span>&times;</span>'
        '<span class="sr-only">Fechar</span></button><div class="conteudo">'
        f"<p><b>Ops!</b></p><ul><li>{ops}</li></ul></div></div>"
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form">
<input type="hidden" name="javax.faces.ViewState" value="j_id1">
{MENU}
</form></body></html>"""


def interna(titulo: str, corpo: str) -> str:
    """Página interna (layout clássico: ``#conteudo`` + breadcrumb ``h2``)."""
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<div id="conteudo"><h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt;
{titulo}</h2>{corpo}</div></body></html>"""


MEUS_PLANOS = interna(
    "Meus Planos de Trabalho",
    """
<div class="infoAltRem"><img src="/sigaa/img/pesquisa/view.gif"/>: Visualizar Plano de Trabalho
</div>
<table class="listagem"><caption>Planos de Trabalho</caption>
<thead><tr><th> Projeto de Pesquisa </th><th> Discente Ativo</th><th> Modalidade da Bolsa </th>
<th> Status </th><th></th></tr></thead>
<tbody>
<tr class="orientador"><td colspan="5"><b>Orientador:</b> PROFESSORA EXEMPLO UM </td></tr>
<tr class="linhaPar"><td><a href="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=view&amp;id=11">PVN0001-2026</a></td>
<td> ALUNO FICTICIO </td><td> PIBIC </td><td> EM ANDAMENTO </td>
<td nowrap="nowrap"><a href="/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=view&amp;obj.id=101"><img alt="Visualizar Plano de Trabalho" src="/sigaa/img/pesquisa/view.gif" title="Visualizar Plano de Trabalho"/></a></td></tr>
<tr class="orientador"><td colspan="5"><b>Orientador:</b> PROFESSOR EXEMPLO DOIS </td></tr>
<tr class="linhaImpar"><td><a href="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=view&amp;id=12">PVC0002-2025</a></td>
<td> ALUNO FICTICIO </td><td> VOLUNTÁRIO (IT) </td><td> FINALIZADO </td>
<td nowrap="nowrap"><a href="/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=view&amp;obj.id=102"><img alt="Visualizar Plano de Trabalho" src="/sigaa/img/pesquisa/view.gif" title="Visualizar Plano de Trabalho"/></a></td></tr>
</tbody>
<tfoot><tr><td colspan="5"> 2 planos de trabalho encontrados </td></tr></tfoot></table>""",
)


def detalhe_plano(titulo: str, cota: str) -> str:
    return interna(
        "Plano de Trabalho",
        f"""
<form name="formPlanoTrabalho" action="/sigaa/pesquisa/planoTrabalho/wizard.do" method="post">
<table class="formulario" width="100%"><tbody>
<tr><th width="20%"><b>Projeto de Pesquisa:<b></b></b></th>
<td> PVN0001-2026 - Projeto Fictício de Pesquisa </td></tr>
<tr><th><b>Orientador:</b></th><td> PROFESSORA EXEMPLO UM</td></tr>
<tr><th><b>Centro:</b></th><td> CAMPUS EXEMPLO</td></tr>
<tr><th><b>Discente:</b></th><td> 000000000 - ALUNO FICTICIO </td></tr>
<tr><th><b>Tipo de Bolsa:</b></th><td> PIBIC</td></tr>
<tr><th><b>Status do Plano:</b></th><td> EM ANDAMENTO </td></tr>
<tr><th><b>Edital:</b></th><td> EDITAL Nº 01/2026/EXEMPLO</td></tr>
<tr><th><b>Cota:</b></th><td> {cota}</td></tr>
<tr><td class="subFormulario" colspan="2"> Corpo do Plano de Trabalho</td></tr>
<tr><th colspan="2" style="text-align: left;"><b>Título</b></th></tr>
<tr><td colspan="2"><p>{titulo}</p></td></tr>
<tr><th colspan="2" style="text-align: left;"><b>Objetivos</b></th></tr>
<tr><td colspan="2"><p>Objetivo fictício.</p></td></tr>
<tr><td colspan="2"><div><table class="subFormulario" id="cronograma">
<caption>Cronograma de Atividades</caption>
<thead><tr><th>Atividade</th><th>2026</th></tr></thead>
<tr><th> ETAPA FICTÍCIA <input type="hidden" name="telaCronograma.atividade" value="X"/></th>
<td class="selecionado"></td></tr></table></div></td></tr>
</tbody></table></form>""",
    )


PARTICIPO_VAZIO = interna(
    "Projetos que Participo",
    """
<form id="form" name="form" method="post" action="/sigaa/projetos/MembroProjeto/projetos_que_participo.jsf">
<input type="hidden" name="form" value="form"/>
<div class="infoAltRem"><img src="/sigaa/img/pesquisa/view.gif"/> : Emitir Declaração
<img src="/sigaa/img/view.gif"/> : Visualizar Projeto</div>
<table class="listagem"><caption class="listagem">Lista dos projetos que o usuário participa</caption>
<thead><tr><th style="width: 40%">Projeto</th><th>Categoria</th><th>Função</th><th>Ch</th>
<th>Início</th><th>Fim</th><th>Situação</th><th></th><th></th></tr></thead>
<tbody><tr><td colspan="6" align="center"><font color="red">Não há membros de equipe cadastrados
em ações ativas coordenadas pelo usuário atual.</font></td></tr></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id2"/></form>""",
)

PARTICIPO = PARTICIPO_VAZIO.replace(
    """<tbody><tr><td colspan="6" align="center"><font color="red">Não há membros de equipe cadastrados
em ações ativas coordenadas pelo usuário atual.</font></td></tr></tbody>""",
    """<tbody><tr class="linhaPar"><td>Projeto Fictício de Dados</td><td>DISCENTE</td>
<td>COLABORADOR</td><td>4</td><td>01/03/2026</td><td>28/02/2027</td><td>EM EXECUÇÃO</td>
<td><a href="#"><img src="/sigaa/img/pesquisa/view.gif"/></a></td>
<td><a href="#"><img src="/sigaa/img/view.gif"/></a></td></tr>
<tr class="linhaImpar"><td>Outro Projeto Fictício</td><td>DISCENTE</td><td>BOLSISTA</td>
<td>20</td><td>01/03/2025</td><td>28/02/2026</td><td>CONCLUÍDO</td><td></td><td></td></tr></tbody>""",
)

FORM_CONSULTA = interna(
    "Lista de Projeto de Pesquisa",
    """
<form name="projetoPesquisaForm" method="post" action="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do">
<input type="hidden" name="dispatch" id="dispatch"/>
<input type="hidden" name="buscar" value="true"/>
<input type="hidden" name="finalidadeBusca" value="6"/>
<table class="formulario"><caption>Critérios de Busca dos Projetos</caption><tbody>
<tr><td><input type="checkbox" name="filtros" id="tipoProjeto" value="2"/></td>
<td><input type="radio" name="obj.interno" value="true" checked="checked"/></td></tr>
<tr><td><input type="checkbox" name="filtros" id="anoProjeto" value="10"/></td>
<td><input type="text" name="obj.codigo.ano" value=""/></td></tr>
<tr><td><input type="checkbox" name="filtros" id="titulo" value="20"/></td>
<td><input type="text" name="titulo" value=""/></td></tr>
<tr><td><select name="centro.id"><option value="-1">-- SELECIONE --</option></select></td></tr>
</tbody></table>
<input type="button" value="Buscar" onclick=" submitMethod('list', this); "/>
</form>""",
)

RESULTADO_BUSCA = FORM_CONSULTA.replace(
    "</form>",
    """</form>
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Projeto</div>
<table class="listagem"><caption> Projetos de Pesquisa encontrados ( 3 ) </caption>
<thead><tr><th> Código </th><th> Centro </th><th width="40%"> Título/Coordenador </th>
<th> Tipo </th><th> Situação </th><th> Data de Cadastro </th><th></th><th></th></tr></thead>
<tbody>
<tr class="ano"><td colspan="9"> 2026 </td></tr>
<tr class="linhaPar"><td> PVN0001-2026 </td><td> CENTRO1 </td>
<td> Análise Fictícia de Dados <br/><i>COORDENADORA FICTICIA</i></td><td> INT </td>
<td> EM EXECUÇÃO </td><td> 10/04/2026 </td>
<td><a href="/sigaa/pesquisa/projetoPesquisa/criarProjetoPesquisa.do?dispatch=view&amp;id=1"><img alt="Visualizar Projeto" src="/sigaa/img/view.gif" title="Visualizar Projeto"/></a></td></tr>
<tr class="linhaImpar"><td> PVC0002-2026 </td><td> CENTRO2 </td>
<td> Dados Abertos Fictícios <br/><i>COORDENADOR FICTICIO</i></td><td> EXT </td>
<td> EM EXECUÇÃO </td><td> 11/04/2026 </td><td></td></tr>
<tr class="ano"><td colspan="9"> 2025 </td></tr>
<tr class="linhaPar"><td> PIN0003-2025 </td><td> CENTRO1 </td>
<td> Banco de Dados Fictício <br/><i>OUTRA COORDENADORA</i></td><td> INT </td>
<td> FINALIZADO </td><td> 12/05/2025 </td><td></td></tr>
</tbody></table>""",
)

RELATORIOS_FINAIS = interna(
    "Relatórios Finais de Iniciação Científica",
    """
<div class="infoAltRem"><img src="/sigaa/img/pesquisa/view.gif"/>: Visualizar Relatório</div>
<table class="listagem"><caption>Meus Relatórios Finais de Iniciação Científica</caption>
<thead><tr><th> Cota </th><th> Orientador </th><th> Última modificação em </th>
<th> Submetido? </th><th> Parecer Emitido? </th><th></th></tr></thead>
<tbody>
<tr class="linhaPar"><td>PIBIC2025/2026</td><td> PROFESSORA EXEMPLO UM </td>
<td nowrap="nowrap"> 14/08/2026 15:52</td><td align="center"> Sim </td><td align="center"> Não </td>
<td><a href="/sigaa//pesquisa/relatorioBolsaFinal.do?idRelatorio=1&amp;dispatch=view"><img alt="Visualizar Relatório" src="/sigaa/img/pesquisa/view.gif" title="Visualizar Relatório"/></a></td></tr>
<tr class="linhaImpar"><td></td><td> PROFESSOR EXEMPLO DOIS </td><td nowrap="nowrap"> 21/08/2025 16:13</td>
<td align="center"> Sim </td><td align="center"> Sim </td><td></td></tr>
</tbody></table>""",
)

OPS_PARCIAIS = (
    "Não foram encontrados relatórios parciais de iniciação científica submetidos por você"
)

TRABALHOS_CIC = interna(
    "Resumos para Congresso de Iniciação Científica",
    """
<div class="infoAltRem"><img src="/sigaa/img/alterar.gif"/>: Editar Trabalho
<img src="/sigaa/img/view.gif"/>: Visualizar Trabalho</div>
<table class="listagem"><caption>Trabalhos para Congressos de Iniciação Científica</caption>
<thead><tr><th> Código </th><th> Título </th><th> Minha Participação </th><th> Data de Envio </th>
<th> Status </th><th> Painel Nº </th><th></th></tr></thead>
<tbody>
<tr><td class="subFormulario" colspan="7"> 35º CIC (2026) </td></tr>
<tr class="linhaPar"><td> XX0001 </td><td> Trabalho Fictício Um </td><td> AUTOR </td>
<td nowrap="nowrap"> 14/08/2026 16:52</td><td align="center"> AVALIADO </td><td align="center"> 12 </td>
<td><a href="/sigaa//pesquisa/resumoCongresso.do?id=1&amp;dispatch=view"><img alt="Visualizar Resumo" src="/sigaa/img/view.gif" title="Visualizar Trabalho"/></a></td></tr>
<tr><td class="subFormulario" colspan="7"> 34º CIC (2025) </td></tr>
<tr class="linhaImpar"><td> XX0002 </td><td> Trabalho Fictício Dois </td><td> CO_AUTOR </td>
<td nowrap="nowrap"> 29/08/2025 16:04</td><td align="center"> APRESENTAÇÃO AUTORIZADA </td>
<td align="center"></td><td></td></tr>
</tbody></table>""",
)

FORM_CERT_IC = "j_id_jsp_1_1"
CERT_IC = interna(
    "Certificados e Declarações das participações em planos de trabalho",
    f"""
<form id="{FORM_CERT_IC}" name="{FORM_CERT_IC}" method="post"
 action="/sigaa/pesquisa/declaracoesPesquisa/lista_declaracao_bolsista_plano_trabalho.jsf">
<input type="hidden" name="{FORM_CERT_IC}" value="{FORM_CERT_IC}"/>
<div class="infoAltRem"><img src="/sigaa/img/comprovante.png"/>: Emitir Declaração
<img src="/sigaa/img/pesquisa/certificado.png"/>: Emitir Certificado</div>
<table class="listagem" width="100%"><caption>Lista dos meus Planos de trabalho</caption>
<thead><tr><th><b>Código</b></th><th><b>Plano de Trabalho</b></th><th><b>Orientador</b></th>
<th><b>Tipo de Bolsa</b></th><th><b>Período do Discente</b></th><th></th></tr></thead>
<tbody>
<tr class=""><td> PVN0001-2026 </td><td> Plano Fictício Atual </td><td> PROFESSORA EXEMPLO UM </td>
<td> PIBIC </td><td> 01/09/2026 - 31/08/2027 </td>
<td>{jsf_link(FORM_CERT_IC, "j_id_jsp_1_4", '<img src="/sigaa/img/comprovante.png"/>', ",'id':'501'", "Emitir Declaração")}</td></tr>
<tr class=""><td> PVC0002-2025 </td><td> Plano Fictício Antigo </td><td> PROFESSOR EXEMPLO DOIS </td>
<td> VOLUNTÁRIO (IT) </td><td> 01/08/2025 - 31/08/2026 </td>
<td>{jsf_link(FORM_CERT_IC, "j_id_jsp_1_5", '<img src="/sigaa/img/pesquisa/certificado.png"/>', ",'id':'502'", "Emitir Certificado")}</td></tr>
</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"/></form>""",
)


def _opcoes(idp: str, jid: str) -> str:
    return f"""<tr class="linhaPar no-hover" id="trOpcoes{
        idp
    }" style="display: none"><td colspan="5">
<ul class="listaOpcoes"><li id="btnCertificadoApreOnline">{
        jsf_link(
            "formListagem",
            f"formListagem:{jid}",
            " Certificação de Apresentação Online ",
            f",'idProcesso':'{idp}'",
            "Certificação de Apresentação Online",
        )
    }</li><li style="clear: both;"></li></ul></td></tr>"""


CERT_CIC = interna(
    "Emitir Certificados de Autor",
    f"""
<form id="formListagem" name="formListagem" method="post"
 action="/sigaa/pesquisa/certificados_CIC/listar_autor_certificado.jsf">
<input type="hidden" name="formListagem" value="formListagem"/>
<div class="infoAltRem"><img src="/sigaa/img/biblioteca/emprestimos_ativos.png"/>: Visualizar Menu</div>
<table class="listagem table-striped" id="lista-solicitacoes">
<caption>Trabalhos de Congressos de Iniciação Científica (3)</caption>
<thead><tr><th>Código</th><th>Título</th><th>Minha Participação</th><th>Status</th><th width="1%"></th></tr></thead>
<tbody>
<tr><td colspan="5" class="subFormulario"> 35º CIC (2026) </td></tr>
<tr class="linhaPar"><td>XX0001</td><td>Trabalho Fictício Um</td><td>AUTOR</td><td>AVALIADO</td>
<td><img src="/sigaa/img/biblioteca/emprestimos_ativos.png" title="Visualizar Menu" onclick="exibirOpcoes(901);"/></td></tr>
{_opcoes("901", "certificadoApreOnline")}
<tr class="linhaImpar"><td>XX0003</td><td>Trabalho Fictício Três</td><td>COAUTOR</td><td>AVALIADO</td>
<td><img src="/sigaa/img/biblioteca/emprestimos_ativos.png" title="Visualizar Menu" onclick="exibirOpcoes(903);"/></td></tr>
{_opcoes("903", "certificadoApreOnlinej_id_1")}
<tr><td colspan="5" class="subFormulario"> 34º CIC (2025) </td></tr>
<tr class="linhaPar"><td>XX0002</td><td>Trabalho Fictício Dois</td><td>AUTOR</td><td>APRESENTAÇÃO AUTORIZADA</td>
<td><img src="/sigaa/img/biblioteca/emprestimos_ativos.png" title="Visualizar Menu" onclick="exibirOpcoes(902);"/></td></tr>
<tr class="linhaPar no-hover" id="trOpcoes902" style="display: none"><td colspan="5"><ul class="listaOpcoes">
<div id="formListagem:j_id_jsp_9_12" style="text-align: center;"> Não há certificados disponíveis
para o trabalho selecionado. </div><li style="clear: both;"></li></ul></td></tr>
</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4"/></form>""",
)


# --------------------------------------------------------------------------- unitários


def test_link_menu_escolhe_pela_secao():
    soup = soup_of(portal())
    a = p.link_menu(soup, "Ações Associadas", "Meus Planos de Trabalho")
    assert "j_a2" in a["onclick"]  # não o "Meus Planos de Trabalho" da Extensão
    a = p.link_menu(soup, "Ações Associadas", "Certificados e Declara")
    assert "j_a3" in a["onclick"]  # grafia "Declaracões"; não o da Extensão
    a = p.link_menu(soup, *p.MENU_CERTIFICADOS_CIC)
    assert "j_p4" in a["onclick"]  # "Certificados" do CIC, não "Certificados de Projetos"
    assert "j_p2" in p.link_menu(soup, *p.MENU_CERTIFICADOS_IC)["onclick"]
    assert "j_p1" in p.link_menu(soup, *p.MENU_PROJETOS_QUE_PARTICIPO)["onclick"]
    assert p.link_menu(soup, "Pesquisa", "Inexistente") is None


def test_mensagens_le_ops_do_portal_e_ignora_aviso_global():
    msgs = p.mensagens(portal(OPS_PARCIAIS))
    assert msgs == ["Ops! " + OPS_PARCIAIS]
    assert p.mensagens(portal()) == []


def test_parse_meus_planos():
    planos, urls, msgs = p.parse_meus_planos(MEUS_PLANOS)
    assert msgs == []
    assert [x.projeto for x in planos] == ["PVN0001-2026", "PVC0002-2025"]
    assert [x.orientador for x in planos] == ["PROFESSORA EXEMPLO UM", "PROFESSOR EXEMPLO DOIS"]
    assert planos[1].modalidade == "VOLUNTÁRIO (IT)" and planos[1].situacao == "FINALIZADO"
    assert urls[0].endswith("dispatch=view&obj.id=101")
    texto = str(planos)
    assert "ALUNO FICTICIO" not in texto  # coluna "Discente Ativo" não é devolvida


def test_parse_meus_planos_vazio_e_layout_estranho():
    assert p.parse_meus_planos(portal("Você não possui planos de trabalho."))[2] == [
        "Ops! Você não possui planos de trabalho."
    ]
    with pytest.raises(SigaaError, match="layout"):
        p.parse_meus_planos(interna("Meus Planos", "<p>nada</p>"))


def test_parse_detalhe_plano():
    plano = p.PlanoIC(projeto="PVN0001-2026")
    p.parse_detalhe_plano(
        detalhe_plano("Título Fictício do Plano", "PIBIC2026/2027 (01/09/2026 a 31/08/2027)"),
        plano,
    )
    assert plano.titulo == "Título Fictício do Plano"
    assert plano.projeto_titulo == "Projeto Fictício de Pesquisa"
    assert plano.edital == "EDITAL Nº 01/2026/EXEMPLO"
    assert (plano.vigencia_inicio, plano.vigencia_fim) == ("01/09/2026", "31/08/2027")
    assert plano.modalidade == "PIBIC" and plano.situacao == "EM ANDAMENTO"
    assert "000000000" not in str(plano)  # linha "Discente" ignorada
    sem = p.parse_detalhe_plano(portal("Plano não encontrado."), p.PlanoIC())
    assert sem.erro_detalhe == "Ops! Plano não encontrado."


def test_parse_projetos_que_participo():
    projetos, msgs = p.parse_projetos_que_participo(PARTICIPO_VAZIO)
    assert projetos == [] and "Não há membros de equipe" in msgs[0]
    projetos, msgs = p.parse_projetos_que_participo(PARTICIPO)
    assert msgs == [] and len(projetos) == 2
    x = projetos[0]
    assert (x.titulo, x.categoria, x.funcao, x.carga_horaria) == (
        "Projeto Fictício de Dados",
        "DISCENTE",
        "COLABORADOR",
        "4",
    )
    assert (x.inicio, x.fim, x.situacao) == ("01/03/2026", "28/02/2027", "EM EXECUÇÃO")


def test_parse_busca_projetos():
    projetos, msgs = p.parse_busca_projetos(RESULTADO_BUSCA)
    assert msgs == [] and len(projetos) == 3
    x = projetos[0]
    assert x.titulo == "Análise Fictícia de Dados" and x.coordenador == "COORDENADORA FICTICIA"
    assert (x.codigo, x.centro, x.tipo, x.situacao, x.data_cadastro, x.ano) == (
        "PVN0001-2026",
        "CENTRO1",
        "INT",
        "EM EXECUÇÃO",
        "10/04/2026",
        "2026",
    )
    assert projetos[2].ano == "2025"
    assert p.parse_busca_projetos(FORM_CONSULTA) == (
        [],
        ["Nenhum projeto encontrado com esses critérios."],
    )


def test_submissao_busca_projetos_filtros_repetidos_na_url():
    sub = p.submissao_busca_projetos(FORM_CONSULTA, "https://x/sigaa/a.do", "dados", 2026)
    assert sub.data["dispatch"] == "list"
    assert sub.data["filtros"] == p.FILTRO_TITULO and sub.data["titulo"] == "dados"
    assert sub.data["obj.codigo.ano"] == "2026"
    assert sub.url == "https://x/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?filtros=10"
    sub = p.submissao_busca_projetos(FORM_CONSULTA, "https://x/", None, 2025)
    assert sub.data["filtros"] == p.FILTRO_ANO and "?" not in sub.url
    with pytest.raises(SigaaError, match="termo"):
        p.submissao_busca_projetos(FORM_CONSULTA, "https://x/", None, None)
    with pytest.raises(SigaaError, match="não encontrado"):
        p.submissao_busca_projetos(portal(), "https://x/", "a", None)


def test_parse_relatorios():
    rels, msgs = p.parse_relatorios(RELATORIOS_FINAIS, "final")
    assert msgs == [] and len(rels) == 2
    assert rels[0].cota == "PIBIC2025/2026" and rels[0].orientador == "PROFESSORA EXEMPLO UM"
    assert rels[0].ultima_modificacao == "14/08/2026 15:52"
    assert (rels[0].submetido, rels[0].parecer_emitido) == (True, False)
    assert rels[1].cota is None and rels[1].parecer_emitido is True
    assert rels[0].campos["Submetido?"] == "Sim"
    assert p.parse_relatorios(portal(OPS_PARCIAIS), "parcial") == ([], ["Ops! " + OPS_PARCIAIS])


def test_parse_trabalhos_cic():
    trabalhos, msgs = p.parse_trabalhos_cic(TRABALHOS_CIC)
    assert msgs == []
    assert [(t.edicao, t.codigo, t.participacao, t.painel) for t in trabalhos] == [
        ("35º CIC (2026)", "XX0001", "AUTOR", "12"),
        ("34º CIC (2025)", "XX0002", "CO_AUTOR", None),
    ]
    assert trabalhos[0].data_envio == "14/08/2026 16:52" and trabalhos[0].status == "AVALIADO"


def test_certificados_ic_e_cic():
    ic, msgs = p.certificados_ic_html(CERT_IC)
    assert msgs == []
    assert [(c.item, c.documento, c.codigo, c.periodo) for c, _ in ic] == [
        ("ic1", "declaracao", "PVN0001-2026", "01/09/2026 - 31/08/2027"),
        ("ic2", "certificado", "PVC0002-2025", "01/08/2025 - 31/08/2026"),
    ]
    assert ic[0][0].titulo == "Plano Fictício Atual" and ic[0][0].bolsa == "PIBIC"
    cic, sem, msgs = p.certificados_cic_html(CERT_CIC)
    assert msgs == []
    assert [(c.item, c.codigo, c.edicao, c.participacao) for c, _ in cic] == [
        ("cic1", "XX0001", "35º CIC (2026)", "AUTOR"),
        ("cic2", "XX0003", "35º CIC (2026)", "COAUTOR"),
    ]
    assert cic[0][0].documento == "Certificação de Apresentação Online"
    assert "'idProcesso':'903'" in cic[1][1]["onclick"]
    assert [(s.codigo, s.edicao) for s in sem] == [("XX0002", "34º CIC (2025)")]
    assert sem[0].mensagem.startswith("Não há certificados disponíveis")
    vazio = p.certificados_cic_html(portal("Você não possui trabalhos."))
    assert vazio == ([], [], ["Ops! Você não possui trabalhos."])


def test_escolher_item():
    itens = [c for c, _ in p.certificados_ic_html(CERT_IC)[0]]
    assert p.escolher_item(itens, "IC2", "certificado").codigo == "PVC0002-2025"
    assert p.escolher_item(itens, "pvn0001-2026", "certificado").item == "ic1"
    assert p.escolher_item(itens, "antigo", "certificado").item == "ic2"
    with pytest.raises(SigaaError, match="mais de um"):
        p.escolher_item(itens, "fictício", "certificado")
    with pytest.raises(SigaaError, match="não encontrado.*ic1"):
        p.escolher_item(itens, "ic9", "certificado")


# --------------------------------------------------------------------------- integração


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, html=texto)


def _pdf(nome: str) -> httpx.Response:
    return httpx.Response(
        200,
        content=PDF,
        headers={
            "content-type": "application/pdf",
            "content-disposition": f"attachment; filename={nome}",
        },
    )


class Rotas:
    """Rotas do FakeSigaa para Pesquisa; ``paginas`` sobrescreve páginas por chave."""

    def __init__(self, **paginas: str):
        self.paginas = {
            "portal": portal(),
            "planos": MEUS_PLANOS,
            "consulta": FORM_CONSULTA,
            "busca": RESULTADO_BUSCA,
            "rel_parcial": portal(OPS_PARCIAIS),
            "rel_final": RELATORIOS_FINAIS,
            "cic": TRABALHOS_CIC,
            "j_p1": PARTICIPO,
            "j_p2": CERT_IC,
            "j_p4": CERT_CIC,
            **paginas,
        }
        self.buscas: list[tuple[dict, dict]] = []
        self.emitidos: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path, params = req.url.path, req.url.params
        pg = self.paginas
        if req.method == "GET":
            if path == PORTAL_PATH:
                return _html(pg["portal"])
            if path.endswith("planoTrabalho/wizard.do"):
                if params.get("dispatch") == "listarPorDiscente":
                    return _html(pg["planos"])
                if params.get("dispatch") == "view":
                    oid = params.get("obj.id")
                    return _html(detalhe_plano(f"Plano {oid}", "COTA (01/09/2026 a 31/08/2027)"))
            if path.endswith("buscarProjetos.do") and params.get("dispatch") == "consulta":
                return _html(pg["consulta"])
            if path.endswith("relatorioBolsaParcial.do"):
                return _html(pg["rel_parcial"])
            if path.endswith("relatorioBolsaFinal.do"):
                return _html(pg["rel_final"])
            if path.endswith("resumoCongresso.do"):
                return _html(pg["cic"])
            return None
        if path == PORTAL_PATH:
            for jid in ("j_p1", "j_p2", "j_p4", "j_a1", "j_a2", "j_a3"):
                if f"form:{jid}" in dados and jid in pg:
                    return _html(pg[jid])
            for proibido in ("j_p3", "j_p5"):  # submeter / justificar: nunca
                assert f"form:{proibido}" not in dados
            return None
        if path.endswith("buscarProjetos.do"):
            self.buscas.append((dados, parse_qs(req.url.query.decode())))
            return _html(pg["busca"])
        if path.endswith("lista_declaracao_bolsista_plano_trabalho.jsf"):
            self.emitidos.append(dados)
            return _pdf("CERTIFICADO_BOLSISTA_000.pdf")
        if path.endswith("listar_autor_certificado.jsf"):
            self.emitidos.append(dados)
            if dados.get("idProcesso") == "903":
                return _html(portal("Certificado indisponível no momento."))
            return _pdf("certificado_autor.pdf")
        return None


async def test_buscar_planos_com_detalhe():
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    r = await p.buscar_planos(c)
    assert r["total"] == 2 and r["mensagens"] == []
    assert [x["titulo"] for x in r["planos"]] == ["Plano 101", "Plano 102"]
    assert r["planos"][0]["vigencia_fim"] == "31/08/2027"
    assert r["planos"][1]["orientador"] == "PROFESSOR EXEMPLO DOIS"  # da lista, não do detalhe
    assert sum("wizard.do" in g for g in fake.gets) == 3
    sem = await p.buscar_planos(c, detalhar=False)
    assert sem["planos"][0]["titulo"] is None
    await c.aclose()


async def test_projetos_que_participo_e_busca():
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    projetos, msgs = await p.buscar_projetos_que_participo(c)
    assert len(projetos) == 2 and msgs == []
    assert any("form:j_p1" in d for _, d in fake.posts)
    projetos, msgs = await p.buscar_projetos(c, "análise", 2026)
    assert len(projetos) == 3
    dados, query = rotas.buscas[-1]
    assert dados["dispatch"] == "list" and dados["titulo"] == "análise"
    assert dados["filtros"] == "20" and query == {"filtros": ["10"]}
    await c.aclose()


async def test_relatorios_e_trabalhos():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await p.buscar_relatorios(c)
    assert r["parcial"] == {"relatorios": [], "mensagens": ["Ops! " + OPS_PARCIAIS]}
    assert len(r["final"]["relatorios"]) == 2
    trabalhos, _ = await p.buscar_trabalhos_cic(c)
    assert [t.codigo for t in trabalhos] == ["XX0001", "XX0002"]
    assert not [d for _, d in fake.posts if "form:j_p3" in d or "form:j_p5" in d]
    await c.aclose()


async def test_listar_e_baixar_certificados(tmp_path: Path):
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    lista = await p.listar_certificados(c)
    assert [x.item for x in lista.certificados] == ["ic1", "ic2", "cic1", "cic2"]
    assert [s.codigo for s in lista.trabalhos_cic_sem_certificado] == ["XX0002"]

    arq = await p.baixar_certificado(c, "ic2", str(tmp_path))
    assert rotas.emitidos[-1]["id"] == "502" and "j_id_jsp_1_5" in rotas.emitidos[-1]
    assert Path(arq.caminho).read_bytes() == PDF and arq.mime == "application/pdf"
    assert Path(arq.caminho).name.startswith("certificado_ic_PVC0002-2025_")
    assert "BOLSISTA" not in Path(arq.caminho).name  # nome do SIGAA traz a matrícula

    arq2 = await p.baixar_certificado(c, "cic1", str(tmp_path))
    assert rotas.emitidos[-1]["idProcesso"] == "901"
    assert Path(arq2.caminho).name.startswith("certificado_cic_XX0001_")
    arq3 = await p.baixar_certificado(c, "ic2", str(tmp_path))  # não sobrescreve
    assert arq3.caminho != arq.caminho and Path(arq3.caminho).name.endswith(" (1).pdf")

    with pytest.raises(SigaaError, match="Certificado indisponível"):
        await p.baixar_certificado(c, "cic2", str(tmp_path))
    # por título: procura nas duas listas
    arq4 = await p.baixar_certificado(c, "Trabalho Fictício Um", str(tmp_path))
    assert arq4.item == "cic1"
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch, tmp_path):
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    monkeypatch.setattr(app, "_client", make_client(fake))
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    app.invalidar_cache("pesquisa_ic:")
    yield fake, rotas
    app.invalidar_cache("pesquisa_ic:")


async def test_ferramentas(cliente_falso, tmp_path):
    fake, rotas = cliente_falso
    r = await p.meus_planos_ic()
    assert r["total"] == 2 and r["planos"][0]["titulo"] == "Plano 101"
    n = len(fake.gets)
    await p.meus_planos_ic()  # cache
    assert len(fake.gets) == n

    r = await p.projetos_pesquisa()
    assert len(r["projetos"]) == 2
    r = await p.projetos_pesquisa(termo="outro")
    assert [x["titulo"] for x in r["projetos"]] == ["Outro Projeto Fictício"]
    r = await p.projetos_pesquisa(termo="inexistente")
    assert r["projetos"] == [] and r["mensagens"]

    r = await p.projetos_pesquisa(meus=False, termo="dados")
    assert r["total"] == 3 and r["truncado"] is False
    assert r["criterios"] == {"termo": "dados", "ano": None}
    r = await p.projetos_pesquisa(meus=False)  # sem critérios: ano atual
    assert isinstance(r["criterios"]["ano"], int)
    assert rotas.buscas[-1][0]["filtros"] == "10"

    r = await p.relatorios_ic()
    assert set(r) == {"parcial", "final"}
    r = await p.trabalhos_cic()
    assert len(r["trabalhos"]) == 2
    r = await p.certificados_ic()
    assert [x["item"] for x in r["certificados"]] == ["ic1", "ic2", "cic1", "cic2"]

    r = await p.baixar_certificado_ic("ic1")
    assert Path(r["caminho"]).parent == tmp_path / "pesquisa"
    assert r["documento"] == "declaracao"
    r = await p.baixar_certificado_ic("xyz")
    assert set(r) == {"erro"} and "ic1" in r["erro"]
