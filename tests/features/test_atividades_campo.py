"""Atividades de Campo: parsers (HTML sintético com a estrutura real) e fluxo no FakeSigaa.

A página de busca e a lista vazia copiam a estrutura real (SIGAA v4.19.16 da UNIR); a lista
com atividades, os detalhes e as telas de inscrição seguem as convenções do SIGAA (não havia
atividades cadastradas no SIGAA real; veja docs/features/atividades_campo.md).
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import atividades_campo as A

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
BUSCA_PATH = "/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf"
CONFIRMAR_PATH = "/sigaa/ensino/inscricao_atividade_campo/confirmar_inscricao.jsf"


def _jsf(form: str, chave: str, extra: str = "") -> str:
    return (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{form}:{chave}':'{form}:{chave}'{extra}}},'');}}return false"
    )


PORTAL = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"><div class="alert alert-warning">O sistema será reiniciado às 22:00.
</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id1">
  <ul class="sm sm-blue"><li><span>Ensino</span><ul>
    <li><a href="#" onclick="{_jsf("form", "j_id_jsp_1_98")}">Atividades de Campo</a></li>
  </ul></li></ul>
</form>
</body></html>
"""

PORTAL_OPS = PORTAL.replace(
    '<div class="alert alert-warning">',
    '<div class="alert alert-danger">Ops! Funcionalidade indisponível no momento.</div>'
    '<div class="alert alert-warning">',
)

FORM_BUSCA = f"""
<form id="formulario" name="formulario" method="post" action="{BUSCA_PATH}"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formulario" value="formulario" />
<table class="formulario" style="width: 80%"><caption>Buscar Atividade de Campo</caption>
<tr><td width="1%"><input id="formulario:filtroTitulo" type="checkbox"
      name="formulario:filtroTitulo" /></td>
  <td width="20%">Título da Atividade:</td>
  <td><input type="text" name="formulario:j_id_jsp_7_5" size="100"
      onclick="getEl('formulario:filtroTitulo').dom.checked = true;" /></td></tr>
<tr><td width="1%"><input id="formulario:periodo" type="checkbox" name="formulario:periodo" /></td>
  <td width="20%">Período da Atividade:</td>
  <td><input id="formulario:Data_de_Inicio_do_Periodo_da_Atividade" type="text"
      name="formulario:Data_de_Inicio_do_Periodo_da_Atividade" maxlength="10" size="10" />
    <span id="formulario:Data_de_Inicio_do_Periodo_da_AtividadeSpan"></span>
    <script type="text/javascript">var cal1 = 1;</script> até
    <input id="formulario:Data_de_Fim_do_Periodo_da_Atividade" type="text"
      name="formulario:Data_de_Fim_do_Periodo_da_Atividade" maxlength="10" size="10" /></td></tr>
<tr><td><input id="formulario:turma" type="checkbox" name="formulario:turma" /></td>
  <td>Turma Envolvida:</td>
  <td><select name="formulario:j_id_jsp_7_12" size="1">
    <option value="0" selected="selected">--SELECIONE--</option>
    <option value="901">TST00001 - Disciplina de Teste</option>
    <option value="902">TST00002 - Outra Disciplina de Teste</option>
  </select></td></tr>
<tr><td><input id="formulario:checkfiltroPublicoGeral" type="checkbox"
      name="formulario:checkfiltroPublicoGeral" /></td>
  <td colspan="2">Atividades de Campo para o Público Geral</td></tr>
<tr><td><input id="formulario:checkfiltroApenasInscricoesAbertas" type="checkbox"
      name="formulario:checkfiltroApenasInscricoesAbertas" /></td>
  <td colspan="2">Atividades de Campo com Inscrições abertas</td></tr>
<tfoot><tr><td colspan="3" style="text-align: center;">
  <input id="formulario:botaoConsultar" type="submit" name="formulario:botaoConsultar"
         value="Buscar" class="btn btn-primary" />
  <input type="submit" name="formulario:j_id_jsp_7_20" value="Cancelar"
         onclick="if (!confirm('Deseja realmente cancelar a operação?')) return false" />
</td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form>
"""

LISTA_VAZIA = f"""
<form id="j_id_jsp_7_21" name="j_id_jsp_7_21" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="j_id_jsp_7_21" value="j_id_jsp_7_21" />
<table class="listagem table table-striped table-hover" style="width: 100%">
  <caption class="listagem">Lista de Atividades de Campo </caption>
  <tr><td><p class="vazio">Nenhuma Atividade de Campo encontrada.</p></td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form>
"""


def _icone(titulo: str, chave: str, ident: str, confirma: str = "") -> str:
    pre = f"if (!confirm('{confirma}')) return false;" if confirma else ""
    return (
        f'<a href="#" title="{titulo}" onclick="{pre}'
        f'{_jsf("lista", chave, f",'id':'{ident}'")}">'
        f'<img src="/sigaa/img/view.gif" alt="{titulo}" title="{titulo}" /></a>'
    )


def _linha(classe, titulo, periodo, vagas, situacao, ident, icones):
    return f"""
  <tr class="{classe}">
    <td>{titulo}</td><td>TST00001 - Disciplina de Teste</td><td>Pessoa Docente Fictícia</td>
    <td>{periodo}</td><td>Cidade Fictícia - RO</td><td>{vagas}</td><td>{situacao}</td>
    <td>{icones}</td>
  </tr>"""


def lista(situacao_1: str = "ABERTA", inscrever_1: bool = True) -> str:
    icones_1 = _icone("Visualizar Atividade", "visualizar", "11") + (
        _icone("Inscrever-se", "inscrever", "11", "Confirma a inscrição nesta atividade?")
        if inscrever_1
        else _icone("Cancelar Inscrição", "cancelar", "11")
    )
    linhas = (
        '<tr><td colspan="8" class="subFormulario">TST00001 - Disciplina de Teste</td></tr>'
        + _linha(
            "linhaPar",
            "Visita Técnica à Usina",
            "10/03/2027 a 12/03/2027",
            "30",
            situacao_1,
            "11",
            icones_1,
        )
        + _linha(
            "linhaImpar",
            "Coleta de Campo no Rio",
            "05/04/2027",
            "20",
            "INSCRITO",
            "12",
            _icone("Visualizar Atividade", "visualizar", "12")
            + _icone("Cancelar Inscrição", "cancelar", "12")
            + _icone("Visualizar Inscritos", "inscritos", "12"),
        )
        + _linha(
            "linhaPar",
            "Visita ao Observatório",
            "01/05/2027 a 01/05/2027",
            "0",
            "ENCERRADA",
            "13",
            _icone("Visualizar Atividade", "visualizar", "13"),
        )
    )
    return f"""
<form id="lista" name="lista" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="lista" value="lista" />
<table class="listagem table table-striped table-hover" style="width: 100%">
  <caption class="listagem">Lista de Atividades de Campo (3)</caption>
  <thead><tr><th>Título</th><th>Turma</th><th>Responsável</th><th>Período</th><th>Local</th>
    <th>Vagas</th><th>Situação</th><th></th></tr></thead>
  <tbody>{linhas}</tbody>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id4" />
</form>
"""


def pagina(corpo: str, msg: str = "") -> str:
    return f"""<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"><div class="alert alert-warning">O sistema será reiniciado.</div></div>
{msg}
<div id="conteudo">
<div class="descricaoOperacao">Nesta tela são realizadas buscas pelas Atividades de Campo</div>
{FORM_BUSCA}
{corpo}
</div></body></html>"""


BUSCA = pagina(LISTA_VAZIA)
RESULTADO = pagina(lista())
SUCESSO = pagina(
    lista(situacao_1="INSCRITO", inscrever_1=False),
    '<div id="painel-erros"><ul class="info"><li>Inscrição realizada com sucesso!</li></ul></div>',
)

RECUSA = pagina(
    lista(),
    '<div id="painel-erros"><ul class="erros"><li>Período de inscrição encerrado.</li></ul></div>',
)

DETALHE = """<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<table class="visualizacao"><caption>Dados da Atividade de Campo</caption>
<tr><th>Título:</th><td>Visita Técnica à Usina</td></tr>
<tr><th>Local:</th><td>Cidade Fictícia - RO</td></tr>
<tr><th>Requisitos:</th><td>Calçado fechado e documento com foto.</td></tr>
<tr><th>Observações:</th><td>Saída às 7h em frente ao bloco fictício.</td></tr>
<tr><th>Vagas:</th><td>30</td></tr>
</table></body></html>"""

CONFIRMACAO = f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formConfirmacao" name="formConfirmacao" method="post" action="{CONFIRMAR_PATH}">
<input type="hidden" name="formConfirmacao" value="formConfirmacao" />
<table class="visualizacao"><tr><th>Atividade:</th><td>Visita Técnica à Usina</td></tr></table>
<input type="submit" name="formConfirmacao:confirmar" value="Confirmar Inscrição" />
<input type="submit" name="formConfirmacao:cancelar" value="Cancelar" />
<input type="hidden" name="javax.faces.ViewState" value="j_id5" />
</form></body></html>"""

CONFIRMACAO_TERMO = f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formConfirmacao" name="formConfirmacao" method="post" action="{CONFIRMAR_PATH}">
<input type="hidden" name="formConfirmacao" value="formConfirmacao" />
<table class="formulario">
<tr><th>Termo de Responsabilidade:</th><td>Declaro estar ciente dos riscos fictícios.</td></tr>
<tr><td><input type="checkbox" id="formConfirmacao:aceite" name="formConfirmacao:aceite" />
  <label for="formConfirmacao:aceite">Li e aceito o termo de responsabilidade</label></td></tr>
<tr><th>Senha:</th><td><input type="password" name="formConfirmacao:senha" /></td></tr>
</table>
<input type="submit" name="formConfirmacao:confirmar" value="Confirmar Inscrição" />
<input type="hidden" name="javax.faces.ViewState" value="j_id5" />
</form></body></html>"""


# ----------------------------------------------------------------------------- unitários


def test_parse_filtros():
    f = A.parse_filtros(BUSCA)
    assert f["filtros"] == [
        "Título da Atividade",
        "Período da Atividade",
        "Turma Envolvida",
        "Atividades de Campo para o Público Geral",
        "Atividades de Campo com Inscrições abertas",
    ]
    assert [(t.valor, t.codigo) for t in f["turmas"]] == [("901", "TST00001"), ("902", "TST00002")]


class _Resp:
    def __init__(self, text: str):
        self.text = text
        self.url = f"https://sigaa.exemplo{BUSCA_PATH}"


def test_montar_busca_sem_filtros():
    sub = A.montar_busca(_Resp(BUSCA))
    assert sub.url.endswith(BUSCA_PATH)
    assert sub.data["formulario:botaoConsultar"] == "Buscar"
    assert sub.data["javax.faces.ViewState"] == "j_id3"
    assert "formulario:filtroTitulo" not in sub.data and "formulario:periodo" not in sub.data
    assert "formulario:j_id_jsp_7_20" not in sub.data  # Cancelar não é enviado


def test_montar_busca_com_todos_os_filtros():
    sub = A.montar_busca(
        _Resp(BUSCA),
        titulo="usina",
        data_inicio="01/03/2027",
        data_fim="31/03/2027",
        turma="tst00002",
        publico_geral=True,
        apenas_inscricoes_abertas=True,
    )
    d = sub.data
    assert d["formulario:filtroTitulo"] == "on" and d["formulario:j_id_jsp_7_5"] == "usina"
    assert d["formulario:periodo"] == "on"
    assert d["formulario:Data_de_Inicio_do_Periodo_da_Atividade"] == "01/03/2027"
    assert d["formulario:Data_de_Fim_do_Periodo_da_Atividade"] == "31/03/2027"
    assert d["formulario:turma"] == "on" and d["formulario:j_id_jsp_7_12"] == "902"
    assert d["formulario:checkfiltroPublicoGeral"] == "on"
    assert d["formulario:checkfiltroApenasInscricoesAbertas"] == "on"


def test_montar_busca_turma_invalida_ou_ambigua():
    with pytest.raises(SigaaError, match="não está entre as opções"):
        A.montar_busca(_Resp(BUSCA), turma="XYZ99999")
    with pytest.raises(SigaaError, match="ambígua"):
        A.montar_busca(_Resp(BUSCA), turma="Disciplina")
    assert (
        A.montar_busca(_Resp(BUSCA), turma="outra disciplina").data["formulario:j_id_jsp_7_12"]
        == "902"
    )


def test_montar_busca_sem_formulario():
    with pytest.raises(SigaaError, match="Formulário de busca"):
        A.montar_busca(_Resp("<html><body></body></html>"))


def test_data_br():
    assert A.data_br("2027-03-01", "x") == "01/03/2027"
    assert A.data_br("1/3/2027", "x") == "01/03/2027"
    assert A.data_br(None, "x") is None and A.data_br("  ", "x") is None
    with pytest.raises(SigaaError, match="data_inicio inválida"):
        A.data_br("31/02/2027", "data_inicio")
    with pytest.raises(SigaaError, match="Use dd/mm/aaaa"):
        A.data_br("amanhã", "data_inicio")


def test_parse_lista_vazia():
    res = A.parse_lista(BUSCA)
    assert res["linhas"] == []
    assert res["mensagens"] == ["Nenhuma Atividade de Campo encontrada."]


def test_parse_lista_com_atividades():
    res = A.parse_lista(RESULTADO)
    linhas = res["linhas"]
    assert [li.atividade.titulo for li in linhas] == [
        "Visita Técnica à Usina",
        "Coleta de Campo no Rio",
        "Visita ao Observatório",
    ]
    a = linhas[0].atividade
    assert (a.id, a.indice, a.grupo) == ("11", 1, "TST00001 - Disciplina de Teste")
    assert a.turma == "TST00001 - Disciplina de Teste"
    assert a.responsavel == "Pessoa Docente Fictícia"
    assert (a.periodo, a.inicio, a.fim) == ("10/03/2027 a 12/03/2027", "2027-03-10", "2027-03-12")
    assert (a.local, a.vagas, a.situacao) == ("Cidade Fictícia - RO", "30", "ABERTA")
    assert a.aceita_inscricao is True and a.inscrito is None and a.outros is None
    assert linhas[0].confirmacao_js == "Confirma a inscrição nesta atividade?"
    assert linhas[0].link_detalhe is not None
    b = linhas[1]
    assert b.atividade.inscrito is True and b.atividade.aceita_inscricao is False
    assert b.link_inscricao is None  # "Visualizar Inscritos" nunca é tratado como inscrição
    assert (b.atividade.inicio, b.atividade.fim) == ("2027-04-05", "2027-04-05")
    c = linhas[2].atividade
    assert c.aceita_inscricao is False and c.vagas == "0" and c.id == "13"
    assert res["mensagens"] == []


def test_parse_lista_colunas_desconhecidas_e_layout():
    html = RESULTADO.replace("<th>Vagas</th>", "<th>Carga Horária</th>")
    a = A.parse_lista(html)["linhas"][0].atividade
    assert a.vagas is None and a.outros == {"Carga Horária": "30"}
    with pytest.raises(SigaaError, match="Lista de Atividades de Campo não encontrada"):
        A.parse_lista("<html><body><p>outra página</p></body></html>")
    sem_cab = RESULTADO.replace("<thead>", "<thead hidden>").replace("<th>", "<td>")
    with pytest.raises(SigaaError, match="sem cabeçalho"):
        A.parse_lista(sem_cab.replace("</th>", "</td>"))


def test_parse_lista_portal_ops():
    res = A.parse_lista(PORTAL_OPS)
    assert res == {"linhas": [], "mensagens": ["Ops! Funcionalidade indisponível no momento."]}


def test_parse_detalhes():
    d = A.parse_detalhes(DETALHE)
    assert d["dados"]["Local"] == "Cidade Fictícia - RO"
    assert d["requisitos_e_termos"] == [
        "Requisitos: Calçado fechado e documento com foto.",
        "Observações: Saída às 7h em frente ao bloco fictício.",
    ]


def test_formulario_confirmacao():
    assert A.formulario_confirmacao(RESULTADO) is None  # busca/lista não são confirmação
    form, botao, campos = A.formulario_confirmacao(CONFIRMACAO)
    assert form["id"] == "formConfirmacao" and botao["name"] == "formConfirmacao:confirmar"
    assert campos == []
    _, _, campos = A.formulario_confirmacao(CONFIRMACAO_TERMO)
    assert campos == ["Li e aceito o termo de responsabilidade", "Senha"]


def test_escolher_atividade():
    linhas = A.parse_lista(RESULTADO)["linhas"]
    assert A.escolher_atividade(linhas, "12").atividade.titulo == "Coleta de Campo no Rio"
    assert A.escolher_atividade(linhas, "3").atividade.titulo == "Visita ao Observatório"
    assert A.escolher_atividade(linhas, "usina").atividade.id == "11"
    assert A.escolher_atividade(linhas, "VISITA TECNICA A USINA").atividade.id == "11"
    with pytest.raises(SigaaError, match="ambígua"):
        A.escolher_atividade(linhas, "Visita")
    with pytest.raises(SigaaError, match="não encontrada"):
        A.escolher_atividade(linhas, "Expedição")
    with pytest.raises(SigaaError, match="nenhuma atividade"):
        A.escolher_atividade([], "usina")


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, resultado=RESULTADO, apos_inscricao=SUCESSO, modo="direto", portal=PORTAL):
        self.resultado = resultado
        self.apos_inscricao = apos_inscricao
        self.modo = modo  # direto | confirmacao | termo | recusa
        self.portal = portal
        self.inscrito = False
        self.buscas: list[dict] = []
        self.detalhes: list[str] = []
        self.cliques_inscricao: list[dict] = []
        self.confirmacoes: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=self.portal)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_98" in dados:
            return httpx.Response(200, html=BUSCA)
        if path == BUSCA_PATH and dados.get("formulario:botaoConsultar") == "Buscar":
            self.buscas.append(dados)
            return httpx.Response(
                200, html=self.apos_inscricao if self.inscrito else self.resultado
            )
        if path == BUSCA_PATH and "lista:visualizar" in dados:
            self.detalhes.append(dados["id"])
            return httpx.Response(200, html=DETALHE)
        if path == BUSCA_PATH and "lista:inscrever" in dados:
            self.cliques_inscricao.append(dados)
            if self.modo == "recusa":
                return httpx.Response(200, html=RECUSA)
            if self.modo == "direto":
                self.inscrito = True
                return httpx.Response(200, html=SUCESSO)
            return httpx.Response(
                200, html=CONFIRMACAO if self.modo == "confirmacao" else CONFIRMACAO_TERMO
            )
        if path == CONFIRMAR_PATH:
            self.confirmacoes.append(dados)
            self.inscrito = True
            return httpx.Response(200, html=SUCESSO)
        return None


@pytest.fixture
def ambiente(monkeypatch):
    def criar(**kw):
        rotas = Rotas(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


async def test_buscar_sem_filtros(ambiente):
    rotas, _ = ambiente()
    res = await A.buscar_atividades_campo()
    assert res["total"] == 3 and res["filtros_aplicados"] == {}
    assert res["atividades"][0]["titulo"] == "Visita Técnica à Usina"
    assert res["atividades"][0]["aceita_inscricao"] is True
    assert [t["codigo"] for t in res["filtros_disponiveis"]["turmas"]] == ["TST00001", "TST00002"]
    assert len(res["filtros_disponiveis"]["filtros"]) == 5
    assert len(rotas.buscas) == 1 and "formulario:filtroTitulo" not in rotas.buscas[0]
    # cache: a segunda chamada não acessa o SIGAA
    await A.buscar_atividades_campo()
    assert len(rotas.buscas) == 1


async def test_buscar_com_filtros_envia_formulario(ambiente):
    rotas, _ = ambiente()
    res = await A.buscar_atividades_campo(
        titulo="Visita",
        data_inicio="2027-03-01",
        data_fim="2027-03-31",
        turma="TST00001",
        apenas_inscricoes_abertas=True,
    )
    assert res["filtros_aplicados"] == {
        "titulo": "Visita",
        "data_inicio": "01/03/2027",
        "data_fim": "31/03/2027",
        "turma": "TST00001",
        "apenas_inscricoes_abertas": True,
    }
    d = rotas.buscas[0]
    assert d["formulario:j_id_jsp_7_5"] == "Visita"
    assert d["formulario:Data_de_Inicio_do_Periodo_da_Atividade"] == "01/03/2027"
    assert d["formulario:j_id_jsp_7_12"] == "901"
    assert d["formulario:checkfiltroApenasInscricoesAbertas"] == "on"
    assert "formulario:checkfiltroPublicoGeral" not in d


async def test_buscar_vazio(ambiente):
    ambiente(resultado=BUSCA)
    res = await A.buscar_atividades_campo()
    assert res["atividades"] == [] and res["total"] == 0
    assert res["mensagens"] == ["Nenhuma Atividade de Campo encontrada."]


async def test_buscar_portal_ops(ambiente, monkeypatch):
    rotas, _ = ambiente()

    async def ops(*a, **k):  # o menu volta ao portal com "Ops! ..."
        return httpx.Response(200, html=PORTAL_OPS, request=httpx.Request("POST", "https://x/"))

    from sigaa_mcp.client import Navegador

    monkeypatch.setattr(Navegador, "clicar", ops)
    res = await A.buscar_atividades_campo()
    assert res["atividades"] == [] and rotas.buscas == []
    assert res["mensagens"] == ["Ops! Funcionalidade indisponível no momento."]


async def test_buscar_datas_invalidas(ambiente):
    _, fake = ambiente()
    res = await A.buscar_atividades_campo(data_inicio="01/03/2027")
    assert "juntas" in res["erro"]
    res = await A.buscar_atividades_campo(data_inicio="ontem", data_fim="hoje")
    assert "inválida" in res["erro"]
    assert fake.posts == []


async def test_previa_nao_inscreve(ambiente):
    rotas, _ = ambiente()
    res = await A.inscrever_atividade_campo("usina")
    assert res["inscrito"] is False and res["problemas"] == []
    assert rotas.cliques_inscricao == [] and rotas.confirmacoes == []
    assert rotas.detalhes == ["11"]  # só o "Visualizar" foi aberto
    p = res["previa"]
    assert p["atividade"] == "Visita Técnica à Usina" and p["id"] == "11"
    assert (p["inicio"], p["fim"], p["vagas"]) == ("2027-03-10", "2027-03-12", "30")
    assert p["local"] == "Cidade Fictícia - RO"
    assert p["confirmacao_do_sigaa"] == "Confirma a inscrição nesta atividade?"
    assert "Requisitos: Calçado fechado e documento com foto." in p["requisitos_e_termos"]
    assert "NÃO pode ser desfeita" in p["compromisso"]
    assert "confirmar=true" in res["aviso"]


async def test_previa_com_problemas_e_recusa(ambiente):
    rotas, _ = ambiente()
    res = await A.inscrever_atividade_campo("Coleta")
    assert any("já está inscrito" in x for x in res["problemas"])
    assert any("não aceita inscrição" in x for x in res["problemas"])
    res = await confirmar(A.inscrever_atividade_campo, "Observatório")
    assert res["inscrito"] is False and "sem vagas" in res["erro"]
    assert rotas.cliques_inscricao == [] and rotas.confirmacoes == []


async def test_inscricao_direta_confirmada(ambiente):
    rotas, _ = ambiente(modo="direto")
    app._cache["atividades_campo:busca:x"] = (0.0, "velho")
    res = await confirmar(A.inscrever_atividade_campo, "11")
    assert res["inscrito"] is True and res["confirmado_pelo_sigaa"] is True
    assert "Inscrição realizada com sucesso!" in res["mensagens"]
    assert len(rotas.cliques_inscricao) == 1
    clique = rotas.cliques_inscricao[0]
    assert clique["id"] == "11" and clique["javax.faces.ViewState"] == "j_id4"
    assert res["verificacao"] == {"inscrito": True, "situacao": "INSCRITO"}
    assert rotas.detalhes == ["11"]  # só na prévia: com confirmar=true não reabre os detalhes
    assert "atividades_campo:busca:x" not in app._cache


async def test_inscricao_com_tela_de_confirmacao(ambiente):
    rotas, _ = ambiente(modo="confirmacao")
    res = await confirmar(A.inscrever_atividade_campo, "1")
    assert res["inscrito"] is True and res["confirmado_pelo_sigaa"] is True
    assert len(rotas.confirmacoes) == 1
    d = rotas.confirmacoes[0]
    assert d["formConfirmacao:confirmar"] == "Confirmar Inscrição"
    assert d["javax.faces.ViewState"] == "j_id5"
    assert "formConfirmacao:cancelar" not in d


async def test_inscricao_para_com_campos_desconhecidos(ambiente):
    rotas, _ = ambiente(modo="termo")
    res = await confirmar(A.inscrever_atividade_campo, "usina")
    assert res["inscrito"] is False
    assert res["campos"] == ["Li e aceito o termo de responsabilidade", "Senha"]
    assert "NADA foi enviado" in res["erro"]
    assert any("Termo de Responsabilidade" in t for t in res["termos_exibidos"])
    assert len(rotas.cliques_inscricao) == 1 and rotas.confirmacoes == []


async def test_inscricao_recusada_pelo_sigaa(ambiente):
    rotas, _ = ambiente(modo="recusa")
    res = await confirmar(A.inscrever_atividade_campo, "usina")
    assert res["inscrito"] is False and "Período de inscrição encerrado" in res["erro"]
    assert "verificacao" not in res and len(rotas.cliques_inscricao) == 1


async def test_atividade_inexistente(ambiente):
    rotas, _ = ambiente(resultado=BUSCA)
    res = await confirmar(A.inscrever_atividade_campo, "usina")
    assert "nenhuma atividade" in res["erro"]
    assert rotas.cliques_inscricao == []
