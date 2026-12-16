"""Validação de documentos para registro de diploma: parsers (HTML sintético com a estrutura
real) e fluxos de consulta e de escrita (prévia + token) contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import validacao_diploma as V
from sigaa_mcp.parsers import soup_of

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from . import ensino_escritas_comum as C

FORM_PATH = "/sigaa/diplomas/documentos_diploma/form_solicitacao_discente.jsf"
LISTA_PATH = "/sigaa/diplomas/documentos_diploma/solicitacoes.jsf"
IDENTIDADE = "Documento de Identificação (identidade, habilitação, etc.)"
CERTIDAO = "Certidão de Nascimento ou Casamento"
DOCS = [IDENTIDADE, CERTIDAO]
BOTAO = "j_id_jsp_7_2:j_id_jsp_7_18"


def campo(i: int) -> str:
    return f"j_id_jsp_7_2:j_id_jsp_7_5:{i}:j_id_jsp_7_8"


DESCRICAO = f"""
<div class="descricaoOperacao" style="width:90%;">
  <p><b>Caro(a) discente,</b></p>
  <p>Os seguintes documentos terão de ser obrigatoriamente validados pela coordenação do seu
  curso para que seu registro de diploma seja realizado.</p>
  <ul>{"".join(f"<li> {d} </li>" for d in DOCS)}</ul>
  <p>Os documentos devem ser enviados de forma que estejam legíveis e em formato PDF. Fique
  atento(a) à situação da sua solicitação.</p>
</div>
<table class="visualizacao" style="width: 90%;"><tr><td>
  <table class="subFormulario dados_discente"><tbody>
    <tr><th>Matrícula:</th><td>000000000</td></tr><tr><th>Nome:</th><td>ALUNO FICTICIO</td></tr>
    <tr><th>CPF:</th><td>000.000.000-00</td></tr><tr><th>Curso:</th><td>CURSO FICTICIO</td></tr>
  </tbody></table></td></tr></table>
"""


def formulario(enviados: dict[int, str] | None = None, extra: str = "", erro: str = "") -> str:
    enviados = enviados or {}
    linhas = []
    for i, doc in enumerate(DOCS):
        if i in enviados:
            valor = (
                f'<a href="#" onclick="jsfcljs(document.getElementById(\'j_id_jsp_7_2\'),'
                f"{{'j_id_jsp_7_2:j_id_jsp_7_5:{i}:baixar':'x'}},'_blank');return false\">"
                f'{enviados[i]}</a> &nbsp; <a href="#" onclick="A4J.AJAX.Submit(\'_viewRoot\','
                '\'j_id_jsp_7_2\',event,{});return false;"><img src="/sigaa/img/trocar.gif" '
                'title="Alterar Arquivo"/>Alterar Arquivo</a>'
            )
        else:
            valor = (
                f'<input id="{campo(i)}" name="{campo(i)}" onchange="submit();" '
                'style="width:65%;" type="file"/>'
            )
        linhas.append(
            f'<tr><th class="obrigatorio" width="35%"><label> {doc}:</label></th>'
            f'<td colspan="2">{valor}</td></tr>'
        )
    painel = f'<div id="painel-erros"><ul class="erros"><li>{erro}</li></ul></div>' if erro else ""
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>{painel}
<h2> Portal do Discente &gt; Documentos para Registro de Diploma</h2>
{DESCRICAO}
<form action="{FORM_PATH}" enctype="multipart/form-data" id="j_id_jsp_7_2" method="post"
      name="j_id_jsp_7_2">
<input name="j_id_jsp_7_2" type="hidden" value="j_id_jsp_7_2"/>
<div class="infoAltRem"><img src="/sigaa/img/trocar.gif"/>: Alterar Arquivo</div>
<table class="formulario"><caption>Documentos para Registro de Diploma</caption></table>
<table class="formulario"><tbody><tr id="j_id_jsp_7_2:documento"><td colspan="2">
  <table class="subFormulario" style="width: 100%;">{"".join(linhas)}</table>
  {extra}
</td></tr></tbody>
<tfoot><tr><td colspan="2">
  <input name="{BOTAO}" type="submit" value="Submeter"/><input name="j_id_jsp_7_2:j_id_jsp_7_19" type="submit" value="&lt;&lt; Voltar"/><input name="j_id_jsp_7_2:j_id_jsp_7_20" type="submit" value="Cancelar"/>
</td></tr></tfoot></table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form></body></html>
"""


def lista(*solicitacoes: tuple[str, str]) -> str:
    linhas = "".join(
        f'<tr class="linhaPar"><td style="text-align: center;">{d}</td>'
        f'<td style="text-align: center;">{s}</td><td class="td-botoes"><a href="#" '
        "onclick=\"jsfcljs(document.getElementById('j_id_jsp_8_1'),{'j_id_jsp_8_1:v':'v',"
        "'id':'5'},'');return false\"><img src=\"/sigaa/img/view.gif\" "
        'title="Visualizar Solicitação"/></a></td></tr>'
        for d, s in solicitacoes
    )
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2> Portal do Discente &gt; Solicitações de Validação de Documentos para Registro de Diploma</h2>
<form id="j_id_jsp_8_1" name="j_id_jsp_8_1" method="post" action="{LISTA_PATH}">
<input type="hidden" name="j_id_jsp_8_1" value="j_id_jsp_8_1"/>
{DESCRICAO}
<div class="infoAltRem"><img src="/sigaa/img/adicionar.gif"/><a href="#" id="j_id_jsp_8_1:novaSolicitacao" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('j_id_jsp_8_1'),{{'j_id_jsp_8_1:novaSolicitacao':'j_id_jsp_8_1:novaSolicitacao'}},'');}}return false">Cadastrar Nova Solicitação</a>
<img src="/sigaa/img/view.gif"/>: Visualizar Solicitação</div>
<table class="listagem" style="width: 95%;"><caption>Solicitações Encontradas</caption>
<thead><tr><td>Data da Solicitação</td><td>Situação</td><td colspan="1"></td></tr></thead>
<tbody>{linhas}</tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id5"/>
</form></body></html>
"""


SUCESSO = C.portal().replace(
    '<div id="painel-mensagens">',
    '<div id="painel-erros"><ul class="info"><li>Operação realizada com sucesso!</li></ul></div>'
    '<div id="painel-mensagens">',
)


class Rotas:
    def __init__(self, inicial=None, form_extra="", final="sucesso", falha_anexo=None):
        self.inicial = inicial  # None = formulário direto; senão o HTML da 1ª página
        self.form_extra = form_extra
        self.final = final
        self.falha_anexo = falha_anexo
        self.enviados: dict[int, str] = {}
        self.anexos: list[httpx.Request] = []
        self.submetidos: list[httpx.Request] = []

    def _form(self, extra="", erro=""):
        return C.html(formulario(self.enviados, extra or self.form_extra, erro))

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == C.PORTAL_PATH:
            return C.html(C.portal())
        if req.method != "POST":
            return None
        if path == C.PORTAL_PATH and C.clicou(dados, "validacao_diploma"):
            if self.submetidos:
                return C.html(lista(("16/12/2026 às 10:00", "Solicitada")))
            return C.html(self.inicial) if self.inicial else self._form()
        if path == LISTA_PATH and "j_id_jsp_8_1:novaSolicitacao" in dados:
            return self._form()
        if path == FORM_PATH:
            partes = C.partes_multipart(req)
            if BOTAO in partes:
                self.submetidos.append(req)
                if self.final == "timeout":
                    raise httpx.ReadTimeout("lento", request=req)
                if self.final == "erro":
                    return self._form(erro="Arquivo ilegível.")
                return C.html(SUCESSO)
            self.anexos.append(req)
            if self.falha_anexo == "timeout":
                raise httpx.ReadTimeout("lento", request=req)
            if self.falha_anexo == "erro":
                return self._form(erro="Arquivo inválido.")
            for nome, (arquivo, _conteudo) in partes.items():
                if arquivo:
                    i = next(i for i in range(len(DOCS)) if campo(i) == nome)
                    self.enviados[i] = arquivo
            if self.falha_anexo == "campo_novo" and len(self.enviados) == len(DOCS):
                return self._form(extra=CAMPO_NOVO)
            return self._form()
        return None


CAMPO_NOVO = '<p>Observação: <input type="text" name="j_id_jsp_7_2:obs"/></p>'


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


@pytest.fixture
def pdfs(tmp_path):
    rg = tmp_path / "rg.pdf"
    rg.write_bytes(b"%PDF-1.4 rg ficticio")
    certidao = tmp_path / "certidao.pdf"
    certidao.write_bytes(b"%PDF-1.4 certidao ficticia")
    return {"identificação": str(rg), "certidao": str(certidao)}


def _posts_form(fake: FakeSigaa) -> list[str]:
    return [p for p, _ in fake.posts if p == FORM_PATH]


# ----------------------------------------------------------------------------- parsers


def test_parse_formulario():
    p = V.parse_pagina(formulario())
    f = p.formulario
    assert [d.tipo for d in f.documentos] == DOCS
    assert all(d.obrigatorio for d in f.documentos)
    assert f.documentos[0].campo_arquivo == campo(0) and f.documentos[0].arquivo_escolhido is None
    assert f.botao_submeter == (BOTAO, "Submeter") and f.campos_desconhecidos == []
    assert p.documentos_obrigatorios == DOCS and p.exige_pdf is True
    assert p.solicitacoes == [] and p.pode_cadastrar_nova is False


def test_parse_formulario_com_arquivo_escolhido_e_campo_desconhecido():
    f = V.parse_pagina(formulario({0: "rg.pdf"}, extra=CAMPO_NOVO)).formulario
    assert f.documentos[0].campo_arquivo is None and f.documentos[0].arquivo_escolhido == "rg.pdf"
    assert f.documentos[1].campo_arquivo == campo(1)
    assert f.campos_desconhecidos == ["j_id_jsp_7_2:obs"]


def test_parse_lista_sem_dados_pessoais():
    p = V.parse_pagina(
        lista(("01/12/2026 às 09:30", "Negada"), ("05/12/2026 às 10:00", "Validada"))
    )
    assert p.formulario is None and p.pode_cadastrar_nova is True
    assert [(s.data, s.situacao) for s in p.solicitacoes] == [
        ("2026-12-01", "Negada"),
        ("2026-12-05", "Validada"),
    ]
    r = V.resumo(p)
    assert r["pode_solicitar"] is True and r["solicitacao_pendente"] is False
    assert "000.000.000-00" not in str(r) and "ALUNO" not in str(r)


def test_parse_portal_com_ops():
    p = V.parse_pagina(C.portal(C.ops("Você não possui permissão.")))
    assert p.formulario is None and p.mensagens == ["Ops! Você não possui permissão."]


def test_parse_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        V.parse_pagina("<html><body><p>Nova</p></body></html>")


def test_associar_documentos():
    docs = V.parse_formulario(soup_of(formulario())).documentos
    ok, probs = V.associar_documentos(docs, ["2", "documento de identificacao"])
    assert probs == [] and ok["2"].tipo == CERTIDAO and ok["documento de identificacao"] is docs[0]
    _, probs = V.associar_documentos(docs, ["de"])
    assert "ambíguo" in probs[0]
    _, probs = V.associar_documentos(docs, ["Histórico"])
    assert "desconhecido" in probs[0] and IDENTIDADE in probs[0]
    _, probs = V.associar_documentos(docs, ["1", "identidade"])
    assert "mais de uma vez" in probs[0]


# ----------------------------------------------------------------------------- integração


async def test_documentos_validacao_diploma(ambiente):
    _rotas, fake = ambiente()
    res = await V.documentos_validacao_diploma()
    assert res["documentos_obrigatorios"] == DOCS and res["formato_exigido"] == "PDF"
    assert res["pode_solicitar"] is True and res["solicitacoes"] == []
    assert res["campos_formulario"][0] == {"tipo": IDENTIDADE, "obrigatorio": True}
    assert _posts_form(fake) == []


async def test_documentos_com_solicitacao_pendente(ambiente):
    ambiente(inicial=lista(("10/12/2026 às 08:00", "Solicitada")))
    res = await V.documentos_validacao_diploma()
    assert res["solicitacao_pendente"] is True and res["pode_solicitar"] is False
    assert res["solicitacoes"][0]["situacao"] == "Solicitada"


async def test_previa_sem_confirmar_nao_envia(ambiente, pdfs):
    rotas, fake = ambiente()
    res = await V.solicitar_validacao_documentos(pdfs)
    assert res["solicitado"] is False and res["problemas"] == [] and res["token_confirmacao"]
    docs = res["previa"]["documentos"]
    assert [(d["tipo"], d["arquivo"]) for d in docs] == [
        (IDENTIDADE, "rg.pdf"),
        (CERTIDAO, "certidao.pdf"),
    ]
    assert "OFICIAL" in res["aviso"] and res["avisos"] == []
    assert _posts_form(fake) == [] and rotas.anexos == []
    assert "000.000.000-00" not in str(sem_token(res))


async def test_confirmar_sem_token_nao_envia(ambiente, pdfs):
    _rotas, fake = ambiente()
    res = await V.solicitar_validacao_documentos(pdfs, confirmar=True)
    assert res["solicitado"] is False and "token_confirmacao" in res["erro"]
    assert _posts_form(fake) == []


async def test_envio_confirmado(ambiente, pdfs):
    rotas, _fake = ambiente()
    app._cache["validacao_diploma:documentos"] = (0.0, "velho")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert res["solicitado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["verificado_na_lista"] is True and res["solicitacao"]["situacao"] == "Solicitada"
    assert "validacao_diploma:documentos" not in app._cache
    # um POST por arquivo (como o onchange do navegador), sem o botão Submeter
    assert len(rotas.anexos) == 2
    p1, p2 = (C.partes_multipart(r) for r in rotas.anexos)
    assert p1[campo(0)] == ("rg.pdf", b"%PDF-1.4 rg ficticio") and BOTAO not in p1
    assert p2[campo(1)] == ("certidao.pdf", b"%PDF-1.4 certidao ficticia") and campo(0) not in p2
    assert p1["javax.faces.ViewState"] == (None, b"j_id3")
    # Submeter no fim, sem arquivos e sem Voltar/Cancelar
    (final,) = rotas.submetidos
    pf = C.partes_multipart(final)
    assert pf[BOTAO] == (None, b"Submeter")
    assert not any(arq for arq, _ in pf.values())
    assert "j_id_jsp_7_2:j_id_jsp_7_20" not in pf and "j_id_jsp_7_2:j_id_jsp_7_19" not in pf


async def test_lista_com_validada_abre_nova_solicitacao(ambiente, pdfs):
    _rotas, fake = ambiente(inicial=lista(("01/11/2026 às 09:30", "Validada")))
    res = await V.solicitar_validacao_documentos(pdfs)
    assert res["token_confirmacao"] and "desconsiderados" in res["avisos"][0]
    assert res["previa"]["solicitacoes_anteriores"][0]["situacao"] == "Validada"
    assert any(p == LISTA_PATH for p, _ in fake.posts)  # "Cadastrar Nova Solicitação"
    assert _posts_form(fake) == []


async def test_solicitacao_pendente_recusa(ambiente, pdfs):
    ambiente(inicial=lista(("10/12/2026 às 08:00", "Solicitada")))
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert "aguardando análise" in res["erro"]


async def test_problemas_documentos(ambiente, tmp_path, pdfs):
    _rotas, fake = ambiente()
    txt = tmp_path / "rg.txt"
    txt.write_text("não é pdf")
    res = await V.solicitar_validacao_documentos(
        {"identidade": str(txt), "Histórico": pdfs["certidao"]}
    )
    probs = " ".join(res["problemas"])
    assert res["token_confirmacao"] is None
    assert "não é um PDF" in probs and "'Histórico' desconhecido" in probs
    assert f"Faltam documentos obrigatórios: {CERTIDAO}" in probs
    res = await confirmar(V.solicitar_validacao_documentos, {"identidade": str(txt)})
    assert res["solicitado"] is False and _posts_form(fake) == []


async def test_campo_desconhecido_na_previa(ambiente, pdfs):
    _rotas, fake = ambiente(form_extra=CAMPO_NOVO)
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert res["solicitado"] is False and "j_id_jsp_7_2:obs" in res["erro"]
    assert _posts_form(fake) == []


async def test_campo_desconhecido_na_etapa_final(ambiente, pdfs):
    rotas, _fake = ambiente(falha_anexo="campo_novo")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert res["solicitado"] is False and "NÃO foi clicado" in res["erro"]
    assert res["campos_desconhecidos"] == ["j_id_jsp_7_2:obs"]
    assert rotas.submetidos == []


async def test_anexo_recusado_nao_submete(ambiente, pdfs):
    rotas, _fake = ambiente(falha_anexo="erro")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert "Arquivo inválido" in res["erro"] and "Nada foi solicitado" in res["erro"]
    assert rotas.submetidos == [] and "resultado_incerto" not in res


async def test_timeout_no_anexo_nao_e_incerto(ambiente, pdfs):
    rotas, _fake = ambiente(falha_anexo="timeout")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert "nada foi solicitado" in res["erro"] and "resultado_incerto" not in res
    assert rotas.submetidos == []


async def test_timeout_no_submeter_e_resultado_incerto(ambiente, pdfs):
    ambiente(final="timeout")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert res["solicitado"] is None and res["resultado_incerto"] is True
    assert "documentos_validacao_diploma(atualizar=true)" in res["erro"]


async def test_recusa_no_submeter(ambiente, pdfs):
    ambiente(final="erro")
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert res["solicitado"] is False and "Arquivo ilegível" in res["erro"]
    assert res["erro"].startswith("O SIGAA recusou a solicitação de validação")


async def test_fora_do_periodo_ou_sem_acesso(ambiente, pdfs):
    ambiente(inicial=C.portal(C.ops("Operação disponível apenas para concluintes.")))
    res = await confirmar(V.solicitar_validacao_documentos, pdfs)
    assert "não abriu o formulário" in res["erro"] and "concluintes" in res["erro"]


async def test_upload_recusado(ambiente, tmp_path, monkeypatch):
    _rotas, fake = ambiente()
    monkeypatch.setenv("HOME", str(tmp_path))
    chave = tmp_path / ".ssh" / "id_rsa.pdf"
    chave.parent.mkdir()
    chave.write_bytes(b"%PDF segredo")
    res = await V.solicitar_validacao_documentos({"identidade": str(chave)})
    assert "Por segurança" in res["erro"] and fake.posts == []


async def test_sem_documentos(ambiente):
    _rotas, fake = ambiente()
    res = await V.solicitar_validacao_documentos({})
    assert "Informe os documentos" in res["erro"] and fake.posts == []


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["documentos_validacao_diploma"].annotations.read_only_hint is True
    t = tools["solicitar_validacao_documentos"]
    assert t.annotations.read_only_hint is False and t.annotations.idempotent_hint is False
    assert {"confirmar", "token_confirmacao"} <= set(t.input_schema["properties"])
    assert t.input_schema["properties"]["documentos"]["type"] == "object"
