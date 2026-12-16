"""Termo de autorização de produção acadêmica: parsers (HTML sintético com a estrutura real
do SIGAA) e fluxos de consulta e de assinatura (prévia + token) contra o FakeSigaa."""

import json

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import termo_autorizacao as T

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from . import ensino_escritas_comum as C

BASE = "/sigaa/biblioteca/publicacoes_academicas"
LISTA_PATH = f"{BASE}/listaPublicacoesAcademicasDiscente.jsf"
FORM_PATH = f"{BASE}/assinaTermoAutorizacaoPublicacaoAcademica.jsf"
F = "formAssinaTermoAutorizacao"
TEXTO = (
    "Na qualidade de titular dos direitos de autor da publicação, autorizo a instituição a "
    "disponibilizar gratuitamente, sem ressarcimento dos direitos autorais, o documento."
)
PESSOAIS = ("000.000.000-00", "ALUNO FICTICIO", "ORIENTADOR FICTICIO", "aluno@exemplo.com")


def _icone(titulo: str, chave: str, param: str, valor: str, img: str) -> str:
    return (
        f'<a href="#" id="formListaTermosAutorizacaoPublicacoes:{chave}" title="{titulo}" '
        "onclick=\"if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById("
        f"'formListaTermosAutorizacaoPublicacoes'),{{'formListaTermosAutorizacaoPublicacoes:"
        f"{chave}':'formListaTermosAutorizacaoPublicacoes:{chave}','{param}':'{valor}'}},'');}}"
        f'return false"><img src="/sigaa/img/{img}"/></a>'
    )


def _producao(ata: str, titulo: str, status_termo: str, idp: str, assinada: bool) -> str:
    view = _icone(
        "Visualizar Termo de Autorização", "v" + idp, "idTermoAutorizacao", "9", "view.gif"
    )
    assinar = _icone(
        "Assinar Termo de Autorização", "a" + idp, "idPublicacaoAcademica", idp, "check.png"
    )
    return f"""
    <tr class="destaqueSubmissao">
      <td style="text-align: right;">{ata}</td><td>{titulo}</td>
      <td style="text-align: center;">VERSÃO FINAL VALIDADA</td>
      <td style="text-align: center;"><span style="color:red">{status_termo}</span></td>
      <td>{view if assinada else ""}</td><td>{"" if assinada else assinar}</td><td></td>
    </tr>"""


def lista(assinada: bool = False, vazia: bool = False) -> str:
    if vazia:
        corpo = (
            '<tr><td colspan="6" style="text-align: center; color: red;"> Não existem '
            "Publicações Acadêmicas</td></tr>"
        )
        n = 0
    else:
        status = "ASSINADO" if assinada else "NÃO ASSINADO"
        corpo = f"""<tbody><tr style="background-color: #DEDFE3;">
          <th>Ata</th><th>Título</th><th>Status</th><th>Status do Termo de Autorização</th>
          <th> </th><th> </th><th> </th></tr>
          {_producao("12", "Estudo Fictício sobre Grafos", status, "501", assinada)}
          {_producao("15", "Outro Trabalho Fictício", "ASSINADO", "502", True)}
        </tbody>"""
        n = 2
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2> Portal do Discente > Emissão de Termos de Autorização de Produções Acadêmicas </h2>
<div class="descricaoOperacao"><p>Caro Discente,</p>
<ul><li><a href="http://repositorio.exemplo.br" target="_blanck">http://repositorio.exemplo.br</a></li></ul></div>
<form id="formListaTermosAutorizacaoPublicacoes" name="formListaTermosAutorizacaoPublicacoes"
      method="post" action="{LISTA_PATH}">
<input type="hidden" name="formListaTermosAutorizacaoPublicacoes" value="formListaTermosAutorizacaoPublicacoes"/>
<table class="listagem" style="width: 100%;"><caption> Produções Acadêmicas ( {n} ) </caption>
{corpo}
<tfoot><tr><td colspan="7"><input type="submit" name="formListaTermosAutorizacaoPublicacoes:btcancelar" value="Cancelar"/></td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id7"/>
</form></body></html>
"""


def formulario(embargada: bool = False, extra: str = "", erro: str = "", texto: str = TEXTO) -> str:
    embargo = (
        f"""
      <tr id="dataEmbargo"><th class="obrigatorio"> Disponibilização Pública a Partir do Dia: </th>
        <td colspan="3"><input type="text" id="{F}:dataAPartirDoDia" name="{F}:dataAPartirDoDia"
          value="16/12/2027" size="10" maxlength="10"/><img src="/sigaa/img/calendario.gif"/></td></tr>
      <tr id="justificativa"><th>Justificativa do Embargo</th>
        <td colspan="5"><textarea id="{F}:justificativa" name="{F}:justificativa" rows="2" cols="60"></textarea></td></tr>"""
        if embargada
        else ""
    )
    painel = f'<div id="painel-erros"><ul class="erros"><li>{erro}</li></ul></div>' if erro else ""
    marcada = (' checked="checked"', "") if not embargada else ("", ' checked="checked"')
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{painel}
<form id="{F}" name="{F}" method="post" action="{FORM_PATH}" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="{F}" value="{F}"/>
<h2>Portal do Discente > Termo de Autorização para Produções Acadêmicas</h2>
<div class="descricaoOperacao"><p>Assine o termo de autorização abaixo.</p></div>
<table class="formulario"><caption>Termo de Autorização para Produções Acadêmicas</caption>
  <tr><td colspan="6" style="text-align: justify; font-weight: bold; padding: 30px;">
    <table><tbody style="background: none;"><tr><td>{texto}</td></tr></tbody></table></td></tr>
  <tr><td colspan="6" class="subFormulario">Identificação do Autor</td></tr>
  <tr><td colspan="6"><table class="visualizacao" style="width: 100%;">
    <tr><th width="15%">Autor:</th><td colspan="5">ALUNO FICTICIO</td></tr>
    <tr><th>Identidade:</th><td colspan="5">0000000 - SSP / RO</td></tr>
    <tr><th>CPF:</th><td colspan="5">000.000.000-00</td></tr>
    <tr><th>E-mail:</th><td colspan="5">aluno@exemplo.com</td></tr>
    <tr><th>Telefone:</th><td colspan="5">(69) 90000-0000</td></tr>
  </table></td></tr>
  <tr><td colspan="6" class="subFormulario">Dados da Produção</td></tr>
  <tr><td colspan="6"><table style="width: 100%;" class="visualizacao">
    <tr><th width="15%">Título:</th><td colspan="5">Estudo Fictício sobre Grafos</td></tr>
    <tr><th>Palavras-chave:</th><td colspan="5">grafos; teste</td></tr>
    <tr><th>Data da Defesa:</th><td colspan="2">01/12/2026</td><th>Titulação:</th><td colspan="2"></td></tr>
    <tr><th>Instituição de Defesa:</th><td colspan="2"> UNIVERSIDADE FICTICIA/UF </td>
        <th>CNPJ:</th><td colspan="2"> 00.000.000/0001-00 </td></tr>
  </table></td></tr>
  <tr><td colspan="6" class="subFormulario">Orientador / Membros da banca</td></tr>
  <tr><td colspan="6"><table style="width: 100%;" class="visualizacao">
    <tr><th>Orientador:</th><td>ORIENTADOR FICTICIO</td><th>CPF:</th><td>000.000.000-00</td></tr>
  </table></td></tr>
  <tr><td colspan="6" class="subFormulario">Informações Sobre a Autorização</td></tr>
  <tr><th style="width: 30%;">Agência de Fomento:</th><td colspan="5">
    <select id="{F}:instituicaoFormento" name="{F}:instituicaoFormento" size="1">
      <option value="0">-- Selecione a Instituição de Fomento --</option>
      <option value="10">CNPQ - CONSELHO NACIONAL FICTICIO</option>
      <option value="20">CAPES - COORDENACAO FICTICIA</option>
    </select></td></tr>
  <tr><th>Liberação para Disponibilização:</th><td colspan="2">
    <table id="{F}:tipoPublicacao"><tr>
      <td><input type="radio" name="{F}:tipoPublicacao" id="{F}:tipoPublicacao:0" value="false"{marcada[0]} onclick="submit();"/><label for="{F}:tipoPublicacao:0"> Pública</label></td>
      <td><input type="radio" name="{F}:tipoPublicacao" id="{F}:tipoPublicacao:1" value="true"{marcada[1]} onclick="submit();"/><label for="{F}:tipoPublicacao:1"> Embargada</label></td>
    </tr></table></td></tr>
  {embargo}
  <tr><td colspan="6"><div class="confirmaSenha" style="width:50%; margin: 0 auto;">
    <table align="center" width="100%" class="subFormulario confirmacao"><caption>Confirme Sua Senha</caption><tbody>
      <input type="hidden" id="{F}:inputHiddenOpcaoExibir" name="{F}:inputHiddenOpcaoExibir" value="2"/>
      <input type="hidden" id="apenasSenha" name="apenasSenha" value="true" />
      {extra}
      <tr><th class="obrigatorio">Senha: &nbsp;</th><td><input type="password" id="{F}:senha" name="{F}:senha" value="" size="20"/></td></tr>
    </tbody></table></div></td></tr>
  <tfoot><tr><td colspan="6">
    <input type="submit" name="{F}:emitirTermoAutorizacao" id="{F}:emitirTermoAutorizacao" value="Assinar Termo de Autorização" onclick="return confirm('Confirma a autorização para disponibilização? Essa operação não poderá ser desfeita.');"/>
    <input type="submit" name="{F}:btcancelar" id="{F}:btcancelar" value="Cancelar"/>
  </td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id8"/>
</form></body></html>
"""


def acompanhamento(msg: str) -> str:
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="info"><li>{msg}</li></ul></div>
<h2>Portal do Discente > Acompanhar Procedimentos após Defesa de TCC</h2>
</body></html>"""


CPF_EXTRA = (
    f'<tr><th class="obrigatorio">CPF:</th><td><input type="text" name="{F}:cpf" '
    'id="cpf"/></td></tr>'
)


class Rotas:
    def __init__(self, senha_valida="certa", vazia=False, rerender_extra="", falha=None):
        self.senha_valida = senha_valida
        self.vazia = vazia
        self.rerender_extra = rerender_extra
        self.falha = falha
        self.form_extra = ""
        self.texto = TEXTO
        self.assinada = False
        self.aberturas: list[str] = []
        self.rerenders: list[dict] = []
        self.finais: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == C.PORTAL_PATH:
            return C.html(C.portal())
        if req.method != "POST":
            return None
        if path == C.PORTAL_PATH and C.clicou(dados, "termo_autorizacao"):
            return C.html(lista(self.assinada, self.vazia))
        if path == LISTA_PATH and "idPublicacaoAcademica" in dados:
            self.aberturas.append(dados["idPublicacaoAcademica"])
            return C.html(formulario(extra=self.form_extra, texto=self.texto))
        if path == LISTA_PATH and "idTermoAutorizacao" in dados:
            raise AssertionError("Visualizar Termo nunca deve ser clicado")
        if path == FORM_PATH:
            embargada = dados.get(f"{F}:tipoPublicacao") == "true"
            if f"{F}:emitirTermoAutorizacao" not in dados:
                self.rerenders.append(dados)
                if self.falha == "timeout_rerender":
                    raise httpx.ReadTimeout("lento", request=req)
                return C.html(formulario(embargada, extra=self.rerender_extra, texto=self.texto))
            self.finais.append(dados)
            if self.falha == "timeout":
                raise httpx.ReadTimeout("lento", request=req)
            if dados.get(f"{F}:senha") != self.senha_valida:
                return C.html(formulario(embargada, erro="Senha não confere."))
            self.assinada = True
            if embargada:
                return C.html(
                    acompanhamento("Termo de Autorização submetido para análise do embargo.")
                )
            return C.html(acompanhamento("Termo de Autorização assinado com sucesso."))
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


# ----------------------------------------------------------------------------- parsers


def test_parse_lista():
    itens, msgs = T.parse_lista(lista())
    assert msgs == [] and len(itens) == 2
    p = itens[0].producao
    assert (p.indice, p.ata, p.titulo, p.status_termo) == (
        1,
        "12",
        "Estudo Fictício sobre Grafos",
        "NÃO ASSINADO",
    )
    assert p.status == "VERSÃO FINAL VALIDADA" and p.pode_assinar is True
    assert itens[0].id_producao == "501" and p.acoes_disponiveis == ["Assinar Termo de Autorização"]
    assert itens[1].producao.pode_assinar is False and itens[1].link_assinar is None


def test_parse_lista_vazia():
    itens, msgs = T.parse_lista(lista(vazia=True))
    assert itens == [] and msgs == ["Não existem Publicações Acadêmicas"]


def test_parse_lista_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        T.parse_lista("<html><body><p>nova</p></body></html>")


def test_parse_formulario():
    f = T.parse_formulario(formulario())
    assert f.texto_termo == TEXTO
    assert f.dados_producao == {
        "Título": "Estudo Fictício sobre Grafos",
        "Palavras-chave": "grafos; teste",
        "Data da Defesa": "01/12/2026",
        "Instituição de Defesa": "UNIVERSIDADE FICTICIA/UF",
        "CNPJ": "00.000.000/0001-00",
    }
    assert f.agencias == [
        ("10", "CNPQ - CONSELHO NACIONAL FICTICIO"),
        ("20", "CAPES - COORDENACAO FICTICIA"),
    ]
    assert f.campo_disponibilizacao == f"{F}:tipoPublicacao"
    assert f.opcoes_disponibilizacao == {"false": "Pública", "true": "Embargada"}
    assert f.campo_senha == f"{F}:senha" and f.campo_data_embargo is None
    assert f.botao_assinar == (f"{F}:emitirTermoAutorizacao", "Assinar Termo de Autorização")
    assert f.campos_desconhecidos == []
    assert not any(p in json.dumps(f.dados_producao, ensure_ascii=False) for p in PESSOAIS)


def test_parse_formulario_embargada_e_campo_desconhecido():
    f = T.parse_formulario(formulario(embargada=True, extra=CPF_EXTRA))
    assert f.campo_data_embargo == f"{F}:dataAPartirDoDia"
    assert f.campo_justificativa == f"{F}:justificativa"
    assert f.campos_desconhecidos == ["CPF"]


def test_escolher():
    itens, _ = T.parse_lista(lista())
    assert T.escolher(itens, "2").id_producao is None
    assert T.escolher(itens, "grafos").id_producao == "501"
    assert T.escolher(itens, "15").producao.indice == 2  # número da ata
    with pytest.raises(SigaaError, match="ambígua"):
        T.escolher(itens, "fictício")
    with pytest.raises(SigaaError, match="não encontrada"):
        T.escolher(itens, "dissertação")


def test_normalizar():
    assert T.normalizar_disponibilizacao("Pública") == "publica"
    assert T.normalizar_disponibilizacao("EMBARGADA") == "embargada"
    with pytest.raises(SigaaError):
        T.normalizar_disponibilizacao("privada")
    assert str(T.normalizar_data("05/01/2028")) == "2028-01-05"
    assert str(T.normalizar_data("2028-01-05")) == "2028-01-05"
    assert T.normalizar_data("31/02/2028") is None


# ----------------------------------------------------------------------------- integração


async def test_termo_autorizacao_producao(ambiente):
    rotas, _fake = ambiente()
    res = await T.termo_autorizacao_producao("1")
    assert res["pode_assinar"] is True and res["texto_termo"] == TEXTO
    assert res["producao"]["titulo"] == "Estudo Fictício sobre Grafos"
    assert [o["valor"] for o in res["opcoes"]["disponibilizacao"]] == ["publica", "embargada"]
    assert res["opcoes"]["agencias_fomento"][0].startswith("CNPQ")
    assert res["confirmacao_exigida"] and res["campos_desconhecidos"] == []
    texto = json.dumps(res, ensure_ascii=False)
    assert not any(p in texto for p in PESSOAIS) and "certa" not in texto
    assert rotas.aberturas == ["501"] and rotas.rerenders == rotas.finais == []


async def test_termo_ja_assinado_nao_abre_visualizar(ambiente):
    rotas, _fake = ambiente()
    res = await T.termo_autorizacao_producao("2")
    assert res["pode_assinar"] is False and res["texto_termo"] is None
    assert "ASSINADO" in res["observacao"] and rotas.aberturas == []


async def test_previa_publica_sem_confirmar(ambiente):
    rotas, _fake = ambiente()
    res = await T.assinar_termo_autorizacao("grafos", agencia_fomento="capes")
    assert res["assinado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["texto_termo"] == TEXTO and p["dados_producao"]["Título"]
    assert p["opcoes_escolhidas"] == {
        "disponibilizacao": "Pública",
        "agencia_fomento": "CAPES - COORDENACAO FICTICIA",
        "data_embargo": None,
        "justificativa_embargo": None,
    }
    assert "ACEITA o texto do termo" in res["aviso"]
    texto = json.dumps(sem_token(res), ensure_ascii=False)
    assert not any(x in texto for x in PESSOAIS) and "certa" not in texto
    assert rotas.rerenders == rotas.finais == []


async def test_confirmar_sem_token_nao_assina(ambiente):
    rotas, _fake = ambiente()
    res = await T.assinar_termo_autorizacao("1", confirmar=True)
    assert res["assinado"] is False and "token_confirmacao" in res["erro"]
    assert rotas.finais == [] and rotas.rerenders == []


async def test_assinatura_publica_confirmada(ambiente):
    rotas, _fake = ambiente()
    app._cache["diploma:producoes"] = (0.0, "velho")
    res = await confirmar(T.assinar_termo_autorizacao, "1", "publica", "cnpq")
    assert res["assinado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["verificado_na_lista"] is True and res["status_termo"] == "ASSINADO"
    assert "diploma:producoes" not in app._cache
    assert rotas.rerenders == []
    (dados,) = rotas.finais
    assert dados[f"{F}:tipoPublicacao"] == "false" and dados[f"{F}:instituicaoFormento"] == "10"
    assert dados[f"{F}:senha"] == "certa" and dados["apenasSenha"] == "true"
    assert dados[f"{F}:emitirTermoAutorizacao"] == "Assinar Termo de Autorização"
    assert f"{F}:btcancelar" not in dados and dados["javax.faces.ViewState"] == "j_id8"
    assert "certa" not in json.dumps(res, ensure_ascii=False)


async def test_assinatura_embargada_confirmada(ambiente):
    rotas, _fake = ambiente()
    res = await confirmar(
        T.assinar_termo_autorizacao,
        "1",
        "embargada",
        data_embargo="2028-01-05",
        justificativa_embargo="Pedido de patente nº 123 (fictício)",
    )
    assert res["assinado"] is True and res["confirmado_pelo_sigaa"] is True
    assert any("submetido para análise" in m for m in res["mensagens"])
    (rerender,) = rotas.rerenders  # "Embargada" recarrega a página, sem botão
    assert (
        rerender[f"{F}:tipoPublicacao"] == "true" and f"{F}:emitirTermoAutorizacao" not in rerender
    )
    assert rerender.get(f"{F}:senha", "") == ""
    (final,) = rotas.finais
    assert final[f"{F}:dataAPartirDoDia"] == "05/01/2028"
    assert final[f"{F}:justificativa"] == "Pedido de patente nº 123 (fictício)"
    assert final[f"{F}:instituicaoFormento"] == "0"


async def test_problemas_de_embargo(ambiente):
    ambiente()
    res = await T.assinar_termo_autorizacao("1", "embargada")
    probs = " ".join(res["problemas"])
    assert res["token_confirmacao"] is None
    assert "data_embargo" in probs and "justificativa_embargo" in probs
    res = await T.assinar_termo_autorizacao(
        "1", "embargada", data_embargo="01/01/2020", justificativa_embargo="x" * 251
    )
    probs = " ".join(res["problemas"])
    assert "data futura" in probs and "251 caracteres" in probs
    res = await T.assinar_termo_autorizacao("1", "publica", data_embargo="01/01/2030")
    assert "só valem com" in res["problemas"][0]


async def test_senha_recusada(ambiente):
    ambiente(senha_valida="outra")
    res = await confirmar(T.assinar_termo_autorizacao, "1")
    assert res["assinado"] is False and "Senha não confere" in res["erro"]
    assert res["erro"].startswith("O SIGAA recusou a assinatura do termo")


async def test_campo_desconhecido_na_previa(ambiente):
    rotas, _fake = ambiente()
    rotas.form_extra = CPF_EXTRA
    res = await confirmar(T.assinar_termo_autorizacao, "1")
    assert res["assinado"] is False and "CPF" in res["erro"]
    assert rotas.finais == [] and rotas.rerenders == []


async def test_campo_desconhecido_na_etapa_final(ambiente):
    rotas, _fake = ambiente(rerender_extra=CPF_EXTRA)
    res = await confirmar(
        T.assinar_termo_autorizacao,
        "1",
        "embargada",
        data_embargo="05/01/2028",
        justificativa_embargo="Patente",
    )
    assert res["assinado"] is False and "NÃO foi assinado" in res["erro"]
    assert res["campos_desconhecidos"] == ["CPF"] and rotas.finais == []


async def test_texto_ausente_bloqueia(ambiente):
    rotas, _fake = ambiente()
    rotas.texto = ""
    res = await T.assinar_termo_autorizacao("1")
    assert res["token_confirmacao"] is None and "Texto do termo" in res["problemas"][0]


async def test_timeout_na_assinatura_e_resultado_incerto(ambiente):
    ambiente(falha="timeout")
    res = await confirmar(T.assinar_termo_autorizacao, "1")
    assert res["assinado"] is None and res["resultado_incerto"] is True
    assert "producoes_academicas(atualizar=true)" in res["erro"]


async def test_timeout_ao_escolher_embargada_nada_assinado(ambiente):
    rotas, _fake = ambiente(falha="timeout_rerender")
    res = await confirmar(
        T.assinar_termo_autorizacao,
        "1",
        "embargada",
        data_embargo="05/01/2028",
        justificativa_embargo="Patente",
    )
    assert "nada foi assinado" in res["erro"] and "resultado_incerto" not in res
    assert rotas.finais == []


async def test_sem_producoes(ambiente):
    _rotas, _fake = ambiente(vazia=True)
    res = await confirmar(T.assinar_termo_autorizacao, "1")
    assert "Nenhuma produção acadêmica" in res["erro"]
    assert "Não existem Publicações Acadêmicas" in res["erro"]
    res = await T.termo_autorizacao_producao("1")
    assert "Nenhuma produção acadêmica" in res["erro"]


async def test_ja_assinado_recusa(ambiente):
    rotas, _fake = ambiente()
    res = await T.assinar_termo_autorizacao("2")
    assert "não oferece 'Assinar" in res["erro"] and rotas.aberturas == []


async def test_agencia_inexistente(ambiente):
    ambiente()
    res = await T.assinar_termo_autorizacao("1", agencia_fomento="fapesp")
    assert "não encontrado" in res["erro"] and "CNPQ" in res["erro"]


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["termo_autorizacao_producao"].annotations.read_only_hint is True
    t = tools["assinar_termo_autorizacao"]
    assert t.annotations.read_only_hint is False and t.annotations.idempotent_hint is False
    assert {"confirmar", "token_confirmacao"} <= set(t.input_schema["properties"])
    assert "senha" not in t.input_schema["properties"]
