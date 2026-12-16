"""E2E das solicitações da biblioteca contra o SIGAA REAL: consultas e só PRÉVIAS.

uv run --env-file .env pytest -m e2e tests/e2e/test_biblioteca_solicitacoes.py

Nenhuma escrita: as ferramentas de escrita são chamadas só com confirmar=False e a fixture
abaixo faz falhar qualquer POST de escrita (``_escrever``, botões de cadastro/atualização,
"Selecionar" do empréstimo entre bibliotecas, assistente do SIPAC). As buscas (acervo,
autocomplete, filtros) continuam permitidas. Asserções só de formato (nada pessoal).
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import biblioteca_solicitacoes as S

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

URLS_ESCRITA = ("manipulaRequisicaoBiblioteca", "novaSolicitacaoCatalogacao")


def _checar(sub) -> None:
    if any(u in sub.url for u in URLS_ESCRITA):
        raise AssertionError(f"e2e nunca pode enviar para {sub.url}")
    for k, v in sub.data.items():
        if any(m in k for m in S.MARCADORES_ESCRITA):
            raise AssertionError(f"e2e nunca pode enviar o campo de escrita {k}")
        if k.endswith("_selection") and v:
            raise AssertionError("e2e nunca pode selecionar sugestão do perfil DSI")
    if "idTitulo" in sub.data and not any("ClinkView" in k for k in sub.data):
        raise AssertionError("e2e nunca pode clicar em 'Selecionar' (empréstimo entre bibliotecas)")


@pytest.fixture(autouse=True)
def sem_escrita(monkeypatch):
    """Garantia extra: qualquer POST de escrita faz o teste falhar."""
    enviar = Navegador.enviar
    submit = SigaaClient._submit

    async def proibido(*a, **kw):
        raise AssertionError("e2e nunca pode chamar _escrever")

    async def enviar_seguro(self, sub, *args, **kw):
        _checar(sub)
        return await enviar(self, sub, *args, **kw)

    async def submit_seguro(self, sub, *args, **kw):
        _checar(sub)
        return await submit(self, sub, *args, **kw)

    monkeypatch.setattr(S, "_escrever", proibido)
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
    app.invalidar_cache(S.CACHE)
    yield c
    app._client = anterior
    app.invalidar_cache(S.CACHE)
    await c.aclose()


def _previa_sem_execucao(res: dict, chave: str = "enviado") -> None:
    assert res.get(chave) is False, res.get("erro")
    assert isinstance(res["problemas"], list)
    # token só quando não há problemas (a confirmação exige o token da prévia); o aviso diz
    # como confirmar ou manda corrigir os problemas
    assert bool(res["token_confirmacao"]) == (not res["problemas"])
    esperado = "corrija-os" if res["problemas"] else "confirmar=true"
    assert esperado in res["aviso"]


async def test_interesses_dsi(client):
    res = await S.interesses_dsi()
    assert "erro" not in res, res.get("erro")
    if res["perfil"] is None:
        assert res["mensagens"], "sem perfil, o SIGAA deveria explicar o motivo"
        return
    p = res["perfil"]
    assert isinstance(p["assuntos"], list) and isinstance(p["autores"], list)
    assert isinstance(p["todas_as_bibliotecas"], bool)
    assert p["todas_as_bibliotecas"] or p["bibliotecas"]
    assert len(res["bibliotecas_disponiveis"]) > 1 and res["areas_conhecimento"]


async def test_cadastrar_interesse_dsi_so_previa(client):
    res = await S.cadastrar_interesse_dsi(assuntos=["Computação", "zzqxwvkj"])
    if "erro" in res:  # conta sem cadastro na biblioteca
        assert res["erro"] and "previa" not in res
        return
    assert res["executado"] is False
    _previa_sem_execucao(res, "executado")
    previa = res["previa"]
    resultante = previa["perfil_resultante"]["assuntos"]
    assert any(S._norm(a) == "computacao" for a in resultante)  # incluído ou já existente
    assert any("zzqxwvkj" in p for p in res["problemas"])  # termo inexistente no catálogo


async def test_minhas_fichas_catalograficas(client):
    res = await S.minhas_fichas_catalograficas()
    assert "erro" not in res, res.get("erro")
    assert res["total"] == len(res["solicitacoes"])
    if not res["solicitacoes"]:
        assert res["mensagens"]
    for s in res["solicitacoes"]:
        assert isinstance(s, dict) and s


async def test_solicitar_ficha_so_previa(client):
    res = await S.solicitar_ficha_catalografica(
        biblioteca="Biblioteca Porto Velho",
        tipo_obra="Monografia",
        titulo="Trabalho fictício de teste",
        paginas=10,
        orientadores=["Prof. Dr. Orientador Ficticio"],
        palavras_chave=["teste", "ficticio", "exemplo"],
    )
    if "previa" not in res:  # conta sem cadastro na biblioteca
        assert res["erro"]
        return
    _previa_sem_execucao(res)
    assert any("Arquivo do Trabalho" in p for p in res["problemas"])
    campos = res["previa"]["campos"]
    assert campos["Biblioteca de Envio da Solicitação"] == "Biblioteca Porto Velho"
    assert campos["Nº de Páginas"] == "10f"
    assert re.fullmatch(r"\d{4}", campos["Ano"])


async def test_emprestimos_entre_bibliotecas(client):
    res = await S.emprestimos_entre_bibliotecas()
    assert "erro" not in res, res.get("erro")
    assert res["situacao"] == "todos" and res["total"] == len(res["solicitacoes"])
    if not res["solicitacoes"]:
        assert res["mensagens"]


async def test_solicitar_emprestimo_entre_bibliotecas_so_previa(client):
    res = await S.solicitar_emprestimo_entre_bibliotecas("algoritmos")
    if "previa" not in res:
        assert res["erro"]
        return
    _previa_sem_execucao(res)
    if res["previa"]["titulo"] is None:
        ids = re.findall(r"id_titulo=(\d+)", " ".join(res["problemas"]))
        assert ids, res["problemas"]
        res = await S.solicitar_emprestimo_entre_bibliotecas("algoritmos", id_titulo=ids[0])
        _previa_sem_execucao(res)
    titulo = res["previa"]["titulo"]
    assert titulo["titulo"] and titulo["id_titulo"]
    for ex in res["previa"]["exemplares_por_biblioteca"]:
        assert ex["biblioteca"] and ex["total"] >= ex["disponiveis"] >= 0


async def test_solicitacoes_compra_livros(client):
    res = await S.solicitacoes_compra_livros()
    assert "erro" not in res, res.get("erro")
    for chave in ("requisicoes", "compartilhadas", "livros_atendidos", "mensagens"):
        assert isinstance(res[chave], list)
    assert not any("reiniciado" in m for m in res["mensagens"])
    texto = str(res)
    assert "passaporte" not in texto and "login=" not in texto


async def test_solicitar_compra_livro_so_previa(client):
    res = await S.solicitar_compra_livro("Livro fictício de teste", "Autor Ficticio")
    _previa_sem_execucao(res)
    assert res["problemas"] == []
    assert res["previa"]["livro"]["titulo"] == "Livro fictício de teste"
    assert res["previa"]["requisicoes_existentes"] >= 0
