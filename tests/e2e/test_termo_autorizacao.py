"""E2E do termo de autorização contra o SIGAA REAL: consulta e PRÉVIA (nunca confirmar=True).

A conta usada nos testes não tem produções acadêmicas: o resultado esperado é o erro com a
mensagem do SIGAA ("Não existem Publicações Acadêmicas"); com produções, confere a estrutura.

uv run --env-file .env pytest -m e2e tests/e2e/test_termo_autorizacao.py
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import termo_autorizacao as T

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    # garantia extra (tests/e2e/conftest.py): qualquer submissão de formulário falha o teste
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
    app.invalidar_cache("termo:")
    yield c
    app._client = anterior
    app.invalidar_cache("termo:")
    await c.aclose()


async def test_termo_autorizacao_producao(client):
    res = await T.termo_autorizacao_producao("1", atualizar=True)
    if "erro" in res:
        assert "Nenhuma produção acadêmica" in res["erro"], res["erro"]
        return
    assert res["producao"]["indice"] == 1 and res["pode_assinar"] in {True, False}
    if res["pode_assinar"]:
        assert res["texto_termo"] and res["opcoes"]["disponibilizacao"]
    assert os.environ["SIGAA_SENHA"] not in str(res)


async def test_previa_assinar_termo(client):
    out = await T.assinar_termo_autorizacao("1")  # confirmar=False: só abre o formulário
    if "erro" in out:
        assert "Nenhuma produção acadêmica" in out["erro"] or "não oferece" in out["erro"]
        return
    assert out["assinado"] is False and out["previa"]["texto_termo"]
    assert os.environ["SIGAA_SENHA"] not in str(out)
