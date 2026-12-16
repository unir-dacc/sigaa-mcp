"""Atendimento ao Aluno (perguntas à coordenação): parsers (HTML sintético) e fluxo no
FakeSigaa. A página vazia segue o HTML real; a lista com perguntas e a resposta seguem os
JSPs públicos ``geral/atendimento_aluno/form.jsp`` (ícone ``habilitarDetalhes(id)``) e
``tela_aluno.jsp`` (fragmento AJAX); as variantes com link ``jsfcljs``/botão-imagem e o
detalhe genérico seguem o padrão ``table.listagem``/``table.visualizacao`` do SIGAA."""

import json
from urllib.parse import parse_qs

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import atendimento_coordenacao as at

from ..fake_sigaa import FakeSigaa, make_client
from .portal_outros import html, interna, link, portal, rotas

FORM = "/sigaa/geral/atendimento_aluno/form.jsf"
TELA = "/sigaa/geral/atendimento_aluno/tela_aluno.jsf"

FORM_NOVA = f"""<form action="{FORM}" enctype="application/x-www-form-urlencoded"
 id="novaPergunta" method="post" name="novaPergunta">
<input name="novaPergunta" type="hidden" value="novaPergunta"/><br/>
<div class="infoAltRem" style="font-variant: small-caps;">Sua Pergunta será enviada para
<br/>COORDENAÇÃO DO CURSO FICTÍCIO</div>
<table class="formulario" style="width: 100%"><tbody><tr><td>
<p class="descricao">Informe um titulo <span class="required"> </span></p>
<center><input id="novaPergunta:titulo" name="novaPergunta:titulo" type="text"/></center>
<p class="descricao">Elabore sua pergunta <span class="required"> </span></p>
<center><textarea id="novaPergunta:pergunta" name="novaPergunta:pergunta" rows="6"></textarea>
</center></td></tr></tbody>
<tfoot><tr><td><input id="novaPergunta:gravar" name="novaPergunta:gravar" type="submit"
 value="Enviar"/><input name="novaPergunta:j_id_jsp_1_5" type="submit" value="Cancelar"/>
</td></tr></tfoot></table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form><br/><center><img src="/sigaa/img/required.gif"/> <span class="fontePequena"> Campos de
preenchimento obrigatório. </span></center><br/><br/>"""

AJUDA = """<div class="descricaoOperacao" id="ajuda"><p><strong>Atendimento ao Aluno</strong> é
um canal de comunicação entre o estudante e a coordenação.</p><p>Para ler a resposta basta
clicar no ícone de abrir pergunta.</p></div>"""

VAZIO = interna(
    "Atendimento ao Aluno", AJUDA + FORM_NOVA + "<i></i><center>Não possui perguntas.</center>"
)


def _abrir(i: int) -> str:
    return link(
        "listaPerguntas",
        f"j_id_jsp_2_{i}",
        '<img src="/sigaa/img/view.gif" alt="Abrir Pergunta"/>',
        f"'idPergunta':'{i}'",
    )


COM_DADOS = interna(
    "Atendimento ao Aluno",
    AJUDA
    + FORM_NOVA
    + f"""<form id="listaPerguntas" name="listaPerguntas" method="post" action="{FORM}">
<input type="hidden" name="listaPerguntas" value="listaPerguntas"/>
<table class="listagem"><caption>Perguntas Realizadas (2)</caption><thead><tr>
<th>Título</th><th>Data</th><th>Situação</th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>Dúvida sobre estágio</td><td>01/03/2030</td><td>Respondida</td>
<td>{_abrir(1)}</td></tr>
<tr class="linhaImpar"><td>Aproveitamento de disciplina</td><td>02/03/2030</td>
<td>Aguardando resposta</td><td>{_abrir(2)}</td></tr></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"/></form>""",
)

DETALHE = interna(
    "Atendimento ao Aluno &gt; Visualizar Pergunta",
    """<table class="visualizacao"><caption>Pergunta</caption>
<tr><th>Título:</th><td>Dúvida sobre estágio</td></tr>
<tr><th>Discente:</th><td>FULANO FICTÍCIO</td></tr>
<tr><th>Data de Cadastro:</th><td>01/03/2030 10:00</td></tr>
<tr><th>Pergunta:</th><td>Posso fazer estágio no 5º período?<br/>Obrigado.</td></tr>
<tr><th>Resposta:</th><td>Sim, a partir do 5º período. Contato: coordenacao@unir.br</td></tr>
<tr><th>Respondida por:</th><td>SERVIDOR FICTÍCIO</td></tr>
<tr><th>Data da Resposta:</th><td>02/03/2030</td></tr></table>""",
)


def _linhas_jsp(perguntas: list[tuple[int, str, str]]) -> str:
    """Linhas do JSP ``form.jsp``: dados + ``td#linha_<id>`` vazio (preenchido por AJAX)."""
    out = ""
    for n, (ident, titulo, status) in enumerate(perguntas):
        out += f"""<tr class="{"linhaPar" if n % 2 == 0 else "linhaImpar"}"><td>{titulo}</td>
<td align="left">{status}</td><td align="right">
<a href="javascript:void(0)" onclick="habilitarDetalhes({ident});" title="Ver Resposta">
<img src="/sigaa/img/biblioteca/baixo.gif" title="Ver Resposta" id="icone_{ident}"/></a>
</td></tr><tr><td colspan="3" id="linha_{ident}" class="detalhesDiscente"></td></tr>"""
    return out


#: Lista como no JSP: ``thead`` com ``td``, ícone "Ver Resposta" com ``habilitarDetalhes``.
COM_DADOS_JSP = interna(
    "Atendimento ao Aluno",
    AJUDA
    + FORM_NOVA
    + """<br/><div class="infoAltRem" style="font-variant: small-caps;">
<img src="/sigaa/img/biblioteca/baixo.gif" alt="Ver Resposta"/>: Ver Resposta
<img src="/sigaa/img/biblioteca/cima.gif" alt="Ocultar Resposta"/>: Ocultar Resposta</div>
<table class="listagem" width="80%"><thead><tr><td width="60%">Pergunta</td>
<td style="text-align:left;">Status</td><td></td></tr></thead>"""
    + _linhas_jsp(
        [
            (4101, "Dúvida sobre estágio", "ATENDENTE RESPONDEU"),
            (4102, "Aproveitamento de disciplina", "ALUNO PERGUNTOU"),
        ]
    )
    + "</table>",
)

#: Fragmento de ``tela_aluno.jsf?id=N`` (JSP ``tela_aluno.jsp``), pergunta respondida.
TELA_RESPONDIDA = """
<table class="visualizacao" width="80%">
<tr><td colspan="2"><h2>Resposta</h2></td></tr>
<tr><th>Atendente:</th><td>SERVIDOR FICTÍCIO</td></tr>
<tr><th>Titulo:</th><td>Dúvida sobre estágio</td></tr>
<tr><th>Pergunta:</th><td>Posso fazer estágio no 5º período?</td></tr>
<tr><th>Data/Hora:</th><td>  02/03/2030 03:15</td></tr>
</table>
<br/>
<table class="formulario" width="90%"><tr><td><tbody><tr>
<td>Sim, a partir do 5º período.<br/>Dúvidas: (69) 9999-0000 ou coordenacao@unir.br</td>
</tr></tbody><tfoot><tr><td></td></tr></tfoot></td></tr></table>
"""
#: Idem, pergunta ainda sem resposta.
TELA_NAO_RESPONDIDA = (
    "\n<i><center><strong>Esta pergunta ainda não foi respondida.</strong></center></i>\n"
)


DETALHE_SECOES = interna(
    "Atendimento ao Aluno",
    """<fieldset><legend>Pergunta</legend><p>Texto da pergunta fictícia.</p></fieldset>
<fieldset><legend>Resposta da Coordenação</legend><p>Resposta fictícia, ligue (69) 9999-0000.
</p></fieldset>""",
)


# --------------------------------------------------------------------------- unitários


def test_parse_vazio_real():
    assert at.parse_perguntas(VAZIO) == ([], ["Não possui perguntas."])


def test_parse_com_dados_ignora_formulario_de_nova_pergunta():
    ps, msgs = at.parse_perguntas(COM_DADOS)
    assert msgs == []
    assert [(p.titulo, p.data, p.situacao) for p in ps] == [
        ("Dúvida sobre estágio", "01/03/2030", "Respondida"),
        ("Aproveitamento de disciplina", "02/03/2030", "Aguardando resposta"),
    ]


def test_parse_layout_desconhecido_e_portal():
    with pytest.raises(SigaaError, match="layout"):
        at.parse_perguntas(interna("Atendimento ao Aluno", AJUDA + FORM_NOVA))
    assert at.parse_perguntas(portal("Coordenação não encontrada.")) == (
        [],
        ["Ops! Coordenação não encontrada."],
    )


def test_parse_detalhe_tabela():
    d = at.parse_detalhe(DETALHE)
    assert d.titulo == "Dúvida sobre estágio"
    assert d.data == "01/03/2030 10:00"
    assert d.pergunta == "Posso fazer estágio no 5º período?\nObrigado."
    # e-mail institucional é mantido
    assert d.resposta == "Sim, a partir do 5º período. Contato: coordenacao@unir.br"
    assert (d.respondida_por, d.data_resposta) == ("SERVIDOR FICTÍCIO", "02/03/2030")
    assert "FULANO" not in json.dumps(d.__dict__, ensure_ascii=False)


def test_parse_detalhe_secoes():
    d = at.parse_detalhe(DETALHE_SECOES)
    assert d.pergunta == "Texto da pergunta fictícia."
    assert d.resposta == "Resposta fictícia, ligue [telefone omitido]."


def test_parse_detalhe_portal_vira_erro():
    with pytest.raises(SigaaError, match="não abriu a pergunta: Ops! Pergunta removida"):
        at.parse_detalhe(portal("Pergunta removida."))


def test_parse_lista_jsp():
    ps, msgs = at.parse_perguntas(COM_DADOS_JSP)
    assert msgs == []
    assert [(p.titulo, p.situacao) for p in ps] == [
        ("Dúvida sobre estágio", "ATENDENTE RESPONDEU"),
        ("Aproveitamento de disciplina", "ALUNO PERGUNTOU"),
    ]


def test_id_resposta():
    linhas, _ = at._linhas(COM_DADOS_JSP)
    assert [at.id_resposta(tr) for _, tr in linhas] == ["4101", "4102"]
    # sem o onclick, pelo id do ícone; sem nada disso, None (usa o fluxo antigo)
    sem_onclick = COM_DADOS_JSP.replace("habilitarDetalhes(4101);", "")
    assert at.id_resposta(at._linhas(sem_onclick)[0][0][1]) == "4101"
    assert at.id_resposta(at._linhas(COM_DADOS)[0][0][1]) is None


def test_parse_resposta_respondida():
    d = at.parse_resposta(TELA_RESPONDIDA)
    assert d.respondida is True
    assert (d.titulo, d.pergunta) == ("Dúvida sobre estágio", "Posso fazer estágio no 5º período?")
    assert d.resposta == (
        "Sim, a partir do 5º período.\nDúvidas: [telefone omitido] ou coordenacao@unir.br"
    )
    assert (d.respondida_por, d.data_resposta) == ("SERVIDOR FICTÍCIO", "02/03/2030 03:15")
    assert d.mensagens == []


def test_parse_resposta_nao_respondida_e_portal():
    d = at.parse_resposta(TELA_NAO_RESPONDIDA)
    assert (d.respondida, d.resposta) == (False, None)
    assert d.mensagens == ["Esta pergunta ainda não foi respondida."]
    with pytest.raises(SigaaError, match="não abriu a resposta"):
        at.parse_resposta(portal("Pergunta não encontrada."))
    with pytest.raises(SigaaError, match="layout"):
        at.parse_resposta("<html><body><p>?</p></body></html>")


# --------------------------------------------------------------------------- integração


def _fake(pagina: str = COM_DADOS, internas=None) -> FakeSigaa:
    return FakeSigaa(
        rotas=rotas(
            {"Atendimento ao Aluno": pagina},
            internas or {(FORM, "listaPerguntas:j_id_jsp_2_1"): DETALHE},
        )
    )


async def test_listar():
    c = make_client(_fake())
    r = await at.listar(c)
    assert r["total"] == 2 and "ler_pergunta_coordenacao" in r["observacao"]
    json.dumps(r)
    await c.aclose()


async def test_ler_pergunta_nunca_envia_o_formulario():
    fake = _fake()
    c = make_client(fake)
    r = await at.ler(c, "estagio")
    assert r["resposta"].startswith("Sim") and r["situacao"] == "Respondida"
    path, dados = fake.posts[-1]
    assert path == FORM and dados["idPergunta"] == "1"
    assert not any("novaPergunta:gravar" in d or "novaPergunta" in d for _, d in fake.posts)
    await c.aclose()


async def test_ler_pergunta_por_posicao_e_sem_perguntas():
    c = make_client(_fake())
    assert (await at.ler(c, "1"))["titulo"] == "Dúvida sobre estágio"
    await c.aclose()
    c = make_client(_fake(VAZIO))
    with pytest.raises(SigaaError, match="Não possui perguntas"):
        await at.ler(c, "1")
    await c.aclose()


async def test_ler_pergunta_por_botao_imagem():
    botao = COM_DADOS.replace(
        _abrir(1),
        '<input type="image" name="listaPerguntas:abrir" src="/sigaa/img/view.gif" '
        'title="Abrir pergunta"/>',
    )
    fake = _fake(botao, {(FORM, "listaPerguntas:abrir.x"): DETALHE})
    c = make_client(fake)
    r = await at.ler(c, "Dúvida sobre estágio")
    assert r["respondida_por"] == "SERVIDOR FICTÍCIO"
    assert fake.posts[-1][1]["listaPerguntas:abrir.y"] == "1"
    await c.aclose()


def _fake_jsp(telas: dict[str, str] | None = None) -> tuple[FakeSigaa, list[str]]:
    """FakeSigaa com a lista do JSP e a rota GET ``tela_aluno.jsf?id=N`` (AJAX)."""
    telas = {"4101": TELA_RESPONDIDA, "4102": TELA_NAO_RESPONDIDA} if telas is None else telas
    pedidos: list[str] = []

    def tela(req: httpx.Request, dados: dict):
        if req.method == "GET" and req.url.path == TELA:
            ident = parse_qs(req.url.query.decode())["id"][0]
            pedidos.append(ident)
            return html(telas[ident]) if ident in telas else httpx.Response(500)
        return None

    fake = FakeSigaa(rotas=[tela, *rotas({"Atendimento ao Aluno": COM_DADOS_JSP})])
    return fake, pedidos


async def test_ler_pergunta_jsp_por_get_ajax():
    """Regressão: o ícone "Ver Resposta" não é ``jsfcljs``; a resposta vem do GET
    ``tela_aluno.jsf?id=N`` (antes: "Ícone de visualização não encontrado")."""
    fake, pedidos = _fake_jsp()
    c = make_client(fake)
    r = await at.ler(c, "estagio")
    assert pedidos == ["4101"] and fake.gets[-1] == TELA
    assert r["respondida"] is True and r["resposta"].startswith("Sim, a partir")
    assert (r["respondida_por"], r["situacao"]) == ("SERVIDOR FICTÍCIO", "ATENDENTE RESPONDEU")
    # nenhum POST além do clique no menu do portal; o formulário nunca é enviado
    assert [p for p, _ in fake.posts if not p.startswith("/sigaa/logar.do")] == [
        "/sigaa/portais/discente/beta/discente.jsf"
    ]
    assert not any("novaPergunta" in d for _, d in fake.posts)
    await c.aclose()


async def test_ler_pergunta_jsp_nao_respondida():
    fake, pedidos = _fake_jsp()
    c = make_client(fake)
    r = await at.ler(c, "2")
    assert pedidos == ["4102"]
    assert (r["titulo"], r["situacao"]) == ("Aproveitamento de disciplina", "ALUNO PERGUNTOU")
    assert (r["respondida"], r["resposta"]) == (False, None)
    assert r["mensagens"] == ["Esta pergunta ainda não foi respondida."]
    await c.aclose()


async def test_ler_pergunta_jsp_tela_com_erro():
    fake, _ = _fake_jsp({})
    c = make_client(fake)
    with pytest.raises(httpx.HTTPStatusError):
        await at.ler(c, "1")
    await c.aclose()


async def test_ferramenta_jsp(monkeypatch):
    fake, pedidos = _fake_jsp()
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("atendimento:")
    r = await at.ler_pergunta_coordenacao("Dúvida")
    assert r["data_resposta"] == "02/03/2030 03:15" and "erro" not in r
    assert "erro" in await at.ler_pergunta_coordenacao("inexistente")
    assert pedidos == ["4101"]
    app.invalidar_cache("atendimento:")


async def test_ferramentas(monkeypatch):
    monkeypatch.setattr(app, "_client", make_client(_fake()))
    app.invalidar_cache("atendimento:")
    assert (await at.perguntas_coordenacao())["total"] == 2
    assert (await at.ler_pergunta_coordenacao("Dúvida"))["data_resposta"] == "02/03/2030"
    assert "erro" in await at.ler_pergunta_coordenacao("Aproveitamento")  # detalhe ausente
