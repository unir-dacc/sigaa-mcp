"""E2E das escritas da assistência estudantil contra o SIGAA REAL: só leitura e PRÉVIAS.

Nunca usa ``confirmar=True``. ``proibir_envio`` faz qualquer ``Navegador.enviar`` falhar; as
prévias abrem só as telas iniciais (que, pelos fontes públicos do SIGAA, não gravam nada).
Na solicitação de bolsa auxílio e na renovação usam-se tipo/bolsa inexistentes, para a
prévia parar antes de "Continuar"/"Solicitar Renovação". O registro de interesse precisa da
busca de oportunidades (formulário de BUSCA, só leitura): o fixture ``somente_busca``
deixa passar apenas esse POST, com uma oportunidade inexistente.

uv run --env-file .env pytest -m e2e tests/e2e/test_bolsas_escrita.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import bolsas_escrita as be

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

_PERIODO = re.compile(r"^\d{4}\.\d$")
_CPF = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}")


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
    app.invalidar_cache("bolsas")
    yield c
    app._client = anterior
    await c.aclose()


@pytest.fixture
def somente_busca(monkeypatch):
    """Só a busca de oportunidades (``busca:btaoBuscar``) pode ser enviada."""
    original = Navegador.enviar
    tentativas: list[str] = []

    async def filtrado(self, sub, files=None, **kwargs):
        if "busca:btaoBuscar" not in sub.data or files:
            tentativas.append(sub.url)
            raise AssertionError(f"e2e só pode enviar a busca de oportunidades: {sub.url}")
        return await original(self, sub, files, **kwargs)

    monkeypatch.setattr(Navegador, "enviar", filtrado)
    return tentativas


def _sem_dados_pessoais(r) -> str:
    texto = json.dumps(r, ensure_ascii=False)
    sem = texto.replace(str(r.get("token_confirmacao") or "\0"), "")
    assert not _CPF.search(sem)
    assert not re.search(r"\b\d{9,}\b", sem)  # matrícula
    assert not re.search(r"[\w.+-]+@(?!unir\.br)[\w-]+\.[\w.]+", sem)  # e-mail pessoal
    return texto


def _previa(r: dict, chave: str) -> None:
    assert "erro" not in r, r.get("erro")
    assert r[chave] is False
    assert isinstance(r["problemas"], list)
    assert (r["token_confirmacao"] is None) == bool(r["problemas"])
    assert "NADA" in r["aviso"]


@pytest.mark.usefixtures("proibir_envio")
async def test_formulario_cadastro_unico(client):
    r = await be.formulario_cadastro_unico(atualizar=True)
    assert "erro" not in r, r.get("erro")
    assert isinstance(r["aberto"], bool) and r["etapas"][0]["etapa"] == "apresentacao"
    if r["aberto"]:
        assert r["periodos"] and all(_PERIODO.match(p) for p in r["periodos"])
        assert r["termo"] and "verdadeiras" in r["termo"]
    _sem_dados_pessoais(r)


@pytest.mark.usefixtures("proibir_envio")
async def test_aderir_cadastro_unico_previa(client):
    r = await be.aderir_cadastro_unico({"perfil": {"Campo inexistente e2e": "x"}})
    _previa(r, "aderido")
    assert any("Campo desconhecido" in p for p in r["problemas"])
    r = await be.aderir_cadastro_unico({})
    _previa(r, "aderido")
    assert r["previa"]["etapas"][-1] == "grupo_familiar"
    _sem_dados_pessoais(r)


@pytest.mark.usefixtures("proibir_envio")
async def test_assinar_declaracao_previa_mostra_texto_sem_dados(client):
    r = await be.assinar_declaracao_bolsista()
    _previa(r, "assinado")
    if r["previa"]["texto"] is not None:
        assert "[seu nome]" in r["previa"]["texto"]
        assert "Senha" in r["previa"]["confirmacao_pedida_pelo_sigaa"]
    else:
        assert r["problemas"]
    _sem_dados_pessoais(r)


@pytest.mark.usefixtures("proibir_envio")
async def test_bolsa_auxilio_leitura_e_previa_sem_continuar(client):
    f = await be.formulario_bolsa_auxilio()
    assert "erro" not in f, f.get("erro")
    assert isinstance(f["aberto"], bool) and isinstance(f.get("tipos", []), list)
    for linha in f.get("periodos_inscricao") or []:
        assert "Tipo da Bolsa" in linha
    r = await be.solicitar_bolsa_auxilio("TIPO INEXISTENTE E2E")
    _previa(r, "solicitado")
    assert r["token_confirmacao"] is None and r["problemas"]
    _sem_dados_pessoais(r)


@pytest.mark.usefixtures("proibir_envio")
async def test_renovar_previa_sem_clicar(client):
    r = await be.renovar_bolsa_auxilio("BOLSA INEXISTENTE E2E")
    _previa(r, "solicitado")
    assert r["token_confirmacao"] is None and r["problemas"]


@pytest.mark.usefixtures("proibir_envio")
async def test_desbloqueio_ru_previa(client):
    r = await be.solicitar_desbloqueio_ru("Teste e2e (prévia)", "20/12/2026", "10/01/2027")
    _previa(r, "solicitado")
    if r["token_confirmacao"] is None:
        assert any("SIGAA" in p for p in r["problemas"])
    _sem_dados_pessoais(r)


async def test_registrar_interesse_oportunidade_inexistente(client, somente_busca):
    r = await be.registrar_interesse_bolsa("OPORTUNIDADE INEXISTENTE E2E", "pesquisa")
    _previa(r, "registrado")
    assert r["token_confirmacao"] is None
    assert somente_busca == []
