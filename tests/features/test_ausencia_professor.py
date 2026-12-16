"""Avisar Ausência do Professor: parsers (HTML sintético com a estrutura real) e fluxo contra o
FakeSigaa (prévia sem envio, recusas locais e envio confirmado só no fake)."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import ausencia_professor as A

from .. import fixtures as fx
from ..escrita import confirmar
from ..fake_sigaa import PORTAL_PATH, FakeSigaa, make_client

FORM_PATH = "/sigaa/ensino/aviso_falta/discente/form.jsf"
ID_MENU = "j_id_jsp_111_211"
MENU_ONCLICK = (
    "if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('form'),"
    f"{{'form:{ID_MENU}':'form:{ID_MENU}'}},'');}}return false"
)
#: Portal sintético com o item Outros > Avisar Ausência do Professor.
PORTAL = fx.PORTAL.replace(
    "</form>",
    f'<ul><li><a href="#" onclick="{MENU_ONCLICK}"> Avisar Ausência do Professor </a></li></ul>'
    "</form>",
)

AJUDA = """
<div id="ajuda" class="descricaoOperacao">
  <p>A notificação é completamente anônima. Nenhuma informação a seu respeito será revelada
     para qualquer docente.</p>
  <p><b>Sua privacidade está garantida.</b> O Chefe do Departamento responsável pela disciplina
     e a PROGRAD receberão sua notificação anônima.</p>
</div>"""


def formulario(
    selecionada: str | None = None,
    docentes: tuple[tuple[str, str], ...] = (),
    datas: tuple[tuple[str, str], ...] = (),
    view_state: str = "j_id3",
) -> str:
    """form#formDenuncia sintético; sem disciplina escolhida o select de data é ``data_vazio``."""

    def opt(valor: str, rotulo: str, sel: bool = False) -> str:
        return f'<option value="{valor}"{" selected" if sel else ""}>{rotulo}</option>'

    discs = (("8001", "Disciplina Exemplo"), ("8002", "Outra Disciplina"))
    sel_disc = opt("0", "--&gt; SELECIONE &lt;--", selecionada is None) + "".join(
        opt(v, r, v == selecionada) for v, r in discs
    )
    sel_doc = opt("0", "--&gt; SELECIONE &lt;--", True) + "".join(opt(v, r) for v, r in docentes)
    nome_data = "formDenuncia:data" if selecionada else "formDenuncia:data_vazio"
    sel_data = opt("", "--&gt; SELECIONE &lt;--", True) + "".join(opt(v, r) for v, r in datas)
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"><div class="alert alert-warning">O sistema será reiniciado às 22:00.</div></div>
<h2><a href='/sigaa/verPortalDiscente.do'>Portal do Discente</a> &gt; Avisar Ausência do Professor</h2>
{AJUDA}
<form id="formDenuncia" name="formDenuncia" method="post" action="{FORM_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="formDenuncia" value="formDenuncia" />
<table class="formulario"><caption>Informações sobre a notificação</caption><tbody>
  <tr><th class="required">Disciplina:</th><td>
    <select id="formDenuncia:disciplina" name="formDenuncia:disciplina" size="1" onchange="submit()">{sel_disc}</select></td></tr>
  <tr><th class="required">Professor:</th><td>
    <select id="formDenuncia:docente" name="formDenuncia:docente" size="1" onchange="verificaOutroProfessor()">{sel_doc}</select></td></tr>
  <tr><th class="required">Data da Aula:</th><td>
    <select id="{nome_data}" name="{nome_data}" size="1">{sel_data}</select></td></tr>
  <tr><th class="required">Observações:</th><td>
    <textarea id="formDenuncia:observacao" name="formDenuncia:observacao"></textarea></td></tr>
</tbody><tfoot><tr><td colspan="2">
  <input id="formDenuncia:btn_notificar" type="submit" name="formDenuncia:btn_notificar" value="Notificar" />
  <input id="formDenuncia:btn_cancelar" type="submit" name="formDenuncia:btn_cancelar" value="Cancelar" onclick="return confirm('Cancelar?');" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="{view_state}" />
</form></body></html>"""


DATAS = (
    ("07/08/2026", "Sex, 07 de Agosto de 2026"),
    ("07/08/2026", "Sex, 07 de Agosto de 2026"),  # duas aulas no mesmo dia
    ("14/08/2026", "Sex, 14 de Agosto de 2026"),
    ("15/08/2026", "Sáb, 15 de Agosto de 2026"),
)
UM_DOCENTE = (("501", "DOCENTE FICTÍCIO UM"),)
DOIS_DOCENTES = (("501", "DOCENTE FICTÍCIO UM"), ("502", "DOCENTE FICTÍCIA DOIS"))

INICIAL = formulario()
SUCESSO = """<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="info"><li>Notificação enviada com sucesso!</li></ul></div>
</body></html>"""
RECUSADO = formulario("8001", UM_DOCENTE, DATAS, "j_id5").replace(
    "<h2>",
    '<div id="painel-erros"><ul class="erros"><li>Observações: Campo obrigatório não '
    "informado.</li></ul></div><h2>",
)
SEM_TURMAS = fx.PORTAL.replace(
    '<div id="painel-mensagens">',
    '<div id="painel-mensagens"><div class="alert alert-danger">Ops! Não há turmas abertas '
    "para notificação.</div>",
)


# ----------------------------------------------------------------------------- unitários


def test_parse_formulario_inicial():
    f = A.parse_formulario(INICIAL)
    assert f.form_id == "formDenuncia" and f.action == FORM_PATH
    assert f.campos == {
        "disciplina": "formDenuncia:disciplina",
        "docente": "formDenuncia:docente",
        "data": "formDenuncia:data_vazio",
        "observacao": "formDenuncia:observacao",
    }
    assert f.obrigatorios == ["Disciplina", "Professor", "Data da Aula", "Observações"]
    assert f.botao == ("formDenuncia:btn_notificar", "Notificar")
    assert [(o.valor, o.rotulo) for o in f.disciplinas] == [
        ("8001", "Disciplina Exemplo"),
        ("8002", "Outra Disciplina"),
    ]
    assert f.docentes == [] and f.datas == []
    assert "anônima" in f.descricao and "PROGRAD" in f.descricao


def test_parse_formulario_com_disciplina():
    f = A.parse_formulario(formulario("8001", DOIS_DOCENTES, DATAS))
    assert f.campos["data"] == "formDenuncia:data"
    assert [o.selecionada for o in f.disciplinas] == [True, False]
    assert [o.rotulo for o in f.docentes] == ["DOCENTE FICTÍCIO UM", "DOCENTE FICTÍCIA DOIS"]
    assert [o.valor for o in f.datas] == ["07/08/2026", "14/08/2026", "15/08/2026"]  # sem repetir
    assert A._datas(f.datas)[0] == {
        "data": "07/08/2026",
        "data_iso": "2026-08-07",
        "dia": "Sex, 07 de Agosto de 2026",
    }


def test_parse_formulario_ausente():
    assert A.parse_formulario(SEM_TURMAS) is None
    assert A.parse_formulario("<html><form id='x'><select name='a'></select></form></html>") is None


def test_escolher_disciplina():
    ops = A.parse_formulario(INICIAL).disciplinas
    portal = {"TST00001": "DISCIPLINA EXEMPLO", "TST00002": "OUTRA DISCIPLINA"}
    assert A.escolher_disciplina(ops, "tst00002", portal).valor == "8002"
    assert A.escolher_disciplina(ops, "disciplina exemplo").valor == "8001"
    assert A.escolher_disciplina(ops, "outra").valor == "8002"
    with pytest.raises(A.SigaaError, match="ambígua"):
        A.escolher_disciplina(ops, "disciplina")
    with pytest.raises(A.SigaaError, match="não está no formulário"):
        A.escolher_disciplina(ops, "Cálculo")
    with pytest.raises(A.SigaaError, match="nenhuma disciplina"):
        A.escolher_disciplina([], "x")


def test_escolher_docente_e_data():
    um = A.parse_formulario(formulario("8001", UM_DOCENTE, DATAS))
    dois = A.parse_formulario(formulario("8001", DOIS_DOCENTES, DATAS))
    assert A.escolher_docente(um.docentes, None)[0].valor == "501"
    doc, prob = A.escolher_docente(dois.docentes, None)
    assert doc is None and "mais de um docente" in prob
    assert A.escolher_docente(dois.docentes, "fictícia")[0].valor == "502"
    assert A.escolher_docente(dois.docentes, "ficticio um")[0].valor == "501"
    assert "ambíguo" in A.escolher_docente(dois.docentes, "docente")[1]
    assert "não leciona" in A.escolher_docente(dois.docentes, "Fulano")[1]
    assert "nenhum docente" in A.escolher_docente([], None)[1]

    assert A.escolher_data(um.datas, "14/08/2026")[0].rotulo.startswith("Sex, 14")
    assert A.escolher_data(um.datas, "2026-08-07")[0].valor == "07/08/2026"
    assert A.escolher_data(um.datas, "7/8/2026")[0].valor == "07/08/2026"
    dia, prob = A.escolher_data(um.datas, "21/08/2026")
    assert dia is None and "não é uma data de aula" in prob and "15/08/2026" in prob
    assert "inválida" in A.escolher_data(um.datas, "amanhã")[1]
    assert "nenhuma data" in A.escolher_data([], "07/08/2026")[1]


def test_montar_envio():
    html = formulario("8001", UM_DOCENTE, DATAS, "j_id4")
    f = A.parse_formulario(html)
    sub = A.montar_envio(
        html,
        "https://sigaa.exemplo" + FORM_PATH,
        f,
        f.disciplinas[0],
        f.docentes[0],
        f.datas[1],
        "Não compareceu.",
    )
    assert sub.url == "https://sigaa.exemplo" + FORM_PATH
    assert sub.data["formDenuncia:disciplina"] == "8001"
    assert sub.data["formDenuncia:docente"] == "501"
    assert sub.data["formDenuncia:data"] == "14/08/2026"
    assert sub.data["formDenuncia:observacao"] == "Não compareceu."
    assert sub.data["formDenuncia:btn_notificar"] == "Notificar"
    assert "formDenuncia:btn_cancelar" not in sub.data
    assert sub.data["javax.faces.ViewState"] == "j_id4"


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Portal com o menu, formulário (GET via menu) e recarga ao escolher a disciplina."""

    def __init__(
        self,
        docentes=UM_DOCENTE,
        resultado: str = SUCESSO,
        menu: str | None = None,
    ):
        self.docentes = docentes
        self.resultado = resultado
        self.menu = menu or INICIAL
        self.recargas: list[dict] = []
        self.envios: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=PORTAL)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and f"form:{ID_MENU}" in dados:
            return httpx.Response(200, html=self.menu)
        if path == FORM_PATH:
            if "formDenuncia:btn_notificar" in dados:
                assert dados["javax.faces.ViewState"] == "j_id4"
                self.envios.append(dados)
                return httpx.Response(200, html=self.resultado)
            assert dados["javax.faces.ViewState"] == "j_id3"
            self.recargas.append(dados)
            disc = dados["formDenuncia:disciplina"]
            return httpx.Response(200, html=formulario(disc, self.docentes, DATAS, "j_id4"))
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


async def test_turmas_ausencia(ambiente):
    rotas, _ = ambiente()
    res = await A.turmas_ausencia()
    assert res["disponivel"] is True
    assert res["turmas"] == [
        {"nome": "Disciplina Exemplo", "codigo": "TST00001"},
        {"nome": "Outra Disciplina", "codigo": "TST00002"},
    ]
    assert [c["campo"] for c in res["campos"]] == ["disciplina", "docente", "data", "observacao"]
    assert all(c["obrigatorio"] for c in res["campos"])
    assert "PROGRAD" in res["destino"] and res["mensagens"] == []
    assert "turma" not in res and rotas.recargas == []


async def test_turmas_ausencia_com_turma(ambiente):
    rotas, _ = ambiente()
    res = await A.turmas_ausencia("TST00001")
    t = res["turma"]
    assert (t["nome"], t["codigo"]) == ("Disciplina Exemplo", "TST00001")
    assert t["docentes"] == ["DOCENTE FICTÍCIO UM"]
    assert [d["data"] for d in t["datas"]] == ["07/08/2026", "14/08/2026", "15/08/2026"]
    assert len(rotas.recargas) == 1 and rotas.envios == []
    assert "formDenuncia:btn_notificar" not in rotas.recargas[0]


async def test_turmas_ausencia_sem_turmas(ambiente):
    ambiente(menu=SEM_TURMAS)
    res = await A.turmas_ausencia()
    assert res == {
        "disponivel": False,
        "turmas": [],
        "mensagens": ["Ops! Não há turmas abertas para notificação."],
    }
    res = await A.avisar_ausencia_professor("TST00001", "07/08/2026", "x")
    assert "indisponível" in res["erro"] and "Ops!" in res["erro"]


async def test_previa_sem_confirmar_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await A.avisar_ausencia_professor("TST00001", "2026-08-14", "Professor não veio.")
    assert res["enviado"] is False and res["problemas"] == []
    assert rotas.envios == [] and len(rotas.recargas) == 1
    p = res["previa"]
    assert (p["turma"], p["codigo"]) == ("Disciplina Exemplo", "TST00001")
    assert p["docente"] == "DOCENTE FICTÍCIO UM"
    assert (p["data"], p["data_iso"]) == ("14/08/2026", "2026-08-14")
    assert p["dia"] == "Sex, 14 de Agosto de 2026"
    assert p["observacao"] == "Professor não veio."
    assert "PROGRAD" in p["destino"] and p["pode_ser_desfeito"] is False
    assert "não pode ser desfeito" in res["aviso"] and "confirmar=true" in res["aviso"]
    assert res["token_confirmacao"]


async def test_confirmar_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await A.avisar_ausencia_professor(
        "TST00001", "2026-08-14", "Professor não veio.", confirmar=True
    )
    assert res["enviado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.envios == []
    # token de outra data não vale
    outra = await A.avisar_ausencia_professor("TST00001", "07/08/2026", "Professor não veio.")
    res = await A.avisar_ausencia_professor(
        "TST00001",
        "2026-08-14",
        "Professor não veio.",
        confirmar=True,
        token_confirmacao=outra["token_confirmacao"],
    )
    assert res["enviado"] is False and rotas.envios == []


async def test_envio_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["ausencia:"] = (0.0, "velho")
    res = await confirmar(
        A.avisar_ausencia_professor, "outra disciplina", "07/08/2026", "Ausência sem aviso prévio."
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Notificação enviada com sucesso!"]
    assert len(rotas.envios) == 1
    d = rotas.envios[0]
    assert d["formDenuncia:disciplina"] == "8002"
    assert d["formDenuncia:docente"] == "501"
    assert d["formDenuncia:data"] == "07/08/2026"
    assert d["formDenuncia:observacao"] == "Ausência sem aviso prévio."  # ISO-8859-1 no fake
    assert d["formDenuncia:btn_notificar"] == "Notificar"
    assert "formDenuncia:btn_cancelar" not in d
    assert "ausencia:" not in app._cache


async def test_envio_recusado_pelo_sigaa(ambiente):
    rotas, _ = ambiente(resultado=RECUSADO)
    res = await confirmar(A.avisar_ausencia_professor, "TST00001", "07/08/2026", "x")
    assert res["enviado"] is False and "Campo obrigatório" in res["erro"]
    assert len(rotas.envios) == 1


async def test_recusas_locais_sem_enviar(ambiente):
    rotas, _ = ambiente(docentes=DOIS_DOCENTES)
    # data fora das aulas, sem observação e sem escolher entre dois docentes
    res = await A.avisar_ausencia_professor("TST00001", "21/08/2026", confirmar=True)
    assert res["enviado"] is False
    assert "mais de um docente" in res["erro"]
    assert "não é uma data de aula" in res["erro"]
    assert "Observações" in res["erro"]
    previa = await A.avisar_ausencia_professor("TST00001", "21/08/2026")
    assert len(previa["problemas"]) == 3 and previa["previa"]["docente"] is None
    ok = await A.avisar_ausencia_professor(
        "TST00001", "15/08/2026", "Faltou.", docente="fictícia dois"
    )
    assert ok["problemas"] == [] and ok["previa"]["docente"] == "DOCENTE FICTÍCIA DOIS"
    assert rotas.envios == []


async def test_turma_inexistente(ambiente):
    rotas, _ = ambiente()
    res = await A.avisar_ausencia_professor("Cálculo III", "07/08/2026", "x", confirmar=True)
    assert "não está no formulário" in res["erro"]
    assert rotas.envios == [] and rotas.recargas == []


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["turmas_ausencia"].annotations.read_only_hint is True
    av = tools["avisar_ausencia_professor"]
    assert av.annotations.read_only_hint is False
    assert "confirmar" in av.input_schema["properties"]
    assert "token_confirmacao" in av.input_schema["properties"]
    assert "confirmar=true" in av.description
