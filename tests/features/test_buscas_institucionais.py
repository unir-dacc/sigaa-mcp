"""Buscas institucionais (defesas de pós, acervo dos docentes, carga horária docente):
parsers e fluxo no FakeSigaa. HTML sintético com a estrutura real
(docs/features/buscas_institucionais.md); nomes, matrículas e SIAPEs são fictícios."""

import json
from datetime import timedelta

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import buscas_institucionais as bi

from ..fake_sigaa import FakeSigaa, make_client
from . import sintetico_consultas as sc

URL_DEFESAS = "/sigaa/stricto/banca_pos/consulta_defesas.jsf"
URL_CH = "/sigaa/extrator/lista_publica.jsf"


def _radio(nome: str, i: int, valor: str, rotulo: str, marcado: bool = False) -> str:
    chk = ' checked="checked"' if marcado else ""
    return (
        f'<td><input id="{nome}:{i}" type="radio" name="{nome}" value="{valor}"{chk} />'
        f'<label for="{nome}:{i}">{rotulo}</label></td>'
    )


FORM_DEFESAS = f"""<form id="formulario" name="formulario" method="post" action="{URL_DEFESAS}">
<input type="hidden" name="formulario" value="formulario" />
<table class="formulario"><caption>Informe os critérios de busca</caption><tbody>
<tr><td><input class="noborder" id="formulario:checkPrograma" name="formulario:checkPrograma"
 type="checkbox"/></td><td>Programa:</td><td><select id="formulario:programa"
 name="formulario:programa"><option value="912">PROGRAMA FICTÍCIO DE FÍSICA - 11.00.01
 (INATIVA)</option><option value="371">PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO - 11.00.02</option>
<option value="1050">PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO E CONTABILIDADE - 11.00.03</option>
</select></td></tr>
<tr><td><input id="formulario:checkTipoBanca" name="formulario:checkTipoBanca" type="checkbox"/>
</td><td>Tipo da Banca:</td><td><table id="formulario:tipoBanca"><tr>
{_radio("formulario:tipoBanca", 0, "1", "Qualificação", True)}
{_radio("formulario:tipoBanca", 1, "2", "Defesa")}</tr></table></td></tr>
<tr><td><input id="formulario:checkNivelEnsino" name="formulario:checkNivelEnsino"
 type="checkbox"/></td><td>Nível de Ensino:</td><td><table id="formulario:nivelEnsino"><tr>
{_radio("formulario:nivelEnsino", 0, "D", "DOUTORADO", True)}
{_radio("formulario:nivelEnsino", 1, "E", "MESTRADO")}</tr></table></td></tr>
<tr><td><input id="formulario:checDataInicio" name="formulario:checDataInicio" type="checkbox"/>
</td><td>Data Início:</td><td><input id="formulario:dtInicio" name="formulario:dtInicio"
 type="text"/></td></tr>
<tr><td><input id="formulario:checDataFim" name="formulario:checDataFim" type="checkbox"/></td>
<td>Data Fim:</td><td><input id="formulario:dtFim" name="formulario:dtFim" type="text"/></td></tr>
<tr><td><input id="formulario:checkDocente" name="formulario:checkDocente" type="checkbox"/></td>
<td>Docente:</td><td><input id="formulario:docente" name="formulario:docente" type="text"/></td>
</tr><tr><td><input id="formulario:checkDiscente" name="formulario:checkDiscente"
 type="checkbox"/></td><td>Discente:</td><td><input id="formulario:discente"
 name="formulario:discente" type="text"/></td></tr>
<tr><td><input id="formulario:checkTituloTrabalho" name="formulario:checkTituloTrabalho"
 type="checkbox"/></td><td>Título do Trabalho:</td><td><input id="formulario:tituloTrabalho"
 name="formulario:tituloTrabalho" type="text"/></td></tr>
<tr><td></td><td>Ordenar por:</td><td><table id="formulario:ordenacao"><tr>
{_radio("formulario:ordenacao", 0, "1", "Discente", True)}
{_radio("formulario:ordenacao", 1, "2", "Data da Banca")}
{_radio("formulario:ordenacao", 2, "3", "Ano-Período de Ingresso")}</tr></table></td></tr>
</tbody><tfoot><tr><td colspan="5"><input id="formulario:buscar" name="formulario:buscar"
 type="submit" value="Buscar"/><input id="formulario:cancelar" name="formulario:cancelar"
 type="submit" value="Cancelar"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id12" /></form>"""


def _banca(classe: str, matricula: str, nome: str, nivel: str, tipo: str, titulo: str, data: str):
    return f"""<tr class="{classe}"><td style="font-weight: bold;">{matricula}</td>
<td colspan="2" nowrap="nowrap" style="font-weight: bold;">{nome}
 ({nivel})</td><td>{nivel}</td><td></td><td></td></tr>
<tr class="{classe}"><td></td><td valign="top">{tipo}</td><td>{titulo}</td>
<td style="text-align: center;" valign="top">{data}</td><td>{
        sc.link("linkParaVisualizarDadosDefesa", '<img src="/sigaa/img/view.gif"/>', "formulario")
    }</td><td></td></tr>"""


RESULTADO_DEFESAS = sc.interna(
    "Consulta Bancas de Defesas",
    FORM_DEFESAS
    + """<table class="listagem"><caption>Resultado da Busca (3)</caption><thead>
<tr><th>Matrícula</th><th colspan="2">Nome</th><th></th><th></th><th></th></tr>
<tr><th></th><th>Tipo</th><th>Título do Trabalho</th><th style="text-align: center;">Data</th>
<th></th><th></th></tr></thead><tbody>
<tr><td class="subFormulario" colspan="6">PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO</td></tr>"""
    + _banca(
        "linhaPar",
        "20309900001",
        "FULANO FICTÍCIO",
        "MESTRADO",
        "QUALIFICAÇÃO",
        "Estudo A",
        "16/12/2030",
    )
    + _banca(
        "linhaImpar",
        "20309900002",
        "BELTRANA FICTÍCIA",
        "MESTRADO",
        "DEFESA",
        "Estudo B",
        "01/12/2030",
    )
    + '<tr><td class="subFormulario" colspan="6">PROGRAMA FICTÍCIO DE FÍSICA</td></tr>'
    + _banca(
        "linhaPar",
        "20309900003",
        "CICRANO FICTÍCIO",
        "DOUTORADO",
        "DEFESA",
        "Estudo C",
        "05/12/2030",
    )
    + "</tbody></table>",
)

RESULTADO_POR_DATA = sc.interna(
    "Consulta Bancas de Defesas",
    FORM_DEFESAS
    + """<table class="listagem"><caption>Resultado da Busca (3)</caption><thead>
<tr><th>Matrícula</th><th colspan="2">Nome</th><th></th><th></th></tr>
<tr><th></th><th>Tipo</th><th>Título do Trabalho</th><th></th><th></th></tr></thead><tbody>
<tr><td class="subFormulario" colspan="6">PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO</td></tr>
<tr><td class="subFormulario" colspan="6">Bancas do dia 18/12/2030</td></tr>
<tr class="linhaPar"><td style="font-weight: bold;">20309900001</td>
<td colspan="2" style="font-weight: bold;">FULANO FICTÍCIO
 (MESTRADO)</td><td></td><td></td></tr>
<tr class="linhaPar"><td></td><td>DEFESA</td><td>Estudo A</td><td></td><td></td></tr>
<tr class="linhaPar"><td></td><td>QUALIFICAÇÃO</td><td>Estudo A0</td><td></td><td></td></tr>
<tr><td class="subFormulario" colspan="6">PROGRAMA FICTÍCIO DE FÍSICA</td></tr>
<tr class="linhaImpar"><td style="font-weight: bold;">20309900002</td>
<td colspan="2" style="font-weight: bold;">BELTRANA FICTÍCIA (DOUTORADO)</td><td></td><td></td>
</tr><tr class="linhaImpar"><td></td><td>DEFESA</td><td>Estudo B</td><td></td><td></td></tr>
<tr><td class="subFormulario" colspan="6">Bancas do dia 16/12/2030</td></tr>
<tr class="linhaPar"><td style="font-weight: bold;">20309900003</td>
<td colspan="2" style="font-weight: bold;">CICRANO FICTÍCIO (MESTRADO)</td><td></td><td></td></tr>
<tr class="linhaPar"><td></td><td>QUALIFICAÇÃO</td><td>Estudo C</td><td></td><td></td></tr>
</tbody></table>""",
)

FORM_CH = f"""<form id="form" name="form" method="post" action="{URL_CH}">
<input type="hidden" name="form" value="form" />
<table class="formulario"><tbody><tr><th class="required">Docente:</th><td>
<input id="form:nomeDocente" type="text" name="form:nomeDocente" onkeyup="A4J.AJAX.Submit('form',
event,{{'similarityGroupingId':'form:j_id_jsp_7_5','parameters':{{'form:j_id_jsp_7_5':'form:j_id_jsp_7_5'}} ,'containerId':'form:orientadorDocente'}} )" size="64" />
<div id="form:sbDocente" style="display:none"><table id="form:sbDocente:suggest"><tbody>
<tr style="display:none;"><td></td></tr></tbody></table></div>
<script type="text/javascript">new Richfaces.Suggestion('form','form:nomeDocente','form:sbDocente',{{'minChars':'1','onselect':function(suggestion,event){{A4J.AJAX.Submit('form',event,{{'similarityGroupingId':'form:sbDocente:j_id_jsp_7_11','parameters':{{'form:sbDocente:j_id_jsp_7_11':'form:sbDocente:j_id_jsp_7_11'}} ,'containerId':'form:orientadorDocente'}} )}},'implicitEventsQueue':'form:sbDocente','similarityGroupingId':'form:sbDocente','parameters':{{'ajaxSingle':'form:sbDocente','form:sbDocente':'form:sbDocente'}} ,'containerId':'form:orientadorDocente'}} );</script>
<input type="hidden" autocomplete="off" id="form:sbDocente_selection" name="form:sbDocente_selection" />
</td></tr>
<tr><th class="required">Período:</th><td><select id="form:selectMesInicio"
 name="form:selectMesInicio"><option value="1">Janeiro</option><option value="11"
 selected="selected">Novembro</option></select> / <input id="form:inputAnoInicio" type="text"
 name="form:inputAnoInicio" value="2030" /> até <select id="form:selectMesFinal"
 name="form:selectMesFinal"><option value="1">Janeiro</option><option value="12">Dezembro
</option></select> / <input id="form:inputAnoFinal" type="text" name="form:inputAnoFinal"
 value="2030" /></td></tr></tbody>
<tfoot><tr><td colspan="2"><input id="form:btnGerar" type="submit" name="form:btnGerar"
 value="Emitir Relat&oacute;rio" /><input id="form:btnCancelar" type="submit"
 name="form:btnCancelar" value="Cancelar" /></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id14" /></form>"""

PAGINA_CH = sc.interna("Relatório de Carga Horária Docente", FORM_CH)


def sugestoes(*nomes: str) -> str:
    linhas = "".join(
        f'<tr class="rich-sb-int richfaces_suggestionEntry"><td style="display: none;">{n}</td>'
        f'<td class="rich-sb-cell-padding">99999{i}</td><td class="rich-sb-cell-padding">{n}'
        "</td></tr>"
        for i, n in enumerate(nomes)
    )
    return (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
        '<table id="form:sbDocente:suggest" class="rich-sb-int-decor-table"><tbody>'
        f"{linhas}</tbody></table></body></html>"
    )


def _tab(rotulo: str, tabela: str) -> str:
    return (
        f'<div class="tab"><input id="t" name="tabs" type="checkbox"/><label for="t">{rotulo}'
        f'</label><div class="tab-content">{tabela}</div></div>'
    )


VAZIA = (
    '<table class="listagem"><tr class="linhaCinza"><th colspan="6">Nenhuma carga horária '
    "encontrada</th></tr></table>"
)
RELATORIO_CH = sc.interna(
    "Relatório de Carga Horária Docente",
    FORM_CH.replace(
        '</table>\n<input type="hidden" name="javax.faces.ViewState"',
        "</table>"
        + '<div id="form:j_1"><div class="formulario" id="grupos"><br/>'
        + '<div class="aba" id="divgrupo0"><h3>Carga Horária de Aulas</h3>'
        + _tab("1.1 - Aulas em Turmas do Nível Infantil", VAZIA)
        + _tab(
            "1.5 - Aulas em Cursos de Graduação",
            """<table class="listagem"><thead><tr><th class="colDescricao">Descrição</th>
<th class="colPeriodo">Período</th><th class="colCHSemanal">CH Semanal</th>
<th class="colCHTotal">CH Total</th></tr></thead><tbody>
<tr class="linhaPar"><td><span>TST0001 - COMPONENTE FICTÍCIO - Turma: 01</span></td>
<td><div align="center"><span>2030.1</span></div></td><td><div align="right">4.0h</div></td>
<td><div align="right">60h</div></td></tr>
<tr class="linhaImpar"><td><span>TST0002 - OUTRO COMPONENTE - Turma: 01</span></td>
<td><div align="center"><span>2030.1</span></div></td><td><div align="right">2.0h</div></td>
<td><div align="right">30h</div></td></tr></tbody></table>""",
        )
        + "</div>"
        + '<div class="aba" id="divgrupo1"><h3>Carga Horária de Atividades Auxiliares ao Ensino'
        + "</h3>"
        + _tab("2.1 - Atendimento a Alunos", "")
        + "</div>"
        + '<div class="aba" id="divgrupo2"><h3>Carga Horária de Orientações Acadêmicas</h3>'
        + _tab(
            "3.1 - Orientações Acadêmicas de Discentes de Graduação",
            """<table class="listagem"><thead><tr><th>Descrição</th><th>Período</th>
<th>CH Total</th></tr></thead><tbody><tr class="linhaPar"><td>20309900001 - FULANO FICTÍCIO
</td><td>2030.1</td><td>2h</td></tr><tr class="linhaImpar"><td>20309900002 - BELTRANA
FICTÍCIA</td><td>2030.1</td><td>2h</td></tr></tbody></table>""",
        )
        + "</div></div></div>"
        + '\n<input type="hidden" name="javax.faces.ViewState"',
    ),
)

# --------------------------------------------------------------------------- unitários


def test_data_br():
    assert bi.data_br("2030-12-01", "Data") == "01/12/2030"
    assert bi.data_br("1/2/2030", "Data") == "01/02/2030"
    assert bi.data_br(None, "Data") is None
    with pytest.raises(SigaaError, match="inválida"):
        bi.data_br("31/02/2030", "Data inicial")
    with pytest.raises(SigaaError, match="dd/mm/aaaa"):
        bi.data_br("amanhã", "Data inicial")


def test_parse_defesas_sem_dados_de_discente():
    defesas, total, msgs = bi.parse_defesas(RESULTADO_DEFESAS)
    assert total == 3 and msgs == []
    assert [(d.programa, d.nivel, d.tipo, d.titulo, d.data) for d in defesas] == [
        (
            "PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO",
            "MESTRADO",
            "QUALIFICAÇÃO",
            "Estudo A",
            "16/12/2030",
        ),
        ("PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO", "MESTRADO", "DEFESA", "Estudo B", "01/12/2030"),
        ("PROGRAMA FICTÍCIO DE FÍSICA", "DOUTORADO", "DEFESA", "Estudo C", "05/12/2030"),
    ]
    texto = json.dumps([bi.to_dict(d) for d in defesas], ensure_ascii=False)
    assert "FULANO" not in texto and "20309900001" not in texto


def test_parse_defesas_ordenadas_por_data():
    """Ordenado por data, o SIGAA agrupa em "Bancas do dia" (sem coluna Data; o cabeçalho
    só se repete quando a data muda) e o nível vem só no "(NÍVEL)" após o nome."""
    defesas, total, _ = bi.parse_defesas(RESULTADO_POR_DATA)
    assert total == 3
    assert [(d.programa, d.nivel, d.tipo, d.titulo, d.data) for d in defesas] == [
        ("PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO", "MESTRADO", "DEFESA", "Estudo A", "18/12/2030"),
        (
            "PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO",
            "MESTRADO",
            "QUALIFICAÇÃO",
            "Estudo A0",
            "18/12/2030",
        ),
        ("PROGRAMA FICTÍCIO DE FÍSICA", "DOUTORADO", "DEFESA", "Estudo B", "18/12/2030"),
        ("PROGRAMA FICTÍCIO DE FÍSICA", "MESTRADO", "QUALIFICAÇÃO", "Estudo C", "16/12/2030"),
    ]
    assert "FULANO" not in json.dumps([bi.to_dict(d) for d in defesas], ensure_ascii=False)


def test_parse_defesas_vazio_e_layout():
    vazio = sc.interna("Consulta Bancas de Defesas", FORM_DEFESAS, ops="Nenhuma banca encontrada.")
    assert bi.parse_defesas(vazio) == ([], 0, ["Ops! Nenhuma banca encontrada."])
    with pytest.raises(SigaaError, match="layout"):
        bi.parse_defesas(sc.interna("Outra", "<p>x</p>"))


def test_montar_busca_defesas_padrao_proximos_30_dias():
    form = bi.soup_of(FORM_DEFESAS).find("form")
    data, filtros = bi.montar_busca_defesas(form, None, None, None, None, None, None, None)
    hoje = bi.hoje_sigaa()
    assert filtros == {
        "data_inicio": hoje.strftime("%d/%m/%Y"),
        "data_fim": (hoje + timedelta(days=30)).strftime("%d/%m/%Y"),
    }
    assert data["formulario:checDataInicio"] == data["formulario:checDataFim"] == "on"
    assert data["formulario:ordenacao"] == "2"  # por data da banca
    assert data["formulario:buscar"] == "Buscar" and "formulario:cancelar" not in data
    assert "formulario:checkTipoBanca" not in data and "formulario:checkDiscente" not in data


def test_montar_busca_defesas_filtros():
    form = bi.soup_of(FORM_DEFESAS).find("form")
    data, filtros = bi.montar_busca_defesas(
        form,
        "amazônia",
        "defesa",
        "mestrado",
        "administração - 11.00.02",
        "Docente Fictício",
        None,
        None,
    )
    assert filtros == {
        "termo": "amazônia",
        "docente": "Docente Fictício",
        "tipo": "Defesa",
        "nivel": "MESTRADO",
        "programa": "PROGRAMA FICTÍCIO DE ADMINISTRAÇÃO - 11.00.02",
    }
    assert data["formulario:tipoBanca"] == "2" and data["formulario:nivelEnsino"] == "E"
    assert data["formulario:programa"] == "371"
    assert "formulario:checDataInicio" not in data
    with pytest.raises(SigaaError, match="Tipo de banca"):
        bi.montar_busca_defesas(form, None, "seminário", None, None, None, None, None)
    with pytest.raises(SigaaError, match="vários programas"):
        bi.montar_busca_defesas(form, None, None, None, "administração", None, None, None)


def test_parse_relatorio_ch_so_detalha_aulas():
    grupos, msgs = bi.parse_relatorio_ch(RELATORIO_CH)
    assert msgs == []
    assert [(g.titulo, g.ch_total) for g in grupos] == [
        ("Carga Horária de Aulas", 90),
        ("Carga Horária de Atividades Auxiliares ao Ensino", 0),
        ("Carga Horária de Orientações Acadêmicas", 4),
    ]
    aulas = grupos[0].subgrupos
    assert (aulas[0].quantidade, aulas[0].ch_total, aulas[0].itens) == (0, None, [])
    assert [(i.descricao, i.periodo, i.ch_semanal, i.ch_total) for i in aulas[1].itens] == [
        ("TST0001 - COMPONENTE FICTÍCIO - Turma: 01", "2030.1", "4.0h", 60),
        ("TST0002 - OUTRO COMPONENTE - Turma: 01", "2030.1", "2.0h", 30),
    ]
    orient = grupos[2].subgrupos[0]
    assert (orient.quantidade, orient.ch_total, orient.itens) == (2, 4, [])
    texto = json.dumps([bi.to_dict(g) for g in grupos], ensure_ascii=False)
    assert "FULANO" not in texto and "20309900001" not in texto


def test_docente_do_relatorio():
    assert bi.docente_do_relatorio(RELATORIO_CH) is None  # campo vazio: não confere
    html = RELATORIO_CH.replace('name="form:nomeDocente"', 'name="form:nomeDocente" value="X Y"')
    assert bi.docente_do_relatorio(html) == "X Y"


async def test_relatorio_ch_de_outro_docente_vira_erro():
    def rota(req, dados):
        if "ajaxSingle" in dados:
            return sc.html(sugestoes("DOCENTE FICTICIO UM"), "text/xml")
        if dados.get("AJAXREQUEST"):
            return sc.html("<?xml version='1.0'?><html><body></body></html>", "text/xml")
        return RELATORIO_CH.replace(
            'name="form:nomeDocente"', 'name="form:nomeDocente" value="OUTRO DOCENTE"'
        )

    fake = FakeSigaa(rotas=sc.rotas({"ch": PAGINA_CH}, {URL_CH: rota}))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="outro docente"):
        await bi.relatorio_ch(c, "docente ficticio um")
    await c.aclose()


def test_parse_form_ch_e_sugestoes():
    req = httpx.Request("POST", "https://x.br" + sc.PORTAL_PATH)
    f = bi.parse_form_ch(httpx.Response(200, text=PAGINA_CH, request=req))
    assert f.url == "https://x.br" + URL_CH
    assert (f.campo_nome, f.campo_selecao, f.container) == (
        "form:nomeDocente",
        "form:sbDocente_selection",
        "form:orientadorDocente",
    )
    assert f.param_sugestao == {"ajaxSingle": "form:sbDocente", "form:sbDocente": "form:sbDocente"}
    assert f.param_selecao == "form:sbDocente:j_id_jsp_7_11"
    assert f.botao == ("form:btnGerar", "Emitir Relatório")
    assert "form:btnCancelar" not in f.campos and "form:btnGerar" not in f.campos
    assert bi.parse_sugestoes_docente(sugestoes("DOCENTE UM", "DOCENTE DOIS")) == [
        "DOCENTE UM",
        "DOCENTE DOIS",
    ]
    assert bi.parse_sugestoes_docente("<html></html>") == []


def test_parse_acervo():
    with pytest.raises(SigaaError, match="erro interno"):
        bi.parse_acervo(sc.ERRO_INTERNO)
    pagina = sc.interna(
        "Acervo dos Docentes",
        """<table class="listagem"><thead><tr><th>Título</th><th>Autor</th><th>Ano</th></tr>
</thead><tbody><tr><td>Livro Fictício</td><td>DOCENTE UM</td><td>2030</td></tr>
<tr><td>Artigo Fictício</td><td>DOCENTE DOIS</td><td>2029</td></tr></tbody></table>""",
    )
    r = bi.parse_acervo(pagina, "livro")
    assert r["itens"] == [{"Título": "Livro Fictício", "Autor": "DOCENTE UM", "Ano": "2030"}]


# --------------------------------------------------------------------------- integração


async def test_buscar_defesas_envia_busca():
    def busca(req, dados):
        assert dados["formulario:checkTituloTrabalho"] == "on"
        assert dados["formulario:tituloTrabalho"] == "estudo"
        return RESULTADO_DEFESAS

    fake = FakeSigaa(
        rotas=sc.rotas({"defesas": sc.interna("Consulta", FORM_DEFESAS)}, {URL_DEFESAS: busca})
    )
    c = make_client(fake)
    r = await bi.buscar_defesas(c, termo="estudo", limite=2)
    assert r.total == 3 and len(r.defesas) == 2 and r.truncado
    assert [d.data for d in r.defesas] == ["01/12/2030", "05/12/2030"]  # cronológica
    assert r.filtros == {"termo": "estudo"}
    await c.aclose()


async def test_relatorio_ch_fluxo_completo():
    passos = []

    def rota(req, dados):
        if dados.get("AJAXREQUEST"):
            assert dados["AJAXREQUEST"] == "form:orientadorDocente"
            assert "form:btnGerar" not in dados
            if "ajaxSingle" in dados:
                passos.append(("sugestao", dados["form:nomeDocente"]))
                return sc.html(
                    sugestoes("DOCENTE FICTICIO UM", "DOCENTE FICTICIO DOIS"), "text/xml"
                )
            passos.append(("selecao", dados["form:sbDocente_selection"], dados["form:nomeDocente"]))
            assert dados["form:sbDocente:j_id_jsp_7_11"] == "form:sbDocente:j_id_jsp_7_11"
            return sc.html("<?xml version='1.0'?><html><body></body></html>", "text/xml")
        passos.append(("emitir", dados["form:nomeDocente"], dados["form:selectMesInicio"]))
        assert dados["form:btnGerar"] == "Emitir Relatório"
        ano = str(bi.hoje_sigaa().year - 1)
        assert (dados["form:inputAnoInicio"], dados["form:selectMesFinal"]) == (ano, "12")
        return RELATORIO_CH

    fake = FakeSigaa(rotas=sc.rotas({"ch": PAGINA_CH}, {URL_CH: rota}))
    c = make_client(fake)
    ano = bi.hoje_sigaa().year - 1
    r = await bi.relatorio_ch(c, "Docênte Fictício Dois", ano=ano, mes_inicio=3)
    assert passos == [
        ("sugestao", "docente ficticio dois"),
        ("selecao", "1", "DOCENTE FICTICIO DOIS"),
        ("emitir", "DOCENTE FICTICIO DOIS", "3"),
    ]
    assert r["docente_encontrado"] and r["docente"] == "DOCENTE FICTICIO DOIS"
    assert r["periodo"] == f"03/{ano} a 12/{ano}" and r["ch_total"] == 94
    # ambíguo: devolve candidatos e não emite relatório
    passos.clear()
    r = await bi.relatorio_ch(c, "docente ficticio")
    assert r["docente_encontrado"] is False
    assert r["candidatos"] == ["DOCENTE FICTICIO UM", "DOCENTE FICTICIO DOIS"]
    assert [p[0] for p in passos] == ["sugestao"]
    with pytest.raises(SigaaError, match="3 letras"):
        await bi.relatorio_ch(c, "ab")
    with pytest.raises(SigaaError, match="Meses"):
        await bi.relatorio_ch(c, "docente", mes_inicio=5, mes_fim=2)
    await c.aclose()


async def test_relatorio_ch_tenta_curinga_quando_nada_encontrado():
    consultas = []

    def rota(req, dados):
        if "ajaxSingle" in dados:
            consultas.append(dados["form:nomeDocente"])
            return sc.html(sugestoes(), "text/xml")
        raise AssertionError("não deveria emitir")

    fake = FakeSigaa(rotas=sc.rotas({"ch": PAGINA_CH}, {URL_CH: rota}))
    c = make_client(fake)
    r = await bi.relatorio_ch(c, "silva souza")
    assert consultas == ["silva souza", "%silva%souza"]
    assert r == {
        "docente_encontrado": False,
        "candidatos": [],
        "mensagem": "Nenhum docente encontrado com esse nome.",
    }
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(
        rotas=sc.rotas(
            {"acervo": sc.ERRO_INTERNO, "defesas": sc.interna("Consulta", FORM_DEFESAS)},
            {URL_DEFESAS: lambda req, dados: RESULTADO_DEFESAS},
        )
    )
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("buscas:")
    yield fake
    app.invalidar_cache("buscas:")


async def test_ferramentas(cliente_falso):
    r = await bi.defesas_pos_graduacao()
    assert r["total"] == 3 and r["defesas"][0]["titulo"] == "Estudo B"
    assert set(r["filtros"]) == {"data_inicio", "data_fim"}
    n = len(cliente_falso.posts)
    await bi.defesas_pos_graduacao()  # cache
    assert len(cliente_falso.posts) == n
    r = await bi.defesas_pos_graduacao(data_inicio="32/01/2030")
    assert set(r) == {"erro"}
    r = await bi.acervo_docentes()
    assert set(r) == {"erro"} and "Comportamento Inesperado" in r["erro"]
