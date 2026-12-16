"""E2E da reposição de avaliação contra o SIGAA REAL: lista e PRÉVIA (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_reposicao_avaliacao.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import reposicao_avaliacao as R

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

DATA_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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
    app.invalidar_cache("reposicao:")
    yield c
    app._client = anterior
    app.invalidar_cache("reposicao:")
    await c.aclose()


async def test_avaliacoes_para_reposicao(client):
    res = await R.avaliacoes_para_reposicao(atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["avaliacoes"])
    assert set(res["campos_exigidos"]) == {"justificativa", "anexo"}
    assert isinstance(res["mensagens"], list)
    if not res["avaliacoes"]:
        assert res["mensagens"], "lista vazia sem mensagem do SIGAA"
    for a in res["avaliacoes"]:
        assert a["avaliacao"] and (a["codigo"] or a["disciplina"])
        assert a["data"] is None or DATA_ISO_RE.match(a["data"])


async def test_previa_solicitar_reposicao(client, tmp_path):
    lista = await R.avaliacoes_para_reposicao()
    arq = tmp_path / "comprovante_previa.pdf"
    arq.write_bytes(b"%PDF-1.4 comprovante de teste (previa)")
    if not lista.get("avaliacoes"):
        out = await R.solicitar_reposicao_avaliacao("X", "1", "Teste de prévia", str(arq))
        assert "Nenhuma avaliação disponível" in out["erro"]
        return
    a = lista["avaliacoes"][0]
    out = await R.solicitar_reposicao_avaliacao(
        a["codigo"] or a["disciplina"],
        str(a["indice"]),
        "Teste automatizado de prévia (não enviado)",
        str(arq),
    )  # confirmar=False: só abre o formulário (o SIGAA não grava nada ao abrir)
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False
    p = out["previa"]
    assert p["avaliacao"] == a["avaliacao"] and p["arquivo"] == "comprovante_previa.pdf"
    assert p["tamanho_maximo_anexo_mb"] > 0
    assert set(p["dados_no_formulario"]) >= {"Avaliação"}
    assert out["problemas"] == [] and out["token_confirmacao"]
