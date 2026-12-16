"""E2E das solicitações de turma contra o SIGAA REAL: consulta e PRÉVIAS (nunca
confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_solicitar_turmas.py

Abrir "Solicitar Turma Específica/de Férias", "Solicitar Matrícula" (pós) e escolher um
programa só consulta (fontes públicas do SIGAA); ``proibir_envio`` garante que nenhum
formulário é enviado (por isso a busca de componente, que envia o formulário de busca, não é
exercitada aqui). Asserções só de formato/estrutura.
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import solicitar_turmas as S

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
    app.invalidar_cache(S.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(S.CACHE)
    await c.aclose()


def _sem_token_se_problemas(out: dict) -> None:
    if out["problemas"]:
        assert out["token_confirmacao"] is None
    else:
        assert out["token_confirmacao"] and "confirmar=true" in out["aviso"]


@pytest.mark.parametrize("tipo", ["especifica", "ferias"])
async def test_formulario_individual(client, tipo):
    res = await S.formulario_solicitacao_turma(tipo, atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["tipo"] == tipo and isinstance(res["disponivel"], bool)
    if res["disponivel"]:
        assert res["campos"] and isinstance(res["regras"], list)
    else:
        assert res["mensagens"]  # o SIGAA explica (fora do período etc.)


async def test_formulario_pos_e_turmas(client):
    res = await S.formulario_solicitacao_turma("pos_graduacao", atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["programas"], list)
    if not res["programas"]:
        assert res["disponivel"] is False
        return
    res2 = await S.formulario_solicitacao_turma(
        "pos_graduacao", programa=res["programas"][0], atualizar=True
    )
    assert "erro" not in res2, res2.get("erro")
    assert res2["programa"] == res["programas"][0]
    for t in res2["turmas"]:
        assert set(t) >= {"codigo", "componente", "turma", "horario", "selecionavel"}
        assert t["codigo"] and isinstance(t["selecionavel"], bool)


@pytest.mark.parametrize("tipo", ["especifica", "ferias"])
async def test_previa_solicitar_individual(client, proibir_envio, tipo):
    out = await S.solicitar_turma(tipo, "XYZ0000")  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False and "OFICIAL" in out["previa"]["aviso"]
    _sem_token_se_problemas(out)
    assert proibir_envio == []


async def test_previa_solicitar_pos(client, proibir_envio):
    form = await S.formulario_solicitacao_turma("pos_graduacao")
    if not form["programas"]:
        pytest.skip("nenhum programa de pós-graduação com matrícula aberta")
    programa = form["programas"][0]
    det = await S.formulario_solicitacao_turma("pos_graduacao", programa=programa)
    turma = next((t for t in det.get("turmas", []) if t["selecionavel"]), None)
    if turma is None:
        pytest.skip("nenhuma turma selecionável no primeiro programa")
    out = await S.solicitar_turma(
        "pos_graduacao", turma["codigo"], programa=programa, turma=turma["turma"]
    )
    assert "erro" not in out, out.get("erro")
    assert out["solicitado"] is False and "aprovação" in out["previa"]["aviso"]
    if not out["problemas"]:
        assert out["previa"]["turma"]["codigo"] == turma["codigo"]
    _sem_token_se_problemas(out)
    assert proibir_envio == []


async def test_previa_cancelar_solicitacao(client, proibir_envio):
    out = await S.cancelar_solicitacao_turma("especifica", "XYZ0000")
    assert "erro" not in out, out.get("erro")
    assert out["cancelado"] is False and out["token_confirmacao"] is None
    assert proibir_envio == []
