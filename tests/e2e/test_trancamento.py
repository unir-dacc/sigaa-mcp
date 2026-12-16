"""E2E do trancamento contra o SIGAA REAL: consulta e PRÉVIAS (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_trancamento.py

Abrir "Trancar", "Iniciar Solicitação de Trancamento Geral" e as listas de andamento só
consulta (fontes públicas do SIGAA); ``proibir_envio`` garante que nenhum formulário é
enviado. Asserções só de formato/estrutura.
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import trancamento as T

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
    app.invalidar_cache(T.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(T.CACHE)
    await c.aclose()


def _sem_token_se_problemas(out: dict) -> None:
    if out["problemas"]:
        assert out["token_confirmacao"] is None
    else:
        assert out["token_confirmacao"] and "confirmar=true" in out["aviso"]


@pytest.mark.parametrize("suplementar", [False, True])
async def test_turmas_trancaveis(client, suplementar):
    res = await T.turmas_trancaveis(suplementar=suplementar, atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["suplementar"] is suplementar and isinstance(res["aberto"], bool)
    assert isinstance(res["turmas"], list) and isinstance(res["mensagens"], list)
    if not res["aberto"]:
        assert res["mensagens"] and res["turmas"] == []
    for t in res["turmas"]:
        assert set(t) >= {"codigo", "componente", "turma", "trancavel", "data_limite"}
        assert isinstance(t["trancavel"], bool)
        assert t["trancavel"] or t["motivo_bloqueio"] or t["trancamento_solicitado_em"]
    if res["turmas"]:
        assert res["motivos"] and all(m["descricao"] for m in res["motivos"])
        assert res["dias_para_efetivar"] is None or res["dias_para_efetivar"] > 0


async def test_previa_trancar_turmas(client, proibir_envio):
    info = await T.turmas_trancaveis()
    turma = next((t["codigo"] for t in info["turmas"]), "XYZ0000")
    motivo = info["motivos"][1]["descricao"] if len(info["motivos"]) > 1 else "carga horária"
    out = await T.trancar_turmas([turma], motivo)  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False and "IRREVERSÍVEL" in out["previa"]["ATENCAO"]
    _sem_token_se_problemas(out)
    if not info["pode_trancar"]:
        assert out["problemas"]
    assert proibir_envio == []


async def test_previa_trancamento_geral(client, proibir_envio):
    out = await T.trancamento_geral()  # sem os confirmadores
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False and out["token_confirmacao"] is None
    assert "TODAS as disciplinas" in out["ATENCAO"]
    assert any("confirmar_trancamento_geral" in p for p in out["problemas"])
    out2 = await T.trancamento_geral(confirmar_trancamento_geral=True)  # ainda sem confirmar
    assert out2["solicitado"] is False
    _sem_token_se_problemas(out2)
    prev = out2["previa"]
    assert isinstance(prev["condicoes_do_sigaa"], list)
    assert prev["prazo"] is None or set(prev["prazo"]) == {"inicio", "fim"}
    assert proibir_envio == []


@pytest.mark.parametrize("tipo", ["parcial", "suplementar", "geral"])
async def test_previa_cancelar_trancamento(client, proibir_envio, tipo):
    out = await T.cancelar_trancamento(tipo, "XYZ0000" if tipo != "geral" else None)
    assert "erro" not in out, out.get("erro")
    assert out["cancelado"] is False
    _sem_token_se_problemas(out)
    assert proibir_envio == []
