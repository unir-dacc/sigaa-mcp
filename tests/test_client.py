"""Fluxo completo do cliente contra um SIGAA falso (httpx.MockTransport)."""

import pytest

from sigaa_mcp import parsers
from sigaa_mcp.client import LoginError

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
