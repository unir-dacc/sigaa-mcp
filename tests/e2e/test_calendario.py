"""E2E do calendário acadêmico no SIGAA real (somente leitura, asserções de formato)."""

import os
import re
from datetime import date

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import calendario as cal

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
    yield c
    await c.aclose()


async def test_calendario_academico_atual(client):
    r = await cal.obter_calendario(client)
    if "aviso" in r:
        pytest.skip(f"calendário publicado como arquivo: {r['aviso']}")
    assert PERIODO_RE.match(r["periodo"]), r["periodo"]
    assert r["eventos"], "calendário sem eventos com data"
    for e in r["eventos"]:
        assert e["evento"]
        assert e["texto"]
        inicio = date.fromisoformat(e["inicio"])
        if e["fim"] is not None:
            assert inicio <= date.fromisoformat(e["fim"]), e["evento"]
    letivo = r["periodo_letivo"]
    assert letivo is not None
    assert date.fromisoformat(letivo["inicio"]) < date.fromisoformat(letivo["fim"])
    assert all(isinstance(n, str) and n for n in r["nao_definidos"])
