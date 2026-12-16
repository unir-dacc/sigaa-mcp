"""E2E de Conteúdo/Página web, Referências e Vídeos no SIGAA REAL (somente leitura, só
formato). Turma: ``SIGAA_E2E_TURMA`` (+ ``SIGAA_E2E_PERIODO``) ou a primeira do semestre.

uv run --env-file .env pytest -m e2e tests/e2e/test_materiais_extras.py
"""

import os
import re
from datetime import date

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import materiais_extras as me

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


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma(client):
    if alvo := os.environ.get("SIGAA_E2E_TURMA"):
        return alvo, os.environ.get("SIGAA_E2E_PERIODO") or None
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    return turmas[0].codigo, None


def _sem_lixo(r: dict) -> None:
    assert "--" not in str(r)
    assert "ViewState" not in str(r) and "jsessionid" not in str(r).casefold()


def _url_ok(url):
    assert url is None or re.match(r"^https?://\S+$", url), "URL em formato inesperado"


async def test_conteudos(client, turma):
    r = await me.obter_conteudos(client, *turma)
    assert r["total"] == len(r["conteudos"])
    if not r["conteudos"]:
        assert r["mensagens"], "lista vazia sem mensagem do SIGAA"
    for c in r["conteudos"]:
        assert c["titulo"]
        assert c["data"] is None or date.fromisoformat(c["data"])
        assert c["texto"] is None or isinstance(c["texto"], str)
    _sem_lixo(r)


async def test_referencias(client, turma):
    r = await me.obter_referencias(client, *turma)
    assert r["total"] == len(r["referencias"])
    if not r["referencias"]:
        assert r["mensagens"]
    for ref in r["referencias"]:
        assert ref["titulo"]
        assert ref["tipo"]
        _url_ok(ref["url"])
        if ref["exemplares"] is not None:
            assert 0 <= ref["exemplares_disponiveis"] <= ref["exemplares"]
    _sem_lixo(r)


async def test_videos(client, turma):
    r = await me.obter_videos(client, *turma)
    assert r["total"] == len(r["videos"])
    if not r["videos"]:
        assert r["mensagens"]
    for v in r["videos"]:
        assert v["titulo"]
        _url_ok(v["url"])
        assert v["origem"] in {None, "externo", "sigaa"}
