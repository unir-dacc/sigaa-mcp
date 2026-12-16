"""Materiais extras (Conteúdo/Página web, Referências, Vídeos): parsers com HTML sintético
(estrutura copiada do SIGAA v4.19 e dos JSPs públicos) e navegação contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import materiais_extras as me

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client

AVISO_GLOBAL = (
    '<div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às 22:00 para '
    "fins de atualização de funcionalidades.</li></ul></div>"
)


def _jsf(form: str, jid: str, id_: str, target: str = "") -> str:
    return (
        "if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('" + form + "'),{'"
        f"{form}:{jid}':'{form}:{jid}','id':'{id_}'}},'{target}');}}return false"
    )


def _pagina(corpo: str) -> str:
    """Página interna da turma virtual: cabeçalho, menu lateral (formMenu) e #conteudo."""
    topo = fx.turma_virtual().split('<div id="conteudo">')[0]
    return f"""{topo}
<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">
{AVISO_GLOBAL}
{corpo}
</div></div></body></html>"""


def _icone(form: str, jid: str, id_: str) -> str:
    return (
        f'<a href="#" onclick="{_jsf(form, jid, id_)}" title="Visualizar">'
        '<img src="/sigaa/ava/img/zoom.png"/></a>'
    )


CONTEUDOS = _pagina(f"""
<form action="/sigaa/ava/ConteudoTurma/listar.jsf" id="j_id_jsp_5_295" method="post"
      name="j_id_jsp_5_295">
<input name="j_id_jsp_5_295" type="hidden" value="j_id_jsp_5_295"/>
<fieldset><legend>Conteúdos</legend>
<div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
<table class="listing">
<thead><tr><th style="text-align: left">Titulo</th><th>Criado em</th><th></th></tr></thead>
<tbody>
<tr class="even"><td class="first">Página da Unidade 1</td><td class="width90">05/08/2030</td>
  <td class="icon">{_icone("j_id_jsp_5_295", "j_id_jsp_5_297", "101")}</td></tr>
<tr class="odd"><td class="first">Roteiro do laboratório</td><td class="width90">12/08/2030</td>
  <td class="icon">{_icone("j_id_jsp_5_295", "j_id_jsp_5_297", "102")}</td></tr>
</tbody></table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</fieldset></form>""")

CONTEUDO_101 = _pagina("""
<form action="/sigaa/ava/ConteudoTurma/mostrar.jsf" id="j_id_jsp_6_295" method="post">
<fieldset><legend>Visualização de Conteúdo</legend>
<table class="formAva">
  <tr><th>Título:</th><td>Página da Unidade 1</td></tr>
  <tr><th style="vertical-align:top;">Conteúdo:</th><td><p>Leia o <b>capítulo 2</b>.</p>
    <ul><li>Exercício A</li><li>Exercício B</li></ul></td></tr>
  <tr><th style="width:120px;">Data Cadastro:</th><td>05/08/2030</td></tr>
</table>
<div class="botoes-show" align="center"><input type="hidden" name="id" value="101"/>
<input value="&lt;&lt; Voltar" type="button" onClick="history.go(-1)"/></div>
</fieldset></form>""")

CONTEUDO_102 = CONTEUDO_101.replace("Página da Unidade 1", "Roteiro do laboratório").replace(
    "05/08/2030", "12/08/2030"
)

VAZIO_CONTEUDOS = _pagina("""
<form action="/sigaa/ava/ConteudoTurma/listar.jsf" id="j_id_jsp_5_295" method="post">
<fieldset><legend>Conteúdos</legend>
<p class="empty-listing">Nenhum item foi encontrado</p></fieldset></form>""")

REFERENCIAS = _pagina(f"""
<form action="/sigaa/ava/IndicacaoReferencia/listar.jsf" id="j_id_jsp_7_295" method="post"
      name="j_id_jsp_7_295">
<input name="j_id_jsp_7_295" type="hidden" value="j_id_jsp_7_295"/>
<fieldset><legend>Referências</legend>
<div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
<table class="listing">
<thead><tr><th><p align="left">Nome</p></th><th><p align="left">Tipo</p></th>
  <th><p align="left">URL</p></th><th><p align="left">Tópico de Aula</p></th><th></th></tr></thead>
<tbody>
<tr class="even"><td class="first">Planilha dos grupos</td>
  <td class="width75"><p align="left">Site</p></td>
  <td><div id="imgUrl201" style="position:absolute;float:left;display:none"></div>
    <a href="https://example.org/planilha" onmouseout="esconderUrl(201,this,event);"
       onmouseover="mostrarUrl(201,this,event);" target="_blank">https://example.org/planilha</a></td>
  <td style="width:30%"><p align="left">Unidade 1 (3 aulas)</p></td>
  <td class="icon">{_icone("j_id_jsp_7_295", "j_id_jsp_7_298", "201")}</td></tr>
<tr class="odd"><td class="first">Livro Fictício de Algoritmos</td>
  <td class="width75"><p align="left">Livro</p></td>
  <td><div id="imgUrl202" style="position:absolute;float:left;display:none"></div>
    <a href="http://" target="_blank"></a></td>
  <td style="width:30%"><p align="left"></p></td>
  <td class="icon">{_icone("j_id_jsp_7_295", "j_id_jsp_7_298", "202")}</td></tr>
<tr class="even"><td class="first">Artigo Fictício</td>
  <td class="width75"><p align="left">Artigo</p></td>
  <td><a href="http://" target="_blank"></a></td><td><p align="left"></p></td>
  <td class="icon">{_icone("j_id_jsp_7_295", "j_id_jsp_7_298", "203")}</td></tr>
</tbody></table></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id6"/>
</form>""")


def _linha_ref(rotulo: str, valor: str) -> str:
    return (
        f'<tr><th style="width:130px;"><b>{rotulo}:</b></th><td style="vertical-align:top;">'
        f'<span style="padding-left:20px;">{valor}</span></td></tr>'
    )


def _exemplar(n: int, situacao: str, cor: str) -> str:
    return (
        f'<tr><td><span id="f:biblioteca{n}">Biblioteca Central Fictícia</span></td>'
        f"<td><span>L00000{n}</span></td><td><span>Livro</span></td>"
        f"<td><span>Acervo Circulante</span></td><td><span>REGULAR</span></td>"
        f'<td style="color:{cor};"><span>{situacao}</span></td></tr>'
    )


def _detalhe_ref(linhas: str, extra: str = "") -> str:
    return _pagina(f"""
<form action="/sigaa/ava/IndicacaoReferencia/mostrar.jsf" id="j_id_jsp_8_295" method="post">
<fieldset><legend>Visualização de Referência</legend>
<table>{linhas}</table>
<ul class="form">{extra}</ul>
<div align="center" class="botoes-show"><input name="id" type="hidden" value="1"/>
<input name="j_id_jsp_8_295:j_id_jsp_8_313" type="submit" value="&lt;&lt; Voltar"/></div>
</fieldset></form>""")


REF_SITE = _detalhe_ref(
    _linha_ref("Descrição", "Planilha dos grupos")
    + _linha_ref("Tipo", "Site")
    + _linha_ref("URL", '<a href="https://example.org/planilha">https://example.org/planilha</a>')
    + _linha_ref("Detalhes", "<div>Escolha seu grupo até sexta.</div>")
    + _linha_ref("Tópico de Aula", "Unidade 1 (3 aulas)")
)

REF_LIVRO = _detalhe_ref(
    _linha_ref("Descrição", "Livro Fictício de Algoritmos")
    + _linha_ref("Tipo", "Livro")
    + _linha_ref("URL", '<a href="http://" target="_blank"></a>')
    + _linha_ref("Detalhes", "<div></div>"),
    """
<li><table class="formulario" style="width:80%;"><caption>Livro</caption><tbody><tr><td>
<table class="subformulario" style="width:100%;"><caption>Informações:</caption><tbody><tr><td>
<table style="border: 1px solid #666666;width:100%;">
<thead><tr><th><p align="left">Autor</p></th><th><p align="left">Título</p></th>
<th><p align="left">Edição</p></th><th><p align="left">Ano</p></th>
<th><p align="left">Qtd</p></th></tr></thead>
<tbody><tr><td><span id="f:autor"> Autor Fictício, A. </span></td>
<td><span id="f:titulo">Algoritmos Fictícios</span></td><td><span id="f:edicao">3. ed.</span></td>
<td><span id="f:ano">2001.</span></td><td><span id="f:quantidade">3</span></td></tr></tbody>
</table></td></tr></tbody></table>
<tr><td><table class="subformulario" style="width:100%;"><caption>Exemplares Disponíveis:</caption>
<tbody><tr><td><table style="border: 1px solid #666666;width:100%;">
<thead><tr><th><p align="left">Biblioteca</p></th><th><p align="left">Código de Barras</p></th>
<th><p align="left">Tipo Material</p></th><th><p align="left">Coleção</p></th>
<th><p align="left">Status</p></th><th><p align="left">Situação</p></th></tr></thead>
<tbody>"""
    + _exemplar(1, "Disponível", "green")
    + _exemplar(2, "Disponível", "green")
    + _exemplar(3, "Emprestado 10/09/2030 23:59", "red")
    + """</tbody></table></td></tr></tbody></table></td></tr>
</td></tr></tbody></table></li>""",
)

REF_ARTIGO = _detalhe_ref(
    _linha_ref("Descrição", "Artigo Fictício")
    + _linha_ref("Tipo", "Artigo")
    + '<tr><th><b>Autor:</b></th><td><div style="padding-left:20px;">Autora, B.</div></td></tr>'
    + '<tr><th><b>Ano:</b></th><td><div style="padding-left:20px;">2019</div></td></tr>'
    + _linha_ref("URL", '<a href="http://" target="_blank"></a>')
    + _linha_ref("Detalhes", "<div>Revista Fictícia, v. 2.</div>")
)


def _icone_video(id_: str) -> str:
    oc = _jsf("formAva", "j_id_jsp_9_300", id_, "_blank")
    return (
        f'<a href="#" onclick="{oc}"><img src="/sigaa/img/view.gif" '
        'style="overflow: visible;" title="Visualizar Vídeo"/></a>'
    )


VIDEOS = _pagina(f"""
<form action="/sigaa/ava/VideoTurma/listar_discente.jsf" id="formAva" method="post" name="formAva">
<input name="formAva" type="hidden" value="formAva"/>
<fieldset><legend>Vídeos</legend>
<div class="infoAltRem" style="width:80%;"><img src="/sigaa/img/view.gif"/>: Visualizar vídeo</div>
<table class="listing" style="width:80%;">
<thead><tr><th style="text-align:left;" width="30%">Título</th>
  <th style="text-align:left;">Descrição</th><th width="20">&nbsp;</th></tr></thead>
<tbody>
<tr class="linhaPar"><td style="text-align:left;">Aula gravada 1</td>
  <td style="text-align:left;">Revisão da unidade</td><td>{_icone_video("301")}</td></tr>
<tr class="linhaImpar"><td style="text-align:left;">Demonstração</td>
  <td style="text-align:left;"></td><td>{_icone_video("302")}</td></tr>
</tbody></table></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id7"/>
</form>""")

VIDEO_EXTERNO = """
<html><body>
<h2>Vídeo</h2>
<h1 style="font-weight:bold;font-size:14pt;margin-top:20px;">Aula gravada 1</h1>
<form id="formAva" name="formAva" method="post" action="/sigaa/ava/VideoTurma/exibir.jsf">
<center><object width="497" height="280">
  <param name="movie" value="https://www.youtube.com/embed/abc123">
  <embed src="https://www.youtube.com/embed/abc123" type="application/x-shockwave-flash"
         width="497" height="280"></object></center>
<div>Revisão completa da unidade 1.</div>
</form></body></html>
"""

VIDEO_SIGAA = """
<html><body>
<h2>Vídeo</h2>
<h1 style="font-weight:bold;">Demonstração</h1>
<form id="formAva" name="formAva" method="post" action="/sigaa/ava/VideoTurma/exibir.jsf">
<center><div style="margin:10px;"><video id="video" controls class="video-js">
  <source src="/sigaa/verArquivo?idArquivo=999&amp;key=abcdef" type="video/mp4"></video>
</div></center>
<div></div>
</form></body></html>
"""

LAYOUT_DESCONHECIDO = "<html><body><div id='conteudo'><p>outra coisa</p></div></body></html>"


# --------------------------------------------------------------------------- parsers


def test_listagem_conteudos():
    lst = me.parse_listagem(CONTEUDOS, "Conteúdos")
    assert lst.mensagens == []  # aviso global de reinício filtrado
    assert [i.get("titulo") for i in lst.itens] == ["Página da Unidade 1", "Roteiro do laboratório"]
    assert [i.get("criado") for i in lst.itens] == ["05/08/2030", "12/08/2030"]
    assert [i.id for i in lst.itens] == ["101", "102"]


def test_listagem_vazia_e_layout():
    lst = me.parse_listagem(VAZIO_CONTEUDOS, "Conteúdos")
    assert lst.itens == [] and lst.mensagens == ["Nenhum item foi encontrado"]
    with pytest.raises(SigaaError, match="formato inesperado"):
        me.parse_listagem(LAYOUT_DESCONHECIDO, "Conteúdos")


def test_mensagens_pagina_ops_e_vazio():
    html = """<div id="painel-mensagens"><div class="alert alert-danger"><ul>
      <li>Ops! Esta funcionalidade não está disponível.</li></ul></div></div>
      <p class="vazio">Nada por aqui.</p>"""
    assert me.mensagens_pagina(html) == [
        "Ops! Esta funcionalidade não está disponível.",
        "Nada por aqui.",
    ]
    # sem tabela mas com mensagem: lista vazia, sem erro
    assert me.parse_listagem(html, "Vídeos").mensagens


def test_parse_conteudo():
    c = me.parse_conteudo(CONTEUDO_101)
    assert c.titulo == "Página da Unidade 1"
    assert c.data == "2030-08-05"
    assert c.texto == "Leia o capítulo 2.\n- Exercício A\n- Exercício B"
    assert me.parse_conteudo(CONTEUDOS) is None


def test_listagem_referencias():
    lst = me.parse_listagem(REFERENCIAS, "Referências")
    refs = [me.referencia_da_linha(i, None) for i in lst.itens]
    assert [(r.titulo, r.tipo, r.url, r.topico_aula) for r in refs] == [
        ("Planilha dos grupos", "Site", "https://example.org/planilha", "Unidade 1 (3 aulas)"),
        ("Livro Fictício de Algoritmos", "Livro", None, None),  # "http://" vazio
        ("Artigo Fictício", "Artigo", None, None),
    ]


def test_parse_referencia_site_livro_artigo():
    site = me.parse_referencia(REF_SITE)
    assert (site.titulo, site.tipo, site.url) == (
        "Planilha dos grupos",
        "Site",
        "https://example.org/planilha",
    )
    assert site.detalhes == "Escolha seu grupo até sexta."
    assert site.topico_aula == "Unidade 1 (3 aulas)"
    assert site.exemplares is None and site.autor is None

    livro = me.parse_referencia(REF_LIVRO)
    assert (livro.autor, livro.edicao, livro.ano) == ("Autor Fictício, A.", "3. ed.", "2001")
    assert (livro.exemplares, livro.exemplares_disponiveis) == (3, 2)
    assert livro.bibliotecas == ["Biblioteca Central Fictícia"]
    assert livro.url is None and livro.detalhes is None

    artigo = me.parse_referencia(REF_ARTIGO)
    assert (artigo.autor, artigo.ano, artigo.detalhes) == (
        "Autora, B.",
        "2019",
        "Revista Fictícia, v. 2.",
    )
    assert me.parse_referencia(REFERENCIAS) is None


def test_listagem_e_parse_videos():
    lst = me.parse_listagem(VIDEOS, "Vídeos", r"Visualizar")
    assert [(i.get("título"), i.get("descrição"), i.id) for i in lst.itens] == [
        ("Aula gravada 1", "Revisão da unidade", "301"),
        ("Demonstração", None, "302"),
    ]
    ext = me.parse_video(VIDEO_EXTERNO, "https://sigaa.example/sigaa/ava/VideoTurma/x.jsf")
    assert (ext.titulo, ext.url, ext.origem) == (
        "Aula gravada 1",
        "https://www.youtube.com/embed/abc123",
        "externo",
    )
    assert ext.descricao == "Revisão completa da unidade 1."
    sig = me.parse_video(VIDEO_SIGAA, "https://sigaa.example/sigaa/ava/VideoTurma/x.jsf")
    assert sig.url == "https://sigaa.example/sigaa/verArquivo?idArquivo=999&key=abcdef"
    assert (sig.origem, sig.descricao) == ("sigaa", None)
    assert me.parse_video(VIDEOS) is None  # a listagem (com menu) não é a página do vídeo
    assert me.video_da_linha(lst.itens[1], None).titulo == "Demonstração"


# --------------------------------------------------------------------------- integração


class Rotas:
    """Menu da turma -> listagem; ícone "Visualizar" (POST com ``id``) -> detalhe."""

    def __init__(self, conteudos=CONTEUDOS, falhar_primeiro_detalhe=False):
        self.menus = {
            fx.MENU_TURMA["Materiais"]["Conteúdo/Página web"]: conteudos,
            fx.MENU_TURMA["Materiais"]["Referências"]: REFERENCIAS,
            fx.MENU_TURMA["Materiais"]["Vídeos"]: VIDEOS,
        }
        self.detalhes = {
            "/sigaa/ava/ConteudoTurma/listar.jsf": {"101": CONTEUDO_101, "102": CONTEUDO_102},
            "/sigaa/ava/IndicacaoReferencia/listar.jsf": {
                "201": REF_SITE,
                "202": REF_LIVRO,
                "203": REF_ARTIGO,
            },
            "/sigaa/ava/VideoTurma/listar_discente.jsf": {"301": VIDEO_EXTERNO, "302": VIDEO_SIGAA},
        }
        self.falhar = falhar_primeiro_detalhe

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path = req.url.path
        if req.method != "POST":
            return None
        for jid, html in self.menus.items():
            if f"formMenu:{jid}" in dados:
                return httpx.Response(200, html=html)
        if path in self.detalhes and "id" in dados:
            if self.falhar:
                self.falhar = False
                return httpx.Response(200, html=fx.turma_virtual())  # não é o detalhe
            return httpx.Response(200, html=self.detalhes[path][dados["id"]])
        return None


async def test_fluxo_conteudos():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await me.obter_conteudos(c, "TST00001")
    assert r["total"] == 2
    assert r["conteudos"][0] == {
        "titulo": "Página da Unidade 1",
        "data": "2030-08-05",
        "texto": "Leia o capítulo 2.\n- Exercício A\n- Exercício B",
    }
    assert r["conteudos"][1]["data"] == "2030-08-12"
    assert r["mensagens"] == []
    det = [d for p, d in fake.posts if p == "/sigaa/ava/ConteudoTurma/listar.jsf"]
    assert [d["id"] for d in det] == ["101", "102"]
    assert all(d["javax.faces.ViewState"] == "j_id4" for d in det)
    await c.aclose()


async def test_fluxo_conteudos_limite_e_vazio():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await me.obter_conteudos(c, "TST00001", limite=1)
    assert r["conteudos"][1] == {
        "titulo": "Roteiro do laboratório",
        "data": "2030-08-12",
        "texto": None,
    }
    assert "1 primeiros de 2" in r["mensagens"][-1]
    await c.aclose()
    c = make_client(FakeSigaa(rotas=[Rotas(conteudos=VAZIO_CONTEUDOS)]))
    r = await me.obter_conteudos(c, "TST00001")
    assert r == {
        "turma": "TST00001",
        "total": 0,
        "conteudos": [],
        "mensagens": ["Nenhum item foi encontrado"],
    }
    await c.aclose()


async def test_fluxo_detalhe_reabre_lista_se_preciso():
    fake = FakeSigaa(rotas=[Rotas(falhar_primeiro_detalhe=True)])
    c = make_client(fake)
    r = await me.obter_conteudos(c, "TST00001")
    assert r["conteudos"][0]["texto"].startswith("Leia o")
    menu = f"formMenu:{fx.MENU_TURMA['Materiais']['Conteúdo/Página web']}"
    assert sum(1 for _, d in fake.posts if menu in d) == 2  # lista reaberta uma vez
    await c.aclose()


async def test_fluxo_referencias_periodo_anterior():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await me.obter_referencias(c, "TST00010", "2024.1")
    assert ("/sigaa/portais/discente/turmas.jsf") in fake.gets
    assert [x["tipo"] for x in r["referencias"]] == ["Site", "Livro", "Artigo"]
    livro = r["referencias"][1]
    assert livro["titulo"] == "Livro Fictício de Algoritmos"
    assert (livro["autor"], livro["exemplares_disponiveis"]) == ("Autor Fictício, A.", 2)
    assert r["referencias"][0]["topico_aula"] == "Unidade 1 (3 aulas)"
    await c.aclose()


async def test_fluxo_videos():
    c = make_client(FakeSigaa(rotas=[Rotas()]))
    r = await me.obter_videos(c, "TST00001")
    assert r["videos"][0] == {
        "titulo": "Aula gravada 1",
        "descricao": "Revisão completa da unidade 1.",
        "url": "https://www.youtube.com/embed/abc123",
        "origem": "externo",
    }
    assert r["videos"][1]["origem"] == "sigaa"
    assert r["videos"][1]["url"].endswith("/sigaa/verArquivo?idArquivo=999&key=abcdef")
    assert r["videos"][1]["descricao"] is None
    await c.aclose()


async def test_ferramentas_mcp(monkeypatch):
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    monkeypatch.setattr(me, "get_client", lambda: c)
    prefixos = ("conteudos_turma:", "referencias_turma:", "videos_turma:")
    for p in prefixos:
        app.invalidar_cache(p)
    assert (await me.conteudos_turma("TST00001"))["total"] == 2
    assert (await me.referencias_turma("TST00001"))["total"] == 3
    assert (await me.videos_turma("TST00001"))["total"] == 2
    n = len(fake.posts)
    await me.videos_turma("tst00001")
    assert len(fake.posts) == n  # do cache
    for ferramenta in (me.conteudos_turma, me.referencias_turma, me.videos_turma):
        r = await ferramenta("XYZ99999", atualizar=True)
        assert "erro" in r and "não encontrada" in r["erro"]
    for p in prefixos:
        app.invalidar_cache(p)
    await c.aclose()
