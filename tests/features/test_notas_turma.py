"""Notas da turma (Ver Notas): parser com HTML sintético (estrutura real) e fluxo no FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import notas_turma as N

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client

# ----------------------------------------------------------------------------- fixtures

MENU = """
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  <a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('formMenu'),{'formMenu:j_id_jsp_9_99':'formMenu:j_id_jsp_9_99'},'');}return false">
    <div class="itemMenu">Ver Notas</div></a>
</form>"""

TURMA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
{fx.cabecalho_turma("TST00001", "Disciplina Exemplo", "2026.2")}
{MENU}
<div class="topico-aula"><div class="titulo">Aula 1</div></div>
</body></html>
"""
TURMA_ANTIGA = TURMA.replace("TST00001 - ", "TST00007 - ").replace("(2026.2 -", "(2025.1 -")

# Sem notas o SIGAA volta para a página principal da turma com um aviso.
SEM_NOTAS = TURMA.replace(
    "<body>",
    """<body><div id="painel-erros"><ul class="warning">
    <li>Ainda não foram lançadas notas.</li>
    <li>O sistema será reiniciado às 22:00.<br/>Agradecemos a compreensão.</li></ul>
    <div id="fechar-painel-erros"><a href="javascript://nop/">(x) fechar mensagens</a></div>
    </div>""",
    1,
)


def _aval(id_: str, abrev: str, nome: str, nota_max: str, peso: str) -> str:
    return f"""<th id="aval_{id_}" style="text-align: right;">{abrev}</th>
    <input type="hidden" id="abrevAval_{id_}" value="{abrev}" />
    <input type="hidden" id="denAval_{id_}" value="{nome}" />
    <input type="hidden" id="notaAval_{id_}" value="{nota_max}" />
    <input type="hidden" id="pesoAval_{id_}" value="{peso}" />"""


def _relatorio(tipos, cab1, cab2, celulas, linhas_extra="", h3=None):
    h3 = h3 or "TST00001 - Disciplina Exemplo (80h) - Turma: 01 (2026.1)"
    tipos_html = "".join(
        f'<input type="hidden" id="tipoUnid{i}" value="{t}" />' for i, t in enumerate(tipos, 1)
    )
    tr2 = f'<tr id="trAval" bgcolor="#C4D2EB"><th></th><th></th>{cab2}</tr>' if cab2 else ""
    tds = "".join(f'<td style="text-align: right">{c}</td>' for c in celulas)
    return f"""<html><head><title>SIGAA</title></head><body>
<div id="relatorio-paisagem-container">
<div id="relatorio-cabecalho"><a href="/sigaa/ava/index.jsf">Turma Virtual</a>
<span class="dataAtual">Emitido em 01/01/2026 10:00</span></div>
<div id="relatorio"><br/>
{tipos_html}
<h3>{h3}</h3><hr/><br/>
<div class="notas" style="clear: both;">
<table class="tabelaRelatorio" width="100%"><caption>Alunos Matriculados</caption>
<thead><tr>
  <th width="10%">Matrícula</th><th>Nome</th>{cab1}
  <th>Reposição</th><th>Resultado</th><th>Faltas</th><th>Sit.</th>
</tr>{tr2}</thead>
<tbody><tr class="linhaPar">
  <td nowrap="nowrap">2020000000</td><td nowrap="nowrap">ALUNO FICTICIO</td>{tds}
</tr>{linhas_extra}</tbody></table></div></div></div></body></html>"""


# Unidade 1 por soma (3 avaliações), unidade 2 por média ponderada (2 avaliações).
RELATORIO = _relatorio(
    ["S", "P", "P"],
    '<th colspan="4">Unid. 1</th><th colspan="3">Unid. 2</th>',
    _aval("11", "exc", "Exercícios", "2.0", "1")
    + _aval("12", "sem1", "Seminário 1", "3.0", "1")
    + _aval("13", "prv", "Prova", "5.0", "1")
    + '<th id="unid">Nota</th>'
    + _aval("21", "AV2", "Segunda Avaliação", "", "8")
    + _aval("22", "ATV", "Atividade", "", "2")
    + '<th id="unid">Nota</th><th></th><th></th><th></th><th></th>',
    ["1,5", "3,0", "4,0", "8,5", "7,0", "", "7,0", "", "7,8", "4", "APR"],
)

# Sem avaliações cadastradas: uma coluna (a nota) por unidade e sem a 2ª linha.
RELATORIO_SIMPLES = _relatorio(
    ["P", "P", "P"],
    '<th colspan="1">Unid. 1</th><th colspan="1">Unid. 2</th>',
    None,
    ["6,0", "", "", "", "2", "MATR"],
)


# ----------------------------------------------------------------------------- unitários


def test_parse_relatorio_com_avaliacoes():
    n = N.parse_notas_turma(RELATORIO)
    assert n.notas_lancadas is True
    assert n.disciplina["codigo"] == "TST00001" and n.disciplina["periodo"] == "2026.1"
    assert n.disciplina["carga_horaria"] == "80h" and n.disciplina["turma"] == "01"
    u1, u2 = n.unidades
    assert (u1.numero, u1.nota, u1.metodo) == (1, 8.5, "Soma das Notas")
    assert [(a.abreviacao, a.nome, a.nota, a.nota_maxima, a.peso) for a in u1.avaliacoes] == [
        ("exc", "Exercícios", 1.5, 2.0, None),
        ("sem1", "Seminário 1", 3.0, 3.0, None),
        ("prv", "Prova", 4.0, 5.0, None),
    ]
    assert (u2.nota, u2.metodo) == (7.0, "Média Ponderada")
    assert [(a.abreviacao, a.nota, a.peso, a.nota_maxima) for a in u2.avaliacoes] == [
        ("AV2", 7.0, 8.0, None),
        ("ATV", None, 2.0, None),
    ]
    assert (n.reposicao, n.resultado, n.faltas) == (None, 7.8, 4)
    assert (n.situacao, n.situacao_descricao) == ("APR", "Aprovado")
    assert n.media_parcial == 7.75 and "Plano de Curso" in n.observacao


def test_parse_relatorio_sem_avaliacoes():
    n = N.parse_notas_turma(RELATORIO_SIMPLES)
    assert [(u.numero, u.nota, u.avaliacoes) for u in n.unidades] == [(1, 6.0, []), (2, None, [])]
    assert n.resultado is None and n.faltas == 2 and n.situacao_descricao == "Matriculado"
    assert n.media_parcial == 6.0


def test_nao_devolve_matricula_nem_nome():
    d = str(N.to_dict(N.parse_notas_turma(RELATORIO)))
    assert "2020000000" not in d and "ALUNO FICTICIO" not in d


def test_parse_sem_notas():
    n = N.parse_notas_turma(SEM_NOTAS)
    assert n.notas_lancadas is False and n.unidades == []
    assert n.mensagens[0] == "Ainda não foram lançadas notas."


def test_parse_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        N.parse_notas_turma(TURMA)
    torto = RELATORIO.replace('<td nowrap="nowrap">ALUNO FICTICIO</td>', "")
    with pytest.raises(SigaaError, match="não bate"):
        N.parse_notas_turma(torto)


def test_parse_recusa_mais_de_uma_linha():
    outra = '<tr class="linhaImpar"><td>1</td><td>OUTRO</td>' + "<td></td>" * 11 + "</tr>"
    rel = _relatorio(
        ["S"],
        '<th colspan="1">Unid. 1</th>',
        None,
        ["5,0", "", "", "", "-"],
        linhas_extra=outra.replace("<td></td>" * 11, "<td></td>" * 5),
    )
    with pytest.raises(SigaaError, match="exatamente uma linha"):
        N.parse_notas_turma(rel)
    selecionado = rel.replace('class="linhaImpar"', 'class="linhaImpar alunoSelecionado"')
    assert N.parse_notas_turma(selecionado).unidades[0].nota is None  # a linha "OUTRO"


def test_cabecalho_disciplina_fora_do_padrao():
    assert N.cabecalho_disciplina("Algo diferente") == {
        "descricao": "Algo diferente",
        "codigo": None,
        "periodo": None,
    }


# ----------------------------------------------------------------------------- integração

TURMAS_ANTERIORES = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="j_id_jsp_900_2" name="j_id_jsp_900_2" method="post"
      action="/sigaa/portais/discente/turmas.jsf">
<input name="j_id_jsp_900_2" type="hidden" value="j_id_jsp_900_2"/>
<table class="listagem"><thead><tr><th>Disciplina</th><th>Turma</th><th>CH Total</th>
<th>Horário</th><th></th></tr></thead><tbody>
<tr class="destaque"><td class="periodo" colspan="6">2025.1</td></tr>
<tr class="linhaPar"><td>TST00007 - Antiga Fictícia</td><td>01</td><td>60h</td><td>2M12</td>
<td><a href="#" title="Acessar Turma Virtual" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('j_id_jsp_900_2'),{'j_id_jsp_900_2:j_id_1':'j_id_jsp_900_2:j_id_1','frontEndIdTurma':'ID07'},'');}return false">ir</a></td></tr>
</tbody></table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form></body></html>
"""

RELATORIO_ANTIGO = RELATORIO.replace(
    "TST00001 - Disciplina Exemplo (80h) - Turma: 01 (2026.1)",
    "TST00007 - Antiga Fictícia (60h) - Turma: 01 (2025.1)",
)


class Rotas:
    def __init__(
        self, notas: str = RELATORIO, antigo: str = RELATORIO_ANTIGO, turma_antiga: str = ""
    ):
        self.notas = notas
        self.antigo = antigo
        self.turma_antiga = turma_antiga or TURMA_ANTIGA
        self.turma_aberta: str | None = None

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if path == "/sigaa/portais/discente/turmas.jsf":
            if req.method == "GET":
                return httpx.Response(200, text=TURMAS_ANTERIORES)
            assert dados["frontEndIdTurma"] == "ID07"
            self.turma_aberta = "antiga"
            return httpx.Response(200, text=self.turma_antiga)
        if req.method != "POST":
            return None
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in dados:
            self.turma_aberta = "atual"
            return httpx.Response(200, text=TURMA)
        if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_9_99" in dados:
            assert dados["javax.faces.ViewState"] == "j_id10"
            return httpx.Response(
                200, text=self.antigo if self.turma_aberta == "antiga" else self.notas
            )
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


async def test_notas_da_turma(ambiente):
    _, fake = ambiente()
    res = await N.notas_da_turma("TST00001")
    assert res["turma"] == "TST00001" and res["notas_lancadas"] is True
    assert [u["nota"] for u in res["unidades"]] == [8.5, 7.0]
    assert res["unidades"][0]["avaliacoes"][0] == {
        "abreviacao": "exc",
        "nome": "Exercícios",
        "nota": 1.5,
        "nota_maxima": 2.0,
        "peso": None,
    }
    assert res["resultado"] == 7.8 and res["situacao"] == "APR"
    n = len(fake.posts)
    assert (await N.notas_da_turma("tst00001"))["resultado"] == 7.8
    assert len(fake.posts) == n  # cache


async def test_notas_da_turma_sem_notas(ambiente):
    ambiente(notas=SEM_NOTAS)
    res = await N.notas_da_turma("TST00001")
    assert res["notas_lancadas"] is False and res["unidades"] == []
    assert "Ainda não foram lançadas notas." in res["mensagens"]


async def test_notas_da_turma_anterior(ambiente):
    rotas, _ = ambiente()
    res = await N.notas_da_turma("TST00007", periodo="2025.1")
    assert rotas.turma_aberta == "antiga"
    assert res["disciplina"]["codigo"] == "TST00007" and res["periodo"] == "2025.1"
    res = await N.notas_da_turma("TST00007", periodo="2020.1")
    assert "não encontrada no período 2020.1" in res["erro"]


async def test_notas_da_turma_confere_turma_aberta(ambiente):
    ambiente(turma_antiga=TURMA)  # SIGAA "abre" outra turma
    res = await N.notas_da_turma("TST00007", periodo="2025.1")
    assert "abriu outra turma (TST00001) em vez de TST00007" in res["erro"]


async def test_turma_inexistente(ambiente):
    ambiente()
    res = await N.notas_da_turma("XYZ99999")
    assert "não encontrada" in res["erro"]
