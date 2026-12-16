"""Monitoria (somente leitura): parsers e fluxo no FakeSigaa.

HTML sintético com a estrutura real (veja docs/features/monitoria.md). A conta usada no
mapeamento não tinha monitorias: as páginas vazias copiam a estrutura real; as listas com
dados seguem as colunas mostradas em manuais públicos do SIGAA (tabelas ``listagem`` com
legenda de ícones ``div.infoAltRem``). Todo conteúdo é fictício.
"""

import json
from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import monitoria as mo

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    '<div class="alert alert-warning alert-dismissible"><div class="conteudo"><p>O sistema '
    "será reiniciado às 22:00 para fins de atualização.</p></div></div>"
)
CONSULTAR_PATH = "/sigaa/monitoria/ProjetoMonitoria/consultar_projeto.jsf"
MEUS_PROJETOS_PATH = "/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf"
RELATORIOS_PATH = "/sigaa/monitoria/RelatorioMonitor/lista.jsf"
CERT_PROJETOS_PATH = "/sigaa/monitoria/DocumentosAutenticados/lista_discentes.jsf"
CERT_SID_PATH = "/sigaa/monitoria/ResumoSid/lista_participacoes.jsf"


def _jsf(form: str, jid: str, conteudo: str, extra: str = "") -> str:
    params = f"'{form}:{jid}':'{form}:{jid}'" + (f",{extra}" if extra else "")
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{{params}}},'');}}return false\">{conteudo}</a>"
    )


def _item(jid: str, texto: str) -> str:
    return f"<li>{_jsf('form', jid, texto)}</li>"


def _secao(titulo: str, *itens: str) -> str:
    return f'<li><a href="#">{titulo}</a><ul>{"".join(itens)}</ul></li>'


#: Menu do portal beta com os textos repetidos de verdade ("Consultar Projetos" de Pesquisa
#: é GET; "Meus Relatórios" existe em Extensão e Monitoria).
MENU = (
    "<ul>"
    + _secao(
        "Pesquisa",
        '<li><a href="/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do">Consultar Projetos</a>'
        "</li>",
    )
    + _secao("Extensão", _item("j_x1", "Meus Relatórios"))
    + _secao(
        "Monitoria",
        _item("j_m1", "Consultar Projetos"),
        f'<li><a href="{MEUS_PROJETOS_PATH}">Meus Projetos de Monitoria</a></li>',
        _item("j_m2", "Meus Relatórios"),
        _secao(
            "Meus Certificados",
            _item("j_m3", "Certificados de Projetos"),
            _item("j_m4", "Certificados do SID"),
        ),
        _item("j_m5", "Inscrever-se em Seleção de Monitoria"),
        _item("j_m6", "Visualizar Resultado da Seleção"),
    )
    + _secao(
        "Estágio",
        _item("j_e1", "Mural de Vagas"),
        _item("j_e2", "Pré-cadastro de Estágio"),
        _item("j_e3", "Gerenciar Estágios"),
    )
    + "</ul>"
    + f"<ul><li>{_jsf('form', 'j_e9', 'Vagas de estágio')}</li></ul>"
)


def portal(ops: str = "", viewstate: str = "j_id1") -> str:
    """Portal beta sintético (com alerta "Ops!" opcional, como quando não há dados)."""
    alerta = (
        f"""<div class="alert alert-danger alert-dismissible" role="alert">
<button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar</span>
</button><div class="conteudo"><p><b>Ops!</b></p><ul><li>{ops}</li></ul></div></div>"""
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />{MENU}
<table class="table table-striped table-hover minhas-turmas"><tr><th>Componentes</th></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" />
</form></body></html>"""


def interna(titulo: str, corpo: str, ops: str = "") -> str:
    """Página interna (layout clássico com breadcrumb)."""
    alerta = (
        '<div class="alert alert-danger"><div class="conteudo"><p><b>Ops!</b></p><ul>'
        f"<li>{ops}</li></ul></div></div>"
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<div class="ufrn-container"><h2><a href='/sigaa/verPortalDiscente.do'>Portal do Discente</a>
 &gt; {titulo}</h2>{corpo}</div></body></html>"""


def _form(fid: str, action: str, conteudo: str, vs: str = "j_id5") -> str:
    return (
        f'<form id="{fid}" name="{fid}" method="post" action="{action}">'
        f'<input type="hidden" name="{fid}" value="{fid}" />{conteudo}'
        f'<input type="hidden" name="javax.faces.ViewState" value="{vs}" /></form>'
    )


# --------------------------------------------------------------------------- páginas

_LINHAS_BUSCA = [
    ("selectBuscaTitulo", "Título do Projeto:", '<input type="text" name="formBusca:j_1" />'),
    (
        "selectBuscaTipoProjeto",
        "Tipo de Projeto:",
        (
            '<select name="formBusca:j_2"><option value="0" selected="selected">-- SELECIONE --'
            '</option><option value="1">PROJETO DE MONITORIA</option></select>'
        ),
    ),
    (
        "selectBuscaAno",
        "Ano do Projeto:",
        '<input type="text" name="formBusca:j_3" value="2030" />',
    ),
    (
        "selectBuscaComponente",
        "Componente Curricular:",
        (
            '<table><tr><td>Código do Componente: </td><td><input id="formBusca:codigo" type="text"'
            ' name="formBusca:codigo" /></td></tr><tr><td><input type="hidden" id="id" name="id"'
            ' value="0"/> Nome do Componente: </td><td><input type="text" id="disciplina"'
            ' name="disciplina" /></td></tr></table>'
        ),
    ),
]
FORM_BUSCA = _form(
    "formBusca",
    CONSULTAR_PATH,
    '<table class="formulario"><caption>Busca por Projetos</caption><tbody>'
    + "".join(
        f'<tr><td><input id="formBusca:{cb}" type="checkbox" name="formBusca:{cb}" '
        f'class="noborder" /></td><td><label>{rot}</label></td><td>{campo}</td></tr>'
        for cb, rot, campo in _LINHAS_BUSCA
    )
    + '</tbody><tfoot><tr><td colspan="3"><input type="submit" name="formBusca:j_9" '
    'value="Buscar" /><input type="submit" name="formBusca:j_10" value="Cancelar" />'
    "</td></tr></tfoot></table>",
)
CONSULTAR = interna(
    "Consultar Situação dos Projetos de Ensino",
    FORM_BUSCA + "<br/><center><i> Nenhum Projeto localizado </i></center>",
)
CONSULTAR_SEM_RESULTADO = interna(
    "Consultar Situação dos Projetos de Ensino",
    FORM_BUSCA + "<br/><center><i> Nenhum Projeto localizado </i></center>",
    ops="Não foram encontrados resultados para a busca com estes parâmetros.",
)
CONSULTAR_RESULTADO = interna(
    "Consultar Situação dos Projetos de Ensino",
    FORM_BUSCA
    + """<div class="infoAltRem"><img src="/sigaa/img/view.gif" />: Visualizar Projeto</div>
<table class="listagem"><caption>Projetos Encontrados (2)</caption><thead><tr><th>Ano</th>
<th>Título</th><th>Tipo</th><th>Coordenador(a)</th><th>Situação</th><th></th></tr></thead>
<tbody><tr class="linhaPar"><td>2030</td><td>MONITORIA DE ALGORITMOS FICTÍCIOS</td>
<td>PROJETO DE MONITORIA</td><td>DOCENTE FICTÍCIO</td><td>EM EXECUÇÃO</td>
<td><a href="#" onclick="x()"><img src="/sigaa/img/view.gif"/></a></td></tr>
<tr class="linhaImpar"><td>2030</td><td>TUTORIA DE CÁLCULO EXEMPLO</td><td>PROJETO DE TUTORIA</td>
<td>--</td><td>CONCLUÍDO</td><td></td></tr></tbody></table>""",
)

LEGENDA_MEUS = """<div class="infoAltRem">
<img src="/sigaa/img/view.gif" style="overflow: visible;" />: Visualizar Projeto
<img src="/sigaa/img/monitoria/user1_view.png" style="overflow: visible;" />: Visualizar Monitoria
<br/><img src="/sigaa/img/seta.gif" style="overflow: visible;" />: Cadastrar Dados Bancários
<img src="/sigaa/img/monitoria/businessman_preferences.png" />: Aceitar ou Recusar Monitoria
</div>"""
MEUS_PROJETOS_VAZIO = interna(
    "Lista de Projetos do Discente",
    LEGENDA_MEUS + "<br/><center><i> Você não participa de projetos de monitoria. </i></center>",
)


def _icone(form: str, jid: str, img: str, idp: str) -> str:
    return _jsf(form, jid, f'<img src="{img}" />', f"'id':'{idp}'")


MEUS_PROJETOS = interna(
    "Lista de Projetos do Discente",
    LEGENDA_MEUS
    + _form(
        "formProjetos",
        MEUS_PROJETOS_PATH,
        f"""<table class="listagem"><caption>Projetos de Monitoria Encontrados (2)</caption>
<thead><tr><th>Título</th><th>Vínculo</th><th>Situação</th><th>Data de Convocação</th>
<th></th><th></th><th></th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>2030 - Monitoria Fictícia de Algoritmos</td><td>BOLSISTA</td>
<td>ASSUMIU MONITORIA</td><td>01/03/2030</td>
<td>{_icone("formProjetos", "verProjeto", "/sigaa/img/view.gif", "11")}</td>
<td>{_icone("formProjetos", "verMonitoria", "/sigaa/img/monitoria/user1_view.png", "11")}</td>
<td>{_icone("formProjetos", "banco", "/sigaa/img/seta.gif", "11")}</td><td></td></tr>
<tr class="linhaImpar"><td>2030 - Projeto Exemplo de Cálculo</td><td>NÃO REMUNERADO</td>
<td>CONVOCADO</td><td>02/03/2030</td>
<td>{_icone("formProjetos", "verProjeto", "/sigaa/img/view.gif", "12")}</td>
<td>{_icone("formProjetos", "verMonitoria", "/sigaa/img/monitoria/user1_view.png", "12")}</td>
<td></td>
<td>{
            _icone(
                "formProjetos", "aceitar", "/sigaa/img/monitoria/businessman_preferences.png", "12"
            )
        }</td></tr>
</tbody></table>""",
    ),
)


def detalhe_monitoria(projeto: str, orientador: str) -> str:
    return interna(
        "Visualizar Monitoria",
        f"""<table class="visualizacao"><caption>Dados da Monitoria</caption>
<tr><th>Projeto:</th><td>{projeto}</td></tr>
<tr><th>Discente:</th><td>FULANO FICTÍCIO</td></tr>
<tr><th>Componente(s) Curricular(es):</th><td>TST0001 - ALGORITMOS FICTÍCIOS</td></tr>
<tr><th>Orientador(es):</th><td>{orientador}</td></tr>
<tr><th>Data de Início:</th><td>01/03/2030</td><th>Data de Fim:</th><td>30/11/2030</td></tr>
<tr><th>Banco:</th><td>BANCO FICTÍCIO</td></tr><tr><th>Conta:</th><td>0000-0</td></tr>
</table>""",
    )


RELATORIOS_VAZIO = interna(
    "Relatórios de Monitoria",
    '<div class="descricaoOperacao"><font color="red">Atenção:</font> Somente discentes ativos'
    " podem enviar Relatórios Finais e de Desligamento.</div>"
    + _form(
        "j_rel",
        RELATORIOS_PATH,
        '<table class="listagem tablesorter"><caption class="listagem">Lista de Projetos do '
        'Monitor</caption><tr><td colspan="4"><center><font color="red">O usuário atual não é '
        "Monitor Projetos Ativos.<br/></font></center></td></tr></table>",
    ),
)
RELATORIOS = interna(
    "Relatórios de Monitoria",
    _form(
        "j_rel",
        RELATORIOS_PATH,
        """<table class="listagem tablesorter"><caption>Lista de Projetos do Monitor</caption>
<tr class="destaque"><td colspan="2">2030 - Monitoria Fictícia</td><td>ASSUMIU MONITORIA</td>
<td><a href="#" onclick="x()" title="Cadastrar Relatório Final"><img src="a.png"/></a></td></tr>
<tr><td>Tipo de Relatório</td><td>Data do Cadastro</td><td>Data do Envio</td><td>Situação</td>
</tr>
<tr class="linhaPar"><td>RELATÓRIO FINAL</td><td>01/12/2030</td><td>02/12/2030</td>
<td>ENVIADO</td></tr>
<tr class="destaque"><td colspan="2">2029 - Monitoria Antiga</td><td>FINALIZADO</td><td></td></tr>
<tr><td>Tipo de Relatório</td><td>Data do Cadastro</td><td>Data do Envio</td><td>Situação</td>
</tr>
<tr><td colspan="4">Não há relatórios cadastrados para este projeto</td></tr>
</table>""",
    ),
)

RESULTADO = interna(
    "Visualizar Resultados de Seleção",
    """<div class="infoAltRem"><img src="/sigaa/img/view2.gif"/>: Visualizar Resultado da Seleção
<img src="/sigaa/img/lupa.gif"/>: Dados da Prova Seletiva</div>
<table class="listagem"><caption>Projetos de Monitoria Encontrados (1)</caption><thead><tr>
<th>Data da Prova</th><th>Título da prova</th><th>Projeto</th><th>Unidade</th><th></th><th></th>
</tr></thead><tbody><tr class="linhaPar"><td>12/11/2030</td><td>Seleção fictícia</td>
<td>2030 - Monitoria Fictícia</td><td>DEPARTAMENTO EXEMPLO</td><td></td><td></td></tr>
</tbody></table>""",
)

LEGENDA_CERT = """<div class="infoAltRem">
<img src="/sigaa/img/monitoria/businessman_view.png" />: Visualizar
<img src="/sigaa/img/comprovante.png" height="19" width="19" />: Emitir Declaração
<img src="/sigaa/img/certificate.png" height="19" width="19" />: Emitir Certificado
</div>"""
_CAB_CERT = (
    '<table class=listagem><caption class="listagem">Lista de participações do discente em '
    "Projetos de Monitoria</caption><thead><tr><th>Projeto de Monitoria</th><th>Tipo de Projeto"
    "</th><th>Vínculo</th><th>Situação</th><th>Início</th><th>Fim</th><th></th><th></th><th></th>"
    "</tr></thead><tbody>"
)
CERT_PROJETOS_VAZIO = interna(
    "Documentos autenticados de Monitoria",
    _form(
        "j_cert",
        CERT_PROJETOS_PATH,
        LEGENDA_CERT
        + _CAB_CERT
        + '<tr><td colspan="7" align="center"><font color="red">Usuário atual não possui '
        "certificados pendentes de impressão.</font></td></tr></tbody></table>",
    ),
)
CERT_PROJETOS = interna(
    "Documentos autenticados de Monitoria",
    _form(
        "j_cert",
        CERT_PROJETOS_PATH,
        LEGENDA_CERT
        + _CAB_CERT
        + f"""<tr class="linhaPar"><td>2030 - Monitoria Fictícia</td><td>MONITORIA</td>
<td>NÃO REMUNERADO</td><td>ASSUMIU MONITORIA</td><td>09/10/2030</td><td>31/10/2030</td>
<td>{_icone("j_cert", "ver", "/sigaa/img/monitoria/businessman_view.png", "21")}</td>
<td>{_icone("j_cert", "decl", "/sigaa/img/comprovante.png", "21")}</td>
<td>{_icone("j_cert", "cert", "/sigaa/img/certificate.png", "21")}</td></tr>
<tr class="linhaImpar"><td>2029 - Monitoria Antiga</td><td>MONITORIA</td><td>BOLSISTA</td>
<td>FINALIZADO</td><td>01/03/2029</td><td>30/11/2029</td>
<td>{_icone("j_cert", "ver", "/sigaa/img/monitoria/businessman_view.png", "22")}</td>
<td></td><td></td></tr></tbody></table>""",
    ),
)
_CAB_SID = (
    '<div class="infoAltRem"><img src="/sigaa/img/pesquisa/certificado.png" />: Emitir '
    'Certificado</div><table class="listagem"><caption>Participantes de Resumos EIPE '
    "Encontrados para o projeto selecionado</caption><thead><tr><th>Participou</th>"
    '<th>Apresentou</th><th width="50%">Discente</th><th>Curso</th><th>&nbsp;</th></tr></thead>'
    "<tbody>"
)
CERT_SID_VAZIO = interna(
    "Resumos do Encontro Integrado dos Programas de Ensino - EIPE",
    _form(
        "j_sid",
        CERT_SID_PATH,
        _CAB_SID + '<tr><td colspan="5" align="center"><font color="red">Usuário atual não '
        "possui certificados pendentes de impressão.</font></td></tr></tbody></table>",
    ),
)
CERT_SID = interna(
    "Resumos do Encontro Integrado dos Programas de Ensino - EIPE",
    _form(
        "j_sid",
        CERT_SID_PATH,
        _CAB_SID
        + f"""<tr class="linhaPar"><td>SIM</td><td>NÃO</td><td>FULANO FICTÍCIO</td>
<td>CURSO EXEMPLO</td>
<td>{_icone("j_sid", "certsid", "/sigaa/img/pesquisa/certificado.png", "31")}</td></tr>
</tbody></table>""",
    ),
)
PDF = b"%PDF-1.4 certificado ficticio"

# --------------------------------------------------------------------------- unitários


def test_link_no_menu_escolhe_pela_secao():
    html = portal()
    assert "form:j_m1" in mo.link_no_menu(html, mo.CAMINHO_CONSULTAR)["onclick"]
    assert "form:j_m2" in mo.link_no_menu(html, mo.CAMINHO_RELATORIOS)["onclick"]
    assert "form:j_x1" in mo.link_no_menu(html, ("Extensão", "Meus Relatórios"))["onclick"]
    assert "form:j_m4" in mo.link_no_menu(html, mo.CAMINHO_CERT_SID)["onclick"]
    assert mo.link_no_menu(html, mo.CAMINHO_MEUS_PROJETOS)["href"] == MEUS_PROJETOS_PATH
    assert mo.link_no_menu(html, ("Monitoria", "Inexistente")) is None
    assert mo.link_no_menu(html, ("Outra", "Consultar Projetos")) is None


def test_caminhos_nunca_apontam_para_acoes():
    for nome in dir(mo):
        if nome.startswith("CAMINHO_"):
            assert not mo.ACOES_PROIBIDAS.search(getattr(mo, nome)[-1]), nome
    assert mo.ACOES_PROIBIDAS.search("Inscrever-se em Seleção de Monitoria")
    assert mo.ACOES_PROIBIDAS.search("Cadastrar Dados Bancários")
    assert mo.ACOES_PROIBIDAS.search("Aceitar ou Recusar Monitoria")


def test_mensagens_e_portal():
    html = portal("Você não participou de nenhum processo de seleção de monitoria.")
    assert mo.eh_portal(html)
    assert mo.mensagens(html) == [
        "Ops! Você não participou de nenhum processo de seleção de monitoria."
    ]
    assert not mo.eh_portal(MEUS_PROJETOS_VAZIO)
    assert mo.mensagens(MEUS_PROJETOS_VAZIO) == ["Você não participa de projetos de monitoria."]


def test_rotulos_legenda_e_icones():
    leg = mo.rotulos_legenda(MEUS_PROJETOS)
    assert leg["/sigaa/img/monitoria/user1_view.png"] == "Visualizar Monitoria"
    assert leg["/sigaa/img/seta.gif"] == "Cadastrar Dados Bancários"
    soup = mo.soup_of(MEUS_PROJETOS)
    tr = soup.select("table.listagem tbody tr")[0]
    assert "verMonitoria" in mo.link_icone(tr, "visualizar monitoria", leg)["onclick"]
    # ações proibidas nunca são devolvidas, mesmo pedindo
    assert mo.link_icone(tr, "dados banc", leg) is None


def test_parse_projetos():
    assert mo.parse_projetos(CONSULTAR) == ([], ["Nenhum Projeto localizado"])
    assert mo.parse_projetos(CONSULTAR_SEM_RESULTADO)[1][0].startswith("Ops! Não foram encontrados")
    projetos, _msgs = mo.parse_projetos(CONSULTAR_RESULTADO)
    assert [(p.ano, p.titulo, p.situacao) for p in projetos] == [
        ("2030", "MONITORIA DE ALGORITMOS FICTÍCIOS", "EM EXECUÇÃO"),
        ("2030", "TUTORIA DE CÁLCULO EXEMPLO", "CONCLUÍDO"),
    ]
    assert projetos[0].coordenador == "DOCENTE FICTÍCIO" and projetos[1].coordenador is None
    assert projetos[0].tipo == "PROJETO DE MONITORIA"
    with pytest.raises(SigaaError, match="layout"):
        mo.parse_projetos("<html><body><h2>Portal do Discente &gt; X</h2></body></html>")


def test_parse_meus_projetos():
    assert mo.parse_meus_projetos(MEUS_PROJETOS_VAZIO) == (
        [],
        ["Você não participa de projetos de monitoria."],
    )
    itens, msgs = mo.parse_meus_projetos(MEUS_PROJETOS)
    assert msgs == []
    (p1, _), (p2, _) = itens
    assert (p1.projeto, p1.vinculo, p1.tipo, p1.situacao, p1.data_convocacao) == (
        "2030 - Monitoria Fictícia de Algoritmos",
        "BOLSISTA",
        "bolsista",
        "ASSUMIU MONITORIA",
        "01/03/2030",
    )
    assert p2.tipo == "voluntário"
    assert p2.acoes_no_sigaa == [
        "Visualizar Projeto",
        "Visualizar Monitoria",
        "Aceitar ou Recusar Monitoria",
    ]


def test_aplicar_detalhes_sem_dados_pessoais():
    p = mo.MeuProjetoMonitoria(projeto="X")
    mo.aplicar_detalhes(p, detalhe_monitoria("X", "DOCENTE FICTÍCIO"))
    assert p.orientador == "DOCENTE FICTÍCIO"
    assert p.componente == "TST0001 - ALGORITMOS FICTÍCIOS"
    assert p.periodo == "01/03/2030 a 30/11/2030"
    texto = json.dumps(p.detalhes, ensure_ascii=False)
    assert "FULANO" not in texto and "BANCO" not in texto and "0000-0" not in texto


def test_tipo_vinculo():
    assert mo.tipo_vinculo("BOLSISTA") == "bolsista"
    assert mo.tipo_vinculo("NÃO REMUNERADO") == "voluntário"
    assert mo.tipo_vinculo("Voluntário") == "voluntário"
    assert mo.tipo_vinculo(None) is None


def test_parse_relatorios():
    assert mo.parse_relatorios(RELATORIOS_VAZIO) == (
        [],
        ["O usuário atual não é Monitor Projetos Ativos."],
    )
    projetos, msgs = mo.parse_relatorios(RELATORIOS)
    assert msgs == []
    assert [(p.projeto, p.situacao) for p in projetos] == [
        ("2030 - Monitoria Fictícia", "ASSUMIU MONITORIA"),
        ("2029 - Monitoria Antiga", "FINALIZADO"),
    ]
    (r,) = projetos[0].relatorios
    assert (r.tipo, r.data_cadastro, r.data_envio, r.situacao) == (
        "RELATÓRIO FINAL",
        "01/12/2030",
        "02/12/2030",
        "ENVIADO",
    )
    assert projetos[1].relatorios == []
    assert projetos[1].mensagens == ["Não há relatórios cadastrados para este projeto"]


def test_parse_resultado_selecao():
    msg = "Você não participou de nenhum processo de seleção de monitoria."
    assert mo.parse_resultado_selecao(portal(msg)) == ([], ["Ops! " + msg])
    (r,), _msgs = mo.parse_resultado_selecao(RESULTADO)
    assert (r.data_prova, r.titulo_prova, r.projeto, r.unidade) == (
        "12/11/2030",
        "Seleção fictícia",
        "2030 - Monitoria Fictícia",
        "DEPARTAMENTO EXEMPLO",
    )


def test_parse_certificados():
    vazio = "Usuário atual não possui certificados pendentes de impressão."
    assert mo.parse_certificados(CERT_PROJETOS_VAZIO, "projeto") == ([], [vazio], 0)
    assert mo.parse_certificados(CERT_SID_VAZIO, "sid") == ([], [vazio], 0)
    itens, msgs, sem = mo.parse_certificados(CERT_PROJETOS, "projeto")
    assert sem == 1 and msgs == []
    docs = [d for d, _ in itens]
    assert [(d.item, d.documento, d.projeto) for d in docs] == [
        (1, "declaracao", "2030 - Monitoria Fictícia"),
        (2, "certificado", "2030 - Monitoria Fictícia"),
    ]
    assert (docs[0].vinculo, docs[0].situacao, docs[0].inicio, docs[0].fim) == (
        "NÃO REMUNERADO",
        "ASSUMIU MONITORIA",
        "09/10/2030",
        "31/10/2030",
    )
    assert "decl" in itens[0][1]["onclick"] and "cert" in itens[1][1]["onclick"]
    (d, _a), *_ = mo.parse_certificados(CERT_SID, "sid", 3)[0]
    assert (d.item, d.origem, d.documento) == (3, "sid", "certificado")
    assert d.campos == {"Participou": "SIM", "Apresentou": "NÃO", "Curso": "CURSO EXEMPLO"}


# --------------------------------------------------------------------------- integração


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def rotas(paginas: dict[str, str] | None = None, *, cert_resp=None, busca=None):
    """Rotas do SIGAA falso: ``paginas`` = id do item do menu -> HTML da resposta."""
    paginas = paginas or {}

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET":
            if path == PORTAL_PATH:
                return _html(portal())
            if path == MEUS_PROJETOS_PATH:
                return _html(paginas.get("meus", MEUS_PROJETOS_VAZIO))
            return None
        if path == PORTAL_PATH:
            for jid, pagina in paginas.items():
                if f"form:{jid}" in dados:
                    return _html(pagina)
        if path == CONSULTAR_PATH and busca is not None:
            return _html(busca(dados))
        if path == MEUS_PROJETOS_PATH:
            orientador = {"11": "DOCENTE UM", "12": "DOCENTE DOIS"}[dados["id"]]
            return _html(detalhe_monitoria("P", orientador))
        if path in {CERT_PROJETOS_PATH, CERT_SID_PATH} and cert_resp is not None:
            return cert_resp(path, dados)
        return None

    return [rota]


async def test_buscar_projetos_por_termo_codigo_e_ano():
    enviados: list[dict] = []

    def busca(dados):
        enviados.append(dados)
        return CONSULTAR_RESULTADO

    fake = FakeSigaa(rotas=rotas({"j_m1": CONSULTAR}, busca=busca))
    c = make_client(fake)
    r = await mo.buscar_projetos(c, "algoritmos")
    assert r["total"] == 2 and r["projetos"][0]["titulo"].startswith("MONITORIA")
    d = enviados[-1]
    assert d["formBusca:selectBuscaTitulo"] == "on" and d["formBusca:j_1"] == "algoritmos"
    assert "formBusca:selectBuscaAno" not in d and d["formBusca:j_9"] == "Buscar"
    assert "formBusca:j_10" not in d  # "Cancelar" nunca é enviado
    await mo.buscar_projetos(c, "tst0001", 2029)
    d = enviados[-1]
    assert d["formBusca:selectBuscaComponente"] == "on" and d["formBusca:codigo"] == "TST0001"
    assert d["formBusca:selectBuscaAno"] == "on" and d["formBusca:j_3"] == "2029"
    await mo.buscar_projetos(c)  # sem termo: ano padrão do formulário
    d = enviados[-1]
    assert d["formBusca:j_3"] == "2030" and "formBusca:selectBuscaTitulo" not in d
    # o "Consultar Projetos" clicado é o de Monitoria (o de Pesquisa é GET)
    assert all("form:j_m1" in d for p, d in fake.posts if p == PORTAL_PATH)
    await c.aclose()


async def test_buscar_projetos_sem_resultado():
    fake = FakeSigaa(rotas=rotas({"j_m1": CONSULTAR}, busca=lambda d: CONSULTAR_SEM_RESULTADO))
    c = make_client(fake)
    r = await mo.buscar_projetos(c, "nada")
    assert r["total"] == 0 and r["projetos"] == []
    assert r["mensagens"][0].startswith("Ops! Não foram encontrados resultados")
    await c.aclose()


async def test_buscar_meus_projetos_com_detalhes():
    fake = FakeSigaa(rotas=rotas({"meus": MEUS_PROJETOS}))
    c = make_client(fake)
    r = await mo.buscar_meus_projetos(c)
    assert [p["orientador"] for p in r["projetos"]] == ["DOCENTE UM", "DOCENTE DOIS"]
    assert r["projetos"][0]["componente"] == "TST0001 - ALGORITMOS FICTÍCIOS"
    detalhes = [d for p, d in fake.posts if p == MEUS_PROJETOS_PATH]
    # só "Visualizar Monitoria" foi clicado (nunca dados bancários nem aceitar/recusar)
    assert [next(k for k in d if k.startswith("formProjetos:")) for d in detalhes] == [
        "formProjetos:verMonitoria",
        "formProjetos:verMonitoria",
    ]
    assert all(d["javax.faces.ViewState"] == "j_id5" for d in detalhes)
    assert "FULANO" not in json.dumps(r, ensure_ascii=False)
    await c.aclose()


async def test_buscar_meus_projetos_vazio():
    fake = FakeSigaa(rotas=rotas())
    c = make_client(fake)
    r = await mo.buscar_meus_projetos(c)
    assert r == {
        "total": 0,
        "projetos": [],
        "mensagens": ["Você não participa de projetos de monitoria."],
    }
    assert MEUS_PROJETOS_PATH in fake.gets
    await c.aclose()


async def test_relatorios_e_resultado():
    msg = "Você não participou de nenhum processo de seleção de monitoria."
    fake = FakeSigaa(rotas=rotas({"j_m2": RELATORIOS, "j_m6": portal(msg, "j_id9")}))
    c = make_client(fake)
    r = await mo.buscar_relatorios(c)
    assert r["total"] == 2 and r["projetos"][0]["relatorios"][0]["situacao"] == "ENVIADO"
    r = await mo.buscar_resultado_selecao(c)
    assert r == {"total": 0, "selecoes": [], "mensagens": ["Ops! " + msg]}
    # "Meus Relatórios" de Monitoria, nunca o de Extensão
    assert not any("form:j_x1" in d for _, d in fake.posts)
    await c.aclose()


def _cert_resp(path, dados):
    if "j_cert:cert" in dados or "j_sid:certsid" in dados:
        return httpx.Response(
            200,
            content=PDF,
            headers={
                "content-type": "application/pdf",
                "content-disposition": 'attachment; filename="certificado.pdf"',
            },
        )
    if "j_cert:decl" in dados:
        return _html(portal("Não foi possível emitir a declaração.", "j_id7"))
    return None


async def test_certificados_numeracao_continua():
    fake = FakeSigaa(rotas=rotas({"j_m3": CERT_PROJETOS, "j_m4": CERT_SID}))
    c = make_client(fake)
    r = await mo.buscar_certificados(c)
    assert [(d["item"], d["origem"], d["documento"]) for d in r["documentos"]] == [
        (1, "projeto", "declaracao"),
        (2, "projeto", "certificado"),
        (3, "sid", "certificado"),
    ]
    assert r["participacoes_sem_documento"] == 1
    assert "FULANO" not in json.dumps(r, ensure_ascii=False)
    await c.aclose()


async def test_baixar_certificado(tmp_path: Path):
    fake = FakeSigaa(rotas=rotas({"j_m3": CERT_PROJETOS, "j_m4": CERT_SID}, cert_resp=_cert_resp))
    c = make_client(fake)
    b = await mo.baixar_certificado(c, 2, str(tmp_path))
    assert Path(b.caminho).read_bytes() == PDF and b.mime == "application/pdf"
    assert Path(b.caminho).name.startswith("certificado_monitoria_2030 - Monitoria Fict")
    # item 2 está na primeira lista: a do SID nem foi aberta
    assert not any("form:j_m4" in d for _, d in fake.posts)
    b2 = await mo.baixar_certificado(c, 2, str(tmp_path))
    assert b2.caminho != b.caminho and b2.caminho.endswith(" (1).pdf")  # nunca sobrescreve
    b3 = await mo.baixar_certificado(c, 3, str(tmp_path))
    assert b3.origem == "sid" and b3.projeto is None
    with pytest.raises(SigaaError, match="Não foi possível emitir"):
        await mo.baixar_certificado(c, 1, str(tmp_path))
    with pytest.raises(SigaaError, match="não encontrado"):
        await mo.baixar_certificado(c, 9, str(tmp_path))
    with pytest.raises(SigaaError, match="inválido"):
        await mo.baixar_certificado(c, 0, str(tmp_path))
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    msg = "Você não participou de nenhum processo de seleção de monitoria."
    paginas = {
        "j_m1": CONSULTAR,
        "j_m2": RELATORIOS_VAZIO,
        "j_m3": CERT_PROJETOS,
        "j_m4": CERT_SID_VAZIO,
        "j_m6": portal(msg),
    }
    fake = FakeSigaa(
        rotas=rotas(paginas, cert_resp=_cert_resp, busca=lambda d: CONSULTAR_RESULTADO)
    )
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("monitoria:")
    yield fake
    app.invalidar_cache("monitoria:")


async def test_ferramentas(cliente_falso, tmp_path: Path, monkeypatch):
    assert (await mo.projetos_monitoria("algoritmos"))["total"] == 2
    assert (await mo.meus_projetos_monitoria())["total"] == 0
    assert (await mo.relatorios_monitoria())["mensagens"] == [
        "O usuário atual não é Monitor Projetos Ativos."
    ]
    assert (await mo.resultado_selecao_monitoria())["total"] == 0
    certs = await mo.certificados_monitoria()
    assert certs["total"] == 2 and "baixar_certificado_monitoria" in certs["observacao"]
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    b = await mo.baixar_certificado_monitoria(2)
    assert Path(b["caminho"]).parent == tmp_path / "monitoria"
    assert (await mo.baixar_certificado_monitoria(7)) == {
        "erro": "Documento 7 não encontrado (2 disponível(is)). Use certificados_monitoria "
        "para ver os itens."
    }
