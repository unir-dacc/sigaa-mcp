"""E2E do saldo do cartão do RU (SIGAA -> SIPAC REAL; só consulta; asserções de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_restaurante.py
"""

import os

import pytest

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import restaurante as ru

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.usefixtures("proibir_envio"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


async def test_saldo_restaurante_no_sipac():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    try:
        s = ru.parse_saldo(await ru.html_saldo(c))
        # a sessão do SIGAA continua válida depois do salto para o SIPAC
        portal = await c.html_portal()
    finally:
        await c.aclose()
    assert "logar.do?dispatch=logOff" in portal
    assert s.tem_cartao in (True, False)
    if s.tem_cartao is False:
        assert any("cartão" in m for m in s.mensagens)
        assert s.extrato == [] and s.saldo is None
    else:
        assert s.saldo is not None or s.cartao or s.extrato
        assert s.total_operacoes == len(s.extrato)
        for op in s.extrato:
            assert op and all(isinstance(v, str) and v for v in op.values())
    r = ru.resumo_saldo(s, 5)
    assert len(r["extrato"]) <= 5
    # nenhum aviso global ("O sistema será reiniciado...") nas mensagens
    assert not any("reiniciado" in m for m in s.mensagens)
