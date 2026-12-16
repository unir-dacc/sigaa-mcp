"""E2E de participantes e Ver Grupo contra o SIGAA REAL (somente leitura, só formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_participantes.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import participantes as P

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    # nada aqui submete formulário (só cliques de menu)
    pytest.mark.usefixtures("proibir_envio"),
]

#: matrícula/CPF/login numérico, e-mail ou URL com login: nunca podem aparecer no retorno
SENSIVEL_RE = re.compile(r"\d{9,}|@|login=|verFoto")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    anterior = app._client
    app._client = c
    app.invalidar_cache("participantes:")
    app.invalidar_cache("grupo:")
    yield c
    app._client = anterior
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    return turmas[0].codigo


async def test_participantes_turma(turma):
    res = await P.participantes_turma(turma)
    assert "erro" not in res, res.get("erro")
    assert set(res) >= {"turma", "total_docentes", "total_discentes", "docentes", "discentes"}
    assert isinstance(res["total_docentes"], int) and isinstance(res["total_discentes"], int)
    assert len(res["discentes"]) == res["total_discentes"]
    for d in res["docentes"]:
        assert set(d) == {"nome", "departamento", "formacao", "pagina_publica", "tem_foto"}
        assert d["nome"]
    for d in res["discentes"]:
        assert set(d) == {"nome", "curso", "tem_foto"} and d["nome"]
    assert not SENSIVEL_RE.search(json.dumps(res, ensure_ascii=False))


async def test_ver_grupo(turma):
    res = await P.ver_grupo(turma)
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["tem_grupo"], bool)
    if res["tem_grupo"]:
        g = res["grupo"]
        assert g["nome"] and isinstance(g["pode_alterar_nome"], bool)
        assert g["numero_participantes"] is None or g["numero_participantes"] >= 1
        assert all(set(m) == {"nome", "curso", "tem_foto"} for m in g["membros"])
    else:
        assert res["grupo"] is None and res["mensagens"]
    assert not SENSIVEL_RE.search(json.dumps(res, ensure_ascii=False))
