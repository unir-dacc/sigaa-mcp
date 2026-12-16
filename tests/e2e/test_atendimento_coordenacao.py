"""E2E do Atendimento ao Aluno (perguntas à coordenação) contra o SIGAA REAL (somente
leitura; o formulário de nova pergunta nunca é enviado: ``proibir_envio``).

uv run --env-file .env pytest -m e2e tests/e2e/test_atendimento_coordenacao.py
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import atendimento_coordenacao as at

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


async def test_perguntas_e_resposta(client):
    r = await at.listar(client)
    assert r["total"] == len(r["perguntas"])
    assert r["perguntas"] or r["mensagens"]  # vazio: "Não possui perguntas."
    for p in r["perguntas"]:
        assert p["campos"]
    if not r["perguntas"]:
        return
    # a resposta vem do GET tela_aluno.jsf?id=N; sem resposta: respondida=False + mensagem
    det = await at.ler(client, "1")
    assert det["campos"] or (det["respondida"] is False and det["mensagens"])
