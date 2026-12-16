"""E2E da Avaliação Institucional contra o SIGAA REAL: consultas e só a PRÉVIA do
preenchimento (nunca confirmar=True). Asserções só de formato.

uv run --env-file .env pytest -m e2e tests/e2e/test_avaliacao_institucional.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import avaliacao_institucional as A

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

PERIODO_RE = re.compile(r"^\d{4}\.\d$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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
    app.invalidar_cache(A.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(A.CACHE)
    await c.aclose()


def _checar_avaliacao(a: dict) -> None:
    assert PERIODO_RE.match(a["ano_periodo"] or ""), a["ano_periodo"]
    assert a["formulario"]
    assert a["ensino_a_distancia"] in (True, False, None)
    for k in ("inicio", "fim"):
        assert a[k] is None or ISO_RE.match(a[k])


def _checar_formulario(f: dict) -> None:
    assert f["titulo"] and isinstance(f["somente_leitura"], bool)
    assert f["perguntas"], "formulário sem perguntas"
    prog = f["progresso"]
    assert 0 <= prog["respondidas"] <= prog["total"]
    for p in f["perguntas"]:
        assert (
            p["id"]
            and p["texto"]
            and p["tipo"]
            in {
                "nota_por_turma",
                "escala",
                "escolha",
                "texto",
            }
        )
        if p["tipo"] != "texto":
            assert p["opcoes"], p["numero"]
        if p["tipo"] == "nota_por_turma":
            assert p["turmas"] and all(t["turma"] for t in p["turmas"])
    for c in f["comentarios"]:
        assert c["rotulo"]


async def test_formulario(client):
    res = await A.formulario_avaliacao_institucional()
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["aberta"], bool)
    for a in res["avaliacoes_disponiveis"]:
        _checar_avaliacao(a)
    if res["formulario"] is not None:
        _checar_formulario(res["formulario"])
    else:
        assert res["aberta"] is False and res["mensagens"]


async def test_rever_avaliacao_anterior(client):
    res = await A.rever_avaliacao_anterior()
    assert "erro" not in res, res.get("erro")
    for a in res["avaliacoes"]:
        _checar_avaliacao(a)
        assert a["no_prazo"] in (True, False, None)
    if not res["avaliacoes"]:
        pytest.skip("conta sem avaliações anteriores")
    aberta = await A.rever_avaliacao_anterior("1")
    assert "erro" not in aberta, aberta.get("erro")
    assert aberta["formulario"]["somente_leitura"] is True
    _checar_formulario(aberta["formulario"])


async def test_resultado_e_observacoes(client):
    for f in (A.resultado_avaliacao_institucional, A.observacoes_turmas):
        res = await f()
        assert "erro" not in res, res.get("erro")
        assert isinstance(res["disponivel"], bool) and isinstance(res["tabelas"], list)
        if not res["disponivel"]:
            assert res["mensagens"]


async def test_previa_preenchimento(client, proibir_envio):
    res = await A.preencher_avaliacao_institucional({"1.1.1": "10"}, {"geral": "teste"})
    assert "erro" not in res, res.get("erro")
    assert res["enviado"] is False and "confirmar=true" in res["aviso"]
    assert res["previa"]["acao"] == "salvar"
    assert isinstance(res["problemas"], list)
    assert (res["token_confirmacao"] is None) == bool(res["problemas"])
    # confirmar sem token nunca envia
    res = await A.preencher_avaliacao_institucional(
        {"1.1.1": "10"}, {"geral": "teste"}, confirmar=True
    )
    assert res["enviado"] is False and "erro" in res
    assert proibir_envio == []
