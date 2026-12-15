from sigaa_mcp import jsf, parsers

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
