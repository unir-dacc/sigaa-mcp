"""SIGAA falso reutilizável (httpx.MockTransport) para testes de integração."""

import httpx

from sigaa_mcp.client import SigaaClient

from . import fixtures as fx


class FakeSigaa:
    """SIGAA falso para testes de integração.

    Features adicionam rotas com ``rotas``: funções ``(req, dados) -> httpx.Response | None``
    consultadas (em ordem) antes das rotas padrão, apenas com sessão logada.
    ``dados`` é o corpo do POST decodificado (dict) ou ``{}`` em GET.
    """

    def __init__(self, senha_ok: str = "certa", rotas=None):
        self.senha_ok = senha_ok
        self.rotas = list(rotas or [])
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
            for rota in self.rotas:
                if (resp := rota(req, dados)) is not None:
                    return resp
            if path == "/sigaa/portais/discente/beta/discente.jsf":
                if "frontEndIdTurma" in dados:
                    return httpx.Response(200, text=fx.TURMA_VIRTUAL)
                if "form:j_id_jsp_111_4" in dados:
                    return httpx.Response(200, text=fx.NOTAS)
            if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_222_60" in dados:
                return httpx.Response(200, text=fx.FREQUENCIA)
            return httpx.Response(500, text="rota inesperada")
        if self.logado:
            for rota in self.rotas:
                if (resp := rota(req, {})) is not None:
                    return resp
        if path == "/sigaa/portais/discente/beta/discente.jsf":
            return httpx.Response(200, text=fx.PORTAL if self.logado else fx.LOGIN)
        return httpx.Response(404)


def make_client(fake: FakeSigaa, senha: str = "certa") -> SigaaClient:
    return SigaaClient("aluno", senha, intervalo=0, transport=httpx.MockTransport(fake))
