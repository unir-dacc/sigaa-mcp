"""E2E do plano de matrículas (escrita) contra o SIGAA REAL: só PRÉVIAS (nunca confirmar=True).

As prévias leem "Meu Plano de Matrículas" e clicam em "Realizar Matrícula" (fora do período o
SIGAA só mostra a mensagem; no período abre as instruções). Nenhum formulário é enviado.

uv run --env-file .env pytest -m e2e tests/e2e/test_plano_matriculas_escrita.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import plano_matriculas_escrita as P

from ..escrita import sem_token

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

#: Código fictício (não existe no SIGAA): a prévia não procura a turma na oferta.
CODIGO_FICTICIO = "ZZZ99999"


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
    app.invalidar_cache("matricula:")
    yield c
    app._client = anterior
    app.invalidar_cache("matricula:")
    await c.aclose()


def _sem_dados_pessoais(res: dict) -> None:
    texto = json.dumps(sem_token(res), ensure_ascii=False)
    assert not re.search(r"\d{9,}", texto), "número longo (matrícula/CPF?) no retorno"
    assert os.environ["SIGAA_SENHA"] not in texto


def _formato_periodo(res: dict) -> None:
    per = res["previa"]["periodo_matricula"]
    assert per["aberto"] in {True, False}
    assert isinstance(per["mensagens"], list)
    if per["aberto"]:
        assert per["inicio"] is None or re.fullmatch(r"\d{2}/\d{2}/\d{4}", per["inicio"])
    else:
        assert res["token_confirmacao"] is None
        assert res["problemas"][0].startswith("Fora do período de matrícula on-line")


async def test_previa_adicionar(client, proibir_envio):
    res = await P.adicionar_ao_plano(CODIGO_FICTICIO)
    assert "erro" not in res, res.get("erro")
    assert res["adicionado"] is False
    previa = res["previa"]
    assert previa["turma_pedida"]["codigo"] == CODIGO_FICTICIO
    assert isinstance(previa["plano_atual"], list)
    assert len(previa["plano_depois"]) == len(previa["plano_atual"]) + 1
    assert previa["periodo_do_plano"] is None or re.fullmatch(
        r"\d{4}\.\d", previa["periodo_do_plano"]
    )
    for item in previa["plano_atual"]:
        assert set(item) >= {"indice", "secao", "codigo", "componente", "turma", "situacao"}
    assert isinstance(res["avisos"], list) and res["avisos"]
    _formato_periodo(res)
    assert (res["token_confirmacao"] is None) == bool(res["problemas"])
    _sem_dados_pessoais(res)
    assert proibir_envio == []


async def test_previa_remover(client, proibir_envio):
    res = await P.remover_do_plano("1")
    if "erro" in res:  # plano vazio nesta conta
        assert "vazio" in res["erro"]
        return
    assert res["removido"] is False
    previa = res["previa"]
    assert previa["item"]["indice"] == 1
    assert len(previa["plano_depois"]) == len(previa["plano_atual"]) - 1
    _formato_periodo(res)
    assert (res["token_confirmacao"] is None) == bool(res["problemas"])
    _sem_dados_pessoais(res)
    assert proibir_envio == []


async def test_remover_item_inexistente_lista_opcoes(client, proibir_envio):
    res = await P.remover_do_plano("componente inexistente zzz")
    assert "erro" in res
    assert "não está no plano" in res["erro"] or "vazio" in res["erro"]
    _sem_dados_pessoais(res)
    assert proibir_envio == []
