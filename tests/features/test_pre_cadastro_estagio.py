"""Pré-cadastro de estágio: parsers (HTML sintético com a estrutura dos JSPs públicos
``convenio_estagio/lista.jsp``, ``estagio/form.jsp`` e ``estagio/view.jsp``; o seletor vazio é
o da UNIR real) e fluxo completo no FakeSigaa (autocompletar, supervisor, Continuar,
Confirmar)."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import pre_cadastro_estagio as P

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .inscricoes_html import (
    PORTAL_PATH,
    campos_multipart,
    onclick,
    ops,
    pagina,
    portal,
    tempo_esgotado,
    texto,
)

SELETOR_PATH = "/sigaa/estagio/convenio_estagio/lista.jsf"
FORM_PATH = "/sigaa/estagio/estagio/form.jsf"
VIEW_PATH = "/sigaa/estagio/estagio/view.jsf"

PORTAL = portal(
    {
        "Estágio": [
            ("Mural de Vagas", "j_id_jsp_1_80"),
            (P.MENU, "j_id_jsp_1_81"),
            ("Gerenciar Estágios", "j_id_jsp_1_82"),
        ]
    }
)

BUSCA = f"""<form id="form" name="form" method="post" action="{SELETOR_PATH}"
enctype="application/x-www-form-urlencoded"><input type="hidden" name="form" value="form"/>
<table class="formulario" style="width: 60%;"><caption> Informe os critérios de Busca</caption>
<tr><td><input id="form:checkEmpresa" type="checkbox" name="form:checkEmpresa"/></td>
<td><label for="checkEmpresa">Concedente:</label></td><td><input id="form:empresa" type="text"
name="form:empresa" maxlength="80"/></td></tr>
<tr><td><input id="form:checkTitulo" type="checkbox" name="form:checkTitulo"/></td>
<td>Título:</td><td><input id="form:titulo" type="text" name="form:titulo"/></td></tr>
<tfoot><tr><td colspan="4"><input id="form:btBuscar" type="submit" name="form:btBuscar"
value="Buscar"/><input id="form:btCancelar" type="submit" name="form:btCancelar"
value="Cancelar"/></td></tr></tfoot></table>{{lista}}
<input type="hidden" name="javax.faces.ViewState" value="j_id8"/></form>"""


def _linha_convenio(num: str, conced: str, chave: str) -> str:
    return f"""<tr class="linhaPar"><td>{num}</td><td style="max-width: 220px">{conced}</td>
<td style="width: 10%">Convênio Geral de Estágio</td><td>01/01/2027 - 31/12/2028</td>
<td>EMPRESA PRIVADA</td><td><a href="javascript://nop/" title="servidor - Ramal: 0">SERVIDOR
FICTÍCIO</a></td><td>10/12/2026 10:00</td><td>ATIVO</td><td><a href="#"
title="Selecionar Convênio de Estágio" onclick="{onclick("form", chave)}"><img
src="/sigaa/img/seta.gif"/></a></td></tr>"""


LISTA = f"""<center><div class="infoAltRem"><img src="/sigaa/img/seta.gif"/>: Selecionar Convênio
de Estágio</div></center><table class="listagem" style="width: 100%;"><caption
class="listagem">Convênios de Estágio Encontrados (2)</caption><thead><tr><th>Nº de Convênio</th>
<th>Concedente</th><th>Título</th><th>Período de Vigência</th><th>Tipo do Convênio</th>
<th>Solicitado Por</th><th>Data Solicitação</th><th>Situação</th><th colspan="5"></th></tr>
</thead>{_linha_convenio("001/2027", "12.345.678/0001-90 - EMPRESA FICTÍCIA LTDA", "j_id_jsp_3_40:0:sel")}
{_linha_convenio("002/2027", "123.456.789-09 - PESSOA FÍSICA FICTÍCIA", "j_id_jsp_3_40:1:sel")}
</table>"""
SELETOR_VAZIO = pagina(
    ops("Não foram encontrados resultados para a busca com estes parâmetros.")
    + BUSCA.replace("{lista}", ""),
    "Portal do Discente > Consulta de Convênio de Estágio",
)
SELETOR = pagina(BUSCA.replace("{lista}", LISTA), "Portal do Discente > Consulta de Convênio")

SUGESTAO_JS = (
    "Richfaces.onAvailable('form:nomeDocente', function() { new RichFaces.Suggestion('form',"
    "'form:nomeDocente','form:sbDocente',{'minChars':'1','onselect':function(suggestion,event)"
    "{A4J.AJAX.Submit('form',event,{'similarityGroupingId':'form:sbDocente:j_id_jsp_7_12',"
    "'parameters':{'form:sbDocente:j_id_jsp_7_12':'form:sbDocente:j_id_jsp_7_12'} ,"
    "'containerId':'form:orientadorDocente'} )},'similarityGroupingId':'form:sbDocente',"
    "'parameters':{'form:sbDocente':'form:sbDocente','ajaxSingle':'form:sbDocente'} ,"
    "'containerId':'form:orientadorDocente'} );});"
)


def formulario(extra: str = "", vs: str = "j_id20") -> str:
    return pagina(
        f"""<div class="descricaoOperacao"><p>Caro Usuário,</p><p>Através dessa tela, você poderá
pré-cadastrar todas as informações do seu estágio.</p></div>
<form id="formDados" name="formDados" method="post" action="{FORM_PATH}"
enctype="multipart/form-data"><input type="hidden" name="formDados" value="formDados"/>
<table class="visualizacao"><caption>Dados da Oferta de Estágio</caption>
<tr><td colspan="4" class="subFormulario">Dados do Concedente do Estágio</td></tr>
<tr><th>Tipo do Convênio:</th><td>EMPRESA PRIVADA</td></tr>
<tr><th>CPF/CNPJ:</th><td>12.345.678/0001-90</td></tr>
<tr><th>Nome:</th><td>EMPRESA FICTÍCIA LTDA</td></tr>
<tr><th>Responsável:</th><td>PESSOA RESPONSÁVEL FICTÍCIA</td></tr></table>
<table class="visualizacao"><tr><td colspan="2" class="subFormulario">Dados do Discente</td></tr>
<tr><th>CPF:</th><td>000.000.000-00</td></tr><tr><th>Matrícula:</th><td>202700000</td></tr>
<tr><th>Nome:</th><td>ESTUDANTE FICTÍCIO</td></tr></table>
<input type="hidden" name="javax.faces.ViewState" value="{vs}"/></form>
<form id="form" name="form" method="post" action="{FORM_PATH}" enctype="multipart/form-data">
<input type="hidden" name="form" value="form"/>
<table class="formulario" width="90%"><tr><td colspan="5" class="subFormulario">Dados do
Estágio</td></tr>
<tr><th class="obrigatorio" width="35%">Tipo do Estágio:</th><td colspan="4"><select
id="form:tipoEstagio" name="form:tipoEstagio"><option value="0">-- SELECIONE --</option>
<option value="1">ESTÁGIO CURRICULAR OBRIGATÓRIO</option>
<option value="2">ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO</option></select></td></tr>
<tr><th class="obrigatorio">Carga Horária Semanal:</th><td><input id="form:cargaHorariaSemanal"
type="text" name="form:cargaHorariaSemanal" value="" size="3"/></td></tr>
<tr><th style="width: 150px;">Alterna Teoria e Prática:</th><td><table
id="form:alternaTeoriaPratica"><tr><td><input type="radio" name="form:alternaTeoriaPratica"
id="form:alternaTeoriaPratica:0" value="true"/><label for="form:alternaTeoriaPratica:0">
Sim</label></td><td><input type="radio" name="form:alternaTeoriaPratica"
id="form:alternaTeoriaPratica:1" value="false" checked="checked"/><label
for="form:alternaTeoriaPratica:1"> Não</label></td></tr></table></td></tr>
<tr><th>Possui Transporte Alternativo:</th><td><input id="form:notificacao" type="checkbox"
name="form:notificacao"/></td></tr>
<tr><th class="obrigatorio">Professor Orientador do Estágio:</th><td colspan="4"><span
id="form:orientadorDocente"><input id="form:nomeDocente" type="text" name="form:nomeDocente"
value="" size="64"/><div id="form:sbDocente" class="rich-sb-common-container"></div>
<script type="text/javascript">{SUGESTAO_JS}</script></span></td></tr>
<tr><td colspan="5" class="subFormulario">Local de Estágio</td></tr>
<tr><th>Nome:</th><td><input id="form:nomeEmpresa" type="text" name="form:nomeEmpresa"
value="EMPRESA FICTÍCIA LTDA"/></td></tr>
<tr><td colspan="5" class="subFormulario">Responsável Pelo Local de Estágio</td></tr>
<tr><th>Nome:</th><td><input id="form:nomeResponsavelSetorEstagio" type="text"
name="form:nomeResponsavelSetorEstagio" value=""/></td></tr>
<tr><td colspan="5" class="subFormulario">Supervisor do Estágio</td></tr>
<tr><th width="20%" class="obrigatorio">Supervisor:</th><td><select
id="form:supervisoresEstagioComboBox" name="form:supervisoresEstagioComboBox"><option
value="0">-- SELECIONE --</option><option value="55">SUPERVISOR FICTÍCIO</option></select>
<input type="submit" id="form:addSupervisor" name="form:addSupervisor"
value="Adicionar Supervisor"/></td></tr>
<tr><td colspan="5"><table class="subFormulario" border="1"><tr><th>Matutino:</th><th><input
title="Horário de Entrada (Segunda - Matutino)" id="form:t1d2horainicio" type="text"
name="form:t1d2horainicio" onkeypress="return(formataHora(this, event))"/></th><th><input
title="Horário de Saída (Segunda - Matutino)" id="form:t1d2horaFim" type="text"
name="form:t1d2horaFim" onkeypress="return(formataHora(this, event))"/></th></tr></table>
</td></tr>
<tr><th>Apólice de Seguro Digitalizada:</th><td><input id="form:arquivoApoliceSeguro"
type="file" name="form:arquivoApoliceSeguro"/></td></tr>
<tr><td colspan="5" class="subFormulario">Vigência do Estágio</td></tr>
<tr><th class="obrigatorio">Data de Início do Estágio:</th><td><input id="form:dataInicio"
type="text" name="form:dataInicio" onkeypress="return formataData(this,event)"/></td></tr>
<tr><th>Data de Fim do Estágio:<span class="obrigatorio">&nbsp;</span></th><td><input
id="form:dataFim" type="text" name="form:dataFim" onkeypress="return formataData(this,event)"/>
</td></tr>{extra}
<tr><td class="subFormulario obrigatorio" colspan="5">Plano de Atividades</td></tr>
<tr><th colspan="4"><textarea id="form:descricaoAtividades" name="form:descricaoAtividades"
cols="100" rows="8"></textarea></th></tr>
<tfoot><tr><td colspan="5"><input type="submit" id="form:btCancel" name="form:btCancel"
value="Cancelar"/><input type="submit" id="form:btProximo" name="form:btProximo"
value="Continuar &gt;&gt;"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="{vs}"/></form>""",
        "Portal do Discente > Cadastro de Estágio",
    )


FORMULARIO = formulario()
SUGESTOES = """<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>
<table id="form:sbDocente:suggest"><tbody>
<tr class="richfaces_suggestionEntry"><td>1234567</td><td>DOCENTE ORIENTADOR FICTÍCIO</td></tr>
<tr class="richfaces_suggestionEntry"><td>7654321</td><td>DOCENTE SUBSTITUTO FICTÍCIO</td></tr>
</tbody></table><span id="ajax-view-state"><input type="hidden" name="javax.faces.ViewState"
value="j_id20"/></span></body></html>"""


def view(extra: str = "") -> str:
    return pagina(
        f"""<table class="visualizacao"><caption>Dados do Estágio</caption><tr><th>Tipo do
Estágio:</th><td>ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO</td></tr></table>
<form id="form" name="form" method="post" action="{VIEW_PATH}">
<input type="hidden" name="form" value="form"/><table class="formulario">{extra}<tfoot><tr><td>
<input type="submit" id="form:btCadastrar" name="form:btCadastrar" value="Confirmar"/>
<input type="submit" id="form:btVoltar" name="form:btVoltar" value="&lt;&lt; Voltar"/>
<input type="submit" id="form:btCancel" name="form:btCancel" value="Cancelar"/></td></tr>
</tfoot></table><input type="hidden" name="javax.faces.ViewState" value="j_id30"/></form>""",
        "Portal do Discente > Cadastro de Estágio",
    )


SUCESSO = pagina(
    '<div class="alert alert-success">Operação realizada com sucesso!</div><p>Estágios</p>',
    "Portal Discente > Gerenciar Estagiários",
)
DADOS = {
    "Tipo do Estágio": "não obrigatório",
    "Carga Horária Semanal": "20",
    "Alterna Teoria e Prática": "sim",
    "Possui Transporte Alternativo": "sim",
    "Professor Orientador do Estágio": "DOCENTE ORIENTADOR",
    "Supervisor": "SUPERVISOR FICTÍCIO",
    "Horário de Entrada (Segunda - Matutino)": "8:00",
    "Horário de Saída (Segunda - Matutino)": "12:00",
    "Data de Início do Estágio": "2027-02-01",
    "Data de Fim do Estágio": "31/07/2027",
    "Plano de Atividades": "Desenvolvimento de software fictício.",
}


# ----------------------------------------------------------------------------- unitários


def test_parse_convenios():
    linhas, msgs = P.parse_convenios(SELETOR)
    assert msgs == [] and len(linhas) == 2
    c = linhas[0].convenio
    assert (c.numero, c.numero_convenio, c.concedente, c.cnpj) == (
        1,
        "001/2027",
        "EMPRESA FICTÍCIA LTDA",
        "12.345.678/0001-90",
    )
    assert (c.vigencia, c.tipo, c.situacao) == (
        "01/01/2027 - 31/12/2028",
        "EMPRESA PRIVADA",
        "ATIVO",
    )
    assert linhas[1].convenio.cnpj is None  # CPF de pessoa física nunca é devolvido
    assert "123.456" not in str([li.convenio for li in linhas])
    assert all(li.link is not None for li in linhas)
    assert P.parse_convenios(SELETOR_VAZIO) == (
        [],
        ["Ops! Não foram encontrados resultados para a busca com estes parâmetros."],
    )


def test_parse_formulario():
    f = P.parse_formulario(FORMULARIO)
    assert f is not None and f.botao_continuar["name"] == "form:btProximo"
    assert f.botao_supervisor is not None
    assert f.dados_concedente == {
        "Tipo do Convênio": "EMPRESA PRIVADA",
        "CPF/CNPJ": "12.345.678/0001-90",
        "Nome": "EMPRESA FICTÍCIA LTDA",
    }
    campos = {c.rotulo: c for c in f.campos}
    assert set(campos) == {
        "Tipo do Estágio",
        "Carga Horária Semanal",
        "Alterna Teoria e Prática",
        "Possui Transporte Alternativo",
        "Professor Orientador do Estágio",
        "Local de Estágio - Nome",
        "Responsável Pelo Local de Estágio - Nome",
        "Supervisor",
        "Horário de Entrada (Segunda - Matutino)",
        "Horário de Saída (Segunda - Matutino)",
        "Apólice de Seguro Digitalizada",
        "Data de Início do Estágio",
        "Data de Fim do Estágio",
        "Plano de Atividades",
    }
    assert campos["Tipo do Estágio"].tipo == "selecao" and campos["Tipo do Estágio"].obrigatorio
    assert campos["Alterna Teoria e Prática"].opcoes == ["Sim", "Não"]
    assert campos["Alterna Teoria e Prática"].valor_atual == "Não"
    assert campos["Professor Orientador do Estágio"].tipo == "autocompletar"
    auto = campos["Professor Orientador do Estágio"].autocompletar
    assert (auto.sugestao, auto.container, auto.param_selecao) == (
        "form:sbDocente",
        "form:orientadorDocente",
        "form:sbDocente:j_id_jsp_7_12",
    )
    assert campos["Horário de Entrada (Segunda - Matutino)"].tipo == "hora"
    assert campos["Data de Fim do Estágio"].tipo == "data"
    assert campos["Data de Fim do Estágio"].obrigatorio
    assert campos["Apólice de Seguro Digitalizada"].tipo == "arquivo"
    assert campos["Local de Estágio - Nome"].valor_atual == "EMPRESA FICTÍCIA LTDA"
    assert P.parse_formulario(SELETOR) is None


def test_valor_campo():
    soup = P.soup_of(FORMULARIO)
    campos = {c.rotulo: c for c in P.parse_formulario(FORMULARIO).campos}
    assert P.valor_campo(soup, campos["Tipo do Estágio"], "não obrig") == (
        "2",
        "ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO",
    )
    assert P.valor_campo(soup, campos["Alterna Teoria e Prática"], "sim") == ("true", "Sim")
    assert P.valor_campo(soup, campos["Data de Início do Estágio"], "2027-2-1")[0] == "01/02/2027"
    assert (
        P.valor_campo(soup, campos["Horário de Entrada (Segunda - Matutino)"], "7h30")[0] == "07:30"
    )
    assert P.valor_campo(soup, campos["Possui Transporte Alternativo"], "não") == (None, "não")
    with pytest.raises(P.SigaaError, match="Data inválida"):
        P.valor_campo(soup, campos["Data de Início do Estágio"], "31/02/2027")
    with pytest.raises(P.SigaaError, match="Horário inválido"):
        P.valor_campo(soup, campos["Horário de Entrada (Segunda - Matutino)"], "25:00")


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, modo: str = "ok", seletor: str = SELETOR, view_html: str = view()):
        self.modo = modo  # ok | erro_continuar | recusa | timeout
        self.seletor = seletor
        self.view = view_html
        self.buscas: list[dict] = []
        self.selecoes: list[dict] = []
        self.ajax: list[dict] = []
        self.supervisor: list[dict] = []
        self.continuar: list[dict] = []
        self.confirmacoes: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=PORTAL)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_81" in dados:
            return httpx.Response(200, html=self.seletor)
        if path == PORTAL_PATH and "form:j_id_jsp_1_82" in dados:
            return httpx.Response(200, html=PORTAL.replace(
                '<div class="alert alert-warning">',
                ops("Você não possui Estágios Cadastrados.") + '<div class="alert alert-warning">',
            ))  # fmt: skip
        if path == SELETOR_PATH and dados.get("form:btBuscar") == "Buscar":
            self.buscas.append(dados)
            return httpx.Response(200, html=self.seletor)
        if path == SELETOR_PATH and any(k.endswith(":sel") for k in dados):
            self.selecoes.append(dados)
            return httpx.Response(200, html=FORMULARIO)
        if path == FORM_PATH and "AJAXREQUEST" in dados:
            self.ajax.append(dados)
            return httpx.Response(200, text=SUGESTOES, headers={"content-type": "text/xml"})
        if path == FORM_PATH:
            env = campos_multipart(req)
            if "form:addSupervisor" in env:
                self.supervisor.append(env)
                return httpx.Response(200, html=formulario(vs="j_id21"))
            self.continuar.append(env)
            if self.modo == "erro_continuar":
                return httpx.Response(200, html=formulario().replace(
                    "<h2>", ops("Data de Início: Data inválida.") + "<h2>"
                ))  # fmt: skip
            return httpx.Response(200, html=self.view)
        if path == VIEW_PATH:
            self.confirmacoes.append(dados)
            if self.modo == "timeout":
                return tempo_esgotado(req)
            if self.modo == "recusa":
                return httpx.Response(200, html=view().replace(
                    "<h2>", ops("O discente já possui estágio ativo neste período.") + "<h2>"
                ))  # fmt: skip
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


@pytest.fixture
def apolice(tmp_path):
    p = tmp_path / "apolice.pdf"
    p.write_bytes(b"%PDF-1.4 apolice")
    return p


async def test_formulario_lista_e_campos(ambiente):
    rotas, _ = ambiente()
    res = await P.formulario_pre_cadastro_estagio()
    assert res["total"] == 2 and res["convenios"][0]["numero_convenio"] == "001/2027"
    res = await P.formulario_pre_cadastro_estagio(concedente="empresa", convenio="001/2027")
    assert res["convenio"]["concedente"] == "EMPRESA FICTÍCIA LTDA"
    assert rotas.buscas[0]["form:empresa"] == "EMPRESA" and rotas.buscas[0]["form:checkEmpresa"]
    rotulos = [c["rotulo"] for c in res["campos"]]
    assert "Professor Orientador do Estágio" in rotulos and "Plano de Atividades" in rotulos
    assert len(rotas.selecoes) == 1 and rotas.continuar == []
    assert "202700000" not in str(res) and "ESTUDANTE FICTÍCIO" not in str(res)


async def test_sem_convenios(ambiente):
    rotas, _ = ambiente(seletor=SELETOR_VAZIO)
    res = await P.formulario_pre_cadastro_estagio()
    assert res["total"] == 0 and "Não foram encontrados" in res["mensagens"][0]
    res = await P.pre_cadastrar_estagio("001/2027", DADOS)
    assert "Nenhum convênio de estágio ativo" in res["erro"] and rotas.selecoes == []


async def test_previa_nao_envia(ambiente, apolice):
    rotas, _ = ambiente()
    res = await P.pre_cadastrar_estagio(
        "empresa fictícia", DADOS, arquivos={"Apólice": str(apolice)}
    )
    assert res["cadastrado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]["campos_preenchidos"]
    assert p["Professor Orientador do Estágio"] == "DOCENTE ORIENTADOR FICTÍCIO"
    assert p["Tipo do Estágio"] == "ESTÁGIO CURRICULAR NÃO OBRIGATÓRIO"
    assert p["Data de Início do Estágio"] == "01/02/2027"
    assert p["Apólice de Seguro Digitalizada"]["nome"] == "apolice.pdf"
    assert "NÃO pode ser desfeito" in res["previa"]["compromisso"]
    assert len(rotas.ajax) == 1 and rotas.ajax[0]["form:nomeDocente"] == "DOCENTE ORIENTADOR"
    assert "form:sbDocente_selection" not in rotas.ajax[0]  # prévia só consulta
    assert rotas.supervisor == [] and rotas.continuar == [] and rotas.confirmacoes == []
    assert "1234567" not in str(sem_token(res))  # SIAPE da sugestão não vai para a prévia


async def test_problemas(ambiente):
    rotas, _ = ambiente()
    res = await P.pre_cadastrar_estagio(
        "1",
        {"Nome": "X", "Cor favorita": "azul", "Tipo do Estágio": "remoto",
         "Professor Orientador do Estágio": "DOCENTE"},
    )  # fmt: skip
    probs = " | ".join(res["problemas"])
    assert "ambíguo" in probs and "'Cor favorita' não existe" in probs
    assert "Tipo de opções" in probs or "não encontrado" in probs
    assert "Preencha 'Carga Horária Semanal'" in probs and "'DOCENTE' é ambíguo" in probs
    res = await confirmar(P.pre_cadastrar_estagio, "1", {"Carga Horária Semanal": "20"})
    assert res["cadastrado"] is False and rotas.continuar == [] and rotas.confirmacoes == []


async def test_upload_recusado(ambiente, tmp_path):
    _rotas, fake = ambiente()
    segredo = tmp_path / "credentials.json"
    segredo.write_text("{}")
    res = await P.pre_cadastrar_estagio("1", DADOS, arquivos={"Apólice": str(segredo)})
    assert "não pode ser enviado" in res["erro"] and fake.posts == []


async def test_confirmar_sem_token(ambiente):
    rotas, _ = ambiente()
    res = await P.pre_cadastrar_estagio("1", DADOS, confirmar=True)
    assert res["erro"].startswith("NADA foi feito") and rotas.continuar == []


async def test_pre_cadastro_confirmado(ambiente, apolice):
    rotas, _ = ambiente()
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS, arquivos={"apólice": str(apolice)})
    assert res["cadastrado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Operação realizada com sucesso!"]
    # autocompletar: consulta (prévia) + consulta e seleção (execução)
    selecao = rotas.ajax[-1]
    assert selecao["form:sbDocente_selection"] == "0"
    assert selecao["form:sbDocente:j_id_jsp_7_12"] == "form:sbDocente:j_id_jsp_7_12"
    assert selecao["form:nomeDocente"] == "DOCENTE ORIENTADOR FICTÍCIO"
    (sup,) = rotas.supervisor
    assert texto(sup, "form:supervisoresEstagioComboBox") == "55"
    assert texto(sup, "javax.faces.ViewState") == "j_id20"
    (cont,) = rotas.continuar
    assert texto(cont, "javax.faces.ViewState") == "j_id21"  # formulário devolvido pelo SIGAA
    assert texto(cont, "form:btProximo") == "Continuar >>" and "form:btCancel" not in cont
    assert texto(cont, "form:tipoEstagio") == "2"
    assert texto(cont, "form:alternaTeoriaPratica") == "true"
    assert texto(cont, "form:notificacao") == "on"
    assert texto(cont, "form:t1d2horainicio") == "08:00"
    assert texto(cont, "form:dataFim") == "31/07/2027"
    assert texto(cont, "form:descricaoAtividades") == "Desenvolvimento de software fictício."
    assert cont["form:arquivoApoliceSeguro"] == [("apolice.pdf", b"%PDF-1.4 apolice")]
    (fim,) = rotas.confirmacoes
    assert fim["form:btCadastrar"] == "Confirmar" and "form:btVoltar" not in fim
    assert res["verificacao"]["estagios"] == []


async def test_continuar_com_erro_nao_confirma(ambiente):
    rotas, _ = ambiente(modo="erro_continuar")
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS)
    assert res["cadastrado"] is False and "Data inválida" in res["erro"]
    assert rotas.confirmacoes == []


async def test_tela_final_com_termo_nao_confirma(ambiente):
    termo = '<tr><th>Declaro que li o termo:</th><td><input type="checkbox" name="form:termo"/></td></tr>'
    rotas, _ = ambiente(view_html=view(termo))
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS)
    assert res["cadastrado"] is False and res["campos"] == ["Declaro que li o termo"]
    assert "NADA foi enviado" in res["erro"] and rotas.confirmacoes == []


async def test_tela_final_com_senha(ambiente):
    senha = '<tr><th>Senha:</th><td><input type="password" name="form:senha"/></td></tr>'
    rotas, _ = ambiente(view_html=view(senha))
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS)
    assert res["cadastrado"] is True
    assert rotas.confirmacoes[0]["form:senha"] == "certa"  # a do login, nunca exibida
    assert "certa" not in str(res)


async def test_recusa_e_timeout(ambiente):
    ambiente(modo="recusa")
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS)
    assert res["cadastrado"] is False and "estágio ativo" in res["erro"]
    _rotas, _ = ambiente(modo="timeout")
    res = await confirmar(P.pre_cadastrar_estagio, "1", DADOS)
    assert res["cadastrado"] is None and res["resultado_incerto"] is True
    assert "meus_estagios" in res["erro"]
