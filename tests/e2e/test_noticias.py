"""E2E de notícias contra o SIGAA REAL (somente leitura, asserções só de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_noticias.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp import parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import noticias as nt

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

CODIGO_RE = re.compile(r"^[A-Z]{2,5}\d{3,6}$")
DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}( \d{2}:\d{2})?$")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    yield c
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turmas(client):
    return parsers.parse_turmas_portal(await client.html_portal())


def _checa_noticia(n: dict) -> None:
    assert set(n) >= {"turma", "titulo", "data", "texto", "anexo"}
    assert CODIGO_RE.match(n["turma"]), n["turma"]
    assert n["titulo"]
    assert n["data"] is None or DATA_RE.match(n["data"]), "data em formato inesperado"
    assert n["texto"] is None or isinstance(n["texto"], str)


async def test_listar_noticias(client, turmas):
    if not turmas:
        pytest.skip("conta sem turmas")
    r = await nt.noticias_turma(client, turmas[0].codigo)
    assert r["turma"] == turmas[0].codigo
    assert isinstance(r["total"], int) and r["total"] >= len(r["noticias"])
    assert len(r["noticias"]) <= nt.LIMITE_POR_TURMA
    if r["noticias"]:
        for n in r["noticias"]:
            _checa_noticia(n)
        assert any(n["texto"] for n in r["noticias"]), "nenhum texto completo obtido"
    else:
        assert r["mensagens"], "sem notícias e sem mensagem explicativa"


#: Máximo de turmas (atuais e anteriores, das mais recentes) abertas procurando notícias.
LIMITE_BUSCA = 16


def _tem_noticias(html: str) -> bool:
    """Bloco lateral 'Notícias' da turma virtual com itens (sem "Não há notícias...")."""
    tv = parsers.parse_turma_virtual(html)
    bloco = next((b for b in tv.blocos if b.titulo.casefold().startswith("notícia")), None)
    return bool(bloco and bloco.itens) and not any("não há" in i.casefold() for i in bloco.itens)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma_com_noticias(client):
    """Primeira turma (atual ou de semestre anterior) com notícias: (código, período)."""
    lista = parsers.parse_turmas_anteriores(
        (await _get(client, "/sigaa/portais/discente/turmas.jsf")).text
    )
    for t in lista[:LIMITE_BUSCA]:
        if _tem_noticias(await client.html_turma(t.codigo, t.periodo)):
            return t.codigo, t.periodo
    pytest.skip(f"nenhuma notícia nas {LIMITE_BUSCA} turmas mais recentes")


async def _get(client, url):
    async with client.navegar() as nav:
        return await nav.get(url)


async def test_listar_noticias_turma_com_noticias(client, turma_com_noticias):
    """Fluxo completo lista -> detalhe (texto completo) numa turma real com notícias,
    aberta pelo período (turmas antigas vêm de "Ver turmas anteriores")."""
    codigo, periodo = turma_com_noticias
    r = await nt.noticias_turma(client, codigo, periodo)
    assert r["total"] >= 1 and r["noticias"], r["mensagens"]
    for n in r["noticias"]:
        _checa_noticia(n)
        assert n["texto"], "texto completo da notícia não obtido"
        assert not n["texto"].casefold().startswith("texto:")
        assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}", n["data"]), "data sem hora"
    datas = [nt.data_ordenavel(n["data"]) for n in r["noticias"]]
    assert datas == sorted(datas, reverse=True)


async def test_noticias_recentes(client, turmas):
    r = await nt.noticias_todas_turmas(client)
    assert r["turmas"] == [t.codigo for t in turmas]
    assert len(r["noticias"]) <= nt.LIMITE_RECENTES
    for n in r["noticias"]:
        _checa_noticia(n)
    datas = [nt.data_ordenavel(n["data"]) for n in r["noticias"]]
    assert datas == sorted(datas, reverse=True)
    if not r["noticias"]:
        assert r["mensagens"]
