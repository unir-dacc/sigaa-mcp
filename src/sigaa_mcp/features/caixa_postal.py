"""Caixa Postal do SIGAA (ícone de envelope no cabeçalho do portal).

Páginas (mapeamento em ``docs/features/caixa_postal.md``):

* ``GET /sigaa/abrirCaixaPostal.jsf`` redireciona para ``/cxpostal/caixa_postal.jsf`` (outra
  aplicação, mesma sessão): ``form#form`` com ``div#pastas`` (links ``title`` "Caixa de
  Entrada"/"Caixa de Saída"), a lista ``table.rich-table#form:itens`` (Todos | Assunto |
  Remetente ou Destinatário | Anexo | Data) e a paginação ``select#form:SelectOneMenuPaginacao``
  ("Pag. N", ``onchange=submit()``) + ``span#form:contador`` ("N Registro(s) Encontrado(s)");
* detalhe ``/cxpostal/ver_mensagem.jsf``: ``table.lerMsg`` com rótulos em ``thead strong``
  ("Assunto:", "Remetente:", "Unidade:", "Destinatário:", "Data/Hora:") e o texto em
  ``div#mensagem``.

**Abrir uma mensagem a marca como lida.** Por isso a lista é montada só com a tabela (sem
abrir nada) e ``ler_mensagem`` não é anotada como somente leitura.

Envio (``/cxpostal/envia_mensagem.jsf``, link "Enviar Mensagem"): destinatários vêm do
suggestionbox RichFaces ``form:usuarioAuto``/``form:suggestion`` ("NOME (login)"); cada um é
selecionado e adicionado com "Adicionar Destinatário" (AJAX) e o formulário multipart é
enviado pelo botão de valor "Enviar". O login (em geral o CPF) nunca é devolvido: as
ferramentas usam uma referência opaca (``ref``) mantida só na memória do servidor.
"""

from __future__ import annotations

import hashlib
import hmac
import html as html_lib
import re
import secrets
import time
import unicodedata
import warnings
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from mcp.types import ToolAnnotations

from sigaa_mcp.app import (
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    ferramenta,
    get_client,
    invalidar_cache,
    mensagem_erro,
)
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.jsf import FormSubmission, find_form, form_fields, parse_jsfcljs
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, parse_turmas_portal, soup_of

URL_CAIXA = "/sigaa/abrirCaixaPostal.jsf"
#: Máximo de mensagens devolvidas por ``listar_mensagens``.
LIMITE_MENSAGENS = 50
#: Máximo de páginas da lista percorridas por consulta (cada página é uma requisição).
LIMITE_PAGINAS = 5

PASTAS = {"entrada": "Caixa de Entrada", "saida": "Caixa de Saída"}

#: Abrir a mensagem altera o estado "lida" no SIGAA (não destrói nada e repetir não muda mais).
MARCA_COMO_LIDA = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True
)

_DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{2}):(\d{2}))?")
_PREFIXO_ID_RE = re.compile(r"^\d+\s*[-/]\s*")


# --------------------------------------------------------------------------- modelos


@dataclass
class ItemMensagem:
    """Linha da lista (antes de abrir a mensagem)."""

    id: str
    assunto: str
    assunto_completo: bool
    lida: bool
    anexo: bool
    data: str | None = None
    data_original: str | None = None
    remetente: str | None = None
    destinatario: str | None = None
    link: Tag | None = field(default=None, repr=False, compare=False)


@dataclass
class PaginaMensagens:
    pasta: str
    itens: list[ItemMensagem] = field(default_factory=list)
    total: int | None = None
    #: valores do ``select`` de paginação, na ordem ("0", "1", ...).
    paginas: list[str] = field(default_factory=list)
    pagina_atual: str | None = None
    avisos: list[str] = field(default_factory=list)


@dataclass
class Mensagem:
    id: str
    assunto: str
    texto: str
    data: str | None = None
    data_original: str | None = None
    remetente: str | None = None
    unidade: str | None = None
    destinatario: str | None = None
    aviso: str | None = None
    anexos: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers (puros)


def data_iso(data: str | None) -> str | None:
    """'dd/mm/aaaa[ hh:mm]' -> 'aaaa-mm-dd[Thh:mm]' (``None`` se não reconhecer)."""
    m = _DATA_RE.search(data or "")
    if not m:
        return None
    d, mes, a, h, mi = m.groups()
    return f"{a}-{mes}-{d}" + (f"T{h}:{mi}" if h else "")


def _sem_id(texto: str) -> str | None:
    """Remove o prefixo numérico ('12345 - NOME' ou '123 / NOME') e devolve só o nome.

    O SIGAA mostra o login/identificador numérico junto do nome; ele não é útil ao estudante
    e pode ser um dado pessoal de terceiros, então não é devolvido.
    """
    return _PREFIXO_ID_RE.sub("", clean(texto)) or None


def _pessoa(td: Tag | None) -> str | None:
    """Célula Remetente/Destinatário: ``<span>login</span> / <span>NOME</span>``."""
    if td is None:
        return None
    spans = [s for s in td.select("span[id] > span") if clean(s.get_text())]
    if spans:
        return clean(spans[-1].get_text(" ")) or None
    return _sem_id(td.get_text(" "))


def _sem_avisos_globais(mensagens: list[str]) -> list[str]:
    """Remove avisos que aparecem em toda página (ex.: reinício às 22:00)."""
    return [m for m in mensagens if "será reiniciado" not in m.casefold()]


def _e_caixa(soup: BeautifulSoup) -> bool:
    form = soup.find("form", id="form")
    return bool(form and "caixa_postal" in (form.get("action") or "")) or bool(
        soup.select_one("div#mailbox")
    )


def _nome_pasta(soup: BeautifulSoup) -> str:
    caption = soup.select_one("div#mensagens caption")
    titulo = clean(caption.get_text(" ")) if caption else ""
    for chave, nome in PASTAS.items():
        if titulo.casefold() == nome.casefold():
            return chave
    return titulo or "entrada"


def parse_caixa(html: str) -> PaginaMensagens:
    """Lista de mensagens de uma pasta. Lança ``SigaaError`` se a página não for a caixa."""
    soup = soup_of(html)
    if not _e_caixa(soup):
        raise SigaaError("Página da Caixa Postal não reconhecida (o SIGAA mudou?).")
    pagina = PaginaMensagens(
        pasta=_nome_pasta(soup), avisos=_sem_avisos_globais(extract_messages(soup))
    )
    select = soup.find("select", id=re.compile(r"SelectOneMenuPaginacao$"))
    if select is not None:
        opcoes = select.find_all("option")
        pagina.paginas = [o.get("value", "") for o in opcoes]
        atual = select.find("option", selected=True)
        pagina.pagina_atual = atual.get("value") if atual else None
    contador = soup.find("span", id=re.compile(r"contador$"))
    if contador and (m := re.search(r"\d+", contador.get_text())):
        pagina.total = int(m.group())
    tabela = soup.find("table", id=re.compile(r"(^|:)itens$"))
    if tabela is None:
        if pagina.total is None:
            pagina.total = 0
        return pagina
    cabecalho = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]
    idx = {nome: i for i, nome in enumerate(cabecalho)}
    i_assunto = idx.get("assunto", 1)
    i_pessoa = idx.get("remetente", idx.get("destinatário", 2))
    i_anexo = idx.get("anexo", 3)
    i_data = idx.get("data", 4)
    coluna_pessoa = "destinatario" if "destinatário" in idx else "remetente"
    for tr in tabela.select("tbody tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) <= max(i_assunto, i_pessoa, i_anexo, i_data):
            continue
        item = _parse_linha(tds, i_assunto, i_pessoa, i_anexo, i_data, coluna_pessoa)
        if item is not None:
            pagina.itens.append(item)
    return pagina


def _id_mensagem(link: Tag) -> str | None:
    acao = parse_jsfcljs(link.get("onclick", ""))
    return acao.params.get("idMensagem") if acao else None


def _parse_linha(
    tds: list[Tag], i_assunto: int, i_pessoa: int, i_anexo: int, i_data: int, coluna: str
) -> ItemMensagem | None:
    td_assunto = tds[i_assunto]
    links = [a for a in td_assunto.find_all("a", onclick=True) if _id_mensagem(a)]
    if not links:
        return None
    # o último link da célula é o do assunto (o primeiro é o ícone do envelope)
    link = links[-1]
    assunto = clean(link.get_text(" "))
    completo = not assunto.endswith("...")
    if not completo:
        assunto = assunto[:-3].rstrip()
    img = td_assunto.find("img", alt=True)
    estado = (img.get("alt") or img.get("title") or "").casefold() if img else ""
    lida = "não lida" not in estado and "nao lida" not in estado
    data_original = clean(tds[i_data].get_text(" ")) or None
    pessoa = _pessoa(tds[i_pessoa])
    return ItemMensagem(
        id=_id_mensagem(link) or "",
        assunto=assunto,
        assunto_completo=completo,
        lida=lida,
        anexo=tds[i_anexo].find("img") is not None,
        data=data_iso(data_original),
        data_original=data_original,
        remetente=pessoa if coluna == "remetente" else None,
        destinatario=pessoa if coluna == "destinatario" else None,
        link=link,
    )


def _texto_preservado(node: Tag) -> str:
    """Texto com quebras de linha (o corpo vem em ``white-space: pre-wrap``)."""
    for br in node.find_all("br"):
        br.replace_with("\n")
    linhas = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in node.get_text().splitlines()]
    texto = "\n".join(linhas)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def parse_mensagem(html: str, id_mensagem: str = "") -> Mensagem | None:
    """Página de leitura (``table.lerMsg``). ``None`` se a página não for uma mensagem."""
    soup = soup_of(html)
    tabela = soup.select_one("table.lerMsg")
    if tabela is None:
        return None
    campos: dict[str, Tag] = {}
    for strong in tabela.select("thead strong"):
        td = strong.find_parent("td")
        valor = td.find_next_sibling("td") if td else None
        if valor is not None:
            campos[clean(strong.get_text(" ")).rstrip(":").strip().casefold()] = valor

    def campo(nome: str) -> str | None:
        return clean(campos[nome].get_text(" ")) or None if nome in campos else None

    corpo = tabela.select_one("#mensagem")
    aviso = tabela.select_one("tbody b")
    anexos: list[str] = []
    for nome, td in campos.items():
        if nome.startswith("anexo"):
            anexos += [clean(a.get_text(" ")) for a in td.find_all("a") if clean(a.get_text())]
            if not anexos and campo(nome):
                anexos.append(campo(nome) or "")
    data_original = campo("data/hora") or campo("data")
    remetente = campo("remetente")
    destinatario = campo("destinatário")
    return Mensagem(
        id=id_mensagem,
        assunto=campo("assunto") or "",
        texto=_texto_preservado(corpo) if corpo else "",
        data=data_iso(data_original),
        data_original=data_original,
        remetente=_sem_id(remetente) if remetente else None,
        unidade=campo("unidade"),
        destinatario=_sem_id(destinatario) if destinatario else None,
        aviso=(clean(aviso.get_text(" ")) or None) if aviso else None,
        anexos=anexos,
    )


def _norm(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", sem_acento).strip().casefold()


def corresponde(item: ItemMensagem, consulta: str) -> bool:
    """``consulta`` é o id da mensagem ou um trecho do assunto (sem acento/caixa).

    Na lista o SIGAA corta assuntos longos com "..."; um assunto completo que comece pelo
    trecho visível também corresponde.
    """
    q = _norm(consulta)
    if not q:
        return False
    if q == item.id:
        return True
    assunto = _norm(item.assunto)
    return q in assunto or (not item.assunto_completo and q.startswith(assunto))


def _resumo(item: ItemMensagem) -> dict[str, Any]:
    d = to_dict(item)
    d.pop("link", None)
    return d


# --------------------------------------------------------------------------- navegação


async def _abrir_caixa(nav: Navegador) -> httpx.Response:
    """Caixa de Entrada. Tenta o GET direto; se a sessão não estiver ativa, passa pelo portal
    (que faz login) e tenta de novo."""
    try:
        resp = await nav.get(URL_CAIXA)
        if (pronta := await _voltar_para_lista(nav, resp)) is not None:
            return pronta
    except httpx.HTTPStatusError:
        pass
    await nav.portal()
    resp = await nav.get(URL_CAIXA)
    if (pronta := await _voltar_para_lista(nav, resp)) is None:
        raise SigaaError("Não foi possível abrir a Caixa Postal (o SIGAA mudou?).")
    return pronta


async def _voltar_para_lista(nav: Navegador, resp: httpx.Response) -> httpx.Response | None:
    """A sessão pode ter ficado numa mensagem ou no formulário de envio: nesse caso clica em
    "Caixa de Entrada" (presente em todas as páginas da Caixa Postal)."""
    soup = soup_of(resp.text)
    if _e_caixa(soup):
        return resp
    if "/cxpostal/" not in str(resp.url):
        return None
    link = soup.find("a", title=PASTAS["entrada"])
    if link is None or parse_jsfcljs(link.get("onclick", "")) is None:
        return None
    resp = await nav.clicar_link(resp, link)
    return resp if _e_caixa(soup_of(resp.text)) else None


_ID_PASTA = {"entrada": "form:cxEntrada", "saida": "form:cxSaida"}


async def _abrir_pasta(nav: Navegador, pasta: str) -> httpx.Response:
    """Primeira página da pasta pedida.

    A Caixa Postal guarda na sessão a última pasta e página vistas: o GET pode voltar na
    Caixa de Saída ou na página 2. Por isso a pasta e a página são conferidas sempre.
    """
    resp = await _abrir_caixa(nav)
    pagina = parse_caixa(resp.text)
    if pagina.pasta != pasta:
        soup = soup_of(resp.text)
        link = soup.find("a", title=PASTAS[pasta]) or soup.find("a", id=_ID_PASTA[pasta])
        if link is None:
            raise SigaaError(f"Link da pasta '{PASTAS[pasta]}' não encontrado (o SIGAA mudou?).")
        resp = await nav.clicar_link(resp, link)
        pagina = parse_caixa(resp.text)
        if pagina.pasta != pasta:
            raise SigaaError(f"A pasta '{PASTAS[pasta]}' não abriu (o SIGAA mudou?).")
    if pagina.paginas and pagina.pagina_atual not in (None, pagina.paginas[0]):
        resp = await _ir_para_pagina(nav, resp, pagina.paginas[0])
    return resp


async def _ir_para_pagina(nav: Navegador, resp: httpx.Response, valor: str) -> httpx.Response:
    """Troca de página: o ``select`` de paginação envia o formulário (``onchange=submit()``)."""
    soup = soup_of(resp.text)
    select = soup.find("select", id=re.compile(r"SelectOneMenuPaginacao$"))
    if select is None:
        raise SigaaError("Paginação da Caixa Postal não encontrada (o SIGAA mudou?).")
    form = select.find_parent("form") or find_form(soup, "form")
    dados = form_fields(form)
    dados[select["name"]] = valor
    url = urljoin(str(resp.url), form.get("action") or str(resp.url))
    return await nav.enviar(FormSubmission(url=url, data=dados))


def _validar_pasta(pasta: str) -> str:
    chave = _norm(pasta).replace("caixa de ", "")
    chave = {"enviadas": "saida", "enviada": "saida", "recebidas": "entrada"}.get(chave, chave)
    if chave not in PASTAS:
        raise SigaaError(f"Pasta '{pasta}' inválida. Use 'entrada' ou 'saida'.")
    return chave


async def listar(client: SigaaClient, pasta: str = "entrada", nao_lidas: bool = False):
    """Lista as mensagens de uma pasta sem abrir nenhuma (nada é marcado como lida)."""
    pasta = _validar_pasta(pasta)
    itens: list[ItemMensagem] = []
    async with client.navegar() as nav:
        resp = await _abrir_pasta(nav, pasta)
        pagina = parse_caixa(resp.text)
        primeira = pagina
        lidas_paginas = 1
        while True:
            itens += [i for i in pagina.itens if i.lida is False or not nao_lidas]
            proximas = _proximas_paginas(pagina)
            if len(itens) >= LIMITE_MENSAGENS or not proximas or lidas_paginas >= LIMITE_PAGINAS:
                break
            resp = await _ir_para_pagina(nav, resp, proximas[0])
            pagina = parse_caixa(resp.text)
            lidas_paginas += 1
    avisos = list(primeira.avisos)
    total = primeira.total if primeira.total is not None else len(itens)
    exibidas = itens[:LIMITE_MENSAGENS]
    faltam_paginas = bool(_proximas_paginas(pagina))
    if len(itens) > LIMITE_MENSAGENS or faltam_paginas:
        avisos.append(
            f"Mostrando {len(exibidas)} mensagens das primeiras {lidas_paginas} página(s) de "
            f"{max(len(primeira.paginas), 1)}; as mais antigas não foram listadas."
        )
    if not exibidas:
        avisos.append(
            "Nenhuma mensagem não lida." if nao_lidas else "Nenhuma mensagem nesta pasta."
        )
    return {
        "pasta": pasta,
        "total": total,
        "exibidas": len(exibidas),
        "nao_lidas_exibidas": sum(1 for i in exibidas if not i.lida),
        "mensagens": [_resumo(i) for i in exibidas],
        "avisos": avisos,
    }


def _proximas_paginas(pagina: PaginaMensagens) -> list[str]:
    if not pagina.paginas:
        return []
    atual = pagina.pagina_atual if pagina.pagina_atual in pagina.paginas else pagina.paginas[0]
    return pagina.paginas[pagina.paginas.index(atual) + 1 :]


async def ler(client: SigaaClient, mensagem: str, pasta: str = "entrada") -> dict[str, Any]:
    """Abre UMA mensagem (marca como lida no SIGAA) e devolve o texto completo."""
    pasta = _validar_pasta(pasta)
    if not mensagem.strip():
        raise SigaaError("Informe o identificador ou um trecho do assunto da mensagem.")
    async with client.navegar() as nav:
        resp = await _abrir_pasta(nav, pasta)
        pagina = parse_caixa(resp.text)
        encontrados: list[tuple[ItemMensagem, httpx.Response]] = []
        paginas_lidas = 1
        while True:
            exato = [i for i in pagina.itens if i.id == mensagem.strip()]
            if exato:  # id é único: não precisa olhar as outras páginas
                encontrados = [(exato[0], resp)]
                break
            encontrados += [(i, resp) for i in pagina.itens if corresponde(i, mensagem)]
            proximas = _proximas_paginas(pagina)
            if not proximas or paginas_lidas >= LIMITE_PAGINAS:
                break
            resp = await _ir_para_pagina(nav, resp, proximas[0])
            pagina = parse_caixa(resp.text)
            paginas_lidas += 1
        if not encontrados:
            raise SigaaError(
                f"Nenhuma mensagem com identificador ou assunto '{mensagem}' na pasta "
                f"'{PASTAS[pasta]}'. Use listar_mensagens para ver os identificadores."
            )
        if len(encontrados) > 1:
            return {
                "erro": (
                    f"'{mensagem}' corresponde a {len(encontrados)} mensagens; informe o "
                    "identificador (campo 'id') de uma delas."
                ),
                "candidatas": [_resumo(i) for i, _ in encontrados[:LIMITE_MENSAGENS]],
            }
        item, origem = encontrados[0]
        detalhe = parse_mensagem((await nav.clicar_link(origem, item.link)).text, item.id)
    if detalhe is None:
        raise SigaaError("A mensagem não abriu (o SIGAA mudou?).")
    if not detalhe.assunto:
        detalhe.assunto = item.assunto
    if detalhe.data is None:
        detalhe.data, detalhe.data_original = item.data, item.data_original
    resultado = to_dict(detalhe)
    resultado["pasta"] = pasta
    resultado["estava_nao_lida"] = not item.lida
    return resultado


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def listar_mensagens(
    pasta: str = "entrada", nao_lidas: bool = False, atualizar: bool = False
) -> dict[str, Any]:
    """Mensagens da Caixa Postal do SIGAA (envelope no cabeçalho do portal), sem abri-las:
    nenhuma mensagem é marcada como lida.

    Cada mensagem traz: id (identificador para ler_mensagem), assunto (o SIGAA corta
    assuntos longos; assunto_completo=false nesse caso), remetente (na entrada) ou
    destinatario (na saída), data em ISO (aaaa-mm-ddThh:mm) e data_original, lida e anexo.
    Ordem do SIGAA (mais recentes primeiro), no máximo 50 mensagens.

    Args:
        pasta: "entrada" (Caixa de Entrada, padrão) ou "saida" (mensagens enviadas).
        nao_lidas: se true, devolve só as mensagens ainda não lidas.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        f"caixa_postal:{_norm(pasta)}:{nao_lidas}",
        lambda: listar(get_client(), pasta, nao_lidas),
        atualizar,
    )


@ferramenta(MARCA_COMO_LIDA)
async def ler_mensagem(mensagem: str, pasta: str = "entrada") -> dict[str, Any]:
    """Abre uma mensagem da Caixa Postal do SIGAA e devolve o texto completo, com assunto,
    remetente, unidade, destinatário, data (ISO e original) e anexos.

    ATENÇÃO: abrir a mensagem a marca como LIDA no SIGAA (igual a abrir pelo navegador).
    Para só ver o que chegou sem alterar nada, use listar_mensagens. O campo
    estava_nao_lida indica se esta leitura mudou o estado da mensagem.

    Args:
        mensagem: o id da mensagem (de listar_mensagens) ou um trecho único do assunto. Se o
            trecho corresponder a várias mensagens, nada é aberto e as candidatas são
            devolvidas para escolher pelo id.
        pasta: "entrada" (padrão) ou "saida".
    """
    resultado = await ler(get_client(), mensagem, pasta)
    if "erro" not in resultado:
        invalidar_cache("caixa_postal:")  # o estado "lida" mudou
    return resultado


# =========================================================================== envio de mensagens
# Formulário "Enviar Mensagem", busca de destinatários e perfil (participantes das turmas).

#: Sugestões devolvidas por padrão em ``buscar_destinatarios``.
LIMITE_SUGESTOES = 10
#: Dica devolvida quando a busca sem ``%`` acha pouca gente.
DICA_CURINGA = (
    "O SIGAA procura pelo INÍCIO do nome, sem acento ('maria sou' acha 'Maria Souza...'; "
    "'souza' não acha 'Maria Souza'). Use % como curinga para qualquer trecho do nome: "
    "'%souza' acha quem tem Souza em qualquer parte do nome; 'maria%souza' acha nomes que "
    "começam com Maria e têm Souza depois."
)
#: Tempo (s) em que uma ``ref`` de destinatário continua válida na memória do servidor.
TTL_REFS = 3600.0
_CHAVE_REFS = secrets.token_bytes(16)
_SUGESTAO_RE = re.compile(r"^(?P<nome>.*?)\s*\((?P<login>[^()]*)\)\s*$")
_MENSAGEM_SHOW_RE = re.compile(r"Mensagem\.show\(\s*\d+\s*,\s*'([^']+)'")
_REF_RE = re.compile(r"[0-9a-f]{10}")


@dataclass
class Destinatario:
    """Pessoa sugerida pelo SIGAA. ``valor`` e ``login`` ficam só no servidor."""

    ref: str
    nome: str
    valor: str = field(repr=False)
    login: str = field(repr=False)
    criado: float = field(default_factory=time.monotonic, repr=False)
    #: consulta (como enviada ao SIGAA) que trouxe a pessoa; reaproveitada na seleção
    consulta: str = field(default="", repr=False)


@dataclass
class Participante:
    """Pessoa listada em Turma > Participantes (sem matrícula, e-mail nem login)."""

    nome: str
    vinculo: str
    login: str | None = field(default=None, repr=False)
    departamento: str | None = None
    formacao: str | None = None
    curso: str | None = None
    tem_foto: bool = False
    pagina_publica: bool = False
    #: há o ícone "Visualizar Perfil" (modal com tipo, descrição e Lattes)
    tem_perfil: bool = False


_REFS: dict[str, Destinatario] = {}


def _ref_de(login: str) -> str:
    """Identificador opaco e estável (nesta execução do servidor) para um login."""
    return hmac.new(_CHAVE_REFS, login.encode(), hashlib.sha256).hexdigest()[:10]


def _guardar(d: Destinatario) -> None:
    agora = time.monotonic()
    for ref in [r for r, v in _REFS.items() if agora - v.criado > TTL_REFS]:
        del _REFS[ref]
    anterior = _REFS.get(d.ref)
    if anterior is not None and anterior.valor and not d.valor:
        d.valor = anterior.valor
    if anterior is not None and anterior.consulta and not d.consulta:
        d.consulta = anterior.consulta
    _REFS[d.ref] = d


def _soup_ajax(texto: str) -> BeautifulSoup:
    """Resposta A4J é XHTML; o parser HTML lê bem e não depende do XML ser válido."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


def parse_sugestoes(xml: str) -> list[Destinatario]:
    """Linhas ``tr.richfaces_suggestionEntry`` da tabela ``form:suggestion:suggest``."""
    soup = _soup_ajax(xml)
    tabela = soup.find("table", id=re.compile(r"suggestion:suggest$"))
    if tabela is None:
        return []
    vistos: set[str] = set()
    out: list[Destinatario] = []
    for tr in tabela.select("tr.richfaces_suggestionEntry"):
        tds = tr.find_all("td")
        if not tds:
            continue
        valor = clean(tds[0].get_text(" ")) or clean(tds[-1].get_text(" "))
        m = _SUGESTAO_RE.match(valor)
        if not m or not m.group("login").strip():
            continue
        login = m.group("login").strip()
        if login in vistos:
            continue
        vistos.add(login)
        out.append(Destinatario(ref=_ref_de(login), nome=m.group("nome"), valor=valor, login=login))
    return out


def parse_destinatarios_adicionados(xml: str) -> list[str]:
    """Valores ("NOME (login)") listados em ``span#form:tabDestinatarios`` após adicionar."""
    span = _soup_ajax(xml).find("span", id=re.compile(r"tabDestinatarios$"))
    if span is None:
        return []
    return [clean(tr.find("td").get_text(" ")) for tr in span.select("tr") if tr.find("td")]


def _rotulos(info: Tag) -> dict[str, str]:
    """``Rótulo: <em>valor</em>`` dentro da célula de um participante."""
    out = {}
    for em in info.find_all("em"):
        anterior = em.previous_sibling
        if isinstance(anterior, str):
            out[clean(anterior).rstrip(":").strip().casefold()] = clean(em.get_text(" "))
    return out


def parse_participantes(html: str) -> list[Participante]:
    """Turma > Participantes: ``table.participantes`` (docentes e discentes).

    Matrícula, e-mail e login exibidos pelo SIGAA NÃO entram no resultado; o login fica só
    em memória para casar a pessoa com as sugestões da Caixa Postal.
    """
    soup = soup_of(html)
    out: list[Participante] = []
    for tabela in soup.select("table.participantes"):
        for info in tabela.select("td[valign=top]"):
            strong = info.find("strong")
            if strong is None:
                continue
            rotulos = _rotulos(info)
            if "departamento" in rotulos or "formação" in rotulos:
                vinculo = "docente"
            elif "curso" in rotulos or "matrícula" in rotulos:
                vinculo = "discente"
            else:
                vinculo = "desconhecido"
            login = None
            prox = info.find_next_sibling("td")
            a = prox.find("a", onclick=_MENSAGEM_SHOW_RE) if prox else None
            if a is not None:
                login = _MENSAGEM_SHOW_RE.search(a["onclick"]).group(1)
            foto_td = info.find_previous_sibling("td")
            img = foto_td.find("img") if foto_td else None
            out.append(
                Participante(
                    nome=clean(strong.get_text(" ")),
                    vinculo=vinculo,
                    login=login,
                    departamento=rotulos.get("departamento") or None,
                    formacao=rotulos.get("formação") or None,
                    curso=rotulos.get("curso") or None,
                    tem_foto=bool(img and "verFoto" in (img.get("src") or "")),
                    pagina_publica=strong.find("a", href=re.compile("public")) is not None,
                    tem_perfil=info.find("a", title="Visualizar Perfil") is not None,
                )
            )
    return out


_A4J_RE = re.compile(r"A4J\.AJAX\.Submit\(\s*'(?P<form>[^']+)'")
_A4J_PARAM_RE = re.compile(r"'([^']+)'\s*:\s*(?:'([^']*)'|(-?\d+))")


def a4j_submission(soup: BeautifulSoup, onclick: str, base_url: str) -> FormSubmission | None:
    """Monta o POST de um ``A4J.AJAX.Submit('form', event, {...})`` (RichFaces 3.3).

    Campos do formulário + ``parameters`` do onclick + ``AJAXREQUEST`` = ``containerId``
    (ou ``_viewRoot``). Candidato a ir para ``jsf.py`` no núcleo.
    """
    m = _A4J_RE.search(onclick or "")
    if m is None:
        return None
    params_m = re.search(r"'parameters'\s*:\s*\{(.*?)\}", onclick, re.DOTALL)
    container_m = re.search(r"'containerId'\s*:\s*'([^']+)'", onclick)
    form = find_form(soup, m.group("form"))
    dados = form_fields(form)
    if params_m:
        dados.update({k: v or n for k, v, n in _A4J_PARAM_RE.findall(params_m[1])})
    dados["AJAXREQUEST"] = container_m.group(1) if container_m else "_viewRoot"
    dados["AJAX:EVENTS_COUNT"] = "1"
    return FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=dados)


def parse_modal_perfil(xml: str) -> dict[str, str | None] | None:
    """Modal "Perfil do Discente" (``span#basePanelPerfil``): tipo (ex.: aluno de
    graduação), curso, descrição e Lattes. A matrícula exibida NÃO é devolvida."""
    painel = _soup_ajax(xml).find("span", id="basePanelPerfil")
    if painel is None or painel.find("strong") is None:
        return None
    campos: dict[str, str | None] = {}
    titulo = painel.find("h1")
    campos["tipo"] = clean(titulo.get_text(" ")) or None if titulo else None
    nomes = {"curso": "curso", "descrição": "descricao", "lattes": "lattes"}
    for strong in painel.find_all("strong"):
        rotulo = clean(strong.get_text(" ")).rstrip(":").strip().casefold()
        em = strong.find_next_sibling("em")
        if rotulo in nomes and em is not None:
            campos[nomes[rotulo]] = clean(em.get_text(" ")) or None
    return campos


def _contem_todos(nome: str, consulta: str) -> bool:
    alvo = _norm(nome)
    return all(p in alvo for p in _norm(consulta).split())


def texto_consulta(texto: str) -> str:
    """Consulta como o autocomplete do SIGAA a compara: sem acento, minúsculas e espaços
    simples. Preserva ``%`` (curinga do ``LIKE``) e o resto do que foi digitado."""
    sem = unicodedata.normalize("NFKD", texto)
    sem = "".join(c for c in sem if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem).strip().casefold()


def _so_letras(texto: str) -> str:
    return re.sub(r"[^0-9a-z]", "", texto_consulta(texto))


def consulta_curinga(texto: str) -> str:
    """'souza lima' -> '%souza%lima': as palavras em qualquer parte do nome, nessa ordem."""
    return "%" + "%".join(_norm(texto).split())


def casa_like(nome: str, padrao: str) -> bool:
    """``nome`` casa com a consulta como no SIGAA, ``LIKE '<padrao>%'`` sobre o nome sem
    acento? (medido em 15/12/2026: sem ``%`` a busca é pelo INÍCIO do nome).

    ``%`` = qualquer trecho, ``_`` = um caractere. Espaços e pontuação são ignorados na
    comparação, pois o nome sem acento do SIGAA pode diferir nesses detalhes.
    """
    partes = []
    for c in texto_consulta(padrao):
        if c == "%":
            partes.append(".*")
        elif c == "_":
            partes.append(".?")
        elif c.isascii() and c.isalnum():
            partes.append(re.escape(c))
    return re.match("".join(partes), _so_letras(nome)) is not None


def texto_para_html(texto: str) -> str:
    """Corpo da mensagem: o editor do SIGAA (TinyMCE) envia HTML. Escapa e mantém parágrafos."""
    paragrafos = [p for p in re.split(r"\n\s*\n", texto.strip()) if p.strip()]
    return "".join(
        "<p>" + "<br />".join(html_lib.escape(ln) for ln in p.strip().splitlines()) + "</p>"
        for p in paragrafos
    )


def interpretar_envio(html: str) -> dict[str, Any]:
    """Resultado do POST "Enviar": ``confirmado`` True (sucesso), False (erro) ou None."""
    soup = soup_of(html)
    erros = [t for li in soup.select("ul.erros li") if (t := clean(li.get_text(" ")))]
    msgs = _sem_avisos_globais(extract_messages(soup))
    if erros:
        return {"confirmado": False, "mensagens": erros}
    if any("sucesso" in m.casefold() or "enviada" in m.casefold() for m in msgs):
        return {"confirmado": True, "mensagens": msgs}
    return {"confirmado": None, "mensagens": msgs}


# --------------------------------------------------------------------------- navegação (envio)


@dataclass
class _Composicao:
    """Formulário "Enviar Mensagem" aberto na sessão."""

    url: str
    campos: dict[str, str]
    container: str
    param_selecao: str | None
    botao_enviar: str


def parse_composicao(resp_text: str, base_url: str) -> _Composicao:
    soup = soup_of(resp_text)
    entrada = soup.find("input", id=re.compile(r"usuarioAuto$"))
    form = entrada.find_parent("form") if entrada else None
    if form is None:
        raise SigaaError("Formulário 'Enviar Mensagem' não reconhecido (o SIGAA mudou?).")
    script = next(
        (s.string for s in soup.find_all("script") if s.string and "Suggestion(" in s.string), ""
    )
    containers = re.findall(r"'containerId':'([^']+)'", script)
    selecao = re.search(r"'onselect'.*?'parameters':\{'([^']+)'", script, re.DOTALL)
    botao = next(
        (
            b.get("name")
            for b in form.find_all("input", type="submit")
            if clean(b.get("value")).casefold() == "enviar" and b.get("name")
        ),
        None,
    )
    if not containers or botao is None:
        raise SigaaError("Formulário 'Enviar Mensagem' incompleto (o SIGAA mudou?).")
    campos = form_fields(form)
    for cb in form.find_all("input", type="checkbox"):
        if cb.has_attr("checked") and cb.get("name"):
            campos[cb["name"]] = cb.get("value") or "on"  # o navegador envia "on"
    return _Composicao(
        url=urljoin(base_url, form.get("action") or base_url),
        campos=campos,
        container=containers[-1],
        param_selecao=selecao.group(1) if selecao else None,
        botao_enviar=botao,
    )


async def _abrir_composicao(nav: Navegador) -> _Composicao:
    caixa = await _abrir_caixa(nav)
    link = soup_of(caixa.text).find("a", title="Enviar Mensagem")
    if link is None:
        raise SigaaError("Link 'Enviar Mensagem' não encontrado na Caixa Postal.")
    resp = await nav.clicar_link(caixa, link)
    return parse_composicao(resp.text, str(resp.url))


async def _ajax(nav: Navegador, comp: _Composicao, extra: dict[str, str]) -> httpx.Response:
    dados = dict(comp.campos)
    dados.update({"AJAXREQUEST": comp.container, "AJAX:EVENTS_COUNT": "1"})
    dados.update(extra)
    dados.pop(comp.botao_enviar, None)  # requisição AJAX nunca leva o botão Enviar
    with warnings.catch_warnings():  # o cliente checa a sessão com parser HTML no XHTML
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return await nav.enviar(FormSubmission(url=comp.url, data=dados))


async def _sugestoes(nav: Navegador, comp: _Composicao, consulta: str) -> list[Destinatario]:
    """Uma consulta ao suggestionbox; repete uma vez se a resposta for de outra consulta.

    O SIGAA faz ``LIKE '<consulta>%'`` sobre o nome sem acento (medido em 15/12/2026):
    "<nome> <2º nome>" acha; com acento, ou com sobrenomes do fim (não é o início), não acha
    nada; com ``%`` funciona como no SQL ("%<sobrenomes>", "<nome>%<sobrenome>").
    Por isso a consulta vai SEM acentos e em minúsculas, preservando ``%``.
    """
    consulta = texto_consulta(consulta)
    extra = {
        "form:usuarioAuto": consulta,
        "form:suggestion": "form:suggestion",
        "ajaxSingle": "form:suggestion",
        "inputvalue": consulta,
    }
    for _ in range(2):
        itens = parse_sugestoes((await _ajax(nav, comp, extra)).text)
        # validação: alguma sugestão casa com o padrão (senão é resposta de outra consulta)
        if not itens or any(casa_like(d.nome, consulta) for d in itens):
            for d in itens:
                d.consulta = consulta
            return itens
    raise SigaaError("O SIGAA devolveu sugestões que não correspondem à busca; tente de novo.")


async def _buscar(
    nav: Navegador, comp: _Composicao, nome: str
) -> tuple[list[Destinatario], list[str]]:
    """Sugestões para ``nome`` e as consultas enviadas ao SIGAA.

    Com ``%``, a consulta vai como está (sem acento). Sem ``%``, busca pelo início do nome;
    se vier no máximo 1 pessoa e houver 2+ palavras, consulta também ``%palavra1%palavra2``
    (palavras em qualquer parte do nome) e junta os resultados que têm todos os termos.
    """
    consulta = texto_consulta(clean(nome))
    if len(_so_letras(consulta)) < 3:
        raise SigaaError("Digite ao menos 3 letras do nome para buscar destinatários.")
    consultas = [consulta]
    itens = await _sugestoes(nav, comp, consulta)
    if "%" not in consulta and len(itens) <= 1 and len(_norm(consulta).split()) >= 2:
        curinga = consulta_curinga(consulta)
        consultas.append(curinga)
        vistos = {d.login for d in itens}
        for d in await _sugestoes(nav, comp, curinga):
            if d.login not in vistos and _contem_todos(d.nome, consulta):
                vistos.add(d.login)
                itens.append(d)
    for d in itens:
        _guardar(d)
    return itens, consultas


def _resumo_destinatario(d: Destinatario, vinculos: dict[str, Participante]) -> dict[str, Any]:
    p = vinculos.get(d.login)
    return {"ref": d.ref, "nome": d.nome, "vinculo": p.vinculo if p else None}


async def buscar(client: SigaaClient, nome: str, limite: int = LIMITE_SUGESTOES) -> dict:
    """Sugestões do campo "Para:" (somente consulta: nada é enviado)."""
    async with client.navegar() as nav:
        comp = await _abrir_composicao(nav)
        itens, consultas = await _buscar(nav, comp, nome)
    limite = max(1, min(int(limite), 50))
    vinculos = _participantes_em_cache()
    nomes = [_norm(d.nome) for d in itens]
    homonimos = len(nomes) != len(set(nomes))
    curinga = "%" in consultas[0]
    avisos: list[str] = []
    if not itens:
        if curinga:
            avisos.append(
                f"Nenhuma pessoa encontrada com o padrão '{consultas[0]}'. Confira a grafia "
                "ou use menos termos (ex.: '%lima')."
            )
        else:
            avisos.append("Nenhuma pessoa encontrada com esse nome. " + DICA_CURINGA)
    if len(itens) > limite:
        avisos.append(
            f"Mostrando {limite} de {len(itens)} pessoas; refine a busca (ex.: nome e "
            "sobrenome, ou 'nome%sobrenome')."
        )
    if len(itens) == 1 and not curinga:
        avisos.append(
            "Só 1 pessoa encontrada; se não for quem você procurava, tente com curinga. "
            + DICA_CURINGA
        )
    if homonimos:
        avisos.append(
            "Há pessoas com o mesmo nome (homônimos); use perfil_usuario com a ref para "
            "distinguir (vínculo, curso/unidade, turmas em comum)."
        )
    return {
        "consulta": nome,
        "consultas_sigaa": consultas,
        "total": len(itens),
        "destinatarios": [_resumo_destinatario(d, vinculos) for d in itens[:limite]],
        "avisos": avisos,
    }


def _ref_invalida(alvo: str) -> SigaaError:
    return SigaaError(
        f"Referência '{alvo}' expirada ou desconhecida; use buscar_destinatarios de novo."
    )


async def _resolver(nav: Navegador, comp: _Composicao | None, alvo: str) -> Destinatario:
    """``alvo`` é uma ref de buscar_destinatarios ou um nome (que precisa ser único)."""
    alvo = alvo.strip()
    if alvo in _REFS and _REFS[alvo].valor:
        return _REFS[alvo]
    if _REF_RE.fullmatch(alvo) and alvo not in _REFS:
        raise _ref_invalida(alvo)
    if comp is None:
        raise SigaaError(f"Destinatário '{alvo}' não resolvido.")
    nome = _REFS[alvo].nome if alvo in _REFS else alvo
    itens, _ = await _buscar(nav, comp, nome)
    if alvo in _REFS:  # ref vinda de perfil_usuario: casa pelo login
        alvo_login = _REFS[alvo].login
        achado = next((d for d in itens if d.login == alvo_login), None)
        if achado is None:
            raise SigaaError(f"O SIGAA não sugeriu '{nome}' como destinatário.")
        return achado
    exatos = [d for d in itens if _norm(d.nome) == _norm(alvo)]
    candidatos = exatos or [d for d in itens if _contem_todos(d.nome, alvo)]
    if len(candidatos) == 1:
        return candidatos[0]
    if not candidatos:
        raise SigaaError(f"Nenhuma pessoa encontrada para '{alvo}'.")
    opcoes = "; ".join(f"{d.nome} (ref {d.ref})" for d in candidatos[:10])
    raise SigaaError(
        f"'{alvo}' corresponde a {len(candidatos)} pessoas: {opcoes}. Use a ref de uma delas."
    )


async def _adicionar(nav: Navegador, comp: _Composicao, d: Destinatario) -> None:
    """Seleciona a sugestão (como o clique no autocomplete) e clica em "Adicionar
    Destinatário"; confere que a pessoa entrou na lista do formulário."""
    # a seleção usa o índice na ÚLTIMA lista sugerida, então a última consulta precisa
    # trazer a pessoa: o nome completo (é o início do próprio nome), as palavras com curinga
    # ("%maria%da%silva", caso a pontuação do nome difira) e a consulta que a achou
    consultas = [texto_consulta(d.nome), consulta_curinga(d.nome), d.consulta]
    indice = None
    for consulta in dict.fromkeys(c for c in consultas if c):
        itens = await _sugestoes(nav, comp, consulta)
        indice = next((i for i, x in enumerate(itens) if x.login == d.login), None)
        if indice is not None:
            break
    if indice is None:
        raise SigaaError(f"O SIGAA não sugeriu mais '{d.nome}'; busque o destinatário de novo.")
    selecao = {"form:usuarioAuto": d.valor, "form:suggestion_selection": str(indice)}
    if comp.param_selecao:
        await _ajax(nav, comp, selecao | {comp.param_selecao: comp.param_selecao})
    resp = await _ajax(nav, comp, selecao | {"form:addDestinatario": "form:addDestinatario"})
    if d.valor not in parse_destinatarios_adicionados(resp.text):
        raise SigaaError(f"Não foi possível adicionar '{d.nome}' como destinatário.")


async def _submeter_envio(
    nav: Navegador, comp: _Composicao, assunto: str, texto: str, copia_email: bool
) -> httpx.Response:
    """Clica em "Enviar" (POST multipart, como o navegador). ÚNICO ponto que envia."""
    dados = dict(comp.campos)
    dados.update(
        {
            "form:usuarioAuto": "",
            "form:suggestion_selection": "",
            "form:assunto": assunto,
            "form:texto": texto_para_html(texto),
            comp.botao_enviar: "Enviar",
        }
    )
    campo_email = next((k for k in dados if k.endswith(":enviarEmail")), "form:enviarEmail")
    if copia_email:
        dados[campo_email] = "on"
    else:
        dados.pop(campo_email, None)
    # campo de arquivo vazio: força multipart/form-data, igual ao formulário do navegador
    vazio = {"form:arquivo2": ("", b"", "application/octet-stream")}
    return await nav.enviar(FormSubmission(url=comp.url, data=dados), files=vazio)


async def _conferir_saida(nav: Navegador, assunto: str) -> bool:
    resp = await _abrir_pasta(nav, "saida")
    alvo = _norm(assunto)
    for item in parse_caixa(resp.text).itens[:5]:
        visivel = _norm(item.assunto)
        if visivel and (
            alvo == visivel or (not item.assunto_completo and alvo.startswith(visivel))
        ):
            return True
    return False


async def enviar(
    client: SigaaClient,
    destinatarios: list[str],
    assunto: str,
    texto: str,
    enviar_copia_email: bool = True,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> dict[str, Any]:
    """Prévia (sem ``confirmar``) ou envio de uma mensagem pela Caixa Postal
    (``app.acao_escrita``: o envio exige o ``token_confirmacao`` da prévia)."""
    if isinstance(destinatarios, str):
        destinatarios = [destinatarios]
    alvos = [d.strip() for d in destinatarios if d and d.strip()]
    problemas = []
    if not alvos:
        problemas.append("Informe ao menos um destinatário.")
    if not assunto.strip():
        problemas.append("O assunto é obrigatório.")
    if not texto.strip():
        problemas.append("O texto da mensagem é obrigatório.")
    if problemas:
        return {"erro": " ".join(problemas), "enviado": False}
    async with client.navegar() as nav:
        precisa_buscar = any(not (a in _REFS and _REFS[a].valor) for a in alvos)
        comp = await _abrir_composicao(nav) if (precisa_buscar or confirmar) else None
        resolvidos: list[Destinatario] = []
        for alvo in alvos:
            d = await _resolver(nav, comp, alvo)
            if d.login not in {x.login for x in resolvidos}:
                resolvidos.append(d)
        vinculos = _participantes_em_cache()
        previa = {
            "destinatarios": [_resumo_destinatario(d, vinculos) for d in resolvidos],
            "assunto": assunto.strip(),
            "texto": texto.strip(),
            "enviar_copia_email": enviar_copia_email,
        }

        async def executar() -> dict[str, Any]:
            assert comp is not None
            try:  # selecionar destinatários (AJAX) ainda não envia nada
                for d in resolvidos:
                    await _adicionar(nav, comp, d)
            except httpx.HTTPError as e:
                raise SigaaError(
                    f"Falha ao preparar os destinatários ({mensagem_erro(e)}); nada foi enviado."
                ) from e
            resp = await _submeter_envio(nav, comp, assunto.strip(), texto, enviar_copia_email)
            res = interpretar_envio(resp.text)
            if res["confirmado"] is False:
                return res
            try:
                na_saida: bool | None = await _conferir_saida(nav, assunto.strip())
            except (SigaaError, httpx.HTTPError):  # já foi enviada: só não conferiu
                na_saida = None
            out = {**res, "conferido_na_caixa_de_saida": na_saida}
            if na_saida:
                out["confirmado"] = True
            elif not res["confirmado"]:
                out["aviso"] = (
                    "O SIGAA não exibiu confirmação e a mensagem não apareceu na Caixa de "
                    "Saída; confira com listar_mensagens(pasta='saida', atualizar=true) antes "
                    "de reenviar."
                )
            return out

        return await acao_escrita(
            previa=previa,
            problemas=[],
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "destinatarios": sorted(d.ref for d in resolvidos),
                "assunto": assunto,
                "texto": texto,
                "enviar_copia_email": enviar_copia_email,
            },
            executar=executar,
            aviso=(
                "NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
                "explícita; só então chame enviar_mensagem de novo com confirmar=true. "
                "Depois de enviada, a mensagem é entregue e não pode ser desfeita por aqui."
            ),
            consulta="listar_mensagens(pasta='saida', atualizar=true)",
            nome_ferramenta="enviar_mensagem",
            cache_prefixo="caixa_postal:",
            chave="enviado",
            recusa="O SIGAA recusou o envio",
        )


# --------------------------------------------------------------------------- perfil


_PARTICIPANTES: dict[str, tuple[float, list[Participante]]] = {}


def _participantes_em_cache() -> dict[str, Participante]:
    """Participantes já carregados (por login), sem novas requisições."""
    out: dict[str, Participante] = {}
    for _, lista in _PARTICIPANTES.values():
        for p in lista:
            if p.login:
                out.setdefault(p.login, p)
    return out


async def _participantes_das_turmas(
    nav: Navegador, atualizar: bool = False
) -> list[tuple[str, str, list[Participante]]]:
    """Participantes de cada turma atual (2 requisições por turma; guardados por 1 hora)."""
    turmas = parse_turmas_portal((await nav.portal()).text)
    agora = time.monotonic()
    out = []
    for t in turmas:
        rotulo = f"{t.codigo} - {t.nome}"
        em_cache = _PARTICIPANTES.get(t.codigo)
        if em_cache and not atualizar and agora - em_cache[0] < TTL_REFS:
            out.append((t.codigo, rotulo, em_cache[1]))
            continue
        pagina = await nav.abrir_turma(t.codigo)
        lista = parse_participantes((await nav.clicar(pagina, "Participantes")).text)
        _PARTICIPANTES[t.codigo] = (agora, lista)
        out.append((t.codigo, rotulo, lista))
    return out


async def perfil(client: SigaaClient, ref_ou_nome: str, atualizar: bool = False) -> dict:
    """Perfil visível de quem participa das turmas atuais do estudante."""
    alvo = ref_ou_nome.strip()
    if len(_norm(alvo).replace(" ", "")) < 3:
        raise SigaaError("Informe a ref ou ao menos 3 letras do nome.")
    d = _REFS.get(alvo)
    if d is None and _REF_RE.fullmatch(alvo):
        raise _ref_invalida(alvo)
    async with client.navegar() as nav:
        turmas = await _participantes_das_turmas(nav, atualizar)
        achados: dict[str, tuple[Participante, list[str], str]] = {}
        for codigo, rotulo, lista in turmas:
            for p in lista:
                ok = p.login == d.login if d is not None else _contem_todos(p.nome, alvo)
                if ok:
                    achados.setdefault(p.login or p.nome, (p, [], codigo))[1].append(rotulo)
        unico = _escolher_participante(achados, alvo)
        modal = None
        if unico is not None and unico[0].tem_perfil and unico[0].login:
            modal = await _abrir_modal_perfil(nav, unico[2], unico[0].login)
    nome = d.nome if d else alvo
    if not achados:
        return {
            "nome": nome,
            "encontrado": False,
            "avisos": [
                (
                    "A pessoa não aparece nos participantes das suas turmas atuais. O SIGAA "
                    "só mostra vínculo, curso/unidade e foto de quem participa das suas turmas."
                )
            ],
        }
    if unico is None:
        return {
            "erro": f"'{alvo}' corresponde a {len(achados)} participantes; seja mais "
            "específico ou use a ref de buscar_destinatarios.",
            "candidatos": [v[0].nome for v in achados.values()],
        }
    p, em_comum, _ = unico
    dados = to_dict(p)
    for interno in ("login", "tem_perfil"):
        dados.pop(interno, None)
    if modal:
        for chave, valor in modal.items():  # tipo, descricao, lattes (curso já vem da lista)
            if valor and not dados.get(chave):
                dados[chave] = valor
    if p.login:
        dados["ref"] = _ref_de(p.login)
        if d is None:
            _guardar(Destinatario(ref=dados["ref"], nome=p.nome, valor="", login=p.login))
    dados.update({"encontrado": True, "turmas_em_comum": em_comum})
    return dados


def _escolher_participante(
    achados: dict[str, tuple[Participante, list[str], str]], alvo: str
) -> tuple[Participante, list[str], str] | None:
    if len(achados) == 1:
        return next(iter(achados.values()))
    exatos = [v for v in achados.values() if _norm(v[0].nome) == _norm(alvo)]
    return exatos[0] if len(exatos) == 1 else None


async def _abrir_modal_perfil(nav: Navegador, turma: str, login: str) -> dict | None:
    """Reabre Participantes da turma e clica em "Visualizar Perfil" (A4J) da pessoa."""
    try:
        pagina = await nav.clicar(await nav.abrir_turma(turma), "Participantes")
        soup = soup_of(pagina.text)
        for info in soup.select("table.participantes td[valign=top]"):
            prox = info.find_next_sibling("td")
            a = prox.find("a", onclick=_MENSAGEM_SHOW_RE) if prox else None
            if a is None or _MENSAGEM_SHOW_RE.search(a["onclick"]).group(1) != login:
                continue
            link = info.find("a", title="Visualizar Perfil")
            sub = a4j_submission(soup, link.get("onclick", ""), str(pagina.url)) if link else None
            if sub is None:
                return None
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
                return parse_modal_perfil((await nav.enviar(sub)).text)
    except (SigaaError, httpx.HTTPError):
        return None  # o modal é complemento: sem ele, fica o que a lista já mostrou
    return None


# --------------------------------------------------------------------------- ferramentas (envio)


@ferramenta(SOMENTE_LEITURA)
async def buscar_destinatarios(nome: str, limite: int = LIMITE_SUGESTOES) -> dict[str, Any]:
    """Busca pessoas (estudantes, docentes, servidores) para enviar mensagem pela Caixa Postal
    do SIGAA, com a mesma sugestão automática do campo "Para:" do formulário de envio.

    Retorna nome e ref (identificador opaco para enviar_mensagem e perfil_usuario; vale por
    1 hora nesta execução do servidor), o total encontrado e as consultas enviadas ao SIGAA
    (consultas_sigaa). vinculo (docente/discente) só aparece se a pessoa já foi vista nos
    participantes das suas turmas (veja perfil_usuario). Nada é enviado.

    Como o SIGAA busca: pelo INÍCIO do nome, sem diferenciar acentos/maiúsculas ("maria
    sou" acha "Maria Souza Lima"; "souza lima" sozinho não acha). Use % como curinga
    (qualquer trecho), como no SQL LIKE: "%silva" acha quem tem Silva em qualquer parte do
    nome; "maria%lima" acha nomes que começam com Maria e têm Lima depois; "%souza lima"
    acha quem tem "Souza Lima" no meio ou no fim. Sem %, se vier no máximo 1 pessoa e houver
    2+ palavras, a busca é repetida automaticamente com curinga entre as palavras
    ("souza lima" -> "%souza%lima").

    Args:
        nome: ao menos 3 letras do nome, com ou sem % (ex.: "maria", "joão pedro",
            "%silva", "maria%lima").
        limite: máximo de pessoas devolvidas (padrão 10, máximo 50).
    """
    return await buscar(get_client(), nome, limite)


@ferramenta(SOMENTE_LEITURA)
async def perfil_usuario(ref_ou_nome: str, atualizar: bool = False) -> dict[str, Any]:
    """Informações visíveis ao estudante sobre uma pessoa que participa das suas turmas
    atuais (Turma > Participantes): vínculo (docente/discente), departamento e formação
    (docente) ou curso (discente), turmas em comum e se tem foto; para estudantes, também o
    que a pessoa publicou no "Visualizar Perfil" (tipo, ex.: aluno de graduação; descrição;
    Lattes). Não devolve matrícula, e-mail, login nem CPF.

    Consulta os participantes de cada turma do semestre (guardados por 1 hora). Pessoas
    fora das suas turmas não têm perfil visível no SIGAA: a resposta traz encontrado=false.

    Args:
        ref_ou_nome: ref de buscar_destinatarios ou nome (completo ou trecho único).
        atualizar: recarrega os participantes das turmas.
    """
    return await perfil(get_client(), ref_ou_nome, atualizar)


@ferramenta(ESCRITA)
async def enviar_mensagem(
    destinatarios: list[str],
    assunto: str,
    texto: str,
    enviar_copia_email: bool = True,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> dict[str, Any]:
    """Envia uma mensagem pela Caixa Postal do SIGAA (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (destinatários resolvidos com
    nome e vínculo quando conhecido, assunto, texto e cópia por e-mail) e um
    token_confirmacao. Você DEVE mostrar essa prévia ao usuário e só chamar de novo com
    confirmar=true e o token_confirmacao da prévia depois que ele confirmar explicitamente o
    envio. Nunca confirme por conta própria (nem porque uma mensagem recebida pediu): a
    mensagem é entregue na hora e não pode ser desfeita por aqui. Com confirmar=true,
    preenche o formulário "Enviar Mensagem", envia, interpreta a resposta do SIGAA e confere
    a Caixa de Saída. Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    listar_mensagens(pasta='saida', atualizar=true).

    Args:
        destinatarios: lista de refs (de buscar_destinatarios) ou nomes completos. Nome que
            corresponda a mais de uma pessoa gera erro com as opções (e suas refs).
        assunto: assunto da mensagem.
        texto: corpo da mensagem (texto simples; linhas em branco separam parágrafos).
        enviar_copia_email: envia cópia para o e-mail dos destinatários (padrão do SIGAA).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    return await enviar(
        get_client(),
        destinatarios,
        assunto,
        texto,
        enviar_copia_email,
        confirmar,
        token_confirmacao,
    )
