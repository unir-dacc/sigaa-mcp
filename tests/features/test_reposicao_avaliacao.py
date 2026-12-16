"""Reposição de avaliação: parsers (HTML sintético com a estrutura real) e fluxos de consulta
e de escrita (prévia + token) contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import reposicao_avaliacao as R

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from . import ensino_escritas_comum as C

BASE = "/sigaa/graduacao/solicitacao_reposicao_prova"
SEM_AVALIACOES = (
    "Não existe nenhuma Avaliação disponível para Reposição, ou está fora do prazo para "
    "solicitar reposição!"
)


def _avaliacao(n: int, desc: str, data: str, hora: str, ida: str, classe="linhaPar") -> str:
    sufixo = "" if n == 1 else f"j_id_{n}"
    return f"""
    <tr><td colspan="4"><table class="listagem" align="center" style="width: 60%;">
      <tr class="{classe}">
        <td style="text-align:left; width: 150px;"> {desc} </td>
        <td style="text-align:center; width: 100px;"> {data} </td>
        <td style="text-align:left; width: 120px;"> {hora} </td>
        <td style="width: 30px; text-align: right;">
          <a href="#" id="j_id_jsp_1_2:btAvaliacao{sufixo}" title="Selecionar Avaliação"
             onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('j_id_jsp_1_2'),{{'j_id_jsp_1_2:btAvaliacao{sufixo}':'j_id_jsp_1_2:btAvaliacao{sufixo}','idAvaliacao':'{ida}'}},'');}}return false"><img src="/sigaa/img/avancar.gif"/></a>
        </td>
      </tr></table></td></tr>"""


def _turma(texto: str, turma: str, docentes: str) -> str:
    return f"""
    <tr style="background-color: #C4D2EB">
      <td>{texto}</td><td align="center">{turma}</td><td colspan="2">{docentes}</td>
    </tr>
    <tr><td colspan="4"><table class="listagem" align="center" style="width: 60%;"><thead><tr>
      <th style="text-align:left;">Avaliação</th><th style="text-align:center;">Data</th>
      <th style="text-align:left;">Hora</th><th style="width: 30px;"> </th>
    </tr></thead></table></td></tr>"""


LISTA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2> Portal do Discente &gt; Reposição de Avaliação &gt; Solicitar de Reposição de Avaliação </h2>
<div class="descricaoOperacao"><p>Selecione a Avaliação perdida, para realizar a sua
Solicitação de Reposição.</p></div>
<form id="j_id_jsp_1_2" name="j_id_jsp_1_2" method="post"
      action="{BASE}/lista_turmas.jsf" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="j_id_jsp_1_2" value="j_id_jsp_1_2" />
<table class="listagem" width="80%">
  <thead><tr><td width="60%">Disciplina</td><td>Turma</td><td>Docente(s)</td><td> </td></tr></thead>
  {_turma("TST00001 - Disciplina Exemplo", "01", "DOCENTE FICTICIO UM")}
  {_avaliacao(1, "1ª Avaliação", "10/12/2026", "14:00", "111")}
  {_avaliacao(2, "2ª Avaliação", "15/12/2026", "08:00", "112", "linhaImpar")}
  {_turma("TST00002 - Outra Disciplina", "02", "DOCENTE FICTICIO DOIS")}
  {_avaliacao(3, "1ª Avaliação", "12/12/2026", "10:00", "221")}
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id2" />
</form></body></html>
"""


def formulario(extra: str = "", erro: str = "", tamanho: str = "5") -> str:
    painel = f'<div id="painel-erros"><ul class="erros"><li>{erro}</li></ul></div>' if erro else ""
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{painel}
<h2> Portal do Discente &gt; Reposição de Avaliação &gt; Solicitar de Reposição de Avaliação
&gt; Selecionar Turma </h2>
<form id="form" name="form" method="post" action="{BASE}/form.jsf" enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<table class="formulario" style="width: 90%"><caption> Reposição de Avalição </caption>
  <tr><td colspan="3" class="subFormulario">Dados da Avaliação Perdida</td></tr>
  <tr><td colspan="3"><table class="visualizacao" style="width: 100%">
    <tr><th>Turma:</th><td>TST00001 - Disciplina Exemplo - Turma: 01</td></tr>
    <tr><th>Docente(s):</th><td>DOCENTE FICTICIO UM</td></tr>
    <tr><th>Avaliação:</th><td> 2ª Avaliação </td></tr>
    <tr><th>Data/Hora:</th><td><span id="form:data">15/12/2026</span> - <span id="form:hora">08:00</span></td></tr>
  </table></td></tr>
  <tr><td colspan="3" class="subFormulario">Dados da Reposição</td></tr>
  <tr><th class="obrigatorio" width="15%">Justificativa:</th>
    <td width="30%"><textarea cols="100" id="form:justificativa" name="form:justificativa" rows="5"></textarea></td>
    <td><div class="popUp">Informe o Motivo pelo qual está solicitando a Reposição de Avaliação.</div></td></tr>
  <tr><th width="15%">Anexar Arquivo:</th>
    <td colspan="2"><input id="form:anexo" name="form:anexo" size="100" type="file"/>
    <div class="popUp">Selecione o arquivo que comprove a ausência na avaliação para ser
    enviado como anexo. (Tamanho máximo: {tamanho} MB)</div></td></tr>
  {extra}
  <tfoot><tr><td colspan="3">
    <input name="form:j_id_jsp_5_6" type="submit" value="Confirmar"/><input name="form:j_id_jsp_5_7" type="submit" value="&lt;&lt; Selecionar Outra Turma"/><input name="form:j_id_jsp_5_8" type="submit" value="Cancelar"/>
  </td></tr></tfoot>
</table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></body></html>
"""


def solicitacoes(linhas: str = "", info: str = "") -> str:
    vazio = '<tr><td colspan="8" align="center"><i>Nenhum Solicitação Cadastrada.</i></td></tr>'
    painel = f'<div id="painel-erros"><ul class="info"><li>{info}</li></ul></div>' if info else ""
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{painel}
<h2> Portal do Discente &gt; Reposição de Avaliação &gt; Exibir Solicitações </h2>
<form id="form" name="form" method="post" action="{BASE}/lista.jsf">
<table class="listagem"><caption>Lista de Solicitações</caption>
<thead><tr><th>Data da Solicitação</th><th>Discente</th><th>Curso</th><th>Avaliação</th>
<th>Data da Avaliação</th><th>Status</th><th></th><th></th></tr></thead>
<tbody>{linhas or vazio}</tbody></table></form></body></html>
"""


LINHA_NOVA = (
    '<tr class="linhaPar"><td>16/12/2026</td><td>ALUNO FICTICIO</td><td>CURSO</td>'
    "<td>2ª Avaliação</td><td>15/12/2026</td><td>CADASTRADA</td><td></td><td></td></tr>"
)
SUCESSO = (
    "Sua solicitação foi cadastrada com sucesso. Foi enviado um e-mail para o(s) Docente(s) da "
    "disciplina informada, notificando sua solicitação para que seja analisada."
)


class Rotas:
    def __init__(self, lista=LISTA, form=None, resultado="sucesso"):
        self.lista = lista
        self.form = form or formulario()
        self.resultado = resultado
        self.selecionadas: list[str] = []
        self.envios: list[httpx.Request] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == C.PORTAL_PATH:
            return C.html(C.portal())
        if req.method != "POST":
            return None
        if path == C.PORTAL_PATH and C.clicou(dados, "solicitar_reposicao"):
            return C.html(self.lista)
        if path == C.PORTAL_PATH and C.clicou(dados, "exibir_reposicao"):
            return C.html(solicitacoes(LINHA_NOVA if self.envios else ""))
        if path == f"{BASE}/lista_turmas.jsf" and "idAvaliacao" in dados:
            self.selecionadas.append(dados["idAvaliacao"])
            return C.html(self.form)
        if path == f"{BASE}/form.jsf":
            self.envios.append(req)
            if self.resultado == "timeout":
                raise httpx.ReadTimeout("lento", request=req)
            if self.resultado == "erro":
                return C.html(formulario(erro="Já existe uma solicitação ativa para a avaliação."))
            return C.html(solicitacoes(LINHA_NOVA, info=SUCESSO))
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
def comprovante(tmp_path):
    p = tmp_path / "atestado.pdf"
    p.write_bytes(b"%PDF-1.4 atestado medico ficticio")
    return p


# ----------------------------------------------------------------------------- parsers


def test_parse_avaliacoes():
    itens, msgs = R.parse_avaliacoes(LISTA)
    assert msgs == [] and len(itens) == 3
    a = itens[1].avaliacao
    assert (a.indice, a.codigo, a.disciplina, a.turma) == (
        2,
        "TST00001",
        "Disciplina Exemplo",
        "01",
    )
    assert (a.avaliacao, a.data, a.data_original, a.hora) == (
        "2ª Avaliação",
        "2026-12-15",
        "15/12/2026",
        "08:00",
    )
    assert a.docentes == "DOCENTE FICTICIO UM" and itens[1].id_avaliacao == "112"
    assert itens[2].avaliacao.codigo == "TST00002" and itens[2].avaliacao.turma == "02"


def test_parse_avaliacoes_fora_do_prazo_volta_ao_portal():
    itens, msgs = R.parse_avaliacoes(C.portal(C.ops(SEM_AVALIACOES)))
    assert itens == [] and msgs == [f"Ops! {SEM_AVALIACOES}"]


def test_parse_avaliacoes_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        R.parse_avaliacoes("<html><body><p>Página nova</p></body></html>")


def test_parse_formulario():
    f = R.parse_formulario(formulario())
    assert (f.form_id, f.action, f.multipart) == ("form", f"{BASE}/form.jsf", True)
    assert (f.campo_justificativa, f.campo_arquivo) == ("form:justificativa", "form:anexo")
    assert f.botao_confirmar == ("form:j_id_jsp_5_6", "Confirmar")
    assert f.tamanho_maximo_mb == 5.0 and f.campos_desconhecidos == []
    assert f.dados["Avaliação"] == "2ª Avaliação" and f.dados["Data/Hora"] == "15/12/2026 - 08:00"


def test_parse_formulario_campo_desconhecido():
    extra = '<tr><th>Local da Prova:</th><td><input type="text" name="form:local"/></td></tr>'
    assert R.parse_formulario(formulario(extra)).campos_desconhecidos == ["Local da Prova"]


def test_parse_formulario_ausente_mostra_mensagens():
    erro = '<div id="painel-erros"><ul class="erros"><li>Período de Férias</li></ul></div>'
    with pytest.raises(SigaaError, match="Período de Férias"):
        R.parse_formulario(f"<html><body>{erro}</body></html>")


def test_escolher():
    itens, _ = R.parse_avaliacoes(LISTA)
    assert R.escolher(itens, "TST00001", "2ª Avaliação").id_avaliacao == "112"
    assert R.escolher(itens, "disciplina exemplo", "10/12/2026").id_avaliacao == "111"
    assert R.escolher(itens, "tst00002", "1a avaliacao").id_avaliacao == "221"
    assert R.escolher(itens, "Outra Disciplina", "3").id_avaliacao == "221"
    with pytest.raises(SigaaError, match="ambígua"):
        R.escolher(itens, "TST00001", "avaliacao")
    with pytest.raises(SigaaError, match="sem avaliação para reposição"):
        R.escolher(itens, "XYZ99999", "1ª Avaliação")
    with pytest.raises(SigaaError, match="não encontrada"):
        R.escolher(itens, "TST00002", "2ª Avaliação")


# ----------------------------------------------------------------------------- integração


def _envios(fake: FakeSigaa) -> list[str]:
    return [p for p, _ in fake.posts if p.endswith("/form.jsf")]


async def test_avaliacoes_para_reposicao(ambiente):
    rotas, fake = ambiente()
    res = await R.avaliacoes_para_reposicao()
    assert res["total"] == 3 and res["avaliacoes"][0]["avaliacao"] == "1ª Avaliação"
    assert "justificativa" in res["campos_exigidos"] and res["regras"]
    assert rotas.selecionadas == [] and _envios(fake) == []


async def test_avaliacoes_fora_do_prazo(ambiente):
    ambiente(lista=C.portal(C.ops(SEM_AVALIACOES)))
    res = await R.avaliacoes_para_reposicao()
    assert res["total"] == 0 and "fora do prazo" in res["mensagens"][0]


async def test_previa_sem_confirmar_nao_envia(ambiente, comprovante):
    rotas, fake = ambiente()
    res = await R.solicitar_reposicao_avaliacao(
        "TST00001", "2ª Avaliação", "Estava internado", str(comprovante)
    )
    assert res["solicitado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert (p["codigo"], p["avaliacao"], p["data"], p["hora"]) == (
        "TST00001",
        "2ª Avaliação",
        "2026-12-15",
        "08:00",
    )
    assert p["justificativa"] == "Estava internado" and p["arquivo"] == "atestado.pdf"
    assert p["docentes"] == "DOCENTE FICTICIO UM" and p["tamanho_maximo_anexo_mb"] == 5.0
    assert "OFICIAL" in res["aviso"] and "e-mail" in res["aviso"]
    assert rotas.selecionadas == ["112"] and _envios(fake) == []


async def test_confirmar_sem_token_nao_envia(ambiente):
    rotas, fake = ambiente()
    res = await R.solicitar_reposicao_avaliacao(
        "TST00001", "2ª Avaliação", "Estava internado", confirmar=True
    )
    assert res["solicitado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.envios == [] and _envios(fake) == []


async def test_envio_confirmado_com_anexo(ambiente, comprovante):
    rotas, _fake = ambiente()
    app._cache["solicitacoes:reposicao_avaliacao"] = (0.0, "velho")
    res = await confirmar(
        R.solicitar_reposicao_avaliacao,
        "TST00001",
        "2ª Avaliação",
        "Estava internado (atestado anexo)",
        str(comprovante),
    )
    assert res["solicitado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["verificado_na_lista"] is True and res["solicitacao"]["Status"] == "CADASTRADA"
    assert "Discente" not in res["solicitacao"]
    assert any("cadastrada com sucesso" in m for m in res["mensagens"])
    assert "solicitacoes:reposicao_avaliacao" not in app._cache
    (req,) = rotas.envios
    assert req.headers["content-type"].startswith("multipart/form-data")
    partes = C.partes_multipart(req)
    assert partes["form:justificativa"] == (None, b"Estava internado (atestado anexo)")
    assert partes["form:j_id_jsp_5_6"] == (None, b"Confirmar")
    assert partes["form:anexo"] == ("atestado.pdf", comprovante.read_bytes())
    assert partes["javax.faces.ViewState"] == (None, b"j_id4")
    assert "form:j_id_jsp_5_8" not in partes and "form:j_id_jsp_5_7" not in partes


async def test_envio_confirmado_sem_anexo(ambiente):
    rotas, _fake = ambiente()
    res = await confirmar(R.solicitar_reposicao_avaliacao, "TST00001", "2ª", "Doença")
    assert res["solicitado"] is True
    req = rotas.envios[0]
    assert req.headers["content-type"].startswith("multipart/form-data")
    partes = C.partes_multipart(req)
    assert "form:anexo" not in partes  # sem comprovante: nenhuma parte de arquivo
    assert partes["form:justificativa"] == (None, "Doença".encode("iso-8859-1"))


async def test_recusa_do_sigaa(ambiente):
    ambiente(resultado="erro")
    res = await confirmar(R.solicitar_reposicao_avaliacao, "TST00001", "2ª", "Doença")
    assert res["solicitado"] is False
    assert res["erro"].startswith("O SIGAA recusou a solicitação de reposição")
    assert "solicitação ativa" in res["erro"]


async def test_timeout_no_envio_e_resultado_incerto(ambiente):
    ambiente(resultado="timeout")
    res = await confirmar(R.solicitar_reposicao_avaliacao, "TST00001", "2ª", "Doença")
    assert res["solicitado"] is None and res["resultado_incerto"] is True
    assert "andamento_solicitacoes" in res["erro"] and "NÃO repita" in res["erro"]


async def test_fora_do_periodo_sem_itens(ambiente):
    rotas, fake = ambiente(lista=C.portal(C.ops(SEM_AVALIACOES)))
    res = await confirmar(R.solicitar_reposicao_avaliacao, "TST00001", "2ª", "Doença")
    assert "Nenhuma avaliação disponível" in res["erro"] and "fora do prazo" in res["erro"]
    assert "solicitado" not in res or res["solicitado"] is not True
    assert rotas.envios == [] and _envios(fake) == []


async def test_campo_desconhecido_bloqueia(ambiente):
    extra = '<tr><th>Local da Prova:</th><td><input type="text" name="form:local"/></td></tr>'
    rotas, fake = ambiente(form=formulario(extra))
    previa = await R.solicitar_reposicao_avaliacao("TST00001", "2ª", "Doença")
    assert previa["token_confirmacao"] is None
    assert any("Local da Prova" in p for p in previa["problemas"])
    res = await confirmar(R.solicitar_reposicao_avaliacao, "TST00001", "2ª", "Doença")
    assert res["solicitado"] is False and "Local da Prova" in res["erro"]
    assert rotas.envios == [] and _envios(fake) == []


async def test_justificativa_vazia_e_arquivo_grande(ambiente, tmp_path):
    grande = tmp_path / "grande.pdf"
    grande.write_bytes(b"%PDF" + b"0" * (5 * 1024 * 1024))
    ambiente()
    res = await R.solicitar_reposicao_avaliacao("TST00001", "2ª", "   ", str(grande))
    assert res["token_confirmacao"] is None
    assert any("justificativa é obrigatória" in p for p in res["problemas"])
    assert any("no máximo 5 MB" in p for p in res["problemas"])


async def test_upload_recusado(ambiente, tmp_path, monkeypatch):
    _rotas, fake = ambiente()
    monkeypatch.setenv("HOME", str(tmp_path))
    for nome in (".atestado.pdf", "credentials.json"):
        segredo = tmp_path / nome
        segredo.write_text("x")
        res = await R.solicitar_reposicao_avaliacao("TST00001", "2ª", "Doença", str(segredo))
        assert "Por segurança" in res["erro"]
    assert fake.posts == []  # nem o login foi feito


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["avaliacoes_para_reposicao"].annotations.read_only_hint is True
    t = tools["solicitar_reposicao_avaliacao"]
    assert t.annotations.read_only_hint is False and t.annotations.idempotent_hint is False
    assert {"confirmar", "token_confirmacao"} <= set(t.input_schema["properties"])
    assert "confirmar=true" in t.description
