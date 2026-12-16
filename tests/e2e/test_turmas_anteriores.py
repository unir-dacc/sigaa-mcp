"""E2E de turmas_anteriores contra o SIGAA REAL (somente leitura, asserções de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_turmas_anteriores.py
"""

import os
import re
from collections import Counter

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import turmas_anteriores as ta

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

CODIGO_RE = re.compile(r"^[A-Z]{2,5}\d{3,6}$")
PERIODO_RE = re.compile(r"^\d{4}\.\d$")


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
    return ta.parse_turmas_anteriores(await ta.html_turmas_anteriores(client))


async def test_listar_turmas_anteriores(turmas):
    if not turmas:
        pytest.skip("conta sem turmas")
    for t in turmas:
        assert PERIODO_RE.match(t.periodo), t.periodo
        assert CODIGO_RE.match(t.codigo), t.codigo
        assert t.nome
        assert t.turma is None or re.match(r"^T\w+$", t.turma), t.turma
        assert t.carga_horaria is None or re.match(r"^\d+h$", t.carga_horaria)
    # períodos em ordem decrescente, como na página
    periodos = list(dict.fromkeys(t.periodo for t in turmas))
    assert periodos == sorted(periodos, reverse=True)


async def test_turma_virtual_anterior(client, turmas):
    atual = max(t.periodo for t in turmas) if turmas else None
    antigas = [t for t in turmas if t.periodo != atual]
    if not antigas:
        pytest.skip("conta sem turmas de semestres anteriores")
    # prefere uma disciplina repetida em mais de um período (exercita a desambiguação)
    repetidas = Counter(t.codigo for t in turmas)
    alvo = next((t for t in antigas if repetidas[t.codigo] > 1), antigas[0])
    escolhida, html = await ta.html_turma_virtual_anterior(client, alvo.codigo, alvo.periodo)
    assert (escolhida.codigo, escolhida.periodo) == (alvo.codigo, alvo.periodo)
    cab = ta.cabecalho_turma_virtual(html)
    assert cab["codigo"] == alvo.codigo
    assert cab["periodo"] == alvo.periodo
    tv = parsers.parse_turma_virtual(html)
    assert tv.topicos or tv.blocos, "turma virtual antiga sem tópicos nem blocos"
