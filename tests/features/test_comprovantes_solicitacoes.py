"""Feature comprovantes_solicitacoes (Ensino > comprovantes de solicitações), somente leitura.

HTML sintético: o portal com os submenus reais (mesmos textos e a mesma estrutura ``li > a``
de seção) e o alerta "Ops!" real; o comprovante com dados foi modelado pelo comprovante de
matrícula (mesmo layout de impressão do SIGAA). Todo o conteúdo é fictício.
"""

from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import comprovantes_solicitacoes as C

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
PDF = b"%PDF-1.4\n% comprovante ficticio\n%%EOF\n"

#: (seção, item) -> id JSF fictício; inclui itens de ESCRITA que nunca podem ser clicados
MENU = {
    ("Solicitar Turmas Específicas", "Solicitar Turma Específica"): "j_id_jsp_600_47",
    ("Solicitar Turmas Específicas", "Visualizar Solicitações Enviadas"): "j_id_jsp_600_48",
    ("Solicitar Turmas Específicas", "Emitir Comprovante de Solicitações"): "j_id_jsp_600_49",
    ("Solicitações de Turma de Férias", "Solicitar Turma de Férias"): "j_id_jsp_600_50",
    ("Solicitações de Turma de Férias", "Visualizar Solicitações Enviadas"): "j_id_jsp_600_51",
    ("Solicitações de Turma de Férias", "Emitir Comprovante de Solicitações"): "j_id_jsp_600_52",
    ("Solicitar Matrícula em Turma de Pós-graduação", "Solicitar Matrícula"): "j_id_jsp_600_53",
    (
        "Solicitar Matrícula em Turma de Pós-graduação",
        "Ver Comprovante de Solicitação de Matrícula",
    ): "j_id_jsp_600_54",
    (None, "Consultar Minhas Notas"): "j_id_jsp_600_4",
}
PERMITIDOS = {
    "especifica": MENU[("Solicitar Turmas Específicas", "Emitir Comprovante de Solicitações")],
    "ferias": MENU[("Solicitações de Turma de Férias", "Emitir Comprovante de Solicitações")],
    "pos_graduacao": MENU[
        (
            "Solicitar Matrícula em Turma de Pós-graduação",
            "Ver Comprovante de Solicitação de Matrícula",
        )
    ],
}


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f" {texto} </a></li>"
    )


def _alerta(texto: str, ops: bool = True) -> str:
    classe = "danger" if ops else "warning"
    return f"""
<div class="alert alert-{classe} alert-dismissible" role="alert">
  <button type="button" class="close" data-dismiss="alert"><span aria-hidden="true">&times;</span>
  <span class="sr-only">Fechar</span></button>
  <div class="icone"><span class="glyphicon glyphicon-remove-sign"></span></div>
  <div class="conteudo">{"<p><b>Ops!</b></p>" if ops else ""}
    <ul><li>{texto}</li></ul>
  </div>
</div>"""


def _portal(alerta: str = "") -> str:
    secoes: dict[str | None, list[str]] = {}
    for (secao, texto), jid in MENU.items():
        secoes.setdefault(secao, []).append(_link(jid, texto))
    menu = "".join(
        f'<li><a href="#">{s}</a><ul>{"".join(itens)}</ul></li>' if s else "".join(itens)
        for s, itens in secoes.items()
    )
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div id="painel-mensagens">{alerta}
  <div class="alert alert-warning alert-dismissible" role="alert">
    <button type="button" class="close"><span>&times;</span></button>
    O sistema será reiniciado às 22:00 para fins de atualização.</div>
</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9">
  <ul>{menu}</ul>
</form>
</body></html>"""


PORTAL = _portal()
OPS_ESPECIFICA = "O Discente não possui nenhuma solicitação de Específica pendente."
OPS_FERIAS = "O Discente não possui nenhuma solicitação de de Férias pendente."
SEM_POS = "Você ainda não solicitou matrícula no semestre 2099.2"

_DISCENTE = """
<table class="visualizacao bg-claro" style="width: 90%">
<tr><td width="1%"></td><th style="text-align: right;">Matrícula:</th><td>20990000001</td></tr>
<tr><td></td><th style="text-align: right;"> Discente: </th><td> ALUNA FICTICIA </td></tr>
<tr><td></td><th style="text-align: right;">Curso: </th><td> CURSO FICTÍCIO - BACHARELADO </td></tr>
<tr><td></td><th style="text-align: right;"> Status: </th><td> ATIVO </td></tr>
<tr><td></td><th style="text-align: right;">Tipo:</th><td> REGULAR </td></tr>
</table>"""

_RODAPE = """
<div style="color: gray; text-align: center" >
<center>Para verificar a autenticidade deste documento acesse https://sigaa.exemplo.br/sigaa/public,
informando <br/>o número do documento e o código de verificação.</center>
<center>Data de Emissão: 02/12/2099 </center>
<center>Número do Documento: 888</center>
<center>Código de Verificação: f1c71c10a0</center>
</div>"""


def _comprovante(titulo: str, tabela: str, grade: str = "") -> str:
    return f"""
<html><head><title>SIGAA</title></head><body>
<div id="relatorio-container">
<div id="relatorio-cabecalho"><div id="texto">Universidade Fictícia<br>
<span class="dataAtual"> Emitido em 02/12/2099 09:30 </span></div></div>
<div id="relatorio">
<h3> {titulo} </h3>
<h4> Período 2099.2 </h4>
{_DISCENTE}
<br />
{tabela}
{grade}
</div>
{_RODAPE}
</div>
</body></html>"""


COMPROVANTE_FERIAS = _comprovante(
    "Comprovante de Solicitação de Turma de Férias N° 4321",
    """
<table class="listagem" style="width: 100%">
<caption>Solicitações</caption>
<thead><tr><th>Componente Curricular</th><th>Data da Solicitação</th><th>Situação</th>
<th>Discente</th></tr></thead>
<tbody>
<tr class="linhaPar"><td>TST00010 - Disciplina de Férias Fictícia - 60h</td>
<td>01/12/2099</td><td>SOLICITADA</td><td>ALUNA FICTICIA</td></tr>
<tr class="linhaImpar"><td>TST00011 - Outra Disciplina - 30h</td>
<td>02/12/2099</td><td>ATENDIDA</td><td>ALUNA FICTICIA</td></tr>
</tbody>
</table>""",
)

_GRADE = """
<table width="100%" class="formulario" align="center">
<tr class="titulo"><td width="14%" align="center">Horários</td><td>Seg</td><td>Ter</td>
<td>Qua</td><td>Qui</td><td>Sex</td><td>Sáb</td></tr>
<tr><td align="center">08:00 - 08:50</td><td><span id="2_101">---</span></td>
<td><span id="3_101">---</span></td><td><span id="4_101">---</span></td>
<td><span id="5_101">---</span></td><td><span id="6_101">---</span></td>
<td><span id="7_101">---</span></td></tr>
<tr><td align="center">08:50 - 09:40</td><td><span id="2_102">---</span></td>
<td><span id="3_102">---</span></td><td><span id="4_102">---</span></td>
<td><span id="5_102">---</span></td><td><span id="6_102">---</span></td>
<td><span id="7_102">---</span></td></tr>
</table>
<script type="text/javascript">
var elem = document.getElementById('2_101');
if (elem) {
elem.innerHTML = 'PGT00001';
}
var elem = document.getElementById('2_102');
if (elem) {
elem.innerHTML = 'PGT00001';
}
</script>"""

COMPROVANTE_POS = _comprovante(
    "Comprovante de Solicitação de Matrícula N° 98765",
    """
<table class="listagem" style="width: 100%">
<caption>Turmas selecionadas</caption>
<thead><tr><th> Componente Curricular </th><th> Turma </th><th> Local </th>
<th style="text-align: center;"> Situação </th></tr></thead>
<tbody>
<tr class="linhaPar"><td>PGT00001 - Seminário de Pós Fictício - 45h</td><td>Turma 01</td>
<td>Sala 9</td><td>SUBMETIDA</td></tr>
</tbody>
</table>""",
    _GRADE,
)


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(paginas: dict[str, str | httpx.Response] | None = None):
    base: dict[str, str | httpx.Response] = {
        "especifica": _portal(_alerta(OPS_ESPECIFICA)),
        "ferias": _portal(_alerta(OPS_FERIAS)),
        "pos_graduacao": _portal(_alerta(SEM_POS, ops=False)),
    }
    base.update(paginas or {})
    proibidos = {f"form:{j}" for j in MENU.values()} - {f"form:{j}" for j in PERMITIDOS.values()}

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(PORTAL)
        if req.method == "POST" and path == PORTAL_PATH:
            assert not proibidos & set(dados), "item que não é comprovante foi clicado!"
            for tipo, jid in PERMITIDOS.items():
                if f"form:{jid}" in dados:
                    pag = base[tipo]
                    return pag if isinstance(pag, httpx.Response) else _html(pag)
        return None

    return [rota]


def _clicados(fake: FakeSigaa) -> list[str]:
    ids = {f"form:{j}": t for t, j in PERMITIDOS.items()}
    return [ids[k] for _, d in fake.posts for k in d if k in ids]


# --------------------------------------------------------------------------- unitários


def test_parse_sem_solicitacoes_le_mensagem_do_portal():
    c = C.parse_comprovante_solicitacoes(_portal(_alerta(OPS_ESPECIFICA)), "especifica")
    assert c.solicitacoes == [] and c.mensagens == [f"Ops! {OPS_ESPECIFICA}"]
    assert c.titulo is None and c.numero is None
    p = C.parse_comprovante_solicitacoes(_portal(_alerta(SEM_POS, ops=False)), "pos_graduacao")
    assert p.mensagens == [SEM_POS]


def test_parse_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        C.parse_comprovante_solicitacoes("<html><body><p>Nova</p></body></html>", "ferias")
    with pytest.raises(SigaaError, match="layout"):
        C.parse_comprovante_solicitacoes(PORTAL, "ferias")  # portal sem mensagem


def test_parse_comprovante_ferias_generico_sem_dados_pessoais():
    c = C.parse_comprovante_solicitacoes(COMPROVANTE_FERIAS, "ferias")
    assert c.titulo == "Comprovante de Solicitação de Turma de Férias N° 4321"
    assert (c.numero, c.periodo, c.emitido_em) == ("4321", "2099.2", "02/12/2099 09:30")
    assert c.discente == {
        "curso": "CURSO FICTÍCIO - BACHARELADO",
        "status": "ATIVO",
        "tipo": "REGULAR",
    }
    assert c.autenticacao.codigo_verificacao == "f1c71c10a0"
    s0, s1 = c.solicitacoes
    assert (s0.codigo, s0.componente, s0.carga_horaria) == (
        "TST00010",
        "Disciplina de Férias Fictícia",
        "60h",
    )
    assert (s0.data, s0.situacao, s0.turma) == ("01/12/2099", "SOLICITADA", None)
    assert s1.situacao == "ATENDIDA"
    assert "Discente" not in s0.campos  # coluna pessoal descartada
    assert set(s0.campos) == {"Componente Curricular", "Data da Solicitação", "Situação"}
    texto = str(C.to_dict(c))
    assert "ALUNA" not in texto and "20990000001" not in texto


def test_parse_comprovante_pos_com_horarios():
    c = C.parse_comprovante_solicitacoes(COMPROVANTE_POS, "pos_graduacao")
    assert c.numero == "98765"
    (s,) = c.solicitacoes
    assert (s.codigo, s.turma, s.situacao) == ("PGT00001", "01", "SUBMETIDA")
    assert s.horarios == ["Seg 08:00-09:40"]
    assert s.campos["Local"] == "Sala 9"


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("especifica", "especifica"),
        ("Turma Específica", "especifica"),
        ("férias", "ferias"),
        ("turma_de_ferias", "ferias"),
        ("pós-graduação", "pos_graduacao"),
        ("POS", "pos_graduacao"),
        ("regular", None),
        (None, None),
    ],
)
def test_normalizar_tipo(entrada, esperado):
    assert C.normalizar_tipo(entrada) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "Solicitar Turma Específica",
        "Solicitar Matrícula",
        "Realizar Matrícula em Turma de Férias",
        "Visualizar Solicitações Enviadas",
        "Emitir Comprovante e Cancelar",
    ],
)
def test_conferir_link_recusa_o_que_nao_e_comprovante(texto):
    with pytest.raises(SigaaError, match="recusado"):
        C.conferir_link(texto)


def test_conferir_link_aceita_comprovantes():
    for t in C.TIPOS.values():
        C.conferir_link(t.link)


# --------------------------------------------------------------------------- integração


async def test_html_comprovante_escolhe_o_link_da_secao():
    fake = FakeSigaa(rotas=_rotas({"ferias": COMPROVANTE_FERIAS}))
    c = make_client(fake)
    html = await C.html_comprovante(c, "ferias")
    assert "Turma de Férias N° 4321" in html
    assert _clicados(fake) == ["ferias"]  # mesmo texto da seção de turma específica
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch):
    def _usar(paginas=None):
        fake = FakeSigaa(rotas=_rotas(paginas))
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache("comprovantes_solicitacoes:")
        return fake

    yield _usar
    app.invalidar_cache("comprovantes_solicitacoes:")


async def test_ferramentas_sem_solicitacoes(cliente_falso):
    fake = cliente_falso()
    e = await C.comprovante_solicitacoes_turmas()
    assert e["tipo"] == "especifica" and e["solicitacoes"] == [] and e["total"] == 0
    assert e["mensagens"] == [f"Ops! {OPS_ESPECIFICA}"] and "observacao" in e
    f = await C.comprovante_solicitacoes_turmas("férias")
    assert f["tipo"] == "ferias" and f["mensagens"] == [f"Ops! {OPS_FERIAS}"]
    p = await C.comprovante_solicitacao_pos_graduacao()
    assert p["tipo"] == "pos_graduacao" and p["mensagens"] == [SEM_POS]
    assert _clicados(fake) == ["especifica", "ferias", "pos_graduacao"]
    await C.comprovante_solicitacoes_turmas("especifica")  # cache
    assert len(_clicados(fake)) == 3


async def test_ferramentas_com_dados(cliente_falso):
    cliente_falso({"ferias": COMPROVANTE_FERIAS, "pos_graduacao": COMPROVANTE_POS})
    f = await C.comprovante_solicitacoes_turmas("ferias")
    assert f["total"] == 2 and f["numero"] == "4321"
    assert f["solicitacoes"][0]["componente"] == "Disciplina de Férias Fictícia"
    assert f["autenticacao"]["numero_documento"] == "888"
    p = await C.comprovante_solicitacao_pos_graduacao()
    assert p["solicitacoes"][0]["horarios"] == ["Seg 08:00-09:40"]


async def test_tipo_invalido(cliente_falso):
    fake = cliente_falso()
    r = await C.comprovante_solicitacoes_turmas("pos_graduacao")
    assert "erro" in r and "especifica, ferias" in r["erro"]
    assert "erro" in await C.comprovante_solicitacoes_turmas("regular")
    assert fake.posts == []


async def test_baixar_comprovante_html(cliente_falso, tmp_path: Path, monkeypatch):
    cliente_falso({"ferias": COMPROVANTE_FERIAS})
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    r = await C.baixar_comprovante_solicitacoes("ferias")
    caminho = Path(r["caminho"])
    assert caminho.parent == tmp_path / "solicitacoes"
    assert caminho.name == "comprovante_solicitacoes_ferias_2099.2.html"
    assert (r["mime"], r["numero"], r["periodo"]) == ("text/html", "4321", "2099.2")
    assert r["autenticacao"]["codigo_verificacao"] == "f1c71c10a0"
    salvo = caminho.read_text(encoding="utf-8")
    assert '<base href="https://sigaa.unir.br/">' in salvo and "Turma de Férias" in salvo
    assert r["tamanho"] == caminho.stat().st_size
    r2 = await C.baixar_comprovante_solicitacoes("ferias", pasta=str(tmp_path / "solicitacoes"))
    assert Path(r2["caminho"]).name == "comprovante_solicitacoes_ferias_2099.2 (1).html"


async def test_baixar_comprovante_pdf(cliente_falso, tmp_path: Path):
    pdf = httpx.Response(
        200,
        content=PDF,
        headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="comprovante.pdf"',
        },
    )
    cliente_falso({"pos_graduacao": pdf})
    r = await C.baixar_comprovante_solicitacoes("pós-graduação", pasta=str(tmp_path))
    caminho = Path(r["caminho"])
    assert r["mime"] == "application/pdf" and caminho.suffix == ".pdf"
    assert caminho.name.startswith("comprovante_solicitacoes_pos_graduacao_")
    assert caminho.read_bytes() == PDF and r["tamanho"] == len(PDF)


async def test_baixar_comprovante_sem_dados_e_tipo_invalido(cliente_falso, tmp_path: Path):
    cliente_falso()
    r = await C.baixar_comprovante_solicitacoes("especifica", pasta=str(tmp_path))
    assert "erro" in r and OPS_ESPECIFICA in r["erro"]
    r = await C.baixar_comprovante_solicitacoes("regular", pasta=str(tmp_path))
    assert "erro" in r and "inválido" in r["erro"]
    assert list(tmp_path.iterdir()) == []
