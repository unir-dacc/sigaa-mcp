"""Estágio (somente leitura): parsers e fluxo no FakeSigaa.

HTML sintético com a estrutura real (veja docs/features/estagio.md). A conta do mapeamento
não tinha ofertas no mural nem estágios: o mural vazio copia a estrutura real; as listas com
dados seguem as colunas mostradas em manuais públicos do SIGAA. Todo conteúdo é fictício.
"""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import estagio as es

from ..fake_sigaa import FakeSigaa, make_client
from .test_monitoria import PORTAL_PATH, _jsf, interna, portal

MURAL_PATH = "/sigaa/estagio/oferta_estagio/lista.jsf"
_DESCRICAO = (
    '<div class="descricaoOperacao"><p><b>Caro Discente,</b></p><br/><p>Nesta tela serão '
    "exibidas as <b>Ofertas de Estágio</b> abertas e disponíveis para o seu <b>Curso</b>.</p>"
    "</div>"
)
_RODAPE = (
    '<tfoot><tr><td colspan="7" align="center"><input id="form:btCancel" type="submit" '
    'name="form:btCancel" value="Cancelar" /></td></tr></tfoot>'
)


def _form_mural(conteudo: str, vs: str = "j_id30") -> str:
    return (
        f'<form id="form" name="form" method="post" action="{MURAL_PATH}">'
        f'<input type="hidden" name="form" value="form" />{conteudo}'
        f'<input type="hidden" name="javax.faces.ViewState" value="{vs}" /></form>'
    )


MURAL_VAZIO = interna(
    "Mural de Vagas",
    _DESCRICAO + _form_mural(f'<table class="listagem" style="width: 100%">{_RODAPE}</table>'),
)

LEGENDA = """<div class="infoAltRem">
<img src="/sigaa/img/view.gif" />: Visualizar Oferta de Estágio
<img src="/sigaa/img/seta.gif" />: Inscrever-se em Processo Seletivo</div>"""
_CAB = (
    "<tr><th>Título da Oferta</th><th>Turno do Estágio</th><th>Vagas Disponíveis</th>"
    "<th>Valor da Bolsa</th><th>Fim das Inscrições</th><th></th><th></th></tr>"
)


def _linha(idx: str, titulo: str, turno: str, vagas: str, bolsa: str, fim: str) -> str:
    ver = _jsf("form", "ver", '<img src="/sigaa/img/view.gif"/>', f"'idOferta':'{idx}'")
    inscrever = _jsf("form", "inscrever", '<img src="/sigaa/img/seta.gif"/>', f"'id':'{idx}'")
    return (
        f'<tr class="linhaPar"><td>{titulo}</td><td>{turno}</td><td>{vagas}</td><td>{bolsa}</td>'
        f"<td>{fim}</td><td>{ver}</td><td>{inscrever}</td></tr>"
    )


MURAL = interna(
    "Mural de Vagas",
    _DESCRICAO
    + LEGENDA
    + _form_mural(
        '<table class="listagem"><caption>Ofertas de Estágio Encontradas (2)</caption>'
        + _CAB
        + _linha(
            "1", "ESTÁGIO EM DESENVOLVIMENTO FICTÍCIO", "Matutino", "2", "R$ 600,00", "30/11/2030"
        )
        + _linha("2", "ESTÁGIO EM SUPORTE EXEMPLO", "Misto", "1", "R$ 700,00", "15/11/2030")
        + "</table>"
        + '<table class="listagem"><caption>Ofertas de Estágio de Outros Cursos (1)</caption>'
        + _CAB
        + _linha(
            "3", "ESTÁGIO EM ADMINISTRAÇÃO EXEMPLO", "Vespertino", "1", "R$ 500,00", "01/12/2030"
        )
        + _RODAPE
        + "</table>"
    ),
)


def detalhe(titulo: str, empresa: str, cursos: list[str]) -> str:
    linhas_cursos = "".join(f"<tr><td>{c}</td></tr>" for c in cursos)
    return interna(
        "Mural de Vagas &gt; Visualizar Oferta",
        f"""<table class="visualizacao"><caption>Dados da Oferta de Estágio</caption>
<tr><td colspan="4" class="subFormulario">Dados da Instituição do Estágio</td></tr>
<tr><th>Tipo do Convênio:</th><td colspan="3">ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO</td></tr>
<tr><th>CNPJ:</th><td colspan="3">00.000.000/0001-00</td></tr>
<tr><th>Nome:</th><td colspan="3">{empresa}</td></tr>
<tr><th>Responsável:</th><td colspan="3">PESSOA DE CONTATO FICTÍCIA</td></tr>
<tr><th>E-mail:</th><td colspan="3">estagio@empresa.exemplo</td></tr>
<tr><td colspan="4" class="subFormulario">Dados da Oferta de Estágio</td></tr>
<tr><th>Título:</th><td colspan="3">{titulo}</td></tr>
<tr><th>Número de Vagas:</th><td>2</td><th>Carga Horária Semanal:</th><td>20</td></tr>
<tr><th>Valor da Bolsa:</th><td>R$ 600,00</td><th>Aux. Transporte:</th><td>R$ 6,00 ao dia</td></tr>
<tr><th>Início da Publicação:</th><td>01/11/2030</td><th>Fim da Publicação:</th><td>30/11/2030</td>
</tr>
<tr><th>Área de Atuação:</th><td colspan="3">TECNOLOGIA</td></tr>
<tr><td colspan="4" class="subFormulario">Cursos para os quais as vagas serão Ofertadas</td></tr>
<tr><td colspan="4"><table class="subFormulario"><tr><th>Cursos</th></tr>{linhas_cursos}</table>
</td></tr>
<tr><td colspan="4" class="subFormulario">Descrição detalhada da Oferta</td></tr>
<tr><td colspan="4">Oferta fictícia para testes.</td></tr>
<tr><td colspan="4" class="subFormulario">Requisitos do Estágio</td></tr>
<tr><td colspan="4">Estar matriculado a partir do 3º período.</td></tr>
<tr><td colspan="4" class="subFormulario">Dados do Discente</td></tr>
<tr><th>Matrícula:</th><td>209900001</td></tr><tr><th>Nome:</th><td>FULANO FICTÍCIO</td></tr>
</table>""",
    )


DETALHES = {
    "1": detalhe("ESTÁGIO EM DESENVOLVIMENTO FICTÍCIO", "EMPRESA FICTÍCIA LTDA", ["COMPUTAÇÃO"]),
    "2": detalhe("ESTÁGIO EM SUPORTE EXEMPLO", "OUTRA EMPRESA EXEMPLO", ["COMPUTAÇÃO", "FÍSICA"]),
    "3": detalhe("ESTÁGIO EM ADMINISTRAÇÃO EXEMPLO", "EMPRESA ADM", ["ADMINISTRAÇÃO"]),
}

GERENCIAR = interna(
    "Gerenciar Estagiários",
    """<div class="descricaoOperacao">Através dessa tela é possível Consultar todos os Estágios
cadastrados.</div><div class="infoAltRem"><img src="/sigaa/img/menu.png"/>: Menu de Opções
</div><form id="formEstagio" method="post" action="/sigaa/estagio/estagio/lista.jsf">
<table class="listagem"><caption>Estagiários Encontrados (1)</caption><thead><tr>
<th>Discente</th><th>Local de Estágio</th><th>Orientador(a)</th><th>Tipo do Estágio</th>
<th>Período do Estágio</th><th>Data do Cadastro</th><th>Status</th><th></th></tr></thead>
<tbody><tr><td colspan="8" class="subFormulario">Instituição: SECRETARIA FICTÍCIA</td></tr>
<tr class="linhaPar"><td>209900001 - FULANO FICTÍCIO - CURSO</td><td>SETOR EXEMPLO</td>
<td>DOCENTE FICTÍCIO</td><td>ESTAGIO CURRICULAR NAO OBRIGATORIO</td>
<td>28/11/2030 a 27/11/2031</td><td>04/11/2030 09:21</td><td>APROVADO</td>
<td><a href="#" onclick="mostrar()"><img src="/sigaa/img/menu.png"/></a></td></tr>
<tr><td colspan="8"><table><tr><td><a href="#">Visualizar Estágio e Aditivos</a></td>
<td><a href="#">Assinar Termo</a></td></tr></table></td></tr>
</tbody></table><input type="hidden" name="javax.faces.ViewState" value="j_id40" /></form>""",
)

# --------------------------------------------------------------------------- unitários


def test_parse_mural_vazio():
    assert es.parse_mural(MURAL_VAZIO) == ([], [])


def test_parse_mural_grupos_e_links():
    itens, msgs = es.parse_mural(MURAL)
    assert msgs == []
    assert [
        (o.titulo, o.grupo, o.turno, o.vagas, o.valor_bolsa, o.fim_inscricoes) for o, _ in itens
    ] == [
        (
            "ESTÁGIO EM DESENVOLVIMENTO FICTÍCIO",
            "seu_curso",
            "Matutino",
            "2",
            "R$ 600,00",
            "30/11/2030",
        ),
        ("ESTÁGIO EM SUPORTE EXEMPLO", "seu_curso", "Misto", "1", "R$ 700,00", "15/11/2030"),
        (
            "ESTÁGIO EM ADMINISTRAÇÃO EXEMPLO",
            "outros_cursos",
            "Vespertino",
            "1",
            "R$ 500,00",
            "01/12/2030",
        ),
    ]
    # só o ícone "Visualizar Oferta"; "Inscrever-se em Processo Seletivo" nunca
    assert all("form:ver" in a["onclick"] for _, a in itens)


def test_parse_mural_portal_e_layout():
    msg = "Não há ofertas."
    assert es.parse_mural(portal(msg)) == ([], ["Ops! " + msg])
    with pytest.raises(SigaaError, match="Mural de Vagas"):
        es.parse_mural(interna("Outra Página", "<p>x</p>"))


def test_aplicar_oferta():
    o = es.OfertaEstagio(titulo="ESTÁGIO EM DESENVOLVIMENTO FICTÍCIO")
    assert es.eh_detalhe_oferta(DETALHES["1"]) and not es.eh_detalhe_oferta(MURAL)
    es.aplicar_oferta(o, DETALHES["1"])
    assert o.detalhes_carregados
    assert o.concedente == "EMPRESA FICTÍCIA LTDA"
    assert (o.carga_horaria, o.aux_transporte, o.area) == ("20", "R$ 6,00 ao dia", "TECNOLOGIA")
    assert (o.inicio_inscricoes, o.fim_inscricoes) == ("01/11/2030", "30/11/2030")
    assert o.tipo_convenio == "ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO"
    assert o.cursos == ["COMPUTAÇÃO"]
    assert o.descricao == "Oferta fictícia para testes."
    assert o.requisitos == "Estar matriculado a partir do 3º período."
    assert o.contato == {
        "responsavel": "PESSOA DE CONTATO FICTÍCIA",
        "email": "estagio@empresa.exemplo",
    }
    texto = json.dumps(es.to_dict(o), ensure_ascii=False)
    assert "FULANO" not in texto and "209900001" not in texto


def test_parse_estagios():
    msg = "Você não possui Estágios Cadastrados."
    assert es.parse_estagios(portal(msg)) == ([], ["Ops! " + msg])
    (e,), msgs = es.parse_estagios(GERENCIAR)
    assert msgs == []
    assert (e.concedente, e.local, e.orientador, e.tipo, e.situacao) == (
        "SECRETARIA FICTÍCIA",
        "SETOR EXEMPLO",
        "DOCENTE FICTÍCIO",
        "ESTAGIO CURRICULAR NAO OBRIGATORIO",
        "APROVADO",
    )
    assert (e.periodo, e.inicio, e.fim) == ("28/11/2030 a 27/11/2031", "28/11/2030", "27/11/2031")
    assert e.data_cadastro == "04/11/2030 09:21" and e.supervisor is None
    assert "FULANO" not in json.dumps(e.campos, ensure_ascii=False)
    with pytest.raises(SigaaError, match="Gerenciar"):
        es.parse_estagios(interna("Gerenciar", "<p>nada</p>"))


def test_modo_curso():
    assert es.modo_curso(None) == "seu" and es.modo_curso("meu curso") == "seu"
    assert es.modo_curso("Todos") == "todos"
    assert es.modo_curso("Computação") == "nome"


# --------------------------------------------------------------------------- integração


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def rotas(mural: str = MURAL, gerenciar: str | None = None, *, perde_estado: bool = False):
    estado = {"cliques": 0}

    def rota(req: httpx.Request, dados: dict):
        if req.method == "GET":
            return _html(portal()) if req.url.path == PORTAL_PATH else None
        if req.url.path == PORTAL_PATH:
            if "form:j_e1" in dados or "form:j_e9" in dados:
                return _html(mural)
            if "form:j_e3" in dados:
                return _html(gerenciar or portal("Você não possui Estágios Cadastrados."))
        if req.url.path == MURAL_PATH:
            assert "form:inscrever" not in dados, "nunca se inscreve"
            estado["cliques"] += 1
            if perde_estado and estado["cliques"] == 2:
                return _html(portal("Comportamento inesperado."))
            return _html(DETALHES[dados["idOferta"]])
        return None

    return [rota]


async def test_vagas_do_seu_curso_com_detalhes():
    fake = FakeSigaa(rotas=rotas())
    c = make_client(fake)
    r = await es.buscar_vagas(c)
    assert r["total"] == 2 and r["ofertas_do_seu_curso"] == 2 and r["ofertas_de_outros_cursos"] == 1
    assert [o["concedente"] for o in r["ofertas"]] == [
        "EMPRESA FICTÍCIA LTDA",
        "OUTRA EMPRESA EXEMPLO",
    ]
    assert "curso='todos'" in r["observacao"]
    detalhes = [d for p, d in fake.posts if p == MURAL_PATH]
    assert [d["idOferta"] for d in detalhes] == ["1", "2"]
    assert all(d["javax.faces.ViewState"] == "j_id30" for d in detalhes)  # mesma lista
    await c.aclose()


async def test_vagas_filtros_termo_e_curso():
    c = make_client(FakeSigaa(rotas=rotas()))
    r = await es.buscar_vagas(c, termo="outra empresa")  # só no detalhe (concedente)
    assert [o["titulo"] for o in r["ofertas"]] == ["ESTÁGIO EM SUPORTE EXEMPLO"]
    r = await es.buscar_vagas(c, curso="todos")
    assert r["total"] == 3 and "observacao" not in r
    r = await es.buscar_vagas(c, curso="fisica")
    assert [o["titulo"] for o in r["ofertas"]] == ["ESTÁGIO EM SUPORTE EXEMPLO"]
    r = await es.buscar_vagas(c, curso="administracao")
    assert [o["grupo"] for o in r["ofertas"]] == ["outros_cursos"]
    await c.aclose()


async def test_vagas_reabre_mural_se_a_lista_perder_o_estado():
    fake = FakeSigaa(rotas=rotas(perde_estado=True))
    c = make_client(fake)
    r = await es.buscar_vagas(c)
    assert all(o["detalhes_carregados"] for o in r["ofertas"])
    assert sum(1 for p, d in fake.posts if p == PORTAL_PATH and "form:j_e1" in d) == 2
    await c.aclose()


async def test_vagas_mural_vazio():
    c = make_client(FakeSigaa(rotas=rotas(MURAL_VAZIO)))
    r = await es.buscar_vagas(c)
    assert r["total"] == 0 and r["ofertas"] == [] and r["mensagens"] == []
    assert "Nenhuma oferta" in r["observacao"]
    await c.aclose()


async def test_meus_estagios():
    c = make_client(FakeSigaa(rotas=rotas(gerenciar=GERENCIAR)))
    r = await es.buscar_estagios(c)
    assert r["total"] == 1 and r["estagios"][0]["concedente"] == "SECRETARIA FICTÍCIA"
    await c.aclose()
    c = make_client(FakeSigaa(rotas=rotas()))
    r = await es.buscar_estagios(c)
    assert r == {
        "total": 0,
        "estagios": [],
        "mensagens": ["Ops! Você não possui Estágios Cadastrados."],
    }
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=rotas())))
    app.invalidar_cache("estagio:")
    yield
    app.invalidar_cache("estagio:")


async def test_ferramentas(cliente_falso):
    r = await es.vagas_estagio()
    assert r["total"] == 2 and r["ofertas"][0]["cursos"] == ["COMPUTAÇÃO"]
    assert (await es.meus_estagios())["total"] == 0
