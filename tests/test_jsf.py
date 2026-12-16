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
