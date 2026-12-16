"""E2E de materiais contra o SIGAA REAL: listar e baixar UM arquivo para ``tmp_path``.

Somente leitura no SIGAA; asserções só de formato. Para escolher a turma use
``SIGAA_E2E_TURMA`` (padrão: a primeira turma do semestre que tiver arquivos).
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import materiais as mt

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}( - \d{2}/\d{2}/\d{4})?$")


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


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def com_arquivos(client):
    """(turma, Materiais) da primeira turma com arquivos, ou da turma em SIGAA_E2E_TURMA."""
    if alvo := os.environ.get("SIGAA_E2E_TURMA"):
        codigos = [alvo]
    else:
        codigos = [t.codigo for t in parsers.parse_turmas_portal(await client.html_portal())]
    ultimo = None
    for codigo in codigos:
        res = await mt.coletar_materiais(client, codigo)
        ultimo = (codigo, res)
        if any(m.tipo == mt.ARQUIVO for m in res.materiais):
            return ultimo
    if ultimo is None:
        pytest.skip("conta sem turmas")
    return ultimo


async def test_listar_materiais(com_arquivos):
    _, res = com_arquivos
    assert res.turma
    for m in res.materiais:
        assert m.nome
        assert m.tipo in {mt.ARQUIVO, mt.LINK, mt.VIDEO}
        assert m.origem in {"topico", "arquivos"}
        assert m.data is None or DATA_RE.match(m.data), m.data
        if m.tipo != mt.ARQUIVO and m.origem == "topico" and m.url:
            assert m.url.startswith(("http://", "https://"))
    if not res.materiais:
        assert res.mensagens is not None


async def test_baixar_um_arquivo(client, com_arquivos, tmp_path):
    codigo, res = com_arquivos
    arquivo = next((m for m in res.materiais if m.tipo == mt.ARQUIVO), None)
    if arquivo is None:
        pytest.skip("nenhuma turma com arquivos")
    out = await mt.baixar_arquivo(client, codigo, arquivo.nome, str(tmp_path))
    caminho = out["caminho"]
    assert os.path.dirname(caminho) == str(tmp_path.resolve())
    assert os.path.getsize(caminho) == out["tamanho"] > 0
    assert out["mime"] and "text/html" not in out["mime"]
    if out["mime"] == "application/pdf":
        assert (tmp_path / os.path.basename(caminho)).read_bytes()[:5] == b"%PDF-"
