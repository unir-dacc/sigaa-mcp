"""E2E de estágio contra o SIGAA REAL (somente leitura; asserções de formato). Nenhum
formulário é enviado: ``proibir_envio`` garante.

uv run --env-file .env pytest -m e2e tests/e2e/test_estagio.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import estagio as es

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


async def test_vagas_estagio(client):
    r = await es.buscar_vagas(client)
    assert r["total"] == len(r["ofertas"])
    assert r["ofertas_do_seu_curso"] >= r["total"]
    assert r["ofertas"] or r["mensagens"] or r.get("observacao")
    for o in r["ofertas"]:
        assert o["titulo"] and o["grupo"] == "seu_curso"
        assert isinstance(o["cursos"], list)


async def test_meus_estagios(client):
    r = await es.buscar_estagios(client)
    assert r["total"] == len(r["estagios"])
    # vazio = lista vazia + mensagem do SIGAA ("Você não possui Estágios Cadastrados.")
    assert r["estagios"] or r["mensagens"]
    for e in r["estagios"]:
        assert e["campos"]
        assert e["inicio"] is None or re.fullmatch(r"\d{2}/\d{2}/\d{4}", e["inicio"])
    assert not re.search(r"\b\d{9,}\b", json.dumps(r, ensure_ascii=False))
