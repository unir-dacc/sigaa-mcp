"""Fluxo completo do cliente contra um SIGAA falso (httpx.MockTransport)."""

import httpx
import pytest

from sigaa_mcp import parsers
from sigaa_mcp.client import LoginError, SigaaClient, SigaaError, TurmaNaoEncontrada

from . import fixtures as fx
from .fake_sigaa import FakeSigaa
from .fake_sigaa import make_client as make


async def test_login_e_turmas():
    fake = FakeSigaa()
    c = make(fake)
    html = await c.html_portal()
    assert [t.codigo for t in parsers.parse_turmas_portal(html)] == ["TST00001", "TST00002"]
    login = fake.posts[0][1]
    assert login["user.login"] == "aluno"
    await c.aclose()


async def test_login_invalido():
    c = make(FakeSigaa(), senha="errada")
    with pytest.raises(LoginError, match="inválidos"):
        await c.html_portal()
    await c.aclose()


async def test_notas_via_clique_jsf():
    c = make(FakeSigaa())
    html = await c.html_relatorio_notas()
    assert parsers.parse_relatorio_notas(html)[0].periodo == "2026.2"
    await c.aclose()


async def test_frequencia_turma():
    fake = FakeSigaa()
    c = make(fake)
    html = await c.html_turma_menu("TST00001", "Frequência")
    assert parsers.parse_frequencia(html).resumo["Presenças Registradas"] == "74"
    turma_post = next(d for p, d in fake.posts if "frontEndIdTurma" in d)
    assert turma_post["frontEndIdTurma"] == "AAAA1111"
    assert turma_post["javax.faces.ViewState"] == "j_id9"
    await c.aclose()


async def test_relogin_quando_sessao_expira():
    fake = FakeSigaa()
    c = make(fake)
    await c.html_portal()
    fake.logado = False  # servidor derrubou a sessão
    html = await c.html_portal()
    assert parsers.is_logged_in(html)
    assert sum(1 for p, _ in fake.posts if p.startswith("/sigaa/logar.do")) == 2
    await c.aclose()


# --------------------------------------------------------------------------- sessão perdida


def test_sessao_perdida_so_le_html():
    url = "https://sigaa.unir.br/sigaa/ava/index.jsf"
    req = httpx.Request("POST", url)
    login = httpx.Response(200, html=fx.LOGIN, request=req)
    assert SigaaClient._sessao_perdida(login)
    expirou = httpx.Response(200, html="<p>Sua sessão expirou.</p>", request=req)
    assert SigaaClient._sessao_perdida(expirou)
    # um PDF (ou outro binário) que por acaso contenha o texto nunca é a tela de login
    pdf = httpx.Response(
        200,
        content=b"%PDF-1.4 loginForm sessao expirou",
        headers={"content-type": "application/pdf"},
        request=req,
    )
    assert not SigaaClient._sessao_perdida(pdf)
    redirecionado = httpx.Response(
        200,
        content=b"%PDF",
        headers={"content-type": "application/pdf"},
        request=httpx.Request("GET", "https://sigaa.unir.br/sigaa/verTelaLogin.do"),
    )
    assert SigaaClient._sessao_perdida(redirecionado)


async def test_navegador_get_refaz_login_se_a_sessao_caiu():
    fake = FakeSigaa()
    c = make(fake)
    await c.html_portal()
    fake.logado = False  # o servidor derrubou a sessão
    async with c.navegar() as nav:
        r = await nav.get("/sigaa/portais/discente/turmas.jsf")
    assert "Todas as Turmas Virtuais" in r.text
    assert sum(1 for p, _ in fake.posts if p.startswith("/sigaa/logar.do")) == 2
    await c.aclose()


async def test_navegador_get_sem_login_previo():
    fake = FakeSigaa()
    c = make(fake)
    async with c.navegar() as nav:
        r = await nav.get("/sigaa/portais/discente/turmas.jsf")
    assert "Todas as Turmas Virtuais" in r.text
    assert "/sigaa/portais/discente/beta/discente.jsf" not in fake.gets  # nem passou no portal
    await c.aclose()


async def test_clique_com_sessao_expirada_vira_sigaa_error():
    def expira(req, dados):
        if "formMenu:j_id_jsp_222_60" in dados:
            return httpx.Response(200, html=fx.LOGIN)

    c = make(FakeSigaa(rotas=[expira]))
    with pytest.raises(SigaaError, match="expirou"):
        await c.html_turma_menu("TST00001", "Frequência")
    assert c._logado is False  # a próxima chamada refaz o login
    await c.aclose()


async def test_timeout_por_requisicao():
    timeouts: list[tuple[str, float]] = []

    def espia(req, dados):
        timeouts.append((req.url.path, req.extensions["timeout"]["read"]))

    c = make(FakeSigaa(rotas=[espia]))
    async with c.navegar() as nav:
        pagina = await nav.abrir_turma("TST00001")
        await nav.clicar(pagina, "Frequência", timeout=99)
        await nav.get("/sigaa/portais/discente/turmas.jsf", timeout=77)
    assert timeouts[-2] == ("/sigaa/ava/index.jsf", 99)
    assert timeouts[-1] == ("/sigaa/portais/discente/turmas.jsf", 77)
    assert timeouts[0][1] == 30  # padrão do cliente nas demais
    assert c._http.timeout.read == 30
    await c.aclose()


# --------------------------------------------------------------------------- abrir_turma


async def test_abrir_turma_atual_pelo_portal():
    fake = FakeSigaa()
    c = make(fake)
    async with c.navegar() as nav:
        pagina = await nav.abrir_turma("outra disciplina")
    assert parsers.cabecalho_turma_virtual(pagina.text)["codigo"] == "TST00002"
    assert "/sigaa/portais/discente/turmas.jsf" not in fake.gets  # nem consultou a lista
    await c.aclose()


async def test_abrir_turma_antiga_pela_lista_de_turmas_anteriores():
    fake = FakeSigaa()
    c = make(fake)
    async with c.navegar() as nav:
        pagina = await nav.abrir_turma("TST00009")  # não está em "Minhas turmas"
        freq = await nav.clicar(pagina, "Frequência")
    assert parsers.cabecalho_turma_virtual(pagina.text)["periodo"] == "2026.1"
    path, post = fake.posts[-2]
    assert path == "/sigaa/portais/discente/turmas.jsf" and post["frontEndIdTurma"] == "ID09"
    assert parsers.parse_frequencia(freq.text).resumo
    await c.aclose()


async def test_abrir_turma_com_periodo():
    fake = FakeSigaa()
    c = make(fake)
    html = await c.html_turma("TST00010", periodo="2024.1")
    assert parsers.cabecalho_turma_virtual(html)["periodo"] == "2024.1"
    assert fake.posts[-1][1]["frontEndIdTurma"] == "ID10B"
    # turma atual com o período atual continua indo pelo portal
    n = len(fake.gets)
    await c.html_turma("TST00001", periodo="2026.2")
    assert "/sigaa/portais/discente/turmas.jsf" not in fake.gets[n:]
    # turma atual com período antigo vai pela lista (e não acha)
    with pytest.raises(TurmaNaoEncontrada, match="no período 2025.1"):
        await c.html_turma("TST00001", periodo="2025.1")
    with pytest.raises(SigaaError, match="Período inválido"):
        await c.html_turma("TST00001", periodo="semestre passado")
    await c.aclose()


async def test_abrir_turma_inexistente_ou_ambigua():
    c = make(FakeSigaa())
    with pytest.raises(TurmaNaoEncontrada, match="TST00001 Disciplina Exemplo") as e:
        await c.html_turma("NAO00000")
    assert "listar_turmas_anteriores" in str(e.value)
    with pytest.raises(SigaaError, match="informe o período"):
        await c.html_turma("TST00010")  # cursada em 2026.1 e 2024.1
    await c.aclose()


async def test_abrir_turma_confere_cabecalho():
    def turma_errada(req, dados):
        if dados.get("frontEndIdTurma") == "AAAA1111":
            return httpx.Response(200, html=fx.turma_virtual("TST00002", "Outra", "2026.2"))

    c = make(FakeSigaa(rotas=[turma_errada]))
    with pytest.raises(SigaaError, match="abriu outra turma"):
        await c.html_turma("TST00001")
    await c.aclose()


def test_formularios_no_charset_do_sigaa():
    """O SIGAA lê os POSTs em ISO-8859-1 (medido: "JOÃO" em UTF-8 voltou "JOÃ\\x83O")."""
    from sigaa_mcp.client import corpo_urlencoded, partes_multipart

    assert corpo_urlencoded({"nome": "JOÃO", "x": "a b"}) == b"nome=JO%C3O&x=a+b"
    # fora do Latin-1: referência numérica, como o navegador faz
    assert corpo_urlencoded({"t": "oi 😀"}) == b"t=oi+%26%23128512%3B"
    partes = partes_multipart(
        {"assunto": "Você"}, {"arq": ("Relatório final.pdf", b"%PDF", "application/pdf")}
    )
    assert partes[0] == ("assunto", (None, "Você".encode("iso-8859-1")))
    assert partes[1] == ("arq", ("Relatorio final.pdf", b"%PDF", "application/pdf"))


def test_formularios_com_chave_repetida():
    """Checkboxes de múltipla escolha: lista vira vários pares com a mesma chave."""
    from sigaa_mcp.client import corpo_urlencoded, partes_multipart

    assert corpo_urlencoded({"op": ["1", "3"], "x": "a"}) == b"op=1&op=3&x=a"
    partes = partes_multipart({"op": ("A", "B")}, {})
    assert partes == [("op", (None, b"A")), ("op", (None, b"B"))]


async def test_enviar_formulario_com_chave_repetida():
    from sigaa_mcp import jsf

    corpos: list[bytes] = []

    def rota(req, dados):
        if req.url.path == "/sigaa/x.jsf":
            corpos.append(req.content)
            return httpx.Response(200, html="<html>ok</html>")
        return None

    c = make(FakeSigaa(rotas=[rota]))
    async with c.navegar() as nav:
        await nav.portal()
        await nav.enviar(jsf.FormSubmission("/sigaa/x.jsf", {"c": ["1", "2"], "d": "3"}))
    await c.aclose()
    assert corpos == [b"c=1&c=2&d=3"]
