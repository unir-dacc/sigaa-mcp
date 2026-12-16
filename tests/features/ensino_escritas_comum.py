"""HTML sintético e utilitários comuns aos testes das escritas do menu Ensino (reposição de
avaliação, validação de documentos do diploma e termo de autorização). Sem dados reais."""

from email.parser import BytesParser
from email.policy import HTTP

import httpx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"

#: Itens do menu Ensino usados pelas features (texto -> id JSF fictício).
MENU = {
    "solicitar_reposicao": "j_id_jsp_900_72",
    "exibir_reposicao": "j_id_jsp_900_73",
    "validacao_diploma": "j_id_jsp_900_17",
    "termo_autorizacao": "j_id_jsp_900_78",
}


def link_menu(chave: str, texto: str) -> str:
    jid = MENU[chave]
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs(document.'
        f"getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\"> {texto} </a>"
    )


def portal(alerta: str = "") -> str:
    """Portal do discente com o menu Ensino (submenus como no portal beta)."""
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair do SIGAA</a>
<div id="painel-mensagens">{alerta}</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form" />
<ul id="main-menu"><li><span>Ensino</span><ul>
  <li>{link_menu("validacao_diploma", "Solicitar Validação de Documentos para Registro de Diploma")}</li>
  <li><a href="#">Reposição de Avaliação</a><ul>
    <li>{link_menu("solicitar_reposicao", "Solicitar Reposição de Avaliação")}</li>
    <li>{link_menu("exibir_reposicao", "Exibir Solicitações")}</li>
  </ul></li>
  <li><a href="#">Produções Acadêmicas</a><ul>
    <li>{link_menu("termo_autorizacao", "Termo de Autorização")}</li>
  </ul></li>
</ul></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" />
</form>
</body></html>
"""


def ops(texto: str) -> str:
    """Alerta "Ops!" do portal beta (volta ao portal sem dados)."""
    return (
        '<div class="alert alert-danger"><div class="conteudo"><p><b>Ops!</b></p>'
        f"<ul><li>{texto}</li></ul></div></div>"
    )


def clicou(dados: dict, chave: str) -> bool:
    return f"form:{MENU[chave]}" in dados


def html(texto: str) -> httpx.Response:
    return httpx.Response(200, html=texto)


def partes_multipart(req: httpx.Request) -> dict[str, tuple[str | None, bytes]]:
    """``{name: (filename, conteúdo)}`` de um POST multipart (o FakeSigaa não decodifica)."""
    cabecalho = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
    msg = BytesParser(policy=HTTP).parsebytes(cabecalho + req.content)
    out: dict[str, tuple[str | None, bytes]] = {}
    for parte in msg.iter_parts():
        nome = parte.get_param("name", header="content-disposition")
        out[nome] = (parte.get_filename(), parte.get_payload(decode=True) or b"")
    return out
