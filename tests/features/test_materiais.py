"""Materiais da turma: parsers (HTML sintético) e fluxo de download contra o FakeSigaa."""

import httpx
import pytest

from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import materiais as mt

from ..fake_sigaa import FakeSigaa, make_client

PDF = b"%PDF-1.5 conteudo ficticio"


def _jsf(form: str, chave: str, id_: str, target: str = "_blank") -> str:
    return (
        "if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('"
        + form
        + "'),{'"
        + chave
        + "':'"
        + chave
        + "','id':'"
        + id_
        + "'},'"
        + target
        + "');}return false"
    )


def _item(icone: str, texto: str, onclick: str, desc: str = "") -> str:
    return f"""
    <div class="item">
      <img src="/sigaa/img/porta_arquivos/icones/{icone}.png"/>
      <span><a href="#" onclick="{onclick}">{texto}</a></span>
      <div class="descricao-item"><span>{desc}</span></div>
    </div>"""


# Estrutura copiada da página principal da turma virtual (SIGAA v4.19); conteúdo fictício.
TURMA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="formMenu" name="formMenu" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formMenu" value="formMenu">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  <div class="itemMenu"><a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('formMenu'),{{'formMenu:j_id_jsp_9_70':'formMenu:j_id_jsp_9_70'}},'');}}return false">Arquivos</a></div>
</form>
<div id="nomeTurma"><p id="linkCodigoTurma">TST00001 - </p><p id="linkNomeTurma">Disciplina Exemplo</p></div>
<div id="conteudo">
<form id="formAva" name="formAva" method="post" action="/sigaa/ava/index.jsf">
  <input type="hidden" name="formAva" value="formAva">
  <input type="hidden" name="javax.faces.ViewState" value="j_id10">
  <div class="topico-aula">
    <div class="titulo">Introdução ao tema (07/08/2026 - 07/08/2026) <small><i></i></small></div>
    <div class="conteudotopico">
      <p>Texto da aula. <a href="https://drive.example.org/pasta">https://drive.example.org/pasta</a></p>
      <span>{_item("pdf", "Aula 01 - Slides.pdf", _jsf("formAva", "formAva:x:0:l:0:j_id_jsp_9_375", "AAA1"))}
      {_item("pdf", "Aula 01 - Exercícios.pdf", _jsf("formAva", "formAva:x:0:l:1:j_id_jsp_9_375", "AAA2"), "Lista opcional")}
      {_item("tarefa", "Atividade 01", _jsf("formAva", "formAva:x:0:l:2:idEnviarMaterialTarefa", "123"), "Inicia em 11/09/2026")}</span>
    </div>
  </div>
  <div class="topico-aula">
    <div class="titulo">Segunda aula (14/08/2026 - 15/08/2026)</div>
    <div class="conteudotopico">
      <p><a href="https://www.youtube.com/watch?v=abc">Vídeo da aula</a></p>
      <span>{_item("zip", "Códigos.zip", _jsf("formAva", "formAva:x:1:l:0:j_id_jsp_9_375", "BBB1"))}
      {_item("desconhecido", "../../etc/passwd", _jsf("formAva", "formAva:x:1:l:1:j_id_jsp_9_375", "BBB2"))}
      {_item("pdf", "Leitura complementar", _jsf("formAva", "formAva:x:1:l:2:j_id_jsp_9_375", "BBB3"))}</span>
    </div>
  </div>
</form>
</div>
</body></html>
"""

# Estrutura copiada de Materiais > Arquivos (/sigaa/ava/ArquivoTurma/listar_discente.jsf).
ARQUIVOS = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="conteudo"><div id="scroll-wrapper">
<form id="formAva" name="formAva" method="post" action="/sigaa/ava/ArquivoTurma/listar_discente.jsf">
  <input type="hidden" name="formAva" value="formAva">
  <fieldset><legend>Arquivos</legend>
  <table class="listing">
    <thead><tr><th>Título</th><th>Descrição</th><th>Tópico de Aula</th><th></th></tr></thead>
    <tbody>
      <tr class="linhaPar"><td>Aula 01 - Slides.pdf</td><td>Slides da aula</td>
        <td>Introdução ao tema</td>
        <td><a href="#" onclick="{_jsf("formAva", "formAva:j_id_jsp_8_298", "9001")}"><img title="Baixar Arquivo"/></a></td></tr>
      <tr class="linhaImpar"><td>Plano de ensino.pdf</td><td></td><td>Tópico oculto</td>
        <td><a href="#" onclick="{_jsf("formAva", "formAva:j_id_jsp_8_298j_id_1", "9002")}"><img title="Baixar Arquivo"/></a></td></tr>
    </tbody>
  </table>
  <input type="hidden" name="javax.faces.ViewState" value="j_id11">
  </fieldset>
</form>
</div></div>
</body></html>
"""

ARQUIVOS_VAZIO = """
<html><body><div id="conteudo"><form id="formAva"><fieldset><legend>Arquivos</legend>
<p class="empty-listing">Nenhum item foi encontrado</p></fieldset></form></div></body></html>
"""


# --------------------------------------------------------------------------- unitários


def test_separar_titulo_data():
    assert mt.separar_titulo_data("Aula (07/08/2026 - 07/08/2026)") == ("Aula", "07/08/2026")
    assert mt.separar_titulo_data("Aula (07/08/2026 - 09/08/2026)") == (
        "Aula",
        "07/08/2026 - 09/08/2026",
    )
    assert mt.separar_titulo_data("Sem data") == ("Sem data", None)


def test_materiais_topicos():
    itens = mt.materiais_topicos(TURMA)
    mats = [m for m, _ in itens]
    nomes = [m.nome for m in mats]
    assert "Atividade 01" not in nomes  # tarefa não é material
    assert nomes[:3] == [
        "https://drive.example.org/pasta",
        "Aula 01 - Slides.pdf",
        "Aula 01 - Exercícios.pdf",
    ]
    link = mats[0]
    assert (link.tipo, link.url, link.topico, link.data) == (
        "link",
        "https://drive.example.org/pasta",
        "Introdução ao tema",
        "07/08/2026",
    )
    assert mats[2].descricao == "Lista opcional"
    video = next(m for m in mats if m.tipo == "video")
    assert video.nome == "Vídeo da aula" and video.data == "14/08/2026 - 15/08/2026"
    # arquivos vêm com o <a> para download; links não
    assert all((a is not None) == (m.tipo == "arquivo") for m, a in itens)
    assert mt.codigo_turma(TURMA) == "TST00001"


def test_arquivos_menu_e_mesclar():
    arqs = [m for m, _ in mt.arquivos_menu(ARQUIVOS)]
    assert [(m.nome, m.topico, m.descricao) for m in arqs] == [
        ("Aula 01 - Slides.pdf", "Introdução ao tema", "Slides da aula"),
        ("Plano de ensino.pdf", "Tópico oculto", None),
    ]
    assert mt.arquivos_menu(ARQUIVOS_VAZIO) == []
    todos = mt.mesclar([m for m, _ in mt.materiais_topicos(TURMA)], arqs)
    slides = [m for m in todos if m.nome == "Aula 01 - Slides.pdf"]
    assert len(slides) == 1 and slides[0].descricao == "Slides da aula"
    assert todos[-1].nome == "Plano de ensino.pdf" and todos[-1].origem == "arquivos"


def test_arquivos_menu_layout_inesperado():
    with pytest.raises(SigaaError, match="formato inesperado"):
        mt.arquivos_menu("<html><div id='conteudo'><p>outra coisa</p></div></html>")


def test_escolher():
    itens = mt.materiais_topicos(TURMA)
    assert mt.escolher(itens, "aula 01 - slides.pdf")[0].nome == "Aula 01 - Slides.pdf"
    assert mt.escolher(itens, "exercicios")[0].nome == "Aula 01 - Exercícios.pdf"  # sem acento
    with pytest.raises(SigaaError, match="ambíguo"):
        mt.escolher(itens, "Aula 01")
    assert mt.escolher(itens, "não existe") is None
    assert mt.escolher(itens, "Vídeo da aula") is None  # link não é baixável


@pytest.mark.parametrize(
    ("entrada", "saida"),
    [
        ("../x", "x"),
        ("../../etc/passwd", "passwd"),
        ("..\\..\\win.ini", "win.ini"),
        ("..", "arquivo"),
        ("", "arquivo"),
        (".oculto", "oculto"),
        ('a<b>:c"d|e?f*.pdf', "a_b__c_d_e_f_.pdf"),
        ("nome\x00com\nnulo.txt", "nome_com_nulo.txt"),
    ],
)
def test_sanitizar_nome(entrada, saida):
    assert mt.sanitizar_nome(entrada) == saida


def test_nome_content_disposition():
    assert mt.nome_content_disposition('attachment; filename="Aula.pdf"') == "Aula.pdf"
    assert (
        mt.nome_content_disposition("attachment; filename*=UTF-8''Exerc%C3%ADcios.pdf")
        == "Exercícios.pdf"
    )
    assert mt.nome_content_disposition(None) is None


def test_nome_destino_extensao():
    r = httpx.Response(
        200,
        headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="L.pdf"',
        },
    )
    assert mt.nome_destino("Leitura complementar", r) == "Leitura complementar.pdf"
    r2 = httpx.Response(200, headers={"content-type": "application/pdf"})
    assert mt.nome_destino("Leitura", r2) == "Leitura.pdf"
    assert mt.nome_destino("Aula 01.pdf", r2) == "Aula 01.pdf"


def test_gravar_sem_sobrescrever(tmp_path):
    p1 = mt.gravar_sem_sobrescrever(tmp_path, "a.pdf", b"1")
    p2 = mt.gravar_sem_sobrescrever(tmp_path, "a.pdf", b"2")
    p3 = mt.gravar_sem_sobrescrever(tmp_path, "a.pdf", b"3")
    assert [p.name for p in (p1, p2, p3)] == ["a.pdf", "a (1).pdf", "a (2).pdf"]
    assert p1.read_bytes() == b"1"


# --------------------------------------------------------------------------- integração


def _rotas(downloads: list[str], resposta_download=None):
    """Turma -> TURMA; menu Arquivos -> ARQUIVOS; links de arquivo -> PDF."""

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if path == "/sigaa/portais/discente/beta/discente.jsf" and "frontEndIdTurma" in dados:
            return httpx.Response(200, text=TURMA)
        if "formMenu:j_id_jsp_9_70" in dados:
            return httpx.Response(200, text=ARQUIVOS)
        if req.method == "POST" and dados.get("formAva") == "formAva" and "id" in dados:
            downloads.append(f"{path}:{dados['id']}")
            if resposta_download is not None:
                return resposta_download
            return httpx.Response(
                200,
                content=PDF,
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="Aula_01_Slides.pdf"',
                },
            )
        return None

    return [rota]


async def test_coletar_materiais():
    fake = FakeSigaa(rotas=_rotas([]))
    c = make_client(fake)
    res = await mt.coletar_materiais(c, "TST00001")
    await c.aclose()
    assert res.turma == "TST00001"
    tipos = [m.tipo for m in res.materiais]
    assert tipos.count("arquivo") == 6  # 5 nos tópicos + 1 só no menu Arquivos
    assert "link" in tipos and "video" in tipos
    assert any("formMenu:j_id_jsp_9_70" in d for _, d in fake.posts)


async def test_baixar_arquivo_dos_topicos(tmp_path):
    downloads: list[str] = []
    c = make_client(FakeSigaa(rotas=_rotas(downloads)))
    res = await mt.baixar_arquivo(c, "TST00001", "slides", str(tmp_path))
    await c.aclose()
    assert downloads == ["/sigaa/ava/index.jsf:AAA1"]  # link do tópico, sem abrir Arquivos
    assert res["arquivo"] == "Aula 01 - Slides.pdf"
    assert res["caminho"] == str((tmp_path / "Aula 01 - Slides.pdf").resolve())
    assert (res["tamanho"], res["mime"], res["turma"]) == (len(PDF), "application/pdf", "TST00001")
    assert (tmp_path / "Aula 01 - Slides.pdf").read_bytes() == PDF


async def test_baixar_arquivo_so_no_menu_arquivos(tmp_path, monkeypatch):
    monkeypatch.setattr(mt.app, "DOWNLOAD_DIR", str(tmp_path / "dl"))
    downloads: list[str] = []
    c = make_client(FakeSigaa(rotas=_rotas(downloads)))
    res = await mt.baixar_arquivo(c, "TST00001", "Plano de ensino")
    await c.aclose()
    assert downloads == ["/sigaa/ava/ArquivoTurma/listar_discente.jsf:9002"]
    assert res["caminho"] == str((tmp_path / "dl" / "TST00001" / "Plano de ensino.pdf").resolve())


async def test_baixar_nao_sobrescreve(tmp_path):
    (tmp_path / "Aula 01 - Slides.pdf").write_bytes(b"original")
    c = make_client(FakeSigaa(rotas=_rotas([])))
    res = await mt.baixar_arquivo(c, "TST00001", "Aula 01 - Slides.pdf", str(tmp_path))
    await c.aclose()
    assert res["caminho"].endswith("Aula 01 - Slides (1).pdf")
    assert (tmp_path / "Aula 01 - Slides.pdf").read_bytes() == b"original"


async def test_baixar_nome_malicioso_fica_na_pasta(tmp_path):
    destino = tmp_path / "dest"
    c = make_client(FakeSigaa(rotas=_rotas([])))
    res = await mt.baixar_arquivo(c, "TST00001", "../../etc/passwd", str(destino))
    await c.aclose()
    assert res["caminho"] == str((destino / "passwd.pdf").resolve())
    assert [p.name for p in tmp_path.iterdir()] == ["dest"]


async def test_baixar_ambiguo_e_inexistente(tmp_path):
    downloads: list[str] = []
    c = make_client(FakeSigaa(rotas=_rotas(downloads)))
    with pytest.raises(SigaaError, match="ambíguo"):
        await mt.baixar_arquivo(c, "TST00001", "Aula 01", str(tmp_path))
    with pytest.raises(SigaaError, match="não encontrado"):
        await mt.baixar_arquivo(c, "TST00001", "inexistente", str(tmp_path))
    await c.aclose()
    assert downloads == [] and list(tmp_path.iterdir()) == []


async def test_baixar_resposta_html_vira_erro(tmp_path):
    pagina_erro = httpx.Response(
        200,
        text="<html><div id='painel-erros'><ul class='erros'><li>Arquivo indisponível</li>"
        "</ul></div></html>",
        headers={"content-type": "text/html; charset=UTF-8"},
    )
    c = make_client(FakeSigaa(rotas=_rotas([], pagina_erro)))
    with pytest.raises(SigaaError, match="Arquivo indisponível"):
        await mt.baixar_arquivo(c, "TST00001", "slides", str(tmp_path))
    await c.aclose()
    assert list(tmp_path.iterdir()) == []


async def test_ferramentas_mcp(tmp_path, monkeypatch):
    c = make_client(FakeSigaa(rotas=_rotas([])))
    monkeypatch.setattr(mt, "get_client", lambda: c)
    lista = await mt.listar_materiais("TST00001", atualizar=True)
    assert lista["turma"] == "TST00001" and lista["materiais"][0]["tipo"] == "link"
    erro = await mt.baixar_material("TST00001", "Aula 01", str(tmp_path))
    assert "ambíguo" in erro["erro"]
    ok = await mt.baixar_material("TST00001", "Códigos", str(tmp_path))
    assert ok["caminho"].endswith("Códigos.zip")
    await c.aclose()


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await mt.mcp.list_tools()}
    assert tools["listar_materiais"].annotations.read_only_hint is True
    baixar = tools["baixar_material"].annotations
    assert baixar.read_only_hint is False and baixar.idempotent_hint is True
