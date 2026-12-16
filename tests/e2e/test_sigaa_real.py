"""Testes ponta a ponta contra o SIGAA REAL, com a conta de quem roda.

Não rodam por padrão nem no CI. Para rodar:

    uv run --env-file .env pytest -m e2e

Regras:
  * somente leitura: nunca chamar nada que altere dados no SIGAA;
  * asserções genéricas (formato/estrutura), nunca valores pessoais;
  * não imprimir dados pessoais na saída dos testes.
"""

import os
import re
import sys

import pytest
import pytest_asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

CODIGO_RE = re.compile(r"^[A-Z]{2,5}\d{3,6}$")
PERIODO_RE = re.compile(r"^\d{4}\.\d$")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    yield c
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turmas(client):
    html = await client.html_portal()
    assert parsers.is_logged_in(html), "login não confirmado"
    return parsers.parse_turmas_portal(html)


async def test_login_e_turmas(turmas):
    if not turmas:
        pytest.skip("conta sem turmas no semestre atual")
    for t in turmas:
        assert CODIGO_RE.match(t.codigo), t.codigo
        assert t.nome
        assert t.periodo is None or PERIODO_RE.match(t.periodo)


async def test_relatorio_notas(client):
    periodos = parsers.parse_relatorio_notas(await client.html_relatorio_notas())
    assert periodos, "nenhuma tabela de notas encontrada"
    for p in periodos:
        assert PERIODO_RE.match(p.periodo), p.periodo
        for d in p.disciplinas:
            assert CODIGO_RE.match(d.codigo), d.codigo
            assert d.disciplina


async def test_turma_virtual(client, turmas):
    if not turmas:
        pytest.skip("conta sem turmas")
    tv = parsers.parse_turma_virtual(await client.html_turma(turmas[0].codigo))
    assert tv.topicos or tv.blocos, "turma virtual sem tópicos nem blocos"
    titulos = {b.titulo for b in tv.blocos}
    assert {"Atividades", "Avaliações"} & titulos, titulos


async def test_frequencia(client, turmas):
    if not turmas:
        pytest.skip("conta sem turmas")
    f = parsers.parse_frequencia(await client.html_turma_menu(turmas[0].codigo, "Frequência"))
    if f.registros:
        assert re.match(r"\d{2}/\d{2}/\d{4}", f.registros[0].data)
        assert "Presenças Registradas" in f.resumo
    else:
        assert f.mensagens, "sem registros e sem mensagem explicativa"


async def test_turma_antiga_por_periodo(client, turmas):
    """abrir_turma(turma, periodo) abre turmas de semestres anteriores (via "Ver turmas
    anteriores") e o menu lateral funciona a partir delas."""
    async with client.navegar() as nav:
        lista = await nav.get("/sigaa/portais/discente/turmas.jsf")
    atuais = {t.codigo for t in turmas}
    antiga = next(
        (t for t in parsers.parse_turmas_anteriores(lista.text) if t.codigo not in atuais), None
    )
    if antiga is None:
        pytest.skip("conta sem turmas de semestres anteriores")
    html = await client.html_turma_menu(antiga.codigo, "Frequência", antiga.periodo)
    f = parsers.parse_frequencia(html)
    assert f.registros or f.resumo or f.mensagens, "página de frequência não reconhecida"


async def test_servidor_mcp_stdio_com_sigaa_real():
    """Fluxo completo: cliente MCP -> servidor (subprocesso) -> SIGAA."""
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "sigaa_mcp.server"], env=dict(os.environ)
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        res = await s.call_tool("listar_turmas", {})
        assert not res.is_error
        assert all('"erro"' not in c.text for c in res.content)
