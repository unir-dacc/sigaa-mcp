"""Utilitários de ``jsf.py``: links-ícone, tabelas aninhadas, A4J e formulários."""

import re

import pytest

from sigaa_mcp import jsf, parsers
from sigaa_mcp.erros import SigaaError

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


# --------------------------------------------------------------------------- formulários

FORM = """
<form id="f" action="/sigaa/busca.jsf">
<input type="hidden" name="f" value="f"/>
<input type="checkbox" name="f:checkAno" checked="checked"/>
<input type="checkbox" name="f:checkNome"/>
<input type="checkbox" name="f:checkCodigo" value="true" checked/>
<input type="radio" name="f:tipo" value="2" checked/>
<input type="text" name="f:ano" value="2026"/>
<input type="file" name="f:arquivo"/>
<select name="f:curso"><option value="0">-- SELECIONE --</option>
  <option value="10">ENGENHARIA DE PRODUÇÃO</option><option value="11">ENGENHARIA CIVIL</option>
  <option value="12">CIÊNCIA DA COMPUTAÇÃO</option><option value="-1">TODOS</option>
  <option value="13">COMPUTAÇÃO - LICENCIATURA</option></select>
<select name="f:marcado"><option value="a">A</option><option value="b" selected>B</option></select>
<select name="f:multi" multiple><option value="x">X</option></select>
<select name="f:vazio"></select>
<textarea name="f:texto">
primeira linha
segunda</textarea>
<input type="submit" name="f:buscar" value=" Buscar "/>
<input type="submit" name="f:cancelar" value="Cancelar"/>
<input type="submit" value="Sem nome"/>
<input type="SUBMIT" name="f:emitir" value="Emitir Relatório"/>
</form>
"""


def test_form_fields_como_o_navegador():
    form = parsers.soup_of(FORM).find("form")
    assert jsf.form_fields(form) == {
        "f": "f",
        "f:checkAno": "on",  # marcado sem value
        "f:checkCodigo": "true",
        "f:tipo": "2",
        "f:ano": "2026",
        "f:curso": "0",  # select simples sem seleção: 1ª opção
        "f:marcado": "b",
        "f:texto": "primeira linha\nsegunda",  # sem a 1ª quebra de linha
    }  # sem f:multi (múltiplo sem seleção) nem f:vazio (sem opções)
    ta = parsers.soup_of("<textarea>\r\n\nx</textarea>").find("textarea")
    assert jsf.texto_textarea(ta) == "\nx"


def test_botao_por_valor():
    form = parsers.soup_of(FORM).find("form")
    assert jsf.botao_por_valor(form, "buscar", exato=True)["name"] == "f:buscar"
    assert jsf.botao_por_valor(form, "busc", exato=True) is None
    assert jsf.botao_por_valor(form, r"^cancelar$")["name"] == "f:cancelar"
    assert jsf.botao_por_valor(form, "emitir relatorio", exato=True)["name"] == "f:emitir"
    assert jsf.botao_por_valor(form, re.compile("Sem nome")) is None  # sem name não serve
    assert jsf.botao_por_valor(form, "^buscar$")["value"] == " Buscar "  # value limpo


def test_opcoes_e_opcao_por_texto():
    sel = parsers.soup_of(FORM).find("select", attrs={"name": "f:curso"})
    assert jsf.opcoes_select(sel) == [
        ("10", "ENGENHARIA DE PRODUÇÃO"),
        ("11", "ENGENHARIA CIVIL"),
        ("12", "CIÊNCIA DA COMPUTAÇÃO"),
        ("13", "COMPUTAÇÃO - LICENCIATURA"),
    ]
    assert jsf.opcao_por_texto(sel, "engenharia civil", "cursos") == ("11", "ENGENHARIA CIVIL")
    assert jsf.opcao_por_texto(sel, "computacao -", "cursos")[0] == "13"  # começa com
    assert jsf.opcao_por_texto(sel, "producao", "cursos")[0] == "10"  # palavra inteira
    with pytest.raises(SigaaError, match="vários cursos: ENGENHARIA DE PRODUÇÃO; ENGENHARIA"):
        jsf.opcao_por_texto(sel, "engenharia", "cursos")
    with pytest.raises(SigaaError, match="Cursos 'medicina' não encontrado. Opções: ENGENHARIA"):
        jsf.opcao_por_texto(sel, "medicina", "cursos")


# --------------------------------------------------------------------------- menu do portal


def _l(id_: str, texto: str) -> str:
    return (
        f'<a href="#" onclick="jsfcljs(document.getElementById(\'form\'),'
        f"{{'form:{id_}':'form:{id_}'}},'');return false\">{texto}</a>"
    )


MENU = f"""
<ul id="main-menu">
 <li><span>Pesquisa</span><ul>
   <li>{_l("p1", "Consultar Projetos")}</li>
   <li><span>Certificados e Declaracões</span><ul><li>{_l("p2", "Iniciação Científica")}</li></ul></li>
 </ul></li>
 <li><a href="#">Monitoria</a><ul>
   <li>{_l("m1", "Consultar Projetos")}</li>
   <li><a href="/sigaa/monitoria/meus_projetos.jsf">Meus Projetos de Monitoria</a></li>
   <li><span>Meus Certificados</span><ul>
     <li>{_l("m2", "Meus Certificados Antigos")}</li>
     <li>{_l("m3", "Certificados de Projetos")}</li>
     <li>{_l("m4", "Certificados")}</li></ul></li>
 </ul></li>
</ul>
"""


def test_link_na_secao():
    soup = parsers.soup_of(MENU)

    def id_(a):
        return a["onclick"].split("'form:")[1].split("'")[0] if a is not None else None

    assert id_(jsf.link_na_secao(soup, "Pesquisa", "consultar projetos")) == "p1"
    assert id_(jsf.link_na_secao(MENU, "Monitoria", "Consultar Projetos")) == "m1"  # html str
    assert id_(jsf.link_na_secao(soup, ("Monitoria", "Meus Certificados"), "Certificados")) == "m4"
    assert id_(jsf.link_na_secao(soup, ("Pesquisa", "Meus Certificados"), "Certificados")) is None
    # sem acentos/maiúsculas; exact=False: igual > começa com > contém
    assert (
        id_(jsf.link_na_secao(soup, "certificados e declaracoes", "iniciacao cientifica")) == "p2"
    )
    assert jsf.link_na_secao(soup, "Monitoria", "Certificados de") is None
    assert id_(jsf.link_na_secao(soup, "Monitoria", "Certificados de", exact=False)) == "m3"
    assert id_(jsf.link_na_secao(soup, "Monitoria", "Certificados", exact=False)) == "m4"
    assert id_(jsf.link_na_secao(soup, "Monitoria", "Antigos", exact=False)) == "m2"
    # links GET valem, exceto com somente_jsf
    get = jsf.link_na_secao(soup, "Monitoria", "Meus Projetos de Monitoria")
    assert get["href"] == "/sigaa/monitoria/meus_projetos.jsf"
    assert jsf.link_na_secao(soup, "Monitoria", get.text, somente_jsf=True) is None
    assert jsf.link_na_secao(soup, "Extensão", "Consultar Projetos") is None


def test_acoes_proibidas():
    for t in (
        "Inscrever-se em Seleção",
        "Inscrição On-line",
        "Solicitar Trancamento",
        "Realizar Inscrição",
        "Cadastrar Dados Bancários",
        "Aceitar ou Recusar Monitoria",
        "Assinar Termo",
        "Reenviar Relatório",
        "Cancelar Reserva",
        "Renovar Empréstimo",
    ):
        assert jsf.eh_acao_proibida(t), t
    for t in (
        "Visualizar Solicitações Enviadas",
        "Exibir Andamento do Trancamento Parcial",
        "Visualizar Resultados das Inscrições",
        "Visualizar Assinaturas",
        "Emitir Certificado",
        "Consultar Ações",
        "",
        None,
    ):
        assert not jsf.eh_acao_proibida(t), t
    extra = jsf.acoes_proibidas(r"frequ[êe]ncia", r"^\s*participar")
    assert jsf.eh_acao_proibida("Ver Frequência", extra)
    assert jsf.eh_acao_proibida("Excluir", extra)  # os verbos comuns continuam
    assert jsf.eh_acao_proibida("Participar do Programa", extra)
    assert not jsf.eh_acao_proibida("Ver Frequência")
    assert not jsf.eh_acao_proibida("Como participar", extra)
