"""Ações Associadas: parsers (HTML sintético) e fluxos no FakeSigaa.

Estrutura copiada das páginas reais (docs/features/acoes_associadas.md); a conta usada no
mapeamento não tinha planos nem certificados, então as linhas com dados seguem a estrutura
das tabelas vazias reais (cabeçalhos, legenda de ícones ``comprovante``/``certificate``).
Todo o conteúdo é fictício.
"""

from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import acoes_associadas as aa

from ..fake_sigaa import FakeSigaa, make_client
from .test_pesquisa_ic import PDF, PORTAL_PATH, interna, jsf_link, portal

LISTA_PATH = "/sigaa/projetos/ProjetoBase/lista.jsf"
CERT_PATH = "/sigaa/projetos/DeclaracaoCertificado/certificados_declaracoes_discente.jsf"

FORM_BUSCA = f"""
<form id="form" name="form" method="post" action="{LISTA_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form"/>
<table class="formulario" width="90%"><caption>Busca por Ações Acadêmicas Integradas</caption><tbody>
<tr><td><input type="checkbox" name="form:selectBuscaTitulo" id="form:selectBuscaTitulo"/></td>
<td><input type="text" name="form:buscaTitulo" id="form:buscaTitulo"/></td></tr>
<tr><td><input type="checkbox" name="form:selectBuscaAno" id="form:selectBuscaAno" checked="checked"/></td>
<td><input type="text" name="form:buscaAno" id="form:buscaAno" value="2026"/></td></tr>
<tr><td><input type="checkbox" name="form:selectBuscaSituacao"/></td>
<td><select name="form:buscaSituacao"><option value="0">-- SELECIONE --</option></select></td></tr>
<tr><td><input type="checkbox" name="form:j_id_jsp_9_575"/></td></tr>
</tbody><tfoot><tr><td>
<input type="submit" name="form:btBuscar" id="form:btBuscar" value="Buscar"/>
<input type="submit" name="form:btCancelar" id="form:btCancelar" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/></form>"""

CONSULTA = interna("Consultar Ações Acadêmicas Integradas", FORM_BUSCA)


def _acao(i: int, num: str, titulo: str, unidade: str, situacao: str) -> str:
    links = "".join(
        f"<td>{jsf_link('form_lista', f'form_lista:j_id_jsp_9_588:{i}:{k}', img, f",'id':'{i}'")}</td>"
        for k, img in (
            ("link_projetoBase_view", '<img alt="Visualizar Ação" src="/sigaa/img/view.gif"/>'),
            (
                "impressao",
                '<img alt="Versão para impressão" src="/sigaa/img/extensao/printer.png"/>',
            ),
        )
    )
    return (
        f'<tr></tr><tr class="linhaPar"><td align="center" class="em_andamento"> {num} </td>'
        f'<td class="em_andamento"> {titulo} </td><td class="em_andamento">{unidade}</td>'
        f'<td class="em_andamento">{situacao}</td>{links}</tr>'
    )


RESULTADO = interna(
    "Consultar Ações Acadêmicas Integradas",
    FORM_BUSCA
    + f"""
<form id="form_lista" name="form_lista" method="post" action="{LISTA_PATH}">
<input type="hidden" name="form_lista" value="form_lista"/>
<table class="listagem tablesorter" id="listagem"><caption>Ações acadêmicas localizadas (2)</caption>
<thead><tr><th width="6%">Nº Inst.</th><th>Título</th><th>Unidade</th><th>Situação</th>
<th></th><th></th></tr></thead><tbody>
{_acao(0, "0001/2026", "Ação Fictícia de Extensão e Pesquisa", "UNIDADE1", "EM EXECUÇÃO")}
{_acao(1, "0002/2025", "Outra Ação Fictícia", "UNIDADE2", "CADASTRO EM ANDAMENTO")}
</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id6"/></form>""",
)

SEM_RESULTADO_OPS = "Não foram encontrados resultados para a busca com estes parâmetros."

PLANOS_VAZIO = interna(
    "Meus Planos de Trabalho",
    """
<form id="form" name="form" method="post" action="/sigaa/projetos/PlanoTrabalho/planos_discente.jsf">
<input type="hidden" name="form" value="form"/>
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Ação
<img src="/sigaa/img/extensao/businessman_view.png"/>: Visualizar Discente
<img src="/sigaa/img/report.png"/>: Visualizar Plano</div>
<table class="listagem"><caption class="listagem">Lista de participações como discente das Ações
Ações Associadas (Planos de Trabalho)</caption>
<thead><tr><th width="50%">Ação</th><th>Vínculo</th><th>Início</th><th>Fim</th><th>Situação</th>
<th></th><th></th><th></th></tr></thead>
<tbody><tr><td align="center" colspan="7"><font color="red">Usuário atual não participa ou
participou como discente de Ações Associadas.</font></td></tr></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7"/></form>""",
)

PLANOS = PLANOS_VAZIO.replace(
    """<tbody><tr><td align="center" colspan="7"><font color="red">Usuário atual não participa ou
participou como discente de Ações Associadas.</font></td></tr></tbody>""",
    """<tbody><tr class="linhaPar"><td>Ação Fictícia de Extensão e Pesquisa</td><td>BOLSISTA</td>
<td>01/03/2026</td><td>31/12/2026</td><td>ATIVO</td>
<td><a href="#"><img src="/sigaa/img/view.gif"/></a></td>
<td><a href="#"><img src="/sigaa/img/extensao/businessman_view.png"/></a></td>
<td><a href="#"><img src="/sigaa/img/report.png"/></a></td></tr></tbody>""",
)

CERT_VAZIO = interna(
    "Declarações e Certificados de Participação em Projetos de Ações Associadas",
    f"""
<form id="form" name="form" method="post" action="{CERT_PATH}">
<input type="hidden" name="form" value="form"/>
<center><div class="infoAltRem"><img src="/sigaa/img/extensao/businessman_view.png"/>: Visualizar
<img src="/sigaa/img/comprovante.png"/>: Emitir Declaração
<img src="/sigaa/img/certificate.png"/>: Emitir Certificado</div></center>
<table class="formulario" width="100%"><caption>Certificados e Declarações disponíveis</caption>
<table id="form:dtAvaliacoes" class="subFormulario" width="100%">
<caption>Certificados e/ou Declarações de Membro do Projeto</caption>
<thead><tr><th scope="col">Projeto</th><th scope="col">Função</th><th scope="col"></th>
<th scope="col"></th><th scope="col"></th></tr></thead><tbody>MEMBROS</tbody></table></table>
<table class="subFormulario" width="100%"><caption>Certificados e/ou Declarações dos Planos de
Trabalho</caption><thead><tr><th width="50%">Ação</th><th>Vínculo</th><th>Início</th><th>Fim</th>
<th>Situação</th><th></th><th></th><th></th></tr></thead>
PLANOS</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id8"/></form>""",
)


def _emitir(jid: str, img: str, idv: str) -> str:
    return f"<td>{jsf_link('form', f'form:{jid}', f'<img src="/sigaa/img/{img}"/>', f",'id':'{idv}'")}</td>"


CERT = CERT_VAZIO.replace(
    "MEMBROS",
    f"""<tr><td>Projeto Fictício Integrado</td><td>COLABORADOR</td>
<td><a href="#"><img src="/sigaa/img/extensao/businessman_view.png"/></a></td>
{_emitir("dtAvaliacoes:0:dec", "comprovante.png", "71")}
{_emitir("dtAvaliacoes:0:cert", "certificate.png", "71")}</tr>""",
).replace(
    "PLANOS",
    f"""<tbody><tr class="linhaPar"><td>Ação Fictícia de Extensão e Pesquisa</td><td>BOLSISTA</td>
<td>01/03/2025</td><td>31/12/2025</td><td>CONCLUÍDO</td>
<td><a href="#"><img src="/sigaa/img/view.gif"/></a></td>
{_emitir("planos:0:dec", "comprovante.png", "81")}
{_emitir("planos:0:cert", "certificate.png", "81")}</tr></tbody>""",
)
CERT_VAZIO = CERT_VAZIO.replace("MEMBROS", "").replace("PLANOS", "<tr><td> </td></tr>")


# --------------------------------------------------------------------------- unitários


def test_parse_busca():
    acoes, msgs = aa.parse_busca(RESULTADO)
    assert msgs == []
    assert [(a.numero, a.titulo, a.unidade, a.situacao) for a in acoes] == [
        ("0001/2026", "Ação Fictícia de Extensão e Pesquisa", "UNIDADE1", "EM EXECUÇÃO"),
        ("0002/2025", "Outra Ação Fictícia", "UNIDADE2", "CADASTRO EM ANDAMENTO"),
    ]
    sem = interna("Consultar", FORM_BUSCA).replace(
        '<div id="painel-mensagens">',
        '<div id="painel-mensagens"><div class="alert alert-danger"><div class="conteudo">'
        f"<p><b>Ops!</b></p><ul><li>{SEM_RESULTADO_OPS}</li></ul></div></div>",
    )
    assert aa.parse_busca(sem) == ([], ["Ops! " + SEM_RESULTADO_OPS])
    with pytest.raises(SigaaError, match="inesperado"):
        aa.parse_busca(interna("X", "<p>nada</p>"))


def test_submissao_busca():
    sub = aa.submissao_busca(CONSULTA, "https://x" + PORTAL_PATH, "extensão", None)
    assert sub.url == "https://x" + LISTA_PATH
    assert sub.data["form:selectBuscaTitulo"] == "on"
    assert sub.data["form:buscaTitulo"] == "extensão"
    assert "form:selectBuscaAno" not in sub.data  # marcado na página, mas não pedido
    assert sub.data["form:btBuscar"] == "Buscar" and "form:btCancelar" not in sub.data
    sub = aa.submissao_busca(CONSULTA, "https://x/", None, 2025)
    assert sub.data["form:selectBuscaAno"] == "on" and sub.data["form:buscaAno"] == "2025"
    assert "form:selectBuscaTitulo" not in sub.data
    with pytest.raises(SigaaError, match="termo"):
        aa.submissao_busca(CONSULTA, "https://x/", None, None)
    with pytest.raises(SigaaError, match="não encontrado"):
        aa.submissao_busca(portal(), "https://x/", "a", None)


def test_parse_planos():
    assert aa.parse_planos(PLANOS_VAZIO) == (
        [],
        ["Usuário atual não participa ou participou como discente de Ações Associadas."],
    )
    planos, msgs = aa.parse_planos(PLANOS)
    assert msgs == []
    x = planos[0]
    assert (x.acao, x.vinculo, x.inicio, x.fim, x.situacao) == (
        "Ação Fictícia de Extensão e Pesquisa",
        "BOLSISTA",
        "01/03/2026",
        "31/12/2026",
        "ATIVO",
    )
    assert aa.parse_planos(portal("Sem planos.")) == ([], ["Ops! Sem planos."])


def test_certificados_html():
    assert aa.certificados_html(CERT_VAZIO) == ([], [aa.SEM_DOCUMENTOS])
    docs, msgs = aa.certificados_html(CERT)
    assert msgs == []
    assert [(d.item, d.origem, d.documento) for d, _ in docs] == [
        ("membro1", "membro_projeto", "declaracao"),
        ("membro2", "membro_projeto", "certificado"),
        ("plano1", "plano_trabalho", "declaracao"),
        ("plano2", "plano_trabalho", "certificado"),
    ]
    membro, plano = docs[0][0], docs[2][0]
    assert membro.titulo == "Projeto Fictício Integrado" and membro.funcao == "COLABORADOR"
    assert plano.titulo == "Ação Fictícia de Extensão e Pesquisa"
    assert (plano.vinculo, plano.inicio, plano.fim, plano.situacao) == (
        "BOLSISTA",
        "01/03/2025",
        "31/12/2025",
        "CONCLUÍDO",
    )
    assert aa.certificados_html(portal("Ops fictício.")) == ([], ["Ops! Ops fictício."])


# --------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, **paginas: str):
        self.paginas = {
            "portal": portal(),
            "j_a1": CONSULTA,
            "j_a2": PLANOS,
            "j_a3": CERT,
            "busca": RESULTADO,
            **paginas,
        }
        self.buscas: list[dict] = []
        self.emitidos: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path = req.url.path
        if req.method == "GET":
            return httpx.Response(200, html=self.paginas["portal"]) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            for jid in ("j_a1", "j_a2", "j_a3"):
                if f"form:{jid}" in dados:
                    return httpx.Response(200, html=self.paginas[jid])
            assert "form:j_e1" not in dados and "form:j_e2" not in dados  # Extensão: não
            return None
        if path == LISTA_PATH and "form:btBuscar" in dados:
            self.buscas.append(dados)
            return httpx.Response(200, html=self.paginas["busca"])
        if path == CERT_PATH:
            self.emitidos.append(dados)
            if dados.get("id") == "81" and "form:planos:0:cert" in dados:
                return httpx.Response(200, html=portal("Certificado ainda não liberado."))
            return httpx.Response(
                200,
                content=PDF,
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": "attachment; filename=declaracao.pdf",
                },
            )
        return None


async def test_fluxos(tmp_path: Path):
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    acoes, msgs = await aa.buscar_acoes(c, "fictícia", 2026)
    assert len(acoes) == 2 and msgs == []
    assert rotas.buscas[-1]["form:buscaTitulo"] == "fictícia"
    assert rotas.buscas[-1]["form:buscaAno"] == "2026"

    planos, _ = await aa.buscar_planos(c)
    assert planos[0].vinculo == "BOLSISTA"
    lista = await aa.listar_certificados(c)
    assert [d.item for d in lista.certificados] == ["membro1", "membro2", "plano1", "plano2"]

    arq = await aa.baixar_certificado(c, "membro2", str(tmp_path))
    assert rotas.emitidos[-1]["id"] == "71" and "form:dtAvaliacoes:0:cert" in rotas.emitidos[-1]
    assert Path(arq.caminho).read_bytes() == PDF
    assert Path(arq.caminho).name.startswith("certificado_acao_associada_membro2_")
    with pytest.raises(SigaaError, match="ainda não liberado"):
        await aa.baixar_certificado(c, "plano2", str(tmp_path))
    with pytest.raises(SigaaError, match="mais de um"):
        await aa.baixar_certificado(c, "fictícia", str(tmp_path))
    await c.aclose()


async def test_consulta_que_volta_ao_portal_devolve_mensagem():
    fake = FakeSigaa(rotas=[Rotas(j_a1=portal("Consulta indisponível."))])
    c = make_client(fake)
    assert await aa.buscar_acoes(c, "x", None) == ([], ["Ops! Consulta indisponível."])
    await c.aclose()


@pytest.fixture
def cliente_falso(monkeypatch, tmp_path):
    rotas = Rotas(j_a2=PLANOS_VAZIO, j_a3=CERT_VAZIO)
    fake = FakeSigaa(rotas=[rotas])
    monkeypatch.setattr(app, "_client", make_client(fake))
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    app.invalidar_cache("acoes_associadas:")
    yield fake, rotas
    app.invalidar_cache("acoes_associadas:")


async def test_ferramentas(cliente_falso):
    fake, rotas = cliente_falso
    r = await aa.acoes_associadas()
    assert r["total"] == 2 and isinstance(r["criterios"]["ano"], int)
    assert "form:selectBuscaTitulo" not in rotas.buscas[-1]
    n = len(fake.posts)
    await aa.acoes_associadas()  # cache
    assert len(fake.posts) == n
    r = await aa.acoes_associadas(termo="  outra ")
    assert r["criterios"] == {"termo": "outra", "ano": None}

    r = await aa.planos_acoes_associadas()
    assert r["planos"] == [] and r["mensagens"]
    r = await aa.certificados_acoes_associadas()
    assert r == {"certificados": [], "mensagens": [aa.SEM_DOCUMENTOS]}
    r = await aa.baixar_certificado_acao_associada("membro1")
    assert set(r) == {"erro"} and "nenhum" in r["erro"]
