"""E2E de notas_turma contra o SIGAA REAL (somente leitura; asserções só de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_notas_turma.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import notas_turma as N
from sigaa_mcp.features import turmas_anteriores as ta

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

PERIODO_RE = re.compile(r"^\d{4}\.\d$")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    anterior = app._client
    app._client = c
    app.invalidar_cache("notas_turma:")
    yield c
    app._client = anterior
    app.invalidar_cache("notas_turma:")
    await c.aclose()


def _checar_formato(res: dict) -> None:
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["notas_lancadas"], bool)
    assert isinstance(res["mensagens"], list)
    if not res["notas_lancadas"]:
        assert res["unidades"] == []
        assert any("notas" in m.casefold() for m in res["mensagens"])
        return
    assert PERIODO_RE.match(res["disciplina"]["periodo"])
    assert res["unidades"], "relatório sem unidades"
    for u in res["unidades"]:
        assert isinstance(u["numero"], int) and u["numero"] >= 1
        assert u["nota"] is None or 0 <= u["nota"] <= 10
        assert u["metodo"] in {None, *N.METODOS.values()}
        for a in u["avaliacoes"]:
            assert a["abreviacao"]
            assert a["nota"] is None or isinstance(a["nota"], float)
    assert res["faltas"] is None or res["faltas"] >= 0
    assert res["resultado"] is None or 0 <= res["resultado"] <= 10
    # nunca devolve matrícula/nome
    assert "matricula" not in res and "nome" not in res


async def test_notas_turma_atual(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    _checar_formato(await N.notas_da_turma(turmas[0].codigo))


async def test_notas_turma_anterior(client):
    anteriores = ta.parse_turmas_anteriores(await ta.html_turmas_anteriores(client))
    atuais = {t.codigo for t in parsers.parse_turmas_portal(await client.html_portal())}
    antiga = next((t for t in anteriores if t.codigo not in atuais), None)
    if antiga is None:
        pytest.skip("conta sem turmas anteriores")
    res = await N.notas_da_turma(antiga.codigo, periodo=antiga.periodo)
    _checar_formato(res)
    if res["notas_lancadas"]:
        assert res["disciplina"]["codigo"] == antiga.codigo
        assert res["disciplina"]["periodo"] == antiga.periodo
