"""E2E de fóruns contra o SIGAA REAL: leitura e só a PRÉVIA das escritas (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_foruns.py

Asserções só de formato; nenhum dado pessoal é impresso.
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import foruns as F

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?-04:00)?$")
#: Campos/botões que só aparecem em POSTs de escrita (novo tópico, resposta, seguir...).
ESCRITA_RE = re.compile(
    r"(btnSalvar|cadTopicos|postarmensagens|cmdNovoTopico|cmdResponderNoTopico|"
    r"novoTopicoForum|seguirTopico|toogleSeguirTopico|remover|denMensagens)",
    re.IGNORECASE,
)


@pytest.fixture(autouse=True)
def sem_escrita_real(monkeypatch):
    """Garantia extra: qualquer POST de escrita (ou multipart) falha o teste.

    A leitura também usa ``Navegador.enviar`` (paginação e ordem das mensagens), então só os
    envios com campos de escrita são bloqueados.
    """
    original = Navegador.enviar
    clicar = Navegador.clicar

    async def enviar(self, sub, files=None):
        chaves = " ".join(sub.data)
        if files is not None or ESCRITA_RE.search(chaves):
            raise AssertionError("e2e de fóruns nunca pode publicar no SIGAA")
        return await original(self, sub, files)

    async def clicar_seguro(self, pagina, texto, *, exact=True):
        if "cadastrar" in texto.casefold():
            raise AssertionError("e2e de fóruns nunca abre formulários de escrita")
        return await clicar(self, pagina, texto, exact=exact)

    monkeypatch.setattr(Navegador, "enviar", enviar)
    monkeypatch.setattr(Navegador, "clicar", clicar_seguro)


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
    app.invalidar_cache("foruns:")
    yield c
    app._client = anterior
    app.invalidar_cache("foruns:")
    await c.aclose()


def _autor_ok(autor):
    assert autor is None or (autor and "@" not in autor and not re.search(r"\d{6,}", autor))


def _mensagens_ok(mensagens):
    for m in mensagens:
        _autor_ok(m["autor"])
        assert m["data"] is None or ISO_RE.match(m["data"]), m["data"]
        assert isinstance(m["texto"], str) and isinstance(m["anexo"], bool)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def curso(client):
    r = await F.forum_curso()
    assert "erro" not in r, r.get("erro")
    return r


async def test_forum_curso(curso):
    assert isinstance(curso["mensagens"], list)
    assert curso["total"] is None or curso["total"] >= len(curso["topicos"])
    for i, t in enumerate(curso["topicos"], 1):
        assert t["numero"] == i and t["titulo"]
        _autor_ok(t["autor"])
        assert t["respostas"] is None or t["respostas"] >= 0
        assert t["ultima_postagem"] is None or ISO_RE.match(t["ultima_postagem"])


async def test_ler_topico_curso(curso):
    if not curso["topicos"]:
        pytest.skip("fórum do curso sem tópicos")
    r = await F.ler_topico_curso("#1", limite=5)
    assert "erro" not in r, r.get("erro")
    assert r["topico"] and len(r["mensagens"]) <= 5
    assert isinstance(r["truncado"], bool) and isinstance(r["pode_responder"], bool)
    _mensagens_ok(r["mensagens"])


async def test_previas_curso_nao_publicam(curso):
    r = await F.postar_topico_curso("Teste (não publicar)", "prévia do e2e")
    assert r["publicado"] is False and "confirmar=true" in r["aviso"]
    if not curso["topicos"]:
        pytest.skip("fórum do curso sem tópicos")
    r = await F.responder_topico_curso("#1", "prévia do e2e")
    assert "erro" not in r, r.get("erro")
    assert r["publicado"] is False and isinstance(r["previa"]["aceita_respostas"], bool)
    assert r["previa"]["topico"] and "PÚBLICA" in r["aviso"]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma_com_forum(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas")
    for t in turmas:
        r = await F.foruns_turma(t.codigo)
        assert "erro" not in r, r.get("erro")
        for f in r["foruns"]:
            assert f["titulo"] and isinstance(f["compartilhado"], bool)
            assert f["topicos"] is None or f["topicos"] >= 0
            for campo in ("criado_em", "inicio", "fim", "ultima_mensagem"):
                assert f[campo] is None or ISO_RE.match(f[campo])
        if not r["foruns"]:
            assert r["mensagens"], "lista vazia deve trazer a mensagem do SIGAA"
            continue
        return t.codigo, r
    pytest.skip("nenhuma turma do semestre com fórum")


async def test_topicos_e_mensagens_da_turma(turma_com_forum):
    codigo, _ = turma_com_forum
    r = await F.topicos_forum_turma(codigo, "#1")
    assert "erro" not in r, r.get("erro")
    assert r["forum"]["titulo"] and isinstance(r["pode_criar_topico"], bool)
    for t in r["topicos"]:
        _autor_ok(t["autor"])
        assert t["ultima_postagem"] is None or ISO_RE.match(t["ultima_postagem"])
    previa = await F.postar_topico_turma(codigo, "#1", "Teste (não publicar)", "prévia")
    assert previa["publicado"] is False
    if not r["topicos"]:
        pytest.skip("fórum sem tópicos")
    m = await F.ler_topico_turma(codigo, "#1", "#1", limite=5)
    assert "erro" not in m, m.get("erro")
    _mensagens_ok(m["mensagens"])
    previa = await F.responder_topico_turma(codigo, "#1", "#1", "prévia")
    assert previa["publicado"] is False
