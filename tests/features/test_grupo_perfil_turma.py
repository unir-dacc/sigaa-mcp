"""Alterar nome do grupo e Gerenciar Perfil: parsers (HTML sintético) e integração.

As execuções confirmadas só acontecem aqui, contra o FakeSigaa.
"""

from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import grupo_perfil_turma as G
from sigaa_mcp.features import participantes as P

from .. import fixtures as fx
from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from .test_participantes import SEM_GRUPO, ver_grupo_html

URL_GRUPO = "/sigaa/ava/GrupoDiscentes/ver_grupo.jsf"
URL_PERFIL = "/sigaa/ava/PerfilUsuarioAva/form.jsf"
F = "j_id_jsp_800_295"


def resposta_ajax_grupo(nome: str) -> str:
    """Resposta A4J (XHTML) com o painel ``formAva:grupo`` re-renderizado."""
    return f"""<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><meta name="Ajax-Update-Ids"
 content="formAva:grupo" /><meta name="Ajax-Response" content="true" /></head><body>
<span id="formAva:grupo"><table class="formAva">
<tr><th id="tituloTh" width="30%">Nome do Grupo:</th><td>{nome}</td></tr>
<tr><th id="numeroTh" width="30%">Número de Participantes:</th><td>2</td></tr>
</table></span></body></html>"""


def perfil_html(atual: str = "", id_perfil: str = "0", erros: str = "") -> str:
    """Gerenciar Perfil: estrutura real (ocultos: id do perfil, da turma e da pessoa)."""
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a><div id="conteudo">
{erros}
<form action="{URL_PERFIL}" enctype="application/x-www-form-urlencoded" id="{F}" method="post"
 name="{F}"><input name="{F}" type="hidden" value="{F}"/>
<input name="{F}:j_id_jsp_800_296" type="hidden" value="{id_perfil}"/><input
 name="{F}:j_id_jsp_800_297" type="hidden" value="11111"/><input
 name="{F}:j_id_jsp_800_298" type="hidden" value="22222"/>
<fieldset><legend>Gerenciar seu perfil para esta turma</legend>
<ul class="form"><li><label>Perfil: <span class="obrigatorio"> </span></label>
<textarea id="{F}:perfil" name="{F}:perfil">{atual}</textarea></li></ul>
<div class="botoes"><div style="text-align:center;">
<input name="{F}:j_id_jsp_800_301" type="submit" value="Cadastrar"/><input
 name="{F}:j_id_jsp_800_302" onclick="return confirm('Deseja cancelar a operação?');"
 type="submit" value="Cancelar"/></div></div></fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id4"/>
</form></div></body></html>
"""


SUCESSO_PERFIL = fx.turma_virtual().replace(
    '<div id="conteudo">',
    '<div id="conteudo"><div id="painel-erros"><ul class="info"><li>Operação realizada com '
    "sucesso!</li></ul></div>",
)
ERRO_PERFIL = perfil_html(
    erros='<div id="painel-erros"><ul class="erros"><li>Perfil: Campo obrigatório não '
    "informado.</li></ul></div>"
)


# ----------------------------------------------------------------------------- unitários


def test_parse_formulario_nome_grupo():
    f = G.parse_formulario_nome_grupo(ver_grupo_html())
    assert (f.campo_nome, f.campo_oculto) == ("formAva:nome", "formAva:idNomeGrupo")
    assert "A4J.AJAX.Submit('formAva'" in f.onclick
    assert G.parse_formulario_nome_grupo("<html><body></body></html>") is None


def test_interpretar_alteracao_nome():
    assert G.nome_grupo_na_resposta(resposta_ajax_grupo("Os Fictícios")) == "Os Fictícios"
    ok = G.interpretar_alteracao_nome(resposta_ajax_grupo("Os Fictícios"), "os  fictícios")
    assert ok["confirmado"] is True
    assert G.interpretar_alteracao_nome(resposta_ajax_grupo("Antigo"), "Novo")["confirmado"] is (
        False
    )
    assert G.interpretar_alteracao_nome("<html><body></body></html>", "X")["confirmado"] is None
    erro = '<html><body><ul class="erros"><li>Falhou.</li></ul></body></html>'
    assert G.interpretar_alteracao_nome(erro, "X") == {
        "confirmado": False,
        "mensagens": ["Falhou."],
    }


def test_problemas_nome_grupo():
    form = G.parse_formulario_nome_grupo(ver_grupo_html())
    permitido = P.parse_grupo(ver_grupo_html(permite=True))
    assert G.problemas_nome_grupo(permitido, form, "Novo Nome") == []
    assert "não permitiu" in G.problemas_nome_grupo(P.parse_grupo(ver_grupo_html()), form, "N")[0]
    assert "nenhum grupo" in G.problemas_nome_grupo(None, form, "N")[0]
    assert "55" in G.problemas_nome_grupo(permitido, form, "x" * 56)[0]
    assert "igual" in G.problemas_nome_grupo(permitido, form, " grupo fictício ")[0]
    assert "Informe" in G.problemas_nome_grupo(permitido, form, "  ")[0]


def test_parse_formulario_perfil():
    f = G.parse_formulario_perfil(perfil_html())
    assert f.campo_perfil == f"{F}:perfil" and f.botao == (f"{F}:j_id_jsp_800_301", "Cadastrar")
    assert f.ja_cadastrado is False and f.perfil_html == ""
    f2 = G.parse_formulario_perfil(perfil_html("&lt;p&gt;Gosto de &lt;b&gt;grafos&lt;/b&gt;", "7"))
    assert f2.ja_cadastrado is True and f2.perfil_html == "<p>Gosto de <b>grafos</b>"
    assert G.parse_formulario_perfil(fx.TURMA_VIRTUAL) is None


def test_problemas_perfil():
    f = G.parse_formulario_perfil(perfil_html("&lt;p&gt;Texto antigo&lt;/p&gt;", "7"))
    assert G.problemas_perfil(f, "Texto novo") == []
    assert "obrigatório" in G.problemas_perfil(f, "  ")[0]
    assert "igual" in G.problemas_perfil(f, "texto antigo")[0]
    assert "não exibiu" in G.problemas_perfil(None, "x")[0]


# ----------------------------------------------------------------------------- integração


def _menu(item: str) -> str:
    for itens in fx.MENU_TURMA.values():
        if item in itens:
            return f"formMenu:{itens[item]}"
    raise KeyError(item)


class Rotas:
    def __init__(self, grupo: str | None = None, perfil: str | None = None, **kw):
        self.grupo = grupo or ver_grupo_html(permite=True)
        self.perfil = perfil or perfil_html()
        self.resposta_grupo = kw.get("resposta_grupo")
        self.resposta_perfil = kw.get("resposta_perfil", SUCESSO_PERFIL)
        self.escritas: list[tuple[str, dict, bytes]] = []

    def __call__(self, req: httpx.Request, dados: dict):
        if req.method != "POST":
            return None
        path = req.url.path
        if path == "/sigaa/ava/index.jsf":
            if _menu("Ver Grupo") in dados:
                return httpx.Response(200, html=self.grupo)
            if _menu("Gerenciar Perfil") in dados:
                return httpx.Response(200, html=self.perfil)
        if path in (URL_GRUPO, URL_PERFIL):
            self.escritas.append((path, dados, req.content))
            if path == URL_GRUPO:
                nome = self.resposta_grupo or dados.get("formAva:nome", "")
                return httpx.Response(
                    200, text=resposta_ajax_grupo(nome), headers={"content-type": "text/xml"}
                )
            return httpx.Response(200, html=self.resposta_perfil)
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


async def test_alterar_nome_previa_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await G.alterar_nome_grupo("TST00001", "Os Fictícios")
    assert res["alterado"] is False and res["problemas"] == []
    assert res["previa"]["nome_atual"] == "Grupo Fictício"
    assert res["previa"]["membros"] == ["ALUNA UM", "ALUNO DOIS"]
    assert "NADA foi alterado" in res["aviso"] and rotas.escritas == []
    assert res["token_confirmacao"]


async def test_alterar_nome_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await G.alterar_nome_grupo("TST00001", "Os Fictícios", confirmar=True)
    assert res["alterado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.escritas == []
    # token de outro nome não vale
    previa = await G.alterar_nome_grupo("TST00001", "Outro Nome")
    res = await G.alterar_nome_grupo(
        "TST00001", "Os Fictícios", confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert res["alterado"] is False and rotas.escritas == []


async def test_alterar_nome_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache["grupo:tst00001"] = (0.0, {"velho": True})
    res = await confirmar(G.alterar_nome_grupo, "TST00001", "Os Fictícios")
    assert res["alterado"] is True and res["confirmado_pelo_sigaa"] is True
    ((path, dados, corpo),) = rotas.escritas
    assert path == URL_GRUPO
    assert dados["formAva:nome"] == dados["formAva:idNomeGrupo"] == "Os Fictícios"
    assert dados["formAva:j_id_jsp_1_304"] == "formAva:j_id_jsp_1_304"
    assert dados["AJAXREQUEST"] == "j_id_jsp_1_0" and dados["javax.faces.ViewState"] == "j_id4"
    assert b"Os+Fict%EDcios" in corpo  # ISO-8859-1, como o navegador
    assert "grupo:tst00001" not in app._cache


async def test_alterar_nome_nao_aceito(ambiente):
    ambiente(resposta_grupo="Grupo Fictício")
    res = await confirmar(G.alterar_nome_grupo, "TST00001", "Os Fictícios")
    assert res["alterado"] is False and "manteve" in res["erro"]


async def test_alterar_nome_sem_permissao_recusa(ambiente):
    rotas, _ = ambiente(grupo=ver_grupo_html(permite=False))
    previa = await G.alterar_nome_grupo("TST00001", "Os Fictícios")
    assert "não permitiu" in previa["problemas"][0]
    res = await G.alterar_nome_grupo("TST00001", "Os Fictícios", confirmar=True)
    assert res["alterado"] is False and "não permitiu" in res["erro"]
    assert rotas.escritas == []


async def test_alterar_nome_sem_grupo(ambiente):
    rotas, _ = ambiente(grupo=SEM_GRUPO)
    res = await G.alterar_nome_grupo("TST00001", "X", confirmar=True)
    assert "nenhum grupo" in res["erro"] and rotas.escritas == []


async def test_perfil_turma(ambiente):
    rotas, _ = ambiente(
        perfil=perfil_html("&lt;p&gt;Linha 1&lt;/p&gt;&lt;p&gt;Linha 2&lt;/p&gt;", "7")
    )
    res = await G.perfil_turma("TST00001")
    assert res["disponivel"] and res["ja_cadastrado"] is True
    assert res["perfil"] == "Linha 1\nLinha 2"
    assert [c["campo"] for c in res["campos_editaveis"]] == ["perfil"]
    assert "11111" not in str(res) and "22222" not in str(res)  # ids internos
    assert rotas.escritas == []


async def test_perfil_turma_indisponivel(ambiente):
    ambiente(perfil=fx.TURMA_VIRTUAL)
    res = await G.perfil_turma("TST00001")
    assert res["disponivel"] is False


async def test_atualizar_perfil_previa_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await G.atualizar_perfil_turma("TST00001", "Estudante de computação.")
    assert res["atualizado"] is False and res["problemas"] == []
    assert res["previa"]["perfil_novo"] == "Estudante de computação."
    assert res["previa"]["ja_cadastrado"] is False and rotas.escritas == []
    assert res["token_confirmacao"]


async def test_atualizar_perfil_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await G.atualizar_perfil_turma("TST00001", "Texto", confirmar=True)
    assert res["atualizado"] is False and "token_confirmacao" in res["erro"]
    assert rotas.escritas == []


async def test_atualizar_perfil_confirmado(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        G.atualizar_perfil_turma, "TST00001", "Estudante de computação.\n\nGosto de <grafos>."
    )
    assert res["atualizado"] is True and res["confirmado_pelo_sigaa"] is True
    ((path, dados, corpo),) = rotas.escritas
    assert path == URL_PERFIL
    assert dados[f"{F}:perfil"] == "<p>Estudante de computação.</p><p>Gosto de &lt;grafos&gt;.</p>"
    assert dados[f"{F}:j_id_jsp_800_301"] == "Cadastrar"
    assert f"{F}:j_id_jsp_800_302" not in dados  # o "Cancelar" não vai junto
    assert dados[f"{F}:j_id_jsp_800_296"] == "0" and dados["javax.faces.ViewState"] == "j_id4"
    assert dict(parse_qsl(corpo.decode("ascii"), encoding="iso-8859-1")) == dados


async def test_atualizar_perfil_recusado(ambiente):
    ambiente(resposta_perfil=ERRO_PERFIL)
    res = await confirmar(G.atualizar_perfil_turma, "TST00001", "Texto")
    assert res["atualizado"] is False and "Campo obrigatório" in res["erro"]


async def test_atualizar_perfil_vazio_recusa(ambiente):
    rotas, _ = ambiente()
    res = await G.atualizar_perfil_turma("TST00001", "   ", confirmar=True)
    assert "obrigatório" in res["erro"] and rotas.escritas == []
