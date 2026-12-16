"""E2E de tarefas contra o SIGAA REAL: só listagem e PRÉVIA do envio (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_tarefas.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import tarefas as T

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA_HORA_RE = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")


@pytest.fixture(autouse=True)
def sem_envio_real(monkeypatch):
    """Garantia extra: qualquer submissão de formulário falha o teste."""

    async def proibido(self, sub, files=None):
        raise AssertionError("e2e de tarefas nunca pode submeter formulários")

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
    app.invalidar_cache("tarefas:")
    yield c
    app._client = anterior
    app.invalidar_cache("tarefas:")
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma_com_tarefas(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas")
    for t in turmas:
        res = await T.listar_tarefas(t.codigo)
        assert "erro" not in res, res.get("erro")
        if res["tarefas"]:
            return t.codigo, res
    pytest.skip("nenhuma turma com tarefas")


async def test_listar_tarefas(turma_com_tarefas):
    _, res = turma_com_tarefas
    assert isinstance(res["mensagens"], list)
    for t in res["tarefas"]:
        assert t["titulo"]
        assert t["tipo"] in {"individual", "grupo"}
        for campo in ("inicio", "fim"):
            assert t[campo] is None or DATA_HORA_RE.match(t[campo])
        assert t["aberta"] in {True, False, None}
        assert isinstance(t["enviada"], bool) and isinstance(t["corrigida"], bool)
        for a in t["anexos"]:
            assert a["url"].startswith("/sigaa/")


async def test_previa_envio_sem_confirmar(turma_com_tarefas, tmp_path):
    codigo, res = turma_com_tarefas
    alvo = next((t for t in res["tarefas"] if t["aberta"]), res["tarefas"][0])
    arq = tmp_path / "previa_teste.txt"
    arq.write_text("arquivo de teste (não enviado)\n")
    out = await T.enviar_tarefa(codigo, alvo["titulo"], str(arq))  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["enviado"] is False
    p = out["previa"]
    assert p["tarefa"] == alvo["titulo"]
    assert p["arquivo"] == "previa_teste.txt" and p["tamanho_bytes"] == arq.stat().st_size
    assert p["ja_enviada"] == alvo["enviada"]
    if p["aberta"]:
        assert p["tamanho_maximo"], "limite de tamanho não encontrado no formulário real"
        assert out["problemas"] == []
    else:
        assert out["problemas"] and p["mensagens_sigaa"]
    assert "confirmar=true" in out["aviso"]
