"""Notícias da turma virtual: parsers (HTML sintético) e navegação (FakeSigaa)."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import noticias as nt

from ..fake_sigaa import FakeSigaa, make_client

# --------------------------------------------------------------------------- HTML sintético
# Mesma estrutura de /sigaa/ava/NoticiaTurma/{listar,mostrar}.jsf (SIGAA v4.19); conteúdo
# fictício. Ids j_id_jsp_* são inventados.

MENU = """
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="{vs}">
  <div class="itemMenu"><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('formMenu'),{{'formMenu:j_id_jsp_333_70':'formMenu:j_id_jsp_333_70'}},'');}}return false">Notícias</a></div>
  <div class="itemMenu"><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('formMenu'),{{'formMenu:j_id_jsp_333_71':'formMenu:j_id_jsp_333_71'}},'');}}return false">Frequência</a></div>
</form>
"""

AVISO = """
<div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às 22:00 para fins
de atualização de funcionalidades.</li></ul></div>
"""


def pagina(conteudo: str, vs: str = "j_id5") -> str:
    return (
        '<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
        + MENU.format(vs=vs)
        + '<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">'
        + conteudo
        + "</div></div></body></html>"
    )


def _linha(i: int, id_: str, titulo: str, data: str, classe: str) -> str:
    sufixo = "" if i == 0 else f"j_id_{i}"
    chave = f"j_id_jsp_444_296:j_id_jsp_444_299{sufixo}"
    return f"""
    <tr class="{classe}">
      <td class="first">{titulo}</td>
      <td class="width75">{data}</td>
      <td class="icon"><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('j_id_jsp_444_296'),{{'{chave}':'{chave}','id':'{id_}'}},'');}}return false"><img src="/sigaa/ava/img/zoom.png" title="Visualizar"/></a></td>
    </tr>"""


def lista_html(itens: list[tuple[str, str, str]], aviso: bool = False) -> str:
    linhas = "".join(
        _linha(i, id_, t, d, "even" if i % 2 == 0 else "odd") for i, (id_, t, d) in enumerate(itens)
    )
    return pagina(
        (AVISO if aviso else "")
        + f"""
<form id="j_id_jsp_444_296" name="j_id_jsp_444_296" method="post"
      action="/sigaa/ava/NoticiaTurma/listar.jsf" enctype="application/x-www-form-urlencoded">
  <input type="hidden" name="j_id_jsp_444_296" value="j_id_jsp_444_296"/>
  <fieldset>
    <legend>Notícias</legend>
    <div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
    <table class="listing">
      <thead><tr><th><p align="left">Título</p></th><th>Data</th><th></th></tr></thead>
      <tbody>{linhas}</tbody>
    </table>
  </fieldset>
  <input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id6"/>
</form>""",
        vs="j_id6",
    )


LISTA_VAZIA = pagina(
    AVISO
    + """
<form id="j_id_jsp_444_295" name="j_id_jsp_444_295" method="post"
      action="/sigaa/ava/NoticiaTurma/listar.jsf" enctype="application/x-www-form-urlencoded">
  <input type="hidden" name="j_id_jsp_444_295" value="j_id_jsp_444_295"/>
  <fieldset>
    <legend>Notícias</legend>
    <p class="empty-listing">Nenhum item foi encontrado</p>
  </fieldset>
  <input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id4"/>
</form>"""
)


def detalhe_html(id_: str, titulo: str, data: str, texto: str, anexo: bool = False) -> str:
    li_anexo = (
        """<li><label>Anexo:</label><span style="padding-left:20px;">
        <a href="/sigaa/verArquivo?idArquivo=1&key=abc" target="_blank" rel="external">
        roteiro.pdf</a></span></li>"""
        if anexo
        else ""
    )
    return pagina(
        f"""
<form id="j_id_jsp_555_296" name="j_id_jsp_555_296" method="post"
      action="/sigaa/ava/NoticiaTurma/mostrar.jsf" enctype="application/x-www-form-urlencoded">
  <input type="hidden" name="j_id_jsp_555_296" value="j_id_jsp_555_296"/>
  <fieldset>
    <legend>Visualização de Notícia</legend>
    <ul class="form">
      <li><label>Título:</label><span style="padding-left:20px;">{titulo}</span></li>
      <li><label>Data:</label><span style="padding-left:20px;">{data}</span></li>
      <li><table><tr><th style="padding-left:90px;vertical-align:top;">Texto: </th>
        <td class="conteudoNoticia"><div style="padding-left:20px;">{texto}</div></td>
      </tr></table></li>
      {li_anexo}
    </ul>
    <div class="botoes-show" align="center">
      <input type="hidden" name="id" value="{id_}"/>
      <input type="submit" name="j_id_jsp_555_296:j_id_jsp_555_301" value="&lt;&lt; Voltar"/>
    </div>
  </fieldset>
  <input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id7"/>
</form>""",
        vs="j_id7",
    )


TURMA = pagina('<div class="topico-aula"><div class="titulo">Aula 1</div></div>')

# Notícias fictícias por turma (frontEndIdTurma do fixtures.PORTAL)
NOTICIAS = {
    "AAAA1111": [
        ("101", "Aula cancelada", "02/09/2026", "02/09/2026 08:15", "<p>Sem aula <b>hoje</b>.</p>"),
        ("102", "Prova remarcada", "10/11/2026", "10/11/2026 19:40", "<p>Nova data: 20/11.</p>"),
        (
            "103",
            "Boas-vindas",
            "05/08/2026",
            "05/08/2026 10:00",
            "<p>Olá, turma!</p><p>Bem-vindos.</p>",
        ),
    ],
    "BBBB2222": [
        ("201", "Material novo", "01/12/2026", "01/12/2026 07:30", "<p>Slides no SIGAA.</p>"),
    ],
}


class Rotas:
    """Rotas do FakeSigaa para turma > Notícias > Visualizar."""

    def __init__(self, noticias=NOTICIAS, falhas_detalhe: int = 0):
        self.noticias = noticias
        self.turma = None
        self.falhas_detalhe = falhas_detalhe
        self.detalhes_abertos: list[str] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method != "POST":
            return None
        if path.endswith("/discente.jsf") and "frontEndIdTurma" in dados:
            self.turma = dados["frontEndIdTurma"]
            return httpx.Response(200, text=TURMA)
        if dados.get("formMenu:j_id_jsp_333_70"):
            itens = self.noticias.get(self.turma, [])
            if not itens:
                return httpx.Response(200, text=LISTA_VAZIA)
            return httpx.Response(200, text=lista_html([(i, t, d) for i, t, d, _, _ in itens]))
        if path == "/sigaa/ava/NoticiaTurma/listar.jsf" and "id" in dados:
            assert dados["javax.faces.ViewState"] == "j_id6"
            if self.falhas_detalhe:
                self.falhas_detalhe -= 1
                return httpx.Response(200, text=TURMA)  # resposta inesperada
            self.detalhes_abertos.append(dados["id"])
            for id_, titulo, _, data, texto in self.noticias[self.turma]:
                if id_ == dados["id"]:
                    return httpx.Response(
                        200, text=detalhe_html(id_, titulo, data, texto, anexo=id_ == "102")
                    )
        return None


# --------------------------------------------------------------------------- unitários


def test_parse_lista():
    html = lista_html([("1", "Primeira", "01/09/2026"), ("2", "Segunda", "15/09/2026")])
    lista = nt.parse_lista_noticias(html)
    assert [(i.titulo, i.data) for i in lista.itens] == [
        ("Primeira", "01/09/2026"),
        ("Segunda", "15/09/2026"),
    ]
    assert lista.itens[1].link is not None
    assert "'id':'2'" in lista.itens[1].link["onclick"]
    assert lista.mensagens == []


def test_parse_lista_vazia():
    lista = nt.parse_lista_noticias(LISTA_VAZIA)
    assert lista.itens == []
    assert "Nenhum item foi encontrado" in lista.mensagens


def test_parse_lista_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        nt.parse_lista_noticias(TURMA)


def test_parse_detalhe():
    d = nt.parse_detalhe_noticia(
        detalhe_html("9", "Aviso", "03/10/2026 14:51", "<p>Linha 1</p><p>Linha <b>2</b></p>")
    )
    assert d.titulo == "Aviso"
    assert d.data == "03/10/2026 14:51"
    assert d.texto == "Linha 1\nLinha\n2"
    assert d.anexo is None


def test_parse_detalhe_com_anexo():
    d = nt.parse_detalhe_noticia(detalhe_html("9", "A", "03/10/2026 14:51", "x", anexo=True))
    assert d.anexo.texto == "roteiro.pdf"
    assert d.anexo.url.startswith("/sigaa/verArquivo")


def test_parse_detalhe_outra_pagina():
    assert nt.parse_detalhe_noticia(TURMA) is None


def test_ordenacao_por_data():
    itens = [
        nt.ItemNoticia("a", "01/09/2026"),
        nt.ItemNoticia("b", "15/09/2026 08:00"),
        nt.ItemNoticia("c", None),
        nt.ItemNoticia("d", "15/09/2026 09:00"),
    ]
    assert [i.titulo for i in nt.mais_recentes(itens, 3)] == ["d", "b", "a"]


# --------------------------------------------------------------------------- integração


async def test_listar_noticias_turma():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await nt.noticias_turma(c, "TST00001")
    assert r["turma"] == "TST00001"
    assert r["total"] == 3
    assert [n["titulo"] for n in r["noticias"]] == [
        "Prova remarcada",
        "Aula cancelada",
        "Boas-vindas",
    ]
    primeira = r["noticias"][0]
    assert primeira["data"] == "10/11/2026 19:40"
    assert primeira["texto"] == "Nova data: 20/11."
    assert primeira["anexo"]["texto"] == "roteiro.pdf"
    assert r["noticias"][2]["texto"] == "Olá, turma!\nBem-vindos."
    assert rotas.detalhes_abertos == ["102", "101", "103"]
    assert r["mensagens"] == []
    await c.aclose()


async def test_listar_noticias_turma_antiga_com_periodo(monkeypatch):
    """Turma de outro semestre: abre por "Ver turmas anteriores" (POST em turmas.jsf)."""
    rotas = Rotas(noticias={"ID10B": NOTICIAS["BBBB2222"]})

    def turma_antiga(req, dados):
        if req.url.path == "/sigaa/portais/discente/turmas.jsf" and "frontEndIdTurma" in dados:
            rotas.turma = dados["frontEndIdTurma"]
            return httpx.Response(200, text=TURMA)

    fake = FakeSigaa(rotas=[turma_antiga, rotas])
    c = make_client(fake)
    monkeypatch.setattr(nt, "get_client", lambda: c)
    app.invalidar_cache("noticias:")
    r = await nt.listar_noticias("TST00010", periodo="2024.1")
    assert [n["titulo"] for n in r["noticias"]] == ["Material novo"]
    assert r["noticias"][0]["texto"] == "Slides no SIGAA."
    assert rotas.detalhes_abertos == ["201"]
    assert "noticias:tst00010:2024.1" in app._cache  # cache separado por período
    r = await nt.listar_noticias("TST00010")  # cursada em dois períodos: pede o período
    assert "erro" in r and "informe o período" in r["erro"]
    app.invalidar_cache("noticias:")
    await c.aclose()


async def test_listar_noticias_vazia():
    c = make_client(FakeSigaa(rotas=[Rotas(noticias={})]))
    r = await nt.noticias_turma(c, "TST00001")
    assert r["noticias"] == []
    assert r["total"] == 0
    # o aviso global de reinício é descartado; fica a mensagem da lista vazia
    assert r["mensagens"] == ["Nenhum item foi encontrado"]
    await c.aclose()


async def test_limite_de_noticias_abertas(monkeypatch):
    monkeypatch.setattr(nt, "LIMITE_POR_TURMA", 2)
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await nt.noticias_turma(c, "TST00001")
    assert len(r["noticias"]) == 2
    assert r["total"] == 3
    assert rotas.detalhes_abertos == ["102", "101"]
    assert any("2 notícias mais recentes de 3" in m for m in r["mensagens"])
    await c.aclose()


async def test_detalhe_reabre_lista_se_resposta_inesperada():
    rotas = Rotas(falhas_detalhe=1)
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    r = await nt.noticias_turma(c, "TST00001")
    assert [n["texto"] is not None for n in r["noticias"]] == [True, True, True]
    assert rotas.detalhes_abertos == ["102", "101", "103"]
    await c.aclose()


async def test_noticias_recentes_varias_turmas():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await nt.noticias_todas_turmas(c)
    assert r["turmas"] == ["TST00001", "TST00002"]
    assert [(n["turma"], n["titulo"]) for n in r["noticias"]] == [
        ("TST00002", "Material novo"),
        ("TST00001", "Prova remarcada"),
        ("TST00001", "Aula cancelada"),
        ("TST00001", "Boas-vindas"),
    ]
    assert r["noticias"][0]["disciplina"] == "Outra Disciplina"
    assert r["noticias"][0]["texto"] == "Slides no SIGAA."
    assert r["mensagens"] == []
    await c.aclose()


async def test_noticias_recentes_sem_noticias():
    c = make_client(FakeSigaa(rotas=[Rotas(noticias={})]))
    r = await nt.noticias_todas_turmas(c)
    assert r["noticias"] == []
    assert r["mensagens"] == ["Nenhuma notícia nas turmas do semestre."]
    await c.aclose()


async def test_ferramentas_registradas_e_erro_amigavel(monkeypatch):
    from sigaa_mcp import app

    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=[Rotas()])))
    app.invalidar_cache("noticias")
    r = await nt.listar_noticias("NAO_EXISTE", atualizar=True)
    assert "erro" in r and "não encontrada" in r["erro"]
    r = await nt.listar_noticias("TST00002", atualizar=True)
    assert r["noticias"][0]["titulo"] == "Material novo"
    nomes = {t.name for t in await app.mcp.list_tools()}
    assert {"listar_noticias", "noticias_recentes"} <= nomes
    app.invalidar_cache("noticias")
