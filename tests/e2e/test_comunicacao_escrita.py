"""E2E das escritas de comunicação (coordenação e Ouvidoria) contra o SIGAA REAL: só
consultas e PRÉVIAS (nunca confirmar=True). Abrir os formulários não grava nada; qualquer
``Navegador.enviar`` falha o teste (``proibir_envio``).

uv run --env-file .env pytest -m e2e tests/e2e/test_comunicacao_escrita.py
"""

import os

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import comunicacao_escrita as C

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    # garantia extra (tests/e2e/conftest.py): qualquer submissão de formulário falha o teste
    pytest.mark.usefixtures("proibir_envio"),
]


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
    app.invalidar_cache()
    yield c
    app._client = anterior
    app.invalidar_cache()
    await c.aclose()


async def test_previa_pergunta_coordenacao(client, proibir_envio):
    texto = "Teste de prévia do sigaa-mcp (não enviado).\nSegunda linha."
    out = await C.enviar_pergunta_coordenacao("Prévia de teste", texto)  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["enviado"] is False and out["problemas"] == []
    p = out["previa"]
    assert p["titulo"] == "Prévia de teste" and p["texto"] == texto
    assert p["destino"] and p["pode_ser_desfeita"] is False
    assert p["formato_texto"] in {"texto simples", "html"}
    assert out["token_confirmacao"] and "confirmar=true" in out["aviso"]
    assert out["avisos_privacidade"] == []
    assert proibir_envio == []


async def test_previa_pergunta_titulo_longo(client, proibir_envio):
    out = await C.enviar_pergunta_coordenacao("T" * 120, "Texto")
    assert out["enviado"] is False and out["token_confirmacao"] is None
    assert any("máximo" in p for p in out["problemas"])
    assert proibir_envio == []


async def test_esclarecimento_coordenacao_sem_acao(client, proibir_envio):
    out = await C.responder_esclarecimento_coordenacao("1", "Texto de teste")
    # sem perguntas, ou pergunta sem a ação: nada é aberto nem enviado
    if "previa" in out:
        assert out["enviado"] is False
    else:
        assert "erro" in out and out.get("enviado") in {False, None}
    assert proibir_envio == []


async def test_esclarecimento_ouvidoria(client, proibir_envio):
    out = await C.responder_esclarecimento_ouvidoria("1", "Texto de teste")
    if "previa" in out:
        assert out["enviado"] is False and out["previa"]["destino"] == "Ouvidoria"
    else:
        assert "erro" in out and out.get("enviado") in {False, None}
    assert proibir_envio == []


async def test_formulario_manifestacao(client, proibir_envio):
    out = await C.formulario_manifestacao_ouvidoria()
    assert "erro" not in out, out.get("erro")
    if out["redirecionamento_externo"]:
        assert out["disponivel_no_sigaa"] is False
        assert out["link"].startswith("https://") and out["sistema"] and out["explicacao"]
    else:
        assert out["disponivel_no_sigaa"] is True
        assert isinstance(out["tipos"], list) and isinstance(out["campos"], list)
    assert proibir_envio == []


async def test_previa_manifestacao(client, proibir_envio):
    out = await C.abrir_manifestacao_ouvidoria(
        "Sugestão", "Outros", "Teste de prévia do sigaa-mcp (não enviado).", sigilo=False
    )
    assert out["enviado"] is False
    if out.get("redirecionamento_externo"):
        assert out["link"].startswith("https://") and "token_confirmacao" not in out
    else:
        assert "previa" in out or "erro" in out
    assert proibir_envio == []
