"""E2E de "Avisar Ausência do Professor" contra o SIGAA REAL: consulta do formulário e PRÉVIA
do aviso (nunca confirmar=True). Escolher a disciplina só recarrega o formulário (leitura).

uv run --env-file .env pytest -m e2e tests/e2e/test_ausencia_professor.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import ausencia_professor as A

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

DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")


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
    app.invalidar_cache("ausencia:")
    yield c
    app._client = anterior
    app.invalidar_cache("ausencia:")
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turmas(client):
    res = await A.turmas_ausencia()
    assert "erro" not in res, res.get("erro")
    return res


async def test_turmas_ausencia(turmas):
    assert turmas["disponivel"] in {True, False}
    assert isinstance(turmas["mensagens"], list)
    if not turmas["disponivel"]:
        assert turmas["mensagens"]
        return
    for t in turmas["turmas"]:
        assert t["nome"]
        assert t["codigo"] is None or re.match(r"^[A-Z]{2,}\d+", t["codigo"])
    assert {c["campo"] for c in turmas["campos"]} >= {"disciplina", "docente"}
    assert turmas["destino"]


async def test_turma_docentes_e_datas(turmas):
    if not turmas.get("turmas"):
        pytest.skip("formulário sem turmas para esta conta")
    alvo = turmas["turmas"][0]
    res = await A.turmas_ausencia(alvo["codigo"] or alvo["nome"])
    assert "erro" not in res, res.get("erro")
    t = res["turma"]
    assert t["nome"] == alvo["nome"]
    assert all(isinstance(d, str) and d for d in t["docentes"])
    for d in t["datas"]:
        assert DATA_RE.match(d["data"]) and d["data_iso"] and d["dia"]
    assert len({d["data"] for d in t["datas"]}) == len(t["datas"])


async def test_previa_aviso_sem_confirmar(turmas, proibir_envio):
    if not turmas.get("turmas"):
        pytest.skip("formulário sem turmas para esta conta")
    alvo = turmas["turmas"][0]
    det = (await A.turmas_ausencia(alvo["codigo"] or alvo["nome"]))["turma"]
    if not det["datas"] or not det["docentes"]:
        pytest.skip("turma sem datas/docentes no formulário")
    data = det["datas"][-1]["data"]
    docente = det["docentes"][0] if len(det["docentes"]) > 1 else None
    out = await A.avisar_ausencia_professor(
        alvo["codigo"] or alvo["nome"], data, "teste de prévia (não enviado)", docente=docente
    )  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["enviado"] is False and out["problemas"] == []
    p = out["previa"]
    assert p["turma"] == alvo["nome"] and p["data"] == data
    assert p["docente"] in det["docentes"]
    assert p["pode_ser_desfeito"] is False and p["destino"]
    assert "confirmar=true" in out["aviso"] and out["token_confirmacao"]
    assert proibir_envio == []
