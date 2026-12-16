"""Solicitações acadêmicas (consulta): parsers e fluxo no FakeSigaa.

HTML sintético com a estrutura real (veja docs/features/solicitacoes_academicas.md). A conta
usada no mapeamento não tinha solicitações: as listas com dados seguem o padrão
``table.listagem`` das páginas vazias (cabeçalho real da Reposição de Avaliação) e o parser
lê os cabeçalhos dinamicamente.
"""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import solicitacoes_academicas as sa

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = "<li>O sistema será reiniciado às 22:00 para fins de atualização.</li>"


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f"{texto}</a></li>"
    )


def _secao(titulo: str, *links: str) -> str:
    return f'<li><a href="#">{titulo}</a><ul>{"".join(links)}</ul></li>'


MENU = f"""
<ul>
 <li><span>Ensino</span><ul>
  {
    _secao(
        "Solicitar Turmas Específicas",
        _link("j_1", "Solicitar Turma Específica"),
        _link("j_2", "Visualizar Solicitações Enviadas"),
    )
}
  {
    _secao(
        "Solicitações de Turma de Férias",
        _link("j_3", "Solicitar Turma de Férias"),
        _link("j_4", "Visualizar Solicitações Enviadas"),
    )
}
  {
    _secao(
        "Trancamento Parcial de Matrícula",
        _link("j_5", "Exibir Andamento do Trancamento Parcial"),
        _link("j_6", "Exibir Andamento do Trancamento em Período Suplementar"),
    )
}
  {
    _secao(
        "Trancamento Geral",
        _link("j_7", "Iniciar Solicitação de Trancamento Geral"),
        _link("j_8", "Exibir Solicitações de Trancamento Geral"),
    )
}
  {
    _secao(
        "Reposição de Avaliação",
        _link("j_9", "Solicitar Reposição de Avaliação"),
        _link("j_10", "Exibir Solicitações"),
    )
}
 </ul></li>
</ul>"""


def _portal(ops: str = "", viewstate: str = "j_id1") -> str:
    alerta = (
        f"""<div class="alert alert-danger alert-dismissible" role="alert">
        <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar
        </span></button><div class="conteudo"><p><b>Ops!</b></p><ul><li>{ops}</li></ul>
        </div></div>"""
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}
<div class="alert alert-warning"><div class="conteudo"><ul>{AVISO_GLOBAL}</ul></div></div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />{MENU}
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" />
</form></body></html>"""


def _interna(titulo: str, corpo: str, ops: str = "") -> str:
    alerta = (
        f'<div class="alert alert-danger"><div class="conteudo"><p><b>Ops!</b></p><ul>'
        f"<li>{ops}</li></ul></div></div>"
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}<div class="alert alert-warning"><ul>{AVISO_GLOBAL}</ul>
</div></div>
<div class="ufrn-container"><h2>Portal do Discente &gt; {titulo}</h2>{corpo}</div>
</body></html>"""


DADOS_DISCENTE = """
<table class="visualizacao bg-claro"><tr><th>Matrícula:</th><td>209900001</td></tr>
<tr><th>Discente:</th><td>FULANO FICTÍCIO</td></tr></table>"""

REPOSICAO_VAZIA = _interna(
    "Reposição de Avaliação &gt; Exibir Solicitações",
    """<p>Caro Aluno,</p><form id="form"><table class="listagem">
<caption>Lista de Solicita&#231;&#245;es</caption><thead><tr>
<th>Data da Solicita&#231;&#227;o</th><th>Discente</th><th>Curso</th><th>Avalia&#231;&#227;o</th>
<th>Data da Avalia&#231;&#227;o</th><th>Status</th><th colspan="2"></th></tr></thead>
<tr><td colspan="8" align="center"><i>Nenhum Solicita&#231;&#227;o Cadastrada.</i></td></tr>
</table></form>""",
)

REPOSICAO = _interna(
    "Reposição de Avaliação &gt; Exibir Solicitações",
    """<form id="form"><table class="listagem"><caption>Lista de Solicitações</caption><thead><tr>
<th>Data da Solicitação</th><th>Discente</th><th>Curso</th><th>Avaliação</th>
<th>Data da Avaliação</th><th>Status</th><th colspan="2"></th></tr></thead>
<tr class="linhaPar"><td>10/04/2030</td><td>FULANO FICTÍCIO</td><td>CURSO FICTÍCIO</td>
  <td>Prova 1 - TST0001</td><td>05/04/2030</td><td>DEFERIDA</td>
  <td><a href="#" onclick="x()" title="Cancelar"><img src="/sigaa/img/delete.gif"/></a></td>
  <td></td></tr>
<tr class="linhaImpar"><td>11/05/2030</td><td>FULANO FICTÍCIO</td><td>CURSO FICTÍCIO</td>
  <td>Prova 2 - TST0002</td><td>08/05/2030</td><td>CADASTRADA</td><td></td><td></td></tr>
</table></form>""",
)

TRANCAMENTO_GERAL_VAZIO = _interna(
    "Solicitações de Trancamento Geral",
    DADOS_DISCENTE,
    ops="Nenhuma Solicitação de Trancamento Geral cadastrada para o Discente informado.",
)

TRANCAMENTO_GERAL = _interna(
    "Solicitações de Trancamento Geral",
    DADOS_DISCENTE
    + """<table class="listagem"><thead><tr><td>Data</td><td>Período</td><td>Situação</td>
<td>Parecer</td></tr></thead><tbody><tr class="linhaPar"><td>01/02/2030</td><td>2030.1</td>
<td>ANALISADA</td><td>Parecer fictício.</td></tr></tbody></table>""",
)

TURMA_FERIAS_VAZIA = _interna(
    "Solicitações de Turma de Férias",
    """<p>Caro Aluno(a),</p><ul><li>Pendente: aguardando análise.</li></ul>
<center><div class="infoAltRem"><img src="/sigaa/img/cronograma/remover.gif" />: Cancelar
Solicitação</div></center>
<br><div style="font-style: italic; text-align:center">Voc&#234; n&#227;o realizou nenhuma
solicita&#231;&#227;o de de F&#233;rias neste per&#237;odo.</div>""",
)

TURMA_ESPECIFICA = _interna(
    "Solicitações de Turma Específica",
    """<table class="listagem"><caption>Solicitações</caption><thead><tr><th>Componente</th>
<th>Horário</th><th>Situação</th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>TST0003 - Componente Fictício</td><td>24M12</td><td>Pendente</td>
<td></td></tr></tbody></table>""",
)


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(paginas: dict[str, str]):
    """``paginas``: id do link (j_2...) -> HTML da resposta. Registra os ViewStates usados."""

    def rota(req: httpx.Request, dados: dict):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            return _html(_portal())
        if req.method == "POST" and req.url.path == PORTAL_PATH:
            for jid, pagina in paginas.items():
                if f"form:{jid}" in dados:
                    return _html(pagina)
        return None

    return [rota]


TODAS_VAZIAS = {
    "j_5": _portal("Você não realizou nenhuma solicitação de trancamento.", "j_id20"),
    "j_6": _portal(
        "Não foi possível identificar o calendário acadêmico vigente para iniciar esta operação",
        "j_id21",
    ),
    "j_8": TRANCAMENTO_GERAL_VAZIO,
    "j_10": REPOSICAO_VAZIA,
    "j_2": _interna(
        "Solicitações de Turma Específica",
        '<div style="font-style: italic">Você não realizou nenhuma solicitação de Específica '
        "neste período.</div>",
    ),
    "j_4": TURMA_FERIAS_VAZIA,
}

# --------------------------------------------------------------------------- unitários


def test_link_na_secao_desambigua_textos_repetidos():
    html = _portal()
    a = sa.link_na_secao(
        html, "Solicitações de Turma de Férias", "Visualizar Solicitações Enviadas"
    )
    assert "form:j_4" in a["onclick"]
    a = sa.link_na_secao(html, "Solicitar Turmas Específicas", "Visualizar Solicitações Enviadas")
    assert "form:j_2" in a["onclick"]
    assert sa.link_na_secao(html, "Outra Seção", "Exibir Solicitações") is None


def test_tipos_so_apontam_para_links_de_consulta():
    for t in sa.TIPOS:
        assert not sa._ACOES.search(t.link), t.link


def test_parse_portal_sem_dados():
    sol, msgs = sa.parse_solicitacoes(_portal("Você não realizou nenhuma solicitação."))
    assert sol == [] and msgs == ["Ops! Você não realizou nenhuma solicitação."]
    assert sa.eh_portal(_portal())


def test_parse_reposicao_vazia_e_com_dados():
    sol, msgs = sa.parse_solicitacoes(REPOSICAO_VAZIA)
    assert sol == [] and msgs == ["Nenhum Solicitação Cadastrada."]
    sol, msgs = sa.parse_solicitacoes(REPOSICAO)
    assert msgs == []
    assert [(s.data, s.situacao) for s in sol] == [
        ("10/04/2030", "DEFERIDA"),
        ("11/05/2030", "CADASTRADA"),
    ]
    assert sol[0].campos == {
        "Data da Solicitação": "10/04/2030",
        "Curso": "CURSO FICTÍCIO",
        "Avaliação": "Prova 1 - TST0001",
        "Data da Avaliação": "05/04/2030",
        "Status": "DEFERIDA",
    }
    # nome do estudante (coluna Discente) nunca é devolvido
    assert "FULANO" not in json.dumps([s.campos for s in sol], ensure_ascii=False)


def test_parse_trancamento_geral_ignora_dados_pessoais():
    sol, msgs = sa.parse_solicitacoes(TRANCAMENTO_GERAL_VAZIO)
    assert sol == []
    assert msgs == [
        "Ops! Nenhuma Solicitação de Trancamento Geral cadastrada para o Discente informado."
    ]
    (s,), _ = sa.parse_solicitacoes(TRANCAMENTO_GERAL)
    assert (s.data, s.situacao, s.parecer) == ("01/02/2030", "ANALISADA", "Parecer fictício.")
    assert s.campos["Período"] == "2030.1"


def test_parse_turma_ferias_vazia_e_especifica():
    sol, msgs = sa.parse_solicitacoes(TURMA_FERIAS_VAZIA)
    assert sol == [] and msgs == [
        "Você não realizou nenhuma solicitação de de Férias neste período."
    ]
    (s,), _ = sa.parse_solicitacoes(TURMA_ESPECIFICA)
    assert s.situacao == "Pendente" and s.data is None
    assert s.campos["Componente"] == "TST0003 - Componente Fictício"


# --------------------------------------------------------------------------- integração


async def test_buscar_andamento_todos_vazios_reaproveita_portal():
    fake = FakeSigaa(rotas=_rotas(TODAS_VAZIAS))
    c = make_client(fake)
    grupos = await sa.buscar_andamento(c)
    assert [g.tipo for g in grupos] == [t.chave for t in sa.TIPOS]
    assert all(g.solicitacoes == [] and g.mensagens and g.erro is None for g in grupos)
    assert grupos[0].mensagens == ["Ops! Você não realizou nenhuma solicitação de trancamento."]
    cliques = [d for p, d in fake.posts if p == PORTAL_PATH]
    # ordem dos cliques e o ViewState usado em cada um (a página "Ops!" serve de portal)
    assert [next(k for k in d if k.startswith("form:j_")) for d in cliques] == [
        "form:j_5",
        "form:j_6",
        "form:j_8",
        "form:j_10",
        "form:j_2",
        "form:j_4",
    ]
    assert [d["javax.faces.ViewState"] for d in cliques] == [
        "j_id1",
        "j_id20",
        "j_id21",
        "j_id1",
        "j_id1",
        "j_id1",
    ]
    # GET do portal só quando a página anterior não era o portal
    assert fake.gets.count(PORTAL_PATH) == 4
    r = sa.resumo_andamento(grupos)
    assert r["total"] == 0 and "Nenhuma solicitação" in r["observacao"]
    assert "erro" not in r["grupos"][0]
    json.dumps(r)
    await c.aclose()


async def test_buscar_andamento_com_dados_e_filtro_de_tipos():
    fake = FakeSigaa(rotas=_rotas({"j_10": REPOSICAO, "j_8": TRANCAMENTO_GERAL}))
    c = make_client(fake)
    grupos = await sa.buscar_andamento(c, ["reposicao_avaliacao", "trancamento_geral"])
    assert [(g.tipo, len(g.solicitacoes)) for g in grupos] == [
        ("reposicao_avaliacao", 2),
        ("trancamento_geral", 1),
    ]
    assert sa.resumo_andamento(grupos)["total"] == 3
    with pytest.raises(SigaaError, match="desconhecido"):
        await sa.buscar_andamento(c, ["matricula"])
    await c.aclose()


async def test_buscar_andamento_link_ausente_vira_erro_do_grupo():
    fake = FakeSigaa(rotas=_rotas(TODAS_VAZIAS))
    c = make_client(fake)
    original = sa.TIPOS[0]
    sumido = sa.TipoSolicitacao("x", "X", "Seção Inexistente", "Exibir Algo")
    sa.POR_CHAVE["x"] = sumido
    try:
        grupos = await sa.buscar_andamento(c, ["x", original.chave])
    finally:
        del sa.POR_CHAVE["x"]
    assert "não encontrado" in grupos[0].erro
    assert grupos[1].erro is None and grupos[1].mensagens
    await c.aclose()


async def test_buscar_andamento_pagina_desconhecida_vira_erro_do_grupo():
    estranha = _interna("Outra Página", "<table class='visualizacao'><tr><td>x</td></tr></table>")
    fake = FakeSigaa(rotas=_rotas({**TODAS_VAZIAS, "j_10": estranha}))
    c = make_client(fake)
    (g,) = await sa.buscar_andamento(c, ["reposicao_avaliacao"])
    assert g.solicitacoes == [] and "layout" in g.erro
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=_rotas({**TODAS_VAZIAS, "j_10": REPOSICAO}))
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("solicitacoes:")
    yield fake
    app.invalidar_cache("solicitacoes:")


async def test_ferramenta(cliente_falso):
    r = await sa.andamento_solicitacoes()
    assert r["total"] == 2
    grupo = next(g for g in r["grupos"] if g["tipo"] == "reposicao_avaliacao")
    assert grupo["solicitacoes"][0]["situacao"] == "DEFERIDA"
    n = len(cliente_falso.posts)
    await sa.andamento_solicitacoes()  # cache
    assert len(cliente_falso.posts) == n
    r = await sa.andamento_solicitacoes(tipos=["inexistente"])
    assert set(r) == {"erro"}
