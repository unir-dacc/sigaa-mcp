"""E2E de AACC contra o SIGAA REAL: lista, tipos e PRÉVIA do registro (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_aacc.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import aacc as A

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@pytest.fixture(autouse=True)
def sem_envio_real(monkeypatch):
    """Garantia extra: qualquer submissão de formulário (ex.: 'Próximo Passo') falha o teste."""

    async def proibido(self, sub, files=None):
        raise AssertionError("e2e de AACC nunca pode submeter formulários")

    monkeypatch.setattr(Navegador, "enviar", proibido)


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
    app.invalidar_cache("aacc:")
    yield c
    app._client = anterior
    app.invalidar_cache("aacc:")
    await c.aclose()


async def test_listar_aacc(client):
    res = await A.listar_aacc()
    assert "erro" not in res, res.get("erro")
    assert res["total_registros"] == len(res["registros"])
    assert res["carga_horaria_total_aprovada"] is None or res["carga_horaria_total_aprovada"] >= 0
    for i, r in enumerate(res["registros"], start=1):
        assert r["indice"] == i
        assert r["data"] is None or DATA_ISO_RE.match(r["data"])
        assert r["categoria"] and r["descricao"] and r["status"]
        assert r["carga_horaria"] is None or r["carga_horaria"] >= 0
    total = sum(v["registros"] for v in res["por_status"].values())
    assert total == res["total_registros"]


async def test_tipos_aacc(client):
    res = await A.tipos_aacc()
    assert "erro" not in res, res.get("erro")
    assert res["tipos"], "nenhum tipo de AACC no formulário"
    assert res["max_observacao"] > 0
    assert any(t["carga_horaria"] and t["carga_horaria"] > 0 for t in res["tipos"])
    for t in res["tipos"]:
        assert t["id"].isdigit() and t["id"] != "0"
        assert t["descricao"] and t["categoria"]


async def test_previa_registro_sem_confirmar(client, tmp_path):
    tipos = (await A.tipos_aacc())["tipos"]
    arq = tmp_path / "previa_teste.txt"
    arq.write_text("arquivo de teste (não enviado)\n")
    out = await A.registrar_aacc(tipos[0]["id"], str(arq), "Teste de prévia")  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["enviado"] is False
    p = out["previa"]
    assert p["tipo"]["id"] == tipos[0]["id"]
    assert p["arquivo"] == "previa_teste.txt" and p["tamanho_bytes"] == arq.stat().st_size
    assert out["problemas"] == []
    assert "confirmar=true" in out["aviso"]


async def test_detalhar_aacc(client):
    lista = await A.listar_aacc()
    if not lista["registros"]:
        pytest.skip("conta sem registros de AACC")
    d = await A.detalhar_aacc("1")
    assert "erro" not in d, d.get("erro")
    assert d["status"] and d["categoria"]
    assert d["carga_horaria"] is None or d["carga_horaria"] >= 0
