"""HTML sintético do portal beta e de páginas internas, compartilhado pelos testes de
``diploma``, ``mobilidade``, ``buscas_institucionais`` e ``links_externos``.

Mesma estrutura das páginas reais do SIGAA/UNIR v4.19.16 (menus ``jsfcljs`` em ``form#form``,
alerta "Ops!" em ``#painel-mensagens``, breadcrumb ``h2``); todo o conteúdo é fictício.
"""

from collections.abc import Callable

import httpx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = "<li>O sistema será reiniciado às 22:00 para fins de atualização.</li>"
NOME_ESTUDANTE = "FULANA DE TAL FICTÍCIA"


def link(jid: str, texto: str, form: str = "form", target: str = "") -> str:
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{'{form}:{jid}':'{form}:{jid}'}},'{target}');}}"
        f'return false">{texto}</a>'
    )


def _li(jid: str, texto: str) -> str:
    return f"<li>{link(jid, texto)}</li>"


def _secao(titulo: str, *itens: str) -> str:
    return f'<li><a href="#">{titulo}</a><ul>{"".join(itens)}</ul></li>'


#: id fictício de cada item de menu usado nos testes
JID = {
    "notas": "j_id_jsp_9_4",
    "diploma": "j_id_jsp_9_40",
    "aptos": "j_id_jsp_9_41",
    "validacao": "j_id_jsp_9_42",
    "tcc": "j_id_jsp_9_43",
    "termo": "j_id_jsp_9_44",
    "realizar_inscricao": "j_id_jsp_9_206",
    "ver_inscricao": "j_id_jsp_9_207",
    "acervo": "j_id_jsp_9_300",
    "defesas": "j_id_jsp_9_301",
    "ch": "j_id_jsp_9_302",
    "repositorio": "bib_base_externa_unir",
}

MENU = f"""
<ul>
 <li><span>Ensino</span><ul>
  {_li(JID["notas"], "Consultar Minhas Notas")}
  {_li(JID["diploma"], "Impress&#227;o de Diploma Digital")}
  {_li(JID["aptos"], "Alunos Aptos a Colar Grau")}
  {_li(JID["validacao"], "Solicitar Valida&#231;&#227;o de Documentos para Registro de Diploma")}
  {_li(JID["tcc"], "Acompanhar Procedimentos ap&#243;s Defesa de TCC")}
  {
    _secao(
        "Produ&#231;&#245;es Acad&#234;micas", _li(JID["termo"], "Termo de Autoriza&#231;&#227;o")
    )
}
 </ul></li>
 <li><span>Biblioteca</span><ul>
  <li><a href="https://biblioteca-digital.exemplo.br/colecoes" target="_blank"> Biblioteca Digital </a></li>
  <li><a id="form:bib_base_externa_unir" href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:bib_base_externa_unir':'form:bib_base_externa_unir'}},'_blank');}}return false">
        Reposit&#243;rio Institucional</a></li>
 </ul></li>
 <li><a href="#">Rela&#231;&#245;es Internacionais</a><ul>
  {
    _secao(
        "Mobilidade",
        _secao(
            "Editais de Mobilidade",
            _li(JID["realizar_inscricao"], "Realizar Inscri&#231;&#227;o"),
            _li(JID["ver_inscricao"], "Visualizar Inscri&#231;&#227;o/Processo de Mobilidade"),
        ),
    )
}
 </ul></li>
 <li><a href="#">Outros</a><ul>
  {
    _secao(
        "Produ&#231;&#245;es Intelectuais",
        _li(JID["acervo"], "Acervo dos Docentes"),
        _li(JID["defesas"], "Consultar Defesas de P&#243;s-gradua&#231;&#227;o"),
    )
}
  {_li(JID["ch"], "Relat&#243;rio de Carga Hor&#225;ria Docente")}
 </ul></li>
</ul>
<a href="https://regulamento.exemplo.br/regulamento_graduacao.pdf" target="_blank">Regulamento da gradua&#231;&#227;o</a>
<a href="#" onclick="window.open('http://chamados.exemplo.br/sos', 'chamado', 'scrollbars=1')"><span></span><br/>Abrir Chamado</a>
<a href="/sigaa/verMenuBiblioteca.do">Biblioteca</a>
"""


def portal(ops: list[str] | str = "", viewstate: str = "j_id1") -> str:
    """Portal beta com o menu acima; ``ops`` = itens do alerta "Ops!" (sem dados)."""
    itens = [ops] if isinstance(ops, str) and ops else list(ops or [])
    alerta = (
        """<div class="alert alert-danger alert-dismissible" role="alert">
        <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar
        </span></button><div class="conteudo"><p><b>Ops!</b></p><ul>"""
        + "".join(f"<li>{i}</li>" for i in itens)
        + "</ul></div></div>"
        if itens
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div class="painel-usuario-identificacao"><div>Olá, <span>{NOME_ESTUDANTE}
</span></div><div>CURSO FICTÍCIO - BACHARELADO</div>
<div class="matricula"><small>Semestre atual: <span>2030.2</span></small></div></div>
<div id="painel-mensagens">{alerta}
<div class="alert alert-warning"><div class="conteudo"><ul>{AVISO_GLOBAL}</ul></div></div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />{MENU}
<input type="hidden" name="javax.faces.ViewState" value="{viewstate}" />
</form>
<script>function redirectManual() {{
  return window.open("https://ouvidoria.exemplo.gov.br/Manifestacao", "_blank");
}}</script>
</body></html>"""


def interna(titulo: str, corpo: str, ops: list[str] | str = "") -> str:
    """Página interna (layout do portal beta, breadcrumb ``h2``)."""
    itens = [ops] if isinstance(ops, str) and ops else list(ops or [])
    alerta = (
        '<div class="alert alert-danger"><div class="conteudo"><p><b>Ops!</b></p><ul>'
        + "".join(f"<li>{i}</li>" for i in itens)
        + "</ul></div></div>"
        if itens
        else ""
    )
    return f"""<html><body>{LOGOFF}
<div class="painel-usuario-identificacao"><div>Olá, <span>{NOME_ESTUDANTE}</span></div></div>
<div class="ufrn-container"><div id="painel-mensagens">{alerta}<div class="alert alert-warning">
<ul>{AVISO_GLOBAL}</ul></div></div>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
{corpo}</div></body></html>"""


ERRO_INTERNO = """<html><body><div class="wrapper"><div class="ufrn-container">
<div id="painel-erro"><div id="mensagem-erro"><h3>Comportamento Inesperado!</h3>
<p>O sistema comportou-se de forma inesperada...</p></div></div>
<center><a href="javascript:history.go(-1)">Voltar</a></center></div></div>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a></body></html>"""


def html(texto: str, content_type: str = "text/html;charset=UTF-8") -> httpx.Response:
    return httpx.Response(200, text=texto, headers={"content-type": content_type})


Pagina = str | Callable[[httpx.Request, dict], httpx.Response | str | None]


def rotas(menu: dict[str, Pagina], outras: dict[str, Pagina] | None = None, portal_html=None):
    """Rotas para o ``FakeSigaa``: ``menu`` mapeia a chave de ``JID`` (item clicado no
    portal) para a página; ``outras`` mapeia caminhos (``action`` de formulários) para
    páginas ou funções ``(req, dados) -> resposta``."""
    ids = {f"form:{JID[k]}": v for k, v in menu.items()}

    def resolver(p: Pagina, req: httpx.Request, dados: dict) -> httpx.Response | None:
        r = p(req, dados) if callable(p) else p
        if r is None or isinstance(r, httpx.Response):
            return r
        return html(r)

    def rota(req: httpx.Request, dados: dict):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            return html(portal_html or portal())
        if req.method == "POST" and req.url.path == PORTAL_PATH:
            for chave, pagina in ids.items():
                if chave in dados:
                    return resolver(pagina, req, dados)
        if req.method == "POST" and outras and req.url.path in outras:
            return resolver(outras[req.url.path], req, dados)
        return None

    return [rota]
