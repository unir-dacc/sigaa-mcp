"""E2E de nome do grupo e Gerenciar Perfil contra o SIGAA REAL: só leitura e PRÉVIA.

Nunca chama confirmar=True; ``proibir_envio`` garante que nenhum formulário é submetido.

uv run --env-file .env pytest -m e2e tests/e2e/test_grupo_perfil_turma.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import grupo_perfil_turma as G

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio"),
]

SENSIVEL_RE = re.compile(r"\d{9,}|@|login=")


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
    app.invalidar_cache("perfil_turma:")
    yield c
    app._client = anterior
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas no semestre")
    return turmas[0].codigo


async def test_alterar_nome_grupo_so_previa(turma, proibir_envio):
    res = await G.alterar_nome_grupo(turma, "Nome de teste (prévia)")
    assert "erro" not in res, res.get("erro")
    assert res["alterado"] is False and "NADA foi alterado" in res["aviso"]
    p = res["previa"]
    assert set(p) >= {"turma", "nome_atual", "novo_nome", "membros", "pode_alterar_nome"}
    assert isinstance(p["pode_alterar_nome"], bool) and isinstance(res["problemas"], list)
    if p["nome_atual"] is None:
        assert any("nenhum grupo" in x for x in res["problemas"])
    elif not p["pode_alterar_nome"]:
        assert any("não permitiu" in x for x in res["problemas"])
    assert (res["token_confirmacao"] is None) == bool(res["problemas"])
    sem_token = {k: v for k, v in res.items() if k != "token_confirmacao"}
    assert not SENSIVEL_RE.search(json.dumps(sem_token, ensure_ascii=False))
    assert proibir_envio == []


async def test_perfil_turma(turma):
    res = await G.perfil_turma(turma)
    assert "erro" not in res, res.get("erro")
    if res["disponivel"]:
        assert isinstance(res["ja_cadastrado"], bool)
        assert res["perfil"] is None or isinstance(res["perfil"], str)
        assert [c["campo"] for c in res["campos_editaveis"]] == ["perfil"]
    assert not SENSIVEL_RE.search(json.dumps(res, ensure_ascii=False))


async def test_atualizar_perfil_so_previa(turma, proibir_envio):
    res = await G.atualizar_perfil_turma(turma, "Texto de teste da prévia (não enviado).")
    assert "erro" not in res, res.get("erro")
    assert res["atualizado"] is False and "NADA foi alterado" in res["aviso"]
    assert res["previa"]["perfil_novo"] == "Texto de teste da prévia (não enviado)."
    assert set(res["previa"]) >= {"ja_cadastrado", "perfil_atual", "substitui_perfil_atual"}
    assert (res["token_confirmacao"] is None) == bool(res["problemas"])
    assert proibir_envio == []
