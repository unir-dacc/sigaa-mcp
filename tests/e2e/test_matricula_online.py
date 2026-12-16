"""E2E da matrícula on-line contra o SIGAA REAL: consulta e PRÉVIA (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_matricula_online.py

Garantias (além do ``proibir_envio`` do conftest):
* ``Navegador.enviar`` só passa para os botões de navegação "Iniciar seleção de turmas" e
  "Buscar" (``matricula_online.eh_envio_de_navegacao``: sem turmas, senha ou ciência do
  regulamento); qualquer outro envio falha o teste;
* ``Navegador.clicar``/``clicar_link`` só clicam itens "Realizar Matrícula..." do menu e "Ver
  as turmas da estr. curricular" (nada de "Adicionar", "Remover", "Confirmar", "Selecionar
  turma" ou "Solicitar Matrícula").
Fora do período o SIGAA volta ao portal com "Ops! ..." e nenhum envio acontece.
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import matricula_online as mo

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio", "so_navegacao"),
]

#: métodos reais, capturados antes de qualquer monkeypatch
_ENVIAR, _CLICAR, _CLICAR_LINK = Navegador.enviar, Navegador.clicar, Navegador.clicar_link
_CLIQUES_OK = {t.menu for t in mo.TIPOS.values()} | {"Ver as turmas da estr. curricular"}
_PROIBIDO = re.compile(r"adicionar|remover|confirmar|selecionar turma|solicitar", re.IGNORECASE)


@pytest.fixture
def so_navegacao(proibir_envio, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Sobre o ``proibir_envio``: libera só os POSTs de navegação somente leitura."""
    enviados: list[str] = []

    async def enviar(self, sub, files=None, **kw):
        assert files is None and mo.eh_envio_de_navegacao(sub), f"envio proibido: {sub.url}"
        enviados.append(sub.url)
        return await _ENVIAR(self, sub, files, **kw)

    async def clicar(self, pagina, texto, **kw):
        assert texto in _CLIQUES_OK and not _PROIBIDO.search(texto.replace("Realizar", ""))
        return await _CLICAR(self, pagina, texto, **kw)

    async def clicar_link(self, pagina, link, **kw):
        texto = " ".join(link.get_text(" ").split())
        assert texto in _CLIQUES_OK, f"clique proibido: {texto}"
        return await _CLICAR_LINK(self, pagina, link, **kw)

    monkeypatch.setattr(Navegador, "enviar", enviar)
    monkeypatch.setattr(Navegador, "clicar", clicar)
    monkeypatch.setattr(Navegador, "clicar_link", clicar_link)
    return enviados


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
    app.invalidar_cache("matricula")
    yield c
    app._client = anterior
    app.invalidar_cache("matricula")
    await c.aclose()


_TELAS = {"portal", "instrucoes", "selecao", "selecionadas", "busca", "ferias", "flexibilizacao"}
_HORARIO = re.compile(r"[2-7]+[MTN][1-9]+")


def _conferir_tela(res: dict, tipo: str) -> None:
    assert "erro" not in res, res.get("erro")
    assert res["tipo"] == tipo and res["tela"] in _TELAS
    assert all(isinstance(m, str) and m for m in res["mensagens"])
    if res["tela"] == "portal":  # fora do período: lista vazia + "Ops!" do SIGAA
        assert res["ofertadas"] == [] and res["selecionadas"] == []
        assert any(m.startswith("Ops!") for m in res["mensagens"])
        return
    for t in res["ofertadas"]:
        assert t["componente"]
        assert t["codigo"] is None or re.fullmatch(r"[A-Z]{2,8}\d{2,6}[A-Z]?", t["codigo"])
        assert t["id"] is None or t["id"].isdigit()
        assert isinstance(t["selecionavel"], bool) and isinstance(t["impedimentos"], list)
        if t["horario"]:
            assert _HORARIO.search(t["horario"]) or "flex" in t["horario"].lower()
    for t in res["selecionadas"]:
        assert t["carga_horaria"] is None or t["carga_horaria"] > 0


@pytest.mark.parametrize("tipo", list(mo.TIPOS))
async def test_turmas_para_matricula(client, tipo):
    componente = "DIN00047" if mo.TIPOS[tipo].fluxo == "extraordinaria" else None
    res = await mo.turmas_para_matricula(tipo=tipo, componente=componente, atualizar=True)
    _conferir_tela(res, tipo)


async def test_previa_realizar_matricula(client, so_navegacao):
    res = await mo.realizar_matricula(["DIN00047-T01"])
    assert res["matriculado"] is False
    assert "ATO OFICIAL" in res["aviso"]
    p = res["previa"]
    assert p["tipo"] == "regular" and isinstance(p["turmas_solicitadas"], list)
    assert "senha" in p["confirmacao"]
    if res["problemas"]:  # ex.: fora do período ou turma inexistente
        assert res["token_confirmacao"] is None
    else:
        assert res["token_confirmacao"]
    # só navegação: no máximo "Iniciar seleção de turmas" (fora do período, nenhum envio)
    assert len(so_navegacao) <= 1
