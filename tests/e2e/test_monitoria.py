"""E2E de monitoria contra o SIGAA REAL (somente leitura; asserções de formato).

Só a busca de projetos envia um formulário (o de busca); os demais testes usam
``proibir_envio``. O download só roda se houver certificado disponível.

uv run --env-file .env pytest -m e2e tests/e2e/test_monitoria.py
"""

import json
import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import monitoria as mo

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]
_MATRICULA = re.compile(r"\b\d{9,}\b")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    yield c
    await c.aclose()


def _sem_matricula(r: dict) -> None:
    assert not _MATRICULA.search(json.dumps(r, ensure_ascii=False))


async def test_projetos_monitoria(client):
    r = await mo.buscar_projetos(client)
    assert r["total"] == len(r["projetos"]) or r["truncado"]
    # vazio = lista vazia + mensagem do SIGAA explicando
    assert r["projetos"] or r["mensagens"]
    for p in r["projetos"]:
        assert p["campos"] and p["titulo"]


@pytest.mark.usefixtures("proibir_envio")
async def test_meus_projetos_monitoria(client):
    r = await mo.buscar_meus_projetos(client)
    assert r["total"] == len(r["projetos"])
    assert r["projetos"] or r["mensagens"]
    for p in r["projetos"]:
        assert p["projeto"]
        assert p["tipo"] in {None, "bolsista", "voluntário"}
    _sem_matricula(r)


@pytest.mark.usefixtures("proibir_envio")
async def test_relatorios_monitoria(client):
    r = await mo.buscar_relatorios(client)
    assert r["projetos"] or r["mensagens"]
    for p in r["projetos"]:
        assert isinstance(p["relatorios"], list)


@pytest.mark.usefixtures("proibir_envio")
async def test_resultado_selecao_monitoria(client):
    r = await mo.buscar_resultado_selecao(client)
    assert r["selecoes"] or r["mensagens"]
    for s in r["selecoes"]:
        assert s["campos"]


@pytest.mark.usefixtures("proibir_envio")
async def test_certificados_e_download(client, tmp_path: Path):
    r = await mo.buscar_certificados(client)
    assert set(r["mensagens"]) == {"projeto", "sid"}
    assert r["documentos"] or any(r["mensagens"].values())
    for i, d in enumerate(r["documentos"], start=1):
        assert d["item"] == i and d["documento"] in {"declaracao", "certificado"}
    _sem_matricula(r)
    if not r["documentos"]:
        pytest.skip("conta sem declarações/certificados de monitoria para baixar")
    b = await mo.baixar_certificado(client, 1, str(tmp_path))
    caminho = Path(b.caminho)
    assert caminho.parent == tmp_path and b.tamanho == caminho.stat().st_size > 200
    assert b.mime in {"application/pdf", "text/html"}
