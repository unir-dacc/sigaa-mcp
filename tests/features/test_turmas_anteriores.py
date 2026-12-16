"""Feature turmas_anteriores: parser (HTML sintético) e navegação contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import turmas_anteriores as ta
from sigaa_mcp.parsers import soup_of

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client


def _linha(classe: str, disciplina: str, turma: str, ch: str, horario: str, idt: str, n: int):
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


def _periodo(p: str) -> str:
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
{_periodo("2026.2")}
{_linha("linhaPar", "TST00001 - Disciplina Exemplo", "01", "80h", "6T1234 (05/08/2026 - 16/12/2026)", "ID01", 1)}
{_periodo("2026.1")}
{_linha("linhaImpar", "TST00009 - Antiga", "01", "60h", "2M12 (23/02/2026 - 15/07/2026)", "ID09", 2)}
{_linha("linhaPar", "TST00010 - Computação Fictícia", "01", "80h", "3T1234 (23/02/2026 - 15/07/2026)", "ID10A", 3)}
{_periodo("2024.1")}
{_linha("linhaImpar", "TST00010 - Computação Fictícia", "01", "80h", "5T1234", "ID10B", 4)}
{_linha("linhaPar", "TST00011 - Noções Fictícias", "02", "40h", "", "ID11", 5)}
</tbody>
<tfoot><tr><td align="center" colspan="5"></td></tr></tfoot>
</table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form>
</div>
</body></html>
"""

# frontEndIdTurma -> (código, nome, período) do cabeçalho da turma virtual aberta
TURMAS_FAKE = {
    "ID01": ("TST00001", "Disciplina Exemplo", "2026.2"),
    "ID09": ("TST00009", "Antiga", "2026.1"),
    "ID10A": ("TST00010", "Computação Fictícia", "2026.1"),
    "ID10B": ("TST00010", "Computação Fictícia", "2024.1"),
    "ID11": ("TST00011", "Noções Fictícias", "2024.1"),
}


def _turma_virtual(codigo: str, nome: str, periodo: str) -> str:
    cabecalho = f"""
<div class="dados-menu" id="nomeTurma">
<p id="linkCodigoTurma" style="display:inline;" title="5T1234">{codigo} - </p>
<p id="linkNomeTurma" style="display:inline;" title="5T1234">{nome}</p>
<p id="linkPeriodoTurma" style="display:inline;" title="5T1234">
<span title="5T1234">
					 		- T01
					 		</span>
<!-- comentário do SIGAA -->
					({periodo} - 5T1234)
					 </p>
</div>"""
    return fx.TURMA_VIRTUAL.replace("<body>", "<body>" + cabecalho, 1)


def rota_turmas_anteriores(lista: str = TURMAS_ANTERIORES):
    def rota(req: httpx.Request, dados: dict):
        if req.url.path != ta.URL_TURMAS_ANTERIORES:
            return None
        if req.method == "GET":
            return httpx.Response(200, text=lista)
        if dados.get("frontEndIdTurma") in TURMAS_FAKE:
            return httpx.Response(200, text=_turma_virtual(*TURMAS_FAKE[dados["frontEndIdTurma"]]))
        return httpx.Response(500, text="POST inesperado")

    return rota


# --------------------------------------------------------------------------- unitários


def test_parse_turmas_anteriores():
    turmas = ta.parse_turmas_anteriores(TURMAS_ANTERIORES)
    assert [(t.periodo, t.codigo) for t in turmas] == [
        ("2026.2", "TST00001"),
        ("2026.1", "TST00009"),
        ("2026.1", "TST00010"),
        ("2024.1", "TST00010"),
        ("2024.1", "TST00011"),
    ]
    t = turmas[0]
    assert t.nome == "Disciplina Exemplo"
    assert t.turma == "T01"
    assert t.carga_horaria == "80h"
    assert t.horario == "6T1234 (05/08/2026 - 16/12/2026)"
    assert turmas[4].turma == "T02"
    assert turmas[4].horario is None


def test_parse_colunas_lidas_pelo_cabecalho():
    # inverte as colunas Turma e CH Total no cabeçalho e nas linhas
    html = TURMAS_ANTERIORES.replace(
        '<th style="text-align:center;">Turma</th>\n<th style="text-align:right;">CH Total</th>',
        '<th style="text-align:right;">CH Total</th>\n<th style="text-align:center;">Turma</th>',
    ).replace(
        '<td align="center">01</td>\n<td align="right">80h</td>',
        '<td align="right">80h</td>\n<td align="center">01</td>',
    )
    t = ta.parse_turmas_anteriores(html)[0]
    assert (t.turma, t.carga_horaria) == ("T01", "80h")


def test_parse_sem_tabela():
    assert ta.parse_turmas_anteriores("<html><body>Nenhuma turma encontrada</body></html>") == []
    with pytest.raises(SigaaError, match="layout"):
        ta.parse_turmas_anteriores("<html><body><p>outra coisa</p></body></html>")


def test_cabecalho_turma_virtual():
    cab = ta.cabecalho_turma_virtual(_turma_virtual("TST00010", "Computação Fictícia", "2024.1"))
    assert cab == {"codigo": "TST00010", "nome": "Computação Fictícia", "periodo": "2024.1"}


def test_escolher_turma():
    linhas = ta._linhas(soup_of(TURMAS_ANTERIORES))
    t, a = ta.escolher_turma(linhas, "tst00009")
    assert (t.codigo, t.periodo) == ("TST00009", "2026.1")
    assert "ID09" in a["onclick"]
    t, a = ta.escolher_turma(linhas, "TST00010", "2024.1")
    assert t.periodo == "2024.1" and "ID10B" in a["onclick"]
    t, _ = ta.escolher_turma(linhas, "noções")  # trecho do nome
    assert t.codigo == "TST00011"
    with pytest.raises(SigaaError, match="informe o período"):
        ta.escolher_turma(linhas, "TST00010")
    with pytest.raises(SigaaError, match="não encontrada no período 2026.2"):
        ta.escolher_turma(linhas, "TST00010", "2026.2")
    with pytest.raises(SigaaError, match="não encontrada"):
        ta.escolher_turma(linhas, "XYZ")


# --------------------------------------------------------------------------- integração


@pytest.fixture
def fake(monkeypatch):
    fake = FakeSigaa(rotas=[rota_turmas_anteriores()])
    client = make_client(fake)
    monkeypatch.setattr(ta, "get_client", lambda: client)
    app.invalidar_cache()
    yield fake
    app.invalidar_cache()


async def test_listar_turmas_anteriores(fake):
    dados = await ta.listar_turmas_anteriores()
    assert len(dados) == 5
    assert dados[0] == {
        "periodo": "2026.2",
        "codigo": "TST00001",
        "nome": "Disciplina Exemplo",
        "turma": "T01",
        "carga_horaria": "80h",
        "horario": "6T1234 (05/08/2026 - 16/12/2026)",
    }


async def test_listar_filtra_periodo_e_usa_cache(fake):
    dados = await ta.listar_turmas_anteriores(periodo=" 2024.1 ")
    assert [t["codigo"] for t in dados] == ["TST00010", "TST00011"]
    n_posts = len(fake.posts)
    assert len(await ta.listar_turmas_anteriores(periodo="2026.1")) == 2
    assert len(fake.posts) == n_posts  # veio do cache
    r = await ta.listar_turmas_anteriores(periodo="1999.1")
    assert "erro" in r and "2026.2, 2026.1, 2024.1" in r["erro"]


async def test_turma_virtual_anterior(fake):
    tv = await ta.turma_virtual_anterior("TST00009")
    assert tv["turma"] == "TST00009 - Antiga (2026.1)"
    assert tv["topicos"][0]["titulo"].startswith("Introdução")
    assert {b["titulo"] for b in tv["blocos"]} >= {"Atividades", "Avaliações"}
    path, post = fake.posts[-1]
    assert path == ta.URL_TURMAS_ANTERIORES
    assert post["frontEndIdTurma"] == "ID09"
    assert post["javax.faces.ViewState"] == "j_id3"
    assert post["j_id_jsp_900_2"] == "j_id_jsp_900_2"
    assert post["paginaListaTurmasOrigem"] == "/portais/discente/turmas.jsp"


async def test_turma_virtual_anterior_codigo_repetido(fake):
    r = await ta.turma_virtual_anterior("TST00010")
    assert "erro" in r and "2026.1" in r["erro"] and "2024.1" in r["erro"]
    assert not any("frontEndIdTurma" in d for _, d in fake.posts)  # não abriu nada

    tv = await ta.turma_virtual_anterior("TST00010", periodo="2024.1")
    assert tv["turma"] == "TST00010 - Computação Fictícia (2024.1)"
    assert fake.posts[-1][1]["frontEndIdTurma"] == "ID10B"

    tv = await ta.turma_virtual_anterior("TST00010", periodo="2026.1")
    assert tv["turma"].endswith("(2026.1)")
    assert fake.posts[-1][1]["frontEndIdTurma"] == "ID10A"


async def test_turma_virtual_anterior_confere_cabecalho(monkeypatch):
    def rota_errada(req, dados):
        if req.url.path != ta.URL_TURMAS_ANTERIORES:
            return None
        if req.method == "GET":
            return httpx.Response(200, text=TURMAS_ANTERIORES)
        return httpx.Response(200, text=_turma_virtual("TST00010", "Computação Fictícia", "2026.1"))

    client = make_client(FakeSigaa(rotas=[rota_errada]))
    monkeypatch.setattr(ta, "get_client", lambda: client)
    app.invalidar_cache()
    r = await ta.turma_virtual_anterior("TST00010", periodo="2024.1", atualizar=True)
    assert "erro" in r and "2026.1" in r["erro"]
    app.invalidar_cache()


async def test_turma_inexistente(fake):
    r = await ta.turma_virtual_anterior("NAO00000")
    assert "erro" in r and "listar_turmas_anteriores" in r["erro"]


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    for nome in ("listar_turmas_anteriores", "turma_virtual_anterior"):
        assert tools[nome].annotations.read_only_hint is True
        assert tools[nome].description
