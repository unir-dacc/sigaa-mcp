"""Saldo do cartão do RU (SIPAC): parser, salto SIGAA -> SIPAC no FakeSigaa e log mascarado.

HTML sintético com a estrutura real de ``sipac/restaurante/vendas/saldo_cartao.jsf`` (veja
docs/features/restaurante.md). A conta do mapeamento não tinha cartão: a página COM cartão
(``SALDO_COM_CARTAO``) é hipotética, montada com o layout clássico do SIPAC (pares
"Rótulo:" + ``table.listagem`` com cabeçalho), e o parser não assume a ordem das colunas.
"""

import logging

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import restaurante as ru

from ..fake_sigaa import FakeSigaa, make_client

SIPAC = "https://sipac.unir.br"
SALDO_PATH = "/sipac/restaurante/vendas/saldo_cartao.jsf"
LOGIN_FICTICIO = "00011122233"

DESCRICAO = """<div class="descricaoOperacao">Esta funcionalidade mostra as operações ocorridas
no cartão do Restaurante Universitário. As operações são: <ul>
<li><b>Utilização do Cartão (Refeição)</b>: ...</li>
<li><b>Compra de Créditos por GRU</b>: ...</li></ul></div>"""


def _sipac(conteudo: str) -> str:
    return f"""<html><body><div id="container">
<div id="cabecalho"><div id="info-sistema"><h1><span>UNIR - SIPAC</span></h1></div>
<div id="painel-usuario"><div id="info-usuario"><p class="usuario"> USUARIO FICTICIO </p>
</div></div></div>
<div id="conteudo">
<h2 class="title"> &gt; Saldo do Cartão do Restaurante </h2>
<div id="painel-erros" style="border-bottom: 0;"><ul class="warning">
<li>O sistema será reiniciado às 22:00 para fins de atualização de funcionalidades.</li>
</ul></div>
<form action="{SALDO_PATH}" id="form" method="post" name="form">
<input name="form" type="hidden" value="form"/>
{DESCRICAO}
<input name="action" type="hidden" value="/sigaa/verPortalDiscente"/>
{conteudo}
<div style="text-align: center;"><p><span style="color: red">*</span> Esta informação pode está
 depreciada, podendo representar compensação de créditos por GRU.</p></div>
<div style="text-align: center;"><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(
document.getElementById('form'),{{'form:j_id_jsp_1_21':'form:j_id_jsp_1_21','action':
'/sigaa/verPortalDiscente'}},'');}}return false"> &lt;&lt; Voltar para o SIGAA </a></div>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id1"/>
</form></div></div></body></html>"""


SALDO_SEM_CARTAO = _sipac(
    """<table class="listagem" style="width: 100%;"><caption>Saldo do Cartão do Restaurante
</caption><tbody><tr><td colspan="4" style="text-align: center;"><br/>
<em>Você não possui um cartão do restaurante.</em><br/><br/></td></tr></tbody></table>"""
)

SALDO_COM_CARTAO = _sipac(
    """<table class="formulario"><caption>Dados do Cartão</caption><tbody>
<tr><th>Número do Cartão:</th><td>0000-FICT</td><th>CPF:</th><td>000.000.000-00</td></tr>
<tr><th>Situação:</th><td>ATIVO</td><th>Saldo Atual:</th><td>R$ 12,50</td></tr>
</tbody></table>
<table class="listagem" style="width: 100%;"><caption>Saldo do Cartão do Restaurante</caption>
<thead><tr><th>Data</th><th>Operação</th><th>Quantidade</th><th>Valor</th><th>Saldo*</th></tr>
</thead><tbody>
<tr class="linhaPar"><td>10/12/2030 11:45</td><td>Utilização do Cartão (Refeição)</td>
<td>1</td><td>R$ 2,50</td><td>R$ 12,50</td></tr>
<tr class="linhaImpar"><td>09/12/2030 08:10</td><td>Compra de Créditos Presencial</td>
<td>6</td><td>R$ 15,00</td><td>R$ 15,00</td></tr>
<tr class="linhaPar"><td>01/12/2030 12:00</td><td>Utilização do Cartão (Refeição)</td>
<td>1</td><td>R$ 2,50</td><td>R$ 0,00</td></tr>
</tbody></table>"""
)

LOGIN_SIPAC = """<html><body><form name="loginForm" action="/sipac/logon.do" method="post">
<input type="text" name="login"><input type="password" name="senha"></form></body></html>"""


# --------------------------------------------------------------------------- unitários


def test_parse_saldo_sem_cartao():
    s = ru.parse_saldo(SALDO_SEM_CARTAO)
    assert s.tem_cartao is False
    assert s.mensagens == ["Você não possui um cartão do restaurante."]  # sem o aviso global
    assert s.saldo is None and s.extrato == [] and s.cartao == {}
    assert s.notas == [
        "Esta informação pode está depreciada, podendo representar compensação de créditos por GRU."
    ]
    r = ru.resumo_saldo(s, 20)
    assert r["tem_cartao"] is False and "não tem cartão" in r["observacao"]


def test_parse_saldo_com_cartao_hipotetico():
    s = ru.parse_saldo(SALDO_COM_CARTAO)
    assert s.tem_cartao is True
    assert s.saldo == "R$ 12,50" and s.saldo_valor == 12.5
    assert s.cartao == {
        "Número do Cartão": "0000-FICT",
        "Situação": "ATIVO",
        "Saldo Atual": "R$ 12,50",
    }  # CPF fica de fora
    assert s.total_operacoes == 3
    assert s.extrato[0] == {
        "Data": "10/12/2030 11:45",
        "Operação": "Utilização do Cartão (Refeição)",
        "Quantidade": "1",
        "Valor": "R$ 2,50",
        "Saldo": "R$ 12,50",
    }
    r = ru.resumo_saldo(s, 2)
    assert len(r["extrato"]) == 2 and "cortado em 2 de 3" in r["observacao"]
    assert ru.resumo_saldo(s, 0)["extrato"] == []


def test_parse_saldo_so_no_texto():
    s = ru.parse_saldo(_sipac("<p>Saldo disponível: R$ 1.234,00</p>"))
    assert s.saldo == "R$ 1.234,00" and s.saldo_valor == 1234.0 and s.tem_cartao is True


def test_parse_saldo_pagina_errada():
    with pytest.raises(SigaaError, match="pediu login"):
        ru.parse_saldo(LOGIN_SIPAC)
    with pytest.raises(SigaaError, match="não reconhecida"):
        ru.parse_saldo("<html><body><h2>Portal do Aluno</h2></body></html>")


@pytest.mark.parametrize(
    ("texto", "valor"),
    [("R$ 12,50", 12.5), ("1.234,00", 1234.0), ("3", 3.0), ("R$ -2,00", -2.0), ("--", None)],
)
def test_valor_monetario(texto, valor):
    assert ru.valor_monetario(texto) == valor


def test_filtro_de_log_mascara_login():
    rec = logging.LogRecord(
        "httpx",
        logging.INFO,
        __file__,
        1,
        'HTTP Request: %s %s "%s"',
        ("GET", f"{SIPAC}/sipac/logon.do?login={LOGIN_FICTICIO}&passaporte=abc&x=1", "302"),
        None,
    )
    assert ru._MascararLogin().filter(rec)
    msg = rec.getMessage()
    assert LOGIN_FICTICIO not in msg and "abc" not in msg
    assert "login=***&passaporte=***&x=1" in msg
    assert any(isinstance(f, ru._MascararLogin) for f in logging.getLogger("httpx").filters)


# --------------------------------------------------------------------------- integração


def _rotas(pagina: str):
    """Salto real: GET /sigaa/entrarSistema.do -> 302 logon.do do SIPAC -> 302 saldo."""

    def rota(req: httpx.Request, dados: dict):
        if req.method != "GET":
            return None
        if req.url.path == "/sigaa/entrarSistema.do":
            assert req.url.params["sistema"] == "sipac"
            alvo = req.url.params["url"]
            assert alvo.startswith("restaurante/vendas/saldo_cartao.jsf")
            destino = f"{SIPAC}/sipac/logon.do?login={LOGIN_FICTICIO}&passaporte=true&url={alvo}"
            return httpx.Response(302, headers={"location": destino})
        if req.url.host == "sipac.unir.br" and req.url.path == "/sipac/logon.do":
            destino = f"{SIPAC}/sipac/{req.url.params['url']}"
            return httpx.Response(302, headers={"location": destino})
        if req.url.host == "sipac.unir.br" and req.url.path == SALDO_PATH:
            return httpx.Response(200, text=pagina, headers={"content-type": "text/html"})
        return None

    return [rota]


async def test_html_saldo_segue_salto_para_o_sipac(caplog):
    caplog.set_level(logging.INFO, logger="httpx")
    fake = FakeSigaa(rotas=_rotas(SALDO_COM_CARTAO))
    c = make_client(fake)
    html = await ru.html_saldo(c)
    await c.aclose()
    assert "0000-FICT" in html
    assert fake.gets == [
        "/sigaa/verTelaLogin.do",
        "/sigaa/entrarSistema.do",
        "/sipac/logon.do",
        SALDO_PATH,
    ]
    # só o login do SIGAA (nenhum POST no SIPAC)
    assert [p for p, _ in fake.posts] == ["/sigaa/logar.do;jsessionid=FAKE"]
    assert "logon.do" in caplog.text and LOGIN_FICTICIO not in caplog.text


@pytest.fixture
def cliente_falso(monkeypatch):
    fake = FakeSigaa(rotas=_rotas(SALDO_COM_CARTAO))
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("restaurante:")
    yield fake
    app.invalidar_cache("restaurante:")


async def test_ferramenta_saldo_restaurante(cliente_falso):
    r = await ru.saldo_restaurante(limite=1)
    assert r["tem_cartao"] is True and r["saldo_valor"] == 12.5
    assert len(r["extrato"]) == 1 and r["total_operacoes"] == 3
    assert "000.000.000-00" not in str(r)
    n = len(cliente_falso.gets)
    r = await ru.saldo_restaurante()  # cache (o limite é aplicado depois)
    assert len(cliente_falso.gets) == n and len(r["extrato"]) == 3


async def test_ferramenta_saldo_restaurante_login_do_sipac(monkeypatch):
    fake = FakeSigaa(rotas=_rotas(LOGIN_SIPAC))
    fake.rotas.insert(
        0,
        lambda req, d: (
            httpx.Response(200, text=LOGIN_SIPAC, headers={"content-type": "text/html"})
            if req.url.path == SALDO_PATH
            else None
        ),
    )
    monkeypatch.setattr(app, "_client", make_client(fake))
    app.invalidar_cache("restaurante:")
    r = await ru.saldo_restaurante()
    app.invalidar_cache("restaurante:")
    assert set(r) == {"erro"}
