"""Feature integralizacao: resumo do portal e componentes obrigatórios pendentes.

HTML sintético com a mesma estrutura das páginas reais (veja docs/features/integralizacao.md).
"""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import integralizacao as ig
from sigaa_mcp.models import NotaDisciplina, PeriodoNotas, to_dict

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
BUSCA_PATH = "/sigaa/geral/estrutura_curricular/busca_geral.jsf"
LISTA_PATH = "/sigaa/graduacao/curriculo/lista.jsf"


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f"{texto}</a></li>"
    )


CABECALHO_BETA = """
<div class="painel-usuario-identificacao">
  <div>Olá, <span>FULANO FICTICIO</span></div>
  <div >Curso Fictício - Bacharelado</div>
  <div class="matricula"><small>Semestre atual: <span>2030.1</span></small></div>
</div>
<ul id="detalhes-usuario">
  <li><table><tr><td class="detalhes-usuario-matricula"><small>209900001</small></td></tr>
  <tr><td class="detalhes-usuario-nome"><span>FULANO FICTICIO</span></td></tr></table></li>
  <li class="detalhes-usuario-ch">
    <table>
      <tr><td><abbr title="Carga horária">CH.</abbr> obrigatória pendente </td>
          <td align="right"> 140 </td></tr>
      <tr><td><abbr title="Carga horária">CH.</abbr> optativa pendente </td>
          <td align="right"> 60 </td></tr>
      <tr><td><abbr title="Carga horária">CH.</abbr> total do currículo </td>
          <td align="right"> 3000 </td></tr>
    </table>
    <li><div class="progress"><div class="progress-bar" role="progressbar" aria-valuenow="60"
        style="width: 91%"> 91% </div></div></li>
  </li>
</ul>
"""

PORTAL_BETA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
{CABECALHO_BETA}
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id1">
  <ul>
    {_link("j_id_jsp_900_1", "Consultar Minhas Notas")}
    {_link("j_id_jsp_900_2", "Consultar Estrutura Curricular")}
  </ul>
</form>
</body></html>
"""

PORTAL_CLASSICO = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
{CABECALHO_BETA}
<div id="agenda-docente">
  <h4> Dados Institucionais </h4>
  <table>
    <tr><td> Matrícula: </td><td> 209900001 </td></tr>
    <tr><td valign="top"> Curso: </td><td> CURSO FICTÍCIO/DXX - CIDADE - BACHARELADO -
      MT </td></tr>
    <tr><td> Nível: </td><td> GRADUAÇÃO </td></tr>
    <tr><td> Status: </td><td> ATIVO </td></tr>
    <tr><td> E-Mail: </td><td> fulano@example.org... </td></tr>
    <tr><td> Entrada: </td><td> 2026.1</td></tr>
    <tr><td colspan="2">
      <table width="100%"><tr>
        <td><acronym title="Média de Conclusão">MC:</acronym></td>
        <td align="right"><div style="margin-right:15px;">8.0</div></td>
      </tr></table>
    </td></tr>
    <tr><td colspan="2">
      <i><center>Integralizações:</center></i>
      <table>
        <tr><td> CH. Obrigatória Pendente </td><td align="right"> 140 </td></tr>
        <tr><td> CH. Optativa Pendente </td><td align="right"> 60 </td></tr>
        <tr><td> CH. Total Currículo </td><td align="right"> 3000 </td></tr>
        <tr><td> CH. Complementar Pendente </td><td align="right"> 200 </td></tr>
        <tr><td colspan="2" style="background: white;">
          <div style="border: thin; width: 75.1234%; background: silver;">&nbsp;</div>
        </td></tr>
        <tr><td colspan="2" align="center"> 75% Integralizado </td></tr>
      </table>
    </td></tr>
  </table>
</div>
</body></html>
"""

BUSCA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div id="conteudo">
<form id="busca" name="busca" method="post" action="{BUSCA_PATH}">
  <input type="hidden" name="busca" value="busca" />
  <table class="formulario">
    <tr><td><input id="busca:checkCurso" type="checkbox" name="busca:checkCurso" /></td>
      <td><select id="busca:curso" name="busca:curso" onchange="submit();">
        <option value="0" selected="selected">--&gt; SELECIONE &lt;--</option>
        <option value="111">CURSO FICTÍCIO/DXX - CIDADE - LICENCIATURA</option>
        <option value="222">CURSO FICTÍCIO/DXX - CIDADE</option>
        <option value="333">CURSO FICTÍCIO/DXX - CIDADE - BACHARELADO</option>
      </select></td></tr>
    <tr><td><input id="busca:checkMatriz" type="checkbox" name="busca:checkMatriz" /></td>
      <td><select id="busca:matriz" name="busca:matriz">
        <option value="0">--&gt; SELECIONE &lt;--</option></select></td></tr>
    <tr><td><input id="busca:checkCodigo" type="checkbox" name="busca:checkCodigo" /></td>
      <td><input id="busca:codigo" type="text" name="busca:codigo" /></td></tr>
    <tr><td><input id="busca:somenteAtivas" type="checkbox" name="busca:somenteAtivas"
      checked="checked" /></td></tr>
    <tr><td><input id="busca:btnBuscar" type="submit" name="busca:btnBuscar" value="Buscar" />
      <input id="busca:btnCancelar" type="submit" name="busca:btnCancelar" value="Cancelar" />
    </td></tr>
  </table>
  <input type="hidden" name="javax.faces.ViewState" value="j_id2" />
</form>
</div></body></html>
"""


def _linha(codigo: str, matriz: str) -> str:
    acao = (
        "if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('resultado'),"
        f"{{'resultado:relatorio':'resultado:relatorio','id':'9{codigo}'}},'');}}return false"
    )
    return f"""
    <tr class="linhaPar"><td>{codigo}</td><td style="text-align: center">2020.1</td>
      <td>{matriz}</td><td>CONSOLIDADA</td>
      <td><a id="resultado:detalhar" href="#" title="Detalhar" onclick="x()">v</a></td>
      <td><a id="resultado:relatorio" href="#" title="Relat&oacute;rio da Estrutura Curricular"
        onclick="{acao}" class="noborder"><img src="/sigaa/img/report.png" /></a></td>
    </tr>"""


def _lista(*linhas: str) -> str:
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<form id="resultado" name="resultado" method="post" action="{LISTA_PATH}">
  <input type="hidden" name="resultado" value="resultado" />
  <table class="listagem">
    <caption class="listagem">Lista de Estruturas Curriculares Encontradas ({len(linhas)})</caption>
    <thead><tr><td>Cód</td><td style="text-align: center">Ano-Período</td>
      <td>Matriz Curricular</td><td>Situação</td><td></td><td></td></tr></thead>
    {"".join(linhas)}
  </table>
  <input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form>
</body></html>
"""


def _componente(codigo: str, nome: str, ch: int, natureza: str, tipo: str = "DISCIPLINA"):
    return f"""
    <tr class="componentes"><td>{codigo}</td><td> {nome} - {ch}h </td>
      <td style="font-size: 0.9em;"> {ch}h Aula </td><td><small> {tipo} </small></td>
      <td width="8%"><small>{natureza}</small></td></tr>"""


CABECALHO_COMPONENTES = """
    <tr class="header"><td colspan="2" width="65%">Componente Curricular</td>
      <td width="15%">CH Detalhada</td><td width="13%">Tipo</td>
      <td width="12%">Natureza</td></tr>"""


def _relatorio(codigo: str, ch_minima: int = 3000) -> str:
    return f"""
<html><body>
<h3 class="tituloTabela">Dados da Estrutura Curricular</h3>
<table class="formulario" width="100%">
  <tr><th width="48%">Código: </th><td>{codigo}</td></tr>
  <tr><th>Matriz Curricular: </th><td>CURSO FICTÍCIO - CIDADE - BACHARELADO - MT</td></tr>
  <tr><th>Período Letivo de Entrada em Vigor: </th><td>2020 . 1</td></tr>
  <tr><td colspan="2" class="subFormulario">Prazos e Cargas Horárias</td></tr>
  <tr><th valign="top">Carga Horária Mínima: </th><td>{ch_minima}h</td></tr>
  <tr><th>Total:</th><td> 2400h </td></tr>
  <tr><th width="48%">Carga Horária Optativa Mínima: </th><td>320h</td></tr>
  <tr><th width="48%">Carga Horária Complementar Mínima: </th><td>200h</td></tr>
  <tr><th>Prazo Para Conclusão (em semestres): </th><td><table><tr>
    <th>Mínimo: </th><td> 8 &nbsp</td><th>Médio: </th><td> 8 &nbsp</td>
    <th>Máximo: </th><td> 12 &nbsp</td></tr></table></td></tr>
  <tr><td colspan="2"><table>
    <tr class="tituloRelatorio"><td colspan="5">Componentes Optativos</td></tr>
    {CABECALHO_COMPONENTES}
    {_componente("TST00090", "Optativa Fictícia", 80, "OPTATIVO")}
    <tr><td colspan="5"><b>CH Total:</b> 80h</td></tr>
    <tr class="tituloRelatorio"><td colspan="5"> 1&#186; N&#237;vel </td></tr>
    {CABECALHO_COMPONENTES}
    {_componente("TST00001", "Cálculo Fictício", 60, "OBRIGATORIO")}
    {_componente("TST00002", "Lógica Fictícia", 100, "OBRIGATORIO")}
    <tr class="tituloRelatorio"><td colspan="5"> 8&#186; N&#237;vel </td></tr>
    {CABECALHO_COMPONENTES}
    {_componente("TST00008", "Redes Fictícias", 60, "OBRIGATORIO")}
    {_componente("TST00200", "TCC", 80, "OBRIGATORIO", "TRABALHO DE CONCLUSÃO DE CURSO")}
  </table></td></tr>
</table>
<div id="divAutenticacao"><h4>ATENÇÃO</h4></div>
</body></html>
"""


def _notas(*periodos: tuple[str, list[tuple[str, str]]]) -> str:
    tabelas = ""
    for periodo, linhas in periodos:
        trs = "".join(
            f'<tr class="linha"><td>{c}</td><td>Disc</td><td class="nota">8,0</td>'
            f'<td class="nota">0</td><td class="situacao">{s}</td></tr>'
            for c, s in linhas
        )
        tabelas += f"""
<table class="tabelaRelatorio"><caption>{periodo}</caption>
  <thead><tr><th>Código</th><th>Disciplina</th><th>Resultado</th><th>Faltas</th>
  <th>Situação</th></tr></thead><tbody>{trs}</tbody></table>"""
    return f'<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{tabelas}</body></html>'


# TST00001 aprovado; TST00002 sem registro (aproveitamento); TST00008 e TST00200 em andamento.
NOTAS = _notas(
    ("2030.1", [("TST00008", "--"), ("TST00200", "--")]),
    ("2026.1", [("TST00001", "APROVADO"), ("TST00090", "APROVADO")]),
)


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(lista: str | None = None, classico: str | None = PORTAL_CLASSICO, notas=NOTAS):
    lista = lista or _lista(_linha("50001", "CURSO FICTÍCIO - Presencial - MT"))

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL_BETA)
        if req.method == "GET" and path == ig.PORTAL_CLASSICO:
            return _html(classico) if classico else httpx.Response(404)
        if req.method == "POST" and path == PORTAL_PATH:
            if "form:j_id_jsp_900_1" in dados:
                return _html(notas)
            if "form:j_id_jsp_900_2" in dados:
                return _html(BUSCA)
        if req.method == "POST" and path == BUSCA_PATH and "busca:btnBuscar" in dados:
            return _html(lista)
        if req.method == "POST" and path == LISTA_PATH and "resultado:relatorio" in dados:
            codigo = dados["id"][1:]
            return _html(_relatorio(codigo, ch_minima=3000 if codigo != "50002" else 2000))
        return None

    return [rota]


# --------------------------------------------------------------------------- unitários


def test_parse_integralizacao_portal_classico():
    r = ig.parse_integralizacao(PORTAL_CLASSICO)
    assert r.fonte == "portal_classico"
    assert r.curso == "CURSO FICTÍCIO/DXX - CIDADE - BACHARELADO - MT"
    assert (r.nivel, r.status, r.entrada, r.semestre_atual) == (
        "GRADUAÇÃO",
        "ATIVO",
        "2026.1",
        "2030.1",
    )
    assert r.ch_obrigatoria_pendente == 140
    assert r.ch_optativa_pendente == 60
    assert r.ch_complementar_pendente == 200
    assert r.ch_total_curriculo == 3000
    assert r.percentual_integralizado == 75.12
    assert r.textos_originais["Integralizado"] == "75% Integralizado"
    assert r.textos_originais["CH. Complementar Pendente"] == "200"


def test_parse_integralizacao_nao_devolve_dados_pessoais():
    texto = json.dumps(to_dict(ig.parse_integralizacao(PORTAL_CLASSICO)), ensure_ascii=False)
    for pessoal in ("FULANO", "209900001", "example.org", "Matrícula", "E-Mail"):
        assert pessoal not in texto


def test_parse_integralizacao_portal_beta():
    r = ig.parse_integralizacao(PORTAL_BETA)
    assert r.fonte == "portal_beta"
    assert r.curso == "Curso Fictício - Bacharelado"
    assert r.semestre_atual == "2030.1"
    assert (r.ch_obrigatoria_pendente, r.ch_optativa_pendente, r.ch_total_curriculo) == (
        140,
        60,
        3000,
    )
    assert r.ch_complementar_pendente is None
    # o texto da barra vale; aria-valuenow (60) não reflete o progresso real
    assert r.percentual_integralizado == 91.0
    assert r.status is None


def test_parse_integralizacao_sem_quadro():
    with pytest.raises(SigaaError, match="integralização não encontrado"):
        ig.parse_integralizacao("<html><body><p>outra página</p></body></html>")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [(" 140 ", 140), ("4000h", 4000), ("1.200", 1200), ("--", None), ("", None)],
)
def test_inteiro(texto, esperado):
    assert ig._inteiro(texto) == esperado


def test_parse_lista_estruturas():
    html = _lista(
        _linha("50001", "CURSO FICTÍCIO - Presencial - MT"),
        _linha("50002", "CURSO FICTÍCIO - Presencial - N"),
    )
    linhas = ig.parse_lista_estruturas(html)
    assert [ln.codigo for ln in linhas] == ["50001", "50002"]
    assert linhas[0].ano_periodo == "2020.1"
    assert linhas[0].matriz == "CURSO FICTÍCIO - Presencial - MT"
    assert linhas[0].situacao == "CONSOLIDADA"
    assert ig._link_relatorio(html, "50002") is not None
    assert ig._link_relatorio(html, "99999") is None


def test_filtrar_turno():
    linhas = ig.parse_lista_estruturas(
        _lista(
            _linha("50001", "CURSO FICTÍCIO - Presencial - MT"),
            _linha("50002", "CURSO FICTÍCIO - Presencial - N"),
        )
    )
    assert [ln.codigo for ln in ig._filtrar_turno(linhas, "n")] == ["50002"]
    assert len(ig._filtrar_turno(linhas, "")) == 2
    assert len(ig._filtrar_turno(linhas, "vespertino")) == 2  # nenhum casa: mantém todos


def test_opcao_curso_prefere_a_mais_longa():
    form = ig.soup_of(BUSCA).find("form", id="busca")
    assert ig._opcao_curso(form, "CURSO FICTÍCIO/DXX - CIDADE - BACHARELADO - MT") == (
        "333",
        "curso ficticio/dxx - cidade - bacharelado",
    )
    assert ig._opcao_curso(form, "OUTRO CURSO") is None


def test_parse_estrutura_curricular():
    e = ig.parse_estrutura_curricular(_relatorio("50001"))
    assert e.codigo == "50001"
    assert e.matriz == "CURSO FICTÍCIO - CIDADE - BACHARELADO - MT"
    assert e.periodo_vigor == "2020.1"
    assert (e.ch_minima, e.ch_obrigatoria, e.ch_optativa_minima, e.ch_complementar_minima) == (
        3000,
        2400,
        320,
        200,
    )
    assert e.prazo_semestres == {"minimo": 8, "medio": 8, "maximo": 12}
    assert [c.codigo for c in e.componentes] == [
        "TST00090",
        "TST00001",
        "TST00002",
        "TST00008",
        "TST00200",
    ]
    tcc = e.componentes[-1]
    assert (tcc.nome, tcc.ch, tcc.natureza, tcc.nivel) == ("TCC", 80, "OBRIGATORIO", "8º Nível")
    assert tcc.tipo == "TRABALHO DE CONCLUSÃO DE CURSO"
    assert e.componentes[0].natureza == "OPTATIVO"
    assert e.componentes[0].nivel == "Componentes Optativos"


def test_parse_estrutura_curricular_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecido"):
        ig.parse_estrutura_curricular("<html><body><p>nada</p></body></html>")


def _periodo(periodo: str, *linhas: tuple[str, str | None]) -> PeriodoNotas:
    return PeriodoNotas(
        periodo=periodo,
        disciplinas=[NotaDisciplina(codigo=c, disciplina="D", situacao=s) for c, s in linhas],
    )


ESTRUTURA = ig.parse_estrutura_curricular(_relatorio("50001"))
NOTAS_MODELO = [
    _periodo("2030.1", ("TST00008", None), ("TST00200", None)),
    _periodo("2026.1", ("TST00001", "APROVADO POR NOTA")),
]


def test_pendentes_so_em_andamento_conferem():
    # SIGAA: 140 h pendentes = TST00008 (60) + TST00200 (80); TST00002 sem nota = aproveitado
    r = ig.calcular_pendentes(ESTRUTURA, NOTAS_MODELO, 140, "2030.1")
    assert r.conferido is True
    assert [c.codigo for c in r.pendentes] == ["TST00008", "TST00200"]
    assert {c.situacao for c in r.pendentes} == {"em_andamento"}
    assert r.ch_pendentes_listados == 140
    assert r.integralizados_sem_registro_de_nota == ["TST00002"]
    assert r.possivelmente_pendentes == []
    assert r.total_obrigatorios == 4
    assert r.curriculo["codigo"] == "50001" and "componentes" not in r.curriculo


def test_pendentes_todos_conferem():
    r = ig.calcular_pendentes(ESTRUTURA, NOTAS_MODELO, 240, "2030.1")
    assert r.conferido is True
    assert [(c.codigo, c.situacao) for c in r.pendentes] == [
        ("TST00002", "nao_cursado"),
        ("TST00008", "em_andamento"),
        ("TST00200", "em_andamento"),
    ]
    assert r.integralizados_sem_registro_de_nota == []


def test_pendentes_nao_conferem():
    notas = [
        *NOTAS_MODELO,
        _periodo("2025.2", ("TST00002", "REPROVADO")),
    ]
    r = ig.calcular_pendentes(ESTRUTURA, notas, 500, "2030.1")
    assert r.conferido is False
    assert [c.codigo for c in r.pendentes] == ["TST00008", "TST00200"]
    [talvez] = r.possivelmente_pendentes
    assert (talvez.codigo, talvez.situacao) == ("TST00002", "sem_aprovacao")
    assert (talvez.ultima_situacao_sigaa, talvez.ultimo_periodo) == ("REPROVADO", "2025.2")
    assert "500 h" in r.observacao and "baixar_historico" in r.observacao


def test_pendentes_sem_ch_do_sigaa_usa_periodo_mais_recente():
    r = ig.calcular_pendentes(ESTRUTURA, NOTAS_MODELO, None)
    assert r.conferido is False
    assert [(c.codigo, c.situacao) for c in r.pendentes] == [
        ("TST00002", "nao_cursado"),
        ("TST00008", "em_andamento"),
        ("TST00200", "em_andamento"),
    ]


def test_pendentes_nada_pendente():
    notas = [
        _periodo(
            "2029.2",
            ("TST00001", "APROVADO"),
            ("TST00002", "DISPENSADO"),
            ("TST00008", "APROVADO POR MÉDIA"),
            ("TST00200", "APROVADO"),
        )
    ]
    r = ig.calcular_pendentes(ESTRUTURA, notas, 0, "2030.1")
    assert r.conferido is True and r.pendentes == [] and r.ch_pendentes_listados == 0


# --------------------------------------------------------------------------- integração


async def test_buscar_integralizacao_usa_portal_classico():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await ig.buscar_integralizacao(c)
    assert r.fonte == "portal_classico" and r.ch_complementar_pendente == 200
    # somente o login é POST: o resumo vem de dois GETs
    assert [p for p, _ in fake.posts if not p.startswith("/sigaa/logar.do")] == []
    await c.aclose()


async def test_buscar_integralizacao_cai_para_o_portal_beta():
    c = make_client(FakeSigaa(rotas=_rotas(classico=None)))
    r = await ig.buscar_integralizacao(c)
    assert r.fonte == "portal_beta" and r.ch_obrigatoria_pendente == 140
    await c.aclose()


async def test_buscar_pendentes_fluxo_completo():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await ig.buscar_pendentes(c)
    assert r.conferido is True
    assert [p.codigo for p in r.pendentes] == ["TST00008", "TST00200"]
    assert r.curriculo["codigo"] == "50001"
    busca = next(d for p, d in fake.posts if p == BUSCA_PATH)
    assert busca["busca:curso"] == "333"
    assert busca["busca:checkCurso"] == "on"
    assert busca["busca:btnBuscar"] == "Buscar"
    assert "busca:btnCancelar" not in busca
    assert busca["busca:somenteAtivas"] == "on"
    relatorio = next(d for p, d in fake.posts if p == LISTA_PATH)
    assert relatorio["id"] == "950001"
    await c.aclose()


async def test_buscar_pendentes_filtra_turno():
    lista = _lista(
        _linha("50003", "CURSO FICTÍCIO - Presencial - N"),
        _linha("50001", "CURSO FICTÍCIO - Presencial - MT"),
    )
    fake = FakeSigaa(rotas=_rotas(lista=lista))
    c = make_client(fake)
    r = await ig.buscar_pendentes(c)
    assert r.curriculo["codigo"] == "50001"
    assert [d["id"] for p, d in fake.posts if p == LISTA_PATH] == ["950001"]
    await c.aclose()


async def test_buscar_pendentes_desempata_pela_ch_total():
    lista = _lista(
        _linha("50002", "CURSO FICTÍCIO - Presencial - MT"),
        _linha("50001", "CURSO FICTÍCIO - Presencial - MT"),
    )
    c = make_client(FakeSigaa(rotas=_rotas(lista=lista)))
    r = await ig.buscar_pendentes(c)
    assert r.curriculo["codigo"] == "50001"  # 50002 tem CH mínima 2000 (portal: 3000)
    await c.aclose()


async def test_buscar_pendentes_ambiguo_pede_curriculo():
    lista = _lista(
        _linha("50001", "CURSO FICTÍCIO - Presencial - MT"),
        _linha("50004", "CURSO FICTÍCIO - Presencial - MT"),
    )
    c = make_client(FakeSigaa(rotas=_rotas(lista=lista)))
    with pytest.raises(SigaaError, match="parâmetro curriculo"):
        await ig.buscar_pendentes(c)
    await c.aclose()


async def test_buscar_pendentes_com_codigo_do_curriculo():
    fake = FakeSigaa(rotas=_rotas())
    c = make_client(fake)
    r = await ig.buscar_pendentes(c, curriculo="50001")
    assert r.curriculo["codigo"] == "50001"
    busca = next(d for p, d in fake.posts if p == BUSCA_PATH)
    assert busca["busca:checkCodigo"] == "on" and busca["busca:codigo"] == "50001"
    assert "busca:somenteAtivas" not in busca
    assert busca["busca:curso"] == "0"
    await c.aclose()


async def test_buscar_pendentes_curso_desconhecido():
    classico = PORTAL_CLASSICO.replace("CURSO FICTÍCIO/DXX", "OUTRO CURSO/DYY")
    c = make_client(FakeSigaa(rotas=_rotas(classico=classico)))
    with pytest.raises(SigaaError, match="não encontrado na consulta"):
        await ig.buscar_pendentes(c)
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=_rotas())
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("integralizacao:")
    yield fake
    app.invalidar_cache("integralizacao:")


async def test_ferramentas(cliente_falso):
    r = await ig.integralizacao()
    assert r["ch_obrigatoria_pendente"] == 140 and r["percentual_integralizado"] == 75.12
    p = await ig.componentes_pendentes()
    assert p["conferido"] is True
    assert [x["codigo"] for x in p["pendentes"]] == ["TST00008", "TST00200"]
    json.dumps(p)  # JSON simples
    n = len(cliente_falso.posts)
    await ig.componentes_pendentes()  # cache
    assert len(cliente_falso.posts) == n


async def test_ferramenta_erro_legivel(monkeypatch):
    monkeypatch.setattr(app, "_client", make_client(FakeSigaa()))  # portal padrão: sem links
    app.invalidar_cache("integralizacao:")
    r = await ig.componentes_pendentes(atualizar=True)
    assert set(r) == {"erro"}
    app.invalidar_cache("integralizacao:")
