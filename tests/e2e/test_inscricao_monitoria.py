"""E2E da inscrição em seleção de monitoria e do aceite/recusa contra o SIGAA REAL: busca de
seleções (formulário de busca, somente leitura) e só as PRÉVIAS (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_inscricao_monitoria.py

A busca envia o formulário "Buscar" da página de oportunidades (``Navegador.enviar``), então
``proibir_envio`` não serve aqui; ``so_busca`` só deixa passar esse POST, e os POSTs de
inscrição/aceite do módulo falham o teste. Asserções só de formato.
"""

import os
from urllib.parse import urlparse

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import inscricao_monitoria as M

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("so_busca"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

BUSCA = "/sigaa/graduacao/agregador_bolsa/busca.jsf"


@pytest.fixture
def so_busca(monkeypatch):
    tentativas: list[str] = []
    original = Navegador.enviar

    async def enviar(self, sub, files=None, **kw):
        busca = urlparse(sub.url).path == BUSCA and sub.data.get("busca:btaoBuscar") == "Buscar"
        if files or not busca:
            tentativas.append(sub.url)
            raise AssertionError(f"e2e de monitoria só pode enviar a busca: {sub.url}")
        return await original(self, sub, files, **kw)

    async def proibido(*a, **k):
        tentativas.append("escrita")
        raise AssertionError("e2e nunca pode inscrever nem responder convocação")

    monkeypatch.setattr(Navegador, "enviar", enviar)
    monkeypatch.setattr(M, "_enviar", proibido)
    yield tentativas
    assert tentativas == []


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
    app.invalidar_cache("monitoria:")
    yield c
    app._client = anterior
    app.invalidar_cache("monitoria:")
    await c.aclose()


async def test_selecoes_abertas(client):
    res = await M.selecoes_monitoria_abertas(atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["selecoes"]) and isinstance(res["mensagens"], list)
    if not res["selecoes"]:
        assert res["mensagens"], "busca vazia sem mensagem do SIGAA"
    for s in res["selecoes"]:
        assert s["projeto"] and isinstance(s["aceita_inscricao"], bool)


async def test_previa_inscricao(client):
    res = await M.selecoes_monitoria_abertas()
    abertas = [s for s in res["selecoes"] if s["aceita_inscricao"]]
    if not abertas:
        out = await M.inscrever_selecao_monitoria("projeto inexistente e2e")
        assert "erro" in out and "Nenhuma seleção" in out["erro"]
        return
    out = await M.inscrever_selecao_monitoria(
        abertas[0]["id_selecao"], email="e2e@exemplo.com", telefone="12345678", qualificacoes="e2e"
    )
    assert out["inscrito"] is False and "NÃO pode ser desfeita" in out["previa"]["compromisso"]


async def test_previa_convocacao(client):
    out = await M.responder_convocacao_monitoria("1", aceitar=False, justificativa="e2e")
    if "erro" in out:  # conta sem projetos de monitoria
        assert "previa" not in out or out.get("respondido") is False
        return
    assert out["respondido"] is False and "NÃO pode ser desfeita" in out["previa"]["compromisso"]
