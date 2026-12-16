"""Plano de curso, programa e avaliações: parsers (HTML sintético com a estrutura real da UNIR)
e navegação contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import plano_curso as pc
from sigaa_mcp.parsers import soup_of

from ..fake_sigaa import FakeSigaa, make_client

_JS = "if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{f}'),{{{p}}},'');}}return false"


def _onclick(form: str, params: str) -> str:
    return _JS.format(f=form, p=params)


def _item(n: int, texto: str) -> str:
    oc = _onclick("formMenu", f"'formMenu:j_id_jsp_7_{n}':'formMenu:j_id_jsp_7_{n}'")
    return f'<a href="#" onclick="{oc}">\n  <div class="itemMenu">{texto}</div>\n</a>'


AVISO_GLOBAL = (
    "<li>O sistema será reiniciado às 22:00 para fins de atualização de funcionalidades.<br/>"
    " Agradecemos a compreensão.</li>"
)

TURMA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  {_item(75, "Plano de Curso")}
  {_item(81, "Visualizar Programa")}
  {_item(124, "Avalia&#231;&#245;es")}
</form>
</body></html>
"""

PLANO = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">
<div id="painel-erros"><ul class="warning">{AVISO_GLOBAL}</ul></div>
<fieldset><legend>Plano de Curso</legend></fieldset>
<div class="descricaoOperacao"><p>Nesta página é possível visualizar o plano de curso.</p></div>
<table class="listagem" style="width:90%;">
  <caption>Metodologia de Ensino e Avaliação</caption>
  <tr><th style="width:200px;">Metodologia:</th>
      <td><p class="Tabela_Texto">Aulas expositivas de
        <strong>01 de março</strong> a 30 de junho, compreendendo:</p>
        <ul><li><p>aulas teóricas;</p></li><li><p>aulas práticas.</p></li></ul>
        <p>Texto final.<br/>Segunda linha.</p></td></tr>
  <tr><th>Procedimentos de Avaliação da Aprendizagem:</th>
      <td><p>Duas notas.</p><ul><li><p>MF = (N1 + N2) / 2</p></li></ul></td></tr>
  <tr><th>Horário de atendimento:</th><td>quarta-feira (manhã) sala 1</td></tr>
  <tr><th>Observações gerais:</th><td>Trazer notebook.</td></tr>
</table>
<div class="infoAltRem"><img src="/sigaa/img/report.png"/>: Programa atual do componente</div>
<form action="/sigaa/ava/PlanoCurso/visualizar.jsf" id="j_id_jsp_5_299" method="post"
      name="j_id_jsp_5_299">
<table class="listagem"><caption>Programa</caption>
  <tr><th>Programa atual do componente:</th><td colspan="2">
    <a href="#" onclick="{_onclick("j_id_jsp_5_299", "'j_id_jsp_5_299:j_id_jsp_5_300':'x','idComponente':'1'")}"
       title="Programa atual do componente"><img src="/sigaa/img/report.png"/></a></td></tr>
</table>
</form>
<table class="listagem" id="listaTopicosAula">
  <caption>Cronograma de Aulas</caption><thead><tr>
    <th scope="col"><p align="center">Início</p></th>
    <th scope="col"><p align="center">Fim</p></th>
    <th scope="col">Descrição</th></tr></thead>
  <tbody>
    <tr class="linhaPar"><td class="data"><div>02/03/2030</div></td>
      <td class="data"><div>02/03/2030</div></td>
      <td class="descricao"><div style="height:15px;">Apresentação da disciplina.</div></td></tr>
    <tr class="linhaImpar"><td class="data"><div>09/03/2030</div></td>
      <td class="data"><div>16/03/2030</div></td>
      <td class="descricao"><div>Unidade 1: fundamentos</div></td></tr>
  </tbody>
</table>
<table class="listagem" id="listaAvaliacoes">
  <caption>Avaliações</caption><thead><tr><th scope="col">Data</th>
    <th scope="col">Descrição</th></tr></thead>
  <tbody>
    <tr class="linhaPar"><td class="data">20/04/2030</td>
      <td class="descricao"><span>1ª Avaliação</span></td></tr>
    <tr class="linhaImpar"><td class="data">22/06/2030</td>
      <td class="descricao"><span>2ª Avaliação</span></td></tr>
  </tbody>
</table>
<div class="infoAltRem"><img src="/sigaa/img/destaque.png"/>: Referência consta na biblioteca</div>
<table class="listagem"><caption>Referências Básicas</caption><thead><tr>
  <th scope="col">Tipo de material</th><th scope="col">Descrição</th></tr></thead>
  <tbody>
    <tr class="linhaPar"><td>Livro</td><td>AUTOR, A. Livro Fictício. 1ª ed. 2020.</td></tr>
    <tr class="linhaImpar"><td>Outros</td>
      <td><img src="/sigaa/img/destaque.png"/> AUTORA, B. Apostila. 2021.</td></tr>
  </tbody>
</table>
<table class="listagem"><caption>Referências Complementares</caption><thead><tr>
  <th scope="col">Tipo de material</th><th scope="col">Descrição</th></tr></thead>
  <tbody></tbody>
</table>
</div></div>
</body></html>
"""

# Sem plano: o SIGAA devolve a página principal da turma com um aviso.
SEM_PLANO = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">
<div id="painel-erros"><ul class="warning">
  <li>Esta turma ainda não possui um plano cadastrado.</li>{AVISO_GLOBAL}</ul></div>
<form action="/sigaa/ava/index.jsf" id="formAva" method="post" name="formAva">
  <div class="intro-aval"><h4>Turma Virtual!</h4></div>
</form>
</div></div>
</body></html>
"""

PROGRAMA = """
<html><body>
<div id="relatorio-container">
<div id="relatorio-cabecalho"><span class="dataAtual"> Emitido em 01/01/2030 10:00 </span></div>
<div id="relatorio">
<table align="center" class="visualizacao">
  <tr><th width="30%">Componente Curricular:</th><td>ABC00001 -
        Disciplina Fictícia</td></tr>
  <tr><th>Carga Horária:</th><td>60 horas</td></tr>
  <tr><th>Unidade Responsável:</th><td>DEPARTAMENTO FICTÍCIO</td></tr>
  <tr><th>Tipo do Componente:</th><td>DISCIPLINA</td></tr>
  <tr><th>Pré-Requisitos:</th><td>ABC00000</td></tr>
  <tr><th>Ementa:</th><td><i> ementa não cadastrada </i></td></tr>
  <tr><th>Modalidade:</th><td>Presencial</td></tr>
</table>
<h3 align="center">Dados do Programa</h3>
<table class="programaRelatorio" width="100%;">
  <tr><td><b>Ano-Período:</b>
        2030.1
      </td></tr>
  <tr><th colspan="2">Objetivos:</th></tr>
  <tr><td class="itemPrograma" colspan="2">
        Objetivo fictício
        em duas linhas do código-fonte.</td></tr>
  <tr><th colspan="2">Conteúdo:</th></tr>
  <tr><td class="itemPrograma" colspan="2">Tópico A. Tópico B.</td></tr>
  <tr><th colspan="2">Competências e Habilidades:</th></tr>
  <tr><td class="itemPrograma" colspan="2">Resolver problemas.</td></tr>
  <tr><th colspan="2">Metodologia:</th></tr>
  <tr><td class="itemPrograma" colspan="2">Aulas.</td></tr>
  <span id="panelIR"><table class="rich-table" id="listaIndicacoesBasicas"><thead
    class="rich-table-thead"><tr class="rich-table-subheader">
    <th class="rich-table-subheadercell"><div>Tipo de material</div></th>
    <th class="rich-table-subheadercell"><div>Descrição</div></th>
    <th class="rich-table-subheadercell"><div></div></th></tr></thead>
    <tbody id="listaIndicacoesBasicas:tb">
      <tr class="rich-table-row linhaPar"><td class="rich-table-cell">Outros</td>
        <td class="rich-table-cell">AUTOR, A. Livro Fictício. 2020.</td>
        <td class="rich-table-cell"><form action="/sigaa/x.jsf" id="f0" method="post">
          <input name="f0" type="hidden" value="f0"/></form></td></tr>
    </tbody></table></span>
</table>
</div>
<div id="relatorio-rodape"><a href="javascript:history.back();"> Voltar </a></div>
</div>
</body></html>
"""

AVALIACOES = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">
<div id="painel-erros"><ul class="warning">{AVISO_GLOBAL}</ul></div>
<form action="/sigaa/ava/DataAvaliacao/listar.jsf" id="j_id_jsp_3_295" method="post">
<fieldset><legend>Datas de Avaliações</legend>
<div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
<table class="listing">
  <thead><tr><th>Data</th><th style="text-align:center;">Hora</th>
    <th style="text-align:left;">Descrição</th><th></th></tr></thead>
  <tbody>
    <tr class="even"><td class="first width75">20/04/2030</td>
      <td class="width120">14:00</td><td>1ª Avaliação</td>
      <td class="icon"><a href="#" title="Visualizar"
        onclick="{_onclick("j_id_jsp_3_295", "'j_id_jsp_3_295:j_id_jsp_3_297':'x','id':'1'")}"
        ><img src="/sigaa/ava/img/zoom.png"/></a></td></tr>
    <tr class="odd"><td class="first width75">22/06/2030</td>
      <td class="width120"></td><td>Seminário</td><td class="icon"></td></tr>
  </tbody>
</table>
</fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form>
</div></div>
</body></html>
"""

AVALIACOES_VAZIA = f"""
<html><body>
<div id="conteudo"><div id="painel-erros"><ul class="warning">{AVISO_GLOBAL}</ul></div>
<form action="/sigaa/ava/DataAvaliacao/listar.jsf" id="j_id_jsp_3_295" method="post">
<fieldset><legend>Datas de Avaliações</legend>
<p class="empty-listing">Nenhum item foi encontrado</p>
</fieldset></form></div>
</body></html>
"""

LAYOUT_DESCONHECIDO = "<html><body><div id='conteudo'><p>outra coisa</p></div></body></html>"


# --------------------------------------------------------------------------- utilitários


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("20/04/2030", "2030-04-20"),
        ("1/2/2030 14:00", "2030-02-01"),
        ("31/02/2030", None),
        ("", None),
    ],
)
def test_data_iso(texto, esperado):
    assert pc.data_iso(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"), [("14:00", "14:00"), ("8h30", "08:30"), ("", None), ("99:00", None)]
)
def test_hora_de(texto, esperado):
    assert pc.hora_de(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("ementa não cadastrada", None),
        ("Não informado", None),
        ("--", None),
        ("   ", None),
        ("Texto normal", "Texto normal"),
    ],
)
def test_valor_ou_none(texto, esperado):
    assert pc.valor_ou_none(texto) == esperado


def test_texto_formatado_preserva_paragrafos_e_inline():
    td = soup_of(
        "<td><p>Um <strong>dois</strong>\n   três</p><ul><li><p>item</p></li></ul>a<br/>b</td>"
    ).td
    assert pc.texto_formatado(td) == "Um dois três\n- item\na\nb"
    assert pc.texto_formatado(None) is None
    assert pc.texto_formatado(soup_of("<td> </td>").td) is None


# --------------------------------------------------------------------------- parsers


def test_parse_plano_curso():
    p = pc.parse_plano_curso(PLANO, "ABC00001")
    assert p.cadastrado is True
    assert p.turma == "ABC00001"
    assert p.metodologia.startswith("Aulas expositivas de 01 de março a 30 de junho")
    assert "- aulas teóricas;\n- aulas práticas." in p.metodologia
    assert p.metodologia.endswith("Texto final.\nSegunda linha.")
    assert p.procedimentos_avaliacao == "Duas notas.\n- MF = (N1 + N2) / 2"
    assert p.horario_atendimento == "quarta-feira (manhã) sala 1"
    assert p.objetivos is None  # seção ausente
    assert p.outros == {"Observações gerais": "Trazer notebook."}
    assert [(a.inicio, a.fim, a.periodo_texto) for a in p.cronograma] == [
        ("2030-03-02", "2030-03-02", "02/03/2030"),
        ("2030-03-09", "2030-03-16", "09/03/2030 a 16/03/2030"),
    ]
    assert p.cronograma[0].conteudo == "Apresentação da disciplina."
    assert [(a.data, a.data_texto, a.descricao) for a in p.avaliacoes] == [
        ("2030-04-20", "20/04/2030", "1ª Avaliação"),
        ("2030-06-22", "22/06/2030", "2ª Avaliação"),
    ]
    assert [(r.tipo, r.na_biblioteca) for r in p.referencias_basicas] == [
        ("Livro", False),
        ("Outros", True),
    ]
    assert p.referencias_complementares is None  # tabela vazia
    assert p.mensagens == []  # aviso global de reinício filtrado


def test_parse_plano_sem_cadastro():
    p = pc.parse_plano_curso(SEM_PLANO, "ABC00002")
    assert p.cadastrado is False
    assert p.mensagens == ["Esta turma ainda não possui um plano cadastrado."]
    assert p.metodologia is None and p.cronograma is None and p.referencias_basicas is None


def test_parse_plano_layout_desconhecido():
    with pytest.raises(SigaaError, match="formato inesperado"):
        pc.parse_plano_curso(LAYOUT_DESCONHECIDO)


def test_parse_programa():
    p = pc.parse_programa(PROGRAMA, "ABC00001")
    assert (p.codigo, p.componente) == ("ABC00001", "Disciplina Fictícia")
    assert p.carga_horaria == "60 horas"
    assert p.unidade == "DEPARTAMENTO FICTÍCIO"
    assert p.tipo == "DISCIPLINA"
    assert p.modalidade == "Presencial"
    assert p.pre_requisitos == "ABC00000"
    assert p.ementa is None  # "ementa não cadastrada"
    assert p.ano_periodo == "2030.1"
    assert p.objetivos == "Objetivo fictício em duas linhas do código-fonte."
    assert p.conteudo == "Tópico A. Tópico B."
    assert p.competencias == "Resolver problemas."
    assert p.outros == {"Metodologia": "Aulas."}
    assert [(r.tipo, r.descricao) for r in p.referencias_basicas] == [
        ("Outros", "AUTOR, A. Livro Fictício. 2020.")
    ]
    assert p.referencias_complementares is None
    assert p.co_requisitos is None and p.equivalencias is None


def test_parse_programa_layout_desconhecido_e_mensagem():
    with pytest.raises(SigaaError, match="formato inesperado"):
        pc.parse_programa(LAYOUT_DESCONHECIDO)
    html = '<ul class="erros"><li>Programa não encontrado.</li></ul>'
    assert pc.parse_programa(html).mensagens == ["Programa não encontrado."]


def test_parse_avaliacoes():
    r = pc.parse_avaliacoes(AVALIACOES, "ABC00001")
    assert [(a.data, a.data_texto, a.hora, a.descricao) for a in r.avaliacoes] == [
        ("2030-04-20", "20/04/2030", "14:00", "1ª Avaliação"),
        ("2030-06-22", "22/06/2030", None, "Seminário"),
    ]
    assert all(a.local is None and a.observacao is None for a in r.avaliacoes)
    assert r.mensagens == []


def test_parse_avaliacoes_colunas_extras():
    html = """<div id="conteudo"><fieldset><legend>Datas de Avaliações</legend>
      <table class="listing"><thead><tr><th>Descrição</th><th>Data</th><th>Hora</th>
      <th>Local</th><th>Observação</th></tr></thead><tbody>
      <tr><td>Prova</td><td>01/05/2030</td><td>08:00</td><td>Sala 3</td><td>--</td></tr>
      </tbody></table></fieldset></div>"""
    (a,) = pc.parse_avaliacoes(html).avaliacoes
    assert (a.descricao, a.data, a.hora, a.local, a.observacao) == (
        "Prova",
        "2030-05-01",
        "08:00",
        "Sala 3",
        None,
    )


def test_parse_avaliacoes_vazia_e_layout():
    r = pc.parse_avaliacoes(AVALIACOES_VAZIA)
    assert r.avaliacoes == []
    assert r.mensagens == ["Nenhum item foi encontrado"]
    with pytest.raises(SigaaError, match="formato inesperado"):
        pc.parse_avaliacoes(LAYOUT_DESCONHECIDO)


# --------------------------------------------------------------------------- integração


class Rotas:
    """Turma → item do menu (POST /sigaa/ava/index.jsf com o id do link)."""

    def __init__(self, plano=PLANO, programa=PROGRAMA, avaliacoes=AVALIACOES, ct=None):
        self.paginas = {
            "formMenu:j_id_jsp_7_75": plano,
            "formMenu:j_id_jsp_7_81": programa,
            "formMenu:j_id_jsp_7_124": avaliacoes,
        }
        self.ct = ct

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path = req.url.path
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in dados:
            return httpx.Response(200, text=TURMA)
        if path == "/sigaa/ava/index.jsf":
            for chave, html in self.paginas.items():
                if chave in dados:
                    assert dados["javax.faces.ViewState"] == "j_id10"
                    if chave.endswith("_81") and self.ct:
                        return httpx.Response(
                            200, content=b"%PDF-1.4", headers={"content-type": self.ct}
                        )
                    return httpx.Response(200, text=html)
        return None


async def test_fluxo_plano_de_curso():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await pc.obter_plano(c, "TST00001")
    assert r["cadastrado"] is True
    assert r["horario_atendimento"] == "quarta-feira (manhã) sala 1"
    assert r["cronograma"][1]["fim"] == "2030-03-16"
    assert fake.posts[-1][0] == "/sigaa/ava/index.jsf"
    assert "formMenu:j_id_jsp_7_75" in fake.posts[-1][1]
    await c.aclose()


async def test_fluxo_plano_sem_cadastro():
    c = make_client(FakeSigaa(rotas=[Rotas(plano=SEM_PLANO)]))
    r = await pc.obter_plano(c, "TST00001")
    assert r["cadastrado"] is False
    assert r["cronograma"] is None
    assert r["mensagens"] == ["Esta turma ainda não possui um plano cadastrado."]
    await c.aclose()


async def test_fluxo_programa_e_pdf():
    c = make_client(FakeSigaa(rotas=[Rotas()]))
    r = await pc.obter_programa(c, "TST00001")
    assert r["codigo"] == "ABC00001" and r["ementa"] is None
    await c.aclose()
    c = make_client(FakeSigaa(rotas=[Rotas(ct="application/pdf")]))
    r = await pc.obter_programa(c, "TST00001")
    assert "application/pdf" in r["aviso"]
    await c.aclose()


async def test_fluxo_avaliacoes_e_vazio():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await pc.obter_avaliacoes(c, "TST00001")
    assert [a["data"] for a in r["avaliacoes"]] == ["2030-04-20", "2030-06-22"]
    assert "formMenu:j_id_jsp_7_124" in fake.posts[-1][1]
    await c.aclose()
    c = make_client(FakeSigaa(rotas=[Rotas(avaliacoes=AVALIACOES_VAZIA)]))
    r = await pc.obter_avaliacoes(c, "TST00001")
    assert r["avaliacoes"] == [] and r["mensagens"]
    await c.aclose()


async def test_ferramentas_mcp(monkeypatch):
    c = make_client(FakeSigaa(rotas=[Rotas()]))
    monkeypatch.setattr(pc, "get_client", lambda: c)
    for prefixo in ("plano_curso:", "programa_componente:", "avaliacoes_turma:"):
        app.invalidar_cache(prefixo)
    plano = await pc.plano_de_curso("TST00001")
    assert plano["cadastrado"] is True
    assert (await pc.programa_componente("TST00001"))["componente"] == "Disciplina Fictícia"
    assert len((await pc.avaliacoes_turma("TST00001"))["avaliacoes"]) == 2
    # turma inexistente vira {"erro": ...} legível, sem exceção
    for ferramenta in (pc.plano_de_curso, pc.programa_componente, pc.avaliacoes_turma):
        r = await ferramenta("XYZ99999", atualizar=True)
        assert "erro" in r and "não encontrada" in r["erro"]
    for prefixo in ("plano_curso:", "programa_componente:", "avaliacoes_turma:"):
        app.invalidar_cache(prefixo)
    await c.aclose()


async def test_ferramenta_usa_cache(monkeypatch):
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    monkeypatch.setattr(pc, "get_client", lambda: c)
    app.invalidar_cache("plano_curso:")
    await pc.plano_de_curso("TST00001")
    n = len(fake.posts)
    await pc.plano_de_curso("tst00001")
    assert len(fake.posts) == n  # do cache
    await pc.plano_de_curso("TST00001", atualizar=True)
    assert len(fake.posts) > n
    app.invalidar_cache("plano_curso:")
    await c.aclose()
