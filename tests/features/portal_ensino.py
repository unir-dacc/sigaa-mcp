"""HTML sintético do portal beta (menu Ensino com submenus de solicitações e trancamento) e
um roteador de POSTs, compartilhados pelos testes de ``solicitar_turmas`` e ``trancamento``.
Estrutura copiada do SIGAA da UNIR v4.19.16 e das JSPs públicas; conteúdo fictício."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import parse_qsl

import httpx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    '<div class="alert alert-warning"><div class="conteudo"><ul><li>O sistema será reiniciado '
    "às 22:00 para fins de atualização.</li></ul></div></div>"
)

#: (seção, texto) -> id JSF fictício do item do menu Ensino.
MENU: dict[tuple[str, str], str] = {
    ("Solicitar Turmas Específicas", "Solicitar Turma Específica"): "j_s1",
    ("Solicitar Turmas Específicas", "Visualizar Solicitações Enviadas"): "j_s2",
    ("Solicitar Turmas Específicas", "Emitir Comprovante de Solicitações"): "j_s3",
    ("Solicitações de Turma de Férias", "Solicitar Turma de Férias"): "j_s4",
    ("Solicitações de Turma de Férias", "Visualizar Solicitações Enviadas"): "j_s5",
    ("Solicitações de Turma de Férias", "Emitir Comprovante de Solicitações"): "j_s6",
    ("Solicitar Matrícula em Turma de Pós-graduação", "Solicitar Matrícula"): "j_s7",
    (
        "Solicitar Matrícula em Turma de Pós-graduação",
        "Ver Comprovante de Solicitação de Matrícula",
    ): "j_s8",
    ("Trancamento Parcial de Matrícula", "Trancar"): "j_t1",
    ("Trancamento Parcial de Matrícula", "Exibir Andamento do Trancamento Parcial"): "j_t2",
    ("Trancamento Parcial de Matrícula", "Trancar Matrícula em Período Suplementar"): "j_t3",
    (
        "Trancamento Parcial de Matrícula",
        "Exibir Andamento do Trancamento em Período Suplementar",
    ): "j_t4",
    ("Trancamento Geral", "Iniciar Solicitação de Trancamento Geral"): "j_t5",
    ("Trancamento Geral", "Exibir Solicitações de Trancamento Geral"): "j_t6",
}


def link(form: str, jid: str, texto: str, extra: str = "", **attrs: str) -> str:
    params = f"'{form}:{jid}':'{form}:{jid}'" + (f",{extra}" if extra else "")
    at = "".join(f' {k}="{v}"' for k, v in attrs.items())
    return (
        f'<a href="#"{at} onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{{params}}},'');}}return false\">{texto}</a>"
    )


def _menu() -> str:
    secoes: dict[str, list[str]] = {}
    for (secao, texto), jid in MENU.items():
        secoes.setdefault(secao, []).append(f"<li>{link('form', jid, texto)}</li>")
    itens = "".join(
        f'<li><a href="#">{s}</a><ul>{"".join(ls)}</ul></li>' for s, ls in secoes.items()
    )
    return f'<ul class="sm sm-blue" id="main-menu"><li><a href="#">Ensino</a><ul>{itens}</ul></li></ul>'


def portal(ops: str = "", viewstate: str = "j_id1") -> str:
    """Portal beta com o menu Ensino; ``ops`` = alerta "Ops!" (o SIGAA voltou ao portal)."""
    alerta = (
        '<div class="alert alert-danger alert-dismissible" role="alert"><div class="conteudo">'
        f"<p><b>Ops!</b></p><ul><li>{ops}</li></ul></div></div>"
        if ops
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />{_menu()}
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" />
</form></body></html>"""


def interna(titulo: str, corpo: str, mensagens: str = "") -> str:
    """Página interna (layout clássico) com breadcrumb no ``h2`` e ``mensagens`` (ex.:
    ``<ul class="info"><li>...</li></ul>``)."""
    return f"""<html><body>{LOGOFF}
<div id="conteudo"><div id="painel-mensagens">{AVISO_GLOBAL}</div>{mensagens}
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
<table class="visualizacao"><tr><th>Matrícula:</th><td>209900001</td></tr>
<tr><th>Discente:</th><td>FULANO FICTÍCIO</td></tr></table>
{corpo}</div></body></html>"""


def info(texto: str) -> str:
    return f'<ul class="info"><li>{texto}</li></ul>'


def erros(texto: str) -> str:
    return f'<ul class="erros"><li>{texto}</li></ul>'


def confirma_senha(form: str, opcao: int = 2) -> str:
    """Caixa "Confirme Seus Dados" (``confirma_senha.jsp``): 1 = data de nascimento + senha,
    2 = só senha, 3 = CPF + senha."""
    extra = ""
    if opcao == 1:
        extra = (
            f'<tr><th class="obrigatorio">Data de Nascimento:</th><td><input type="text" '
            f'name="{form}:Data" id="{form}:Data" size="10"/></td></tr>'
        )
    elif opcao == 3:
        extra = (
            f'<tr><th class="obrigatorio">CPF:</th><td><input type="text" name="{form}:cpf" '
            f'id="{form}:cpf" maxlength="14"/></td></tr>'
        )
    return f"""<div class="confirmaSenha"><table class="subFormulario confirmacao">
<caption>Confirme Seus Dados</caption><tbody>
<input type="hidden" name="{form}:inputHiddenOpcaoExibir" id="{form}:inputHiddenOpcaoExibir"
 value="{opcao}"/><input type="hidden" id="apenasSenha" name="apenasSenha" value="false" />
{extra}<tr><th class="obrigatorio">Senha: &nbsp;</th><td>
<input type="password" name="{form}:senha" id="{form}:senha" size="20"/></td></tr>
</tbody></table></div>"""


def html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


Resposta = str | Callable[[httpx.Request, dict], httpx.Response | str]


class Roteador:
    """Rotas do ``FakeSigaa``: GET do portal + cliques do menu (``paginas``: texto do item ->
    HTML) + POSTs de formulários (``posts``: (path, chave esperada no corpo) -> HTML ou
    função). Guarda os POSTs de formulários (fora do menu) em ``envios``."""

    def __init__(
        self,
        paginas: dict[str, Resposta] | None = None,
        posts: dict[tuple[str, str], Resposta] | None = None,
        portal_html: str | None = None,
    ):
        self.paginas = dict(paginas or {})
        self.posts = dict(posts or {})
        self.portal_html = portal_html or portal()
        self.envios: list[tuple[str, dict]] = []
        self.brutos: list[list[tuple[str, str]]] = []  # pares do corpo (chaves repetidas)
        self.menu: list[str] = []

    @staticmethod
    def _resp(r: Resposta, req: httpx.Request, dados: dict) -> httpx.Response:
        if callable(r):
            r = r(req, dados)
        return r if isinstance(r, httpx.Response) else html(r)

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return html(self.portal_html)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH:
            for (_, texto), jid in MENU.items():
                if f"form:{jid}" in dados and texto in self.paginas:
                    self.menu.append(texto)
                    return self._resp(self.paginas[texto], req, dados)
            if any(k.startswith("form:j_") for k in dados):
                return html(portal(ops="Item de menu sem página no teste."))
            return None
        for (p, chave), r in self.posts.items():
            if path == p and chave in dados:
                self.envios.append((path, dados))
                self.brutos.append(parse_qsl(req.content.decode("ascii"), encoding="iso-8859-1"))
                return self._resp(r, req, dados)
        return None
