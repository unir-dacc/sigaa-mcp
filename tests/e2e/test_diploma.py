"""E2E de diploma contra o SIGAA REAL (somente consulta; asserções de formato). Só cliques
de menu: ``proibir_envio`` garante que nenhum formulário é enviado.

uv run --env-file .env pytest -m e2e tests/e2e/test_diploma.py
"""

import json
import os
import re

import pytest

from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.features import diploma as dp

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.usefixtures("proibir_envio"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


def _cliente() -> SigaaClient:
    return SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )


async def test_diploma_aptos_pos_tcc_producoes(tmp_path):
    c = _cliente()
    try:
        d = await dp.buscar_diploma(c)
        aptos = await dp.buscar_aptos(c)
        tcc = await dp.buscar_pos_tcc(c)
        prod = await dp.buscar_producoes(c)
        if not d.diplomas:
            with pytest.raises(SigaaError, match="Nenhum diploma"):
                await dp.baixar_diploma(c, 1, str(tmp_path))
    finally:
        await c.aclose()
    # diploma: lista ou mensagem explicando a ausência
    assert isinstance(d.disponivel, bool)
    assert d.diplomas or d.mensagens
    # aptos: só booleanos/contagem; nenhum nome ou matrícula
    assert set(aptos) >= {"divulgada", "na_lista", "total_na_lista", "mensagens"}
    assert aptos["divulgada"] or aptos["mensagens"]
    assert not re.search(r"\b\d{9,}\b", json.dumps(aptos))
    # pós-TCC: página ou mensagem do período
    assert tcc["disponivel"] or tcc["mensagens"]
    # produções: total + lista (ou mensagem) e endereço do repositório
    assert prod.total is not None and (prod.producoes or prod.mensagens)
    assert prod.repositorio is None or prod.repositorio.startswith("http")
