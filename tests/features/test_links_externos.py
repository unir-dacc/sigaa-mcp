"""Links úteis externos do portal: parser e ferramenta no FakeSigaa (HTML sintético com a
estrutura real do portal beta; docs/features/links_externos.md)."""

import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import links_externos as le

from ..fake_sigaa import FakeSigaa, make_client
from . import sintetico_consultas as sc

ESPERADOS = [
    ("Biblioteca Digital", "https://biblioteca-digital.exemplo.br/colecoes", "portal"),
    ("Repositório Institucional", le.REPOSITORIO_UNIR, "conhecido"),
    (
        "Regulamento da graduação",
        "https://regulamento.exemplo.br/regulamento_graduacao.pdf",
        "portal",
    ),
    ("Abrir chamado (suporte de TI)", "http://chamados.exemplo.br/sos", "portal"),
    ("Ouvidoria (Fala.BR)", "https://ouvidoria.exemplo.gov.br/Manifestacao", "portal"),
]


def test_parse_links():
    links = le.parse_links(sc.portal(), "sigaa.unir.br")
    assert [(x.titulo, x.url, x.origem) for x in links] == ESPERADOS
    assert all(x.descricao for x in links)
    # links internos do SIGAA (relativos ou do mesmo host) ficam de fora
    html = '<a href="https://sigaa.unir.br/sigaa/x">Interno</a><a href="/sigaa/y">Rel</a>'
    assert le.parse_links(html, "sigaa.unir.br") == []


def test_parse_links_sem_duplicar_e_titulo_original():
    html = (
        '<a href="https://externo.exemplo.br/">Site Externo</a>'
        '<a href="https://externo.exemplo.br">Site Externo de novo</a>'
    )
    (link,) = le.parse_links(html, "sigaa.unir.br")
    assert (link.titulo, link.descricao, link.origem) == ("Site Externo", None, "portal")


async def test_buscar_links_uma_requisicao():
    fake = FakeSigaa(rotas=sc.rotas({}))
    c = make_client(fake)
    links = await le.buscar_links(c)
    assert [x.titulo for x in links] == [e[0] for e in ESPERADOS]
    # login + GET do portal; nenhum clique (POST) além do login
    assert [p for p, _ in fake.posts if "logar" not in p] == []
    assert fake.gets.count(sc.PORTAL_PATH) == 1
    await c.aclose()


async def test_buscar_links_portal_sem_links():
    fake = FakeSigaa(rotas=sc.rotas({}, portal_html="<html><body>" + sc.LOGOFF + "</body></html>"))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="Nenhum link"):
        await le.buscar_links(c)
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=sc.rotas({}))
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("links_externos")
    yield fake
    app.invalidar_cache("links_externos")


async def test_ferramenta(cliente_falso):
    r = await le.links_uteis()
    assert [x["url"] for x in r["links"]] == [e[1] for e in ESPERADOS]
    n = len(cliente_falso.gets)
    await le.links_uteis()  # cache
    assert len(cliente_falso.gets) == n
