"""Caixa Postal: busca de destinatários, perfil e envio (HTML sintético + FakeSigaa).

O envio de verdade só é exercitado aqui, contra o SIGAA falso.
"""

import json
import re
import unicodedata

import httpx
import pytest

from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import caixa_postal as cp

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client
from .test_caixa_postal import ENTRADA, SAIDA, Rotas, _msg, caixa_html

# Pessoas fictícias (nome, login). Os logins NUNCA podem aparecer no retorno das ferramentas.
PESSOAS = [
    ("MARIA DA SILVA", "11111111111"),
    ("MARIA DA SILVA", "22222222222"),
    ("JOÃO HENRIQUE VALENTE DO CAMPO", "33333333333"),
    ("JOÃO HENRIQUE SOUZA", "44444444444"),
    ("ANA LIMA PROFESSORA", "ana.lima"),
    ("CARLOS ALUNO EXEMPLO", "55555555555"),
    ("PEDRO ALVES DO CAMPO", "66666666666"),
    ("JOÃO PEDRO DO CAMPO NETO", "77777777777"),
    ("ANA D'ÁVILA RAMOS", "88888888888"),
]
LOGINS = [login for _, login in PESSOAS]
#: nome sem acento como o SIGAA guarda (quando difere do nome exibido, ex.: sem apóstrofo)
NOME_ASCII = {"88888888888": "ana davila ramos"}


def _like_sigaa(consulta: str, nome_ascii: str) -> bool:
    """``nome_ascii LIKE '<consulta>%'`` (``%`` = qualquer trecho, ``_`` = um caractere)."""
    rx = "".join(".*" if c == "%" else "." if c == "_" else re.escape(c) for c in consulta)
    return re.fullmatch(rx + ".*", nome_ascii, re.DOTALL) is not None


def _ascii(nome: str) -> str:
    sem = unicodedata.normalize("NFKD", nome)
    return "".join(c for c in sem if not unicodedata.combining(c)).lower()


SCRIPT_SUGESTAO = (
    "Richfaces.onAvailable('form:usuarioAuto', function() { new RichFaces.Suggestion('form',"
    "'form:usuarioAuto','form:suggestion',{'minChars':'3','onselect':function(suggestion,event)"
    "{A4J.AJAX.Submit('form',event,{'similarityGroupingId':'form:suggestion:j_id_jsp_7_12',"
    "'parameters':{'form:suggestion:j_id_jsp_7_12':'form:suggestion:j_id_jsp_7_12'} ,"
    "'containerId':'j_id_jsp_7_0'} )},'similarityGroupingId':'form:suggestion','parameters':"
    "{'form:suggestion':'form:suggestion','ajaxSingle':'form:suggestion'} ,"
    "'containerId':'j_id_jsp_7_0'} );});"
)

COMPOR = f"""<html><body><div id="container">
<form id="form" name="form" method="post" action="/cxpostal/envia_mensagem.jsf"
      enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<div id="pastas" class="pastas"><ul>
 <li><a id="form:entrada" href="#" title="Caixa de Entrada" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:entrada':'form:entrada'}},'');}}return false"><img src="/shared/img/caixa_postal/bt_inbox.png" /></a></li>
</ul></div>
<table class="formulario"><caption>Enviar Mensagem</caption>
 <tr><td class="obrigatorio">Para:</td><td>
  <input id="form:usuarioAuto" type="text" name="form:usuarioAuto" />
  <div id="form:suggestion" class="rich-sb-common-container"><table id="form:suggestion:suggest">
   <tbody><tr style="display:none;"><td></td></tr></tbody></table></div>
  <div id="form:suggestion_script" style="display:none;"><script type="text/javascript">{SCRIPT_SUGESTAO}</script></div>
  <input type="hidden" autocomplete="off" id="form:suggestion_selection"
    name="form:suggestion_selection" />
  <a href="#" id="form:addDestinatario" name="form:addDestinatario" onclick="A4J.AJAX.Submit('form',event,{{'similarityGroupingId':'form:addDestinatario','parameters':{{'form:addDestinatario':'form:addDestinatario'}} ,'containerId':'j_id_jsp_7_0'}} );return false;" title="Adicionar Destinat&aacute;rio"><img src="/cxpostal/img/adiciona.gif" /></a>
 </td></tr>
 <tr><td></td><td><span id="form:tabDestinatarios"><table class="subformulario"></table></span></td></tr>
 <tr><td class="obrigatorio">Assunto:</td><td><input id="form:assunto" type="text" name="form:assunto" /></td></tr>
</table>
<textarea id="form:texto" name="form:texto"></textarea>
<input id="form:nome" type="text" name="form:nome" maxlength="100" />
<input type="file" id="form:arquivo2" name="form:arquivo2" />
<input type="submit" name="form:j_id_jsp_7_24" value="Anexar Arquivo" />
<input id="form:confLeitura" type="checkbox" name="form:confLeitura" title="confirmaResposta" />
<input id="form:enviarEmail" type="checkbox" name="form:enviarEmail" checked="checked" title="enviarEmail" />
<input id="form:btnBotaoCancelar" type="submit" name="form:btnBotaoCancelar" value="Enviar" />
<input id="form:btnBotaoVoltar" type="submit" name="form:btnBotaoVoltar" value="Cancelar" />
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id2" />
</form></div></body></html>"""


def _xml(corpo: str) -> str:
    return (
        '<?xml version="1.0"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><head></head><body>'
        f'<div id="container">{corpo}<span id="ajax-view-state"><input type="hidden" '
        'name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id2" /></span>'
        '<meta name="Ajax-Response" content="true" /></div></body></html>'
    )


def sugestoes_xml(pessoas: list[tuple[str, str]]) -> str:
    linhas = "".join(
        f'<tr class="rich-sb-int richfaces_suggestionEntry"><td style="display: none;">'
        f'{n} ({login})</td><td class="rich-sb-cell-padding" nowrap="nowrap">{n} ({login})'
        "</td></tr>"
        for n, login in pessoas
    )
    return _xml(
        '<table border="0" class="rich-sb-int-decor-table" id="form:suggestion:suggest">'
        f"<tbody>{linhas}</tbody></table>"
    )


def adicionados_xml(valores: list[str]) -> str:
    linhas = "".join(
        f'<tr class="linhaImpar"><td>{v}</td><td><a href="#" id="form:tabDestRem" '
        f'title="Remover Destinatário"><img src="/cxpostal/img/exclusao.gif"/></a></td></tr>'
        for v in valores
    )
    return _xml(
        '<input id="form:usuarioAuto" type="text" name="form:usuarioAuto" />'
        '<span id="form:tabDestinatarios"><table class="subformulario"><tbody>'
        f"{linhas}</tbody></table></span>"
    )


def _norm(t: str) -> str:
    return cp._norm(t)


def _multipart(req: httpx.Request) -> dict[str, str]:
    corpo = req.content.decode("iso-8859-1")  # charset do SIGAA
    return {
        m.group(1): m.group(2)
        for m in re.finditer(
            r'name="([^"]+)"(?:; filename="[^"]*")?\r\n(?:Content-Type: [^\r\n]*\r\n)?\r\n'
            r"(.*?)\r\n--",
            corpo,
            re.DOTALL,
        )
    }


class RotasEnvio(Rotas):
    """Caixa Postal + formulário de envio (suggestionbox A4J) + Participantes das turmas."""

    def __init__(self, *a, recusar: bool = False, respostas_velhas: int = 0, **kw):
        super().__init__(*a, **kw)
        self.recusar = recusar
        self.respostas_velhas = respostas_velhas
        self.ultima_consulta: list[tuple[str, str]] = []
        self.consultas: list[str] = []
        self.selecoes: list[str] = []
        self.adicionados: list[str] = []
        self.envios: list[dict[str, str]] = []
        self.turma = None
        self.participantes_abertos = 0
        self.perfis_abertos: list[str] = []

    def _sugerir(self, q: str) -> list[tuple[str, str]]:
        # comportamento medido no SIGAA real (15/12/2026): LIKE '<q>%' sobre o nome sem
        # acento. Consulta com acento não acha ninguém ("joão henrique" -> 0), sem % casa
        # com o INÍCIO do nome ("valente do campo" -> 0) e % funciona como no SQL
        # ("%valente do campo", "joao%campo")
        if not q.isascii():
            return []
        return [
            (n, login) for n, login in PESSOAS if _like_sigaa(q, NOME_ASCII.get(login, _ascii(n)))
        ]

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "POST" and path.endswith("/discente.jsf") and "frontEndIdTurma" in dados:
            self.turma = dados["frontEndIdTurma"]
            return httpx.Response(200, text=TURMA)
        if req.method == "POST" and path == "/sigaa/ava/participantes.jsf":
            assert dados["AJAXREQUEST"] == "f:j_id_jsp_1_308"
            self.perfis_abertos.append(dados["idPessoa"])
            return httpx.Response(200, text=MODAL_PERFIL)
        if req.method == "POST" and "formMenu:participantes" in dados:
            self.participantes_abertos += 1
            return httpx.Response(200, text=PARTICIPANTES[self.turma])
        if req.method == "POST" and path == "/cxpostal/caixa_postal.jsf" and "form:cmdMsg" in dados:
            self.adicionados = []
            return httpx.Response(200, text=COMPOR)
        if req.method == "POST" and path == "/cxpostal/envia_mensagem.jsf":
            if "multipart/form-data" in req.headers.get("content-type", ""):
                return self._envio(_multipart(req))
            return self._ajax(dados)
        return super().__call__(req, dados)

    def _ajax(self, dados: dict) -> httpx.Response:
        assert dados["AJAXREQUEST"] == "j_id_jsp_7_0"
        assert "form:btnBotaoCancelar" not in dados  # AJAX nunca leva o botão Enviar
        if dados.get("ajaxSingle") == "form:suggestion":
            q = dados["inputvalue"]
            assert dados["form:usuarioAuto"] == q
            self.consultas.append(q)
            if self.respostas_velhas:
                self.respostas_velhas -= 1
                return httpx.Response(200, text=sugestoes_xml([PESSOAS[5]]))
            self.ultima_consulta = self._sugerir(q)
            return httpx.Response(200, text=sugestoes_xml(self.ultima_consulta))
        if "form:suggestion:j_id_jsp_7_12" in dados:
            n, login = self.ultima_consulta[int(dados["form:suggestion_selection"])]
            assert dados["form:usuarioAuto"] == f"{n} ({login})"
            self.selecoes.append(login)
            return httpx.Response(200, text=_xml(""))
        if "form:addDestinatario" in dados:
            if dados["form:usuarioAuto"] not in self.adicionados:
                self.adicionados.append(dados["form:usuarioAuto"])
            return httpx.Response(200, text=adicionados_xml(self.adicionados))
        raise AssertionError(f"AJAX inesperado: {sorted(dados)}")

    def _envio(self, campos: dict[str, str]) -> httpx.Response:
        assert campos["form:btnBotaoCancelar"] == "Enviar"
        assert "form:btnBotaoVoltar" not in campos
        assert campos["javax.faces.ViewState"] == "j_id2"
        self.envios.append(campos | {"_destinatarios": list(self.adicionados)})
        if self.recusar:
            erro = '<ul class="erros"><li>Assunto: Campo obrigatório não informado.</li></ul>'
            return httpx.Response(200, text=COMPOR.replace('<div id="container">', erro))
        self.pastas["saida"].insert(0, _msg("999", campos["form:assunto"], unidade="X (1)"))
        self.pasta = "entrada"
        ok = '<div id="conteudo"><ul class="info"><li>Mensagem enviada com sucesso!</li></ul>'
        html = caixa_html(self.pastas["entrada"]).replace('<div id="conteudo">', ok, 1)
        return httpx.Response(200, text=html)


TURMA = """<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
<input type="hidden" name="formMenu" value="formMenu">
<input type="hidden" name="javax.faces.ViewState" value="j_id5">
<div class="itemMenu"><a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('formMenu'),{'formMenu:participantes':'formMenu:participantes'},'');}return false">Participantes</a></div>
</form></body></html>"""


def _docente(nome: str, login: str) -> str:
    return f"""<tr class="odd"><td align="center" width="72">
<img height="75" src="/shared/verFoto?idFoto=1&amp;key=abc" width="60"/></td>
<td valign="top"><img src="/sigaa/img/portal_turma/offline.png" title="Usuário Off-Line no SIGAA"/>
<strong><a href="/sigaa/public/RedirectDocente?login=/{login}" target="_blank"
 title="Acesse a página pública deste docente">{nome}</a></strong><br/>
Departamento: <em>DEPARTAMENTO DE EXEMPLO</em><br/>Formação: <em>DOUTORADO</em><br/></td>
<td width="20"><a class="naoImprimir" href="javascript://nop/"
 onclick="Mensagem.show(1, '{login}','TST00001 - Disciplina - Turma: 01',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td></tr>"""


def _discente(nome: str, login: str) -> str:
    return f"""<td width="47"><img height="60" src="/sigaa/img/no_picture.png" width="48"/></td>
<td valign="top"><img src="/sigaa/img/portal_turma/offline.png" title="Usuário Off-Line no SIGAA"/>
<strong>{nome} <a class="naoImprimir" href="#" id="f:j_id_jsp_1_309" onclick="A4J.AJAX.Submit('f',event,{{'oncomplete':function(request,event,data){{document.getElementById('bVisualizarPerfil').click();}},'similarityGroupingId':'f:j_id_jsp_1_309','parameters':{{'idPessoa':900001,'f:j_id_jsp_1_309':'f:j_id_jsp_1_309'}} ,'containerId':'f:j_id_jsp_1_308'}} );return false;" title="Visualizar Perfil"><img alt="(Perfil)" src="/sigaa/img/comprovante.png" title="Visualizar Perfil"/></a></strong><br/>
Curso: <em>CIÊNCIA DA COMPUTAÇÃO</em><br/>Matrícula: <em>2026000001</em><br/></td>
<td width="20"><a class="naoImprimir" href="javascript://nop/"
 onclick="Mensagem.show(1, '{login}',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png" title="Enviar Mensagem"/></a></td>"""


def participantes_html(docente: tuple[str, str], discentes: list[tuple[str, str]]) -> str:
    alunos = "".join(_discente(n, login) for n, login in discentes)
    return f"""<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo"><form action="/sigaa/ava/participantes.jsf" id="f" method="post" name="f">
<fieldset><legend>Docentes (1)</legend></fieldset>
<table class="participantes">{_docente(*docente)}</table>
<fieldset><legend>Discentes ({len(discentes)})</legend></fieldset>
<table class="participantes"><tr><td class="subFormulario" colspan="8"></td></tr>
<tr class="odd">{alunos}</tr></table></form></div></body></html>"""


PARTICIPANTES = {
    "AAAA1111": participantes_html(PESSOAS[4], [PESSOAS[5], PESSOAS[0]]),
    "BBBB2222": participantes_html(PESSOAS[4], [PESSOAS[5]]),
}


MODAL_PERFIL = _xml(
    """<span id="basePanelPerfil"><span id="j_id_jsp_1_17"><div><table><tbody><tr>
<td><img height="60" src="/sigaa/img/no_picture.png" width="48"/></td>
<td><span style="font-weight:bold;">CARLOS ALUNO EXEMPLO</span><h1>Aluno de Graduação</h1>
<strong style="font-weight:bold;">Curso:</strong><em>CIÊNCIA DA COMPUTAÇÃO</em><br/>
<strong style="font-weight:bold;">Matrícula:</strong><em>2026000001</em><br/>
<h1 style="background:#DFE8F6;">Perfil</h1>
<strong style="font-weight:bold;">Descrição:</strong><em>Gosto de algoritmos.</em><br/>
<strong style="font-weight:bold;">Lattes:</strong><em>http://lattes.cnpq.br/000<br/></em></td>
<td><span><a href="javascript://nop/" onclick="Mensagem.show(1, '55555555555',null,'false');">
<img alt="Enviar Mensagem" src="/sigaa/img/email_go.png"/></a></span></td>
</tr></tbody></table></div></span></span>"""
)


@pytest.fixture(autouse=True)
def _limpa_estado():
    cp._REFS.clear()
    cp._PARTICIPANTES.clear()
    yield
    cp._REFS.clear()
    cp._PARTICIPANTES.clear()


def _sem_logins(obj) -> None:
    texto = json.dumps(obj, ensure_ascii=False)
    for login in LOGINS:
        assert login not in texto, "login/CPF de terceiro vazou no retorno"


def _cliente(**kw):
    rotas = RotasEnvio(ENTRADA, SAIDA, **kw)
    fake = FakeSigaa(rotas=[rotas])
    return rotas, fake, make_client(fake)


# --------------------------------------------------------------------------- unitários


def test_parse_sugestoes():
    itens = cp.parse_sugestoes(sugestoes_xml(PESSOAS[:3]))
    assert [d.nome for d in itens] == [n for n, _ in PESSOAS[:3]]
    assert itens[0].valor == "MARIA DA SILVA (11111111111)"
    assert itens[0].ref != itens[1].ref  # homônimos têm refs diferentes
    assert all(re.fullmatch(r"[0-9a-f]{10}", d.ref) for d in itens)
    assert cp.parse_sugestoes(_xml("")) == []


def test_parse_composicao():
    comp = cp.parse_composicao(COMPOR, "https://sigaa.unir.br/cxpostal/caixa_postal.jsf")
    assert comp.url == "https://sigaa.unir.br/cxpostal/envia_mensagem.jsf"
    assert comp.container == "j_id_jsp_7_0"
    assert comp.param_selecao == "form:suggestion:j_id_jsp_7_12"
    assert comp.botao_enviar == "form:btnBotaoCancelar"  # o nome engana: o valor é "Enviar"
    assert comp.campos["form:enviarEmail"] == "on"
    assert "form:confLeitura" not in comp.campos
    with pytest.raises(SigaaError, match="não reconhecido"):
        cp.parse_composicao(caixa_html([]), "https://x/")


def test_parse_participantes():
    ps = cp.parse_participantes(PARTICIPANTES["AAAA1111"])
    assert [(p.nome, p.vinculo) for p in ps] == [
        ("ANA LIMA PROFESSORA", "docente"),
        ("CARLOS ALUNO EXEMPLO", "discente"),
        ("MARIA DA SILVA", "discente"),
    ]
    doc, aluno = ps[0], ps[1]
    assert doc.departamento == "DEPARTAMENTO DE EXEMPLO" and doc.formacao == "DOUTORADO"
    assert doc.tem_foto is True and doc.pagina_publica is True and doc.login == "ana.lima"
    assert aluno.curso == "CIÊNCIA DA COMPUTAÇÃO" and aluno.tem_foto is False
    assert aluno.login == "55555555555"
    assert "matricula" not in cp.to_dict(aluno)


def test_parse_modal_perfil_e_a4j():
    m = cp.parse_modal_perfil(MODAL_PERFIL)
    assert m == {
        "tipo": "Aluno de Graduação",
        "curso": "CIÊNCIA DA COMPUTAÇÃO",
        "descricao": "Gosto de algoritmos.",
        "lattes": "http://lattes.cnpq.br/000",
    }
    assert cp.parse_modal_perfil(_xml("")) is None
    soup = cp.soup_of(PARTICIPANTES["AAAA1111"])
    link = soup.find("a", title="Visualizar Perfil")
    sub = cp.a4j_submission(soup, link["onclick"], "https://sigaa.unir.br/sigaa/ava/index.jsf")
    assert sub.url == "https://sigaa.unir.br/sigaa/ava/participantes.jsf"
    assert sub.data["AJAXREQUEST"] == "f:j_id_jsp_1_308"
    assert sub.data["idPessoa"] == "900001"
    assert sub.data["f:j_id_jsp_1_309"] == "f:j_id_jsp_1_309"
    assert cp.a4j_submission(soup, "jsfcljs(...)", "https://x/") is None


def test_texto_para_html():
    assert cp.texto_para_html("Olá <prof>,\nlinha 2\n\n\nAtt.") == (
        "<p>Olá &lt;prof&gt;,<br />linha 2</p><p>Att.</p>"
    )


def test_interpretar_envio():
    assert cp.interpretar_envio('<ul class="info"><li>Mensagem enviada com sucesso!</li></ul>')[
        "confirmado"
    ]
    assert cp.interpretar_envio('<ul class="erros"><li>Erro X</li></ul>')["confirmado"] is False
    assert cp.interpretar_envio("<p>?</p>")["confirmado"] is None


# --------------------------------------------------------------------------- integração


async def test_buscar_destinatarios_sem_expor_login():
    rotas, _, c = _cliente()
    r = await cp.buscar(c, "maria")
    assert r["total"] == 2
    assert [d["nome"] for d in r["destinatarios"]] == ["MARIA DA SILVA"] * 2
    assert any("homônimos" in a for a in r["avisos"])
    assert all(d["vinculo"] is None for d in r["destinatarios"])
    assert rotas.consultas == ["maria"]
    assert rotas.envios == [] and rotas.adicionados == []
    _sem_logins(r)
    await c.aclose()


async def test_buscar_envia_consulta_sem_acento():
    rotas, _, c = _cliente()
    r = await cp.buscar(c, "João Henrique")
    assert rotas.consultas == ["joao henrique"]
    assert sorted(d["nome"] for d in r["destinatarios"]) == [
        "JOÃO HENRIQUE SOUZA",
        "JOÃO HENRIQUE VALENTE DO CAMPO",
    ]
    r = await cp.buscar(c, "joão henrique valente do campo")
    assert [d["nome"] for d in r["destinatarios"]] == ["JOÃO HENRIQUE VALENTE DO CAMPO"]
    await c.aclose()


def test_texto_consulta_e_casa_like():
    assert cp.texto_consulta("  %João   Henrique% ") == "%joao henrique%"
    assert cp.consulta_curinga("Valente, Campo") == "%valente%campo"
    nome = "JOÃO HENRIQUE VALENTE DO CAMPO"
    assert cp.casa_like(nome, "joao henrique")  # início do nome
    assert cp.casa_like(nome, "João Henrique")  # acento/caixa indiferentes
    assert not cp.casa_like(nome, "valente do campo")  # sem % só o início
    assert cp.casa_like(nome, "%valente do campo")
    assert cp.casa_like(nome, "joao%campo")
    assert cp.casa_like(nome, "%henrique valente")
    assert cp.casa_like(nome, "joao h_nrique")
    assert not cp.casa_like(nome, "joao%souza")
    assert not cp.casa_like(nome, "%campo%valente")  # a ordem dos trechos importa
    assert cp.casa_like("ANA D'ÁVILA RAMOS", "ana davila")  # pontuação ignorada


async def test_buscar_sem_prefixo_repete_com_curinga_e_filtra():
    rotas, _, c = _cliente()
    # "joao henrique campo" não é início de nenhum nome: repete com % entre as palavras
    r = await cp.buscar(c, "joão henrique campo")
    assert rotas.consultas == ["joao henrique campo", "%joao%henrique%campo"]
    assert r["consultas_sigaa"] == rotas.consultas
    assert [d["nome"] for d in r["destinatarios"]] == ["JOÃO HENRIQUE VALENTE DO CAMPO"]
    # sobrenomes do meio, sem %: "valente campo" -> "%valente%campo"
    rotas.consultas.clear()
    r = await cp.buscar(c, "valente do campo")
    assert rotas.consultas == ["valente do campo", "%valente%do%campo"]
    assert [d["nome"] for d in r["destinatarios"]] == ["JOÃO HENRIQUE VALENTE DO CAMPO"]
    rotas.consultas.clear()
    r = await cp.buscar(c, "pedro campo")
    assert rotas.consultas == ["pedro campo", "%pedro%campo"]
    assert sorted(d["nome"] for d in r["destinatarios"]) == [
        "JOÃO PEDRO DO CAMPO NETO",
        "PEDRO ALVES DO CAMPO",
    ]
    _sem_logins(r)
    await c.aclose()


async def test_buscar_um_resultado_une_sem_duplicar():
    rotas, _, c = _cliente()
    # prefixo acha 1 pessoa; a consulta com curinga acha a mesma: não duplica
    r = await cp.buscar(c, "joao henrique valente")
    assert rotas.consultas == ["joao henrique valente", "%joao%henrique%valente"]
    assert r["total"] == 1 and len(r["destinatarios"]) == 1
    # 1 palavra ou 2+ resultados: uma consulta só
    rotas.consultas.clear()
    r = await cp.buscar(c, "carlos")
    assert rotas.consultas == ["carlos"] and r["total"] == 1
    assert any("%" in a for a in r["avisos"])
    rotas.consultas.clear()
    await cp.buscar(c, "joao henrique")
    assert rotas.consultas == ["joao henrique"]
    await c.aclose()


async def test_buscar_com_curinga_envia_como_esta():
    rotas, _, c = _cliente()
    r = await cp.buscar(c, "%Do Campo")
    assert rotas.consultas == ["%do campo"]  # sem acento/maiúsculas, % preservado
    assert sorted(d["nome"] for d in r["destinatarios"]) == [
        "JOÃO HENRIQUE VALENTE DO CAMPO",
        "JOÃO PEDRO DO CAMPO NETO",
        "PEDRO ALVES DO CAMPO",
    ]
    rotas.consultas.clear()
    r = await cp.buscar(c, "João%Campo")
    assert rotas.consultas == ["joao%campo"]
    assert sorted(d["nome"] for d in r["destinatarios"]) == [
        "JOÃO HENRIQUE VALENTE DO CAMPO",
        "JOÃO PEDRO DO CAMPO NETO",
    ]
    # com % e 1 resultado não há nova consulta
    rotas.consultas.clear()
    r = await cp.buscar(c, "%henrique valente")
    assert rotas.consultas == ["%henrique valente"] and r["total"] == 1
    r = await cp.buscar(c, "%do campo", 2)
    assert r["total"] == 3 and len(r["destinatarios"]) == 2
    assert any("Mostrando 2 de 3" in a for a in r["avisos"])
    _sem_logins(r)
    await c.aclose()


async def test_buscar_nada_encontrado_explica_curinga():
    rotas, _, c = _cliente()
    r = await cp.buscar(c, "zzzz")
    assert r["destinatarios"] == [] and r["avisos"][0].startswith("Nenhuma pessoa")
    assert "%" in r["avisos"][0] and "INÍCIO" in r["avisos"][0]
    r = await cp.buscar(c, "%zzzz")
    assert r["total"] == 0 and "padrão '%zzzz'" in r["avisos"][0]
    assert rotas.consultas[-1] == "%zzzz"
    with pytest.raises(SigaaError, match="3 letras"):
        await cp.buscar(c, "%%a%b")
    await c.aclose()


async def test_buscar_curinga_descarta_resposta_de_outra_consulta():
    rotas, _, c = _cliente(respostas_velhas=1)
    r = await cp.buscar(c, "%silva")
    assert rotas.consultas == ["%silva", "%silva"]
    assert [d["nome"] for d in r["destinatarios"]] == ["MARIA DA SILVA"] * 2
    await c.aclose()


async def test_buscar_descarta_resposta_de_outra_consulta():
    rotas, _, c = _cliente(respostas_velhas=1)
    r = await cp.buscar(c, "maria")
    assert rotas.consultas == ["maria", "maria"]
    assert r["total"] == 2
    rotas.respostas_velhas = 2
    with pytest.raises(SigaaError, match="não correspondem"):
        await cp.buscar(c, "maria")
    await c.aclose()


async def test_buscar_exige_3_letras():
    _, _, c = _cliente()
    with pytest.raises(SigaaError, match="3 letras"):
        await cp.buscar(c, "ma")
    await c.aclose()


async def test_buscar_limite():
    _, _, c = _cliente()
    r = await cp.buscar(c, "maria", 1)
    assert len(r["destinatarios"]) == 1 and r["total"] == 2
    assert any("Mostrando 1 de 2" in a for a in r["avisos"])
    await c.aclose()


async def test_previa_nao_envia_nada():
    rotas, fake, c = _cliente()
    busca = await cp.buscar(c, "ana lima")
    ref = busca["destinatarios"][0]["ref"]
    n_posts = len(fake.posts)
    r = await cp.enviar(c, [ref], "Dúvida", "Professora,\n\nTenho uma dúvida.")
    assert r["enviado"] is False
    assert "NADA foi enviado" in r["aviso"]
    assert r["previa"]["destinatarios"] == [
        {"ref": ref, "nome": "ANA LIMA PROFESSORA", "vinculo": None}
    ]
    assert r["previa"]["enviar_copia_email"] is True
    assert rotas.envios == [] and rotas.adicionados == []
    assert len(fake.posts) == n_posts  # só refs: nem abre o formulário
    _sem_logins(r)
    await c.aclose()


async def test_previa_por_nome_ambiguo_lista_opcoes():
    rotas, _, c = _cliente()
    with pytest.raises(SigaaError, match="corresponde a 2 pessoas") as e:
        await cp.enviar(c, ["Maria da Silva"], "A", "B")
    assert "ref " in str(e.value)
    _sem_logins(str(e.value))
    assert rotas.envios == []
    await c.aclose()


async def test_validacoes_basicas():
    _, _, c = _cliente()
    r = await cp.enviar(c, [], " ", "")
    assert r["enviado"] is False and "destinatário" in r["erro"] and "assunto" in r["erro"]
    with pytest.raises(SigaaError, match="expirada"):
        await cp.enviar(c, ["0123456789"], "A", "B")
    await c.aclose()


async def test_enviar_confirmado_dois_destinatarios():
    rotas, _, c = _cliente()
    busca = await cp.buscar(c, "maria")
    ref = busca["destinatarios"][1]["ref"]
    r = await confirmar(
        cp.enviar,
        c,
        [ref, "Carlos Aluno Exemplo"],
        "Grupo do trabalho",
        "Oi!\n\nVamos marcar?",
        enviar_copia_email=False,
    )
    assert r["enviado"] is True
    assert r["confirmado_pelo_sigaa"] is True
    assert r["conferido_na_caixa_de_saida"] is True
    assert r["mensagens"] == ["Mensagem enviada com sucesso!"]
    assert [d["nome"] for d in r["previa"]["destinatarios"]] == [
        "MARIA DA SILVA",
        "CARLOS ALUNO EXEMPLO",
    ]
    (envio,) = rotas.envios
    # o homônimo escolhido pela ref (e não o primeiro da lista) foi selecionado e adicionado
    assert envio["_destinatarios"] == [
        "MARIA DA SILVA (22222222222)",
        "CARLOS ALUNO EXEMPLO (55555555555)",
    ]
    assert rotas.selecoes == ["22222222222", "55555555555"]
    assert envio["form:assunto"] == "Grupo do trabalho"
    assert envio["form:texto"] == "<p>Oi!</p><p>Vamos marcar?</p>"
    assert "form:enviarEmail" not in envio  # sem cópia por e-mail
    assert "form:confLeitura" not in envio
    _sem_logins(r)
    await c.aclose()


async def test_enviar_para_pessoa_achada_com_curinga():
    rotas, _, c = _cliente()
    busca = await cp.buscar(c, "%alves do campo")
    (pedro,) = busca["destinatarios"]
    # a pontuação do nome exibido difere do nome sem acento do SIGAA: o nome completo não
    # traz a pessoa e a seleção usa a consulta com curinga
    busca = await cp.buscar(c, "ana d")
    (ana,) = busca["destinatarios"]
    assert ana["nome"] == "ANA D'ÁVILA RAMOS"
    rotas.consultas.clear()
    r = await cp.enviar(c, [pedro["ref"], ana["ref"]], "A", "B", confirmar=True)
    assert r["enviado"] is True
    assert rotas.selecoes == ["66666666666", "88888888888"]
    assert rotas.consultas == ["pedro alves do campo", "ana d'avila ramos", "%ana%d%avila%ramos"]
    assert rotas.envios[0]["_destinatarios"] == [
        "PEDRO ALVES DO CAMPO (66666666666)",
        "ANA D'ÁVILA RAMOS (88888888888)",
    ]
    _sem_logins(r)
    await c.aclose()


async def test_enviar_por_nome_com_curinga():
    rotas, _, c = _cliente()
    r = await cp.enviar(c, ["%alves%campo"], "A", "B")
    assert r["previa"]["destinatarios"][0]["nome"] == "PEDRO ALVES DO CAMPO"
    assert rotas.consultas == ["%alves%campo"] and rotas.envios == []
    await c.aclose()


async def test_enviar_recusado_pelo_sigaa():
    rotas, _, c = _cliente(recusar=True)
    busca = await cp.buscar(c, "carlos")
    r = await confirmar(cp.enviar, c, [busca["destinatarios"][0]["ref"]], "A", "B")
    assert r["enviado"] is False
    assert "recusou" in r["erro"] and "Campo obrigatório" in r["erro"]
    assert len(rotas.envios) == 1
    assert rotas.envios[0]["form:enviarEmail"] == "on"
    await c.aclose()


async def test_enviar_sem_token_ou_com_outro_texto_nao_envia():
    rotas, _, c = _cliente()
    busca = await cp.buscar(c, "carlos")
    ref = busca["destinatarios"][0]["ref"]
    r = await cp.enviar(c, [ref], "A", "B", confirmar=True)
    assert r["enviado"] is False and "token_confirmacao" in r["erro"]
    previa = await cp.enviar(c, [ref], "A", "B")
    r = await cp.enviar(
        c, [ref], "A", "Outro", confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert r["enviado"] is False and "não corresponde" in r["erro"]
    assert rotas.envios == []
    await c.aclose()


async def test_timeout_no_envio_e_resultado_incerto():
    _rotas, fake, c = _cliente()
    busca = await cp.buscar(c, "carlos")
    ref = busca["destinatarios"][0]["ref"]

    def lento(req, dados):
        if req.headers.get("content-type", "").startswith("multipart/"):
            raise httpx.ReadTimeout("lento", request=req)

    fake.rotas.insert(0, lento)
    r = await confirmar(cp.enviar, c, [ref], "A", "B")
    assert r["enviado"] is None and r["resultado_incerto"] is True
    assert "listar_mensagens(pasta='saida'" in r["erro"] and "NÃO repita" in r["erro"]
    await c.aclose()


async def test_perfil_por_ref_e_por_nome():
    rotas, _, c = _cliente()
    busca = await cp.buscar(c, "ana lima")
    ref = busca["destinatarios"][0]["ref"]
    p = await cp.perfil(c, ref)
    assert p["encontrado"] is True
    assert p["vinculo"] == "docente"
    assert p["departamento"] == "DEPARTAMENTO DE EXEMPLO"
    assert p["turmas_em_comum"] == ["TST00001 - Disciplina Exemplo", "TST00002 - Outra Disciplina"]
    assert p["tem_foto"] is True and p["ref"] == ref
    assert rotas.participantes_abertos == 2
    _sem_logins(p)
    # 2ª consulta usa o cache de participantes; a busca agora mostra o vínculo
    p = await cp.perfil(c, "carlos aluno")
    assert p["vinculo"] == "discente" and p["curso"] == "CIÊNCIA DA COMPUTAÇÃO"
    assert "matricula" not in p and "2026000001" not in json.dumps(p)
    # modal "Visualizar Perfil": reabre Participantes da turma e faz o A4J
    assert rotas.participantes_abertos == 3 and rotas.perfis_abertos == ["900001"]
    assert p["tipo"] == "Aluno de Graduação"
    assert p["descricao"] == "Gosto de algoritmos."
    assert p["lattes"] == "http://lattes.cnpq.br/000"
    busca = await cp.buscar(c, "carlos")
    assert busca["destinatarios"][0]["vinculo"] == "discente"
    # a ref vinda do perfil serve para enviar_mensagem
    r = await cp.enviar(c, [p["ref"]], "A", "B")
    assert r["previa"]["destinatarios"][0]["nome"] == "CARLOS ALUNO EXEMPLO"
    _sem_logins(p)
    await c.aclose()


async def test_perfil_fora_das_turmas():
    _, _, c = _cliente()
    busca = await cp.buscar(c, "joao henrique valente")
    p = await cp.perfil(c, busca["destinatarios"][0]["ref"])
    assert p["encontrado"] is False and p["nome"] == "JOÃO HENRIQUE VALENTE DO CAMPO"
    await c.aclose()


async def test_ferramentas_mcp(monkeypatch):
    from sigaa_mcp import app

    rotas, _, c = _cliente()
    monkeypatch.setattr(app, "_client", c)
    r = await cp.buscar_destinatarios("maria")
    assert r["total"] == 2
    r = await cp.enviar_mensagem(["Maria da Silva"], "A", "B")
    assert "erro" in r and "2 pessoas" in r["erro"]
    r = await cp.perfil_usuario("ffffffffff")
    assert "erro" in r and "expirada" in r["erro"]
    assert rotas.envios == []
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["buscar_destinatarios"].annotations.read_only_hint is True
    assert tools["perfil_usuario"].annotations.read_only_hint is True
    env = tools["enviar_mensagem"]
    assert env.annotations.read_only_hint is False and env.annotations.idempotent_hint is False
    assert "confirmar" in env.input_schema["properties"]
    assert env.input_schema["properties"]["destinatarios"]["type"] == "array"
