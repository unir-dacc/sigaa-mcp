"""Feature matricula (Ensino > Matrícula On-Line), somente leitura.

HTML sintético com a mesma estrutura das páginas reais (veja docs/features/matricula.md):
tags, classes e ids copiados; todo o conteúdo é fictício.
"""

import json
from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import matricula as mat

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
PDF = b"%PDF-1.4\n% comprovante ficticio\n%%EOF\n"

#: texto do menu -> id JSF fictício (inclui itens de escrita que NUNCA podem ser clicados)
MENU = {
    "Realizar Matrícula": "j_id_jsp_500_1",
    "Realizar Matrícula em Turma de Férias": "j_id_jsp_500_2",
    "Ver Comprovante de Matrícula": "j_id_jsp_500_10",
    "Ver Comprovante de Matrícula para Turmas de Férias": "j_id_jsp_500_11",
    "Ver Comprovante de Matrícula para Turmas Suplementares": "j_id_jsp_500_12",
    "Ver Orientações de Matrícula": "j_id_jsp_500_13",
    "Ver Resultado do Processamento": "j_id_jsp_500_14",
    "Meu Plano de Matrículas": "j_id_jsp_500_15",
    "Consultar Turmas do Próx. Semestre": "j_id_jsp_500_16",
}
ESCRITA_IDS = {MENU["Realizar Matrícula"], MENU["Realizar Matrícula em Turma de Férias"]}


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f"{texto}</a></li>"
    )


def _portal(alerta: str = "") -> str:
    """Portal beta com o submenu Matrícula On-Line e, opcionalmente, um alerta "Ops!"."""
    painel = ""
    if alerta:
        painel = f"""
<div class="alert alert-danger alert-dismissible" role="alert">
  <button type="button" class="close" data-dismiss="alert"><span aria-hidden="true">&times;</span>
  <span class="sr-only">Fechar</span></button>
  <div class="icone"><span class="glyphicon glyphicon-remove-sign"></span></div>
  <div class="conteudo">
    <p><b>Ops!</b></p>
    <ul>
      <li>{alerta}</li>
    </ul>
  </div>
</div>"""
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div id="painel-mensagens">{painel}
  <div class="alert alert-warning alert-dismissible" role="alert">
    <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar</span>
    </button>O sistema será reiniciado às 22:00 para fins de atualização.</div>
</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul>{"".join(_link(j, t) for t, j in MENU.items())}</ul>
  <table class="table table-striped table-hover minhas-turmas">
    <thead><tr><th>Componentes curriculares</th><th>Local</th><th>Horário</th><th>Eventos</th>
    </tr></thead><tbody></tbody>
  </table>
</form>
</body></html>
"""


PORTAL = _portal()

_DISCENTE = """
<table class="visualizacao bg-claro" style="width: 90%">
<tr><td width="1%"></td><th width="12%" style="text-align: right;">Matrícula:</th>
<td style="text-align: left;">20990000001</td></tr>
<tr><td></td><th style="text-align: right;"> Discente: </th>
<td style="text-align: left;"> ALUNA FICTICIA DE TESTE </td></tr>
<tr><td></td><th style="text-align: right;">Curso: </th>
<td style="text-align: left;">
CURSO FICTÍCIO - CIDADE - BACHARELADO - Presencial - MT
</td></tr>
<tr><td></td><th style="text-align: right;"> Status: </th>
<td style="text-align: left;"> ATIVO </td></tr>
<tr><td></td><th style="text-align: right;">Tipo:</th>
<td style="text-align: left;"> REGULAR </td></tr>
</table>
"""


def _linha_grade(hora: str, slot: int, celulas: dict[int, str] | None = None) -> str:
    celulas = celulas or {}
    tds = "".join(
        f'<td align="center"><span id="{d}_{slot}">{celulas.get(d, "---")}</span></td>'
        for d in range(2, 8)
    )
    return f'<tr style="font-size: 9px;"><td align="center">{hora}</td>{tds}</tr>'


_ESPACO = '<tr><td colspan="7" style="height: 3px"></td></tr>'

GRADE = (
    """
<table width="100%" class="formulario" align="center"  >
<tr class="titulo" style="background-color: #333366; color: white;">
<td width="14%" align="center">Horários</td><td align="center">Seg</td><td align="center">Ter</td>
<td align="center">Qua</td><td align="center">Qui</td><td align="center">Sex</td>
<td align="center">Sáb</td></tr>
"""
    + _linha_grade("10:30 - 11:20", 103)
    + _linha_grade("11:20 - 12:10", 104)
    + _ESPACO
    + _linha_grade("13:50 - 14:40", 201)
    + _linha_grade("14:40 - 15:30", 202)
    + _linha_grade("15:30 - 16:20", 203, {3: "TST00002"})  # já preenchida no HTML
    + "</table>"
    + """
<script type="text/javascript">
var elem = document.getElementById('5_202');
if (elem) {
elem.innerHTML = 'TST00001';
}
var elem = document.getElementById('5_201');
if (elem) {
elem.innerHTML = 'TST00001';
}
var elem = document.getElementById('2_104');
if (elem) {
elem.innerHTML = 'TST00001';
}
var elem = document.getElementById('2_103');
if (elem) {
elem.innerHTML = 'TST00001';
}
var elem = document.getElementById('5_104');
if (elem) {
elem.innerHTML = 'TST00003';
}
var elem = document.getElementById('5_201');
</script>
"""
)


def _linha_comprovante(classe: str, comp: str, turma: str, local: str, sit: str, idt: int):
    return f"""
<tr class="{classe}" style="font-size: xx-small; border-top: thin dashed;">
<td>{comp}
</td>
<td width="12%">{turma}</td>
<td width="12%">{local}</td>
<td width="15%" style="color:#229; text-align: center;">
<a href="#" onclick="window.open('/sigaa/relatorioProcessamento?idTurma={idt}','resultado','height=480,width=730,resizable=yes,scrollbars=yes');">
{sit}
</a>
</td>
</tr>"""


COMPROVANTE = f"""
<html><head><title>SIGAA</title></head><body>
<div id="relatorio-container">
<div id="relatorio-cabecalho">
<div id="texto">Universidade Fictícia<br>
<span class="dataAtual"> Emitido em
01/08/2099 10:00
</span></div></div>
<div id="relatorio">
<h3> Comprovante de Solicitação de Matrícula
N° 123456
</h3>
<h4> Período 2099.2 </h4>
{_DISCENTE}
<br />
<table class="listagem" style="width: 100%">
<caption>Turmas selecionadas</caption>
<thead><tr><th> Componente Curricular </th><th> Turma </th><th> Local </th>
<th style="text-align: center;"> Situação </th></tr></thead>
<tbody>
{_linha_comprovante("linhaPar", "TST00001 - Disciplina Exemplo - 80h", "Turma 01", "Sala 1", "DEFERIDA", 9001)}
{_linha_comprovante("linhaImpar", "TST00002 - Outra Disciplina - 60h", "Turma 02", "Laboratório 2", "INDEFERIDA", 9002)}
{_linha_comprovante("linhaPar", "TST00003 - Eletiva - Tópicos - 30h", "Turma 01", "Sala 3", "EM ESPERA", 9003)}
</tbody>
</table>
<br>
{GRADE}
</div>
<div style="color: gray; text-align: center" >
<center>
Para verificar a autenticidade deste documento acesse https://sigaa.exemplo.br/sigaa/public,
informando <br/>o número do documento e o código de verificação.
</center>
<center>Data de Emissão: 01/08/2099 </center>
<center>Número do Documento: 777</center>
<center>Código de Verificação: abc123def0</center>
</div>
</div>
</body></html>
"""


def _aluno(n: int, matricula: str, nome: str, sit: str, prior: str) -> str:
    return (
        f"<tr>\n<td>{n}</td>\n<td>{matricula}</td>\n<td>{nome}</td>\n<td>CURSO\nFICTICIO</td>\n"
        f"<td>{sit}</td>\n<td>\n{prior}\n</td>\n</tr>"
    )


def _relatorio(alunos: str, codigo: str = "TST00001") -> str:
    return f"""
<html><head><title>SIGAA</title></head><body>
<div
id="content">
<h1>Resultado
do
Processamento
de
Matr&iacute;cula</h1>
<table
class="noborder">
<tr><td valign="top">
<h2>Informa&ccedil;&otilde;es
da
Turma</h2>
<table>
<tr><td>Componente
Curricular</td><td>
{codigo}
-
Disciplina
Exemplo</td></tr>
<tr><td>Turma</td><td>
01
</td></tr>
<tr><td>Hor&aacute;rio</td><td>
2M45
(01/08/2099
-
15/12/2099)
</td></tr>
<tr><td>Capacidade</td><td>
40
</td></tr>
</table>
</td></tr>
</table>
<table class="reservas">
<tr><th align="left"><strong>Vagas Reservadas</strong></th>
<th align="right">Ingressantes*</th><th align="right">Demais alunos</th></tr>
<tr class="total"><td>Total</td><td align="right">
5
</td><td align="right">
0
</td></tr>
</table>
<table>
<caption>OUTROS</caption>
<thead>
<tr><th class="no">#</th><th class="mat">Matr&iacute;cula</th><th class="nome">Nome</th>
<th class="curso">Curso</th><th class="sit">Situa&ccedil;&atilde;o</th><th class="tipo">Prior.</th>
</tr>
</thead>
{alunos}
</table>
<br/>
<table class="noborder">
<tr><td>
<h2>Legenda
de
Prioridades</h2>
I
-
Aluno
Nivelado<br/>
II
-
Aluno
Pré-concluinte<br/>
III*
-
Aluno
em
Recupera&ccedil;&atilde;o
com
prioridade<br/>
IV
-
Aluno
Adiantado<br/>
<br/>
&sect;
1<sup>o</sup>
Alunos com ingresso por vestibular t&ecirc;m prioridade.<br/>
</td></tr>
</table>
</div>
</body>
</html>
"""


RELATORIO_DEFERIDA = _relatorio(
    _aluno(1, "20990000099", "OUTRO ALUNO FICTICIO", "MATRICULADO", "I")
    + _aluno(2, "20990000001", "ALUNA FICTICIA DE TESTE", "MATRICULADO", "II")
    + _aluno(3, "20990000098", "TERCEIRO COLEGA FICTICIO", "MATRICULADO", "IV")
)
RELATORIO_INDEFERIDA = _relatorio(
    _aluno(1, "20990000099", "OUTRO ALUNO FICTICIO", "MATRICULADO", "I")
    + _aluno(2, "20990000001", "ALUNA FICTICIA DE TESTE", "EXCEDENTE", "III*"),
    codigo="TST00002",
)

ORIENTACOES = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2>
<a href='/sigaa/verPortalDiscente.do'>Portal do Discente</a> &gt;
Matrícula de Discente
&gt; Matrículas Submetidas
</h2>
<div class="descricaoOperacao"><p><b>Caro Aluno(a),</b></p><p>Texto explicativo.</p></div>
<div class="box-geral">
<div class="box-secao">
<div class="titulo"><h3><span>Dados do discente</span></h3></div>
<form id="j_id_jsp_400_415" name="j_id_jsp_400_415" method="post"
 action="/sigaa/graduacao/matricula/turmas_analisadas.jsf">
<dl class="dl-horizontal"><dt>Discente:</dt><dd>20990000001 - ALUNA FICTICIA DE TESTE
<a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('j_id_jsp_400_415'),{'j_id_jsp_400_415:j_id_jsp_400_416':'j_id_jsp_400_415:j_id_jsp_400_416','id':'1'},'');}return false" class="btn btn-primary btn-xs">Ver histórico</a>
</dd></dl>
<input type="hidden" name="javax.faces.ViewState" value="j_id8" />
</form>
</div>
<form id="j_id_jsp_400_418" name="j_id_jsp_400_418" method="post"
 action="/sigaa/graduacao/matricula/turmas_analisadas.jsf">
<div class="box-secao">
<div class="titulo"><h3><span>Solicitações de matrícula analisadas</span></h3></div>
<table class="table listagem" style="width: 100%">
<thead><tr>
<th width="8%"></th><th>Componente Curricular</th><th width="10%">Situação</th>
<th width="10%" nowrap="nowrap">Submetida em</th><th width="10%" nowrap="nowrap">Analisada em</th>
<th>Analisada por</th><th width="8%" ></th>
</tr></thead>
<tbody>
<tr class="linhaPar" style="font-size:90%">
<td align="center"><a href="javascript:void(0);" onclick="PainelTurma.show(1)"
 title="Ver Detalhes dessa turma">
Turma 01
</a></td>
<td><b><a href="javascript:void(0);" onclick="PainelComponente.show(1)"
 title="Ver Detalhes do Componente Curricular">
TST00001</a> - Disciplina Exemplo
</b></td>
<td style="color: ;"> SUBMETIDA </td>
<td>20/07/2099</td><td></td><td></td>
<td align="center"> DEFERIDA </td>
</tr>
<tr class="linhaImpar" style="font-size:90%">
<td align="center"><a href="javascript:void(0);" onclick="PainelTurma.show(2)"
 title="Ver Detalhes dessa turma">Turma 02</a></td>
<td><b><a href="javascript:void(0);" onclick="PainelComponente.show(2)"
 title="Ver Detalhes do Componente Curricular">TST00002</a> - Outra Disciplina</b></td>
<td style="color: red;"> NEGADA </td>
<td>20/07/2099</td><td>22/07/2099</td><td>COORDENAÇÃO FICTÍCIA</td>
<td align="center"> INDEFERIDA </td>
</tr>
<tr class="linhaImpar"><td colspan="7"><i>Cursar primeiro o pré-requisito TST00000.</i></td></tr>
</tbody>
</table>
</div>
<div class="box-secao">
<div class="titulo"><h3><span>Orientação geral de matrícula</span></h3></div>
<p>Priorize as disciplinas obrigatórias.</p>
<p>Procure a coordenação em caso de dúvidas.</p>
</div>
<input type="hidden" name="javax.faces.ViewState" value="j_id8" />
</form>
</div>
</body></html>
"""

PLANO = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2> <a href='/sigaa/verPortalDiscente.do'>Portal do Discente</a> &gt; Plano de Matrícula 2099.2</h2>
{_DISCENTE}
<br />
<table class="listagem" style="width: 100%">
<caption>Plano de Matrícula</caption>
<thead style="font-size: xx-small;"><tr>
<th width="8%">Turma</th><th>Componente Curricular</th>
<th width="10%" nowrap="nowrap">Cadastrada em</th>
<th width="20%" style="text-align: center;">Situação</th>
<th width="10%" nowrap="nowrap">Analisada em</th><th>Analisada por</th>
</tr></thead>
<tbody>
<tr><td colspan="6" class="subFormulario"> Solicitações de Matrícula </td></tr>
<tr class="linhaPar" style="font-size: xx-small">
<td align="center"><a href="javascript:void(0);" onclick="PainelTurma.show(1)"
 title="Ver Detalhes dessa turma">
Turma 01
</a></td>
<td><b><a href="javascript:void(0);" onclick="PainelComponente.show(1)"
 title="Ver Detalhes do Componente Curricular">
TST00001
</a> - Disciplina Exemplo
</b></td>
<td>20/07/2099 10:42</td>
<td style="text-align: center;">
<span class="statusProcessamento">
SUBMETIDA <br />
</span>
DEFERIDA
</td>
<td>22/07/2099</td><td>COORDENAÇÃO FICTÍCIA</td>
</tr>
<tr><td colspan="6" class="subFormulario"> Matrículas sem Solicitação pelo Discente </td></tr>
<tr class="linhaPar" style="font-size: xx-small">
<td align="center"></td>
<td><b><a href="javascript:void(0);" onclick="PainelComponente.show(9)"
 title="Ver Detalhes do Componente Curricular">
TST00200
</a> - TCC - TRABALHO FICTÍCIO DE CONCLUSÃO
</b></td>
<td>
16/08/2099 14:51
</td>
<td style="text-transform: uppercase; text-align: center"> MATRICULADO </td>
<td></td><td></td>
</tr>
<tr class="linhaPar" style="font-size:0.8em;">
<td> </td><td>Docente(s): </td>
<td style="color: #555;" colspan="4">PROFESSORA FICTÍCIA (Usuário: <b>00000000000</b>)</td>
</tr>
</tbody>
</table>
<br>
<form id="j_id_jsp_300_1" name="j_id_jsp_300_1" method="post"
 action="/sigaa/graduacao/matricula/plano_matricula/plano.jsf">
<center><input id="j_id_jsp_300_1:cancelarOp" type="submit" name="j_id_jsp_300_1:cancelarOp"
 value="Cancelar" /></center>
<input type="hidden" name="javax.faces.ViewState" value="j_id11" />
</form>
</body></html>
"""

# Layout hipotético (a conta usada no mapeamento não tinha turmas solicitadas): tabela
# listagem com cabeçalho lido dinamicamente.
PROXIMO_SEMESTRE = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2>Portal do Discente &gt; Turmas Solicitadas para 2100.1</h2>
<table class="listagem">
<caption>Turmas solicitadas (3)</caption>
<thead><tr><th>Componente Curricular</th><th>Turma</th><th>Docente(s)</th><th>Horário</th>
<th>Vagas</th><th>Local</th><th>Situação</th></tr></thead>
<tbody>
<tr><td colspan="7" class="subFormulario">2º Período</td></tr>
<tr class="linhaPar"><td>TST00010 - Computação Fictícia</td><td>01</td><td>DOCENTE FICTÍCIO</td>
<td>3T1234</td><td>40</td><td>Sala 10</td><td>SOLICITADA</td></tr>
<tr class="linhaImpar"><td>TST00011 - Noções de Ótica</td><td>01</td><td></td>
<td>5M12</td><td>30</td><td>--</td><td>ATENDIDA</td></tr>
<tr class="linhaPar"><td>TST00012 - Ótica Avançada</td><td>02</td><td>OUTRO DOCENTE</td>
<td>6N12</td><td>25</td><td>Lab 3</td><td>SOLICITADA</td></tr>
</tbody>
</table>
</body></html>
"""

OPS_FERIAS = (
    "O discente selecionado não possui matrículas em componentes do período de férias vigente."
)
OPS_PROXIMO = "A coordenação de curso ainda não realizou nenhuma solicitação de turma para 2100.1"


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(
    paginas: dict[str, str | httpx.Response] | None = None,
    relatorios: dict[str, str] | None = None,
):
    """Portal com o menu de matrícula; cada item (pelo texto do menu) devolve uma página."""
    base: dict[str, str | httpx.Response] = {
        "Ver Comprovante de Matrícula": COMPROVANTE,
        "Ver Resultado do Processamento": COMPROVANTE,
        "Ver Orientações de Matrícula": ORIENTACOES,
        "Meu Plano de Matrículas": PLANO,
        "Ver Comprovante de Matrícula para Turmas de Férias": _portal(OPS_FERIAS),
        "Ver Comprovante de Matrícula para Turmas Suplementares": _portal(
            "Não há Calendário Suplementar Vigente."
        ),
        "Consultar Turmas do Próx. Semestre": _portal(OPS_PROXIMO),
    }
    base.update(paginas or {})
    rel = {"9001": RELATORIO_DEFERIDA, "9002": RELATORIO_INDEFERIDA}
    if relatorios is not None:
        rel = relatorios

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL)
        if req.method == "GET" and path == "/sigaa/relatorioProcessamento":
            idt = req.url.params.get("idTurma")
            return _html(rel[idt]) if idt in rel else httpx.Response(404)
        if req.method == "POST" and path == PORTAL_PATH:
            for jid in ESCRITA_IDS:
                assert f"form:{jid}" not in dados, "item de ESCRITA clicado!"
            for texto, jid in MENU.items():
                if f"form:{jid}" in dados and texto in base:
                    pag = base[texto]
                    return pag if isinstance(pag, httpx.Response) else _html(pag)
        return None

    return [rota]


def _clicados(fake: FakeSigaa) -> list[str]:
    ids = {f"form:{j}": t for t, j in MENU.items()}
    return [ids[k] for _, d in fake.posts for k in d if k in ids]


# --------------------------------------------------------------------------- unitários


def test_mensagens_pagina_le_ops_com_lista_e_ignora_aviso_global():
    msgs = mat.mensagens_pagina(_portal(OPS_FERIAS))
    assert msgs == [f"Ops! {OPS_FERIAS}"]
    assert mat.mensagens_pagina(PORTAL) == []


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("TST00001 - Disciplina Exemplo - 80h", ("TST00001", "Disciplina Exemplo", "80h")),
        ("TST00200 - TCC - TRABALHO FICTÍCIO", ("TST00200", "TCC - TRABALHO FICTÍCIO", None)),
        ("  TST00002 -  Outra   Disciplina ", ("TST00002", "Outra Disciplina", None)),
        ("Sem código", (None, "Sem código", None)),
    ],
)
def test_separar_componente(texto, esperado):
    assert mat.separar_componente(texto) == esperado


def test_parse_comprovante():
    c = mat.parse_comprovante(COMPROVANTE)
    assert (c.tipo, c.numero, c.periodo, c.emitido_em) == (
        "regular",
        "123456",
        "2099.2",
        "01/08/2099 10:00",
    )
    # nome e matrícula do estudante não são devolvidos
    assert c.discente == {
        "curso": "CURSO FICTÍCIO - CIDADE - BACHARELADO - Presencial - MT",
        "status": "ATIVO",
        "tipo": "REGULAR",
    }
    assert "20990000001" not in json.dumps(mat.to_dict(c))
    assert [(t.codigo, t.turma, t.situacao) for t in c.turmas] == [
        ("TST00001", "01", "DEFERIDA"),
        ("TST00002", "02", "INDEFERIDA"),
        ("TST00003", "01", "EM ESPERA"),
    ]
    t1 = c.turmas[0]
    assert (t1.componente, t1.carga_horaria, t1.local) == ("Disciplina Exemplo", "80h", "Sala 1")
    # horários seguidos são unidos; o intervalo (linha vazia) separa os turnos; ordem por dia
    assert t1.horarios == ["Seg 10:30-12:10", "Qui 13:50-15:30"]
    assert c.turmas[1].horarios == ["Ter 15:30-16:20"]  # célula já preenchida no HTML
    assert c.turmas[2].componente == "Eletiva - Tópicos"
    assert c.turmas[2].horarios == ["Qui 11:20-12:10"]
    assert c.autenticacao == mat.Autenticacao(
        numero_documento="777",
        codigo_verificacao="abc123def0",
        data_emissao="01/08/2099",
        url_verificacao="https://sigaa.exemplo.br/sigaa/public",
    )
    assert c.mensagens == []


def test_parse_comprovante_fora_do_periodo():
    c = mat.parse_comprovante(_portal(OPS_FERIAS), "ferias")
    assert c.turmas == [] and c.numero is None and c.tipo == "ferias"
    assert c.mensagens == [f"Ops! {OPS_FERIAS}"]


def test_parse_comprovante_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        mat.parse_comprovante("<html><body><p>Outra coisa</p></body></html>")


def test_links_processamento():
    assert mat.links_processamento(COMPROVANTE) == {
        "TST00001": "/sigaa/relatorioProcessamento?idTurma=9001",
        "TST00002": "/sigaa/relatorioProcessamento?idTurma=9002",
        "TST00003": "/sigaa/relatorioProcessamento?idTurma=9003",
    }


def test_parse_relatorio_processamento_so_a_linha_do_estudante():
    r = mat.parse_relatorio_processamento(RELATORIO_DEFERIDA, "20990000001")
    assert r == {
        "mensagens": [],
        "horario": "2M45 (01/08/2099 - 15/12/2099)",
        "capacidade": 40,
        "vagas_reservadas": {"Ingressantes*": "5", "Demais alunos": "0"},
        "posicao": 2,
        "total_processados": 3,
        "grupo": "OUTROS",
        "situacao_no_processamento": "MATRICULADO",
        "prioridade": "II",
        "prioridade_descricao": "Aluno Pré-concluinte",
    }
    texto = json.dumps(r, ensure_ascii=False)
    for terceiro in ("OUTRO ALUNO", "TERCEIRO COLEGA", "20990000099", "20990000098"):
        assert terceiro not in texto
    sem = mat.parse_relatorio_processamento(RELATORIO_DEFERIDA, "00000000000")
    assert "posicao" not in sem and sem["capacidade"] == 40


def test_montar_resultado():
    r = mat.montar_resultado(
        COMPROVANTE, {"TST00001": RELATORIO_DEFERIDA, "TST00002": RELATORIO_INDEFERIDA}
    )
    assert (r.numero, r.periodo, r.deferidas, r.indeferidas, r.outras) == (
        "123456",
        "2099.2",
        1,
        1,
        1,
    )
    t1, t2, t3 = r.turmas
    assert (t1.deferida, t1.situacao_no_processamento, t1.posicao) == (True, "MATRICULADO", 2)
    assert (t2.deferida, t2.situacao_no_processamento, t2.prioridade) == (
        False,
        "EXCEDENTE",
        "III*",
    )
    assert t2.prioridade_descricao == "Aluno em Recuperação com prioridade"
    assert (t3.deferida, t3.posicao, t3.capacidade) == (None, None, None)
    texto = json.dumps(mat.to_dict(r), ensure_ascii=False)
    assert "FICTICIA DE TESTE" not in texto and "OUTRO ALUNO" not in texto


def test_parse_orientacoes():
    o = mat.parse_orientacoes(ORIENTACOES)
    assert o.mensagens == []
    assert o.orientacao_geral == (
        "Priorize as disciplinas obrigatórias.\nProcure a coordenação em caso de dúvidas."
    )
    s1, s2 = o.solicitacoes
    assert s1 == mat.SolicitacaoAnalisada(
        codigo="TST00001",
        componente="Disciplina Exemplo",
        turma="01",
        situacao="SUBMETIDA",
        resultado="DEFERIDA",
        submetida_em="20/07/2099",
    )
    assert (s2.situacao, s2.resultado, s2.analisada_em, s2.analisada_por) == (
        "NEGADA",
        "INDEFERIDA",
        "22/07/2099",
        "COORDENAÇÃO FICTÍCIA",
    )
    assert s2.observacao == "Cursar primeiro o pré-requisito TST00000."


def test_parse_orientacoes_sem_dados():
    o = mat.parse_orientacoes(_portal("Não há solicitações de matrícula."))
    assert o.solicitacoes == [] and o.orientacao_geral is None
    assert o.mensagens == ["Ops! Não há solicitações de matrícula."]


def test_parse_plano():
    p = mat.parse_plano(PLANO)
    assert p.periodo == "2099.2"
    assert p.discente["status"] == "ATIVO" and "matrícula" not in p.discente
    i1, i2 = p.itens
    assert i1 == mat.ItemPlano(
        secao="Solicitações de Matrícula",
        codigo="TST00001",
        componente="Disciplina Exemplo",
        turma="01",
        cadastrada_em="20/07/2099 10:42",
        situacao_solicitacao="SUBMETIDA",
        situacao="DEFERIDA",
        analisada_em="22/07/2099",
        analisada_por="COORDENAÇÃO FICTÍCIA",
    )
    assert (i2.secao, i2.turma, i2.situacao, i2.situacao_solicitacao) == (
        "Matrículas sem Solicitação pelo Discente",
        None,
        "MATRICULADO",
        None,
    )
    assert i2.componente == "TCC - TRABALHO FICTÍCIO DE CONCLUSÃO"
    assert i2.cadastrada_em == "16/08/2099 14:51"
    # identificador de usuário do docente nunca é devolvido
    assert i2.docentes == "PROFESSORA FICTÍCIA"
    assert "00000000000" not in json.dumps(mat.to_dict(p))


def test_parse_plano_sem_dados():
    p = mat.parse_plano(_portal("Não há plano de matrícula."))
    assert p.itens == [] and p.mensagens == ["Ops! Não há plano de matrícula."]


def test_parse_turmas_proximo_semestre():
    r = mat.parse_turmas_proximo_semestre(PROXIMO_SEMESTRE)
    assert r.periodo == "2100.1"
    assert [(t.codigo, t.turma, t.vagas) for t in r.turmas] == [
        ("TST00010", "01", "40"),
        ("TST00011", "01", "30"),
        ("TST00012", "02", "25"),
    ]
    t1 = r.turmas[0]
    assert (t1.componente, t1.docente, t1.horario, t1.local, t1.secao) == (
        "Computação Fictícia",
        "DOCENTE FICTÍCIO",
        "3T1234",
        "Sala 10",
        "2º Período",
    )
    assert t1.colunas["Situação"] == "SOLICITADA"
    assert (r.turmas[1].docente, r.turmas[1].local) == (None, None)


def test_parse_turmas_proximo_semestre_sem_solicitacao():
    r = mat.parse_turmas_proximo_semestre(_portal(OPS_PROXIMO))
    assert r.turmas == [] and r.periodo == "2100.1"
    assert r.mensagens == [f"Ops! {OPS_PROXIMO}"]


def test_filtrar_turmas():
    r = mat.parse_turmas_proximo_semestre(PROXIMO_SEMESTRE)
    assert [t.codigo for t in mat.filtrar_turmas(r, "tst00011").turmas] == ["TST00011"]
    assert [t.codigo for t in mat.filtrar_turmas(r, "otica").turmas] == ["TST00011", "TST00012"]
    assert mat.filtrar_turmas(r, "inexistente").turmas == []
    assert mat.filtrar_turmas(r, None) is r


def test_itens_de_escrita_sao_recusados():
    for texto in ("Realizar Matrícula", "Confirmar Matrícula", "Solicitar Matrícula"):
        with pytest.raises(SigaaError, match="este módulo só consulta"):
            mat._conferir_item_leitura(texto)
    for texto in mat.ITENS.values():
        mat._conferir_item_leitura(texto)


# --------------------------------------------------------------------------- integração


async def test_comprovante_via_menu():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    html = await mat.html_item(c, "comprovante")
    assert mat.parse_comprovante(html).numero == "123456"
    assert _clicados(fake) == ["Ver Comprovante de Matrícula"]
    await c.aclose()


async def test_resultado_processamento_busca_relatorio_de_cada_turma():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await mat.resultado_processamento(c)
    assert _clicados(fake) == ["Ver Resultado do Processamento"]
    assert fake.gets.count("/sigaa/relatorioProcessamento") == 3
    assert (r.deferidas, r.indeferidas) == (1, 1)
    assert r.turmas[0].posicao == 2 and r.turmas[1].situacao_no_processamento == "EXCEDENTE"
    # TST00003: relatório inexistente (HTTP 404) não derruba a consulta das outras turmas
    assert r.turmas[2].mensagens == [mat._RELATORIO_INDISPONIVEL]
    assert r.turmas[2].posicao is None
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    def _usar(**kw):
        fake = FakeSigaa(rotas=_rotas(**kw))
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache("matricula:")
        return fake

    yield _usar
    app.invalidar_cache("matricula:")


async def test_ferramentas_de_consulta(cliente_falso):
    fake = cliente_falso(
        relatorios={"9001": RELATORIO_DEFERIDA, "9002": RELATORIO_INDEFERIDA, "9003": ""}
    )
    c = await mat.comprovante_matricula()
    assert c["numero"] == "123456" and len(c["turmas"]) == 3
    assert c["turmas"][0]["horarios"] == ["Seg 10:30-12:10", "Qui 13:50-15:30"]
    assert (await mat.comprovante_matricula(periodo="2099/2"))["numero"] == "123456"
    outro = await mat.comprovante_matricula(periodo="2098.1")
    assert outro["turmas"] == [] and "2099.2" in outro["mensagens"][0]
    assert "erro" in await mat.comprovante_matricula(periodo="ontem")

    o = await mat.orientacoes_matricula()
    assert o["solicitacoes"][1]["observacao"].startswith("Cursar primeiro")
    p = await mat.plano_matriculas()
    assert p["periodo"] == "2099.2" and len(p["itens"]) == 2
    r = await mat.resultado_processamento_matricula()
    assert r["deferidas"] == 1
    assert r["turmas"][2]["mensagens"] == [mat._RELATORIO_INDISPONIVEL]  # vazio
    # nada de itens de escrita, e cada página aberta só uma vez (cache)
    assert sorted(_clicados(fake)) == sorted(
        [
            "Ver Comprovante de Matrícula",
            "Ver Orientações de Matrícula",
            "Meu Plano de Matrículas",
            "Ver Resultado do Processamento",
        ]
    )


async def test_ferramentas_fora_do_periodo(cliente_falso):
    cliente_falso()
    f = await mat.comprovante_matricula_ferias()
    assert f["turmas"] == [] and f["mensagens"] == [f"Ops! {OPS_FERIAS}"]
    s = await mat.comprovante_matricula_suplementar()
    assert s["tipo"] == "suplementar" and s["mensagens"] == [
        "Ops! Não há Calendário Suplementar Vigente."
    ]
    t = await mat.turmas_proximo_semestre()
    assert t == {"periodo": "2100.1", "turmas": [], "mensagens": [f"Ops! {OPS_PROXIMO}"]}


async def test_turmas_proximo_semestre_com_filtro(cliente_falso):
    fake = cliente_falso(paginas={"Consultar Turmas do Próx. Semestre": PROXIMO_SEMESTRE})
    todas = await mat.turmas_proximo_semestre()
    assert len(todas["turmas"]) == 3
    filtradas = await mat.turmas_proximo_semestre(componente="Ótica")
    assert [t["codigo"] for t in filtradas["turmas"]] == ["TST00011", "TST00012"]
    assert _clicados(fake) == ["Consultar Turmas do Próx. Semestre"]  # filtro usa o cache


async def test_baixar_comprovante_html(cliente_falso, tmp_path: Path, monkeypatch):
    cliente_falso()
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    r = await mat.baixar_comprovante_matricula()
    caminho = Path(r["caminho"])
    assert caminho.parent == tmp_path / "matricula"
    assert caminho.name == "comprovante_matricula_2099.2.html"
    assert (r["mime"], r["numero"], r["periodo"]) == ("text/html", "123456", "2099.2")
    assert r["autenticacao"]["codigo_verificacao"] == "abc123def0"
    salvo = caminho.read_text(encoding="utf-8")
    assert '<meta charset="utf-8"><base href="https://sigaa.unir.br/">' in salvo
    assert r["tamanho"] == caminho.stat().st_size
    r2 = await mat.baixar_comprovante_matricula(pasta=str(tmp_path / "matricula"))
    assert Path(r2["caminho"]).name == "comprovante_matricula_2099.2 (1).html"


async def test_baixar_comprovante_pdf(cliente_falso, tmp_path: Path):
    pdf = httpx.Response(
        200,
        content=PDF,
        headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="comprovante.pdf"',
        },
    )
    cliente_falso(paginas={"Ver Comprovante de Matrícula para Turmas de Férias": pdf})
    r = await mat.baixar_comprovante_matricula(pasta=str(tmp_path), tipo="ferias")
    caminho = Path(r["caminho"])
    assert r["mime"] == "application/pdf" and caminho.suffix == ".pdf"
    assert caminho.name.startswith("comprovante_matricula_ferias_")
    assert caminho.read_bytes() == PDF and r["tamanho"] == len(PDF)


async def test_baixar_comprovante_sem_dados_e_tipo_invalido(cliente_falso, tmp_path: Path):
    cliente_falso()
    r = await mat.baixar_comprovante_matricula(pasta=str(tmp_path), tipo="ferias")
    assert "erro" in r and OPS_FERIAS in r["erro"]
    r = await mat.baixar_comprovante_matricula(pasta=str(tmp_path), tipo="outro")
    assert "erro" in r and "inválido" in r["erro"]
    assert list(tmp_path.iterdir()) == []
