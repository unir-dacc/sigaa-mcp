"""Inscrição em edital de mobilidade: parsers (HTML sintético com a estrutura dos JSPs
públicos ``edital_mobilidade/lista.jsp`` e ``inscricao_mobilidade/form.jsp``) e fluxo no
FakeSigaa."""

from datetime import datetime, timedelta

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import _formulario_inscricao as fi
from sigaa_mcp.features import inscricao_mobilidade as MB
from sigaa_mcp.parsers import FUSO_SIGAA

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from .inscricoes_html import (
    PORTAL_PATH,
    campos_multipart,
    onclick,
    ops,
    pagina,
    portal,
    questionario,
    tempo_esgotado,
    texto,
)

URL_EDITAIS = "/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf"
URL_FORM = "/sigaa/relacoes_internacionais/inscricao_mobilidade/form.jsf"
URL_INSCRICOES = "/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf"
L = "j_id_jsp_1_22"

PORTAL = portal(
    {
        "Editais de Mobilidade": [
            ("Realizar Inscrição", "j_id_jsp_1_70"),
            ("Visualizar Inscrição/Processo de Mobilidade", "j_id_jsp_1_71"),
        ]
    }
)


def _data(dias: int) -> str:
    return (datetime.now(FUSO_SIGAA) + timedelta(days=dias)).strftime("%d/%m/%Y %H:%M")


def _linha(titulo: str, id_edital: str, ini: int, fim: int) -> str:
    icones = (
        f'<a href="#" title="Visualizar Edital" onclick="{onclick(L, "visualizarEdital", id=id_edital)}">'
        '<img src="/sigaa/img/view.gif"/></a>'
        f'<a href="#" title="Realizar Inscrição" onclick="{onclick(L, "realizarInscricao", id=id_edital)}">'
        '<img src="/sigaa/img/seta.gif"/></a>'
    )
    return f"""<tr class="linhaPar"><td>{titulo}</td><td>PROGRAMA FICTÍCIO DE INTERCÂMBIO</td>
<td>MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</td>
<td nowrap="nowrap" style="text-align: center;">{_data(ini)} a {_data(fim)}</td>
<td style="color:green; font-weight: bold;">PUBLICADO</td><td class="colIcone">{icones}</td></tr>"""


def editais(linhas: str) -> str:
    tabela = (
        f"""<table class="listagem"><caption class="listagem">Lista de Editais de Mobilidade
</caption><thead><tr><td><strong>Título do Edital</strong></td><td><strong>Programa de
Mobilidade</strong></td><td><strong>Tipo de Mobilidade</strong></td><td><strong>Período de
Inscrições</strong></td><td><strong>Status</strong></td><td colspan="1"></td></tr></thead>
<tbody>{linhas}</tbody></table>"""
        if linhas
        else ""
    )
    return pagina(
        f"""<form id="formListaEditais" name="formListaEditais" method="post"
action="{URL_EDITAIS}"><input type="hidden" name="formListaEditais" value="formListaEditais"/>
<table class="formulario"><caption>Filtrar Editais de Moblidade</caption></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id2"/></form>
<form id="{L}" name="{L}" method="post" action="{URL_EDITAIS}"><input type="hidden" name="{L}"
value="{L}"/><center><div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Edital
<img src="/sigaa/img/seta.gif"/>: Realizar Inscrição</div></center>{tabela}
<input type="hidden" name="javax.faces.ViewState" value="j_id2"/></form>""",
        "Portal do Discente > Realizar Inscrição",
    )


EDITAIS = editais(
    _linha("Edital Fictício de Intercâmbio 01/2027", "41", -5, 10)
    + _linha("Edital Encerrado 09/2026", "42", -60, -30)
)
EDITAIS_VAZIO = pagina(
    ops("Não foram encontrados resultados para a busca com estes parâmetros.")
    + editais("").split("<h2>", 1)[1].split("</h2>", 1)[1],
    "Portal do Discente > Realizar Inscrição",
)


def formulario(extra: str = "", arquivo_obrigatorio: bool = True) -> str:
    return pagina(
        f"""<form id="form" name="form" method="post" action="{URL_FORM}"
enctype="multipart/form-data"><input type="hidden" name="form" value="form"/>
<table class="formulario" style="width: 95%;"><caption>Dados do Edital de Mobilidade</caption>
<tbody><tr><th><b>Programa de Mobilidade:</b></th><td>PROGRAMA FICTÍCIO DE INTERCÂMBIO</td></tr>
<tr><th><b>Tipo de Mobilidade:</b></th><td>MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</td></tr>
<tr><th><b>Título do Edital:</b></th><td>Edital Fictício de Intercâmbio 01/2027</td></tr>
<tr><th><b>Período de Inscrições:</b></th><td class="periodo">01/12/2026 - 31/12/2026</td></tr>
<tr><th><b>Vagas:</b></th><td>5</td></tr>
<tr><td colspan="2"><div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar
Arquivo</div><table id="form:tbEquipe" class="listagem"><tbody><tr class="linhaPar">
<td>Edital completo (PDF)</td><td width="5%"><a href="#" title="Visualizar Documento"
onclick="{onclick("form", "tbEquipe:0:LnkVisualizar", idArquivo="900")}"><img
src="/sigaa/img/view.gif"/></a></td></tr></tbody></table></td></tr>
<tr><td colspan="2" class="subFormulario">Descrição e Orientações aos Candidatos</td></tr>
<tr><td colspan="2" class="texto">Leia o edital antes de se inscrever.</td></tr>{extra}
<tr><td colspan="2" class="subFormulario">Questionário do Edital</td></tr>
<tr><td colspan="2">{questionario("form", arquivo_obrigatorio)}</td></tr></tbody>
<tfoot><tr><td colspan="2"><input type="submit" name="form:j_id_jsp_4_30"
value="Realizar Inscrição"/><input type="submit" name="form:j_id_jsp_4_31" value="Cancelar"
onclick="return confirm('Deseja cancelar?');"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id8"/></form>""",
        "Portal do Discente > Realizar Inscrição",
    )


FORMULARIO = formulario()
SUCESSO = editais(_linha("Edital Fictício de Intercâmbio 01/2027", "41", -5, 10)).replace(
    "<h2>", '<div class="alert alert-success">Operação realizada com sucesso!</div><h2>', 1
)
JA_INSCRITO = EDITAIS.replace(
    "<h2>", ops("Você já está inscrito no edital Edital Fictício de Intercâmbio 01/2027.") + "<h2>"
)
BUSCA_INSCRICOES = pagina(
    f"""<form id="busca" name="busca" method="post" action="{URL_INSCRICOES}">
<input type="hidden" name="busca" value="busca"/><table class="formulario"><tbody>
<tr><td><input id="busca:filtrarTipo" name="busca:filtrarTipo" type="checkbox"/></td>
<td><select id="busca:tipo" name="busca:tipo"><option value="">-- SELECIONE --</option>
<option value="2">MOBILIDADE NACIONAL - ESTUDANTES DESTA IES</option></select></td></tr>
<tr><td><input id="busca:filtrarAno" name="busca:filtrarAno" type="checkbox"/></td>
<td><input id="busca:filtroAno" name="busca:filtroAno" type="text"/></td></tr></tbody>
<tfoot><tr><td><input name="busca:buscarInscricoes" type="submit" value="Buscar"/>
<input name="busca:CancelarBusca" type="submit" value="Cancelar"/></td></tr></tfoot></table>
{{tabela}}<input type="hidden" name="javax.faces.ViewState" value="j_id9"/></form>""",
    "Portal do Discente > Visualizar Inscrição/Processo de Mobilidade",
)
TABELA_INSCRICAO = """<table class="listagem"><caption>Inscrições Encontradas (1)</caption>
<thead><tr><th>Edital</th><th>Status</th></tr></thead><tbody><tr class="linhaPar">
<td>Edital Fictício de Intercâmbio 01/2027</td><td>INSCRIÇÃO SUBMETIDA</td></tr></tbody></table>"""
RESPOSTAS = {"1": "sim", "2": "Avançado"}


# ----------------------------------------------------------------------------- unitários


def test_parse_editais():
    linhas, msgs = MB.parse_editais(EDITAIS)
    assert msgs == [] and len(linhas) == 2
    e = linhas[0].edital
    assert (e.numero, e.id, e.titulo) == (1, "41", "Edital Fictício de Intercâmbio 01/2027")
    assert e.programa == "PROGRAMA FICTÍCIO DE INTERCÂMBIO" and e.status == "PUBLICADO"
    assert e.inscricoes_abertas is True and e.aceita_inscricao is True
    assert e.inicio_inscricoes and e.fim_inscricoes
    assert linhas[1].edital.inscricoes_abertas is False
    linhas, msgs = MB.parse_editais(EDITAIS_VAZIO)
    assert linhas == [] and msgs == [
        "Ops! Não foram encontrados resultados para a busca com estes parâmetros."
    ]


def test_parse_editais_cabecalho_th():
    html = EDITAIS.replace("<td><strong>Título do Edital</strong></td>", "<th>Edital</th>")
    linhas, _ = MB.parse_editais(html)
    assert linhas[0].edital.titulo == "Edital Fictício de Intercâmbio 01/2027"


def test_parse_formulario():
    f = MB.parse_formulario(FORMULARIO)
    assert f is not None and f.botao["name"] == "form:j_id_jsp_4_30"
    assert f.dados["Título do Edital"] == "Edital Fictício de Intercâmbio 01/2027"
    assert f.dados["Vagas"] == "5" and f.arquivos_do_edital == ["Edital completo (PDF)"]
    assert f.orientacoes == "Leia o edital antes de se inscrever."
    assert [p.tipo for p in f.perguntas][-1] == fi.ARQUIVO and f.perguntas[-1].obrigatoria
    assert f.desconhecidos == []
    assert MB.parse_formulario(EDITAIS) is None


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, modo: str = "ok", form_html: str = FORMULARIO, lista: str = EDITAIS):
        self.modo = modo  # ok | ja_inscrito | recusa | timeout
        self.form = form_html
        self.lista = lista
        self.cliques: list[dict] = []
        self.envios: list[dict] = []
        self.inscrito = False

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=PORTAL)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_70" in dados:
            return httpx.Response(200, html=self.lista)
        if path == PORTAL_PATH and "form:j_id_jsp_1_71" in dados:
            return httpx.Response(200, html=BUSCA_INSCRICOES.replace("{tabela}", ""))
        if path == URL_INSCRICOES:
            tabela = TABELA_INSCRICAO if self.inscrito else ""
            return httpx.Response(200, html=BUSCA_INSCRICOES.replace("{tabela}", tabela))
        if path == URL_EDITAIS and f"{L}:realizarInscricao" in dados:
            self.cliques.append(dados)
            html = JA_INSCRITO if self.modo == "ja_inscrito" else self.form
            return httpx.Response(200, html=html)
        if path == URL_FORM:
            self.envios.append(campos_multipart(req))
            if self.modo == "timeout":
                return tempo_esgotado(req)
            if self.modo == "recusa":
                return httpx.Response(200, html=formulario().replace(
                    "<h2>", ops("Responda a pergunta obrigatória.") + "<h2>"
                ))  # fmt: skip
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


@pytest.fixture
def documento(tmp_path):
    p = tmp_path / "historico.pdf"
    p.write_bytes(b"%PDF-1.4 historico ficticio")
    return p


async def test_editais_abertos(ambiente):
    ambiente()
    res = await MB.editais_mobilidade_abertos()
    assert res["total"] == 1 and res["total_listado_pelo_sigaa"] == 2
    assert res["editais"][0]["id"] == "41"
    res = await MB.editais_mobilidade_abertos(incluir_fechados=True)
    assert res["total"] == 2


async def test_previa_nao_envia(ambiente, documento):
    rotas, _ = ambiente()
    res = await MB.inscrever_edital_mobilidade(
        "intercâmbio", respostas=RESPOSTAS, documentos={"comprovante": str(documento)}
    )
    assert res["inscrito"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["edital"] == "Edital Fictício de Intercâmbio 01/2027" and p["id"] == "41"
    assert p["orientacoes"] == "Leia o edital antes de se inscrever."
    anexo = p["questionario"][-1]["arquivo"]
    assert anexo["nome"] == "historico.pdf" and anexo["tamanho_bytes"] == 27
    assert len(rotas.cliques) == 1 and rotas.cliques[0]["id"] == "41" and rotas.envios == []


async def test_problemas_e_recusa_sem_token(ambiente):
    rotas, _ = ambiente()
    res = await MB.inscrever_edital_mobilidade("1")
    probs = " | ".join(res["problemas"])
    assert "pergunta 1" in probs and "exige um arquivo" in probs
    res = await confirmar(MB.inscrever_edital_mobilidade, "Encerrado")
    assert res["inscrito"] is False and "fora do período" in res["erro"]
    res = await MB.inscrever_edital_mobilidade("1", respostas={"Nota": "10"})
    assert any("não existe" in p for p in res["problemas"])
    assert rotas.envios == []


async def test_campo_desconhecido_e_ja_inscrito(ambiente, documento):
    extra = '<tr><th>Termo:</th><td><input type="checkbox" name="form:aceite"/></td></tr>'
    ambiente(form_html=formulario(extra=extra))
    res = await MB.inscrever_edital_mobilidade(
        "1", respostas=RESPOSTAS, documentos={"6": str(documento)}
    )
    assert any("Termo" in p for p in res["problemas"]) and res["token_confirmacao"] is None
    _rotas, _ = ambiente(modo="ja_inscrito")
    res = await MB.inscrever_edital_mobilidade("1")
    assert res["problemas"] == [
        "Ops! Você já está inscrito no edital Edital Fictício de Intercâmbio 01/2027."
    ]


async def test_upload_recusado(ambiente, tmp_path):
    _rotas, fake = ambiente()
    chave = tmp_path / "id_rsa"
    chave.write_text("x")
    res = await MB.inscrever_edital_mobilidade("1", documentos={"6": str(chave)})
    assert "não pode ser enviado" in res["erro"] and fake.posts == []


async def test_sem_editais(ambiente):
    rotas, _ = ambiente(lista=EDITAIS_VAZIO)
    res = await MB.inscrever_edital_mobilidade("1")
    assert "Nenhum edital" in res["erro"] and rotas.cliques == []
    res = await MB.editais_mobilidade_abertos()
    assert res["total"] == 0 and res["mensagens"]


async def test_confirmar_sem_token(ambiente, documento):
    rotas, _ = ambiente()
    res = await MB.inscrever_edital_mobilidade(
        "1", respostas=RESPOSTAS, documentos={"6": str(documento)}, confirmar=True
    )
    assert res["erro"].startswith("NADA foi feito") and rotas.envios == []


async def test_inscricao_confirmada(ambiente, documento):
    rotas, _ = ambiente()
    app._cache["mobilidade:inscricoes:x"] = (0.0, "velho")
    res = await confirmar(
        MB.inscrever_edital_mobilidade, "41", respostas=RESPOSTAS, documentos={"6": str(documento)}
    )
    assert res["inscrito"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["verificacao"]["inscricao_encontrada"] is True
    assert "mobilidade:inscricoes:x" not in app._cache
    (env,) = rotas.envios
    t = "form:dataTableQuestionario"
    assert texto(env, f"{t}:0:respostaVf") == "true"
    assert texto(env, f"{t}:1:unicaEscolha") == "13"
    assert env[f"{t}:5:j_id_jsp_9_40"] == [("historico.pdf", b"%PDF-1.4 historico ficticio")]
    assert texto(env, "form:j_id_jsp_4_30") == "Realizar Inscrição"
    assert "form:j_id_jsp_4_31" not in env and texto(env, "javax.faces.ViewState") == "j_id8"


async def test_recusa_e_timeout(ambiente, documento):
    ambiente(modo="recusa")
    kw = {"respostas": RESPOSTAS, "documentos": {"6": str(documento)}}
    res = await confirmar(MB.inscrever_edital_mobilidade, "1", **kw)
    assert res["inscrito"] is False and "pergunta obrigatória" in res["erro"]
    _rotas, _ = ambiente(modo="timeout")
    res = await confirmar(MB.inscrever_edital_mobilidade, "1", **kw)
    assert res["inscrito"] is None and res["resultado_incerto"] is True
    assert "minha_mobilidade" in res["erro"]
