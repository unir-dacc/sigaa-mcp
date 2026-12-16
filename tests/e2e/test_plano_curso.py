"""E2E de plano de curso, programa e avaliações no SIGAA REAL (somente leitura, só formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_plano_curso.py
"""

import os
import re
from datetime import date

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import plano_curso as pc

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA_BR_RE = re.compile(r"^\d{2}/\d{2}/\d{4}")
HORA_RE = re.compile(r"^\d{2}:\d{2}$")
CODIGO_RE = re.compile(r"^[A-Z]{2,5}\d{3,6}$")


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
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    return turmas[0].codigo


def _checa_data(iso, texto):
    assert DATA_BR_RE.match(texto), "data em formato inesperado"
    assert iso is None or date.fromisoformat(iso)


async def test_plano_de_curso(client, turma):
    r = await pc.obter_plano(client, turma)
    assert r["turma"] == turma
    assert isinstance(r["cadastrado"], bool)
    if not r["cadastrado"]:
        assert r["mensagens"], "plano não cadastrado sem mensagem do SIGAA"
        return
    for campo in ("objetivos", "metodologia", "procedimentos_avaliacao", "horario_atendimento"):
        assert r[campo] is None or (isinstance(r[campo], str) and r[campo].strip())
    for aula in r["cronograma"] or []:
        _checa_data(aula["inicio"], aula["periodo_texto"])
        if aula["inicio"] and aula["fim"]:
            assert aula["inicio"] <= aula["fim"]
        assert isinstance(aula["conteudo"], str)
    for av in r["avaliacoes"] or []:
        _checa_data(av["data"], av["data_texto"])
        assert av["descricao"]
    for chave in ("referencias_basicas", "referencias_complementares"):
        for ref in r[chave] or []:
            assert ref["descricao"]
            assert isinstance(ref["na_biblioteca"], bool)
    assert "--" not in str(r)


async def test_programa_componente(client, turma):
    r = await pc.obter_programa(client, turma)
    if "aviso" in r:
        pytest.skip(r["aviso"])
    assert CODIGO_RE.match(r["codigo"] or ""), "código do componente em formato inesperado"
    assert r["componente"]
    assert r["carga_horaria"] is None or re.search(r"\d", r["carga_horaria"])
    for campo in ("ementa", "objetivos", "conteudo", "ano_periodo"):
        assert r[campo] is None or isinstance(r[campo], str)
    assert r["ano_periodo"] is None or re.match(r"^\d{4}\.\d$", r["ano_periodo"])
    for ref in r["referencias_basicas"] or []:
        assert ref["descricao"]


async def test_avaliacoes_turma(client, turma):
    r = await pc.obter_avaliacoes(client, turma)
    assert r["turma"] == turma
    if not r["avaliacoes"]:
        assert r["mensagens"]
    for av in r["avaliacoes"]:
        _checa_data(av["data"], av["data_texto"])
        assert av["data"] is not None
        assert av["hora"] is None or HORA_RE.match(av["hora"])
        assert av["descricao"]
