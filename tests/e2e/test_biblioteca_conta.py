"""E2E da conta na biblioteca contra o SIGAA REAL: consultas e SÓ as prévias das escritas.

uv run --env-file .env pytest -m e2e tests/e2e/test_biblioteca_conta.py

Nenhuma escrita é confirmada. A fixture abaixo faz falhar qualquer envio para cadastro,
quitação, reserva, cancelamento ou agendamento, e o clique no item de cadastro. Consultas que
precisam de POST de leitura (busca no acervo, AJAX das políticas) continuam permitidas.
Asserções só de formato (nada pessoal).
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import biblioteca as B
from sigaa_mcp.features import biblioteca_conta as C

from ..escrita import sem_token

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")
#: Destinos de escrita: nenhum POST pode ir para cá.
URLS_PROIBIDAS = (
    "verificaSituacaoUsuarioBiblioteca",  # botão "Emitir Quitação"
    "criarSenhaUsuarioBiblioteca",
    "termoResponsabilidade",
    "confirmaReservaMaterial",
    "paginaDetalhesMateriaisInterna",  # ícone "Solicitar Reserva"
    "ReservasMaterialBiblioteca",  # cancelar reserva
    "novaSolicitacao",  # formulário de agendamento (AJAX e "Avançar")
    "resumoSolicitacao",  # "Cadastrar Solicitação"
    "cancelarSolicitacao",
)
CAMPOS_PROIBIDOS = re.compile(r"Quitacao|Reserva|senha|confirmButton|idSolicitacao", re.IGNORECASE)


@pytest.fixture(autouse=True)
def sem_escrita_real(monkeypatch):
    """Garantia extra: envio de escrita ou clique no item de cadastro faz o teste falhar."""
    submit = SigaaClient._submit
    clicar = SigaaClient._clicar

    def checar(sub):
        if any(p in sub.url for p in URLS_PROIBIDAS):
            raise AssertionError(f"e2e da conta na biblioteca nunca pode enviar para {sub.url}")
        if any(CAMPOS_PROIBIDOS.search(k) for k in sub.data):
            raise AssertionError("e2e da conta na biblioteca nunca pode acionar escrita")

    async def submit_seguro(self, sub, *args, **kw):
        checar(sub)
        return await submit(self, sub, *args, **kw)

    async def clicar_seguro(self, pagina, texto, **kw):
        if texto == C.MENU_CADASTRO:
            raise AssertionError("e2e nunca abre 'Cadastrar para Utilizar os Serviços'")
        return await clicar(self, pagina, texto, **kw)

    monkeypatch.setattr(SigaaClient, "_submit", submit_seguro)
    monkeypatch.setattr(SigaaClient, "_clicar", clicar_seguro)
    assert Navegador.enviar  # enviar passa por SigaaClient._submit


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


async def test_situacao_biblioteca(client):
    res = await C.situacao_biblioteca()
    assert "erro" not in res, res.get("erro")
    assert res["cadastrado"] in {True, False, None}
    assert isinstance(res["mensagens"], list) and isinstance(res["situacao"], list)
    if not res["vinculos"]:
        assert res["mensagens"] or res["sem_vinculo"]
    for v in res["vinculos"]:
        assert v["vinculo"] and isinstance(v["pode_emitir_quitacao"], bool)
        for e in v["emprestimos_ativos"]:
            assert e["prazo_devolucao"] is None or ISO_RE.match(e["prazo_devolucao"])
    assert "CPF" not in str(res) and "@" not in str(res)


async def test_minhas_reservas(client):
    res = await C.minhas_reservas()
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["reservas"])
    if not res["reservas"]:
        assert res["mensagens"], "sem reservas, o SIGAA deveria explicar"
    for r in res["reservas"]:
        assert r["titulo"] and isinstance(r["pode_cancelar"], bool)


async def test_meus_agendamentos(client):
    res = await C.meus_agendamentos()
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["novo_agendamento"], bool)
    if not res["agendamentos"]:
        assert res["mensagens"]
    for a in res["agendamentos"]:
        assert a["situacao"]


async def test_politicas_emprestimo(client):
    res = await C.politicas_emprestimo()
    assert "erro" not in res, res.get("erro")
    assert res["bibliotecas_disponiveis"] and res["vinculos_disponiveis"]
    assert res["politicas"], "a política do vínculo em uso deveria aparecer"
    for p in res["politicas"]:
        assert p["tipo_emprestimo"] and p["unidade_prazo"]
        assert p["prazo"] is None or p["prazo"] >= 0


async def test_vinculos_biblioteca(client):
    res = await C.vinculos_biblioteca()
    assert "erro" not in res, res.get("erro")
    assert res["vinculos"] or res["mensagens"]
    for v in res["vinculos"]:
        assert v["categoria"] and v["permite_emprestimos"] in {True, False, None}


async def test_emitir_quitacao_so_previa(client):
    res = await C.emitir_quitacao()  # confirmar=False
    assert "erro" not in res, res.get("erro")
    assert res["executado"] is False
    assert "ENCERRA O VÍNCULO" in res["ATENCAO"]
    assert "confirmar_encerramento_vinculo=true" in res["aviso"]
    assert isinstance(res["previa"]["emprestimos_ativos"], list)
    assert res["token_confirmacao"] is None  # sem o 2º confirmador não há token


async def test_cadastrar_biblioteca_so_previa(client):
    res = await C.cadastrar_biblioteca(senha_biblioteca="123456")  # confirmar=False
    assert "erro" not in res, res.get("erro")
    assert res["executado"] is False and isinstance(res["problemas"], list)
    assert res["previa"]["senha_biblioteca"] == "******" and "123456" not in str(sem_token(res))
    assert isinstance(res["previa"]["ja_cadastrado"], bool)


async def test_cancelar_reserva_so_previa(client):
    res = await C.cancelar_reserva("1")  # confirmar=False
    assert "erro" not in res, res.get("erro")
    assert res["executado"] is False


async def test_agendar_emprestimo_so_previa(client):
    res = await C.agendar_emprestimo("algoritmos", "Porto Velho", "20/12/2099")
    assert "erro" not in res, res.get("erro")
    assert res["executado"] is False and isinstance(res["problemas"], list)


async def test_solicitar_reserva_so_previa(client):
    acervo = await B.pesquisar_acervo("algoritmos", limite=1)
    assert acervo["titulos"], acervo
    t = acervo["titulos"][0]
    res = await C.solicitar_reserva(t["titulo"], id_titulo=t["id_titulo"])  # confirmar=False
    assert "erro" not in res, res.get("erro")
    assert res["executado"] is False
    assert res["previa"]["id_titulo"] == t["id_titulo"]
    assert isinstance(res["previa"]["bibliotecas_que_aceitam_reserva"], list)
