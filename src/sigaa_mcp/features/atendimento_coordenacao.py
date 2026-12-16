"""Atendimento ao Aluno: perguntas do estudante à coordenação do curso e respostas
(consulta).

Origem: portal do discente > Outros > Coordenação de Curso > "Atendimento ao Aluno"
(``/sigaa/geral/atendimento_aluno/form.jsf``; mapeamento em
``docs/features/atendimento_coordenacao.md``). A página tem o formulário de nova pergunta
(``form#novaPergunta``: título, texto, "Enviar") e, abaixo, as perguntas anteriores
(``table.listagem`` "Pergunta"/"Status"); sem perguntas mostra "Não possui perguntas.".

A resposta abre por AJAX (JSP ``geral/atendimento_aluno/form.jsp``): o ícone "Ver Resposta"
chama ``habilitarDetalhes(id)``, que faz GET em ``/sigaa/geral/atendimento_aluno/
tela_aluno.jsf?id=N`` e põe o fragmento na linha seguinte. ``ler_pergunta_coordenacao`` faz
esse GET (sem ``id`` na linha, usa o ícone ``jsfcljs``/GET/botão-imagem). Pelo código do
SIGAA (``AtendimentoAlunoMBean.getCarregarPergunta``), abrir essa tela com um usuário que
também tem vínculo de SERVIDOR grava o status "lida pelo atendente" na pergunta; por isso a
ferramenta é anotada como "muda estado de forma idempotente" (``MUDA_ESTADO``).

Enviar pergunta à coordenação fica em ``features/comunicacao_escrita.py``
(``enviar_pergunta_coordenacao``, com prévia + confirmação): aqui ``novaPergunta`` nunca é
enviado.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag
from mcp.types import ToolAnnotations

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, clean_multiline, soup_of

from . import _outros

MENU = "Atendimento ao Aluno"
#: Tela da resposta, carregada por AJAX pelo ícone "Ver Resposta" (``habilitarDetalhes``).
TELA_ALUNO = "/sigaa/geral/atendimento_aluno/tela_aluno.jsf"
_SEM_PERGUNTAS = re.compile(r"n[ãa]o possui perguntas|nenhuma pergunta", re.IGNORECASE)
_NAO_RESPONDIDA = re.compile(r"ainda n[ãa]o foi respondida", re.IGNORECASE)
_HABILITAR = re.compile(r"habilitarDetalhes\s*\(\s*['\"]?(\d+)['\"]?\s*\)")
_ID_ELEMENTO = re.compile(r"^(?:icone|linha)_(\d+)$")

#: Abrir a resposta pode gravar estado no SIGAA (status "lida pelo atendente" quando o
#: usuário também é servidor), sempre o mesmo: não é só leitura, mas é idempotente e não
#: apaga nada (mesma categoria de ``ler_mensagem``).
MUDA_ESTADO = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True
)


@dataclass
class Pergunta:
    """Uma pergunta anterior. ``campos`` traz todas as colunas da lista."""

    titulo: str | None = None
    data: str | None = None
    situacao: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class DetalhePergunta:
    titulo: str | None = None
    data: str | None = None
    situacao: str | None = None
    #: False quando o SIGAA diz "Esta pergunta ainda não foi respondida."
    respondida: bool | None = None
    pergunta: str | None = None
    resposta: str | None = None
    data_resposta: str | None = None
    respondida_por: str | None = None
    campos: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


_TITULO = (r"^titulo", r"^assunto", r"^pergunta")
_DATA = (r"^data( d[aeo])? (pergunta|cadastro|envio)", r"^data$", r"^cadastrad", r"^enviad")
_SITUACAO = (r"^situa", r"^status", r"^respondida\??$")


def _avisos_vazios(soup: BeautifulSoup) -> list[str]:
    out = []
    for node in soup.find_all(["center", "p", "div", "i", "td"]):
        if node.find(["center", "p", "div", "table"]) is not None:
            continue
        t = clean(node.get_text(" "))
        if t and _SEM_PERGUNTAS.search(t) and t not in out:
            out.append(t)
    return out


# --------------------------------------------------------------------------- parsers


def _linhas(html: str) -> tuple[list[tuple[Pergunta, Any]], list[str]]:
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        return [], msgs
    msgs += [m for m in _avisos_vazios(soup) if m not in msgs]
    if soup.select_one("table.listagem") is None:
        if msgs:
            return [], msgs
        raise SigaaError(
            "Página do Atendimento ao Aluno sem lista de perguntas nem aviso de lista vazia "
            "(o layout do SIGAA mudou?)."
        )
    linhas, vazias = _outros.linhas_listagem(soup)
    out = []
    for ln in linhas:
        c = ln.campos
        p = Pergunta(
            titulo=_outros.atalho(c, *_TITULO),
            data=_outros.atalho(c, *_DATA),
            situacao=_outros.atalho(c, *_SITUACAO),
            campos=c,
        )
        out.append((p, ln.tr))
    return out, msgs + [v for v in vazias if v not in msgs]


def parse_perguntas(html: str) -> tuple[list[Pergunta], list[str]]:
    """Perguntas anteriores (``table.listagem``, cabeçalho dinâmico) e mensagens do SIGAA
    ("Não possui perguntas.")."""
    linhas, msgs = _linhas(html)
    return [p for p, _ in linhas], msgs


def _secoes_texto(soup: BeautifulSoup) -> dict[str, str]:
    """Blocos de texto com título (``caption``/``legend``/``h3``/``h4`` -> conteúdo), para
    páginas que mostram pergunta e resposta como seções em vez de pares rótulo/valor."""
    out: dict[str, str] = {}
    for titulo in soup.select("caption, legend, h3, h4"):
        rot = clean(titulo.get_text(" "))
        corpo = titulo.find_parent(["table", "fieldset"]) or titulo.find_next_sibling()
        if not rot or corpo is None:
            continue
        texto = clean_multiline(corpo)
        if texto.startswith(rot):
            texto = texto[len(rot) :].strip()
        if texto:
            out.setdefault(rot, _outros.anonimizar(texto))
    return out


def parse_detalhe(html: str) -> DetalhePergunta:
    """Página aberta pelo ícone da pergunta: pares rótulo/valor e seções de texto
    (pergunta, resposta, data e responsável pela resposta)."""
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        raise SigaaError("O SIGAA não abriu a pergunta" + (f": {' '.join(msgs)}" if msgs else "."))
    raiz = soup.select_one("#conteudo") or soup
    for form in raiz.select("form#novaPergunta"):
        form.decompose()  # o formulário de nova pergunta não faz parte do detalhe
    campos = _outros.pares_rotulo_valor(raiz)
    for k, v in _secoes_texto(raiz).items():
        campos.setdefault(k, v)
    if not campos:
        raise SigaaError("Página da pergunta sem dados reconhecíveis (o layout mudou?).")
    return DetalhePergunta(
        titulo=_outros.atalho(campos, *_TITULO[:2]),
        data=_outros.atalho(campos, *_DATA),
        situacao=_outros.atalho(campos, *_SITUACAO),
        pergunta=_outros.atalho(campos, r"^pergunta", r"^texto", r"^mensagem", r"^descri"),
        resposta=_outros.atalho(campos, r"^resposta$", r"^resposta( da)? coordena", r"^resposta"),
        data_resposta=_outros.atalho(campos, r"^data( da)? resposta", r"^respondid[oa] em"),
        respondida_por=_outros.atalho(campos, r"^respondid[oa] por", r"^responsavel"),
        campos=campos,
        mensagens=msgs,
    )


def id_resposta(tr: Tag) -> str | None:
    """Id da pergunta para ``tela_aluno.jsf?id=N``: ``habilitarDetalhes(N)`` no
    ``onclick``/``href`` do ícone "Ver Resposta" ou, sem ele, o ``id`` ``icone_N``/
    ``linha_N`` (JSP ``form.jsp``). ``None`` se a linha não usar esse mecanismo."""
    for el in tr.find_all(True):
        for attr in ("onclick", "href"):
            if m := _HABILITAR.search(el.get(attr) or ""):
                return m.group(1)
    for el in tr.find_all(id=_ID_ELEMENTO):
        if m := _ID_ELEMENTO.match(str(el.get("id"))):
            return m.group(1)
    return None


def _texto_resposta(soup: BeautifulSoup) -> str | None:
    """Texto da resposta: células de ``table.formulario`` (sem rótulo no JSP)."""
    partes: list[str] = []
    for tabela in soup.select("table.formulario"):
        for td in tabela.find_all(["td", "th"]):
            if td.find(["td", "th"]) is None and (t := clean_multiline(td)):
                partes.append(_outros.anonimizar(t))
    return "\n".join(partes) or None


def parse_resposta(html: str) -> DetalhePergunta:
    """Fragmento de ``tela_aluno.jsf?id=N`` (JSP ``geral/atendimento_aluno/tela_aluno.jsp``):
    "Esta pergunta ainda não foi respondida." (``respondida=False``) ou ``table.visualizacao``
    (h2 "Resposta"; Atendente, Titulo, Pergunta, Data/Hora do atendimento) seguida de
    ``table.formulario`` com o texto da resposta. Outro layout: leitura genérica
    (``parse_detalhe``)."""
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        raise SigaaError("O SIGAA não abriu a resposta" + (f": {' '.join(msgs)}" if msgs else "."))
    vis = soup.select_one("table.visualizacao")
    if vis is None:
        for node in soup.find_all(string=_NAO_RESPONDIDA):
            aviso = clean(node.parent.get_text(" ") if node.parent is not None else str(node))
            return DetalhePergunta(respondida=False, mensagens=[*msgs, aviso])
        return parse_detalhe(html)
    campos = _outros.pares_rotulo_valor(vis)
    resposta = _texto_resposta(soup)
    if resposta:
        campos.setdefault("Resposta", resposta)
    return DetalhePergunta(
        titulo=_outros.atalho(campos, *_TITULO[:2]),
        respondida=True,
        pergunta=_outros.atalho(campos, r"^pergunta", r"^texto", r"^mensagem"),
        resposta=_outros.atalho(campos, r"^resposta$", r"^resposta"),
        data_resposta=_outros.atalho(
            campos, r"^data/hora", r"^data( da)? resposta", r"^respondid[oa] em"
        ),
        respondida_por=_outros.atalho(
            campos, r"^atendente", r"^respondid[oa] por", r"^responsavel"
        ),
        campos=campos,
        mensagens=msgs,
    )


# --------------------------------------------------------------------------- navegação


async def listar(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU)
    perguntas, msgs = parse_perguntas(pagina.text)
    return {
        "total": len(perguntas),
        "perguntas": to_dict(perguntas),
        "mensagens": msgs,
        "observacao": (
            "Nenhuma pergunta enviada à coordenação; veja as mensagens do SIGAA."
            if not perguntas
            else "Use ler_pergunta_coordenacao com o título para ver o texto e a resposta."
        ),
    }


async def ler(client: SigaaClient, pergunta: str) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU)
        linhas, msgs = _linhas(pagina.text)
        if not linhas:
            raise SigaaError(
                "Não há perguntas para abrir" + (f": {' '.join(msgs)}" if msgs else ".")
            )

        escolhida, tr = _outros.escolher(
            linhas,
            pergunta,
            lambda it: it[0].titulo or " ".join(it[0].campos.values()),
            "pergunta",
            lambda it: list(it[0].campos.values()),
        )
        ident = id_resposta(tr)
        if ident is not None:  # ícone AJAX "Ver Resposta" (habilitarDetalhes)
            resp = await nav.get(f"{TELA_ALUNO}?id={ident}")
            det = parse_resposta(resp.text)
        else:  # outro layout: ícone jsfcljs/GET/botão-imagem
            resp = await _outros.abrir_visualizar(nav, pagina, tr)
            det = parse_detalhe(resp.text)
            if det.resposta is not None:
                det.respondida = True
    det.titulo = det.titulo or escolhida.titulo
    det.data = det.data or escolhida.data
    det.situacao = det.situacao or escolhida.situacao
    return to_dict(det)


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def perguntas_coordenacao(atualizar: bool = False) -> Any:
    """Perguntas que o estudante já enviou à coordenação do curso pelo Atendimento ao Aluno
    (Outros > Coordenação de Curso): título, data e situação de cada uma, com todas as
    colunas em 'campos'. Lista vazia + mensagens = nenhuma pergunta. Só consulta: para ler
    o texto e a resposta use ler_pergunta_coordenacao; para enviar uma pergunta nova,
    enviar_pergunta_coordenacao.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await listar(get_client())

    return await cached("atendimento:perguntas", f, atualizar)


@ferramenta(MUDA_ESTADO)
async def ler_pergunta_coordenacao(pergunta: str, atualizar: bool = False) -> Any:
    """Texto de uma pergunta à coordenação e a resposta (Atendimento ao Aluno, ícone "Ver
    Resposta"): título, situação, respondida (false = "ainda não foi respondida"), pergunta,
    resposta, data/hora e atendente da resposta, e os demais campos exibidos (sem dados
    pessoais).

    ATENÇÃO: é a mesma tela que o navegador abre, e o SIGAA, ao abri-la com um usuário que
    também tem vínculo de servidor, grava na pergunta o status "lida pelo atendente" (nesse
    caso uma pergunta já respondida pode passar a aparecer como não respondida). Para
    estudantes sem vínculo de servidor nada é alterado. Para só ver a lista e a situação sem
    abrir nenhuma pergunta, use perguntas_coordenacao.

    Args:
        pergunta: título como aparece em perguntas_coordenacao, um trecho único dele (sem
            diferenciar maiúsculas/acentos) ou a posição na lista ("1" = primeira).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await ler(get_client(), pergunta)

    return await cached(f"atendimento:pergunta:{_outros.norm(pergunta)}", f, atualizar)
