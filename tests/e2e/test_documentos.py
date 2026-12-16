"""E2E da feature documentos contra o SIGAA REAL (somente leitura; asserções de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_documentos.py
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import documentos as doc

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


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


async def test_indices_academicos(client):
    r = doc.parse_indices(await doc.html_indices(client))
    assert r.indices, "nenhum índice encontrado"
    siglas = {i.sigla for i in r.indices}
    assert {"MC", "IRA"} <= siglas, siglas
    for i in r.indices:
        assert re.fullmatch(r"[A-Z]{2,6}", i.sigla), i.sigla
        assert i.nome
        assert i.valor is None or isinstance(i.valor, float)
    assert any(i.valor is not None for i in r.indices)
    assert r.periodo is None or re.fullmatch(r"\d{4}\.\d", r.periodo)


async def test_baixar_historico(client, tmp_path: Path):
    r = await doc.baixar_documento(client, "historico", "o histórico", str(tmp_path))
    caminho = Path(r.caminho)
    assert caminho.parent == tmp_path
    assert r.mime == "application/pdf"
    assert r.tamanho == caminho.stat().st_size > 1000
    assert caminho.read_bytes()[:4] == b"%PDF"
    # código de verificação lido do texto do PDF (só o formato)
    assert r.autenticacao is not None
    assert re.fullmatch(r"[0-9A-Za-z]{6,20}", r.autenticacao.codigo_verificacao or "")
    assert (r.autenticacao.url_verificacao or "").startswith("https://")
