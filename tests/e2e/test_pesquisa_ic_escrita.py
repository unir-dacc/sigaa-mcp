"""E2E das escritas de Pesquisa/IC contra o SIGAA REAL: só consultas e PRÉVIAS (nunca
confirmar=True) com ``proibir_envio`` (qualquer ``Navegador.enviar`` falha o teste).

Por isso a prévia de ``submeter_trabalho_cic`` só é exercitada com um plano inexistente: abrir
o formulário de um plano real exige o POST do botão-seta "Enviar Trabalho Completo" (que, pelas
fontes do SIGAA, só abre o formulário, mas é um envio de formulário). Asserções só de formato;
nada é impresso.

uv run --env-file .env pytest -m e2e tests/e2e/test_pesquisa_ic_escrita.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import pesquisa_ic_escrita as E

from ..escrita import sem_token

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio"),
]

PLANO_FALSO = "PLANO-INEXISTENTE-E2E"
MATRICULA = re.compile(r"\b\d{9,}\b")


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
    yield c
    app._client = anterior
    await c.aclose()


@pytest.mark.parametrize("tipo", ["parcial", "final"])
async def test_formulario_relatorio_lista(client, tipo, proibir_envio):
    res = await E.formulario_relatorio_ic(tipo=tipo)
    assert "erro" not in res, res.get("erro")
    assert res["tipo"] == tipo
    assert res["planos"] or res["mensagens"]
    for p in res["planos"]:
        assert p["id"].isdigit()
        assert p["relatorio_submetido"] in (True, False, None)
    assert not MATRICULA.search(str(res))
    assert proibir_envio == []


async def test_previa_relatorio_plano_inexistente(client, proibir_envio):
    res = await E.enviar_relatorio_ic(PLANO_FALSO, "parcial", {"atividades_realizadas": "x"})
    assert "erro" in res
    assert "Nenhum plano disponível" in res["erro"] or "não encontrado" in res["erro"]
    assert "token_confirmacao" not in res
    assert proibir_envio == []


async def test_formulario_trabalho_cic_lista(client, proibir_envio):
    res = await E.formulario_trabalho_cic()
    assert "erro" not in res, res.get("erro")
    assert res["planos"] or res["mensagens"]
    if res["planos"]:
        assert res["congresso"]["edicao"]
        for p in res["planos"]:
            assert p["id"].isdigit() and p["projeto"]
            assert p["status"]
    assert not MATRICULA.search(str(res))
    assert proibir_envio == []


async def test_previa_cic_plano_inexistente_nao_abre_formulario(client, proibir_envio):
    res = await E.submeter_trabalho_cic(PLANO_FALSO, "Título", "Resumo.", "palavra")
    assert "erro" in res
    assert "não encontrado" in res["erro"] or "Nenhum plano disponível" in res["erro"]
    assert proibir_envio == []


async def test_previa_justificativa_sem_token(client, proibir_envio):
    # trabalho que não corresponde ao do SIGAA: a prévia nunca fica confirmável
    res = await E.justificar_ausencia_cic("trabalho inexistente e2e", "Texto de teste.")
    if "erro" in res:  # fora do período, sem trabalho no congresso atual...
        assert "justificativa" in res["erro"].lower() or "Ops!" in res["erro"]
    else:
        assert res["justificado"] is False and res["token_confirmacao"] is None
        assert res["previa"]["campos"][0]["limite"]
        assert not MATRICULA.search(str(sem_token(res)))
    assert proibir_envio == []
