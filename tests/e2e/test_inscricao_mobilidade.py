"""E2E da inscrição em editais de mobilidade contra o SIGAA REAL: lista de editais e só a
PRÉVIA da inscrição (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_inscricao_mobilidade.py

Nenhum formulário é enviado (``proibir_envio``); o POST "Realizar Inscrição" do formulário
também falha o teste. Asserções só de formato.
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import inscricao_mobilidade as MB

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("proibir_envio", "sem_inscricao_real"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


@pytest.fixture
def sem_inscricao_real(monkeypatch):
    async def proibido(*a, **k):
        raise AssertionError("e2e nunca pode enviar a inscrição de mobilidade")

    monkeypatch.setattr(MB, "_enviar_inscricao", proibido)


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
    app.invalidar_cache(MB.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(MB.CACHE)
    await c.aclose()


async def test_editais_abertos(client):
    res = await MB.editais_mobilidade_abertos(incluir_fechados=True, atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["editais"]) and isinstance(res["mensagens"], list)
    if not res["editais"]:
        assert res["mensagens"], "lista vazia sem mensagem do SIGAA"
    for e in res["editais"]:
        assert e["titulo"] and isinstance(e["aceita_inscricao"], bool)
        assert e["inscricoes_abertas"] in {True, False, None}


async def test_previa_inscricao(client):
    res = await MB.editais_mobilidade_abertos()
    abertos = [e for e in res["editais"] if e["aceita_inscricao"]]
    if not abertos:
        out = await MB.inscrever_edital_mobilidade("edital inexistente e2e")
        assert "erro" in out and out.get("inscrito") in {None, False}
        return
    out = await MB.inscrever_edital_mobilidade(abertos[0]["id"] or "1")
    assert out["inscrito"] is False and "NÃO pode ser desfeita" in out["previa"]["compromisso"]
