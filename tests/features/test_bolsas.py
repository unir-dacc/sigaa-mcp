"""Bolsas (consulta + download da declaração de prioritário): parsers e fluxo no FakeSigaa.

HTML sintético com a estrutura real (veja docs/features/bolsas.md): mesmas tags, classes e
ids, conteúdo fictício. "Minhas Bolsas" e "Visualizar Assinaturas" com dados não foram vistos
no SIGAA real (a conta do mapeamento não tinha): usam o padrão ``table.listagem``.
"""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import bolsas as b

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
BUSCA_PATH = "/sigaa/graduacao/agregador_bolsa/busca.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    "<li>O sistema será reiniciado às 22:00 para fins de atualização de funcionalidades."
    "<br/> Agradecemos a compreensão.</li>"
)

#: Itens do menu Bolsas (texto -> id JSF fictício), inclusive as ações nunca clicadas.
MENU = {
    "Aderir": "j_186",
    "Consultar Adesões": "j_187",
    "Declaração de Discente Prioritário": "j_188",
    "Assinar Declaração": "j_189",
    "Visualizar Assinaturas": "j_190",
    "Oportunidades de Bolsa": "j_191",
    "Acompanhar Meus Registros de Interesse": "j_192",
    "Minhas Bolsas na Instituição": "j_193",
    "Solicitação de Bolsa Auxílio": "j_194",
    "Solicitar Desbloqueio de Acesso ao RU": "j_195",
    "Acompanhar Solicitação de Bolsa Auxílio": "j_196",
    "Acompanhar Solicitação de Desbloqueio do RU": "j_197",
    "Renovar Bolsa Auxílio": "j_198",
}


def _link(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f"{texto}</a></li>"
    )


def _portal(msg: str | None = None, vs: str = "j_id1") -> str:
    """Portal beta; ``msg`` vai na lista SEM classe do alerta (como no SIGAA real)."""
    itens = (f"<li>{msg}</li>" if msg else "") + AVISO_GLOBAL
    links = "".join(_link(j, t) for t, j in MENU.items())
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens"><div class="alert alert-warning alert-dismissible" role="alert">
<button class="close" type="button"><span>×</span><span class="sr-only">Fechar</span></button>
<div class="conteudo"><ul>{itens}</ul></div></div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form">
<ul class="sm sm-blue" id="main-menu"><li><a href="#">Bolsas</a><ul>{links}</ul></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="{vs}">
</form></body></html>"""


def _interna(titulo: str, corpo: str, acao: str = "/sigaa/sae/pagina.jsf") -> str:
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens"><div class="alert alert-warning"><div class="conteudo"><ul>
{AVISO_GLOBAL}</ul></div></div></div>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
<form id="j_id_jsp_9_1" name="j_id_jsp_9_1" method="post" action="{acao}">
<input type="hidden" name="j_id_jsp_9_1" value="j_id_jsp_9_1">
{corpo}
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3">
</form></body></html>"""


def _ver(jid: str) -> str:
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs(document.'
        f"getElementById('j_id_jsp_9_1'),{{'j_id_jsp_9_1:{jid}':'j_id_jsp_9_1:{jid}',"
        f"'id':'1001'}},'');}}return false\" title=\"Detalhes do Cadastro Único\">"
        '<img src="/sigaa/img/view.gif"/></a>'
    )


# Cabeçalho real: 3 títulos + colspan=2, mas 7 células por linha (uma sem título).
ADESOES = _interna(
    "Cadastro Único",
    f"""
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Detalhes do Cadastro Único</div>
<table class="listagem" style="width:100%"><caption class="listagem">Minhas Adesões (2)</caption>
<thead><tr><th scope="row">Ano-Período</th><th scope="row">Data da adesão</th>
<th scope="row">Situação</th><th colspan="2" scope="row"></th></tr></thead>
<tbody>
<tr class="linhaPar"><td>2030.2</td><td> SIM </td><td>01/09/2030</td><td>VALIDADO</td>
<td>Parecer FAVORÁVEL fictício. Este parecer é válido até: 01/10/2032 </td>
<td>{_ver("j_8")}</td><td><span title=""><img src="/sigaa/img/seta_cinza.gif"/></span></td></tr>
<tr class="linhaImpar"><td>2029.1</td><td> SIM </td><td>02/03/2029</td><td>INDEFERIDO </td>
<td>Inscrição INDEFERIDA fora do prazo (texto fictício). </td>
<td>{_ver("j_8j_id_1")}</td><td></td></tr>
</tbody></table>""",
    "/sigaa/sae/cadastro_unico/adesao/adesoes_discente.jsf",
)

REGISTROS = _interna(
    "Minhas inscrições",
    """
<table class="listagem" width="90%"><caption class="listagem"> Lista de Inscrições</caption>
<thead><tr><th>Descrição</th><th>Tipo da Bolsa</th><th>Status</th><th></th><th></th></tr>
</thead><tbody>
<tr class="linhaPar"><td>Projeto fictício de pesquisa</td><td>PESQUISA</td>
<td> FINALIZADO (<font color="green">VOCÊ FOI SELECIONADO)</font> </td>
<td><a href="#" title="Enviar mensagem para o responsável"><img src="x.png"/></a></td>
<td><a href="/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=view&amp;obj.id=1">
<img alt="Visualizar Detalhes" src="/sigaa/img/view.gif"/></a></td></tr>
<tr class="linhaImpar"><td>Outro projeto fictício</td><td>EXTENSÃO</td><td>EM ANDAMENTO</td>
<td></td><td></td></tr>
</tbody></table>""",
)

BOLSA_AUXILIO = _interna(
    "Acompanhar Bolsa Auxílio",
    """
<table class="listagem"><caption class="listagem">PERÍODOS DE DIVULGAÇÃO DO RESULTADO</caption>
<thead><tr><td><b>Tipo da Bolsa</b></td><td><b>Resultados</b></td><td><b>Município</b></td>
<td><b>Discentes permitidos</b></td></tr></thead>
<tr class="linhaPar"><td>AUXILIO FICTICIO</td><td>16/09/2030 </td><td>CIDADE EXEMPLO</td>
<td> Discentes novatos / Discentes veteranos </td></tr>
</table>
<table class="formulario" style="width:75%"><caption> Solicitações Encontradas </caption>
<thead><tr><th>Ano/Período da Solicitação</th><th>Tipo da Bolsa Auxílio</th>
<th>Data da solicitação</th><th>Situação da Bolsa Auxílio</th><th colspan="3"></th></tr></thead>
<tbody><tr><td align="center" colspan="4"> Não foi encontrada nenhuma bolsa / solicitação. </td>
</tr></tbody></table>""",
    "/sigaa/sae/BolsaAuxilio/acompanhamento.jsf",
)


def _desbloqueio(linhas: str) -> str:
    return _interna(
        "Solicitações de desbloqueio de Acesso ao RU",
        f"""
<table class="listagem"><caption> Solicitações de Desbloqueio do RU </caption>
<thead><tr><th>Ano-Período</th><th>Nome do Discente</th>
<th>Data de Cadastro da solicitação</th><th>Status da Solicitação</th>
<th>Período de Desbloqueio Solicitado</th><td colspan="4"></td></tr></thead>
{linhas}</table>""",
        "/sigaa/sae/desbloqueioAcessoRU/acompanhar_solicitacao.jsf",
    )


DESBLOQUEIO_VAZIO = _desbloqueio(
    '<tr><td colspan="5" style="color: red;"> Não foi encontrado nenhuma solicitação para o '
    "calendário atual. </td></tr>"
)
DESBLOQUEIO = _desbloqueio(
    '<tr class="linhaPar"><td>2030.2</td><td>FULANO DE TAL</td><td>01/08/2030</td>'
    "<td>DEFERIDA</td><td>01/08/2030 a 31/12/2030</td><td></td></tr>"
)

OPCOES_TIPO = "".join(
    f'<option value="{v}">{t}</option>'
    for v, t in [
        ("-1", "-- SELECIONE --"),
        ("1", "MONITORIA"),
        ("2", "EXTENSÃO"),
        ("3", "PESQUISA"),
        ("4", "APOIO TÉCNICO"),
        ("5", "AÇÕES INTEGRADAS"),
        ("6", "TUTORIA"),
    ]
)


def _busca(resultado: str = "", msg: str | None = None, vs: str = "j_id6") -> str:
    itens = (f"<li>{msg}</li>" if msg else "") + AVISO_GLOBAL
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens"><div class="alert alert-warning"><div class="conteudo"><ul>{itens}
</ul></div></div></div>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Vagas de Bolsas</h2>
<form id="busca" name="busca" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="busca" value="busca">
<table class="formulario"><caption>Buscar Oportunidades</caption><tbody>
<tr><td></td><th class="obrigatorio">Tipo de bolsa:</th><td>
<select id="busca:tipo" name="busca:tipo" size="1">{OPCOES_TIPO}</select></td></tr>
<tr id="linhaAnoAtividade" style="display: none;"><td></td><th>Ano:</th><td>
<input id="busca:buscaAnoAtividade" name="busca:buscaAnoAtividade" type="text" value="2030"/>
</td></tr>
<tr id="linhaVoltadaCurso"><td><input id="busca:voltadaCursoCheck"
 name="busca:voltadaCursoCheck" type="checkbox"/></td><td colspan="2">Trazer somentes vagas
 correlatas ao perfil do meu curso</td></tr>
</tbody><tfoot><tr><td colspan="3">
<input id="busca:btaoBuscar" name="busca:btaoBuscar" type="submit" value="Buscar"/>
<input id="busca:btaoCancel" name="busca:btaoCancel" type="submit" value="Cancelar"/>
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="{vs}">
</form>
{resultado}
</body></html>"""


def _acoes_oportunidade() -> str:
    return (
        '<td nowrap="nowrap"><a href="#" title="Detalhes do projeto"><img src="v.gif"/></a>'
        '<a href="#" title="Cadastrar Interesse"><img src="a.png"/></a></td>'
    )


PESQUISA = _busca(
    f"""
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Ver detalhes do projeto</div>
<form id="listagemResultado" name="listagemResultado" method="post" action="{BUSCA_PATH}">
<table class="listagem"><caption>Oportunidades encontradas(3)</caption>
<thead><tr><th> Descrição da Bolsa </th><th> Unidade </th><th> </th></tr></thead><tbody>
<tr><td class="responsavelBolsa" colspan="6"> DOCENTE FICTÍCIO UM: <small> 2 vaga(s)
 remunerada(s) </small></td></tr>
<tr class="linhaPar"><td> Projeto de IA fictício </td>
<td><span title="DEPARTAMENTO DE EXEMPLO">DEX</span></td>{_acoes_oportunidade()}</tr>
<tr class="linhaImpar"><td> Projeto de redes fictício </td>
<td><span title="DEPARTAMENTO DE EXEMPLO">DEX</span></td>{_acoes_oportunidade()}</tr>
<tr><td class="responsavelBolsa" colspan="6"> DOCENTE FICTÍCIO DOIS: <small> 0 vaga(s)
 remunerada(s) </small></td></tr>
<tr class="linhaPar"><td> Estudo de química fictício </td>
<td><span title="NÚCLEO DE OUTRO LUGAR">NOL</span></td>{_acoes_oportunidade()}</tr>
</tbody></table></form>""",
    vs="j_id8",
)

EXTENSAO = _busca(
    f"""
<table class="listagem"><caption>Oportunidades encontradas(2)</caption>
<thead><tr><th>Descrição da Bolsa</th><th>Vagas Remuneradas</th><th>Responsável</th>
<th>Unidade</th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>MUSEU FICTÍCIO</td><td>0</td><td>COORDENADORA EXEMPLO</td>
<td><span title="COORDENAÇÃO EXEMPLO">CEX</span></td>{_acoes_oportunidade()}</tr>
<tr class="linhaImpar"><td>OFICINA DE EXTENSÃO FICTÍCIA</td><td>3</td><td>OUTRO RESPONSÁVEL</td>
<td>CEX</td>{_acoes_oportunidade()}</tr>
</tbody></table>""",
    vs="j_id9",
)

PDF = b"%PDF-1.4\n% declaracao ficticia\n%%EOF"


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def _rotas(paginas: dict[str, object], buscas: dict[str, str] | None = None):
    """``paginas``: texto do menu -> HTML (ou ``httpx.Response``); ``buscas``: valor de
    ``busca:tipo`` -> HTML do resultado (padrão: "Nenhum registro localizado.")."""
    buscas = buscas or {}

    def rota(req: httpx.Request, dados: dict):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            return _html(_portal())
        if req.method == "POST" and req.url.path == PORTAL_PATH:
            for texto, pagina in paginas.items():
                if f"form:{MENU[texto]}" in dados:
                    return pagina if isinstance(pagina, httpx.Response) else _html(pagina)
        if req.method == "POST" and req.url.path == BUSCA_PATH:
            html = buscas.get(dados.get("busca:tipo", ""))
            return _html(html or _busca(msg="Nenhum registro localizado.", vs="j_id7"))
        return None

    return [rota]


# --------------------------------------------------------------------------- unitários


def test_mensagens_le_lista_sem_classe_e_ignora_aviso_global():
    html = _portal("Não foram encontradas bolsas remuneradas pela instituição para este vínculo.")
    assert b.mensagens(html) == [
        "Não foram encontradas bolsas remuneradas pela instituição para este vínculo."
    ]
    assert b.eh_portal(html)
    assert not b.eh_portal(ADESOES)


def test_parse_adesoes_le_pelo_conteudo():
    adesoes, msgs = b.parse_adesoes(ADESOES)
    assert msgs == []
    assert [(a.ano_periodo, a.data_adesao, a.situacao) for a in adesoes] == [
        ("2030.2", "01/09/2030", "VALIDADO"),
        ("2029.1", "02/03/2029", "INDEFERIDO"),
    ]
    assert adesoes[0].valido_ate == "01/10/2032"
    assert adesoes[0].outros == ["SIM"]
    assert adesoes[1].parecer.startswith("Inscrição INDEFERIDA")
    assert adesoes[1].valido_ate is None


def test_parse_adesoes_portal_e_layout_desconhecido():
    assert b.parse_adesoes(_portal("Ops! Você não aderiu ao Cadastro Único.")) == (
        [],
        ["Ops! Você não aderiu ao Cadastro Único."],
    )
    with pytest.raises(SigaaError, match="layout"):
        b.parse_adesoes(_interna("Cadastro Único", "<p>nada</p>"))


def test_parse_consulta_portal_interna_e_layout_desconhecido():
    c = b.parse_consulta(_portal("Caro discente, você não preencheu nenhuma declaração."), "x")
    assert c.voltou_ao_portal and c.tabelas == []
    assert c.mensagens == ["Caro discente, você não preencheu nenhuma declaração."]
    with pytest.raises(SigaaError, match="layout"):
        b.parse_consulta(_interna("Algo", "<p>texto solto</p>"), "Algo")


def test_parse_bolsa_auxilio():
    c = b.parse_consulta(BOLSA_AUXILIO, b.BOLSA_AUXILIO)
    assert [t.titulo for t in c.tabelas] == [
        "PERÍODOS DE DIVULGAÇÃO DO RESULTADO",
        "Solicitações Encontradas",
    ]
    assert c.tabelas[0].linhas == [
        {
            "Tipo da Bolsa": "AUXILIO FICTICIO",
            "Resultados": "16/09/2030",
            "Município": "CIDADE EXEMPLO",
            "Discentes permitidos": "Discentes novatos / Discentes veteranos",
        }
    ]
    assert c.tabelas[1].linhas == []
    assert c.mensagens == ["Não foi encontrada nenhuma bolsa / solicitação."]


def test_parse_desbloqueio_sem_nome_do_discente():
    vazio = b.parse_consulta(DESBLOQUEIO_VAZIO, "ru")
    assert vazio.mensagens == ["Não foi encontrado nenhuma solicitação para o calendário atual."]
    c = b.parse_consulta(DESBLOQUEIO, "ru")
    assert c.tabelas[0].linhas == [
        {
            "Ano-Período": "2030.2",
            "Data de Cadastro da solicitação": "01/08/2030",
            "Status da Solicitação": "DEFERIDA",
            "Período de Desbloqueio Solicitado": "01/08/2030 a 31/12/2030",
        }
    ]


def test_parse_registros_interesse():
    regs, msgs = b.parse_registros_interesse(REGISTROS)
    assert msgs == []
    assert [(r.descricao, r.tipo_bolsa, r.status) for r in regs] == [
        ("Projeto fictício de pesquisa", "PESQUISA", "FINALIZADO (VOCÊ FOI SELECIONADO)"),
        ("Outro projeto fictício", "EXTENSÃO", "EM ANDAMENTO"),
    ]


def test_parse_oportunidades_agrupadas_por_responsavel():
    r = b.parse_oportunidades(PESQUISA, "pesquisa")
    assert r.total_encontrado == 3 and r.mensagens == []
    assert [(o.titulo, o.responsavel, o.vagas_remuneradas, o.unidade) for o in r.oportunidades] == [
        ("Projeto de IA fictício", "DOCENTE FICTÍCIO UM", 2, "DEX"),
        ("Projeto de redes fictício", "DOCENTE FICTÍCIO UM", 2, "DEX"),
        ("Estudo de química fictício", "DOCENTE FICTÍCIO DOIS", 0, "NOL"),
    ]
    assert r.oportunidades[0].unidade_nome == "DEPARTAMENTO DE EXEMPLO"
    assert r.oportunidades[0].periodo is None


def test_parse_oportunidades_em_colunas_e_vazias():
    r = b.parse_oportunidades(EXTENSAO, "extensao")
    assert [(o.titulo, o.responsavel, o.vagas_remuneradas) for o in r.oportunidades] == [
        ("MUSEU FICTÍCIO", "COORDENADORA EXEMPLO", 0),
        ("OFICINA DE EXTENSÃO FICTÍCIA", "OUTRO RESPONSÁVEL", 3),
    ]
    assert r.oportunidades[1].unidade_nome is None
    vazio = b.parse_oportunidades(_busca(msg="Nenhum registro localizado."), "monitoria")
    assert vazio.oportunidades == [] and vazio.mensagens == ["Nenhum registro localizado."]
    # Apoio Técnico real: só o formulário de novo, sem mensagem
    assert b.parse_oportunidades(_busca(), "apoio_tecnico").oportunidades == []
    with pytest.raises(SigaaError, match="formato desconhecido"):
        b.parse_oportunidades(_interna("Outra", "<p>x</p>"), "tutoria")


def test_tipos_validos():
    assert b._tipos_validos(None) == list(b.TIPOS_OPORTUNIDADE)
    assert b._tipos_validos("Apoio Técnico") == ["apoio_tecnico"]
    assert b._tipos_validos("extensão") == ["extensao"]
    assert b._tipos_validos("acoes_integradas") == ["acoes_integradas"]
    with pytest.raises(SigaaError, match="desconhecido"):
        b._tipos_validos("estágio")


def test_montar_busca():
    pagina = httpx.Response(
        200, text=_busca(), request=httpx.Request("POST", "https://s" + BUSCA_PATH)
    )
    sub = b.montar_busca(pagina, "extensao", None, False)
    assert sub.url == "https://s" + BUSCA_PATH
    assert sub.data["busca:tipo"] == "2"
    assert sub.data["busca:buscaAnoAtividade"] == "2030"
    assert sub.data["busca:btaoBuscar"] == "Buscar"
    assert "busca:btaoCancel" not in sub.data and "busca:voltadaCursoCheck" not in sub.data
    sub = b.montar_busca(pagina, "apoio_tecnico", 2029, True)
    assert sub.data["busca:tipo"] == "4"
    assert sub.data["busca:buscaAnoAtividade"] == "2029"
    assert sub.data["busca:voltadaCursoCheck"] == "on"


def test_acoes_nunca_sao_itens_de_consulta():
    consultas = [
        b.CONSULTAR_ADESOES,
        b.DECLARACAO_PRIORITARIO,
        b.VISUALIZAR_ASSINATURAS,
        b.OPORTUNIDADES,
        b.REGISTROS_INTERESSE,
        b.MINHAS_BOLSAS,
        b.BOLSA_AUXILIO,
        b.DESBLOQUEIO_RU,
    ]
    assert not any(b._ACOES.search(t) for t in consultas)
    acoes = [t for t in MENU if t not in consultas]
    assert acoes and all(b._ACOES.search(t) for t in acoes)


# --------------------------------------------------------------------------- integração


async def test_html_item_recusa_acao_sem_postar():
    fake = FakeSigaa(rotas=_rotas({}))
    c = make_client(fake)
    with pytest.raises(SigaaError, match="recusado"):
        await b.html_item(c, "Aderir")
    assert [p for p, _ in fake.posts if p == PORTAL_PATH] == []
    await c.aclose()


async def test_html_item_link_ausente():
    fake = FakeSigaa(rotas=_rotas({}))
    fake.rotas.insert(
        0,
        lambda req, d: (
            _html(f"<html>{LOGOFF}</html>")
            if req.method == "GET" and req.url.path == PORTAL_PATH
            else None
        ),
    )
    c = make_client(fake)
    with pytest.raises(SigaaError, match="não encontrado"):
        await b.html_item(c, b.MINHAS_BOLSAS)
    await c.aclose()


async def test_buscar_oportunidades_reaproveita_formulario_do_resultado():
    fake = FakeSigaa(rotas=_rotas({b.OPORTUNIDADES: _busca()}, {"3": PESQUISA, "2": EXTENSAO}))
    c = make_client(fake)
    res = await b.buscar_oportunidades(c, ["pesquisa", "extensao", "tutoria"], 2030, True)
    await c.aclose()
    assert [(r.tipo, len(r.oportunidades)) for r in res] == [
        ("pesquisa", 3),
        ("extensao", 2),
        ("tutoria", 0),
    ]
    assert res[2].mensagens == ["Nenhum registro localizado."]
    buscas = [d for p, d in fake.posts if p == BUSCA_PATH]
    assert [d["busca:tipo"] for d in buscas] == ["3", "2", "6"]
    # cada busca usa o ViewState da página anterior (formulário de novo no resultado)
    assert [d["javax.faces.ViewState"] for d in buscas] == ["j_id6", "j_id8", "j_id9"]
    assert all(d["busca:voltadaCursoCheck"] == "on" for d in buscas)
    assert all(d["busca:buscaAnoAtividade"] == "2030" for d in buscas)


@pytest.fixture
def cliente_falso(monkeypatch):
    paginas = {
        b.CONSULTAR_ADESOES: ADESOES,
        b.MINHAS_BOLSAS: _portal(
            "Não foram encontradas bolsas remuneradas pela instituição para este vínculo."
        ),
        b.VISUALIZAR_ASSINATURAS: _portal(
            "Caro discente, você não preencheu nenhuma declaração de não acúmulo de bolsas ainda."
        ),
        b.OPORTUNIDADES: _busca(),
        b.REGISTROS_INTERESSE: REGISTROS,
        b.BOLSA_AUXILIO: BOLSA_AUXILIO,
        b.DESBLOQUEIO_RU: DESBLOQUEIO,
        b.DECLARACAO_PRIORITARIO: httpx.Response(
            200,
            content=PDF,
            # o SIGAA real repete "content-type:" e põe o attachment dentro do valor
            headers={
                "content-type": "content-type: application/pdf; attachment; "
                "filename=declaracao_prioritario_000.pdf"
            },
        ),
    }
    fake = FakeSigaa(rotas=_rotas(paginas, {"3": PESQUISA, "2": EXTENSAO}))
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("bolsas:")
    yield fake
    app.invalidar_cache("bolsas:")


async def test_ferramenta_cadastro_unico_com_cache(cliente_falso):
    r = await b.cadastro_unico()
    assert [a["situacao"] for a in r["adesoes"]] == ["VALIDADO", "INDEFERIDO"]
    assert "observacao" not in r
    n = len(cliente_falso.posts)
    await b.cadastro_unico()
    assert len(cliente_falso.posts) == n
    # o link "Detalhes" (questionário socioeconômico) nunca é seguido
    assert not any("j_id_jsp_9_1:j_8" in d for _, d in cliente_falso.posts)


async def test_ferramentas_que_voltam_ao_portal(cliente_falso):
    r = await b.minhas_bolsas()
    assert r["bolsas"] == []
    assert r["mensagens"] == [
        "Não foram encontradas bolsas remuneradas pela instituição para este vínculo."
    ]
    assert "observacao" in r
    r = await b.declaracao_bolsista()
    assert r["assinaturas"] == [] and "não acúmulo" in r["mensagens"][0]


async def test_ferramentas_de_acompanhamento(cliente_falso):
    r = await b.acompanhar_bolsa_auxilio()
    assert r["periodos_resultado"][0]["Tipo da Bolsa"] == "AUXILIO FICTICIO"
    assert r["solicitacoes"] == []
    assert r["mensagens"] == ["Não foi encontrada nenhuma bolsa / solicitação."]
    r = await b.acompanhar_desbloqueio_ru()
    assert r["solicitacoes"][0]["Status da Solicitação"] == "DEFERIDA"
    assert "FULANO" not in str(r)
    r = await b.registros_interesse()
    assert r["registros"][0]["status"] == "FINALIZADO (VOCÊ FOI SELECIONADO)"


async def test_ferramenta_oportunidades_filtros_e_limite(cliente_falso):
    r = await b.oportunidades_bolsa()
    assert [t["tipo"] for t in r["tipos"]] == list(b.TIPOS_OPORTUNIDADE)
    pesquisa = next(t for t in r["tipos"] if t["tipo"] == "pesquisa")
    assert pesquisa["total_encontrado"] == 3 and len(pesquisa["oportunidades"]) == 3
    n = len(cliente_falso.posts)
    # filtros locais reaproveitam o cache (nenhuma requisição nova)
    r = await b.oportunidades_bolsa(filtro="quimica")
    assert len(cliente_falso.posts) == n
    assert [o["titulo"] for t in r["tipos"] for o in t["oportunidades"]] == [
        "Estudo de química fictício"
    ]
    r = await b.oportunidades_bolsa(tipo="pesquisa", so_com_vagas=True, limite=1)
    (t,) = r["tipos"]
    assert t["total_filtrado"] == 2 and len(t["oportunidades"]) == 1
    assert "observacao" in r
    assert set(await b.oportunidades_bolsa(tipo="bolsa de estágio")) == {"erro"}


async def test_baixar_declaracao_prioritario(cliente_falso, tmp_path):
    r = await b.baixar_declaracao_prioritario(pasta=str(tmp_path))
    assert r["mime"] == "application/pdf" and r["tamanho"] == len(PDF)
    assert r["caminho"].endswith(".pdf") and "declaracao_prioritario_" in r["caminho"]
    assert (tmp_path / r["caminho"].rsplit("/", 1)[1]).read_bytes() == PDF
    r2 = await b.baixar_declaracao_prioritario(pasta=str(tmp_path))
    assert r2["caminho"].endswith(" (1).pdf")


async def test_baixar_declaracao_prioritario_sem_pdf(monkeypatch, tmp_path):
    paginas = {b.DECLARACAO_PRIORITARIO: _portal("Ops! Você não possui adesão validada.")}
    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=_rotas(paginas))))
    r = await b.baixar_declaracao_prioritario(pasta=str(tmp_path))
    assert r == {
        "erro": "O SIGAA não emitiu a declaração de prioritário: "
        "Ops! Você não possui adesão validada."
    }
    assert list(tmp_path.iterdir()) == []
