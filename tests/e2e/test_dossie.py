"""E2E do Dossiê Eletrônico do Aluno contra o SIGAA REAL (somente leitura; asserções de
formato). O download vai para uma pasta temporária e é apagado ao fim do teste.

uv run --env-file .env pytest -m e2e tests/e2e/test_dossie.py
"""

import json
import os
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import dossie

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("proibir_envio"),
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


async def test_documentos_e_download(client, tmp_path):
    r = await dossie.listar(client)
    assert r["total"] == len(r["documentos"])
    for d in r["documentos"]:
        assert d["documento"] and isinstance(d["tem_arquivo"], bool)
    assert "key=" not in json.dumps(r)  # a URL com a chave de acesso não é devolvida
    baixaveis = [i for i, d in enumerate(r["documentos"], 1) if d["tem_arquivo"]]
    if not baixaveis:
        pytest.skip("dossiê sem arquivos para baixar")
    res = await dossie.baixar(client, str(baixaveis[0]), str(tmp_path))
    caminho = Path(res["caminho"])
    try:
        assert caminho.parent == tmp_path.resolve()
        assert caminho.stat().st_size == res["tamanho"] > 0
        assert res["mime"] != "text/html"
    finally:
        caminho.unlink(missing_ok=True)
