"""Fluxo completo do cliente contra um SIGAA falso (httpx.MockTransport)."""

import httpx
import pytest

from sigaa_mcp import parsers
from sigaa_mcp.client import LoginError, SigaaClient

from . import fixtures as fx


class FakeSigaa:
    def __init__(self, senha_ok: str = "certa"):
        self.senha_ok = senha_ok
        self.logado = False
        self.posts: list[tuple[str, dict]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.method == "GET" and path == "/sigaa/verTelaLogin.do":
            return httpx.Response(200, text=fx.LOGIN)
        if req.method == "POST":
            dados = dict(httpx.QueryParams(req.content.decode()))
            self.posts.append((path, dados))
            if path.startswith("/sigaa/logar.do"):
                assert req.url.params.get("dispatch") == "logOn"
                if dados.get("user.senha") == self.senha_ok:
                    self.logado = True
                    return httpx.Response(200, text=fx.PORTAL)
                return httpx.Response(200, text=fx.LOGIN_ERRO)
            if not self.logado:
                return httpx.Response(200, text=fx.LOGIN)
            if path == "/sigaa/portais/discente/beta/discente.jsf":
                if "frontEndIdTurma" in dados:
                    return httpx.Response(200, text=fx.TURMA_VIRTUAL)
                if "form:j_id_jsp_111_4" in dados:
                    return httpx.Response(200, text=fx.NOTAS)
            if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_222_60" in dados:
                return httpx.Response(200, text=fx.FREQUENCIA)
            return httpx.Response(500, text="rota inesperada")
        if path == "/sigaa/portais/discente/beta/discente.jsf":
            return httpx.Response(200, text=fx.PORTAL if self.logado else fx.LOGIN)
        return httpx.Response(404)


def make(fake: FakeSigaa, senha="certa") -> SigaaClient:
    return SigaaClient("aluno", senha, intervalo=0, transport=httpx.MockTransport(fake))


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
