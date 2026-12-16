"""Tarefas: parsers (HTML sintético com a estrutura real) e fluxo contra o FakeSigaa."""

from datetime import datetime

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import tarefas as T

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

# ----------------------------------------------------------------------------- fixtures


TURMA = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="linkCodigoTurma">TST00001 - </div>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  <a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('formMenu'),{'formMenu:j_id_jsp_9_126':'formMenu:j_id_jsp_9_126'},'');}return false">
    <div class="itemMenu">Tarefas</div></a>
</form>
</body></html>
"""


def _linha(classe, titulo, periodo, nota, envios, enviar, ver, corrigida, desc, n):
    icone = '<img src="/sigaa/ava/img/accept.png" />' if corrigida else ""
    a_env = (
        f"""<a href="#" title="Enviar tarefa" onclick="if(typeof jsfcljs == 'function'){{"""
        f"""jsfcljs(document.getElementById('j_id_jsp_9_295'),{{'j_id_jsp_9_295:j_id_jsp_9_297':"""
        f"""'j_id_jsp_9_295:j_id_jsp_9_297','id':'{n}'}},'');}}return false">"""
        """<img src="/sigaa/img/portal_turma/enviar_tarefa.png" /></a>"""
        if enviar
        else ""
    )
    a_ver = (
        f"""<a href="#" title="Visualizar Tarefa Enviada/Corrigida" onclick="if(typeof jsfcljs"""
        f""" == 'function'){{jsfcljs(document.getElementById('j_id_jsp_9_295'),"""
        f"""{{'j_id_jsp_9_295:j_id_jsp_9_300':'j_id_jsp_9_295:j_id_jsp_9_300','id':'{n}'}},"""
        """'');}return false"><img src="/sigaa/img/note.png" width="16" /></a>"""
        if ver
        else ""
    )
    return f"""
    <tr class="{classe}">
      <td style="border-right: 1px solid #D9D9D9;" class="icon" rowspan="2">{icone}</td>
      <td class="first" style="font-weight: bold;">{titulo}</td>
      <td style="width:150px;text-align:center;" rowspan="2">{periodo}</td>
      <td style="text-align:right;" rowspan="2">{nota}</td>
      <td rowspan="2" align="right">{envios}</td>
      <td class="icon" rowspan="2">{a_env}</td>
      <td class="icon" rowspan="2">{a_ver}</td>
    </tr>
    <tr class="{classe}">
      <td class="first"><p>{desc}</p>
        <a href="/sigaa/verProducao?idArquivo=1&key=abc">Baixar arquivo</a>
      </td>
    </tr>"""


ABERTO = "de 01/01/2020 &#224;s 00h00\n a  31/12/2099 &#224;s 23h59"
FECHADO = "de 01/03/2020 &#224;s 08h00\n a  10/03/2020 &#224;s 23h59"

LISTA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="warning"><li>Aviso geral do sistema.</li></ul></div>
<form id="j_id_jsp_9_295" name="j_id_jsp_9_295" method="post"
      action="/sigaa/ava/TarefaTurma/listar.jsf" enctype="application/x-www-form-urlencoded">
<input type="hidden" name="j_id_jsp_9_295" value="j_id_jsp_9_295" />
<fieldset><legend>Tarefas</legend>
<table class="tarefas"><tbody>
<tr><td><fieldset><legend>Tarefas Individuais</legend>
  <table class="listing" width="100%"><thead><tr>
    <th></th><th><p align="left">T&#237;tulo</p></th><th>Per&#237;odo de Entrega</th>
    <th><p class="paraf" align="right">Possui Nota</p></th>
    <th><p class="paraf" align="right">Envios</p></th><th></th><th></th>
  </tr></thead><tbody>
  {
    _linha(
        "even",
        "Lista 1 - Exercícios",
        FECHADO,
        "Sim",
        "7",
        True,
        True,
        True,
        "Resolva os exercícios.",
        101,
    )
}
  {
    _linha(
        "odd",
        "Lista 2 - Exercícios",
        ABERTO,
        "Sim",
        "0",
        True,
        False,
        False,
        "Enunciado no anexo.",
        102,
    )
}
  {
    _linha(
        "even",
        "Relatório Parcial",
        ABERTO,
        "Não",
        "3",
        True,
        True,
        False,
        "Entregue o relatório.",
        103,
    )
}
  </tbody></table>
</fieldset></td></tr>
<tr><td><fieldset><legend>Tarefas Em Grupo</legend>
  <table class="listing" width="100%"><thead><tr>
    <th></th><th><p align="left">T&#237;tulo</p></th><th>Per&#237;odo de Entrega</th>
    <th><p align="right">Possui Nota</p></th><th><p align="right">Envios</p></th>
    <th></th><th></th>
  </tr></thead><tbody>
  {
    _linha(
        "even", "Relatório Final", ABERTO, "Sim", "2", True, False, False, "Projeto em grupo.", 104
    )
}
  </tbody></table>
</fieldset></td></tr>
</tbody></table>
</fieldset>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id4" />
</form>
</body></html>
"""

LISTA_VAZIA = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="j_id_jsp_9_295" name="j_id_jsp_9_295" method="post"
      action="/sigaa/ava/TarefaTurma/listar.jsf">
<fieldset><legend>Tarefas</legend><p class="empty-listing">Nenhum item foi encontrado</p>
</fieldset></form></body></html>
"""

ERRO_FECHADA = LISTA.replace(
    '<ul class="warning">',
    '<ul class="erros"><li>Esta tarefa só estará disponível no período de 01/03/2020 às 8h0 '
    'até 10/03/2020 às 23h59.</li></ul><ul class="warning">',
)

FORMULARIO = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="parecerpdf" name="parecerpdf" method="post"
      action="/sigaa/ava/TarefaTurma/enviarTarefa.jsf" enctype="multipart/form-data">
<input type="hidden" name="parecerpdf" value="parecerpdf" />
<input type="hidden" name="javax.faces.ViewState" value="j_id6" />
</form>
<form id="j_id_jsp_7_295" name="j_id_jsp_7_295" method="post"
      action="/sigaa/ava/TarefaTurma/enviarTarefa.jsf" enctype="multipart/form-data">
<input type="hidden" name="j_id_jsp_7_295" value="j_id_jsp_7_295" />
<fieldset class="responderTarefa">
<legend>Responder tarefa</legend>
  <input type="hidden" name="j_id_jsp_7_295:j_id_jsp_7_296" value="102" />
  <input type="hidden" name="j_id_jsp_7_295:j_id_jsp_7_297" value="true" />
  <input type="hidden" name="j_id_jsp_7_295:j_id_jsp_7_299" value="Lista 2 - Exercícios" />
  <ul class="form">
    <li><label>Nome da Tarefa: </label><div class="campo">Lista 2 - Exercícios</div></li>
    <li><label>Descrição: </label><div class="campo"><p>Formato: PDF ou ZIP.</p></div></li>
    <li><label>Período: </label><div class="campo">
      Inicia em 01/01/2020 &#224;s 00h00 e finaliza em 31/12/2099 &#224;s 23h59</div></li>
    <li><label>Arquivo:<span class="required">&nbsp;</span></label>
      <input type="file" id="j_id_jsp_7_295:idArquivo" name="j_id_jsp_7_295:idArquivo" />
      <span class="descricao-campo">(Selecione o arquivo a ser enviado como resposta.
        Tamanho m&#225;ximo: 1 KB)</span></li>
    <li><label class="discente">Coment&#225;rios que podem ser visualizados pelo professor:
      </label><textarea id="j_id_jsp_7_295:idComentarios"
        name="j_id_jsp_7_295:idComentarios"></textarea></li>
  </ul>
  <div class="botoes">
    <input id="j_id_jsp_7_295:idEnviar" type="submit" name="j_id_jsp_7_295:idEnviar"
           value="Enviar" onclick="return prevenirDuploClique();" />
    <input id="j_id_jsp_7_295:idCancelar" type="submit" name="j_id_jsp_7_295:idCancelar"
           value="Cancelar" />
  </div>
</fieldset>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id6" />
</form>
</body></html>
"""

RESPOSTA = """
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="j_id_jsp_5_295" method="post" action="/sigaa/ava/TarefaTurma/listarTarefas.jsf">
<fieldset><legend>Resposta enviada</legend>
<ul class="form">
  <li><label>Enviada Por:</label><div class="campo">ALUNO EXEMPLO</div></li>
  <li><label>Arquivo:</label><div class="campo"><a href="/sigaa/verProducao?idProducao=9">
      resposta.pdf</a></div></li>
  <li><label>Comentários:</label><div class="campo"><p>Segue a resposta.</p></div></li>
  <li><label>Nota:</label><div class="campo">9,5</div></li>
  <li><label>Comentários do Professor:</label><div class="campo"><p>Muito bom.</p></div></li>
</ul></fieldset></form></body></html>
"""


def resposta_html(arquivo: str, id_producao: str, comentario: str = "") -> str:
    """Tela "Resposta enviada" como no SIGAA real (15/12/2026): link-ícone com title
    "Baixar Arquivo Enviado" (GET verProducao) e o nome do arquivo como texto."""
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="j_id_jsp_5_295" method="post" action="/sigaa/ava/TarefaTurma/listar.jsf">
<fieldset><legend>Resposta enviada</legend>
<ul class="form">
  <li><label>Arquivo:</label><div class="campo">
    <a href="/sigaa/verProducao?idProducao={id_producao}&amp;key=abc"
       title="Baixar Arquivo Enviado"><img alt="Baixar Arquivo Enviado"
       src="/sigaa/ava/img/page_white_put.png"/> {arquivo}</a></div></li>
  <li><label>Comentários:</label><div class="campo">{comentario}</div></li>
</ul></fieldset></form></body></html>
"""


PDF = b"%PDF-1.4\n% relatorio de teste\n%%EOF\n"

SUCESSO = LISTA.replace(
    '<ul class="warning">', '<ul class="info"><li>Operação realizada com sucesso!</li></ul><ul>'
)
RECUSADO = FORMULARIO.replace(
    '<form id="parecerpdf"',
    '<div id="painel-erros"><ul class="erros"><li>Arquivo: Campo obrigatório não informado.'
    '</li></ul></div><form id="parecerpdf"',
)


# ----------------------------------------------------------------------------- unitários


def test_parse_tarefas():
    ts = T.parse_tarefas(LISTA, agora=datetime(2026, 1, 1, tzinfo=T.FUSO_SIGAA))
    assert [t.titulo for t in ts] == [
        "Lista 1 - Exercícios",
        "Lista 2 - Exercícios",
        "Relatório Parcial",
        "Relatório Final",
    ]
    l1, l2, rp, rf = ts
    assert (l1.inicio, l1.fim) == ("01/03/2020 08:00", "10/03/2020 23:59")
    assert l1.aberta is False and l1.enviada and l1.corrigida
    assert l2.aberta is True and not l2.enviada and not l2.corrigida
    assert l1.possui_nota is True and rp.possui_nota is False
    assert l1.envios == 7
    assert rf.tipo == "grupo" and l1.tipo == "individual"
    assert l2.descricao == "Enunciado no anexo."
    assert l2.anexos[0].url.startswith("/sigaa/verProducao")
    assert "Baixar arquivo" not in l2.descricao


def test_parse_tarefas_vazia_e_layout_desconhecido():
    assert T.parse_tarefas(LISTA_VAZIA) == []
    with pytest.raises(SigaaError, match="layout"):
        T.parse_tarefas("<html><body><p>outra coisa</p></body></html>")


def test_parse_formulario_envio():
    f = T.parse_formulario_envio(FORMULARIO)
    assert f is not None
    assert f.form_id == "j_id_jsp_7_295"
    assert f.campo_arquivo == "j_id_jsp_7_295:idArquivo"
    assert f.campo_comentario == "j_id_jsp_7_295:idComentarios"
    assert f.botao_enviar == ("j_id_jsp_7_295:idEnviar", "Enviar")
    assert f.tamanho_maximo == 1024
    assert f.extensoes is None  # "Formato: PDF" do enunciado não vira restrição
    assert f.periodo.startswith("Inicia em 01/01/2020")
    assert T.parse_formulario_envio(ERRO_FECHADA) is None


def test_parse_resposta_nota_e_comentario():
    r = T.parse_resposta(RESPOSTA)
    assert r["Arquivo"] == "resposta.pdf"
    assert T._nota_e_comentario(r) == ("9,5", "Muito bom.")


def test_parse_envio():
    e = T.parse_envio(resposta_html("relatório parcial.pdf", "77", "<p>Segue o relatório.</p>"))
    assert e == {
        "arquivo": "relatório parcial.pdf",
        "url": "/sigaa/verProducao?idProducao=77&key=abc",
        "comentario": "Segue o relatório.",
    }
    assert T.parse_envio(resposta_html("a.pdf", "1"))["comentario"] is None
    # sem o title do ícone: usa o link do campo "Arquivo"
    e = T.parse_envio(RESPOSTA)
    assert e["arquivo"] == "resposta.pdf" and e["url"] == "/sigaa/verProducao?idProducao=9"
    assert e["comentario"] == "Segue a resposta."
    assert T.parse_envio(LISTA_VAZIA) == {"arquivo": None, "url": None, "comentario": None}


def test_interpretar_resultado_envio():
    assert T.interpretar_resultado_envio(SUCESSO)["confirmado"] is True
    rec = T.interpretar_resultado_envio(RECUSADO)
    assert rec["confirmado"] is False and "obrigatório" in rec["mensagens"][0]
    assert T.interpretar_resultado_envio(LISTA)["confirmado"] is None


def test_escolher_tarefa():
    itens = T._iter_tarefas(T.soup_of(LISTA))
    assert T.escolher_tarefa(itens, "lista 2")[0].titulo == "Lista 2 - Exercícios"
    assert T.escolher_tarefa(itens, "Relatório Final")[0].tipo == "grupo"
    with pytest.raises(SigaaError, match="ambígua.*Lista 1.*Lista 2"):
        T.escolher_tarefa(itens, "Lista")
    with pytest.raises(SigaaError, match="não encontrada.*Relatório Parcial"):
        T.escolher_tarefa(itens, "Prova")


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Rotas do FakeSigaa para a turma virtual de tarefas; registra os envios multipart."""

    def __init__(self, lista: str = LISTA, resultado: str = SUCESSO, respostas=None):
        self.lista = lista
        self.resultado = resultado
        self.envios: list[httpx.Request] = []
        self.formularios_abertos: list[str] = []
        self.visualizados: list[str] = []  # ids das tarefas cuja resposta foi aberta
        self.baixados: list[str] = []
        # tarefas enviadas: 101 (Lista 1, corrigida) e 103 (Relatório Parcial)
        self.respostas = respostas or {
            "101": RESPOSTA,
            "103": resposta_html("relatório parcial.pdf", "1003", "<p>Segue.</p>"),
        }

    def _arquivo(self, req: httpx.Request) -> httpx.Response:
        if (anexo := req.url.params.get("idArquivo")) is not None:  # anexo do professor
            self.baixados.append(f"anexo:{anexo}")
            return httpx.Response(
                200,
                content=PDF,
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="enunciado.pdf"',
                },
            )
        id_ = req.url.params.get("idProducao")
        self.baixados.append(id_)
        if id_ == "1003":
            return httpx.Response(
                200,
                content=PDF,
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="relatorio parcial.pdf"',
                },
            )
        if id_ == "9":
            return httpx.Response(
                200,
                content=b"PK\x03\x04 zip",
                headers={
                    "content-type": "application/octet-stream",
                    "content-disposition": 'attachment; filename="resposta.pdf"',
                },
            )
        erro = '<div id="painel-erros"><ul class="erros"><li>Arquivo não encontrado.</li></ul>'
        return httpx.Response(200, html=f"<html><body>{erro}</div></body></html>")

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == "/sigaa/verProducao":
            return self._arquivo(req)
        if req.method != "POST":
            return None
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in dados:
            return httpx.Response(200, text=TURMA)
        if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_9_126" in dados:
            return httpx.Response(200, text=self.lista)
        if path == "/sigaa/ava/TarefaTurma/listar.jsf":
            assert dados["javax.faces.ViewState"] == "j_id4"
            if "j_id_jsp_9_295:j_id_jsp_9_297" in dados:
                self.formularios_abertos.append(dados["id"])
                ok = dados["id"] in {"102", "103", "104"}
                return httpx.Response(200, text=FORMULARIO if ok else ERRO_FECHADA)
            if "j_id_jsp_9_295:j_id_jsp_9_300" in dados:
                self.visualizados.append(dados["id"])
                return httpx.Response(200, text=self.respostas[dados["id"]])
        if path == "/sigaa/ava/TarefaTurma/enviarTarefa.jsf":
            self.envios.append(req)
            return httpx.Response(200, text=self.resultado)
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


@pytest.fixture
def arquivo(tmp_path):
    p = tmp_path / "resposta.txt"
    p.write_text("minha resposta\n", encoding="utf-8")
    return p


async def test_listar_tarefas(ambiente):
    ambiente()
    res = await T.listar_tarefas("TST00001")
    assert [t["titulo"] for t in res["tarefas"]][:2] == [
        "Lista 1 - Exercícios",
        "Lista 2 - Exercícios",
    ]
    l1 = res["tarefas"][0]
    # corrigida: a tela de resposta foi aberta para trazer nota e comentário
    assert l1["nota"] == "9,5" and l1["comentario_professor"] == "Muito bom."
    assert res["tarefas"][1]["nota"] is None
    assert "Aviso geral do sistema." in res["mensagens"]


async def test_listar_tarefas_so_abre_corrigidas(ambiente):
    rotas, _ = ambiente()
    res = await T.listar_tarefas("TST00001")
    assert rotas.visualizados == ["101"]  # só a corrigida
    assert all(t["arquivo_enviado"] is None for t in res["tarefas"])


async def test_listar_tarefas_com_arquivo_enviado(ambiente):
    rotas, _ = ambiente()
    res = await T.listar_tarefas("TST00001", com_arquivo_enviado=True)
    # tabelas aninhadas: cada "Visualizar" aberto é o da linha da própria tarefa
    assert rotas.visualizados == ["101", "103"]
    arquivos = {t["titulo"]: t["arquivo_enviado"] for t in res["tarefas"]}
    assert arquivos == {
        "Lista 1 - Exercícios": "resposta.pdf",
        "Lista 2 - Exercícios": None,
        "Relatório Parcial": "relatório parcial.pdf",
        "Relatório Final": None,
    }
    assert res["tarefas"][0]["nota"] == "9,5"
    # cache separado da listagem simples
    await T.listar_tarefas("TST00001")
    assert rotas.visualizados == ["101", "103", "101"]
    await T.listar_tarefas("TST00001", com_arquivo_enviado=True)
    assert rotas.visualizados == ["101", "103", "101"]


async def test_baixar_envio_da_tarefa_certa(ambiente, tmp_path, monkeypatch):
    rotas, _ = ambiente()
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    res = await T.baixar_envio("tst00001", "relatório parcial")
    # Lista 1 (antes na página) também tem "Visualizar": abriu só o da tarefa pedida
    assert rotas.visualizados == ["103"] and rotas.baixados == ["1003"]
    destino = tmp_path / "TST00001" / "envios" / "relatório parcial.pdf"
    assert res == {
        "turma": "TST00001",
        "tarefa": "Relatório Parcial",
        "arquivo": "relatório parcial.pdf",
        "caminho": str(destino.resolve()),
        "tamanho": len(PDF),
        "mime": "application/pdf",
        "comentario": "Segue.",
        "corrigida": False,
    }
    assert destino.read_bytes() == PDF
    # nunca sobrescreve
    res = await T.baixar_envio("TST00001", "Relatório Parcial")
    assert res["caminho"].endswith("relatório parcial (1).pdf")
    assert destino.read_bytes() == PDF


async def test_baixar_envio_pasta_escolhida(ambiente, tmp_path):
    rotas, _ = ambiente()
    res = await T.baixar_envio("TST00001", "Lista 1", pasta=str(tmp_path / "meus"))
    assert res["caminho"] == str((tmp_path / "meus" / "resposta.pdf").resolve())
    assert res["corrigida"] is True and res["comentario"] == "Segue a resposta."
    assert rotas.visualizados == ["101"]


async def test_baixar_envio_erros(ambiente, tmp_path):
    rotas, _ = ambiente(
        respostas={"101": resposta_html("x.pdf", "404"), "103": LISTA_VAZIA},
    )
    pasta = str(tmp_path)
    res = await T.baixar_envio("TST00001", "Lista 2", pasta=pasta)
    assert "não enviou" in res["erro"]
    assert "'Lista 1 - Exercícios'; 'Relatório Parcial'" in res["erro"]
    res = await T.baixar_envio("TST00001", "Lista", pasta=pasta)
    assert "ambígua" in res["erro"]
    res = await T.baixar_envio("TST00001", "Lista 1", pasta=pasta)
    assert "não devolveu o arquivo" in res["erro"] and "Arquivo não encontrado" in res["erro"]
    res = await T.baixar_envio("TST00001", "Relatório Parcial", pasta=pasta)
    assert "não mostrou o arquivo enviado" in res["erro"]
    assert list(tmp_path.iterdir()) == []  # nada salvo
    assert rotas.envios == []


async def test_listar_tarefas_vazia(ambiente):
    ambiente(lista=LISTA_VAZIA)
    res = await T.listar_tarefas("TST00001")
    assert res["tarefas"] == []


async def test_previa_sem_confirmar_nao_envia(ambiente, arquivo):
    rotas, _ = ambiente()
    res = await T.enviar_tarefa("TST00001", "Relatório Parcial", str(arquivo))
    assert res["enviado"] is False
    assert rotas.envios == []
    p = res["previa"]
    assert p["tarefa"] == "Relatório Parcial" and p["aberta"] is True
    assert p["ja_enviada"] is True and p["substitui_envio_anterior"] is True
    assert p["arquivo"] == "resposta.txt" and p["tamanho_bytes"] == arquivo.stat().st_size
    assert p["fim"] == "31/12/2099 23:59"
    assert res["problemas"] == []
    assert "confirmar=true" in res["aviso"] and "substituirá" in res["aviso"]


async def test_envio_confirmado_multipart(ambiente, arquivo):
    rotas, _ = ambiente()
    app._cache["tarefas:tst00001"] = (0.0, "velho")
    res = await confirmar(
        T.enviar_tarefa, "TST00001", "lista 2", str(arquivo), comentario="Olá, professor"
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert len(rotas.envios) == 1
    req = rotas.envios[0]
    assert req.headers["content-type"].startswith("multipart/form-data")
    corpo = req.content
    assert b'name="j_id_jsp_7_295:idArquivo"; filename="resposta.txt"' in corpo
    assert b"minha resposta" in corpo
    assert b'name="javax.faces.ViewState"\r\n\r\nj_id6' in corpo
    assert b'name="j_id_jsp_7_295:idEnviar"\r\n\r\nEnviar' in corpo
    assert "Olá, professor".encode("iso-8859-1") in corpo  # charset do SIGAA
    assert b"j_id_jsp_7_295:idCancelar" not in corpo
    assert "tarefas:tst00001" not in app._cache  # cache invalidado


async def test_envio_recusado_pelo_sigaa(ambiente, arquivo):
    ambiente(resultado=RECUSADO)
    res = await confirmar(T.enviar_tarefa, "TST00001", "Lista 2", str(arquivo))
    assert res["enviado"] is False and "obrigatório" in res["erro"]


async def test_confirmar_sem_token_ou_com_outro_arquivo_nao_envia(ambiente, arquivo, tmp_path):
    rotas, _ = ambiente()
    res = await T.enviar_tarefa("TST00001", "Lista 2", str(arquivo), confirmar=True)
    assert res["enviado"] is False and "falta o token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and res["previa"]["tarefa"] == "Lista 2 - Exercícios"
    # token de uma prévia com outro conteúdo de arquivo não vale
    previa = await T.enviar_tarefa("TST00001", "Lista 2", str(arquivo))
    arquivo.write_text("outro conteúdo")
    res = await T.enviar_tarefa(
        "TST00001",
        "Lista 2",
        str(arquivo),
        confirmar=True,
        token_confirmacao=previa["token_confirmacao"],
    )
    assert res["enviado"] is False and "não corresponde" in res["erro"]
    assert rotas.envios == []


async def test_timeout_no_envio_e_resultado_incerto(ambiente, arquivo):
    rotas, fake = ambiente()

    def lento(req, dados):
        if req.url.path == "/sigaa/ava/TarefaTurma/enviarTarefa.jsf":
            rotas.envios.append(req)
            raise httpx.ReadTimeout("lento", request=req)

    fake.rotas.insert(0, lento)
    res = await confirmar(T.enviar_tarefa, "TST00001", "Lista 2", str(arquivo))
    assert len(rotas.envios) == 1
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "NÃO repita" in res["erro"] and "listar_tarefas" in res["erro"]
    assert "tente novamente" not in res["erro"]


async def test_upload_de_segredo_recusado_na_previa(ambiente, tmp_path, monkeypatch):
    rotas, fake = ambiente()
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".ssh").mkdir()
    chave = tmp_path / ".ssh" / "id_ed25519"
    chave.write_text("CHAVE")
    for caminho in (chave, tmp_path / ".env"):
        caminho.write_text("SEGREDO=1")
        res = await T.enviar_tarefa("TST00001", "Lista 2", str(caminho))
        assert "Por segurança" in res["erro"] and "SEGREDO" not in res["erro"]
    assert rotas.envios == [] and fake.posts == []  # nem chegou a acessar o SIGAA


async def test_tarefa_ambigua_e_inexistente(ambiente, arquivo):
    rotas, _ = ambiente()
    res = await T.enviar_tarefa("TST00001", "Lista", str(arquivo), confirmar=True)
    assert "ambígua" in res["erro"] and "Lista 1" in res["erro"]
    res = await T.enviar_tarefa("TST00001", "Prova Final", str(arquivo), confirmar=True)
    assert "não encontrada" in res["erro"]
    assert rotas.envios == [] and rotas.formularios_abertos == []


async def test_arquivo_inexistente(ambiente, tmp_path):
    rotas, fake = ambiente()
    res = await T.enviar_tarefa("TST00001", "Lista 2", str(tmp_path / "nao.pdf"), confirmar=True)
    assert "Arquivo não encontrado" in res["erro"]
    assert rotas.envios == [] and fake.posts == []  # nem chegou a acessar o SIGAA


async def test_tarefa_fechada(ambiente, arquivo):
    rotas, _ = ambiente()
    previa = await T.enviar_tarefa("TST00001", "Lista 1", str(arquivo))
    assert previa["previa"]["aberta"] is False
    assert "não está aberta" in previa["problemas"][0]
    res = await T.enviar_tarefa("TST00001", "Lista 1", str(arquivo), confirmar=True)
    assert res["enviado"] is False and "disponível no período" in res["erro"]
    assert rotas.envios == []


async def test_arquivo_maior_que_limite(ambiente, tmp_path):
    rotas, _ = ambiente()
    grande = tmp_path / "grande.txt"
    grande.write_text("x" * 2048)
    res = await T.enviar_tarefa("TST00001", "Lista 2", str(grande), confirmar=True)
    assert "excede o limite" in res["erro"]
    assert rotas.envios == []


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["listar_tarefas"].annotations.read_only_hint is True
    props = tools["listar_tarefas"].input_schema["properties"]
    assert props["com_arquivo_enviado"]["default"] is False
    baixar = tools["baixar_envio"]
    assert baixar.annotations.read_only_hint is False
    assert baixar.annotations.idempotent_hint is True
    assert set(baixar.input_schema["required"]) == {"turma", "tarefa"}
    env = tools["enviar_tarefa"]
    assert env.annotations.read_only_hint is False
    assert "confirmar" in env.input_schema["properties"]
    assert "confirmar=true" in env.description


async def test_baixar_anexo_tarefa(ambiente, tmp_path, monkeypatch):
    """Regressão (relato de uso real): anexos do professor só baixam na sessão autenticada."""
    rotas, _ = ambiente()
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    res = await T.baixar_anexo_tarefa("TST00001", "Relatório Parcial")
    destino = tmp_path / "TST00001" / "tarefas" / "enunciado.pdf"
    assert res["tarefa"] == "Relatório Parcial" and res["total_anexos"] == 1
    assert res["arquivos"] == [
        {
            "indice": 0,
            "arquivo": "enunciado.pdf",
            "caminho": str(destino.resolve()),
            "tamanho": len(PDF),
            "mime": "application/pdf",
        }
    ]
    assert destino.read_bytes() == PDF and rotas.baixados == ["anexo:1"]
    # todos (indice_anexo=None) e sem sobrescrever
    res = await T.baixar_anexo_tarefa("TST00001", "Relatório Parcial", indice_anexo=None)
    assert res["arquivos"][0]["arquivo"] == "enunciado (1).pdf"


async def test_baixar_anexo_tarefa_erros(ambiente, tmp_path):
    ambiente()
    res = await T.baixar_anexo_tarefa("TST00001", "Relatório Parcial", 5, pasta=str(tmp_path))
    assert "use indice_anexo de 0 a 0" in res["erro"]
    res = await T.baixar_anexo_tarefa("TST00001", "Lista", pasta=str(tmp_path))
    assert "ambígua" in res["erro"]
