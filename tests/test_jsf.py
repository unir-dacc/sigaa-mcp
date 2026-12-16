"""Utilitários de ``jsf.py``: links-ícone e linhas de tabelas aninhadas."""

import re

from sigaa_mcp import jsf, parsers

ICONES = """
<table id="externa"><tr><td>
  <table class="listing">
    <tr id="l1"><td>Tarefa 1</td>
      <td><a href="#" title="Enviar tarefa" onclick="jsfcljs(document.getElementById('f'),{'a':'a'},'')">
        <img src="x.png"/></a></td></tr>
    <tr id="l2"><td>Tarefa 2</td>
      <td><a href="#" onclick="jsfcljs(document.getElementById('f'),{'b':'b'},'')">
        <img src="zoom.png" title="Visualizar"/></a>
          <a href="/sigaa/verArquivo"><img alt="Baixar arquivo"/></a></td></tr>
  </table>
</td></tr></table>
"""


def test_find_link_por_titulo():
    soup = parsers.soup_of(ICONES)
    l1, l2 = soup.select_one("#l1"), soup.select_one("#l2")
    assert jsf.find_link_por_titulo(l1, "^enviar")["title"] == "Enviar tarefa"
    assert jsf.find_link_por_titulo(l1, "^Visualizar") is None
    assert jsf.titulo_link(jsf.find_link_por_titulo(l2, r"^visualizar$")) == "Visualizar"
    assert jsf.find_link_por_titulo(l2, "baixar")["href"] == "/sigaa/verArquivo"
    assert jsf.find_link_por_titulo(l2, "baixar", somente_jsf=True) is None
    assert jsf.find_link_por_titulo(soup, re.compile("Enviar")) is not None


def test_linhas_internas_ignora_tabela_externa():
    soup = parsers.soup_of(ICONES)
    externa = soup.select_one("#externa")
    linhas = jsf.linhas_internas(externa)
    assert [tr.get("id") for tr in linhas] == ["l1", "l2"]
    # na linha externa, um find() acharia o link de outra tarefa: por isso linhas_internas
    assert externa.find("tr").find("a", title="Enviar tarefa") is not None


# --------------------------------------------------------------------------- A4J (RichFaces)

A4J = """
<form id="formX" action="/sigaa/x.jsf"><input type="hidden" name="formX" value="formX"/>
<input type="text" name="formX:nome" value="atual"/>
<input type="hidden" name="javax.faces.ViewState" value="j_id9"/>
<input type="button" id="btn" value="Alterar" onclick="A4J.AJAX.Submit('formX',event,{'similarityGroupingId':'formX:btn','parameters':{'formX:btn':'formX:btn','pagina':2},'containerId':'formX:painel'})"/>
<input type="text" name="formX:sugestao" onchange="A4J.AJAX.Submit('formX',event,{'parameters':{'formX:s':'formX:s'}})"/>
</form>
"""


def test_a4j_parametros_e_form():
    soup = parsers.soup_of(A4J)
    js = soup.find(id="btn")["onclick"]
    assert jsf.a4j_form(js) == "formX"
    assert jsf.a4j_form("jsfcljs(...)") is None
    assert jsf.a4j_parametros(js) == ({"formX:btn": "formX:btn", "pagina": "2"}, "formX:painel")
    assert jsf.a4j_parametros("") == ({}, "_viewRoot")


def test_a4j_submission():
    soup = parsers.soup_of(A4J)
    js = soup.find(id="btn")["onclick"]
    sub = jsf.a4j_submission(soup, js, "https://sigaa.exemplo/sigaa/p.jsf", extra={"z": "1"})
    assert sub.url == "https://sigaa.exemplo/sigaa/x.jsf"
    assert sub.data == {
        "formX": "formX",
        "formX:nome": "atual",
        "javax.faces.ViewState": "j_id9",
        "formX:sugestao": "",
        "formX:btn": "formX:btn",
        "pagina": "2",
        "AJAXREQUEST": "formX:painel",
        "AJAX:EVENTS_COUNT": "1",
        "z": "1",
    }
    # o próprio <form>, dados sobrepostos e sem contador de eventos (a4j:support)
    campo = soup.find("input", attrs={"name": "formX:sugestao"})
    sub = jsf.a4j_submission(
        soup.find("form"),
        campo["onchange"],
        "https://sigaa.exemplo/",
        dados={"formX:sugestao": "abc"},
        contar_eventos=False,
    )
    assert sub.data["formX:sugestao"] == "abc" and sub.data["AJAXREQUEST"] == "_viewRoot"
    assert "AJAX:EVENTS_COUNT" not in sub.data
    assert jsf.a4j_submission(soup, "return false;", "https://sigaa.exemplo/") is None


def test_viewstate_prefere_resposta_ajax():
    pagina = parsers.soup_of(A4J)
    assert jsf.viewstate(pagina) == "j_id9"
    ajax = parsers.soup_ajax(
        '<?xml version="1.0"?><html><body><input name="javax.faces.ViewState" value="velho"/>'
        '<span id="ajax-view-state"><input type="hidden" name="javax.faces.ViewState" '
        'value="j_id10"/></span></body></html>'
    )
    assert jsf.viewstate(ajax) == "j_id10"
    assert jsf.viewstate(parsers.soup_of("<p>sem formulário</p>")) is None
