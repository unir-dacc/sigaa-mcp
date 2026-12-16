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

PORTAL = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<form id="form" name="form" method="post" action="/sigaa/portais/discente/beta/discente.jsf">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="subsistema" value="">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul><li><a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('form'),{'form:j_id_jsp_111_4':'form:j_id_jsp_111_4'},'');}return false">Consultar Minhas Notas</a></li></ul>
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

TURMA_VIRTUAL = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  <div class="itemMenu"><a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('formMenu'),{'formMenu:j_id_jsp_222_60':'formMenu:j_id_jsp_222_60'},'');}return false">Frequência</a></div>
</form>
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
