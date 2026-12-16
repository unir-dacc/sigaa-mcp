"""E2E de Atividades de Campo contra o SIGAA REAL: busca (somente leitura) e só a PRÉVIA da
inscrição (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_atividades_campo.py

A busca envia o formulário "Buscar" (``Navegador.enviar``), então ``proibir_envio`` não serve
aqui; em vez dele, a fixture ``sem_inscricao_real`` bloqueia especificamente a inscrição em três
camadas: as funções de inscrição do módulo, cliques em links de inscrição e qualquer POST com
botão de confirmação/inscrição ou para fora da página de busca. Asserções só de formato.
"""

import os
import re
from urllib.parse import urlparse

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import atividades_campo as A

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: Únicos destinos de POST permitidos: menu do portal e a página de busca (Buscar/Visualizar).
DESTINOS_OK = {
    "/sigaa/portais/discente/beta/discente.jsf",
    "/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf",
}
BOTAO_PROIBIDO = re.compile(r"confirm|inscrev|inscri", re.IGNORECASE)


@pytest.fixture(autouse=True)
def sem_inscricao_real(monkeypatch):
    """Garantia extra: qualquer tentativa de inscrição faz o teste falhar (nada é enviado)."""
    tentativas: list[str] = []

    async def proibido(*args, **kw):
        tentativas.append("inscricao")
        raise AssertionError("e2e nunca pode inscrever em atividade de campo")

    monkeypatch.setattr(A, "_clicar_inscricao", proibido)
    monkeypatch.setattr(A, "_enviar_inscricao", proibido)

    clicar_link = Navegador.clicar_link
    submit = SigaaClient._submit

    async def clicar_link_seguro(self, pagina, link, **kw):
        if A._LINK_INSCRICAO.search(A._norm(A._rotulo_link(link))):
            tentativas.append("link")
            raise AssertionError("e2e nunca pode clicar no link de inscrição")
        return await clicar_link(self, pagina, link, **kw)

    async def submit_seguro(self, sub, *args, **kw):
        if urlparse(sub.url).path not in DESTINOS_OK:
            tentativas.append(sub.url)
            raise AssertionError(f"e2e de atividades de campo não pode enviar para {sub.url}")
        if any(BOTAO_PROIBIDO.search(v or "") for v in sub.data.values()):
            tentativas.append(sub.url)
            raise AssertionError("e2e nunca pode acionar botão de confirmação/inscrição")
        return await submit(self, sub, *args, **kw)

    monkeypatch.setattr(Navegador, "clicar_link", clicar_link_seguro)
    monkeypatch.setattr(SigaaClient, "_submit", submit_seguro)
    yield tentativas
    assert tentativas == []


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
    app.invalidar_cache(A.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(A.CACHE)
    await c.aclose()


def _checar_formato(res: dict) -> None:
    assert "erro" not in res, res.get("erro")
    assert isinstance(res["atividades"], list) and res["total"] == len(res["atividades"])
    assert isinstance(res["mensagens"], list)
    if not res["atividades"]:
        assert res["mensagens"], "lista vazia sem mensagem do SIGAA"
    for a in res["atividades"]:
        assert a["titulo"] and isinstance(a["indice"], int)
        assert isinstance(a["aceita_inscricao"], bool)
        assert a["inscrito"] in {True, None}
        for campo in ("inicio", "fim"):
            assert a[campo] is None or ISO_RE.match(a[campo])


async def test_buscar_sem_filtros(client):
    res = await A.buscar_atividades_campo(atualizar=True)
    _checar_formato(res)
    disp = res["filtros_disponiveis"]
    assert len(disp["filtros"]) == 5, disp["filtros"]
    for t in disp["turmas"]:
        assert t["valor"] and t["rotulo"]


async def test_buscar_com_filtros(client):
    base = await A.buscar_atividades_campo()
    turmas = base["filtros_disponiveis"]["turmas"]
    res = await A.buscar_atividades_campo(
        titulo="a",
        data_inicio="2015-01-01",
        data_fim="2030-12-31",
        turma=turmas[0]["rotulo"] if turmas else None,
        publico_geral=False,
        apenas_inscricoes_abertas=True,
        atualizar=True,
    )
    _checar_formato(res)
    assert res["filtros_aplicados"]["data_inicio"] == "01/01/2015"
    assert res["filtros_aplicados"]["apenas_inscricoes_abertas"] is True


async def test_previa_inscricao_sem_confirmar(client):
    res = await A.buscar_atividades_campo()
    abertas = [a for a in res["atividades"] if a["aceita_inscricao"]]
    if not abertas:
        # sem atividades no SIGAA: a prévia precisa falhar de forma legível, sem inscrever
        out = await A.inscrever_atividade_campo("atividade inexistente e2e")
        assert "não encontrada" in out["erro"], out
        return
    alvo = abertas[0]
    out = await A.inscrever_atividade_campo(alvo["id"] or alvo["titulo"])  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["inscrito"] is False and "confirmar=true" in out["aviso"]
    p = out["previa"]
    assert p["atividade"] == alvo["titulo"] and "NÃO pode ser desfeita" in p["compromisso"]
    assert isinstance(p["requisitos_e_termos"], list)
