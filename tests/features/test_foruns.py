"""Fóruns: parsers (HTML sintético com a estrutura real) e fluxos contra o FakeSigaa.

Todo o conteúdo é fictício. A estrutura do fórum do curso foi copiada da UNIR (v4.19); a dos
fóruns da turma segue os JSPs do SIGAA (``ava/ForumTurma/lista.jsp``, ``ava/Foruns/view.jsp``,
``ava/Foruns/Mensagem/view.jsp``), porque nenhuma turma da conta usada no mapeamento tinha
fórum (veja docs/features/foruns.md).
"""

import re
from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import foruns as F
from sigaa_mcp.parsers import soup_of

from .. import fixtures as fx
from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

AVISO_GLOBAL = """<div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às
22:00 para fins de atualização.</li></ul></div>"""


def _jsf(form: str, chave: str, extra: str = "", duplo: bool = False) -> str:
    chamada = (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{chave}':'{chave}'{extra}}},'');}}return false"
    )
    if duplo:
        return f"var a=function(){{return prevenirDuploClique();}};var b=function(){{{chamada}}};return (a()==false) ? false : b();"
    return chamada


# ----------------------------------------------------------------------------- turma: fixtures

MENU = f"""
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <a href="#" onclick="{_jsf("formMenu", "formMenu:j_id_jsp_9_80")}"><div class="itemMenu">Fóruns</div></a>
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
</form>"""

TURMA = f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{MENU}</body></html>"""


def _linha_forum(n: int, titulo: str, aula: str, desc: str, topicos: int, autor: str) -> str:
    sufixo = "" if n == 0 else f"j_id_{n}"
    aula_html = f"<b>Aula: </b><i>{aula}</i> <br/>" if aula else ""
    return f"""
<tr class="{"even" if n % 2 == 0 else "odd"}">
  <td class="first">
    <a href="#" id="form:btnViewForum{sufixo}" onclick="{_jsf("form", f"form:btnViewForum{sufixo}")}">{titulo}</a>
    <br/>{aula_html}{desc}
  </td>
  <td class="width150">Discussão Geral</td>
  <td class="width150"><a href="#" id="form:btnViewTopicos{sufixo}" onclick="{_jsf("form", f"form:btnViewTopicos{sufixo}")}">{topicos}</a></td>
  <td class="width150"> {autor} </td>
  <td class="width90">01/08/2026</td>
  <td class="width90">05/08/2026</td>
  <td class="width90">----</td>
  <td class="icon"></td>
</tr>"""


LISTA_FORUNS = f"""<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{MENU}
<div id="conteudo">{AVISO_GLOBAL}
<fieldset><legend>Fóruns</legend>
<form id="form" name="form" method="post" action="/sigaa/ava/ForumTurma/lista.jsf"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" /><br/>
<fieldset><legend>Fóruns da Turma </legend>
<table class="listing">
<thead><tr><th>Título</th><th>Tipo</th><th>Tópicos</th><th>Autor(a)</th><th>Criado em</th>
<th>Início</th><th>Fim</th><th></th></tr></thead>
<tbody>
{_linha_forum(0, "Fórum de Dúvidas", "Unidade 1 - Introdução", "Tire suas dúvidas aqui.", 3, "PROFESSORA FICTÍCIA")}
{_linha_forum(1, "Fórum de Dúvidas da Prova", "", "Somente sobre a prova.", 0, "PROFESSORA FICTÍCIA")}
</tbody></table></fieldset>
<fieldset><legend>Fóruns Compartilhados </legend>
<table class="listing">
<thead><tr><th>Título</th><th>Tipo</th><th>Tópicos</th><th>Autor(a)</th><th>Criado em</th></tr></thead>
<tbody>
<tr class="even"><td class="first">
<a href="#" id="form:btnViewForumCompartilhados" onclick="{_jsf("form", "form:btnViewForumCompartilhados")}">Avisos Gerais</a><br/>
</td><td class="width150">Fórum de Notícias</td>
<td class="width150"><a href="#" onclick="{_jsf("form", "form:btnViewTopicosCompartilhados")}">1</a></td>
<td class="width150"> OUTRO DOCENTE </td><td class="width90">02/08/2026</td></tr>
</tbody></table></fieldset>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id11" />
</form></fieldset></div></body></html>"""

LISTA_FORUNS_VAZIA = f"""<html><body>{MENU}<div id="conteudo">{AVISO_GLOBAL}
<fieldset><legend>Fóruns</legend>
<form id="form" name="form" method="post" action="/sigaa/ava/ForumTurma/lista.jsf">
<input type="hidden" name="form" value="form"/><br/>
<p class="empty-listing">Nenhum fórum foi encontrado.</p>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id4"/>
</form></fieldset></div></body></html>"""


def _linha_topico(n: int, titulo: str, autor: str, resp: int, ultimo: str, data: str) -> str:
    sufixo = "" if n == 0 else f"j_id_{n}"
    return f"""
<tr class="{"even" if n % 2 == 0 else "odd"}">
  <td class="first"><a href="#" id="form:btnView{sufixo}" onclick="{_jsf("form", f"form:btnView{sufixo}", duplo=True)}">{titulo}</a></td>
  <td class="width150"> {autor} </td>
  <td class="width150"><a href="#" onclick="{_jsf("form", f"form:btnRespostas{sufixo}", duplo=True)}">{resp}</a></td>
  <td class="width150"><a href="#" onclick="{_jsf("form", f"form:btnViewUltima{sufixo}", duplo=True)}">{ultimo}<br/>
     {data}</a></td>
  <td class="icon"></td>
  <td class="icon"><img src="/sigaa/img/flag_grey.png" title="Tópico não seguido" /></td>
</tr>"""


def _forum_view(topicos: str, botao: bool = True, mensagem: str = "") -> str:
    tabela = (
        f"""<table class="listing"><thead><tr><th>Tópico</th><th>Autor(a)</th>
<th>Respostas</th><th>Última Mensagem</th><th></th><th></th></tr></thead>
<tbody>{topicos}</tbody></table>"""
        if topicos
        else '<p class="empty-listing">Nenhum tópico cadastrado para este fórum.</p>'
    )
    novo = (
        '<input id="form:cmdNovoTopico" type="submit" name="form:cmdNovoTopico" '
        'value="Cadastrar Tópico" onclick="return prevenirDuploClique();" />'
        if botao
        else ""
    )
    return f"""<html><body>{MENU}<div id="conteudo">{mensagem}
<form id="form" name="form" method="post" action="/sigaa/ava/Foruns/view.jsf"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" />
<fieldset><legend>Fórum</legend>
<table class="formAva" style="margin-left:0">
<tr><th>Título:</th><td>Fórum de Dúvidas</td></tr>
<tr><th>Descrição:</th><td class="conteudoMensagemForum"><p>Tire suas dúvidas aqui.</p></td></tr>
<tr><th>Autor(a):</th><td>PROFESSORA FICTÍCIA</td></tr>
<tr><th>Arquivo:</th><td></td></tr>
<tr><th>Monitorar Leitura:</th><td>NÃO</td></tr>
<tr><th>Tipo:</th><td>Discussão Geral</td></tr>
<tr><th>Tópico de Aula:</th><td>Unidade 1 - Introdução</td></tr>
<tr><th>Criado em:</th><td>01/08/2026 10:00</td></tr>
<tr><th>Início:</th><td>05/08/2026</td></tr>
<tr><th>Fim:</th><td>----</td></tr>
</table>
<div class="botoes"><div class="form-actions">{novo}</div>
<div class="other-actions"><input id="form:cmdListar" type="submit" name="form:cmdListar" value=" &lt;&lt; Voltar" /></div></div>
</fieldset>
<ul><li><fieldset><br/>{tabela}</fieldset></li></ul>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id12" />
</form></div></body></html>"""


TOPICOS = (
    _linha_topico(0, "Dúvida", "ALUNA EXEMPLO", 2, "ALUNO TESTE", "12/08/2026 09:15:00")
    + _linha_topico(1, "Dúvida", "ALUNO TESTE", 0, "ALUNO TESTE", "10/08/2026 08:00:00")
    + _linha_topico(
        2, "Lista 1 - exercício 3", "ALUNA EXEMPLO", 4, "PROFESSORA", "15/08/2026 20:30:10"
    )
)
FORUM_VIEW = _forum_view(TOPICOS)


def _resposta(n: int, titulo: str, autor: str, data: str, texto: str, anexo: bool = False) -> str:
    sufixo = "" if n == 0 else f"j_id_{n}"
    link = (
        f"""<a href="#" title="Visualizar Arquivo" onclick="{_jsf("form", f"form:verArquivoResposta{sufixo}", ",'idArquivo':'99'")}"><img src="/sigaa/img/view.gif" />Ver Arquivo Anexo</a>"""
        if anexo
        else ""
    )
    return f"""
<div style="position: relative; margin-left: 10px;"><ul class="show">
<span id="form:comConteudo{sufixo}">
<table style="border: 1px solid #C4D2EB; width: 98%;">
<tr><td align="center" valign="top" rowspan="2" width="10%"><img src="/sigaa/img/no_picture.png"/></td>
<td style="padding: 3px;"><b>{titulo}</b><br/><i> por </i> {autor} </td>
<td align="right"><i>{data}</i></td></tr>
<tr><td valign="top" class="conteudoMensagemForum" colspan="3"><br />
<p style="text-align: justify;">{texto}</p><br />{link}</td></tr>
<tr><td colspan="3"></td></tr>
<tr style="background-color: #C4D2EB;"><td colspan="3" align="right">
<a href="#" onclick="{_jsf("form", f"form:responder{sufixo}", duplo=True)}"> Responder </a></td></tr>
</table></span><br/></ul></div>"""


def _paginacao(pagina: int, total: int, registros: int) -> str:
    voltar = (
        '<img src="/sigaa/img/voltar_des.gif" alt="Voltar" />'
        if pagina == 0
        else '<input type="image" src="/sigaa/img/voltar.gif" name="form:paginacaoForm:j_id_jsp_1_345" title="Voltar" />'
    )
    avancar = (
        '<input type="image" src="/sigaa/img/avancar.gif" name="form:paginacaoForm:j_id_jsp_1_352" title="Avançar" />'
        if pagina < total - 1
        else '<img src="/sigaa/img/avancar_des.gif" alt="Avançar" />'
    )
    opcoes = "".join(
        f'<option value="{i}"{" selected" if i == pagina else ""}>{i + 1}</option>'
        for i in range(total)
    )
    return f"""
<form id="form:paginacaoForm" name="form:paginacaoForm" method="post" action="/sigaa/ava/Foruns/Mensagem/view.jsf">
<input type="hidden" name="form:paginacaoForm" value="form:paginacaoForm" />
<div style="text-align: center;">{voltar}
<select name="form:paginacaoForm:j_id_jsp_1_350" onchange="submit()">{opcoes}</select>
{avancar}<br/><br/><em>{registros} Registro(s) Encontrado(s)</em></div>
</form>"""


def _topico_view(
    respostas: str,
    pagina: int = 0,
    total: int = 1,
    registros: int = 2,
    responder: bool = True,
    ordem: str = "1",
    extra: str = "",
) -> str:
    botao = (
        '<input id="form:cmdResponderNoTopico" type="submit" name="form:cmdResponderNoTopico" '
        'value="Responder Tópico" onclick="return prevenirDuploClique();" />'
        if responder
        else ""
    )
    opcoes = "".join(
        f'<option value="{v}"{" selected" if v == ordem else ""}>{t}</option>'
        for v, t in (
            ("3", "Lista"),
            ("4", "Respostas aninhadas"),
            ("1", "Mais antigas primeiro"),
            ("2", "Mais recentes primeiro"),
        )
    )
    return f"""<html><body>{MENU}<div id="conteudo">{extra}
<form id="form" name="form" method="post" action="/sigaa/ava/Foruns/Mensagem/view.jsf"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" /><br/>
<div align="right"><select id="form:ordem" name="form:ordem" title="Ordem" onchange="submit();">{opcoes}</select></div>
<fieldset><legend>Tópico</legend>
<div class="infoAltRem"><a href="#" id="form:seguirTopico" onclick="{_jsf("form", "form:seguirTopico", ",'addMensagem':'true'", duplo=True)}"><img src="/sigaa/img/flag_green.png" title="Seguir tópico" />Seguir tópico</a></div>
<table class="formAva" style="margin-left:0">
<tr><th>Assunto:</th><td>Lista 1 - exercício 3</td></tr>
<tr><th>Mensagem: </th><td class="conteudoMensagemForum"><p>Alguém conseguiu o item b?</p><p>Tentei de tudo.</p></td></tr>
<tr><th>Autor(a): </th><td>ALUNA EXEMPLO - 2026000001</td></tr>
<tr><th>Arquivo: </th><td></td></tr>
<tr><th>Criado em: </th><td>14/08/2026 18:00:05</td></tr>
</table>
<div class="botoes"><div class="form-actions">{botao}</div>
<div class="other-actions"><input id="form:cmdView" type="submit" name="form:cmdView" value="&lt;&lt; Voltar" /></div></div>
</fieldset>
{respostas}
<br/>{_paginacao(pagina, total, registros)}
<input type="hidden" name="form:showModalOpenedState" value="" />
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id{20 + pagina}" />
</form></div></body></html>"""


RESPOSTAS_P1 = _resposta(
    0,
    "Re: Lista 1 - exercício 3",
    "ALUNO TESTE",
    "14/08/2026 19:10:00",
    "Use a fórmula da página 12.",
    anexo=True,
) + _resposta(
    1,
    "Re: Lista 1 - exercício 3",
    "PROFESSORA FICTÍCIA",
    "15/08/2026 08:00:00",
    "Isso mesmo.<br/>Bom trabalho.",
)
RESPOSTAS_P2 = _resposta(
    0, "Re: Lista 1 - exercício 3", "ALUNO TESTE", "15/08/2026 20:30:10", "Obrigado!"
)
TOPICO_P1 = _topico_view(RESPOSTAS_P1, 0, 2, 3)
TOPICO_P2 = _topico_view(RESPOSTAS_P2, 1, 2, 3)

SEM_CONTEUDO = """
<div style="position: relative; margin-left: 10px;"><ul class="show"><br/>
<span id="form:semConteudo"><table style="width:90%"><tr><td>
<a href="#" id="form:btnView">Re: Lista 1 - exercício 3</a>
<b> por </b> ALUNO TESTE <b> em </b> 14/08/2026 19:10:00
</td></tr></table></span></ul></div>"""
TOPICO_LISTA = _topico_view(SEM_CONTEUDO, 0, 1, 1, ordem="3")

FORM_MENSAGEM = f"""<html><body>{MENU}<div id="conteudo">
<form id="form" name="form" method="post" action="/sigaa/ava/Foruns/Mensagem/form.jsf"
 enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<fieldset><legend>{{legenda}}</legend>
<ul class="form">
<li><label class="required" for="assunto">Assunto:<span class="required">&nbsp;</span></label>
<input id="form:assunto" type="text" name="form:assunto" value="{{assunto}}" size="59" title="Título" /></li>
<li><label class="required" for="mensagem">Mensagem:<span class="required">&nbsp;</span></label>
<textarea id="form:mensagem" name="form:mensagem" cols="20" rows="20" title="Mensagem"></textarea></li>
<li><label for="arquivo">Arquivo: </label><input type="file" id="form:uFile" name="form:uFile" size="50" /></li>
<li><label for="notificar">&nbsp;</label><input id="form:notificar" type="checkbox" name="form:notificar" /> Notificar criação do tópico para a turma?</li>
</ul>
<div class="botoes"><div class="form-actions">
<input id="form:btnSalvar" type="submit" name="form:btnSalvar" value="{{legenda}}" onclick="return prevenirDuploClique();" /></div>
<div class="other-actions"><input id="form:btnVoltar" type="submit" name="form:btnVoltar" value="&lt;&lt; Voltar" />
<input id="form:btnCancelar" type="submit" name="form:btnCancelar" value="Cancelar" /></div></div>
</fieldset>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id30" />
</form></div>
<script type="text/javascript">tinyMCE.init({{mode : "textareas"}});</script>
</body></html>"""
FORM_NOVO_TOPICO = FORM_MENSAGEM.replace("{legenda}", "Cadastrar Tópico").replace("{assunto}", "")
FORM_RESPOSTA = FORM_MENSAGEM.replace("{legenda}", "Responder Tópico").replace(
    "{assunto}", "Re: Lista 1 - exercício 3"
)

SUCESSO = (
    '<div id="painel-erros"><ul class="info"><li>Operação realizada com sucesso!</li></ul></div>'
)
ERRO_VAZIO = '<div id="painel-erros"><ul class="erros"><li>Mensagem: Campo obrigatório não informado.</li></ul></div>'


def campos(req: httpx.Request) -> dict[str, str]:
    """Campos de um POST urlencoded ou multipart (o FakeSigaa só decodifica urlencoded)."""
    tipo = req.headers.get("content-type", "")
    # o cliente envia no charset do SIGAA (ISO-8859-1), como o navegador
    corpo = req.content.decode("iso-8859-1")
    if "multipart" not in tipo:
        return dict(parse_qsl(corpo, keep_blank_values=True, encoding="iso-8859-1"))
    out = {}
    for m in re.finditer(
        r'name="([^"]+)"(?:; filename="[^"]*")?\r\n(?:Content-Type: [^\r]*\r\n)?\r\n(.*?)\r\n--',
        corpo,
        re.DOTALL,
    ):
        out[m.group(1)] = m.group(2)
    return out


class RotasTurma:
    def __init__(self, lista: str = LISTA_FORUNS, resultado: str = "sucesso"):
        self.lista = lista
        self.resultado = resultado
        self.envios: list[tuple[str, dict, str]] = []
        self.postado: list[str] = []

    def __call__(self, req: httpx.Request, _dados: dict):
        if req.method != "POST":
            return None
        path = req.url.path
        d = campos(req)
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in d:
            return httpx.Response(200, text=TURMA)
        if "formMenu:j_id_jsp_9_80" in d:
            return httpx.Response(200, text=self.lista)
        if path == "/sigaa/ava/ForumTurma/lista.jsf":
            assert d["javax.faces.ViewState"] == "j_id11"
            if "form:btnViewForum" in d:
                return httpx.Response(200, text=FORUM_VIEW)
            if "form:btnViewForumj_id_1" in d:
                return httpx.Response(200, text=_forum_view("", botao=False))
            if "form:btnViewForumCompartilhados" in d:
                return httpx.Response(200, text=_forum_view(""))
        if path == "/sigaa/ava/Foruns/view.jsf":
            if "form:btnViewj_id_2" in d:
                return httpx.Response(200, text=TOPICO_P1)
            if "form:btnView" in d:
                return httpx.Response(200, text=TOPICO_LISTA)
            if "form:btnViewj_id_1" in d:
                return httpx.Response(200, text=_topico_view("", registros=0, responder=False))
            if "form:cmdNovoTopico" in d:
                return httpx.Response(200, text=FORM_NOVO_TOPICO)
        if path == "/sigaa/ava/Foruns/Mensagem/view.jsf":
            assert "javax.faces.ViewState" in d, "ViewState perdido (form aninhado)"
            if "form:paginacaoForm:j_id_jsp_1_352.x" in d:
                assert d["javax.faces.ViewState"] == "j_id20"
                return httpx.Response(200, text=TOPICO_P2)
            if d.get("form:ordem") == "1" and "form:cmdResponderNoTopico" not in d:
                return httpx.Response(
                    200,
                    text=_topico_view(
                        RESPOSTAS_P1[:0]
                        + _resposta(
                            0,
                            "Re: Lista 1 - exercício 3",
                            "ALUNO TESTE",
                            "14/08/2026 19:10:00",
                            "Texto completo.",
                        )
                    ),
                )
            if "form:cmdResponderNoTopico" in d:
                return httpx.Response(200, text=FORM_RESPOSTA)
        if path == "/sigaa/ava/Foruns/Mensagem/form.jsf":
            self.envios.append((path, d, req.headers.get("content-type", "")))
            if self.resultado != "sucesso":
                return httpx.Response(
                    200,
                    text=FORM_NOVO_TOPICO.replace(
                        '<div id="conteudo">', '<div id="conteudo">' + ERRO_VAZIO
                    ),
                )
            if d.get("form:btnSalvar") == "Cadastrar Tópico":
                novo = _linha_topico(
                    3, d["form:assunto"], "EU MESMO", 0, "EU MESMO", "16/08/2026 10:00:00"
                )
                return httpx.Response(200, text=_forum_view(TOPICOS + novo, mensagem=SUCESSO))
            texto = re.sub(r"<[^>]+>", " ", d["form:mensagem"])
            nova = _resposta(5, d["form:assunto"], "EU MESMO", "16/08/2026 10:00:00", texto)
            return httpx.Response(
                200, text=_topico_view(RESPOSTAS_P2 + nova, 1, 2, 4, extra=SUCESSO)
            )
        return None


@pytest.fixture
def turma(monkeypatch):
    def criar(**kw):
        rotas = RotasTurma(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


# ----------------------------------------------------------------------------- curso: fixtures


FORUM_BOX = f"""
<div id="forum-curso" class="box-geral borda"><div class="box-cabecalho"><h3>F&#243;rum do curso</h3>
<ul class="acoes">
<li><a id="form:novoTopicoForum" href="#" onclick="{_jsf("form", "form:novoTopicoForum")}">Cadastrar novo t&oacute;pico</a></li>
<li class="separador">|</li>
<li><a id="form:listarTopicosForum" href="#" onclick="{_jsf("form", "form:listarTopicosForum")}">Ver todos os t&oacute;picos</a></li>
</ul></div></div>"""
PORTAL_CURSO = fx.PORTAL.replace("</form>", FORUM_BOX + "</form>")


def _linha_curso(n: int, titulo: str, autor: str, resp: int, data: str, idm: int) -> str:
    sufixo = "" if n == 0 else f"j_id_{n}"
    return f"""
<tr class="{"linhaPar" if n % 2 == 0 else "linhaImpar"}" >
  <td width="50%"><a id="listagem:mostrar{sufixo}" href="#" onclick="{_jsf("listagem", f"listagem:mostrar{sufixo}", f",'idForumMensagem':'{idm}','id':'500'")}">{titulo}</a></td>
  <td class="nomeUsuario"> {autor} </td>
  <td style="text-align: right"> {resp} </td>
  <td style="text-align: center">
      {data}
  </td>
  <td class="icon"></td>
  <td class="icon"><img src="/sigaa/img/flag_grey.png" title="T&oacute;pico n&atilde;o seguido" /></td>
</tr>"""


def _lista_curso(
    linhas: str, pagina: int = 0, paginas: int = 1, total: int = 3, mensagem: str = ""
) -> str:
    opcoes = "".join(
        f'<option value="{i}"{' selected="selected"' if i == pagina else ""}>Pag. {i + 1}</option>'
        for i in range(paginas)
    )
    return f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ufrn-container">{mensagem}
<form id="listagem" name="listagem" method="post" action="/sigaa/graduacao/ForumCurso/listar.jsf" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="listagem" value="listagem" />
<h2><a href='/sigaa/verPortalDiscente.do'>Portal do Discente</a> > F&#211;RUM DO CURSO DE CURSO FICT&#205;CIO </h2>
<div class="descricaoOperacao"><b>Caro Usu&#225;rio,</b>
<p>Este f&#243;rum &#233; destinado para discuss&#245;es relacionadas ao seu curso.</p></div>
<div class="infoAltRem"><a href="#" onclick="{_jsf("listagem", "listagem:j_id_jsp_5_176")}">Cadastrar novo t&oacute;pico</a></div>
<div align="right"><input id="listagem:filtro" type="text" name="listagem:filtro" maxlength="50" size="20" /><input id="listagem:buscar" type="submit" name="listagem:buscar" value="Buscar" /></div>
<table class="listagem">
<caption>Lista dos t&#243;picos ativos</caption>
<thead><tr><th>T&#237;tulo</th><th>Autor</th><th style="text-align: right">Respostas</th>
<th style="text-align: center">&#218;ltima postagem</th><th colspan=31"></th></tr></thead>
<tbody>{linhas}</tbody>
<tfoot><tr><td colspan="21"><center><input id="listagem:voltar" type="submit" name="listagem:voltar" value="&lt;&lt; Voltar" /></center></td></tr></tfoot>
</table>
<div style="text-align: center;">
<select name="listagem:j_id_jsp_5_191" size="1" onchange="submit()">{opcoes}</select>
<br/><br/><em>{total} Registro(s) Encontrado(s)</em></div>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id{40 + pagina}" />
</form></div></body></html>"""


LISTA_CURSO_P1 = _lista_curso(
    _linha_curso(0, "Calouros 2026", "ALUNO VETERANO", 2, "11/12/2026 12:03", 101)
    + _linha_curso(1, "oi", "ALUNA A", 0, "01/12/2026 08:00", 102),
    0,
    2,
    3,
)
LISTA_CURSO_P2 = _lista_curso(_linha_curso(0, "oi", "ALUNO B", 1, "05/05/2025 10:00", 103), 1, 2, 3)


def _msg_curso(data: str, autor: str, mat: str, texto: str, n: int) -> str:
    sufixo = "" if n == 0 else f"j_id_{n}"
    return f"""
<tr class="bg-claro"><td align="center" width="20%">{data}</td>
<td><strong>Postado por:</strong>
    {autor}
     -
     {mat}
</td>
<td align="right">&nbsp;<a id="f:denMensagensTopico{sufixo}" href="#" title="Denunciar Mensagem" onclick="{_jsf("f", f"f:denMensagensTopico{sufixo}")}"><img src="/sigaa/img/despublicar.png"/></a></td></tr>
<tr><td class="text-center bg-super-claro"><img src="/sigaa/img/no_picture.png" width="60" height="80" /></td>
<td colspan="2" valign="top" style="background-color: #FCFCFC;">{texto} </td></tr>"""


def _topico_curso(msgs: str, pagina: int, paginas: int, mensagem: str = "") -> str:
    def nav(id_, img, alt, ativo):
        if ativo:
            return f'<a id="f:{id_}" href="#" onclick="{_jsf("f", f"f:{id_}")}"><img src="/sigaa/img/{img}.gif" alt="{alt}" /></a>'
        return f'<span id="f:{id_}"><img src="/sigaa/img/{img}_des.gif" alt="{alt}" /></span>'

    return f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div class="ufrn-container">{mensagem}
<form id="f" name="f" method="post" action="/sigaa/graduacao/ForumCurso/mostrar.jsf" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="f" value="f" />
<ol class="breadcrumb"><li><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a></li></ol>
<div class="page-header"><h1>Discuss&#227;o sobre Calouros 2026</h1></div>
<div class="infoAltRem"><a id="f:seguirTopico" href="#" onclick="{_jsf("f", "f:seguirTopico", duplo=True)}">Seguir t&#243;pico</a></div>
<table class="formulario" width="100%">{msgs}</table>
<center>{nav("pageFirst", "primeira", "Primeira", pagina > 1)}{nav("pagePrevious", "voltar", "Voltar", pagina > 1)}
{nav("pageNext", "avancar", "Avançar", pagina < paginas)}{nav("pageLast", "ultima", "Última", pagina < paginas)}</center>
<center>P&aacute;gina {pagina} / {paginas}</center><br/>
<table class="subFormulario" width="100%"><caption>Responder T&#243;pico</caption>
<tr><td align="center"><input type="hidden" name="idForumMensagem" value="101"/>
<textarea id="f:mensagem" name="f:mensagem" cols="100" rows="10"></textarea></td></tr>
<tfoot><tr><td><input id="f:postarmensagens" type="submit" name="f:postarmensagens" value="Postar Mensagem" class="btn-primary" /><input id="f:voltarMsg" type="submit" name="f:voltarMsg" value="&lt;&lt; Voltar" /></td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id{60 + pagina}" />
</form></div></body></html>"""


TOPICO_CURSO_P1 = _topico_curso(
    _msg_curso(
        "23/07/2026 01:06:50", "ALUNO VETERANO", "2026000001", "Bem-vindos!<br />Dicas abaixo.", 0
    )
    + _msg_curso("24/07/2026 08:21:35", "ALUNA CALOURA", "2026000002, 2025000009", "Obrigada.", 1),
    1,
    2,
)
TOPICO_CURSO_P2 = _topico_curso(
    _msg_curso("25/07/2026 10:00:00", "ALUNO B", "2026000003", "Valeu contato@exemplo.org", 0), 2, 2
)

NOVO_CURSO = """<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2>Portal do Discente > Novo t&#243;pico para este f&#243;rum</h2>
<form id="form" name="form" method="post" action="/sigaa/graduacao/ForumCurso/novo.jsf" enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<table class="formulario"><caption class="formulario">Novo t&#243;pico</caption>
<tr><th class="required">T&#237;tulo:</th><td><input id="form:titulo" type="text" name="form:titulo" maxlength="100" size="83" /></td></tr>
<tr><th class="required">Conte&#250;do:</th><td><textarea name="form:descricao" id="form:descricao" cols="80" rows="10"></textarea></td></tr>
<tfoot><tr><td colspan="2"><input id="form:cadTopicos" type="submit" name="form:cadTopicos" value="Cadastrar T&oacute;pico" class="btn-primary" /><input id="form:btnVolta" type="submit" name="form:btnVolta" value="&lt;&lt; Voltar" /></td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id70" />
</form></body></html>"""


class RotasCurso:
    def __init__(self, resultado: str = "sucesso", lista_p1: str = LISTA_CURSO_P1):
        self.resultado = resultado
        self.lista_p1 = lista_p1
        self.envios: list[tuple[str, dict, str]] = []

    def __call__(self, req: httpx.Request, _dados: dict):
        path = req.url.path
        if req.method == "GET":
            if path == "/sigaa/portais/discente/beta/discente.jsf":
                return httpx.Response(200, text=PORTAL_CURSO)
            return None
        d = campos(req)
        if path == "/sigaa/portais/discente/beta/discente.jsf":
            if "form:listarTopicosForum" in d:
                return httpx.Response(200, text=self.lista_p1)
            if "form:novoTopicoForum" in d:
                return httpx.Response(200, text=NOVO_CURSO)
        if path == "/sigaa/graduacao/ForumCurso/listar.jsf":
            if d.get("listagem:j_id_jsp_5_191") == "1" and not any(
                k.startswith("listagem:mostrar") for k in d
            ):
                assert d["javax.faces.ViewState"] == "j_id40"
                return httpx.Response(200, text=LISTA_CURSO_P2)
            if "listagem:mostrar" in d:
                assert d["idForumMensagem"] == "101"
                return httpx.Response(200, text=TOPICO_CURSO_P1)
            if "listagem:mostrarj_id_1" in d:
                return httpx.Response(
                    200,
                    text=_topico_curso("", 1, 1).replace(
                        '<table class="formulario" width="100%"></table>',
                        "<i><center>Não possui mensagens.</center></i>",
                    ),
                )
        if path == "/sigaa/graduacao/ForumCurso/mostrar.jsf":
            if "f:pageNext" in d or "f:pageLast" in d:
                return httpx.Response(200, text=TOPICO_CURSO_P2)
            if "f:postarmensagens" in d:
                self.envios.append((path, d, req.headers.get("content-type", "")))
                if self.resultado != "sucesso":
                    return httpx.Response(
                        200,
                        text=TOPICO_CURSO_P1.replace(
                            '<div class="ufrn-container">',
                            '<div class="ufrn-container">' + ERRO_VAZIO,
                        ),
                    )
                return httpx.Response(
                    200,
                    text=_topico_curso(
                        _msg_curso(
                            "16/12/2026 10:00:00", "EU MESMO", "2026000099", d["f:mensagem"], 0
                        ),
                        2,
                        2,
                        mensagem=SUCESSO,
                    ),
                )
        if path == "/sigaa/graduacao/ForumCurso/novo.jsf":
            self.envios.append((path, d, req.headers.get("content-type", "")))
            if self.resultado != "sucesso":
                return httpx.Response(200, text=NOVO_CURSO.replace("<h2>", ERRO_VAZIO + "<h2>"))
            nova = _linha_curso(0, d["form:titulo"], "EU MESMO", 0, "16/12/2026 10:00", 999)
            return httpx.Response(200, text=_lista_curso(nova, mensagem=SUCESSO))
        return None


@pytest.fixture
def curso(monkeypatch):
    def criar(**kw):
        rotas = RotasCurso(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


# ----------------------------------------------------------------------------- unitários


def test_data_iso_e_nome_autor():
    assert F.data_iso("23/07/2026 01:06:50") == "2026-07-23T01:06:50-04:00"
    assert F.data_iso("11/12/2026 12:03") == "2026-12-11T12:03-04:00"
    assert F.data_iso("05/08/2026") == "2026-08-05"
    assert F.data_iso("----") is None and F.data_iso("31/02/2026") is None
    assert F.nome_autor("Postado por: FULANA DE TAL - 2026000001") == "FULANA DE TAL"
    assert F.nome_autor(" por FULANO - 2026000001, 2025000009 ") == "FULANO"
    assert F.nome_autor("FULANO fulano@exemplo.org") == "FULANO"
    assert F.nome_autor("  ") is None


def test_texto_para_html():
    assert F.texto_para_html("a < b\nlinha 2\n\nnovo parágrafo") == (
        "<p>a &lt; b<br />linha 2</p><p>novo parágrafo</p>"
    )


def test_parse_lista_foruns():
    lista = F.parse_lista_foruns(LISTA_FORUNS)
    assert lista.mensagens == []  # aviso global de reinício é ignorado
    foruns = [f for f, _ in lista.foruns]
    assert [f.titulo for f in foruns] == [
        "Fórum de Dúvidas",
        "Fórum de Dúvidas da Prova",
        "Avisos Gerais",
    ]
    f = foruns[0]
    assert (f.numero, f.tipo, f.topicos, f.autor) == (
        1,
        "Discussão Geral",
        3,
        "PROFESSORA FICTÍCIA",
    )
    assert f.aula == "Unidade 1 - Introdução" and f.descricao == "Tire suas dúvidas aqui."
    assert (f.criado_em, f.inicio, f.fim) == ("2026-08-01", "2026-08-05", None)
    assert foruns[1].aula is None and foruns[1].topicos == 0
    assert foruns[2].compartilhado and foruns[2].topicos == 1 and not foruns[0].compartilhado
    assert lista.foruns[0][1]["id"] == "form:btnViewForum"


def test_parse_lista_foruns_vazia_e_layout():
    lista = F.parse_lista_foruns(LISTA_FORUNS_VAZIA)
    assert lista.foruns == [] and lista.mensagens == ["Nenhum fórum foi encontrado."]
    with pytest.raises(SigaaError, match="não reconhecida"):
        F.parse_lista_foruns("<html><body><p>outra</p></body></html>")


def test_parse_forum():
    p = F.parse_forum(FORUM_VIEW)
    assert p.forum.titulo == "Fórum de Dúvidas" and p.forum.autor == "PROFESSORA FICTÍCIA"
    assert p.forum.criado_em == "2026-08-01T10:00-04:00" and p.forum.fim is None
    assert p.forum.aula == "Unidade 1 - Introdução" and p.forum.topicos == 3
    assert p.permite_novo_topico
    t = [t for t, _ in p.topicos]
    assert [x.titulo for x in t] == ["Dúvida", "Dúvida", "Lista 1 - exercício 3"]
    assert (t[2].autor, t[2].respostas) == ("ALUNA EXEMPLO", 4)
    assert t[2].ultima_postagem == "2026-08-15T20:30:10-04:00"
    assert t[2].autor_ultima_postagem == "PROFESSORA"
    vazio = F.parse_forum(_forum_view("", botao=False))
    assert vazio.topicos == [] and not vazio.permite_novo_topico
    assert "Nenhum tópico cadastrado para este fórum." in vazio.mensagens


def test_parse_topico_turma():
    p = F.parse_topico_turma(TOPICO_P1)
    assert p.titulo == "Lista 1 - exercício 3"
    assert p.total_registros == 3 and p.tem_proxima and p.permite_responder
    m = p.mensagens
    assert len(m) == 3
    assert m[0].autor == "ALUNA EXEMPLO"  # sem matrícula
    assert m[0].data == "2026-08-14T18:00:05-04:00"
    assert m[0].texto == "Alguém conseguiu o item b?\nTentei de tudo."
    assert (m[1].autor, m[1].titulo, m[1].anexo) == (
        "ALUNO TESTE",
        "Re: Lista 1 - exercício 3",
        True,
    )
    assert m[1].texto == "Use a fórmula da página 12."
    assert m[2].texto == "Isso mesmo.\nBom trabalho."
    assert not F.parse_topico_turma(TOPICO_P2).tem_proxima


def test_parse_topico_turma_sem_conteudo_e_restrito():
    p = F.parse_topico_turma(TOPICO_LISTA)
    assert p.sem_conteudo
    assert p.mensagens[1].autor == "ALUNO TESTE" and p.mensagens[1].texto == ""
    aviso = (
        '<div class="descricaoOperacao">Para visualizar a discussão deste tópico você deve '
        "primeiro postar uma mensagem.</div>"
    )
    r = F.parse_topico_turma(_topico_view("", extra=aviso))
    assert any("primeiro postar" in a for a in r.avisos)


def test_form_aninhado_mantem_viewstate():
    """Documenta por que o tópico da turma usa html.parser para montar os POSTs."""
    sub = F.submissao(
        F._form_externo(F._botao_avancar(F._soup_formulario(TOPICO_P1))), "https://x/sigaa/"
    )
    assert sub.data["javax.faces.ViewState"] == "j_id20"
    assert sub.data["form:ordem"] == "1"


def test_parse_lista_topicos_curso():
    lista = F.parse_lista_topicos_curso(LISTA_CURSO_P1)
    assert lista.nome == "FÓRUM DO CURSO DE CURSO FICTÍCIO"
    assert lista.descricao.startswith("Este fórum é destinado")
    assert (lista.total, lista.paginas, lista.pagina_atual) == (3, ["0", "1"], "0")
    t = lista.topicos[0][0]
    assert (t.titulo, t.autor, t.respostas) == ("Calouros 2026", "ALUNO VETERANO", 2)
    assert t.ultima_postagem == "2026-12-11T12:03-04:00"
    with pytest.raises(SigaaError):
        F.parse_lista_topicos_curso("<html><body><p>nada</p></body></html>")


def test_parse_topico_curso():
    p = F.parse_topico_curso(TOPICO_CURSO_P1)
    assert p.titulo == "Calouros 2026"
    assert (p.pagina, p.total_paginas, p.tem_proxima, p.permite_responder) == (1, 2, True, True)
    assert [m.autor for m in p.mensagens] == ["ALUNO VETERANO", "ALUNA CALOURA"]
    assert p.mensagens[0].data == "2026-07-23T01:06:50-04:00"
    assert p.mensagens[0].texto == "Bem-vindos!\nDicas abaixo."
    p2 = F.parse_topico_curso(TOPICO_CURSO_P2)
    assert not p2.tem_proxima
    assert "2026000003" not in str(p2.mensagens)


def test_formularios():
    novo = F.formulario_novo_topico(soup_of(NOVO_CURSO))
    assert (novo["campo_titulo"], novo["campo_texto"]) == ("form:titulo", "form:descricao")
    assert novo["botao"] == ("form:cadTopicos", "Cadastrar Tópico") and novo["multipart"]
    turma = F.formulario_novo_topico(soup_of(FORM_RESPOSTA))
    assert turma["campo_arquivo"] == "form:uFile"
    assert turma["titulo_atual"] == "Re: Lista 1 - exercício 3"
    assert turma["botao"] == ("form:btnSalvar", "Responder Tópico")
    _form, campo, botao = F.formulario_resposta_curso(soup_of(TOPICO_CURSO_P1))
    assert campo == "f:mensagem" and botao["name"] == "f:postarmensagens"


def test_interpretar_resultado():
    assert F.interpretar_resultado(SUCESSO)["confirmado"] is True
    r = F.interpretar_resultado(ERRO_VAZIO)
    assert r["confirmado"] is False and "obrigatório" in r["mensagens"][0]
    assert F.interpretar_resultado("<html></html>")["confirmado"] is None


def test_escolher():
    itens = [(t, None) for t, _ in F.parse_forum(FORUM_VIEW).topicos]
    assert F.escolher(itens, "lista 1", "tópico", "")[0].numero == 3
    assert F.escolher(itens, "#2", "tópico", "")[0].autor == "ALUNO TESTE"
    with pytest.raises(SigaaError, match=r"ambíguo.*#1 'Dúvida'.*#2 'Dúvida'"):
        F.escolher(itens, "Dúvida", "tópico", "")
    with pytest.raises(SigaaError, match="não encontrado"):
        F.escolher(itens, "Prova", "tópico", "")
    with pytest.raises(SigaaError, match="Não há tópico #9"):
        F.escolher(itens, "#9", "tópico", "")
    foruns = F.parse_lista_foruns(LISTA_FORUNS).foruns
    # título exato vence o trecho que casaria com dois fóruns
    assert F.escolher(foruns, "fórum de dúvidas", "fórum", "")[0].numero == 1
    with pytest.raises(SigaaError, match="ambíguo"):
        F.escolher(foruns, "dúvidas", "fórum", "")


# ----------------------------------------------------------------------------- integração: turma


async def test_foruns_turma(turma):
    _, fake = turma()
    r = await F.foruns_turma("TST00001")
    assert next(f["titulo"] for f in r["foruns"]) == "Fórum de Dúvidas"
    assert r["foruns"][0]["topicos"] == 3 and r["mensagens"] == []
    n = len(fake.posts)
    assert (await F.foruns_turma("tst00001")) == r  # cache
    assert len(fake.posts) == n


async def test_foruns_turma_vazia(turma):
    turma(lista=LISTA_FORUNS_VAZIA)
    r = await F.foruns_turma("TST00001")
    assert r["foruns"] == [] and r["mensagens"] == ["Nenhum fórum foi encontrado."]
    r = await F.topicos_forum_turma("TST00001", "Dúvidas")
    assert "erro" in r and "não tem fóruns" in r["erro"]


async def test_topicos_forum_turma(turma):
    turma()
    r = await F.topicos_forum_turma("TST00001", "Fórum de Dúvidas")
    assert r["forum"]["titulo"] == "Fórum de Dúvidas" and r["pode_criar_topico"] is True
    assert [t["titulo"] for t in r["topicos"]] == ["Dúvida", "Dúvida", "Lista 1 - exercício 3"]
    r = await F.topicos_forum_turma("TST00001", "#2")
    assert r["topicos"] == [] and r["pode_criar_topico"] is False
    r = await F.topicos_forum_turma("TST00001", "dúvidas")
    assert "erro" in r and "ambíguo" in r["erro"] and "#1" in r["erro"]


async def test_ler_topico_turma_paginas_e_limite(turma):
    _, fake = turma()
    r = await F.ler_topico_turma("TST00001", "#1", "exercício 3")
    assert r["topico"] == "Lista 1 - exercício 3" and r["total"] == 3
    assert [m["autor"] for m in r["mensagens"]] == [
        "ALUNA EXEMPLO",
        "ALUNO TESTE",
        "PROFESSORA FICTÍCIA",
        "ALUNO TESTE",
    ]
    assert r["mensagens"][3]["texto"] == "Obrigado!" and r["truncado"] is False
    assert r["pode_responder"] is True
    # a página 2 foi pedida com o ViewState do form externo (form aninhado de paginação)
    assert any("form:paginacaoForm:j_id_jsp_1_352.x" in d for _, d in fake.posts)

    n = len(fake.posts)
    r = await F.ler_topico_turma("TST00001", "#1", "exercício 3", limite=2)
    assert len(r["mensagens"]) == 2 and r["truncado"] is True
    assert not any("paginacaoForm:j_id_jsp_1_352.x" in d for _, d in fake.posts[n:])


async def test_ler_topico_turma_troca_ordem_sem_conteudo(turma):
    _, fake = turma()
    r = await F.ler_topico_turma("TST00001", "#1", "#1")
    assert r["mensagens"][1]["texto"] == "Texto completo."
    assert fake.posts[-1][1]["form:ordem"] == "1"


async def test_ler_topico_turma_ambiguo_e_vazio(turma):
    turma()
    r = await F.ler_topico_turma("TST00001", "#1", "Dúvida")
    assert "erro" in r and "ambíguo" in r["erro"]
    r = await F.ler_topico_turma("TST00001", "#3", "x")
    assert "erro" in r and "não tem tópicos" in r["erro"]


# ----------------------------------------------------------------------------- integração: curso


async def test_forum_curso_com_paginas(curso):
    _, fake = curso()
    r = await F.forum_curso()
    assert r["forum"] == "FÓRUM DO CURSO DE CURSO FICTÍCIO" and r["total"] == 3
    assert [(t["numero"], t["titulo"]) for t in r["topicos"]] == [
        (1, "Calouros 2026"),
        (2, "oi"),
        (3, "oi"),
    ]
    n = len(fake.posts)
    await F.forum_curso()
    assert len(fake.posts) == n  # cache


async def test_forum_curso_vazio(curso):
    vazia = _lista_curso("", total=0).replace(
        '<table class="listagem">', "<p>Nenhum tópico encontrado no fórum.</p><table>"
    )
    curso(lista_p1=vazia)
    r = await F.forum_curso()
    assert r["topicos"] == []


async def test_ler_topico_curso(curso):
    curso()
    r = await F.ler_topico_curso("calouros")
    assert r["topico"] == "Calouros 2026" and r["paginas"] == 2 and r["truncado"] is False
    assert [m["autor"] for m in r["mensagens"]] == ["ALUNO VETERANO", "ALUNA CALOURA", "ALUNO B"]
    r = await F.ler_topico_curso("calouros", limite=1)
    assert len(r["mensagens"]) == 1 and r["truncado"] is True


async def test_ler_topico_curso_ambiguo_e_sem_mensagens(curso):
    curso()
    r = await F.ler_topico_curso("oi")
    assert "erro" in r and "#2 'oi'" in r["erro"] and "#3 'oi'" in r["erro"]
    r = await F.ler_topico_curso("#2")
    assert r["mensagens"] == [] and "Não possui mensagens." in r["avisos"]


# ----------------------------------------------------------------------------- escrita


async def test_postar_topico_turma_previa_nao_envia(turma):
    rotas, fake = turma()
    r = await F.postar_topico_turma("TST00001", "Fórum de Dúvidas", "Nova dúvida", "Olá")
    assert r["publicado"] is False and r["problemas"] == []
    assert r["previa"]["forum"] == "Fórum de Dúvidas" and r["previa"]["aceita_novos_topicos"]
    assert "PÚBLICA" in r["aviso"] and "confirmar=true" in r["aviso"]
    assert rotas.envios == []
    assert not any("form:cmdNovoTopico" in d for _, d in fake.posts)


async def test_postar_topico_turma_confirmado(turma):
    rotas, _ = turma()
    app._cache["foruns:turma:tst00001"] = (0.0, "velho")
    r = await confirmar(
        F.postar_topico_turma, "TST00001", "Fórum de Dúvidas", "Nova dúvida", "Linha 1\nLinha <2>"
    )
    assert r["publicado"] is True and r["confirmado_pelo_sigaa"] is True and r["visivel"] is True
    _path, d, tipo = rotas.envios[0]
    assert tipo.startswith("multipart/form-data")
    assert d["form:assunto"] == "Nova dúvida"
    assert d["form:mensagem"] == "<p>Linha 1<br />Linha &lt;2&gt;</p>"
    assert d["form:btnSalvar"] == "Cadastrar Tópico" and d["javax.faces.ViewState"] == "j_id30"
    assert "form:btnCancelar" not in d and "form:notificar" not in d
    assert "foruns:turma:tst00001" not in app._cache


async def test_postar_topico_turma_recusas(turma):
    rotas, _ = turma()
    r = await F.postar_topico_turma("TST00001", "#2", "T", "x", confirmar=True)
    assert "erro" in r and "não aceita novos tópicos" in r["erro"] and rotas.envios == []
    r = await F.postar_topico_turma("TST00001", "#1", " ", "", confirmar=True)
    assert "erro" in r and "título está vazio" in r["erro"] and rotas.envios == []
    r = await F.postar_topico_turma("TST00001", "#1", "x" * 101, "ok")
    assert "100 caracteres" in r["problemas"][0]
    rotas, _ = turma(resultado="erro")
    r = await confirmar(F.postar_topico_turma, "TST00001", "#1", "T", "x")
    assert r["publicado"] is False and "recusou" in r["erro"] and len(rotas.envios) == 1


async def test_responder_topico_turma(turma):
    rotas, _ = turma()
    r = await F.responder_topico_turma("TST00001", "#1", "exercício 3", "Valeu!")
    assert r["publicado"] is False and r["previa"]["topico"] == "Lista 1 - exercício 3"
    assert r["previa"]["aceita_respostas"] is True and rotas.envios == []
    r = await confirmar(F.responder_topico_turma, "TST00001", "#1", "exercício 3", "Valeu!")
    assert r["publicado"] is True and r["visivel"] is True
    _, d, tipo = rotas.envios[0]
    assert tipo.startswith("multipart/form-data")
    assert d["form:assunto"] == "Re: Lista 1 - exercício 3"  # assunto sugerido pelo SIGAA
    assert d["form:mensagem"] == "<p>Valeu!</p>" and d["form:btnSalvar"] == "Responder Tópico"


async def test_responder_topico_turma_sem_permissao(turma):
    rotas, _ = turma()
    r = await F.responder_topico_turma("TST00001", "#1", "#2", "oi", confirmar=True)
    assert "erro" in r and "não aceita respostas" in r["erro"] and rotas.envios == []


async def test_postar_topico_curso(curso):
    rotas, fake = curso()
    r = await F.postar_topico_curso("Grupo de estudos", "Quem topa?")
    assert r["publicado"] is False and "alunos do curso" in r["aviso"]
    assert rotas.envios == [] and fake.posts == []  # prévia não navega
    r = await confirmar(F.postar_topico_curso, "Grupo de estudos", "Quem topa?\nSábado.")
    assert r["publicado"] is True and r["visivel"] is True
    path, d, tipo = rotas.envios[0]
    assert path.endswith("/novo.jsf") and tipo.startswith("multipart/form-data")
    assert (d["form:titulo"], d["form:descricao"]) == ("Grupo de estudos", "Quem topa?\nSábado.")
    assert d["form:cadTopicos"] == "Cadastrar Tópico" and "form:btnVolta" not in d


async def test_postar_topico_curso_recusado(curso):
    _rotas, _ = curso(resultado="erro")
    r = await confirmar(F.postar_topico_curso, "T", "x")
    assert r["publicado"] is False and "recusou" in r["erro"]


async def test_responder_topico_curso(curso):
    rotas, _ = curso()
    r = await F.responder_topico_curso("Calouros", "Bem-vindos também!")
    assert r["publicado"] is False and r["previa"]["topico"] == "Calouros 2026"
    assert rotas.envios == []
    r = await confirmar(F.responder_topico_curso, "Calouros", "Bem-vindos também!")
    assert r["publicado"] is True and r["visivel"] is True and r["confirmado_pelo_sigaa"]
    _, d, tipo = rotas.envios[0]
    assert "urlencoded" in tipo
    assert d["f:mensagem"] == "Bem-vindos também!" and d["idForumMensagem"] == "101"
    assert d["f:postarmensagens"] == "Postar Mensagem" and "f:voltarMsg" not in d


async def test_responder_topico_curso_recusas(curso):
    rotas, _ = curso()
    r = await F.responder_topico_curso("Calouros", "   ", confirmar=True)
    assert "erro" in r and "texto está vazio" in r["erro"] and rotas.envios == []
    rotas, _ = curso(resultado="erro")
    r = await confirmar(F.responder_topico_curso, "Calouros", "oi")
    assert r["publicado"] is False and "recusou" in r["erro"]


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    for nome in (
        "foruns_turma",
        "topicos_forum_turma",
        "ler_topico_turma",
        "forum_curso",
        "ler_topico_curso",
    ):
        assert tools[nome].annotations.read_only_hint is True
        assert tools[nome].description
    for nome in (
        "postar_topico_turma",
        "responder_topico_turma",
        "postar_topico_curso",
        "responder_topico_curso",
    ):
        t = tools[nome]
        assert t.annotations.read_only_hint is False and t.annotations.idempotent_hint is False
        assert "confirmar" in t.input_schema["properties"]
        assert "confirmar=true" in t.description


async def test_escrita_sem_token_nao_publica_e_timeout_e_incerto(curso):
    rotas, fake = curso()
    r = await F.postar_topico_curso("Grupo de estudos", "Quem topa?", confirmar=True)
    assert r["publicado"] is False and "token_confirmacao" in r["erro"] and fake.posts == []
    previa = await F.postar_topico_curso("Grupo de estudos", "Quem topa?")
    r = await F.postar_topico_curso(
        "Grupo de estudos",
        "Outro texto",
        confirmar=True,
        token_confirmacao=previa["token_confirmacao"],
    )
    assert r["publicado"] is False and "não corresponde" in r["erro"] and rotas.envios == []

    def lento(req, dados):
        if (
            req.url.path.endswith("/novo.jsf")
            and req.method == "POST"
            and req.headers.get("content-type", "").startswith("multipart/")
        ):
            raise httpx.ReadTimeout("lento", request=req)

    fake.rotas.insert(0, lento)
    r = await confirmar(F.postar_topico_curso, "Grupo de estudos", "Quem topa?")
    assert r["publicado"] is None and r["resultado_incerto"] is True
    assert "forum_curso(atualizar=true)" in r["erro"] and "NÃO repita" in r["erro"]


async def test_turma_com_periodo(turma):
    turma()
    r = await F.foruns_turma("TST00001", periodo="2026.2")
    assert r["foruns"]
