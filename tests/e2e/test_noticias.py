"""E2E de notícias contra o SIGAA REAL (somente leitura, asserções só de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_noticias.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import noticias as nt

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

CODIGO_RE = re.compile(r"^[A-Z]{2,5}\d{3,6}$")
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
async def turmas(client):
    return parsers.parse_turmas_portal(await client.html_portal())


def _checa_noticia(n: dict) -> None:
    assert set(n) >= {"turma", "titulo", "data", "texto", "anexo"}
    assert CODIGO_RE.match(n["turma"]), n["turma"]
    assert n["titulo"]
    assert n["data"] is None or DATA_RE.match(n["data"]), "data em formato inesperado"
    assert n["texto"] is None or isinstance(n["texto"], str)


async def test_listar_noticias(client, turmas):
    if not turmas:
        pytest.skip("conta sem turmas")
    r = await nt.noticias_turma(client, turmas[0].codigo)
    assert r["turma"] == turmas[0].codigo
    assert isinstance(r["total"], int) and r["total"] >= len(r["noticias"])
    assert len(r["noticias"]) <= nt.LIMITE_POR_TURMA
    if r["noticias"]:
        for n in r["noticias"]:
            _checa_noticia(n)
        assert any(n["texto"] for n in r["noticias"]), "nenhum texto completo obtido"
    else:
        assert r["mensagens"], "sem notícias e sem mensagem explicativa"


async def test_noticias_recentes(client, turmas):
    r = await nt.noticias_todas_turmas(client)
    assert r["turmas"] == [t.codigo for t in turmas]
    assert len(r["noticias"]) <= nt.LIMITE_RECENTES
    for n in r["noticias"]:
        _checa_noticia(n)
    datas = [nt.data_ordenavel(n["data"]) for n in r["noticias"]]
    assert datas == sorted(datas, reverse=True)
    if not r["noticias"]:
        assert r["mensagens"]
