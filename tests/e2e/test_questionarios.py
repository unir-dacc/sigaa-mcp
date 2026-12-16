"""E2E de questionários/enquetes contra o SIGAA REAL: só listagem e PRÉVIA do voto.

Nunca abre questionário (iniciar pode consumir tentativa) e nunca envia voto.

uv run --env-file .env pytest -m e2e tests/e2e/test_questionarios.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import questionarios as Q

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}-04:00$")


@pytest.fixture(autouse=True)
def sem_escrita(monkeypatch):
    """Garantia extra: qualquer submissão de formulário falha o teste."""

    async def proibido(self, sub, files=None):
        raise AssertionError("e2e de questionários/enquetes nunca pode submeter formulários")

    monkeypatch.setattr(Navegador, "enviar", proibido)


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
    app.invalidar_cache("questionarios:")
    app.invalidar_cache("enquetes:")
    yield c
    app._client = anterior
    app.invalidar_cache("questionarios:")
    app.invalidar_cache("enquetes:")
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turmas(client):
    ts = parsers.parse_turmas_portal(await client.html_portal())
    if not ts:
        pytest.skip("conta sem turmas no semestre")
    return [t.codigo for t in ts]


def _periodo_ok(item: dict) -> None:
    for campo in ("inicio", "fim"):
        assert item[campo] is None or ISO_RE.match(item[campo])


async def test_listar_questionarios(turmas, monkeypatch):
    async def proibido(self, pagina, link):
        raise AssertionError("listar_questionarios não pode clicar em nenhum questionário")

    monkeypatch.setattr(Navegador, "clicar_link", proibido)
    for codigo in turmas:
        res = await Q.listar_questionarios(codigo)
        assert "erro" not in res, res.get("erro")
        assert isinstance(res["mensagens"], list)
        for q in res["questionarios"]:
            assert q["titulo"]
            _periodo_ok(q)
            assert q["aberto"] in {True, False, None}
            assert q["respondido"] in {True, False, None}
            assert isinstance(q["acoes"], list) and isinstance(q["outros"], dict)


async def test_listar_enquetes_e_previa_de_voto(turmas):
    alvo = None
    for codigo in turmas:
        res = await Q.listar_enquetes(codigo)
        assert "erro" not in res, res.get("erro")
        for e in res["enquetes"]:
            assert e["pergunta"]
            _periodo_ok(e)
            assert isinstance(e["pode_votar"], bool)
            for o in e["resultado"] or []:
                assert o["opcao"]
            if e["pode_votar"] and alvo is None:
                alvo = (codigo, e["pergunta"])
    if alvo is None:
        pytest.skip("nenhuma enquete aberta para votação (prévia não testada)")
    out = await Q.votar_enquete(alvo[0], alvo[1], "1")  # confirmar=False
    assert out["votado"] is False and "confirmar=true" in out["aviso"]
    assert out["previa"]["enquete"] == alvo[1]
