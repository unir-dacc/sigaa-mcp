"""E2E de links_externos contra o SIGAA REAL: só o GET do portal (nenhum clique).

uv run --env-file .env pytest -m e2e tests/e2e/test_links_externos.py
"""

import os

import pytest

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import links_externos as le

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.usefixtures("proibir_envio"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


async def test_links_uteis():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    try:
        links = await le.buscar_links(c)
    finally:
        await c.aclose()
    titulos = {x.titulo for x in links}
    assert {"Regulamento da graduação", "Biblioteca Digital", "Repositório Institucional"} <= (
        titulos
    )
    for x in links:
        assert x.url.startswith(("http://", "https://")), x.url
        assert "sigaa.unir.br" not in x.url
        assert x.origem in {"portal", "conhecido"}
