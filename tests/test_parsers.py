from datetime import datetime

import pytest

from sigaa_mcp import jsf, parsers
from sigaa_mcp.erros import SigaaError, TurmaNaoEncontrada

from . import fixtures as fx


def test_parse_jsfcljs_extrai_form_e_parametros():
    soup = parsers.soup_of(fx.PORTAL)
    a = parsers.find_turma_link(fx.PORTAL, "TST00001")
    acao = jsf.parse_jsfcljs(a["onclick"])
    assert acao.form_id == "form"
    assert acao.params == {
        "form:j_id_jsp_111_41": "form:j_id_jsp_111_41",
        "frontEndIdTurma": "AAAA1111",
    }
    sub = jsf.build_submission(soup, acao, "https://sigaa.unir.br/sigaa/portais/x.jsf")
    assert sub.url == "https://sigaa.unir.br/sigaa/portais/discente/beta/discente.jsf"
    assert sub.data["javax.faces.ViewState"] == "j_id9"
    assert sub.data["frontEndIdTurma"] == "AAAA1111"


def test_submission_por_texto_do_link():
    soup = parsers.soup_of(fx.PORTAL)
    sub = jsf.submission_for_link(soup, "consultar minhas notas", "https://sigaa.unir.br/")
    assert "form:j_id_jsp_111_4" in sub.data


def test_turmas_do_portal():
    turmas = parsers.parse_turmas_portal(fx.PORTAL)
    assert [t.codigo for t in turmas] == ["TST00001", "TST00002"]
    assert turmas[0].nome == "Disciplina Exemplo"
    assert turmas[0].periodo == "2026.2"
    assert turmas[0].local == "Laboratório 1"
    assert turmas[0].horario.startswith("6T1234")


def test_find_turma_link_por_nome_parcial():
    assert parsers.find_turma_link(fx.PORTAL, "outra") is not None
    assert parsers.find_turma_link(fx.PORTAL, "disciplina") is None  # ambíguo


def test_relatorio_notas():
    periodos = parsers.parse_relatorio_notas(fx.NOTAS)
    assert [p.periodo for p in periodos] == ["2026.2", "2026.1"]
    atual = periodos[0].disciplinas[0]
    assert atual.notas["Unidade. 1"] == "8,0"
    assert atual.resultado is None and atual.situacao is None
    assert atual.faltas == "4"
    assert periodos[1].disciplinas[0].situacao == "APROVADO"


def test_frequencia():
    f = parsers.parse_frequencia(fx.FREQUENCIA)
    assert len(f.registros) == 2
    assert f.registros[1].situacao == "2 Falta(s)"
    assert f.resumo["Presenças Registradas"] == "74"
    assert f.resumo["Número de Aulas com Registro de Frequência"] == "96"
    assert f.resumo["Porcentagem de Frequência em relação a CH"] == "77%"
    assert len(f.resumo) == 5


def test_turma_virtual():
    tv = parsers.parse_turma_virtual(fx.TURMA_VIRTUAL, "TST00001")
    assert tv.topicos[0].titulo.startswith("Introdução")
    assert "Apresentação" in tv.topicos[0].conteudo
    urls = {l.texto: l.url for l in tv.topicos[0].links}
    assert urls["Aula 01.pdf"] is None
    assert urls["https://example.org/material"] == "https://example.org/material"
    blocos = {b.titulo: b.itens for b in tv.blocos}
    assert blocos["Atividades"] == ["07/12 - Nova tarefa: Projeto Final"]
    assert blocos["Avaliações"] == ["11/12 14:00 - 2ª Avaliação"]
    assert blocos["Notícias"] == ["Não há notícias cadastradas"]


def test_estado_login():
    assert parsers.is_login_page(fx.LOGIN)
    assert not parsers.is_logged_in(fx.LOGIN)
    assert parsers.is_logged_in(fx.PORTAL)
    assert "inválidos" in parsers.login_error(fx.LOGIN_ERRO)


# --------------------------------------------------------------------------- mensagens

MENSAGENS = """
<html><body>
<div id="painel-mensagens">
  <div class="alert alert-danger"><button class="close">×</button>
    Ops! Não há resultados liberados para consulta.</div>
  <div class="alert alert-warning">Manutenção: o SIGAA ficará fora do ar amanhã.</div>
</div>
<div id="painel-erros">
  <ul class="warning"><li>O sistema será reiniciado às 22:00 para fins de atualização.</li></ul>
  <ul class="info"><li>Operação realizada com sucesso!</li></ul>
  <ul class="erros"><li>Campo obrigatório não informado.</li>
    <li>Campo obrigatório não informado.</li></ul>
  <ul class="warning"><li>Prazo termina hoje.</li></ul>
</div>
<fieldset><legend>Notícias</legend><p class="empty-listing">Nenhum item foi encontrado</p>
</fieldset>
</body></html>
"""


def test_extract_messages_ordem_sem_globais_e_sem_repeticao():
    assert parsers.extract_messages(MENSAGENS) == [
        "Ops! Não há resultados liberados para consulta.",
        "Operação realizada com sucesso!",
        "Campo obrigatório não informado.",
        "Prazo termina hoje.",
        "Nenhum item foi encontrado",
    ]


def test_extract_messages_incluir_globais():
    msgs = parsers.extract_messages(MENSAGENS, incluir_globais=True)
    assert "Manutenção: o SIGAA ficará fora do ar amanhã." in msgs
    assert any("será reiniciado" in m for m in msgs)
    # o aviso global do portal (div.alert-warning) fica de fora por padrão
    assert parsers.extract_messages(fx.PORTAL) == []
    assert len(parsers.extract_messages(fx.PORTAL, incluir_globais=True)) == 1


def test_mensagens_por_tipo():
    tipos = parsers.mensagens_por_tipo(MENSAGENS)
    assert tipos == {
        "erros": [
            "Ops! Não há resultados liberados para consulta.",
            "Campo obrigatório não informado.",
        ],
        "info": ["Operação realizada com sucesso!", "Nenhum item foi encontrado"],
        "avisos": ["Prazo termina hoje."],
    }
    assert parsers.mensagens_por_tipo("<p>nada</p>") == {"erros": [], "info": [], "avisos": []}


def test_alerta_real_do_portal_beta():
    """``div.alert-danger > div.conteudo > p <b>Ops!</b> + ul > li`` (li sem classe)."""
    assert parsers.extract_messages(fx.PORTAL_OPS) == [
        "Ops! Funcionalidade indisponível no momento."
    ]
    assert parsers.mensagens_por_tipo(fx.PORTAL_OPS)["erros"] == [
        "Ops! Funcionalidade indisponível no momento."
    ]
    assert parsers.resultado_operacao(fx.PORTAL_OPS)["confirmado"] is False
    sucesso = fx.portal_com_alerta("success", "Sucesso", ["Renovação efetuada."])
    assert parsers.resultado_operacao(sucesso) == {
        "confirmado": True,
        "mensagens": ["Renovação efetuada."],
    }
    info = fx.portal_com_alerta("info", "Atenção", ["Item 1", "Item 2"])
    assert parsers.mensagens_por_tipo(info)["info"] == ["Item 1", "Item 2"]


def test_ul_sucesso_e_td_erro():
    html = "<div id='painel-erros'><ul class='sucesso'><li>Voto registrado.</li></ul></div>"
    assert parsers.resultado_operacao(html) == {
        "confirmado": True,
        "mensagens": ["Voto registrado."],
    }
    negado = "<table><tr><td class='erro'>Acesso Negado</td></tr></table>"
    assert parsers.mensagens_por_tipo(negado)["erros"] == ["Acesso Negado"]
    assert parsers.resultado_operacao(negado)["confirmado"] is False
    vazio = "<div><p class='vazio'>Nenhuma Atividade de Campo encontrada.</p></div>"
    assert parsers.extract_messages(vazio) == ["Nenhuma Atividade de Campo encontrada."]


def test_itens_do_alert_warning_que_nao_sao_o_aviso_global():
    """No portal beta, "sem dados" divide o ``ul`` (sem classe) do ``div.alert-warning`` com o
    aviso global de reinício: o item da consulta entra, o aviso global não."""
    html = fx.portal_com_alerta(
        "warning",
        "Atenção",
        ["Não foram encontradas bolsas remuneradas.", "O sistema será reiniciado às 22:00."],
    )
    assert parsers.extract_messages(html) == ["Não foram encontradas bolsas remuneradas."]
    assert parsers.mensagens_por_tipo(html)["avisos"] == [
        "Não foram encontradas bolsas remuneradas."
    ]
    assert "O sistema será reiniciado às 22:00." in parsers.extract_messages(
        html, incluir_globais=True
    )


def test_linha_vermelha_de_tabela_vazia():
    html = (
        "<table class='listagem'><tr><th>Ação</th><th>Situação</th></tr>"
        "<tr><td colspan='2' align='center'><font color='red'>Usuário atual não participa de "
        "ações.</font></td></tr><tr><td><font color='red'>REPROVADO</font></td><td>x</td></tr>"
        "</table>"
    )
    assert parsers.extract_messages(html) == ["Usuário atual não participa de ações."]


def test_pagina_de_erro_interno():
    html = (
        "<html><body><div id='painel-erro'><div id='mensagem-erro'>"
        "<h3>Comportamento Inesperado!</h3><p>Detalhes técnicos.</p></div></div></body></html>"
    )
    msg = parsers.erro_interno(html)
    assert msg is not None and "Comportamento Inesperado!" in msg and "erro interno" in msg
    assert parsers.mensagens_por_tipo(html)["erros"] == [msg]
    # numa escrita, erro interno não prova que nada foi gravado: resultado indefinido
    assert parsers.resultado_operacao(html) == {"confirmado": None, "mensagens": [msg]}
    assert parsers.erro_interno(fx.PORTAL) is None


def test_normalizar_e_data_hora_iso():
    assert parsers.normalizar("  Fórum   GERAL ") == "forum geral"
    assert parsers.sem_acento("Avaliação") == "Avaliacao"
    assert parsers.data_hora_iso("21/11/2023 23:59") == "2023-11-21T23:59"
    assert parsers.data_hora_iso("prazo 05/02/2026") == "2026-02-05"
    assert parsers.data_hora_iso("31/02/2026") is None and parsers.data_hora_iso(None) is None


def test_resultado_operacao():
    assert parsers.resultado_operacao(MENSAGENS)["confirmado"] is True
    so_erro = "<div id='painel-erros'><ul class='erros'><li>Prazo encerrado.</li></ul></div>"
    assert parsers.resultado_operacao(so_erro) == {
        "confirmado": False,
        "mensagens": ["Prazo encerrado."],
    }
    assert parsers.resultado_operacao("<p>ok?</p>") == {"confirmado": None, "mensagens": []}


# --------------------------------------------------------------------------- datas e períodos


def test_datas_hora_formatos_do_sigaa():
    fuso = parsers.FUSO_SIGAA
    assert parsers.datas_hora("de 01/12/2026 às 8h05 a 10/12/2026 às 23h59") == [
        datetime(2026, 12, 1, 8, 5, tzinfo=fuso),
        datetime(2026, 12, 10, 23, 59, tzinfo=fuso),
    ]
    ini, fim = parsers.intervalo_data_hora(
        "Inicia em 01/12/2026 às 0h 0 e finaliza em 10/12/2026 às 23h 59"
    )
    assert (ini.hour, fim.hour, fim.minute) == (0, 23, 59)
    assert parsers.data_hora("02/09/2026 08:15") == datetime(2026, 9, 2, 8, 15, tzinfo=fuso)
    # intervalo de datas sem hora não confunde "16" com hora
    assert [d.day for d in parsers.datas_hora("05/08/2026 - 16/12/2026")] == [5, 16]
    assert parsers.datas_hora("31/02/2026 e nada") == []
    assert parsers.intervalo_data_hora(None) == (None, None)


def test_formatar_e_ordenar_datas():
    dt = parsers.data_hora("05/08/2026 às 7h30")
    assert parsers.formatar_data_hora(dt) == "05/08/2026 07:30"
    assert parsers.formatar_data_hora(None) is None
    datas = ["01/01/2026", None, "02/09/2026 08:15", "02/09/2026", "inválida"]
    ordenadas = sorted(datas, key=parsers.data_ordenavel, reverse=True)
    assert ordenadas[:3] == ["02/09/2026 08:15", "02/09/2026", "01/01/2026"]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("De 05/08/2026 até 16/12/2026", ("2026-08-05", "2026-12-16")),
        ("10/10/2026", ("2026-10-10", "2026-10-10")),
        ("A partir de 01/03/2027", ("2027-03-01", None)),
        ("Não Definido", (None, None)),
    ],
)
def test_intervalo_iso(texto, esperado):
    assert parsers.intervalo_iso(texto) == esperado


def test_periodos():
    assert parsers.normalizar_periodo("Calendário 2026/2") == "2026.2"
    assert parsers.normalizar_periodo("2026-1") == "2026.1"
    assert parsers.normalizar_periodo("sem período") is None
    assert parsers.semestre_atual(fx.PORTAL) == "2026.2"
    assert parsers.semestre_atual("<p>nada</p>") is None
    assert parsers.hoje_sigaa().year >= 2026


def test_separar_titulo_data():
    assert parsers.separar_titulo_data("Aula (07/08/2026 - 07/08/2026)") == ("Aula", "07/08/2026")
    assert parsers.separar_titulo_data(" Aula  2 (07/08/2026 - 09/08/2026) ") == (
        "Aula 2",
        "07/08/2026 - 09/08/2026",
    )
    assert parsers.separar_titulo_data("Sem data") == ("Sem data", None)


def test_cabecalho_turma_virtual():
    assert parsers.cabecalho_turma_virtual(fx.TURMA_VIRTUAL) == {
        "codigo": "TST00001",
        "nome": "Disciplina Exemplo",
        "periodo": "2026.2",
    }
    vazio = parsers.cabecalho_turma_virtual("<p>sem cabeçalho</p>")
    assert vazio == {"codigo": None, "nome": None, "periodo": None}


def test_turmas_anteriores_e_escolha():
    linhas = parsers.linhas_turmas_anteriores(fx.TURMAS_ANTERIORES)
    assert [(t.periodo, t.codigo) for t, _ in linhas][:2] == [
        ("2026.2", "TST00001"),
        ("2026.1", "TST00009"),
    ]
    t, a = parsers.escolher_turma_anterior(linhas, "TST00010", "2024/1")  # período normalizado
    assert t.periodo == "2024.1" and "ID10B" in a["onclick"]
    with pytest.raises(TurmaNaoEncontrada):
        parsers.escolher_turma_anterior(linhas, "XYZ")
    with pytest.raises(SigaaError, match="ambígua") as e:
        parsers.escolher_turma_anterior(linhas, "TST00010")
    assert not isinstance(e.value, TurmaNaoEncontrada)


# --------------------------------------------------------------------------- respostas AJAX


def test_soup_ajax_sem_aviso_e_linhas_sugestao(recwarn):
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
        '<body><table id="form:suggestion:suggest">'
        '<tr class="richfaces_suggestionEntry"><td style="display:none">FULANO DE TAL (fulano)'
        "</td><td> Fulano  de Tal </td></tr>"
        '<tr class="richfaces_suggestionEntry"></tr>'
        '<tr class="outra"><td>ignorada</td></tr>'
        "</table></body></html>"
    )
    assert parsers.linhas_sugestao(xml) == [["FULANO DE TAL (fulano)", "Fulano de Tal"]]
    assert parsers.linhas_sugestao(xml, r"suggestion:suggest$") == parsers.linhas_sugestao(
        parsers.soup_ajax(xml)
    )
    assert parsers.linhas_sugestao(xml, r"^outra$") == []
    assert not [w for w in recwarn if "XMLParsedAsHTML" in type(w.message).__name__]


# --------------------------------------------------------------------------- portal x interna


def test_breadcrumb_e_eh_portal():
    assert parsers.eh_portal(fx.PORTAL) and parsers.eh_portal(fx.PORTAL_OPS)
    assert parsers.breadcrumb(fx.PORTAL) is None
    interna = (
        '<h2 class="title"><a href="/sigaa/portais/discente/discente.jsf">Portal do Discente</a>'
        ' &gt; Meus Projetos</h2><form id="form" action="/sigaa/portais/discente/discente.jsf">'
        "</form>"
    )
    assert parsers.breadcrumb(interna).name == "h2"
    assert not parsers.eh_portal(interna)  # breadcrumb vence o form#form do portal
    assert parsers.breadcrumb("<h2>Portal Discente &gt; X</h2>") is not None
    assert parsers.eh_portal('<div id="main-menu"></div>')
    menu = (
        "<a href=\"#\" onclick=\"jsfcljs(document.getElementById('f'),{'a':'a'},'')\">"
        "Consultar Adesões</a>"
    )
    assert parsers.eh_portal(menu, ["consultar adesoes"])
    assert not parsers.eh_portal(menu)  # sem marcas, um link só não basta
    assert not parsers.eh_portal('<a href="/x">Consultar Adesões</a>', ["Consultar Adesões"])
    assert not parsers.eh_portal("<p>Lista vazia</p>")


# --------------------------------------------------------------------------- tabelas

LISTAGEM = """
<table class="listagem"><caption>Solicitações</caption>
 <thead>
  <tr><th colspan="3">Agrupamento superior</th></tr>
  <tr><th>Código</th><th>Nome do Discente</th><th colspan="2">Situação*</th><th></th></tr>
 </thead>
 <tbody>
  <tr><td colspan="5" class="subFormulario">2026.1</td></tr>
  <tr><td>A1</td><td>FULANO DE TAL</td><td>Deferida</td><td>-</td>
      <td><a href="#" title="Visualizar"><img/></a><table><tr><td>aninhada</td></tr></table></td></tr>
  <tr><td>A2</td><td>CICLANO</td><td>--</td><td></td><td></td></tr>
  <tr><td><b>2026.2</b></td></tr>
  <tr><td>A3</td><td>BELTRANO</td><td>Em análise (fulano@gmail.com)</td><td>x</td><td></td></tr>
  <tr><th>Projeto</th><th>Matrícula</th></tr>
  <tr><td>P1</td><td>2023001234</td></tr>
  <tr class="vazio"><td>Nenhum item foi encontrado. Matrícula: 2023001234</td></tr>
  <tr><td colspan="5">Nenhum item foi encontrado. Matrícula: 2023001234</td></tr>
 </tbody>
 <tfoot><tr><td colspan="5">3 registro(s)</td></tr></tfoot>
</table>
"""


def test_cabecalho_e_linhas_proprias():
    tabela = parsers.soup_of(LISTAGEM).find("table")
    assert parsers.cabecalho_tabela(tabela) == [
        "Código",
        "Nome do Discente",
        "Situação",
        "Situação",
        "",
    ]
    linhas = parsers.linhas_proprias(tabela)
    assert len(linhas) == 9  # sem thead, tfoot e a linha da tabela aninhada
    sem_thead = parsers.soup_of("<table><tr><td>x</td></tr><tr><th>A</th><th>B</th></tr></table>")
    assert parsers.cabecalho_tabela(sem_thead.find("table")) == ["A", "B"]
    assert parsers.cabecalho_tabela(parsers.soup_of("<table></table>").find("table")) == []


def test_ler_tabela():
    tabela = parsers.soup_of(LISTAGEM).find("table")
    linhas, msgs = parsers.ler_tabela(tabela)
    # "Nome do Discente" é pessoal; "-"/"--"/"" ficam de fora; colspan repete o rótulo
    assert [li.campos for li in linhas] == [
        {"Código": "A1", "Situação": "Deferida"},
        {"Código": "A2"},
        {"Código": "A3", "Situação": "Em análise (fulano@gmail.com)"},
        {"Projeto": "P1"},  # cabeçalho novo no meio da tabela; "Matrícula" é pessoal
    ]
    assert linhas[0].celulas[-1].find("a")["title"] == "Visualizar" and linhas[0].grupo is None
    assert msgs == ["2026.1", "2026.2", "Nenhum item foi encontrado. Matrícula: 2023001234"]

    linhas, msgs = parsers.ler_tabela(tabela, grupos=True, anonimizar_textos=True, excluir=None)
    assert [(li.campos.get("Código"), li.grupo) for li in linhas] == [
        ("A1", "2026.1"),
        ("A2", "2026.1"),
        ("A3", "2026.2"),
        (None, "2026.2"),
    ]
    assert linhas[0].campos["Nome do Discente"] == "FULANO DE TAL"  # excluir=None
    assert linhas[2].campos["Situação"] == "Em análise ([e-mail omitido])"
    assert msgs == ["Nenhum item foi encontrado."]  # matrícula anonimizada


def test_ler_tabela_uma_coluna_e_vazia():
    html = (
        "<table class='listagem'><thead><tr><th>Arquivo</th></tr></thead>"
        "<tr><td>plano.pdf</td></tr></table>"
        "<table class='listagem'><tr><th>A</th><th>B</th></tr>"
        "<tr><td>Sem registros</td></tr></table>"
    )
    um, outro = parsers.soup_of(html).find_all("table")
    assert [li.campos for li in parsers.ler_tabela(um)[0]] == [{"Arquivo": "plano.pdf"}]
    assert parsers.ler_tabela(outro) == ([], ["Sem registros"])


def test_colunas_pessoais_e_anonimizar():
    for r in (
        "Nome",
        "Nome do Discente",
        "Matrícula",
        "CPF",
        "E-mail",
        "Telefone",
        "Interessado",
        "Manifestante",
        "Criada por",
        "Discente",
        "SIAPE",
    ):
        assert parsers.COLUNAS_PESSOAIS.match(parsers.normalizar(r)), r
    for r in ("Nome do Projeto", "Código", "Situação", "Título"):
        assert not parsers.COLUNAS_PESSOAIS.match(parsers.normalizar(r)), r
    texto = (
        "Ops! Matrícula: 2023001234. CPF 123.456.789-09, fone (69) 99999-1234, "
        "a@gmail.com e secretaria@unir.br"
    )
    assert parsers.anonimizar(texto) == (
        "Ops! CPF [CPF omitido], fone [telefone omitido], [e-mail omitido] e secretaria@unir.br"
    )


def test_indice_coluna():
    cab = ["#", "Componente Curricular", "Situação", "Situação Anterior", "Status"]
    assert parsers.indice_coluna(cab, "situa") == 2
    assert parsers.indice_coluna(cab, "status", "situacao") == 4  # prioridade dos prefixos
    assert parsers.indice_coluna(cab, "#") == 0
    assert parsers.indice_coluna(cab, "docente") is None
    assert parsers.indice_coluna(cab, "docente", padrao=1) == 1


@pytest.mark.parametrize(
    ("entrada", "saida"),
    [(None, None), ("", None), ("  -  ", None), ("--", None), ("---", None), (" a\n b ", "a b")],
)
def test_valor_ou_none(entrada, saida):
    assert parsers.valor_ou_none(entrada) == saida
