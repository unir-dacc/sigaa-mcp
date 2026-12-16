"""Feature biblioteca_artigos (Biblioteca > Pesquisar Artigo no Acervo), somente consulta.

HTML sintético com a mesma estrutura das páginas reais (veja docs/features/biblioteca_artigos.md):
tags, classes, ids e o aninhamento de ``tr`` copiados; todo o conteúdo é fictício.
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import biblioteca_artigos as A

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
BUSCA_PATH = (
    "/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/"
    "buscaInternaAcervoArtigos.jsf"
)
MENU = {
    "Pesquisar Material no Acervo": "j_id_jsp_900_158",
    "Pesquisar Artigo no Acervo": "j_id_jsp_900_159",
}


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f" {texto} </a></li>"
    )


def _alerta(classe: str, ops: bool, texto: str) -> str:
    return f"""
<div id="painel-mensagens">
  <div class="alert alert-{classe} alert-dismissible" role="alert">
    <button type="button" class="close" data-dismiss="alert"><span aria-hidden="true">&times;</span>
    <span class="sr-only">Fechar</span></button>
    <div class="icone"><span class="glyphicon glyphicon-remove-sign"></span></div>
    <div class="conteudo">{"<p><b>Ops!</b></p>" if ops else ""}
      <ul><li>{texto}</li></ul>
    </div>
  </div>
</div>"""


def _portal(alerta: str = "") -> str:
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
{alerta}
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul><li><a href="#">Biblioteca</a><ul>{"".join(_link(j, t) for t, j in MENU.items())}</ul></li></ul>
</form>
</body></html>"""


PORTAL = _portal()


def _form(marcado: str | None = None, termo: str = "") -> str:
    def linha(chk: str, rotulo: str, inp: str) -> str:
        checked = ' checked="checked"' if chk == marcado else ""
        valor = termo if chk == marcado else ""
        return f"""
<tr>
<td width="2%"><input id="formBuscaInternaArtigos:{chk}" type="checkbox"
 name="formBuscaInternaArtigos:{chk}" class="noborder"{checked} /></td>
<th style="text-align:left">{rotulo}</th>
<td colspan="6"><input id="formBuscaInternaArtigos:{inp}" type="text"
 name="formBuscaInternaArtigos:{inp}" value="{valor}" maxlength="300" size="60"
 onchange="marcarCheckBox(this, 'formBuscaInternaArtigos:{chk}');" /></td>
</tr>"""

    return f"""
<input type="hidden" name="formBuscaInternaArtigos" value="formBuscaInternaArtigos" />
<table class="formulario" id="tableDadosPesquisa" width="55%" style="margin-bottom: 20px">
<caption>Selecione os campos para a busca</caption>
{linha("checkTitulo", "Título:", "inputTextTituloArtigo")}
{linha("checkAutor", "Autor:", "inputTextAutorArtigo")}
{linha("checkAssunto", "Palavra-Chave:", "inputTextPalavrasChaves")}
<tr><td></td><th style="text-align:left">Ordenação:</th><td colspan="2">
<select name="formBuscaInternaArtigos:j_id_jsp_700_8" size="1">
<option value="1" selected="selected">Título</option><option value="2">Autor</option>
<option value="11">Palavras-Chave</option><option value="7">Mais Recentes</option>
</select></td></tr>
<tr><td></td><th style="text-align:left">Registros por página:</th><td colspan="2">
<select name="formBuscaInternaArtigos:j_id_jsp_700_10" size="1">
<option value="25" selected="selected">25</option><option value="50">50</option>
<option value="100">100</option></select></td></tr>
<tfoot><tr><td colspan="8">
<input id="formBuscaInternaArtigos:botaoPesquisar" type="submit"
 name="formBuscaInternaArtigos:botaoPesquisar" value="Pesquisar" onclick="ativaBotaoFalso();" />
<input id="formBuscaInternaArtigos:fakeBotaoPesquisar" type="submit"
 name="formBuscaInternaArtigos:fakeBotaoPesquisar" value="Aguarde ..." disabled="disabled"
 style="display: none;" />
<input id="formBuscaInternaArtigos:cmdButtonLimpar" type="submit"
 name="formBuscaInternaArtigos:cmdButtonLimpar" value="Limpar" />
</td></tr></tfoot>
</table>"""


def _pagina(conteudo: str, alerta: str = "", marcado: str | None = None, termo: str = "") -> str:
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
{alerta}
<form id="formBuscaInternaArtigos" name="formBuscaInternaArtigos" method="post"
 action="{BUSCA_PATH}" enctype="application/x-www-form-urlencoded">
{_form(marcado, termo)}
{conteudo}
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form>
</body></html>"""


FORM = _pagina("")


def _linha(classe: str, n: int, autor: str, titulo: str, chaves: str, id_artigo: int) -> str:
    jid = "formBuscaInternaArtigos:j_id_jsp_700_31" + (f"j_id_{n}" if n else "")
    span = f'<span style="display: block; white-space: nowrap;">{chaves}</span>' if chaves else ""
    # mesmo HTML do SIGAA: a linha "Mostrar Detalhes" fica DENTRO do <tr> do artigo
    return f"""
<tr class="{classe}" onMouseOver="javascript:this.style.backgroundColor='#C4D2EB'">
<td width="30%">{autor}</td>
<td width="38%">{titulo}</td>
<td width="15%">{span}</td>
<tr class="{classe}">
<td colspan="5" style="text-align: center;">
<a href="#" id="{jid}" name="{jid}" onclick="A4J.AJAX.Submit('formBuscaInternaArtigos',event,{{'oncomplete':function(request,event,data){{modelPanelDetalhesArtigo.show();}},'similarityGroupingId':'{jid}','parameters':{{'ajaxSingle':'{jid}','idArtigoMostrarDetalhes':{id_artigo},'{jid}':'{jid}'}} ,'containerId':'j_id_jsp_700_0'}} );return false;" style="font-weight: normal; font-style: italic; ">Mostrar Detalhes</a>
</td>
</tr>
</tr>"""


def _resultado(n: int, total: int) -> str:
    linhas = "".join(
        _linha(
            "linhaPar" if i % 2 == 0 else "linhaImpar",
            i,
            f"AUTORA{i}, Fictícia; et al" if i != 1 else "",
            f"Artigo fictício número {i}: um estudo",
            "educação; ensino superior; teste." if i == 0 else ("alfa, beta" if i == 2 else ""),
            5000 + i,
        )
        for i in range(n)
    )
    return f"""
<table class="listagem" width="100%" style="margin-bottom: 20px">
<caption> Artigos Encontrados ( 1 a {n} de {total} )</caption>
<thead><tr><th style="width: 30%;"> Autor </th><th style="width: 38%;"> T&#237;tulo </th>
<th style="width: 15%;"> Palavras-chave </th></tr></thead>
{linhas}
</table>"""


AVISO_300 = (
    "A busca de artigos resultou em um número muito grande de resultados, somente os 300 "
    "primeiros estão sendo mostrados."
)
RESULTADO = _pagina(_resultado(3, 3), marcado="checkTitulo", termo="estudo")
RESULTADO_GRANDE = _pagina(
    _resultado(7, 300), _alerta("warning", False, AVISO_300), "checkTitulo", "estudo"
)
OPS = "Não foram encontrados resultados para a busca com estes parâmetros."
SEM_RESULTADO = _pagina("", _alerta("danger", True, OPS))


def _detalhe(id_artigo: str) -> str:
    """Resposta A4J (XHTML) com o painel "Detalhes do Artigo"."""
    situacao = "Disponível" if id_artigo != "5001" else "Emprestado"
    return f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><meta name="Ajax-Response" content="true" />
</head><body>
<span id="formBuscaInternaArtigos:painelInfoCompletaArtigo">
<div id="formBuscaInternaArtigos:j_id_jsp_700_29" title="Detalhes do Artigo">
<table class="visualizacao" style="margin-bottom: 10px; width: 100%">
<tr><td colspan="4" style="text-align:center; font-weight: bold;">REVISTA FICTÍCIA {id_artigo}</td></tr>
<tr><th>Biblioteca:</th><td colspan="3">Biblioteca Fictícia Central</td></tr>
<tr><th>Código de Barras:</th><td colspan="3">F0000{id_artigo}</td></tr>
<tr><th>Localização:</th><td style="color:#D99C00;">37(05) RFT</td>
<th>Situação:</th><td style="color:green">{situacao}</td></tr>
<tr><th style="width: 20%;">Ano Cronológico:</th><td style="width: 30%;">2001</td>
<th style="width: 20%;">Ano:</th><td style="width: 30%;"></td></tr>
<tr><th>Dia/Mês:</th><td>jan-abr</td><th>Volume:</th><td>12</td></tr>
<tr><th>Número:</th><td>3</td><th>Edição:</th><td></td></tr>
<tr><td colspan="4" style="height: 30px;"></td></tr>
<tr><th>Autores Secundários:</th><td colspan="3"></td></tr>
<tr><th>Intervalo de Páginas:</th><td colspan="3">10-25</td></tr>
<tr><th>Local de Publicação:</th><td colspan="3">Cidade Fictícia</td></tr>
<tr><th>Editora:</th><td colspan="3"></td></tr>
<tr><th>Ano:</th><td colspan="3">1999</td></tr>
<tr><th>Resumo:</th><td colspan="3">Resumo fictício.</td></tr>
</table>
</div>
</span>
<span id="ajax-view-state"><input type="hidden" name="javax.faces.ViewState" value="j_id4" /></span>
</body></html>"""


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(resultado: str = RESULTADO, form: str = FORM, buscas: list | None = None):
    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL)
        if req.method == "POST" and path == PORTAL_PATH:
            if f"form:{MENU['Pesquisar Artigo no Acervo']}" in dados:
                return _html(form)
            assert f"form:{MENU['Pesquisar Material no Acervo']}" not in dados
        if req.method == "POST" and path == BUSCA_PATH:
            if "AJAXREQUEST" in dados:
                assert dados["AJAXREQUEST"] == "j_id_jsp_700_0"
                return httpx.Response(
                    200,
                    text=_detalhe(dados["idArtigoMostrarDetalhes"]),
                    headers={"content-type": "text/xml;charset=UTF-8"},
                )
            assert dados.get("formBuscaInternaArtigos:botaoPesquisar") == "Pesquisar"
            assert "formBuscaInternaArtigos:cmdButtonLimpar" not in dados
            if buscas is not None:
                buscas.append(dados)
            return _html(resultado)
        return None

    return [rota]


# --------------------------------------------------------------------------- unitários


def test_parse_resultados_com_linhas_aninhadas():
    res = A.parse_resultados_artigos(RESULTADO)
    assert res["total"] == 3 and res["mensagens"] == []
    a0, a1, a2 = res["artigos"]
    assert a0.titulo == "Artigo fictício número 0: um estudo"
    assert a0.autores == "AUTORA0, Fictícia; et al"
    assert a0.palavras_chave == ["educação", "ensino superior", "teste"]
    assert (a0.id_artigo, a1.id_artigo, a2.id_artigo) == ("5000", "5001", "5002")
    assert a1.autores is None and a1.palavras_chave == []
    assert a2.palavras_chave == ["alfa", "beta"]
    assert a0.detalhes is None


def test_parse_resultados_total_do_caption_e_aviso_300():
    res = A.parse_resultados_artigos(RESULTADO_GRANDE)
    assert res["total"] == 300 and len(res["artigos"]) == 7
    assert res["mensagens"] == [AVISO_300]


def test_parse_resultados_sem_resultado_e_formulario_vazio():
    assert A.parse_resultados_artigos(SEM_RESULTADO) == {
        "artigos": [],
        "total": 0,
        "mensagens": [f"Ops! {OPS}"],
    }
    assert A.parse_resultados_artigos(FORM)["artigos"] == []


def test_parse_resultados_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        A.parse_resultados_artigos("<html><body><p>Página nova</p></body></html>")


def test_parse_detalhes():
    d = A.parse_detalhes_artigo(_detalhe("5000"))
    assert d.periodico == "REVISTA FICTÍCIA 5000"
    assert d.biblioteca == "Biblioteca Fictícia Central" and d.localizacao == "37(05) RFT"
    assert d.codigo_barras == "F00005000"
    assert (d.situacao, d.disponivel) == ("Disponível", True)
    # "Ano" do fascículo vazio: usa o "Ano Cronológico", não o "Ano" da publicação
    assert d.ano == "2001"
    assert (d.dia_mes, d.volume, d.numero, d.edicao) == ("jan-abr", "12", "3", None)
    assert d.paginas == "10-25" and d.local_publicacao == "Cidade Fictícia"
    assert d.autores_secundarios is None and d.editora is None
    assert d.resumo == "Resumo fictício."
    assert A.parse_detalhes_artigo(_detalhe("5001")).disponivel is False
    assert A.parse_detalhes_artigo("<html><body></body></html>") is None


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("titulo", "titulo"),
        ("Título", "titulo"),
        ("autores", "autor"),
        ("palavras-chave", "palavra_chave"),
        ("Palavra_Chave", "palavra_chave"),
        ("assunto", "palavra_chave"),
        ("editora", None),
    ],
)
def test_normalizar_campo(entrada, esperado):
    assert A.normalizar_campo(entrada) == esperado


def test_separar_palavras_chave():
    assert A.separar_palavras_chave("a; b c ;d.") == ["a", "b c", "d"]
    assert A.separar_palavras_chave("x, y") == ["x", "y"]
    assert A.separar_palavras_chave("  ") == []


def test_montar_busca_marca_so_o_campo_escolhido():
    pagina = httpx.Response(200, text=FORM, request=httpx.Request("GET", "https://x/sigaa/a.jsf"))
    sub = A.montar_busca_artigos(pagina, "Silva", "autor", 50)
    assert sub.url == "https://x" + BUSCA_PATH
    assert sub.data["formBuscaInternaArtigos:checkAutor"] == "on"
    assert sub.data["formBuscaInternaArtigos:inputTextAutorArtigo"] == "Silva"
    assert "formBuscaInternaArtigos:checkTitulo" not in sub.data
    assert sub.data["formBuscaInternaArtigos:j_id_jsp_700_10"] == "50"
    assert sub.data["formBuscaInternaArtigos:botaoPesquisar"] == "Pesquisar"
    sem = httpx.Response(
        200, text=_portal(_alerta("danger", True, "Sem acesso.")), request=pagina.request
    )
    with pytest.raises(SigaaError, match="Sem acesso"):
        A.montar_busca_artigos(sem, "x", "titulo", 25)


# --------------------------------------------------------------------------- integração


@pytest.fixture
def cliente_falso(monkeypatch):
    def _usar(**kw):
        fake = FakeSigaa(rotas=_rotas(**kw))
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache("biblioteca:artigos")
        return fake

    yield _usar
    app.invalidar_cache("biblioteca:artigos")


def _detalhes_pedidos(fake: FakeSigaa) -> list[str]:
    return [d["idArtigoMostrarDetalhes"] for p, d in fake.posts if "AJAXREQUEST" in d]


async def test_pesquisar_artigos_com_detalhes(cliente_falso):
    buscas: list[dict] = []
    fake = cliente_falso(buscas=buscas)
    res = await A.pesquisar_artigos("estudo")
    assert "erro" not in res, res
    assert (res["campo"], res["total_encontrado"], res["mostrando"]) == ("titulo", 3, 3)
    assert buscas[0]["formBuscaInternaArtigos:checkTitulo"] == "on"
    assert buscas[0]["formBuscaInternaArtigos:inputTextTituloArtigo"] == "estudo"
    assert buscas[0]["formBuscaInternaArtigos:j_id_jsp_700_10"] == "25"
    a = res["artigos"][1]
    assert a["detalhes"]["periodico"] == "REVISTA FICTÍCIA 5001"
    assert a["detalhes"]["disponivel"] is False
    assert _detalhes_pedidos(fake) == ["5000", "5001", "5002"]
    assert "aviso" not in res
    # cache: a mesma busca não vai de novo ao SIGAA
    n = len(fake.posts)
    assert await A.pesquisar_artigos("estudo") == res
    assert len(fake.posts) == n


async def test_pesquisar_artigos_limita_detalhes_e_resultado(cliente_falso):
    fake = cliente_falso(resultado=RESULTADO_GRANDE)
    res = await A.pesquisar_artigos("estudo", campo="palavras-chave", limite=6)
    assert res["campo"] == "palavra_chave"
    assert (res["total_encontrado"], res["mostrando"]) == (300, 6)
    assert res["mensagens"] == [AVISO_300]
    assert len(_detalhes_pedidos(fake)) == A.MAX_DETALHES
    assert res["artigos"][5]["detalhes"] is None and "aviso" in res


async def test_pesquisar_artigos_sem_detalhes(cliente_falso):
    buscas: list[dict] = []
    fake = cliente_falso(buscas=buscas)
    res = await A.pesquisar_artigos("Silva", campo="autor", limite=80, detalhes=False)
    assert all(a["detalhes"] is None for a in res["artigos"])
    assert _detalhes_pedidos(fake) == []
    assert buscas[0]["formBuscaInternaArtigos:j_id_jsp_700_10"] == "100"
    assert buscas[0]["formBuscaInternaArtigos:checkAutor"] == "on"


async def test_pesquisar_artigos_sem_resultado(cliente_falso):
    fake = cliente_falso(resultado=SEM_RESULTADO)
    res = await A.pesquisar_artigos("zzzz", campo="autor")
    assert res["artigos"] == [] and res["mensagens"] == [f"Ops! {OPS}"]
    assert _detalhes_pedidos(fake) == []


async def test_pesquisar_artigos_sem_acesso_a_biblioteca(cliente_falso):
    fake = cliente_falso(form=_portal(_alerta("danger", True, "Usuário sem vínculo.")))
    res = await A.pesquisar_artigos("estudo")
    assert res["artigos"] == [] and res["mensagens"] == ["Ops! Usuário sem vínculo."]
    assert not any(p == BUSCA_PATH for p, _ in fake.posts)


async def test_pesquisar_artigos_argumentos_invalidos(cliente_falso):
    fake = cliente_falso()
    assert "erro" in await A.pesquisar_artigos("estudo", campo="editora")
    assert "erro" in await A.pesquisar_artigos(" a ")
    assert fake.posts == []
