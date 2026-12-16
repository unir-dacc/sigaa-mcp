"""E2E de mobilidade contra o SIGAA REAL (somente consulta; asserções de formato).

Só os formulários de **busca** (lista de editais e de inscrições) podem ser enviados:
``somente_buscas`` falha o teste se ``Navegador.enviar`` for chamado para outra URL. O ícone
"Realizar Inscrição" nunca é clicado.

uv run --env-file .env pytest -m e2e tests/e2e/test_mobilidade.py
"""

import json
import os
import re

import pytest

from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import mobilidade as mb

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

BUSCAS = (
    "/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf",
    "/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf",
)


@pytest.fixture
def somente_buscas(monkeypatch):
    original = Navegador.enviar
    enviados: list[str] = []

    async def enviar(self, sub, files=None, **kw):
        assert files is None and sub.url.split("?")[0].endswith(BUSCAS), sub.url
        assert not any("inscrever" in k.casefold() for k in sub.data), sub.data.keys()
        enviados.append(sub.url)
        return await original(self, sub, files, **kw)

    monkeypatch.setattr(Navegador, "enviar", enviar)
    return enviados


async def test_editais_e_inscricoes(somente_buscas):
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    try:
        editais = await mb.buscar_editais(c)
        insc = await mb.buscar_inscricoes(c)
    finally:
        await c.aclose()
    for r in (editais, insc):
        assert r.itens or r.mensagens  # vazio = mensagem do SIGAA explicando
        for item in r.itens:
            assert item and all(isinstance(v, str) for v in item.values())
    assert insc.filtros.get("tipo", "").startswith("todos")
    assert len(somente_buscas) == 2  # um tipo de mobilidade por consulta
    assert not re.search(r"\b\d{9,}\b", json.dumps(mb.to_dict(insc)))
