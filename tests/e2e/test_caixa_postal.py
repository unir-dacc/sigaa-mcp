"""E2E da Caixa Postal contra o SIGAA REAL (asserções só de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_caixa_postal.py

Só abre mensagem que JÁ está lida (abrir marca como lida); sem nenhuma, o teste é pulado.
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import caixa_postal as cp

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")
DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}( \d{2}:\d{2})?$")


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
async def entrada(client):
    return await cp.listar(client)


def _checa_item(m: dict, pessoa: str) -> None:
    assert set(m) >= {"id", "assunto", "assunto_completo", "lida", "anexo", "data"}
    assert m["id"].isdigit()
    assert isinstance(m["lida"], bool) and isinstance(m["anexo"], bool)
    assert m["data"] is None or ISO_RE.match(m["data"]), "data em formato inesperado"
    assert m["data_original"] is None or DATA_RE.match(m["data_original"])
    # o login numérico de quem enviou/recebeu não é devolvido
    assert m[pessoa] is None or not re.match(r"^\d{5,}\s*[-/]", m[pessoa])


async def test_listar_entrada(entrada):
    r = entrada
    assert r["pasta"] == "entrada"
    assert isinstance(r["total"], int) and r["total"] >= r["exibidas"]
    assert r["exibidas"] == len(r["mensagens"]) <= cp.LIMITE_MENSAGENS
    for m in r["mensagens"]:
        _checa_item(m, "remetente")
    if not r["mensagens"]:
        assert r["avisos"]
    assert len({m["id"] for m in r["mensagens"]}) == len(r["mensagens"])


async def test_listar_nao_lidas(client, entrada):
    r = await cp.listar(client, nao_lidas=True)
    assert all(m["lida"] is False for m in r["mensagens"])
    esperadas = [m["id"] for m in entrada["mensagens"] if not m["lida"]]
    if entrada["exibidas"] == entrada["total"]:
        assert [m["id"] for m in r["mensagens"]] == esperadas


async def test_listar_saida_com_paginacao(client):
    r = await cp.listar(client, pasta="saida")
    assert r["pasta"] == "saida"
    for m in r["mensagens"]:
        _checa_item(m, "destinatario")
    # mais de uma página (20 por página): a paginação precisa ter trazido as seguintes
    if r["total"] > 20:
        assert r["exibidas"] == min(r["total"], cp.LIMITE_MENSAGENS, 20 * cp.LIMITE_PAGINAS)
    assert len({m["id"] for m in r["mensagens"]}) == len(r["mensagens"])


async def test_ler_mensagem_ja_lida(client, entrada):
    lidas = [m for m in entrada["mensagens"] if m["lida"]]
    if not lidas:
        pytest.skip("nenhuma mensagem já lida (não abrimos mensagens não lidas)")
    r = await cp.ler(client, lidas[0]["id"])
    assert r["id"] == lidas[0]["id"]
    assert r["estava_nao_lida"] is False
    assert r["assunto"]
    assert isinstance(r["texto"], str) and r["texto"]
    assert r["data"] is None or ISO_RE.match(r["data"])
    assert r["remetente"] is None or not re.match(r"^\d+\s*-", r["remetente"])
    assert isinstance(r["anexos"], list)
