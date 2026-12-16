"""E2E de responder_questionario contra o SIGAA REAL: só a PRÉVIA (confirmar=False).

A prévia nunca inicia tentativa: no máximo abre a tela de instruções (ícone "Responder").
``proibir_envio`` garante que "Acessar Questionário"/"Enviar" nunca são submetidos.
Sem questionário aberto nas turmas atuais, o teste da prévia é pulado.

uv run --env-file .env pytest -m e2e tests/e2e/test_questionarios_responder.py
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import questionarios as Q

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio"),
]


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
    app.invalidar_cache("questionarios:")
    yield c
    app._client = anterior
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turmas(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    return [t.codigo for t in turmas]


async def test_questionario_inexistente_da_erro_legivel(turmas):
    res = await Q.responder_questionario(turmas[0], "questionário que não existe xyz", {"1": "a"})
    assert "erro" in res and "não encontrado" in res["erro"]


async def test_previa_de_questionario_aberto(turmas, proibir_envio):
    for codigo in turmas:
        lista = await Q.listar_questionarios(codigo)
        assert "erro" not in lista, lista.get("erro")
        abertos = [q for q in lista["questionarios"] if "Responder" in q["acoes"]]
        if not abertos:
            continue
        res = await Q.responder_questionario(codigo, abertos[0]["titulo"], {"1": "a"})
        assert "erro" not in res, res.get("erro")
        assert res["enviado"] is False and "NENHUMA tentativa foi iniciada" in res["aviso"]
        assert set(res["previa"]) >= {"questionario", "tentativas_restantes", "respostas_a_enviar"}
        assert (res["token_confirmacao"] is None) == bool(res["problemas"])
        # confirmar sem token nunca inicia nem envia
        res = await Q.responder_questionario(
            codigo, abertos[0]["titulo"], {"1": "a"}, confirmar=True
        )
        assert res["enviado"] is False and "erro" in res
        assert proibir_envio == []
        return
    pytest.skip("nenhum questionário aberto nas turmas atuais")
