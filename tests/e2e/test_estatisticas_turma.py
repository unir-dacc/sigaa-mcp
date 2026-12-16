"""E2E de Situação dos Discentes e Linha do Tempo no SIGAA REAL (somente leitura, só
formato; nada de dados de terceiros). Turma: ``SIGAA_E2E_TURMA`` (+ ``SIGAA_E2E_PERIODO``) ou
a primeira do semestre.

uv run --env-file .env pytest -m e2e tests/e2e/test_estatisticas_turma.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import estatisticas_turma as et

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA_HORA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}-04:00$")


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


async def test_situacao_discentes(client, turma):
    r = await et.obter_situacao(client, *turma)
    assert r["aproximado"] is True
    if not r["situacoes"]:
        assert r["mensagens"]
        return
    assert [s["situacao"] for s in r["situacoes"]] == [n for n, _ in et.SITUACOES]
    assert all(0 <= s["percentual"] <= 100 for s in r["situacoes"])
    assert abs(sum(s["percentual"] for s in r["situacoes"]) - 100) <= 1.0
    assert set(r) == {"turma", "situacoes", "aproximado", "observacao", "mensagens"}


async def test_linha_do_tempo(client, turma):
    r = await et.obter_linha_do_tempo(client, *turma, limite=20)
    assert r["inicio"] <= r["fim"]
    assert r["total"] >= len(r["eventos"])
    assert sum(r["por_tipo"].values()) == r["total"]
    if not r["eventos"]:
        assert r["mensagens"]
    datas = [e["data"] for e in r["eventos"]]
    assert datas == sorted(datas, reverse=True)
    for e in r["eventos"]:
        assert DATA_HORA_RE.match(e["data"] or ""), "data em formato inesperado"
        assert e["tipo"] and not e["tipo"].endswith(":")
        assert set(e) == {"data", "tipo", "descricao", "detalhes"}
    texto = str(r)
    for proibido in ("verFoto", "login=", "RedirectDocente"):
        assert proibido not in texto
