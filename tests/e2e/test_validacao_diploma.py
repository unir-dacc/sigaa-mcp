"""E2E da validação de documentos do diploma contra o SIGAA REAL: consulta e PRÉVIA (nunca
confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_validacao_diploma.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import validacao_diploma as V

from ..escrita import sem_token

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

CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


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
    app.invalidar_cache("validacao_diploma:")
    yield c
    app._client = anterior
    app.invalidar_cache("validacao_diploma:")
    await c.aclose()


async def test_documentos_validacao_diploma(client):
    res = await V.documentos_validacao_diploma(atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["documentos_obrigatorios"], list)
    assert res["pode_solicitar"] in {True, False}
    for s in res["solicitacoes"]:
        assert s["situacao"]
    assert not CPF_RE.search(str(res))


async def test_previa_solicitar_validacao(client, tmp_path):
    res = await V.documentos_validacao_diploma()
    campos = res.get("campos_formulario") or [{"tipo": t} for t in res["documentos_obrigatorios"]]
    documentos = {}
    for i, _ in enumerate(campos, start=1):
        arq = tmp_path / f"documento_{i}.pdf"
        arq.write_bytes(b"%PDF-1.4 documento de teste (previa)")
        documentos[str(i)] = str(arq)
    if not documentos:
        pytest.skip("o SIGAA não listou documentos exigidos para esta conta")
    out = await V.solicitar_validacao_documentos(documentos)  # confirmar=False
    if res["solicitacao_pendente"]:
        assert "aguardando análise" in out["erro"]
        return
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False
    assert len(out["previa"]["documentos"]) == len(documentos)
    assert out["problemas"] == [] and out["token_confirmacao"]
    assert not CPF_RE.search(str(sem_token(out)))
