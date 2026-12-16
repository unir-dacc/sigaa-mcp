"""E2E de solicitacoes_academicas contra o SIGAA REAL (somente consulta; asserções de
formato). Nenhum formulário é enviado: ``proibir_envio`` garante.

uv run --env-file .env pytest -m e2e tests/e2e/test_solicitacoes_academicas.py
"""

import json
import os
import re

import pytest

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import solicitacoes_academicas as sa

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.usefixtures("proibir_envio"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


async def test_andamento_solicitacoes():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    try:
        grupos = await sa.buscar_andamento(c)
    finally:
        await c.aclose()
    assert [g.tipo for g in grupos] == [t.chave for t in sa.TIPOS]
    for g in grupos:
        assert g.erro is None, (g.tipo, g.erro)
        # vazio = lista vazia + mensagem do SIGAA explicando
        assert g.solicitacoes or g.mensagens, g.tipo
        for s in g.solicitacoes:
            assert s.campos
    r = sa.resumo_andamento(grupos)
    texto = json.dumps(r, ensure_ascii=False)
    assert r["total"] == sum(len(g.solicitacoes) for g in grupos)
    # nada de matrícula no retorno
    assert not re.search(r"\b\d{9,}\b", texto)
