"""E2E de comunidades virtuais contra o SIGAA REAL (só listagem; asserções de formato).
A busca envia o formulário de consulta (somente leitura), por isso não usa
``proibir_envio``; participar/inativar nunca é acionado.

uv run --env-file .env pytest -m e2e tests/e2e/test_comunidades.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import comunidades as cv

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA = re.compile(r"^\d{2}/\d{2}/\d{4}$")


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


async def test_minhas_comunidades(client):
    r = await cv.minhas(client)
    assert r["total"] == len(r["comunidades"])
    for c in r["comunidades"]:
        assert c["nome"]


async def test_buscar_comunidades_e_paginar(client):
    r = await cv.buscar(client, "a")
    assert r["comunidades"], "a busca por 'a' deveria achar comunidades públicas"
    assert r["pagina"] == 1 and r["total"] >= len(r["comunidades"])
    for c in r["comunidades"]:
        assert c["nome"] and c["tipo"] in cv.TIPOS and DATA.match(c["criada_em"])
        assert set(c) == {"nome", "tipo", "criada_em"}  # sem "Criada por"
    if (r["total_paginas"] or 1) < 2:
        return
    r2 = await cv.buscar(client, "a", pagina=2)
    assert r2["pagina"] == 2 and r2["comunidades"]
    assert r2["comunidades"] != r["comunidades"]
