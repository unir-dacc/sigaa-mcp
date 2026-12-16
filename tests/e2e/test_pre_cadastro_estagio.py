"""E2E do pré-cadastro de estágio contra o SIGAA REAL: seletor de convênios (e a busca por
concedente, somente leitura) e só a PRÉVIA (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_pre_cadastro_estagio.py

``so_busca`` só deixa passar o POST "Buscar" do seletor de convênios; os POSTs do fluxo de
escrita do módulo ("Adicionar Supervisor", "Continuar >>", "Confirmar") falham o teste.
Selecionar um convênio só abre o formulário (``selecionarConvenio``). Asserções só de formato.
"""

import os
from urllib.parse import urlparse

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import pre_cadastro_estagio as P

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.usefixtures("so_busca"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

SELETOR = "/sigaa/estagio/convenio_estagio/lista.jsf"


@pytest.fixture
def so_busca(monkeypatch):
    tentativas: list[str] = []
    original = Navegador.enviar

    async def enviar(self, sub, files=None, **kw):
        busca = urlparse(sub.url).path == SELETOR and sub.data.get("form:btBuscar") == "Buscar"
        if files or not busca:
            tentativas.append(sub.url)
            raise AssertionError(f"e2e do pré-cadastro só pode buscar convênios: {sub.url}")
        return await original(self, sub, files, **kw)

    async def proibido(*a, **k):
        tentativas.append("escrita")
        raise AssertionError("e2e nunca pode enviar o pré-cadastro")

    monkeypatch.setattr(Navegador, "enviar", enviar)
    monkeypatch.setattr(P, "_enviar", proibido)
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
    app.invalidar_cache(P.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(P.CACHE)
    await c.aclose()


def _formato(res: dict) -> None:
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["convenios"]) and isinstance(res["mensagens"], list)
    if not res["convenios"]:
        assert res["mensagens"], "lista vazia sem mensagem do SIGAA"
    for c in res["convenios"]:
        assert c["concedente"] and isinstance(c["numero"], int)


async def test_convenios(client):
    _formato(await P.formulario_pre_cadastro_estagio(atualizar=True))


async def test_busca_por_concedente(client):
    _formato(await P.formulario_pre_cadastro_estagio(concedente="universidade", atualizar=True))


async def test_previa(client):
    res = await P.formulario_pre_cadastro_estagio()
    if not res["convenios"]:
        out = await P.pre_cadastrar_estagio("1", {"Carga Horária Semanal": "20"})
        assert "Nenhum convênio" in out["erro"]
        return
    out = await P.pre_cadastrar_estagio("1", {})
    assert out["cadastrado"] is False and out["problemas"]  # obrigatórios vazios: sem token
    assert out["token_confirmacao"] is None
