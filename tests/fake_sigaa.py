"""SIGAA falso reutilizável (httpx.MockTransport) para testes de integração."""

from urllib.parse import parse_qsl

import httpx

from sigaa_mcp.client import SigaaClient

from . import fixtures as fx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
TURMAS_ANTERIORES_PATH = "/sigaa/portais/discente/turmas.jsf"


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, html=texto)


class FakeSigaa:
    """SIGAA falso para testes de integração.

    Features adicionam rotas com ``rotas``: funções ``(req, dados) -> httpx.Response | None``
    consultadas (em ordem) antes das rotas padrão, apenas com sessão logada.
    ``dados`` é o corpo do POST decodificado (dict) ou ``{}`` em GET. POSTs multipart
    (upload) não são decodificados (``dados == {}``): inspecione ``req`` na rota.

    Rotas padrão: login, portal (``fixtures.PORTAL``), "Consultar Minhas Notas", turma do
    portal (``frontEndIdTurma`` AAAA1111/BBBB2222 -> turma virtual com o cabeçalho da turma),
    Frequência e "Ver turmas anteriores" (GET da lista e POST que abre a turma antiga).
    """

    def __init__(self, senha_ok: str = "certa", rotas=None):
        self.senha_ok = senha_ok
        self.rotas = list(rotas or [])
        self.logado = False
        self.posts: list[tuple[str, dict]] = []
        self.gets: list[str] = []

    @staticmethod
    def _dados(req: httpx.Request) -> dict:
        if req.headers.get("content-type", "").startswith("multipart/"):
            return {}
        # o cliente envia no charset do SIGAA (ISO-8859-1), como o navegador
        return dict(
            parse_qsl(req.content.decode("ascii"), keep_blank_values=True, encoding="iso-8859-1")
        )

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.method == "GET":
            self.gets.append(path)
        if req.method == "GET" and path == "/sigaa/verTelaLogin.do":
            return _html(fx.LOGIN)
        if req.method == "POST":
            dados = self._dados(req)
            self.posts.append((path, dados))
            if path.startswith("/sigaa/logar.do"):
                assert req.url.params.get("dispatch") == "logOn"
                if dados.get("user.senha") == self.senha_ok:
                    self.logado = True
                    return _html(fx.PORTAL)
                return _html(fx.LOGIN_ERRO)
            if not self.logado:
                return _html(fx.LOGIN)
            for rota in self.rotas:
                if (resp := rota(req, dados)) is not None:
                    return resp
            if path == PORTAL_PATH:
                if (idt := dados.get("frontEndIdTurma")) in fx.TURMAS_PORTAL_IDS:
                    return _html(fx.turma_virtual(*fx.TURMAS_PORTAL_IDS[idt]))
                if f"form:{fx.MENU_PORTAL['Consultar Minhas Notas']}" in dados:
                    return _html(fx.NOTAS)
            idt = dados.get("frontEndIdTurma")
            if path == TURMAS_ANTERIORES_PATH and idt in fx.TURMAS_ANTERIORES_IDS:
                return _html(fx.turma_virtual(*fx.TURMAS_ANTERIORES_IDS[idt]))
            if path == "/sigaa/ava/index.jsf" and "formMenu:j_id_jsp_222_60" in dados:
                return _html(fx.FREQUENCIA)
            return httpx.Response(500, text="rota inesperada")
        if self.logado:
            for rota in self.rotas:
                if (resp := rota(req, {})) is not None:
                    return resp
        if path == PORTAL_PATH:
            return _html(fx.PORTAL if self.logado else fx.LOGIN)
        if path == TURMAS_ANTERIORES_PATH:
            return _html(fx.TURMAS_ANTERIORES if self.logado else fx.LOGIN)
        return httpx.Response(404)


def make_client(fake: FakeSigaa, senha: str = "certa") -> SigaaClient:
    return SigaaClient("aluno", senha, intervalo=0, transport=httpx.MockTransport(fake))
