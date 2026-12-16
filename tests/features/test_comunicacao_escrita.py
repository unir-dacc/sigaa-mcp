"""Escritas de comunicação (pergunta à coordenação, manifestação e esclarecimentos à
Ouvidoria): parsers com HTML SINTÉTICO (estrutura do HTML real do Atendimento ao Aluno e do
portal da UNIR; formulário interno da Ouvidoria e "Responder Esclarecimento" conforme os JSPs
públicos do SIGAA) e fluxos contra o FakeSigaa. Execução confirmada só no FakeSigaa."""

from email.parser import BytesParser
from email.policy import HTTP

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import comunicacao_escrita as C

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
FORM_PERGUNTA = "/sigaa/geral/atendimento_aluno/form.jsf"
FORM_MANIF = "/sigaa/ouvidoria/Manifestacao/discente/form.jsf"
ACOMPANHAR = "/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf"
RESPONDER = "/sigaa/ouvidoria/Esclarecimento/responder_esclarecimento.jsf"
FALABR = "https://sistema.ouvidorias.gov.br/publico/Manifestacao/RegistrarManifestacao.aspx"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'

MENU = {
    "Atendimento ao Aluno": "j_id_jsp_9_213",
    "Acompanhar Manifestações": "j_id_jsp_9_218",
    "CAENE": "j_id_jsp_9_220",
    "Ouvidoria": "j_id_jsp_9_217",
}


def link(form: str, jid: str, texto: str, extra: str = "", **attrs: str) -> str:
    params = f"'{form}:{jid}':'{form}:{jid}'" + (f",{extra}" if extra else "")
    at = "".join(f' {k}="{v}"' for k, v in attrs.items())
    return (
        f'<a href="#"{at} onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{{params}}},'');}}return false\">{texto}</a>"
    )


def portal(contato: str = "externo", mensagem: str = "") -> str:
    """Portal beta com Outros > Coordenação de Curso, Ouvidoria e CAENE (como na UNIR, onde
    Ouvidoria > Entrar em Contato chama ``redirectManual()``)."""
    if contato == "externo":
        item = '<a href="#" onClick="javascript:redirectManual()"> Entrar em Contato </a>'
    else:
        item = link("form", MENU["Ouvidoria"], " Entrar em Contato ")
    alerta = f'<div class="alert alert-info">{mensagem}</div>' if mensagem else ""
    return f"""<html><body>{LOGOFF}
<div class="ufrn-container"><div id="painel-mensagens">{alerta}</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />
<ul class="sm sm-blue" id="main-menu"><li><a href="#">Outros</a><ul>
<li><a href="#">Coordenação de Curso</a><ul>
 <li>{link("form", MENU["Atendimento ao Aluno"], " Atendimento ao Aluno ")}</li></ul></li>
<li><a href="#">Ouvidoria</a><ul><li>{item}</li>
 <li>{link("form", MENU["Acompanhar Manifestações"], " Acompanhar Manifestações ")}</li></ul></li>
<li><a href="#">CAENE</a><ul>
 <li>{link("form", MENU["CAENE"], " Entrar em Contato ")}</li></ul></li>
</ul></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" />
</form>
<script>
	function redirectManual() {{
		return window.open("{FALABR}?ReturnUrl=%2f", "_blank");
	}}
</script></body></html>"""


def interna(titulo: str, corpo: str, erros: str = "") -> str:
    msg = f'<div id="painel-erros"><ul class="erros"><li>{erros}</li></ul></div>' if erros else ""
    return f"""<html><body>{LOGOFF}<div id="conteudo">{msg}
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
{corpo}</div></body></html>"""


# ----------------------------------------------------------------- Atendimento ao Aluno


def form_pergunta(extra: str = "", viewstate: str = "j_id3") -> str:
    return f"""<div id="ajuda" class="descricaoOperacao"><p><strong>Atendimento ao Aluno</strong>
é um canal de comunicação entre o estudante e a coordenação.</p><p>A mensagem de resposta será
enviada para seu email cadastrado no SIGAA.</p></div>
<form id="novaPergunta" name="novaPergunta" method="post" action="{FORM_PERGUNTA}"
 enctype="application/x-www-form-urlencoded">
<input type="hidden" name="novaPergunta" value="novaPergunta" /><br/>
<div class="infoAltRem" style="font-variant: small-caps;">Sua Pergunta será enviada para <br/>
COORDENAÇÃO DO CURSO DE EXEMPLO</div>
<table class="formulario" style="width: 100%"><tbody><tr><td>
<p class="descricao">Informe um titulo <span class="required">&#160;</span></p>
<p><center> <input id="novaPergunta:titulo" type="text" name="novaPergunta:titulo" /></center></p>
<p class="descricao">Elabore sua pergunta <span class="required">&#160;</span></p>
<p><center><textarea id="novaPergunta:pergunta" name="novaPergunta:pergunta" rows="6">
</textarea></center></p>{extra}
</td></tr></tbody><tfoot><tr><td>
<input id="novaPergunta:gravar" type="submit" name="novaPergunta:gravar" value="Enviar" /><input
 type="submit" name="novaPergunta:j_id_jsp_1_5" value="Cancelar"
 onclick="return confirm('Deseja cancelar a operação?');" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="{viewstate}" />
</form><br/><center><img src="/sigaa/img/required.gif"/> <span class="fontePequena"> Campos de
preenchimento obrigatório. </span></center>"""


def lista_perguntas(titulos: list[str], esclarecimento: bool = False) -> str:
    if not titulos:
        return "<br/><i><center>Não possui perguntas.</center></i>"
    linhas = ""
    for i, t in enumerate(titulos, 1):
        acao = (
            link(
                "listaPerguntas",
                f"j_id_jsp_3_{i}",
                '<img src="/sigaa/img/email_go.png"/>',
                f"'idPergunta':'{i}'",
                title="Responder Pedido de Esclarecimento",
            )
            if esclarecimento
            else ""
        )
        linhas += f"""<tr class="linhaPar"><td>{t}</td><td align="left">ALUNO PERGUNTOU</td>
<td align="right"><a href="javascript:void(0)" onclick="habilitarDetalhes({i});"
 title="Ver Resposta"><img src="/sigaa/img/biblioteca/baixo.gif" title="Ver Resposta"/></a>
{acao}</td></tr><tr><td colspan="3" id="linha_{i}" class="detalhesDiscente"></td></tr>"""
    return f"""<form id="listaPerguntas" name="listaPerguntas" method="post" action="{FORM_PERGUNTA}">
<input type="hidden" name="listaPerguntas" value="listaPerguntas" />
<table class="listagem" width="80%"><thead><tr><td width="60%">Pergunta</td>
<td style="text-align:left;">Status</td><td></td></tr></thead>{linhas}</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3" /></form>"""


def pagina_atendimento(
    titulos: list[str] | None = None, extra: str = "", esclarecimento: bool = False
) -> str:
    return interna(
        "Atendimento ao Aluno",
        form_pergunta(extra) + lista_perguntas(titulos or [], esclarecimento),
    )


SUCESSO_PERGUNTA = portal(
    mensagem="Sua pergunta foi enviada para a coordenação do seu curso. Você receberá a "
    "resposta por e-mail ou pode consultá-la pelo próprio SIGAA."
)

RESPONDER_PAGINA = """<html><body>{logoff}<form id="form" name="form" method="post"
 action="{acao}"><input type="hidden" name="form" value="form" />
<h2>Portal do Discente {voltar} &gt; Responder Esclarecimento</h2>
<div class="descricaoOperacao"><b>Caro Usuário,</b><br/><br/>Aqui você poderá responder um pedido
de esclarecimento. Sua resposta será enviada para a ouvidoria.</div>
<table class="formulario" width="100%"><caption>Responder Esclarecimento</caption><tbody><tr><td>
<table class="subFormulario" width="100%"><tbody>
<tr><th valign="top" width="15%">Solicitação de Esclarecimento: </th>
<td>Informe a data e o local do ocorrido.</td></tr>
<tr><th valign="middle" class="required" width="15%">Resposta: </th>
<td><textarea name="form:j_id_jsp_7_12" rows="5"{desab}></textarea></td></tr>
</tbody></table></td></tr></tbody>
<tfoot><tr><td colspan="2">
<input type="submit" name="form:j_id_jsp_7_14" value="Responder Solicitação" />
<input type="submit" name="form:j_id_jsp_7_15" value="&lt;&lt; Voltar" />
<input type="submit" name="form:j_id_jsp_7_16" value="Cancelar" onclick="return confirm('?');" />
</td></tr></tfoot></table>
<table class="formulario" width="100%"><caption>Detalhes da Manifestação</caption><tbody><tr><td>
<table class="visualizacao"><tr><th>Nome:</th><td>PESSOA FICTÍCIA</td></tr>
<tr><th>Título:</th><td>Problema fictício</td></tr></table></td></tr></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id8" /></form></body></html>"""


def responder_pagina(acao: str, desabilitado: bool = False) -> str:
    voltar = link("form", "j_id_jsp_7_2", " &gt; Acompanhar Manifestações")
    return RESPONDER_PAGINA.format(
        logoff=LOGOFF,
        acao=acao,
        voltar=voltar,
        desab=' disabled="disabled"' if desabilitado else "",
    )


# ----------------------------------------------------------------- Ouvidoria


def form_manifestacao(
    categoria: str | None = None, extra: str = "", viewstate: str = "j_id5", maxlength: int = 50
) -> str:
    """``form#formManifestacao`` sintético (JSP ``ouvidoria/Manifestacao/discente/form.jsp``)."""

    def opt(v: str, r: str, sel: bool = False) -> str:
        return f'<option value="{v}"{" selected" if sel else ""}>{r}</option>'

    cats = (("11", "Ensino"), ("12", "Infraestrutura"))
    sel_cat = opt("0", "-- SELECIONE --", categoria is None) + "".join(
        opt(v, r, v == categoria) for v, r in cats
    )
    assuntos = {"11": (("21", "Matrícula"), ("22", "Avaliação")), "12": (("23", "Limpeza"),)}
    sel_ass = opt("0", "-- SELECIONE --", True) + "".join(
        opt(v, r) for v, r in assuntos.get(categoria or "", ())
    )
    tipos = (("1", "Crítica"), ("2", "Denúncia"), ("3", "Elogio"), ("4", "Sugestão"))
    radios = "".join(
        f'<td><input type="radio" name="formManifestacao:tipo" id="formManifestacao:tipo:{i}"'
        f' value="{v}"{" checked" if v == "1" else ""}/><label for="formManifestacao:tipo:{i}">'
        f" {r}</label></td>"
        for i, (v, r) in enumerate(tipos)
    )
    return interna(
        "Entrar em Contato com a Ouvidoria",
        f"""<div id="ajuda" class="descricaoOperacao"><p>Caro aluno, preencha o formulário abaixo
para entrar em contato com a Ouvidoria.</p><p>Obs: O arquivo que pode ser anexado a manifestação
deverá ter no máximo 50Mb de tamanho.</p></div>
<form id="formManifestacao" name="formManifestacao" method="post" action="{FORM_MANIF}"
 enctype="multipart/form-data"><input type="hidden" name="formManifestacao" value="formManifestacao"/>
<table class="visualizacao" style="width: 90%">
<tr><td></td><th>Categoria de Solicitante Identificada:</th><td>Discente</td></tr>
<tr><td></td><th>Nome:</th><td>PESSOA FICTÍCIA</td></tr>
<tr><td></td><th>Matrícula:</th><td>000000000</td></tr></table>
<table class="formulario" width="80%"><caption>Informações sobre a manifestação</caption><tbody>
<tr><th class="required" width="30%">Categoria do Assunto:</th><td>
<select id="formManifestacao:categoria" name="formManifestacao:categoria" size="1"
 onchange="submit()">{sel_cat}</select></td></tr>
<tr><th class="required">Assunto:</th><td>
<select id="formManifestacao:assunto" name="formManifestacao:assunto" size="1">{sel_ass}</select>
</td></tr>
<tr><th>Tipo da Manifestação:</th><td><table id="formManifestacao:tipo"><tr>{radios}</tr></table>
</td></tr>
<tr><th class="required">Título:</th><td><input id="formManifestacao:titulo" type="text"
 name="formManifestacao:titulo" maxlength="{maxlength}" /></td></tr>
<tr><th>Arquivo:</th><td><input type="file" id="formManifestacao:ifuArquivo"
 name="formManifestacao:ifuArquivo" size="70" /></td></tr>
<tr><td><input id="formManifestacao:anonima" type="checkbox" name="formManifestacao:anonima"
 class="noborder" /></td><td><label for="anonima">Desejo que meu sigilo seja mantido.</label>
</td></tr>
<tr><td colspan="2"><div class="descricaoOperacao"><i>Caso solicitado, o sigilo <b>NÃO</b>
valerá para a Ouvidoria, mas <b>APENAS</b> para a Unidade responsável por resposta.</i></div>
</td></tr>{extra}
<tr><td colspan="2"><table class="subFormulario" width="100%">
<caption>Mensagem <img src="/sigaa/img/required.gif" /></caption><tr><td>
<textarea id="formManifestacao:mensagem" name="formManifestacao:mensagem" rows="15"></textarea>
</td></tr></table></td></tr></tbody>
<tfoot><tr><td colspan="2">
<input id="formManifestacao:btn_notificar" type="submit" name="formManifestacao:btn_notificar"
 value="Cadastrar Manifestação" />
<input id="formManifestacao:btn_cancelar" type="submit" name="formManifestacao:btn_cancelar"
 value="Cancelar" onclick="return confirm('?');" />
</td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" /></form>""",
    )


COMPROVANTE = interna(
    "Comprovante da Manifestação",
    """<form id="j_id_jsp_1" name="j_id_jsp_1"><table class="subFormulario" width="100%"><tr>
<td><img src="/sigaa/img/warning.gif"/></td><td>Sua manifestação foi cadastrada com sucesso sob o
número de protocolo/ano <b>123/2030</b> em 16/12/2030 10:00. <br/><br/>É recomendado que anote o
número de sua manifestação para acompanhamento.</td></tr></table></form>""",
)


def acompanhar(pendente: bool = True, mensagem: str = "") -> str:
    escl = (
        link(
            "formBusca",
            "j_id_jsp_4_30",
            '<img src="/sigaa/img/email_go.png" />',
            "'idManifestacao':'77'",
            title="Responder Pedido de Esclarecimento",
        )
        if pendente
        else ""
    )
    info = (
        f'<div id="painel-erros"><ul class="info"><li>{mensagem}</li></ul></div>'
        if mensagem
        else ""
    )
    return f"""<html><body>{LOGOFF}{info}
<h2>Portal do Discente &gt; Acompanhar Manifestações</h2>
<form id="formBusca" name="formBusca" method="post" action="{ACOMPANHAR}">
<input type="hidden" name="formBusca" value="formBusca" />
<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Detalhes da Manifestação
<img src="/sigaa/img/email_go.png">: Responder Pedido de Esclarecimento</div>
<table class="listagem" width="100%"><caption>Manifestações Encontradas(2)</caption>
<tr><td><table class="listagem" width="100%"><thead><tr><th>Data de Cadastro</th>
<th>Número/Ano</th><th>Status</th><th>Categoria do Solicitante</th><th>Título</th><th></th><th></th>
<th></th></tr></thead><tbody>
<tr class="linhaPar"><th>01/12/2030 10:00</th><th>77/2030</th><th>ESPERANDO ESCLARECIMENTO</th>
<th>Discente</th><th>Problema fictício</th><th><input type="image" src="/sigaa/img/view.gif"
 name="formBusca:j_id_jsp_4_20" title="Visualizar Detalhes da Manifestação"/></th>
<th>{escl}</th><th></th></tr>
<tr class="linhaImpar"><th>02/12/2030 10:00</th><th>78/2030</th><th>RESPONDIDA</th>
<th>Discente</th><th>Outro assunto</th><th><input type="image" src="/sigaa/img/view.gif"
 name="formBusca:j_id_jsp_4_21" title="Visualizar Detalhes da Manifestação"/></th><th></th><th></th>
</tr></tbody></table></td></tr></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7" /></form></body></html>"""


def campos_multipart(req: httpx.Request) -> dict[str, tuple[str | None, bytes]]:
    cab = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
    msg = BytesParser(policy=HTTP).parsebytes(cab + req.content)
    return {
        p.get_param("name", header="content-disposition"): (
            p.get_filename(),
            p.get_payload(decode=True),
        )
        for p in msg.iter_parts()
    }


# =========================================================================== unitários


def test_parse_form_pergunta():
    f = C.parse_form_pergunta(pagina_atendimento())
    assert f.form_id == "novaPergunta" and f.action == FORM_PERGUNTA
    assert {k: (c.nome, c.rotulo, c.obrigatorio) for k, c in f.campos.items()} == {
        "titulo": ("novaPergunta:titulo", "Informe um titulo", True),
        "texto": ("novaPergunta:pergunta", "Elabore sua pergunta", True),
    }
    assert f.desconhecidos == [] and f.botao == ("novaPergunta:gravar", "Enviar")
    assert f.destino == "COORDENAÇÃO DO CURSO DE EXEMPLO"
    assert not f.campos["texto"].editor_html
    assert C.parse_form_pergunta(portal()) is None


def test_parse_form_pergunta_campo_desconhecido_e_editor():
    extra = (
        '<p class="descricao">Telefone</p><input type="text" name="novaPergunta:telefone"/>'
        '<script>tinyMCE.init({mode : "textareas"});</script>'
    )
    f = C.parse_form_pergunta(pagina_atendimento(extra=extra))
    assert [c.nome for c in f.desconhecidos] == ["novaPergunta:telefone"]
    assert f.campos["texto"].editor_html
    assert "Telefone" in C._campos_desconhecidos(f)


def test_parse_form_manifestacao():
    f = C.parse_form_manifestacao(form_manifestacao("11"))
    assert f.multipart and f.form_id == "formManifestacao"
    assert set(f.campos) == {"categoria", "assunto", "tipo", "titulo", "sigilo", "texto", "arquivo"}
    assert f.desconhecidos == []
    assert [o.rotulo for o in f.campos["categoria"].opcoes] == ["Ensino", "Infraestrutura"]
    assert [o.rotulo for o in f.campos["assunto"].opcoes] == ["Matrícula", "Avaliação"]
    tipo = f.campos["tipo"]
    assert tipo.rotulo == "Tipo da Manifestação"
    assert [(o.valor, o.rotulo, o.selecionada) for o in tipo.opcoes][:2] == [
        ("1", "Crítica", True),
        ("2", "Denúncia", False),
    ]
    assert f.campos["titulo"].tamanho_maximo == 50 and f.campos["titulo"].obrigatorio
    assert f.campos["sigilo"].rotulo == "Desejo que meu sigilo seja mantido."
    assert f.campos["texto"].rotulo == "Mensagem" and f.campos["texto"].obrigatorio
    assert f.botao == ("formManifestacao:btn_notificar", "Cadastrar Manifestação")
    assert "APENAS" in f.sigilo_explicacao
    assert f.anexo_max == 50 * 1024 * 1024
    resumo = C._resumo_formulario(f)
    assert resumo["tipos"] == ["Crítica", "Denúncia", "Elogio", "Sugestão"]
    assert resumo["tipo_padrao"] == "Crítica"
    assert resumo["anexos"] == {"aceita": True, "quantidade_maxima": 1, "tamanho_maximo_mb": 50}
    # dados pessoais da tabela de identificação não entram no resumo
    assert "PESSOA" not in str(resumo) and "000000000" not in str(resumo)


def test_parse_form_esclarecimento():
    f = C.parse_form_esclarecimento(responder_pagina(RESPONDER))
    assert f.campos["texto"].nome == "form:j_id_jsp_7_12"
    assert f.campos["texto"].rotulo == "Resposta" and f.campos["texto"].obrigatorio
    assert f.botao == ("form:j_id_jsp_7_14", "Responder Solicitação")
    assert f.solicitacao == "Informe a data e o local do ocorrido."
    assert f.desconhecidos == []
    f2 = C.parse_form_esclarecimento(responder_pagina(RESPONDER, desabilitado=True))
    assert "desabilitado" in C._validar_texto("x", f2.campos["texto"], "a resposta")[0]


def test_classificar_tipos_de_controle():
    campos = [
        C.Campo("f:titulo", "textarea", "Título"),  # título precisa ser input text
        C.Campo("f:mensagem", "textarea", "Mensagem"),
        C.Campo("f:outra", "textarea", "Mensagem"),  # 2º campo de texto = desconhecido
    ]
    mapa, desc = C.classificar(campos, ("titulo", "texto"))
    assert {k: c.nome for k, c in mapa.items()} == {"texto": "f:mensagem"}
    assert [c.nome for c in desc] == ["f:titulo", "f:outra"]


def test_texto_para_html():
    assert C.texto_para_html("Olá <coordenação>\nlinha 2\n\nParágrafo & fim") == (
        "<p>Olá &lt;coordenação&gt;<br />linha 2</p><p>Parágrafo &amp; fim</p>"
    )


def test_escolher_opcao():
    ops = [C.Opcao("1", "Crítica"), C.Opcao("2", "Denúncia"), C.Opcao("3", "Reclamação Geral")]
    assert C.escolher_opcao(ops, "denuncia", "tipo")[0].valor == "2"
    assert C.escolher_opcao(ops, "3", "tipo")[0].valor == "3"
    assert C.escolher_opcao(ops, "reclam", "tipo")[0].valor == "3"
    assert "não é uma opção" in C.escolher_opcao(ops, "Elogio", "tipo")[1]
    assert "Informe tipo" in C.escolher_opcao(ops, "", "tipo")[1]
    assert "ambíguo" in C.escolher_opcao([C.Opcao("1", "Aaa"), C.Opcao("2", "Aab")], "aa", "x")[1]
    assert "não oferece" in C.escolher_opcao([], "x", "assunto")[1]


def test_avisos_privacidade():
    avisos = C.avisos_privacidade(
        "Prezada Coordenação do Curso, o professor João da Silva publicou meu CPF "
        "123.456.789-09 e o e-mail fulano@exemplo.com; tel. (69) 99999-0000."
    )
    assert len(avisos) == 2
    assert "CPF" in avisos[0] and "e-mail" in avisos[0] and "telefone" in avisos[0]
    assert "João da Silva" in avisos[1]
    assert C.avisos_privacidade("Gostaria de saber o prazo do Trabalho de Conclusão.") == []
    assert "matrícula" in C.avisos_privacidade("minha matrícula é 202312345")[0]


def test_destino_contato():
    base = "https://sigaa.exemplo.br/sigaa/portais/discente/beta/discente.jsf"
    d = C.destino_contato(portal("externo"), base)
    assert d.externo and d.url.startswith(FALABR)
    assert C.nome_sistema(d.url).startswith("Fala.BR")
    d = C.destino_contato(portal("interno"), base)
    assert not d.externo and d.link is not None and "j_id_jsp_9_217" in d.link["onclick"]
    direto = portal().replace(
        'href="#" onClick="javascript:redirectManual()"', 'href="https://ouvidoria.exemplo.org/"'
    )
    d = C.destino_contato(direto, base)
    assert d.externo and C.nome_sistema(d.url) == "sistema externo (ouvidoria.exemplo.org)"
    interno_get = portal().replace(
        'href="#" onClick="javascript:redirectManual()"', 'href="/sigaa/ouvidoria/contato.jsf"'
    )
    d = C.destino_contato(interno_get, base)
    assert not d.externo and d.url == "https://sigaa.exemplo.br/sigaa/ouvidoria/contato.jsf"
    with pytest.raises(SigaaError, match="não encontrado"):
        C.destino_contato("<html><ul><li><a>Ouvidoria</a></li></ul></html>", base)
    sem_funcao = portal().split("<script>")[0]
    with pytest.raises(SigaaError, match="Não foi possível descobrir"):
        C.destino_contato(sem_funcao, base)


def test_linhas_listagem():
    linhas = C.linhas_listagem(acompanhar())
    assert [li.campos.get("Número/Ano") for li in linhas] == ["77/2030", "78/2030"]
    assert linhas[0].campos["Título"] == "Problema fictício"
    assert linhas[0].acao is not None and linhas[1].acao is None
    perguntas = C.linhas_listagem(pagina_atendimento(["Dúvida A", "Dúvida B"]))
    assert [p.nome for p in perguntas] == ["Dúvida A", "Dúvida B"]
    assert all(p.acao is None for p in perguntas)
    com = C.linhas_listagem(pagina_atendimento(["Dúvida A"], esclarecimento=True))
    assert com[0].acao is not None


def test_protocolo_manifestacao():
    assert C.protocolo_manifestacao(COMPROVANTE) == "123/2030"
    assert C.protocolo_manifestacao(portal()) is None


# =========================================================================== integração


class Rotas:
    """SIGAA falso das telas de comunicação (registra os envios)."""

    def __init__(
        self,
        contato: str = "externo",
        resultado_pergunta: str = SUCESSO_PERGUNTA,
        extra_pergunta: str = "",
        perguntas: list[str] | None = None,
        esclarecimento: bool = False,
        resultado_manifestacao: str = COMPROVANTE,
        manifestacao_pendente: bool = True,
        timeout_no_envio: bool = False,
        extra_manifestacao: str = "",
    ):
        self.contato = contato
        self.resultado_pergunta = resultado_pergunta
        self.extra_pergunta = extra_pergunta
        self.perguntas = list(perguntas or [])
        self.esclarecimento = esclarecimento
        self.resultado_manifestacao = resultado_manifestacao
        self.pendente = manifestacao_pendente
        self.timeout = timeout_no_envio
        self.extra_manifestacao = extra_manifestacao
        self.envios: list[tuple[str, httpx.Request, dict]] = []
        self.recargas: list[dict] = []
        self.aberturas: list[dict] = []

    def _html(self, texto: str) -> httpx.Response:
        return httpx.Response(200, html=texto)

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return self._html(portal(self.contato))
        if req.method != "POST":
            return None
        if path == PORTAL_PATH:
            if f"form:{MENU['Atendimento ao Aluno']}" in dados:
                return self._html(
                    pagina_atendimento(self.perguntas, self.extra_pergunta, self.esclarecimento)
                )
            if f"form:{MENU['Acompanhar Manifestações']}" in dados:
                return self._html(acompanhar(self.pendente))
            if f"form:{MENU['Ouvidoria']}" in dados:
                return self._html(form_manifestacao(extra=self.extra_manifestacao))
            if f"form:{MENU['CAENE']}" in dados:
                raise AssertionError("clicou no 'Entrar em Contato' da CAENE")
        if path == FORM_PERGUNTA and "novaPergunta:gravar" in dados:
            assert dados["javax.faces.ViewState"] == "j_id3"
            self.envios.append(("pergunta", req, dados))
            if self.timeout:
                raise httpx.ReadTimeout("lento", request=req)
            if "sucesso" in self.resultado_pergunta or "foi enviada" in self.resultado_pergunta:
                self.perguntas.append(dados["novaPergunta:titulo"])
            return self._html(self.resultado_pergunta)
        if path == FORM_PERGUNTA and "listaPerguntas:j_id_jsp_3_1" in dados:
            self.aberturas.append(dados)
            return self._html(responder_pagina(FORM_PERGUNTA + "?resp"))
        if path == ACOMPANHAR and "formBusca:j_id_jsp_4_30" in dados:
            assert dados["idManifestacao"] == "77"
            self.aberturas.append(dados)
            return self._html(responder_pagina(RESPONDER))
        if path in {RESPONDER, FORM_PERGUNTA} and "form:j_id_jsp_7_14" in dados:
            assert dados["javax.faces.ViewState"] == "j_id8"
            assert "form:j_id_jsp_7_15" not in dados and "form:j_id_jsp_7_16" not in dados
            self.envios.append(("esclarecimento", req, dados))
            if self.timeout:
                raise httpx.ReadTimeout("lento", request=req)
            return self._html(
                acompanhar(
                    False,
                    "Resposta do esclarecimento para a manifestação de protocolo/ano "
                    "<b>77/2030</b> enviada com sucesso.",
                )
            )
        if path == FORM_MANIF:
            if req.headers.get("content-type", "").startswith("multipart/"):
                self.envios.append(("manifestacao", req, campos_multipart(req)))
                if self.timeout:
                    raise httpx.ReadTimeout("lento", request=req)
                return self._html(self.resultado_manifestacao)
            assert dados["javax.faces.ViewState"] == "j_id5"
            assert "formManifestacao:btn_notificar" not in dados
            self.recargas.append(dados)
            categoria = dados["formManifestacao:categoria"]
            return self._html(
                form_manifestacao(categoria, extra=self.extra_manifestacao, viewstate="j_id6")
            )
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


# ------------------------------------------------------------- enviar_pergunta_coordenacao


async def test_pergunta_previa_nao_envia(ambiente):
    rotas, _ = ambiente()
    texto = "Gostaria de saber o prazo para trancamento.\nObrigado."
    res = await C.enviar_pergunta_coordenacao("Prazo de trancamento", texto)
    assert res["enviado"] is False and res["problemas"] == []
    p = res["previa"]
    assert p["destino"] == "COORDENAÇÃO DO CURSO DE EXEMPLO"
    assert p["titulo"] == "Prazo de trancamento" and p["texto"] == texto
    assert p["formato_texto"] == "texto simples" and p["pode_ser_desfeita"] is False
    assert "não pode ser desfeita" in res["aviso"] and res["token_confirmacao"]
    assert res["avisos_privacidade"] == []
    assert rotas.envios == []


async def test_pergunta_confirmada_envia_e_confere(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        C.enviar_pergunta_coordenacao, "Prazo de trancamento", "Qual é o prazo?\nObrigado."
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True, res
    assert any("foi enviada" in m for m in res["mensagens"])
    assert res["conferencia"]["encontrada"] is True
    assert len(rotas.envios) == 1
    _, _, dados = rotas.envios[0]
    assert dados["novaPergunta:titulo"] == "Prazo de trancamento"
    assert dados["novaPergunta:pergunta"] == "Qual é o prazo?\nObrigado."
    assert dados["novaPergunta:gravar"] == "Enviar"
    assert "novaPergunta:j_id_jsp_1_5" not in dados  # Cancelar não vai junto


async def test_pergunta_editor_envia_html(ambiente):
    rotas, _ = ambiente(
        extra_pergunta='<script>tinyMCE.init({elements: "novaPergunta:pergunta"});</script>'
    )
    res = await confirmar(C.enviar_pergunta_coordenacao, "Título", "a < b\nlinha")
    assert res["enviado"] is True and res["previa"]["formato_texto"] == "html"
    assert rotas.envios[0][2]["novaPergunta:pergunta"] == "<p>a &lt; b<br />linha</p>"


async def test_pergunta_sem_token_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await C.enviar_pergunta_coordenacao("Título", "Texto", confirmar=True)
    assert res["enviado"] is False and "NADA foi feito" in res["erro"]
    assert res["token_confirmacao"]  # nova prévia
    assert rotas.envios == []


@pytest.mark.parametrize(
    ("titulo", "texto", "trecho"),
    [
        ("", "Texto", "Informe o título"),
        ("T" * 110, "Texto", "máximo é 109"),
        ("Título", "   ", "Informe o texto da pergunta"),
        ("Título", "x" * (C.TEXTO_MAX + 1), f"máximo é {C.TEXTO_MAX}"),
    ],
)
async def test_pergunta_recusas_locais(ambiente, titulo, texto, trecho):
    rotas, _ = ambiente()
    previa = await C.enviar_pergunta_coordenacao(titulo, texto)
    assert previa["token_confirmacao"] is None
    assert any(trecho in p for p in previa["problemas"]), previa["problemas"]
    res = await confirmar(C.enviar_pergunta_coordenacao, titulo, texto)
    assert res["enviado"] is False and trecho in res["erro"]
    assert rotas.envios == []


async def test_pergunta_campo_desconhecido_nao_confirma(ambiente):
    rotas, _ = ambiente(
        extra_pergunta='<p class="descricao">Telefone</p>'
        '<input type="text" name="novaPergunta:telefone"/>'
    )
    res = await confirmar(C.enviar_pergunta_coordenacao, "Título", "Texto")
    assert res["enviado"] is False and "não conhece (Telefone)" in res["erro"]
    assert rotas.envios == []


async def test_pergunta_recusada_pelo_sigaa(ambiente):
    recusa = interna("Atendimento ao Aluno", form_pergunta(), erros="Pergunta é obrigatório")
    _rotas, _ = ambiente(resultado_pergunta=recusa)
    res = await confirmar(C.enviar_pergunta_coordenacao, "Título", "Texto")
    assert res["enviado"] is False
    assert "O SIGAA recusou a pergunta: Pergunta é obrigatório" in res["erro"]
    assert "conferencia" not in res


async def test_pergunta_timeout_resultado_incerto(ambiente):
    rotas, _ = ambiente(timeout_no_envio=True)
    res = await confirmar(C.enviar_pergunta_coordenacao, "Título", "Texto")
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "perguntas_coordenacao(atualizar=true)" in res["erro"]
    assert "tente novamente" not in res["erro"].casefold()
    assert len(rotas.envios) == 1


async def test_pergunta_avisos_de_privacidade_nao_bloqueiam(ambiente):
    rotas, _ = ambiente()
    res = await C.enviar_pergunta_coordenacao(
        "Colega", "A aluna Maria Souza Lima (tel. 69 99999-0000) não entregou o trabalho."
    )
    assert res["problemas"] == [] and res["token_confirmacao"]
    assert len(res["avisos_privacidade"]) == 2
    assert rotas.envios == []


async def test_pergunta_formulario_indisponivel(monkeypatch):
    ops = portal().replace(
        '<div id="painel-mensagens">',
        '<div id="painel-mensagens"><div class="alert alert-danger"><div class="conteudo"><p><b>'
        "Ops!</b></p><ul><li>Na graduação, somente alunos regulares podem realizar esta "
        "operação.</li></ul></div></div>",
    )
    rotas = Rotas()

    def rota(req, dados):
        if req.method == "POST" and f"form:{MENU['Atendimento ao Aluno']}" in dados:
            return httpx.Response(200, html=ops)
        return rotas(req, dados)

    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=[rota])))
    app.invalidar_cache()
    res = await C.enviar_pergunta_coordenacao("T", "X")
    assert "indisponível" in res["erro"] and "somente alunos regulares" in res["erro"]
    assert rotas.envios == []


# ---------------------------------------------------------- esclarecimento (coordenação)


async def test_esclarecimento_coordenacao_inexistente(ambiente):
    rotas, _ = ambiente(perguntas=["Dúvida sobre estágio"])
    res = await C.responder_esclarecimento_coordenacao("estágio", "Complemento", confirmar=True)
    assert res["enviado"] is False and res["disponivel"] is False
    assert "não oferece" in res["erro"] and "enviar_pergunta_coordenacao" in res["sugestao"]
    assert rotas.envios == [] and rotas.aberturas == []


async def test_esclarecimento_coordenacao_sem_perguntas(ambiente):
    ambiente()
    res = await C.responder_esclarecimento_coordenacao("1", "Texto")
    assert "Não possui perguntas" in res["erro"]


async def test_esclarecimento_coordenacao_quando_existe(ambiente):
    rotas, _ = ambiente(perguntas=["Dúvida sobre estágio"], esclarecimento=True)
    previa = await C.responder_esclarecimento_coordenacao("1", "O estágio é obrigatório.")
    assert previa["enviado"] is False and previa["problemas"] == []
    assert previa["previa"]["item"] == "Dúvida sobre estágio"
    assert previa["previa"]["solicitacao_de_esclarecimento"].startswith("Informe a data")
    assert rotas.envios == []
    res = await confirmar(C.responder_esclarecimento_coordenacao, "1", "O estágio é obrigatório.")
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert rotas.envios[0][2]["form:j_id_jsp_7_12"] == "O estágio é obrigatório."


# ------------------------------------------------------------ esclarecimento (Ouvidoria)


async def test_esclarecimento_ouvidoria_previa_e_confirmacao(ambiente):
    rotas, _ = ambiente()
    previa = await C.responder_esclarecimento_ouvidoria("77/2030", "Foi no bloco A, dia 01/12.")
    assert previa["enviado"] is False and previa["problemas"] == [], previa
    p = previa["previa"]
    assert p["destino"] == "Ouvidoria" and p["dados_do_item"]["Número/Ano"] == "77/2030"
    assert p["resposta"] == "Foi no bloco A, dia 01/12."
    assert "PESSOA" not in str(sem_token(previa))  # dados do manifestante não vazam
    assert rotas.envios == []
    res = await confirmar(C.responder_esclarecimento_ouvidoria, "77/2030", "Foi no bloco A.")
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    _, _, dados = rotas.envios[0]
    assert dados["form:j_id_jsp_7_12"] == "Foi no bloco A."
    assert dados["form:j_id_jsp_7_14"] == "Responder Solicitação"


async def test_esclarecimento_ouvidoria_recusas(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(C.responder_esclarecimento_ouvidoria, "77/2030", "  ")
    assert res["enviado"] is False and "Informe a resposta" in res["erro"]
    res = await C.responder_esclarecimento_ouvidoria("78/2030", "x")
    assert "Nada corresponde" in res["erro"]  # só manifestações aguardando esclarecimento
    res = await C.responder_esclarecimento_ouvidoria("77/2030", "x", confirmar=True)
    assert "NADA foi feito" in res["erro"]
    assert rotas.envios == []


async def test_esclarecimento_ouvidoria_nenhum_pendente(ambiente):
    rotas, _ = ambiente(manifestacao_pendente=False)
    res = await C.responder_esclarecimento_ouvidoria("1", "x")
    assert res["disponivel"] is False and res["enviado"] is False
    assert rotas.aberturas == []


async def test_esclarecimento_ouvidoria_timeout(ambiente):
    _rotas, _ = ambiente(timeout_no_envio=True)
    res = await confirmar(C.responder_esclarecimento_ouvidoria, "77/2030", "Resposta.")
    assert res["resultado_incerto"] is True and res["enviado"] is None
    assert "manifestacoes_ouvidoria(atualizar=true)" in res["erro"]


# ----------------------------------------------------------------------- manifestação


async def test_formulario_externo_devolve_link(ambiente):
    _rotas, fake = ambiente()
    res = await C.formulario_manifestacao_ouvidoria()
    assert res["redirecionamento_externo"] is True and res["disponivel_no_sigaa"] is False
    assert res["link"].startswith(FALABR) and res["sistema"].startswith("Fala.BR")
    assert [p for p, _ in fake.posts if not p.startswith("/sigaa/logar")] == []


async def test_abrir_manifestacao_externa_nao_envia(ambiente):
    rotas, fake = ambiente()
    res = await C.abrir_manifestacao_ouvidoria(
        "Reclamação", "Limpeza", "Texto", sigilo=True, confirmar=True, token_confirmacao="x"
    )
    assert res["enviado"] is False and res["redirecionamento_externo"] is True
    assert res["link"].startswith(FALABR) and "token_confirmacao" not in res
    assert rotas.envios == []
    assert [p for p, _ in fake.posts if not p.startswith("/sigaa/logar")] == []


async def test_formulario_interno_e_assuntos(ambiente):
    rotas, _ = ambiente(contato="interno")
    res = await C.formulario_manifestacao_ouvidoria()
    assert res["disponivel_no_sigaa"] is True and res["redirecionamento_externo"] is False
    assert res["tipos"] == ["Crítica", "Denúncia", "Elogio", "Sugestão"]
    assert res["categorias"] == ["Ensino", "Infraestrutura"]
    assert res["sigilo"]["disponivel"] is True and res["campos_desconhecidos"] == []
    assert rotas.recargas == []
    res = await C.formulario_manifestacao_ouvidoria("infra")
    assert res["categoria"] == {"nome": "Infraestrutura", "assuntos": ["Limpeza"]}
    assert rotas.recargas[0]["formManifestacao:categoria"] == "12"
    assert rotas.envios == []


async def test_manifestacao_previa_e_confirmacao_com_anexo(ambiente, tmp_path):
    rotas, _ = ambiente(contato="interno")
    anexo = tmp_path / "foto do problema.pdf"
    anexo.write_bytes(b"%PDF-1.4 ficticio")
    args = ("Denúncia", "Limpeza", "Banheiro do bloco B sem limpeza há 1 semana.")
    kw = {"categoria": "Infraestrutura", "sigilo": True, "arquivos": [str(anexo)]}
    previa = await C.abrir_manifestacao_ouvidoria(*args, **kw)
    assert previa["enviado"] is False and previa["problemas"] == [], previa
    p = previa["previa"]
    assert (p["tipo"], p["categoria"], p["assunto"]) == ("Denúncia", "Infraestrutura", "Limpeza")
    assert p["titulo"] == "Limpeza" and p["titulo_gerado_do_assunto"] is True
    assert p["sigilo_solicitado"] is True and "APENAS" in p["sigilo_explicacao"]
    assert p["anexos"] == [{"nome": "foto do problema.pdf", "tamanho_bytes": 17}]
    assert rotas.envios == []
    res = await confirmar(C.abrir_manifestacao_ouvidoria, *args, **kw)
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True, res
    assert res["protocolo"] == "123/2030"
    _, _req, campos = rotas.envios[0]
    assert campos["formManifestacao:categoria"][1] == b"12"
    assert campos["formManifestacao:assunto"][1] == b"23"
    assert campos["formManifestacao:tipo"][1] == b"2"
    assert campos["formManifestacao:titulo"][1] == b"Limpeza"
    assert campos["formManifestacao:anonima"][1] == b"on"
    assert campos["formManifestacao:ifuArquivo"] == ("foto do problema.pdf", b"%PDF-1.4 ficticio")
    assert campos["formManifestacao:btn_notificar"][1] == "Cadastrar Manifestação".encode("latin-1")
    assert "formManifestacao:btn_cancelar" not in campos
    assert campos["javax.faces.ViewState"][1] == b"j_id6"  # página recarregada com a categoria


async def test_manifestacao_sem_anexo_e_sem_sigilo(ambiente):
    rotas, _ = ambiente(contato="interno")
    res = await confirmar(
        C.abrir_manifestacao_ouvidoria,
        "Sugestão",
        "Avaliação",
        "Sugiro provas em horário noturno.",
        titulo="Horário das provas",
        categoria="Ensino",
        sigilo=False,
    )
    assert res["enviado"] is True
    campos = rotas.envios[0][2]
    assert "formManifestacao:anonima" not in campos
    # multipart como o navegador; o arquivo vai como parte vazia (o httpx omite filename="")
    assert rotas.envios[0][1].headers["content-type"].startswith("multipart/form-data")
    assert campos["formManifestacao:ifuArquivo"] == (None, b"")
    assert campos["formManifestacao:titulo"][1] == b"Hor\xe1rio das provas"


@pytest.mark.parametrize(
    ("kw", "trecho"),
    [
        ({"sigilo": None}, "Informe sigilo=true"),
        ({"categoria": None}, "Informe categoria do assunto"),
        ({"titulo": "T" * 51}, "máximo é 50"),
        ({"texto": ""}, "Informe o texto da manifestação"),
        ({"tipo": "Pedido"}, "'Pedido' não é uma opção de tipo"),
        ({"assunto": "Matrícula"}, "'Matrícula' não é uma opção de assunto"),
    ],
)
async def test_manifestacao_recusas_locais(ambiente, kw, trecho):
    rotas, _ = ambiente(contato="interno")
    base = {
        "tipo": "Crítica",
        "assunto": "Limpeza",
        "texto": "Texto.",
        "categoria": "Infraestrutura",
        "sigilo": False,
    }
    base.update(kw)
    previa = await C.abrir_manifestacao_ouvidoria(**base)
    assert previa["token_confirmacao"] is None
    assert any(trecho in p for p in previa["problemas"]), previa["problemas"]
    res = await confirmar(C.abrir_manifestacao_ouvidoria, **base)
    assert res["enviado"] is False and rotas.envios == []


async def test_manifestacao_upload_recusado_antes_do_sigaa(ambiente, tmp_path):
    rotas, fake = ambiente(contato="interno")
    segredo = tmp_path / ".env"
    segredo.write_text("SENHA=x")
    res = await C.abrir_manifestacao_ouvidoria(
        "Crítica",
        "Limpeza",
        "Texto",
        categoria="Infraestrutura",
        sigilo=False,
        arquivos=[str(segredo)],
    )
    assert "Por segurança" in res["erro"]
    assert fake.posts == [] and rotas.envios == []


async def test_manifestacao_dois_anexos_recusado(ambiente, tmp_path):
    _rotas, _ = ambiente(contato="interno")
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    previa = await C.abrir_manifestacao_ouvidoria(
        "Crítica",
        "Limpeza",
        "Texto",
        categoria="Infraestrutura",
        sigilo=False,
        arquivos=[str(a), str(b)],
    )
    assert any("aceita 1 anexo" in p for p in previa["problemas"])


async def test_manifestacao_campo_desconhecido(ambiente):
    extra = (
        '<tr><th class="required">CPF do envolvido:</th><td><input type="text" '
        'name="formManifestacao:cpfEnvolvido"/></td></tr>'
    )
    rotas, _ = ambiente(contato="interno", extra_manifestacao=extra)
    res = await confirmar(
        C.abrir_manifestacao_ouvidoria,
        "Crítica",
        "Limpeza",
        "Texto",
        categoria="Infraestrutura",
        sigilo=False,
    )
    assert res["enviado"] is False and "CPF do envolvido" in res["erro"]
    assert rotas.envios == []
    form = await C.formulario_manifestacao_ouvidoria()
    assert form["campos_desconhecidos"] == ["CPF do envolvido"]


async def test_manifestacao_timeout_incerto(ambiente):
    _rotas, _ = ambiente(contato="interno", timeout_no_envio=True)
    res = await confirmar(
        C.abrir_manifestacao_ouvidoria,
        "Crítica",
        "Limpeza",
        "Texto",
        categoria="Infraestrutura",
        sigilo=False,
    )
    assert res["resultado_incerto"] is True and res["enviado"] is None
    assert "manifestacoes_ouvidoria(atualizar=true)" in res["erro"]


async def test_manifestacao_recusada_pelo_sigaa(ambiente):
    recusa = form_manifestacao("12", viewstate="j_id9").replace(
        "<h2>",
        '<div id="painel-erros"><ul class="erros"><li>Mensagem: Campo obrigatório não '
        "informado.</li></ul></div><h2>",
    )
    ambiente(contato="interno", resultado_manifestacao=recusa)
    res = await confirmar(
        C.abrir_manifestacao_ouvidoria,
        "Crítica",
        "Limpeza",
        "Texto",
        categoria="Infraestrutura",
        sigilo=False,
    )
    assert res["enviado"] is False and "O SIGAA recusou a manifestação" in res["erro"]


async def test_anotacoes():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    for nome in (
        "enviar_pergunta_coordenacao",
        "responder_esclarecimento_coordenacao",
        "responder_esclarecimento_ouvidoria",
        "abrir_manifestacao_ouvidoria",
    ):
        assert tools[nome].annotations.read_only_hint is False
        assert "token_confirmacao" in tools[nome].input_schema["properties"]
    assert tools["formulario_manifestacao_ouvidoria"].annotations.read_only_hint is True
