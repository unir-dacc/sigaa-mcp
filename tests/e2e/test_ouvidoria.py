"""E2E de ouvidoria (manifestações) e processos do aluno contra o SIGAA REAL (somente
leitura; asserções de formato, sem dados pessoais).

uv run --env-file .env pytest -m e2e tests/e2e/test_ouvidoria.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import ouvidoria

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("proibir_envio"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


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


async def test_manifestacoes_e_detalhe(client):
    r = await ouvidoria.listar_manifestacoes(client)
    assert isinstance(r["total"], int) and r["total"] >= len(r["manifestacoes"])
    # vazio = lista vazia + mensagem do SIGAA
    assert r["manifestacoes"] or r["mensagens"]
    # a tabela aninhada de manifestações nunca vira "mensagem" (regressão)
    assert not any("Número/Ano" in m for m in r["mensagens"])
    for m in r["manifestacoes"]:
        assert m["campos"]
    if not r["manifestacoes"]:
        return
    det = await ouvidoria.ler(client, "1")
    assert det["campos"]
    assert not re.search(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", json.dumps(det))


async def test_processos(client):
    r = await ouvidoria.listar_processos(client)
    assert r["total"] == len(r["processos"])
    assert r["processos"] or r["mensagens"]
    for p in r["processos"]:
        assert p["campos"]
    # a matrícula que o SIGAA põe na mensagem "Ops!" é removida
    assert not re.search(r"\b\d{9,}\b", json.dumps(r))
