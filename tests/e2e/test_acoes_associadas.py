"""E2E de acoes_associadas contra o SIGAA REAL (somente leitura; asserções de formato).

A consulta envia o formulário de busca (leitura), por isso só os testes sem busca usam
``proibir_envio``.

uv run --env-file .env pytest -m e2e tests/e2e/test_acoes_associadas.py
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import acoes_associadas as aa

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    yield c
    await c.aclose()


async def test_consultar_por_ano(client):
    acoes, msgs = await aa.buscar_acoes(client, None, 2024)
    assert acoes or msgs
    for a in acoes:
        assert a.titulo and a.situacao
        assert a.numero is None or re.fullmatch(r"\d+/\d{4}", a.numero)


async def test_consultar_sem_resultado(client):
    acoes, msgs = await aa.buscar_acoes(client, "zzzz titulo inexistente qqq", None)
    assert acoes == [] and msgs


@pytest.mark.usefixtures("proibir_envio")
async def test_planos(client):
    planos, msgs = await aa.buscar_planos(client)
    assert planos or msgs
    for x in planos:
        assert x.acao


@pytest.mark.usefixtures("proibir_envio")
async def test_certificados(client, tmp_path: Path):
    lista = await aa.listar_certificados(client)
    assert lista.certificados or lista.mensagens
    for d in lista.certificados:
        assert re.fullmatch(r"(membro|plano)\d+", d.item)
        assert d.documento in {"certificado", "declaracao"}
    if not lista.certificados:
        pytest.skip("conta sem certificados de Ações Associadas")
    arq = await aa.baixar_certificado(client, lista.certificados[0].item, str(tmp_path))
    assert Path(arq.caminho).parent == tmp_path and arq.tamanho > 0
