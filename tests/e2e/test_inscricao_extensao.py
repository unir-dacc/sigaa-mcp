"""E2E da inscrição em ações de extensão contra o SIGAA REAL: a lista pública (GET) e só a
PRÉVIA da inscrição (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_inscricao_extensao.py

Nenhum formulário é enviado (``proibir_envio``) e, como garantia extra, o clique no ícone
"Inscrever-se" e o POST "Confirmar Inscrição" do módulo falham o teste. Asserções só de
formato. Na UNIR (16/12/2026) o item de menu leva ao login gov.br da Área de Inscritos: a
prévia mostra o motivo e não devolve token.
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import inscricao_extensao as E

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("proibir_envio", "sem_inscricao_real"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@pytest.fixture
def sem_inscricao_real(monkeypatch):
    async def proibido(*a, **k):
        raise AssertionError("e2e nunca pode abrir/enviar a inscrição em extensão")

    monkeypatch.setattr(E, "_clicar_inscrever", proibido)
    monkeypatch.setattr(E, "_enviar_inscricao", proibido)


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
    app.invalidar_cache(E.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(E.CACHE)
    await c.aclose()


async def test_acoes_com_inscricao_aberta(client):
    res = await E.acoes_com_inscricao_aberta(atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["acoes"]) and isinstance(res["mensagens"], list)
    if not res["acoes"]:
        assert res["mensagens"]
    for a in res["acoes"]:
        assert a["titulo"] and isinstance(a["numero"], int)
        assert a["inscricoes_ate"] is None or ISO_RE.match(a["inscricoes_ate"])
        for k in ("vagas_total", "vagas_restantes"):
            assert a[k] is None or isinstance(a[k], int)


async def test_previa_inscricao(client):
    res = await E.acoes_com_inscricao_aberta()
    if not res["acoes"]:
        out = await E.inscrever_acao_extensao("acao inexistente e2e")
        assert "erro" in out
        return
    out = await E.inscrever_acao_extensao(res["acoes"][0]["id"] or "1")  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["inscrito"] is False and "NÃO pode ser desfeita" in out["previa"]["compromisso"]
    if any("gov.br" in p for p in out["problemas"]):
        assert out["token_confirmacao"] is None
    else:  # lista interna (participante já autenticado): prévia completa
        assert "questionario" in out["previa"]
