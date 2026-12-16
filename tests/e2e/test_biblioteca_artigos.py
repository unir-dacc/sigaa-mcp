"""E2E de "Pesquisar Artigo no Acervo" contra o SIGAA REAL (somente consulta; só formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_biblioteca_artigos.py

A busca envia o formulário de pesquisa (leitura) e "Mostrar Detalhes" é um POST A4J de
leitura; qualquer envio para outra página faz o teste falhar.
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import biblioteca_artigos as A

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


@pytest.fixture(autouse=True)
def so_busca_de_artigos(monkeypatch):
    """Garantia extra: o único formulário enviado é o da busca de artigos."""
    enviar = Navegador.enviar

    async def enviar_seguro(self, sub, *args, **kw):
        assert sub.url.endswith("/buscaInternaAcervoArtigos.jsf"), sub.url
        assert not any("Limpar" in k for k in sub.data), "botão Limpar enviado"
        return await enviar(self, sub, *args, **kw)

    monkeypatch.setattr(Navegador, "enviar", enviar_seguro)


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
    app.invalidar_cache("biblioteca:artigos")
    yield c
    app._client = anterior
    app.invalidar_cache("biblioteca:artigos")
    await c.aclose()


async def test_pesquisar_artigos_com_detalhes(client):
    res = await A.pesquisar_artigos("educação superior", campo="palavra_chave", limite=3)
    assert "erro" not in res, res.get("erro")
    assert res["total_encontrado"] >= res["mostrando"] == len(res["artigos"]) > 0
    assert res["mostrando"] <= 3
    for a in res["artigos"]:
        assert a["titulo"] and isinstance(a["palavras_chave"], list)
        assert a["id_artigo"] and a["id_artigo"].isdigit()
        d = a["detalhes"]
        assert d is not None and d["periodico"]
        assert d["ano"] is None or re.fullmatch(r"\d{4}", d["ano"])
        assert d["disponivel"] in {True, False, None}
        assert (d["situacao"] is None) == (d["disponivel"] is None)


async def test_pesquisar_artigos_sem_detalhes_e_limite(client):
    res = await A.pesquisar_artigos("educação", limite=30, detalhes=False)
    assert "erro" not in res, res.get("erro")
    assert len(res["artigos"]) == res["mostrando"] <= 30
    assert all(a["detalhes"] is None for a in res["artigos"])
    if res["total_encontrado"] >= 300:  # busca ampla: o SIGAA corta e avisa
        assert any("300" in m for m in res["mensagens"])


async def test_pesquisar_artigos_sem_resultado(client):
    res = await A.pesquisar_artigos("zzqxwvkjhgfdsa", campo="autor")
    assert "erro" not in res, res.get("erro")
    assert res["artigos"] == [] and res["mensagens"]
