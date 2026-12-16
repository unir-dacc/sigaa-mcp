"""E2E da biblioteca contra o SIGAA REAL: consultas e só a PRÉVIA da renovação.

uv run --env-file .env pytest -m e2e tests/e2e/test_biblioteca.py

Nunca chama renovar_emprestimos com confirmar=True, e a fixture abaixo faz qualquer POST
para o formulário de renovação falhar. Asserções só de formato (nada pessoal).
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import biblioteca as B

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")
PROIBIDOS = ("renovaMeusEmprestimos", "Quitacao", "quitacao", "Reserva", "reserva")


@pytest.fixture(autouse=True)
def sem_renovacao_real(monkeypatch):
    """Garantia extra: renovação (ou quitação/reserva) por formulário faz o teste falhar."""
    enviar = Navegador.enviar
    submit = SigaaClient._submit

    def checar(sub):
        if any(p in sub.url for p in PROIBIDOS):
            raise AssertionError(f"e2e da biblioteca nunca pode enviar para {sub.url}")
        if any("Quitacao" in k or "Reserva" in k for k in sub.data):
            raise AssertionError("e2e da biblioteca nunca pode acionar quitação/reserva")

    async def enviar_seguro(self, sub, *args, **kw):
        checar(sub)
        return await enviar(self, sub, *args, **kw)

    async def submit_seguro(self, sub, *args, **kw):
        checar(sub)
        return await submit(self, sub, *args, **kw)

    monkeypatch.setattr(Navegador, "enviar", enviar_seguro)
    monkeypatch.setattr(SigaaClient, "_submit", submit_seguro)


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
    app.invalidar_cache("biblioteca:")
    yield c
    app._client = anterior
    app.invalidar_cache("biblioteca:")
    await c.aclose()


def _formato_emprestimo(e: dict) -> None:
    for campo in ("data_emprestimo", "prazo_devolucao", "data_renovacao", "data_devolucao"):
        assert e[campo] is None or ISO_RE.match(e[campo]), campo
    assert e["material"] is None or isinstance(e["material"], str)
    assert e["em_aberto"] in {True, False, None}
    assert e["atrasado"] in {True, False, None}


async def test_emprestimos_ativos(client):
    res = await B.emprestimos_ativos()
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["mensagens"], list)
    assert res["total"] == len(res["emprestimos"])
    if not res["emprestimos"]:
        assert res["mensagens"], "sem empréstimos, o SIGAA deveria explicar o motivo"
    for e in res["emprestimos"]:
        _formato_emprestimo(e)
        assert e["prazo_devolucao"], "empréstimo ativo sem prazo de devolução"


async def test_historico_emprestimos(client):
    res = await B.historico_emprestimos(limite=5)
    assert "erro" not in res, res.get("erro")
    assert len(res["emprestimos"]) <= 5 and res["total"] >= len(res["emprestimos"])
    for e in res["emprestimos"]:
        _formato_emprestimo(e)
        assert e["data_emprestimo"] and e["prazo_devolucao"]
        assert e["material"] and e["biblioteca"]
    texto = str(res)
    assert "@" not in texto and "MATRÍCULA" not in texto.upper()


async def test_pesquisar_acervo(client):
    res = await B.pesquisar_acervo("algoritmos", limite=3, exemplares=True)
    assert "erro" not in res, res.get("erro")
    assert res["total_encontrado"] >= len(res["titulos"]) > 0
    assert len(res["titulos"]) <= 3
    for t in res["titulos"]:
        assert t["titulo"]
        assert t["ano"] is None or re.match(r"^\d{4}$", t["ano"])
        assert t["quantidade"] is None or t["quantidade"] >= 0
        assert isinstance(t["exemplares"], list)
        for ex in t["exemplares"]:
            assert ex["biblioteca"] and ex["total"] >= ex["disponiveis"] >= 0
            assert sum(ex["situacoes"].values()) == ex["total"]


async def test_pesquisar_acervo_sem_resultado(client):
    res = await B.pesquisar_acervo("zzqxwvkjhgfdsa", campo="autor")
    assert "erro" not in res, res.get("erro")
    assert res["titulos"] == [] and res["mensagens"]


async def test_renovar_so_previa(client):
    res = await B.renovar_emprestimos(["todos"])  # confirmar=False
    assert "erro" not in res, res.get("erro")
    assert res["renovado"] is False
    if "previa" in res:
        assert "confirmar=true" in res["aviso"]
        for item in res["previa"]["disponiveis"]:
            assert item["renovavel"] in {True, False}
            assert item["prazo_atual"] is None or ISO_RE.match(item["prazo_atual"])
    else:
        assert res["itens"] == [] and res["mensagens"]
