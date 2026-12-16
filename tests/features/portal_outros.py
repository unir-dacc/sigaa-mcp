"""HTML sintético do portal beta (menu Outros) e de páginas internas, compartilhado pelos
testes de atendimento_coordenacao, ouvidoria, comunidades e dossie. Estrutura copiada do
SIGAA da UNIR v4.19.16; todo o conteúdo é fictício."""

import httpx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = (
    '<div class="alert alert-warning alert-dismissible"><button class="close" type="button">'
    '<span aria-hidden="true">&times;</span><span class="sr-only">Fechar</span></button>'
    '<div class="conteudo"><ul><li>O sistema será reiniciado às 22:00 para fins de '
    "atualização de funcionalidades.</li></ul></div></div>"
)

#: Itens do menu Outros (texto -> id JSF fictício).
MENU = {
    "Atendimento ao Aluno": "j_id_jsp_9_213",
    "Acompanhar Manifestações": "j_id_jsp_9_218",
    "Consultar Processos do Aluno": "j_id_jsp_9_232",
    "Buscar Comunidades Virtuais": "j_id_jsp_9_208",
    "Minhas Comunidades": "j_id_jsp_9_209",
    "Dossiê Eletrônico do Aluno": "dossie_eletronico_do_aluno",
}


def link(form: str, jid: str, texto: str, extra: str = "", **attrs: str) -> str:
    params = f"'{form}:{jid}':'{form}:{jid}'" + (f",{extra}" if extra else "")
    at = "".join(f' {k}="{v}"' for k, v in attrs.items())
    return (
        f'<a href="#"{at} onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{{params}}},'');}}return false\">{texto}</a>"
    )


def portal(ops: str = "", viewstate: str = "j_id1") -> str:
    """Portal beta com o menu Outros; ``ops`` = alerta "Ops!" (volta sem dados)."""
    alerta = (
        '<div class="alert alert-danger alert-dismissible" role="alert"><button '
        'class="close" type="button"><span>&times;</span><span class="sr-only">Fechar</span>'
        f'</button><div class="conteudo"><p><b>Ops!</b></p><ul><li>{ops}</li></ul></div></div>'
        if ops
        else ""
    )
    itens = "".join(f"<li> {link('form', j, f' {t} ')} </li>" for t, j in MENU.items())
    return f"""<html><body>{LOGOFF}
<div class="ufrn-container"><div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />
<div class="row"><div class="ufrn-container"><ul class="sm sm-blue" id="main-menu">
<li><a href="#">Outros</a><ul>{itens}</ul></li></ul></div></div>
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" />
</form></body></html>"""


def interna(titulo: str, corpo: str) -> str:
    """Página interna (layout clássico) com breadcrumb no ``h2``."""
    return f"""<html><body>{LOGOFF}
<div id="conteudo"><div class="ufrn-container"><div id="painel-mensagens">{AVISO_GLOBAL}</div>
</div><h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
{corpo}</div></body></html>"""


def html(texto: str) -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": "text/html;charset=UTF-8"})


def rotas(paginas: dict[str, str], internas: dict[tuple[str, str], str] | None = None):
    """``paginas``: texto do menu -> HTML da resposta ao clique no portal. ``internas``:
    (path, parâmetro esperado no POST) -> HTML (cliques em páginas internas)."""

    def rota(req: httpx.Request, dados: dict):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            return html(portal())
        if req.method == "POST" and req.url.path == PORTAL_PATH:
            for texto, pagina in paginas.items():
                if f"form:{MENU[texto]}" in dados:
                    return html(pagina)
        if req.method == "POST":
            for (path, param), pagina in (internas or {}).items():
                if req.url.path == path and param in dados:
                    return html(pagina)
        return None

    return [rota]
