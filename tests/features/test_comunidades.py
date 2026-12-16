"""Comunidades virtuais: parsers (HTML sintético com a estrutura real) e fluxo no FakeSigaa.
"Minhas Comunidades" com dados não foi vista no SIGAA real: segue o padrão ``table.listagem``
do resultado da busca."""

import json

import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import comunidades as cv

from ..fake_sigaa import FakeSigaa, make_client
from .portal_outros import html, interna, link, portal, rotas

BUSCA = "/sigaa/cv/buscar_comunidade.jsf"

DESCRICAO = """<div class="descricaoOperacao"><p>Caro Usuário,</p><p>A <b>Comunidade
Virtual</b> é um ambiente que proporciona a socialização.</p><dl><dt> Privada </dt><dd> Apenas
os moderadores podem convidar membros. </dd></dl></div>"""


def _minhas(tabela: str = "") -> str:
    return interna(
        "Todas as Comunidades Virtuais que você está associado",
        f"""<form action="/sigaa/cv/visualizar_comunidades.jsf" id="j_id_jsp_7_1" method="post"
 name="j_id_jsp_7_1"><input name="j_id_jsp_7_1" type="hidden" value="j_id_jsp_7_1"/>
{DESCRICAO}<div class="infoAltRem">{
            link(
                "j_id_jsp_7_1",
                "buscarComunidadesVirtuais",
                '<img alt="Buscar Comunidades Virtuais" src="/sigaa/img/buscar.gif"/>'
                " : Buscar Comunidades Virtuais",
            )
        }</div>{tabela}
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form><div class="linkRodape"><a href="/sigaa/verMenuPrincipal.do">Menu Principal</a></div>""",
    )


MINHAS_VAZIA = _minhas()
MINHAS = _minhas(
    """<table class="listagem"><caption>Comunidades</caption><thead><tr>
<th>Nome da comunidade</th><th>Tipo da comunidade</th><th>Criada em</th><th>Criada por</th>
<th></th></tr></thead><tbody><tr class="linhaPar"><td>Grupo de Estudos Fictício</td>
<td>PÚBLICA</td><td>01/02/2030</td><td>FULANO FICTÍCIO</td><td></td></tr></tbody></table>"""
)

FORM_BUSCA = f"""<form action="{BUSCA}" enctype="application/x-www-form-urlencoded"
 id="formulario" method="post" name="formulario">
<input name="formulario" type="hidden" value="formulario"/>
<table class="formulario" width="70%"><caption>Buscar Comunidade</caption><tbody>
<tr><th nowrap="nowrap" width="30%"><label for="formulario:nomeComunidade">
Nome da comunidade:</label></th><td><input id="formulario:nomeComunidade"
 name="formulario:nomeComunidade" style="width: 95%" type="text" value="TERMO"/></td></tr>
<tr><th>Tipo da comunidade:</th><td><select name="formulario:j_id_jsp_8_5" size="1">
<option value="5">TODAS</option><option value="4">MODERADA</option>
<option value="2">PÚBLICA</option><option value="3">RESTRITO A GRUPO</option></select></td></tr>
</tbody><tfoot><tr><td colspan="2"><input id="formulario:buscar" name="formulario:buscar"
 type="submit" value="Buscar"/><input id="formulario:cancelar" name="formulario:cancelar"
 type="submit" value="Cancelar"/></td></tr></tfoot></table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form><br/>"""


def _linha(i: int, nome: str, tipo: str, data: str) -> str:
    participar = (
        f'<input alt="Participar dessa comunidade" name="res:j_id_jsp_8_34_{i}" '
        'src="/sigaa/img/pesquisa/outras_bolsas.png" title="Participar dessa comunidade" '
        'type="image"/>'
    )
    inativar = link(
        "res",
        f"inativarComunidadeVirtual{i}",
        '<img alt="Inativar Comunidade Virtual" src="/sigaa/img/cross.png"/>',
        f"'idComunidade':'{i}'",
        title="Inativar Comunidade Virtual",
    )
    return (
        f'<tr class="linhaPar"><td>{nome}</td><td>{tipo}</td><td>{data}</td>'
        f'<td>PESSOA FICTÍCIA {i}</td><td class="botaoParticiparPublica">{participar}</td>'
        '<td class="botaoParticiparModerada"></td><td class="botaoVisualizar">'
        f'<input alt="Visualizar comunidade mas não tornar-se membro" name="res:ver{i}" '
        f'src="/sigaa/img/buscar.gif" type="image"/></td><td>{inativar}</td></tr>'
    )


def _resultado(pagina: int, linhas: str, paginas: int = 3, total: int = 14) -> str:
    opcoes = "".join(
        f'<option{" selected" if p == pagina else ""} value="{p - 1}">Pag. {p}</option>'
        for p in range(1, paginas + 1)
    )
    return interna(
        "Buscar Comunidades Virtuais",
        FORM_BUSCA.replace("TERMO", "estudo")
        + f"""<form action="{BUSCA}" id="res" method="post" name="res">
<input name="res" type="hidden" value="res"/>
<table class="listagem"><caption>Comunidades localizadas</caption><thead><tr>
<th>Nome da comunidade</th><th>Tipo da comunidade</th><th>Criada em</th><th>Criada por</th>
<th></th><th></th><th></th><th></th><th></th></tr></thead><tbody>{linhas}</tbody></table>
<div style="text-align: center;"><select name="res:j_id_jsp_8_46" onchange="submit()" size="1">
{opcoes}</select><input alt="Avançar" name="res:j_id_jsp_8_48" src="/sigaa/img/avancar.gif"
 type="image"/><br/><br/><em>{total} Registro(s) Encontrado(s)</em></div>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form>""",
    )


PAGINA_1 = _resultado(
    1,
    _linha(1, "Estudos de Cálculo", "PÚBLICA", "15/12/2029")
    + _linha(2, "Grupo de Estudo de Redes", "MODERADA", "29/06/2029"),
)
PAGINA_2 = _resultado(2, _linha(3, "Estudo Dirigido", "RESTRITO A GRUPO", "01/01/2030"))
FORM_VAZIO = interna("Buscar Comunidades Virtuais", FORM_BUSCA.replace("TERMO", ""))
SEM_RESULTADO = interna("Buscar Comunidades Virtuais", FORM_BUSCA.replace("TERMO", "xyz"))


# --------------------------------------------------------------------------- unitários


def test_parse_resultado_sem_criador_e_paginacao():
    cs, msgs = cv.parse_comunidades(PAGINA_1)
    assert msgs == []
    assert [(c.nome, c.tipo, c.criada_em) for c in cs] == [
        ("Estudos de Cálculo", "PÚBLICA", "15/12/2029"),
        ("Grupo de Estudo de Redes", "MODERADA", "29/06/2029"),
    ]
    assert "PESSOA" not in json.dumps([c.__dict__ for c in cs])
    assert cv.paginacao(PAGINA_1) == {"pagina": 1, "total_paginas": 3, "total": 14}
    assert cv.paginacao(PAGINA_2)["pagina"] == 2


def test_parse_minhas():
    assert cv.parse_comunidades(MINHAS_VAZIA) == ([], [])
    assert cv.eh_minhas_comunidades(MINHAS_VAZIA)
    assert not cv.eh_minhas_comunidades(PAGINA_1)
    (c,), _ = cv.parse_comunidades(MINHAS)
    assert (c.nome, c.tipo, c.criada_em) == ("Grupo de Estudos Fictício", "PÚBLICA", "01/02/2030")


def test_submissao_busca_e_pagina():
    sub = cv.submissao_busca(FORM_VAZIO, "https://x" + BUSCA, "redes", "publica")
    assert sub.url == "https://x" + BUSCA
    assert sub.data["formulario:nomeComunidade"] == "redes"
    assert sub.data["formulario:j_id_jsp_8_5"] == "2"
    assert sub.data["formulario:buscar"] == "Buscar"
    assert "formulario:cancelar" not in sub.data
    with pytest.raises(SigaaError, match="Tipo 'secreta' inválido"):
        cv.submissao_busca(FORM_VAZIO, "https://x" + BUSCA, "redes", "secreta")
    sub = cv.submissao_pagina(PAGINA_1, "https://x" + BUSCA, 3)
    assert sub.data["res:j_id_jsp_8_46"] == "2"
    # botões-imagem (Participar, Visualizar, Avançar) e o link Inativar nunca vão no POST
    assert not any(k.startswith("res:") and k != "res:j_id_jsp_8_46" for k in sub.data)
    with pytest.raises(SigaaError, match="inexistente"):
        cv.submissao_pagina(PAGINA_1, "https://x" + BUSCA, 4)
    with pytest.raises(SigaaError, match="outras páginas"):
        cv.submissao_pagina(SEM_RESULTADO, "https://x" + BUSCA, 2)
    with pytest.raises(SigaaError, match="não encontrado"):
        cv.submissao_busca(portal(), "https://x", "a", None)


# --------------------------------------------------------------------------- integração


def _rota_busca(req, dados):
    if req.method == "POST" and req.url.path == BUSCA:
        if "formulario:buscar" in dados:
            return None if dados["formulario:nomeComunidade"] != "estudo" else html(PAGINA_1)
        if dados.get("res:j_id_jsp_8_46") == "1":
            return html(PAGINA_2)
    return None


def _rota_sem_resultado(req, dados):
    if req.method == "POST" and req.url.path == BUSCA and "formulario:buscar" in dados:
        return html(SEM_RESULTADO)
    return None


def _fake(minhas: str = MINHAS_VAZIA) -> FakeSigaa:
    return FakeSigaa(
        rotas=[
            _rota_busca,
            _rota_sem_resultado,
            *rotas({"Minhas Comunidades": minhas, "Buscar Comunidades Virtuais": FORM_VAZIO}),
        ]
    )


async def test_minhas_vazia_e_com_dados():
    c = make_client(_fake())
    r = await cv.minhas(c)
    assert r["total"] == 0 and "nenhuma comunidade" in r["observacao"]
    await c.aclose()
    c = make_client(_fake(MINHAS))
    assert (await cv.minhas(c))["comunidades"][0]["nome"] == "Grupo de Estudos Fictício"
    await c.aclose()


async def test_minhas_pagina_desconhecida():
    c = make_client(_fake(interna("Outra coisa", "<p>?</p>")))
    with pytest.raises(SigaaError, match="não reconhecida"):
        await cv.minhas(c)
    await c.aclose()


async def test_buscar_pagina_1_e_2():
    fake = _fake()
    c = make_client(fake)
    r = await cv.buscar(c, " estudo ")
    assert r["termo"] == "estudo" and r["tipo"] == "TODAS"
    assert (r["pagina"], r["total_paginas"], r["total"]) == (1, 3, 14)
    assert r["comunidades"][0]["nome"] == "Estudos de Cálculo"
    r = await cv.buscar(c, "estudo", pagina=2)
    assert r["pagina"] == 2 and r["comunidades"][0]["tipo"] == "RESTRITO A GRUPO"
    # nenhum POST de participação/inativação
    assert not any(
        any("inativar" in k or "34_" in k or k.startswith("res:ver") for k in d)
        for _, d in fake.posts
    )
    json.dumps(r)
    await c.aclose()


async def test_buscar_sem_resultado_e_validacoes():
    c = make_client(_fake())
    r = await cv.buscar(c, "xyz")
    assert r["comunidades"] == [] and r["total"] == 0 and "Nenhuma comunidade" in r["observacao"]
    with pytest.raises(SigaaError, match="Informe um termo"):
        await cv.buscar(c, "  ")
    with pytest.raises(SigaaError, match="começa em 1"):
        await cv.buscar(c, "estudo", pagina=0)
    with pytest.raises(SigaaError, match="outras páginas"):
        await cv.buscar(c, "xyz", pagina=2)
    await c.aclose()


async def test_ferramentas(monkeypatch):
    monkeypatch.setattr(app, "_client", make_client(_fake()))
    app.invalidar_cache("comunidades:")
    assert (await cv.minhas_comunidades())["total"] == 0
    assert (await cv.buscar_comunidades("estudo"))["total"] == 14
    assert "erro" in await cv.buscar_comunidades("estudo", tipo="outra")
