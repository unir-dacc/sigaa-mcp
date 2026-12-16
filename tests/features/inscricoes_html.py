"""HTML sintético e utilitários comuns aos testes das inscrições (extensão, monitoria,
mobilidade, pré-cadastro de estágio). Estrutura copiada dos JSPs públicos do SIGAA e do
portal real (menus ``jsfcljs``), com conteúdo fictício."""

from email.parser import BytesParser
from email.policy import HTTP

import httpx

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"


def onclick(form: str, chave: str, **params: str) -> str:
    """``onclick`` de um ``h:commandLink`` (``jsfcljs``) com parâmetros."""
    extra = "".join(f",'{k}':'{v}'" for k, v in params.items())
    return (
        f"if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('{form}'),"
        f"{{'{form}:{chave}':'{form}:{chave}'{extra}}},'');}}return false"
    )


def portal(secoes: dict[str, list[tuple[str, str]]], alerta: str = "") -> str:
    """Portal do discente com o menu: ``{seção: [(texto, chave jsfcljs), ...]}``."""
    menus = "".join(
        f"<li><span>{secao}</span><ul>"
        + "".join(
            f'<li><a href="#" onclick="{onclick("form", chave)}">{texto}</a></li>'
            for texto, chave in itens
        )
        + "</ul></li>"
        for secao, itens in secoes.items()
    )
    return f"""<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens">{alerta}<div class="alert alert-warning">O sistema será reiniciado
às 22:00.</div></div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form">
<input type="hidden" name="javax.faces.ViewState" value="j_id1">
<ul class="sm sm-blue">{menus}</ul>
</form></body></html>"""


def ops(texto: str) -> str:
    """Alerta "Ops!" do portal beta (``div.alert-danger``)."""
    return (
        '<div class="alert alert-danger"><div class="conteudo"><p><b>Ops!</b></p>'
        f"<ul><li>{texto}</li></ul></div></div>"
    )


def pagina(corpo: str, titulo: str = "Portal do Discente > Página") -> str:
    """Página interna (breadcrumb ``h2``) com o alerta global."""
    return (
        '<html><body><div id="painel-mensagens"><div class="alert alert-warning">O sistema será '
        f"reiniciado às 22:00.</div></div><h2>{titulo}</h2>{corpo}</body></html>"
    )


def campos_multipart(req: httpx.Request) -> dict[str, list[tuple[str | None, bytes]]]:
    """{nome: [(filename, conteúdo), ...]} de um POST multipart (chaves repetidas viram
    vários itens)."""
    cab = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
    msg = BytesParser(policy=HTTP).parsebytes(cab + req.content)
    out: dict[str, list[tuple[str | None, bytes]]] = {}
    for p in msg.iter_parts():
        nome = p.get_param("name", header="content-disposition")
        out.setdefault(nome, []).append((p.get_filename(), p.get_payload(decode=True)))
    return out


def texto(campos: dict[str, list[tuple[str | None, bytes]]], nome: str) -> str:
    """Valor de texto (ISO-8859-1, como o SIGAA) de um campo multipart."""
    return campos[nome][0][1].decode("iso-8859-1")


def questionario(form: str, arquivo_obrigatorio: bool = False) -> str:
    """Questionário padrão (``_formulario_respostas.jsp``): VF, única, múltipla, dissertativa,
    numérica e arquivo; 1 e 2 obrigatórias (6, o arquivo, se ``arquivo_obrigatorio``)."""
    t = f"{form}:dataTableQuestionario"

    def radios(i: int, sufixo: str, tipo: str, opcoes: list[tuple[str, str]]) -> str:
        itens = "".join(
            f'<td><input type="{tipo}" name="{t}:{i}:{sufixo}" id="{t}:{i}:{sufixo}:{j}" '
            f'value="{v}"/><label for="{t}:{i}:{sufixo}:{j}"> {r}</label></td>'
            for j, (v, r) in enumerate(opcoes)
        )
        return f'<table id="{t}:{i}:{sufixo}"><tr>{itens}</tr></table>'

    def linha(i: int, pergunta: str, campo: str, obrig: bool) -> str:
        req = '<span class="required" style="font-size: small"></span>' if obrig else ""
        return (
            f'<tr class="rich-table-row linhaPar"><td class="rich-table-cell">'
            f"<b> {i + 1}. {pergunta} </b>{req}"
            f'<div class="rich-panel"><div class="rich-panel-body">{campo}</div></div></td></tr>'
        )

    linhas = [
        linha(
            0,
            "Você já programou?",
            radios(0, "respostaVf", "radio", [("true", "Verdadeiro"), ("false", "Falso")]),
            True,
        ),
        linha(
            1,
            "Qual o seu nível?",
            radios(
                1,
                "unicaEscolha",
                "radio",
                [("11", "Básico"), ("12", "Intermediário"), ("13", "Avançado")],
            ),
            True,
        ),
        linha(
            2,
            "Linguagens que conhece",
            radios(
                2, "multiplaEscolha", "checkbox", [("21", "Python"), ("22", "Java"), ("23", "C")]
            ),
            False,
        ),
        linha(
            3,
            "Por que quer participar?",
            f'<textarea name="{t}:3:respostaDissertativa" rows="4"></textarea>',
            False,
        ),
        linha(
            4,
            "Quantas horas por semana?",
            f'<input type="text" name="{t}:4:respostaNumerica" value="" />',
            False,
        ),
        linha(
            5,
            "Comprovante de matrícula",
            f'<div id="{t}:5:documento"><input type="file" name="{t}:5:j_id_jsp_9_40" /></div>',
            arquivo_obrigatorio,
        ),
    ]
    return (
        f'<table id="{t}" class="rich-table" width="100%"><tbody id="{t}:tb">'
        + "".join(linhas)
        + "</tbody></table>"
    )


def tempo_esgotado(req: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("lento", request=req)
