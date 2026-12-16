"""E2E dos comprovantes de solicitações contra o SIGAA REAL (somente leitura; só formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_comprovantes_solicitacoes.py

Sem solicitações o SIGAA volta ao portal com "Ops! ..."/aviso: o teste confere lista vazia +
mensagem. Só itens "Emitir/Ver Comprovante" são clicados (checagem de cada clique) e nenhum
formulário é enviado (``proibir_envio``). O download só é exercitado quando há comprovante.
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import comprovantes_solicitacoes as C

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio"),
]


@pytest.fixture(autouse=True)
def so_comprovantes(monkeypatch) -> list[str]:
    clicados: list[str] = []
    original = Navegador.clicar_link

    async def clicar_link(self, pagina, a, **kw):
        texto = " ".join(a.get_text(" ").split())
        assert re.match(r"(Emitir|Ver) Comprovante", texto), f"clique inesperado: {texto}"
        clicados.append(texto)
        return await original(self, pagina, a, **kw)

    monkeypatch.setattr(Navegador, "clicar_link", clicar_link)
    return clicados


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
    app.invalidar_cache("comprovantes_solicitacoes:")
    yield c
    app._client = anterior
    app.invalidar_cache("comprovantes_solicitacoes:")
    await c.aclose()


def _formato(res: dict, tipo: str) -> None:
    assert "erro" not in res, res.get("erro")
    assert res["tipo"] == tipo and res["total"] == len(res["solicitacoes"])
    if not res["solicitacoes"]:
        assert res["mensagens"] and all(isinstance(m, str) and m for m in res["mensagens"])
        return
    assert res["titulo"] and "comprovante" in res["titulo"].lower()
    assert res["periodo"] is None or re.fullmatch(r"\d{4}\.\d", res["periodo"])
    assert set(res["discente"]) <= {"curso", "status", "tipo"}
    for s in res["solicitacoes"]:
        assert s["campos"] and isinstance(s["horarios"], list)


@pytest.mark.parametrize("tipo", ["especifica", "ferias"])
async def test_comprovante_solicitacoes_turmas(client, tipo, so_comprovantes):
    _formato(await C.comprovante_solicitacoes_turmas(tipo), tipo)
    assert so_comprovantes == ["Emitir Comprovante de Solicitações"]


async def test_comprovante_solicitacao_pos_graduacao(client, so_comprovantes):
    _formato(await C.comprovante_solicitacao_pos_graduacao(), "pos_graduacao")
    assert so_comprovantes == ["Ver Comprovante de Solicitação de Matrícula"]


@pytest.mark.parametrize("tipo", ["especifica", "ferias", "pos_graduacao"])
async def test_baixar_comprovante_solicitacoes(client, tipo, tmp_path: Path):
    r = await C.baixar_comprovante_solicitacoes(tipo, pasta=str(tmp_path))
    if "erro" in r:  # sem solicitações: nada salvo, erro com a mensagem do SIGAA
        assert "não emitiu o comprovante" in r["erro"]
        assert list(tmp_path.iterdir()) == []
        return
    caminho = Path(r["caminho"])
    assert caminho.parent == tmp_path and caminho.stat().st_size == r["tamanho"] > 0
    assert r["mime"] in {"text/html", "application/pdf"}
