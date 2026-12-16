"""HTML sintético que reproduz a ESTRUTURA das páginas do SIGAA/UNIR (v4.19).

Nenhum dado real: nomes, códigos e ids são fictícios.
"""

LOGIN = """
<html><body>
<form name="loginForm" method="post" action="/sigaa/logar.do;jsessionid=FAKE?dispatch=logOn">
  <input type="hidden" name="width" value="">
  <input type="hidden" name="height" value="">
  <input type="hidden" name="urlRedirect" value="">
  <input type="hidden" name="subsistemaRedirect" value="">
  <input type="hidden" name="acao" value="">
  <input type="hidden" name="acessibilidade" value="">
  <input type="text" name="user.login">
  <input type="password" name="user.senha">
  <input type="submit" value="Entrar">
</form></body></html>
"""

LOGIN_ERRO = LOGIN.replace(
    "<body>",
    "<body><div id='painel-erros'><ul class='erros'><li>Usuário e/ou senha inválidos"
    "</li></ul></div>",
)


def _menu(form: str, jid: str, texto: str) -> str:
    """Item de menu JSF (``<a onclick="jsfcljs(...)">``) como no SIGAA."""
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{'{form}:{jid}':'{form}:{jid}'}},'');}}"
        f'return false">{texto}</a>'
    )


#: Itens do menu Ensino do portal (texto -> id JSF fictício).
MENU_PORTAL = {
    "Consultar Minhas Notas": "j_id_jsp_111_4",
    "Consultar Índices Acadêmicos": "j_id_jsp_111_6",
    "Emitir Atestado de Matrícula": "j_id_jsp_111_7",
    "Emitir Histórico": "j_id_jsp_111_9",
    "Emitir Declaração de Vínculo": "j_id_jsp_111_12",
    "Calendário Acadêmico": "j_id_jsp_111_15",
}

PORTAL = (
    f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div class="painel-usuario-identificacao">
  <div class="matricula"><small>Semestre atual: <span>2026.2</span></small></div>
</div>
<div id="painel-mensagens"><div class="alert alert-warning">O sistema será reiniciado às 22:00
para fins de atualização de funcionalidades.</div></div>
<a href="/sigaa/portais/discente/turmas.jsf">Ver turmas anteriores</a>
<form id="form" name="form" method="post" action="/sigaa/portais/discente/beta/discente.jsf">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="subsistema" value="">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul>{"".join(f"<li>{_menu('form', j, t)}</li>" for t, j in MENU_PORTAL.items())}</ul>
"""
    + """
  <table class="turmas">
    <thead><tr><th>Componentes curriculares</th><th>Local</th><th>Horário</th><th>Eventos</th></tr></thead>
    <tbody>
      <tr><td colspan="5">2026.2</td></tr>
      <tr>
        <td class="small">TST00001</td>
        <td><a href="#" onclick="var a=function(){if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('form'),{'form:j_id_jsp_111_41':'form:j_id_jsp_111_41','frontEndIdTurma':'AAAA1111'},'');}return false};return (prevenirDuploClique() && a());">Disciplina Exemplo</a></td>
        <td>Laboratório 1</td>
        <td class="text-center small">6T1234 (05/08/2026 - 16/12/2026)</td>
        <td></td>
      </tr>
      <tr>
        <td class="small">TST00002</td>
        <td><a href="#" onclick="var a=function(){if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('form'),{'form:j_id_jsp_111_42':'form:j_id_jsp_111_42','frontEndIdTurma':'BBBB2222'},'');}return false};return (prevenirDuploClique() && a());">Outra Disciplina</a></td>
        <td>Sala 2</td>
        <td class="text-center small">2M12 (05/08/2026 - 16/12/2026)</td>
        <td></td>
      </tr>
    </tbody>
  </table>
</form>
</body></html>
"""
)


def portal_com_alerta(classe: str, titulo: str, itens: list[str]) -> str:
    """Portal com o alerta REAL do portal beta: ``#painel-mensagens > div.alert-<classe> >
    div.conteudo > p (<b>titulo</b>) + ul > li`` (os ``li`` não têm classe)."""
    lis = "".join(f"<li>{i}</li>" for i in itens)
    alerta = (
        f'<div class="alert alert-{classe} alert-dismissable">'
        '<button type="button" class="close" data-dismiss="alert">×</button>'
        f'<div class="conteudo"><p><b>{titulo}</b></p><ul>{lis}</ul></div></div>'
    )
    return PORTAL.replace('<div id="painel-mensagens">', '<div id="painel-mensagens">' + alerta)


#: "Ops!" real do portal beta (ex.: funcionalidade indisponível para o vínculo).
PORTAL_OPS = portal_com_alerta("danger", "Ops!", ["Funcionalidade indisponível no momento."])

NOTAS = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2>Relatório de Notas do Aluno(a)</h2>
<table class="tabelaRelatorio">
  <caption>2026.2</caption>
  <thead><tr><th>Código</th><th>Disciplina</th><th>Unidade. 1</th><th>Unidade. 2</th>
  <th>Unidade. 3</th><th>Recuperação</th><th>Resultado</th><th>Faltas</th><th>Situação</th></tr></thead>
  <tbody>
    <tr class="linhaPar linha"><td>TST00001</td><td>Disciplina Exemplo</td><td class="nota">8,0</td>
    <td class="nota"></td><td class="nota"></td><td class="nota"></td><td class="nota">--</td>
    <td class="nota">4</td><td class="situacao">--</td></tr>
  </tbody>
</table>
<table class="tabelaRelatorio">
  <caption>2026.1</caption>
  <thead><tr><th>Código</th><th>Disciplina</th><th>Unidade. 1</th><th>Unidade. 2</th>
  <th>Unidade. 3</th><th>Recuperação</th><th>Resultado</th><th>Faltas</th><th>Situação</th></tr></thead>
  <tbody>
    <tr class="linhaImpar linha"><td>TST00009</td><td>Antiga</td><td class="nota">7,0</td>
    <td class="nota">9,0</td><td class="nota">8,0</td><td class="nota"></td><td class="nota">8,0</td>
    <td class="nota">0</td><td class="situacao">APROVADO</td></tr>
  </tbody>
</table>
</body></html>
"""

#: Menu lateral completo da turma virtual (grupo -> {texto: id JSF fictício}).
MENU_TURMA = {
    "Turma": {
        "Principal": "j_id_jsp_222_50",
        "Gerenciar Perfil": "j_id_jsp_222_51",
        "Plano de Curso": "j_id_jsp_222_52",
        "Participantes": "j_id_jsp_222_53",
        "Visualizar Programa": "j_id_jsp_222_54",
        "Fóruns": "j_id_jsp_222_55",
        "Notícias": "j_id_jsp_222_56",
    },
    "Alunos": {
        "Frequência": "j_id_jsp_222_60",
        "Ver Grupo": "j_id_jsp_222_61",
        "Ver Notas": "j_id_jsp_222_62",
    },
    "Materiais": {
        "Conteúdo/Página web": "j_id_jsp_222_70",
        "Referências": "j_id_jsp_222_71",
        "Vídeos": "j_id_jsp_222_72",
        "Arquivos": "j_id_jsp_222_73",
    },
    "Atividades": {
        "Avaliações": "j_id_jsp_222_80",
        "Enquetes": "j_id_jsp_222_81",
        "Tarefas": "j_id_jsp_222_82",
        "Questionários": "j_id_jsp_222_83",
    },
    "Estatística": {
        "Situação dos Discentes": "j_id_jsp_222_90",
        "Linha do Tempo": "j_id_jsp_222_91",
    },
}


def cabecalho_turma(codigo: str, nome: str, periodo: str, turma: str = "T01") -> str:
    """Cabeçalho da turma virtual (``#nomeTurma``), com os espaços/quebras do SIGAA."""
    return f"""
<div class="dados-menu" id="nomeTurma">
<p id="linkCodigoTurma" style="display:inline;" title="6T1234">{codigo} - </p>
<p id="linkNomeTurma" style="display:inline;" title="6T1234">{nome}</p>
<p id="linkPeriodoTurma" style="display:inline;" title="6T1234">
<span title="6T1234">
					 		- {turma}
					 		</span>
<!-- comentário do SIGAA -->
					({periodo} - 6T1234)
					 </p>
</div>"""


_MENU_TURMA_HTML = "".join(
    f'<div class="itemMenuHeader{grupo}">{grupo}</div>'
    + "".join(f'<div class="itemMenu">{_menu("formMenu", j, t)}</div>' for t, j in itens.items())
    for grupo, itens in MENU_TURMA.items()
)

_TURMA_VIRTUAL_TOPO = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
{{cabecalho}}
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  {_MENU_TURMA_HTML.replace("{", "{{").replace("}", "}}")}
</form>
"""


def turma_virtual(
    codigo: str = "TST00001", nome: str = "Disciplina Exemplo", periodo: str = "2026.2"
) -> str:
    """Página principal da turma virtual com o cabeçalho da turma pedida."""
    return (
        _TURMA_VIRTUAL_TOPO.format(cabecalho=cabecalho_turma(codigo, nome, periodo))
        + _TURMA_VIRTUAL_CORPO
    )


_TURMA_VIRTUAL_CORPO = """
<div id="conteudo">
  <div class="topico-aula">
    <div class="titulo">Introdução (07/08/2026 - 07/08/2026)</div>
    <div class="conteudotopico">Apresentação da disciplina.<br>
      <a href="#" onclick="x()">Aula 01.pdf</a>
      <a href="https://example.org/material">https://example.org/material</a>
    </div>
  </div>
</div>
<div class="rich-stglpanel blocoDireita" id="j_id_jsp_222_168">
  <form action="/sigaa/ava/index.jsf" id="j_id_jsp_222_168:_form" method="post">
  <div class="rich-stglpanel-header headerBloco"><div class="rich-stglpanel-marker"></div>Atividades </div>
  <div class="rich-stglpanel-body"><ul class="menu-direita">
    <li><span class="data">07/12</span>
        <span class="descricao">Nova tarefa: Projeto Final </span></li>
  </ul></div></form>
</div>
<div class="rich-stglpanel blocoDireita" id="j_id_jsp_222_171">
  <form action="/sigaa/ava/index.jsf" id="j_id_jsp_222_171:_form" method="post">
  <div class="rich-stglpanel-header headerBloco"><div class="rich-stglpanel-marker"></div>Avaliações </div>
  <div class="rich-stglpanel-body"><ul class="menu-direita">
    <li><span class="data">11/12 14:00</span><br/> <span class="descricao">2ª Avaliação</span> </li>
  </ul></div></form>
</div>
<div class="rich-stglpanel blocoDireita">
  <div class="rich-stglpanel-header headerBloco">Notícias</div>
  <div class="rich-stglpanel-body"><p>Não há notícias cadastradas</p></div>
</div>
</body></html>
"""

TURMA_VIRTUAL = turma_virtual()

FREQUENCIA = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo">
  <h3>Mapa de Frequências</h3>
  <table class="listing">
    <thead><tr><th>Data</th><th>Situação</th></tr></thead>
    <tbody>
      <tr><td class="first">07/08/2026</td><td>Presente</td></tr>
      <tr><td class="first">14/08/2026</td><td>2 Falta(s)</td></tr>
    </tbody>
  </table>
  <div class="botoes-show">
    <b>Presenças Registradas:</b> 74<br/>
    <br/><br/>
    <span><b>Número de Aulas com Registro de Frequência:</b> 96</span><br/>
    <b>Porcentagem de Frequência em relação as Aulas com Registro de Frequência:</b> 77%
    <br/><br/>
    <b>Número de Aulas definidas pela CH do Componente:</b> 96<br/>
    <b>Porcentagem de Frequência em relação a CH:</b> 77%
  </div>
</div>
</body></html>
"""


# --------------------------------------------------------------------------- turmas anteriores
# GET /sigaa/portais/discente/turmas.jsf ("Ver turmas anteriores"); estrutura copiada da página
# real (conteúdo fictício). Note o <thead> dentro do <tbody>.


def _linha_anterior(
    classe: str, disciplina: str, turma: str, ch: str, horario: str, idt: str, n: int
):
    return f"""
<tr class="{classe}">
<td>{disciplina}

				</td>
<td align="center">{turma}</td>
<td align="right">{ch}</td>
<td align="center">{horario}</td>
<td>
<a href="#" onclick="var a=function(){{return prevenirDuploClique();}};var b=function(){{if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('j_id_jsp_900_2'),{{'j_id_jsp_900_2:j_id_jsp_900_4j_id_{n}':'j_id_jsp_900_2:j_id_jsp_900_4j_id_{n}','frontEndIdTurma':'{idt}','inciadoPelaBusca':'true','paginaListaTurmasOrigem':'/portais/discente/turmas.jsp'}},'');}}return false}};return (a()==false) ? false : b();" title="Acessar Turma Virtual"><img src="/sigaa/img/avancar.gif"/></a>
</td>
</tr>"""


def _periodo_anterior(p: str) -> str:
    return f'<tr class="destaque no-hover"><td class="periodo" colspan="6">{p}</td></tr>'


# Estrutura copiada da página real (conteúdo fictício). Note o <thead> dentro do <tbody>.
TURMAS_ANTERIORES = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ufrn-container">
<form action="/sigaa/portais/discente/turmas.jsf" enctype="application/x-www-form-urlencoded"
 id="j_id_jsp_900_2" method="post" name="j_id_jsp_900_2">
<input name="j_id_jsp_900_2" type="hidden" value="j_id_jsp_900_2"/>
<table class="listagem" width="80%">
<caption> Todas as Turmas Virtuais (5)</caption>
<tbody>
<thead><tr>
<th width="60%">Disciplina</th><th style="text-align:center;">Turma</th>
<th style="text-align:right;">CH Total</th><th style="text-align:center;">Horário</th><th> </th>
</tr></thead>
{_periodo_anterior("2026.2")}
{_linha_anterior("linhaPar", "TST00001 - Disciplina Exemplo", "01", "80h", "6T1234 (05/08/2026 - 16/12/2026)", "ID01", 1)}
{_periodo_anterior("2026.1")}
{_linha_anterior("linhaImpar", "TST00009 - Antiga", "01", "60h", "2M12 (23/02/2026 - 15/07/2026)", "ID09", 2)}
{_linha_anterior("linhaPar", "TST00010 - Computação Fictícia", "01", "80h", "3T1234 (23/02/2026 - 15/07/2026)", "ID10A", 3)}
{_periodo_anterior("2024.1")}
{_linha_anterior("linhaImpar", "TST00010 - Computação Fictícia", "01", "80h", "5T1234", "ID10B", 4)}
{_linha_anterior("linhaPar", "TST00011 - Noções Fictícias", "02", "40h", "", "ID11", 5)}
</tbody>
<tfoot><tr><td align="center" colspan="5"></td></tr></tfoot>
</table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form>
</div>
</body></html>
"""

# frontEndIdTurma -> (código, nome, período) do cabeçalho da turma virtual aberta
TURMAS_ANTERIORES_IDS = {
    "ID01": ("TST00001", "Disciplina Exemplo", "2026.2"),
    "ID09": ("TST00009", "Antiga", "2026.1"),
    "ID10A": ("TST00010", "Computação Fictícia", "2026.1"),
    "ID10B": ("TST00010", "Computação Fictícia", "2024.1"),
    "ID11": ("TST00011", "Noções Fictícias", "2024.1"),
}

#: frontEndIdTurma de "Minhas turmas" (PORTAL) -> (código, nome, período)
TURMAS_PORTAL_IDS = {
    "AAAA1111": ("TST00001", "Disciplina Exemplo", "2026.2"),
    "BBBB2222": ("TST00002", "Outra Disciplina", "2026.2"),
}
