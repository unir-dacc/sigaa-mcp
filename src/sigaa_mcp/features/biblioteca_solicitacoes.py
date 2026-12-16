"""Biblioteca > solicitações de serviços: DSI, ficha catalográfica, empréstimo entre
bibliotecas e compra de livros (SIPAC).

Mapeamento em ``docs/features/biblioteca_solicitacoes.md``. Cada serviço tem uma consulta
(``SOMENTE_LEITURA``) e uma escrita (``ESCRITA``, ``app.acao_escrita``: prévia com
``token_confirmacao`` + ``confirmar``). Todo POST que
registra algo passa por ``_escrever`` (único ponto de escrita do módulo; o e2e o bloqueia).
A prévia só abre telas de consulta/formulários e faz buscas (acervo, autocomplete).
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features.biblioteca import (
    CAMPOS_BUSCA,
    TituloAcervo,
    montar_busca_acervo,
    parse_exemplares,
    parse_resultados_acervo,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

# --------------------------------------------------------------------------- constantes

MENU_DSI = "Cadastrar Interesse"
MENU_FICHA = "Ficha Catalográfica"
LINK_NOVA_FICHA = "Solicitar Ficha Catalográfica"
MENU_EEB = "Solicitar Empréstimo entre Bibliotecas"
MENU_COMPRA = "Solicitar Compra de Livros"
MENU_COMPRA_ACOMPANHAR = "Acompanhar Solicitações de Compra de Livros"

#: Fallback dos links do menu "Compras de Livro" (GET que entra no SIPAC).
URL_COMPRA_LISTA = (
    "/sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true&discenteEspecial=false"
    "&url=listaReqBiblioteca.do%3Facao=474"
)
URL_COMPRA_ATENDIDOS = (
    "/sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true"
    "&url=manipulaReqBiblioteca.do%3Facao=480"
)

CACHE = "biblioteca_solic:"

#: Nomes de campos/botões que só existem em POSTs de escrita (o e2e falha se aparecerem).
MARCADORES_ESCRITA = (
    "cmdAtualizarPerfil",
    "cmdLinkAdicionaAutoridade",
    "cmdAdicionaAssuntoAutor",
    "confirmButton",
    "manipulaRequisicaoBiblioteca",
)

AVISO_IRREVERSIVEL = (
    "A solicitação fica registrada no SIGAA/SIPAC e NÃO pode ser desfeita por esta "
    "ferramenta (cancelar/alterar só pelo próprio SIGAA ou pela biblioteca)."
)

AVISO_DSI = (
    "A atualização fica gravada no SIGAA e passa a valer para os informativos enviados por "
    "e-mail pela biblioteca; esta ferramenta NÃO desfaz nem remove itens do perfil (remoção "
    "só pelo próprio SIGAA)."
)

#: Extensões aceitas pelo formulário da ficha catalográfica.
EXTENSOES_FICHA = (".pdf", ".doc", ".docx")
MIN_PALAVRAS, MAX_PALAVRAS = 3, 6
MAX_ORIENTADORES = 5
MAX_PASSOS_SIPAC = 6
MIN_TERMO_DSI = 4  # minChars do autocomplete de Assuntos/Autores
#: O SIPAC (compras de livro) às vezes demora mais que o SIGAA: timeout próprio (segundos).
TIMEOUT_SIPAC = 60.0

SITUACOES_EEB = (
    "todos",
    "ativos",
    "solicitado",
    "cancelado",
    "enviado",
    "recebido",
    "negado",
    "retornando",
    "finalizado",
)


# --------------------------------------------------------------------------- utilitários


_norm = normalizar  # minúsculas, sem acentos e espaços normalizados (comparação tolerante)


def _chave(rotulo: str) -> str:
    """Rótulo de coluna -> chave JSON (``"Situação"`` -> ``"situacao"``)."""
    return re.sub(r"[^a-z0-9]+", "_", _norm(rotulo)).strip("_") or "coluna"


def _rotulo_limpo(texto: str) -> str:
    return clean(texto).rstrip(" :*").strip()


def _soup_ajax(texto: str) -> BeautifulSoup:
    """Resposta A4J é XHTML; o parser HTML lê bem e não depende do XML ser válido."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA/SIPAC (``ul.erros``, "Ops! ..."; avisos globais ignorados)."""
    return extract_messages(html)


_A4J_RE = re.compile(r"A4J\.AJAX\.Submit\(\s*'(?P<form>[^']+)'")
_A4J_PARAM_RE = re.compile(r"'([^']+)'\s*:\s*(?:'([^']*)'|(-?\d+))")


def a4j_parametros(onclick: str) -> tuple[dict[str, str], str]:
    """``parameters`` e ``containerId`` de um ``A4J.AJAX.Submit(...)`` (RichFaces 3.3)."""
    params_m = re.search(r"'parameters'\s*:\s*\{(.*?)\}", onclick or "", re.DOTALL)
    container_m = re.search(r"'containerId'\s*:\s*'([^']+)'", onclick or "")
    params = {k: v or n for k, v, n in _A4J_PARAM_RE.findall(params_m[1])} if params_m else {}
    return params, (container_m.group(1) if container_m else "_viewRoot")


def a4j_submissao(
    base: dict[str, str], url: str, onclick: str, extra: dict[str, str] | None = None
) -> jsf.FormSubmission:
    """POST AJAX de um ``A4J.AJAX.Submit``: campos do formulário + ``parameters`` +
    ``AJAXREQUEST``. (Mesmo padrão de ``caixa_postal.a4j_submission``; candidato ao núcleo.)"""
    params, container = a4j_parametros(onclick)
    dados = dict(base)
    dados.update(params)
    dados.update({"AJAXREQUEST": container, "AJAX:EVENTS_COUNT": "1"})
    dados.update(extra or {})
    return jsf.FormSubmission(url=url, data=dados)


async def _escrever(
    nav: Navegador,
    sub: jsf.FormSubmission,
    files: dict[str, Any] | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    """ÚNICO ponto de POST de escrita do módulo (só chamado com ``confirmar=True``)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return await nav.enviar(sub, files=files, timeout=timeout)


def _parar_sem_gravar(
    executar: Callable[[], Awaitable[dict[str, Any]]],
) -> Callable[[], Awaitable[dict[str, Any]]]:
    """Execução de várias etapas: uma etapa que para por ``SigaaError`` (ex.: campo
    obrigatório não informado num passo do formulário, antes do botão final) vira
    ``{"erro": ...}``, que ``acao_escrita`` devolve com ``<chave>: False``. Falhas de rede ou
    timeout não são tratadas aqui: ``acao_escrita`` as devolve como ``resultado_incerto``."""

    async def envolto() -> dict[str, Any]:
        try:
            return await executar()
        except SigaaError as e:
            return {"erro": str(e)}

    return envolto


async def _consultar(
    nav: Navegador, sub: jsf.FormSubmission, timeout: float | None = None
) -> httpx.Response:
    """POST somente de consulta (filtro, busca no acervo, autocomplete)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return await nav.enviar(sub, timeout=timeout)


def _form_com(soup: BeautifulSoup, padrao: str) -> Tag | None:
    """Formulário cujo ``id`` ou ``action`` casa com ``padrao`` (regex)."""
    rx = re.compile(padrao, re.IGNORECASE)
    for f in soup.find_all("form"):
        if rx.search(f.get("id") or "") or rx.search(f.get("action") or ""):
            return f
    return None


def _url_form(form: Tag, base_url: str) -> str:
    return urljoin(base_url, form.get("action") or base_url)


def _sem_acesso(msgs: list[str], oque: str) -> SigaaError:
    return SigaaError("; ".join(msgs) or f"{oque} não encontrado (o layout do SIGAA mudou?).")


def _opcao(
    opcoes: list[tuple[str, str]], pedido: str, rotulo: str
) -> tuple[tuple[str, str] | None, str | None]:
    """Escolhe a opção (valor, texto) pelo texto: igual, depois contém (única)."""
    alvo = _norm(pedido)
    validas = [o for o in opcoes if o[1] and "selecion" not in _norm(o[1])]
    iguais = [o for o in validas if _norm(o[1]) == alvo]
    cand = iguais or [o for o in validas if alvo and alvo in _norm(o[1])]
    if len(cand) == 1:
        return cand[0], None
    nomes = "; ".join(o[1] for o in (cand or validas))
    motivo = "é ambíguo" if cand else "não é uma opção válida"
    return None, f"{rotulo}: '{pedido}' {motivo}. Opções: {nomes}"


def _opcoes_select(sel: Tag) -> list[tuple[str, str]]:
    return [(o.get("value", clean(o.get_text())), clean(o.get_text())) for o in sel("option")]


# --------------------------------------------------------------------------- tabelas (consultas)


def _cabecalhos(tabela: Tag) -> list[str]:
    thead = tabela.find("thead")
    if thead is not None and (trs := thead.find_all("tr")):
        return [clean(c.get_text(" ")) for c in trs[-1].find_all(["th", "td"], recursive=False)]
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is tabela and tr.find("th", recursive=False):
            return [clean(c.get_text(" ")) for c in tr.find_all(["th", "td"], recursive=False)]
    return []


def linhas_tabela(tabela: Tag) -> tuple[list[dict[str, Any]], list[str]]:
    """Registros de uma ``table.listagem`` (cabeçalhos lidos dinamicamente) e as mensagens
    de linha única ("Não há solicitações cadastradas.").

    Colunas sem rótulo só com ícones viram ``acoes`` (títulos dos ícones). Valores vazios
    viram ``None``.
    """
    cab = _cabecalhos(tabela)
    registros: list[dict[str, Any]] = []
    avisos: list[str] = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is not tabela or tr.find_parent(["thead", "tfoot"]):
            continue
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        if len(tds) == 1:
            if t := clean(tds[0].get_text(" ")):
                avisos.append(t)
            continue
        reg: dict[str, Any] = {}
        acoes: list[str] = []
        for i, td in enumerate(tds):
            rotulo = cab[i] if i < len(cab) else ""
            for a in td.find_all("a"):
                if t := jsf.titulo_link(a):
                    acoes.append(t)
            valor = clean(td.get_text(" ")) or None
            if rotulo:
                reg[_chave(rotulo)] = valor
            elif valor:
                reg[f"coluna_{i + 1}"] = valor
        if not any(v for k, v in reg.items()):
            continue
        if acoes:
            reg["acoes"] = acoes
        registros.append(reg)
    return registros, avisos


def _tabela_por_caption(soup: BeautifulSoup | Tag, padrao: str) -> Tag | None:
    rx = re.compile(padrao, re.IGNORECASE)
    for t in soup.find_all("table"):
        cap = t.find("caption")
        if cap is not None and rx.search(_norm(cap.get_text(" "))):
            return t
    return None


# --------------------------------------------------------------------------- formulário genérico


@dataclass
class Campo:
    """Campo de um formulário ainda não mapeado (EEB e passos do SIPAC)."""

    nome: str
    rotulo: str
    tipo: str  # text, textarea, select, radio, checkbox, file
    obrigatorio: bool = False
    valor: str = ""
    opcoes: list[tuple[str, str]] = field(default_factory=list)


_IGNORAR_TIPOS = {"hidden", "submit", "button", "image", "reset"}


def _rotulo_campo(el: Tag, form: Tag) -> str:
    if el.get("id") and (lab := form.find("label", attrs={"for": el["id"]})):
        return _rotulo_limpo(lab.get_text(" "))
    if (lab := el.find_parent("label")) is not None:
        return _rotulo_limpo(lab.get_text(" "))
    tr = el.find_parent("tr")
    if tr is not None:
        if (th := tr.find("th")) is not None:
            return _rotulo_limpo(th.get_text(" "))
        for td in tr.find_all("td", recursive=False):
            if el in td.descendants:
                break
            if t := _rotulo_limpo(td.get_text(" ")):
                return t
        return _rotulo_limpo(tr.get_text(" "))[:80]
    return (el.get("name") or "").rsplit(":", 1)[-1]


def _eh_obrigatorio(el: Tag) -> bool:
    if el.has_attr("required"):
        return True
    tr = el.find_parent("tr")
    if tr is None:
        return False
    th = tr.find("th")
    alvos = [th] if th is not None else [tr]
    for a in alvos:
        classes = set(a.get("class") or [])
        if classes & {"obrigatorio", "required"} or a.select(".obrigatorio, .required"):
            return True
        if a.select("img[src*=obrigatorio], img[src*=required]") or "*" in a.get_text():
            return True
    return False


def campos_formulario(form: Tag) -> list[Campo]:
    """Campos preenchíveis (sem hidden/botões), com rótulo e obrigatoriedade."""
    campos: list[Campo] = []
    radios: dict[str, Campo] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        nome = el.get("name")
        if not nome or el.has_attr("disabled"):
            continue
        tipo = (el.get("type") or "text").lower() if el.name == "input" else el.name
        if tipo in _IGNORAR_TIPOS:
            continue
        if tipo == "radio":
            rot = _rotulo_campo(el, form)
            c = radios.get(nome)
            if c is None:
                c = radios[nome] = Campo(nome, rot, "radio", True)
                campos.append(c)
            texto = clean(el.find_parent("tr").get_text(" ")) if el.find_parent("tr") else rot
            c.opcoes.append((el.get("value", "on"), texto or rot))
            if el.has_attr("checked"):
                c.valor = el.get("value", "on")
            continue
        c = Campo(nome, _rotulo_campo(el, form), tipo, _eh_obrigatorio(el))
        if tipo == "select":
            c.opcoes = _opcoes_select(el)
            sel = el.find("option", selected=True)
            c.valor = sel.get("value", "") if sel else (c.opcoes[0][0] if c.opcoes else "")
        elif tipo == "textarea":
            c.valor = el.get_text()
        elif tipo == "checkbox":
            c.valor = el.get("value", "on") if el.has_attr("checked") else ""
        else:
            c.valor = el.get("value", "")
        campos.append(c)
    return campos


def _vazio(c: Campo) -> bool:
    if c.tipo == "select":
        texto = next((t for v, t in c.opcoes if v == c.valor), "")
        return not c.valor or "selecion" in _norm(texto)
    return not clean(c.valor)


def preencher(
    form: Tag, regras: list[tuple[str, str | None]]
) -> tuple[dict[str, str], list[str], list[str]]:
    """Preenche um formulário desconhecido pelos rótulos.

    ``regras``: ``(regex do rótulo, valor)``; a primeira regra que casa com o rótulo
    (sem acentos, minúsculo) decide o valor. Devolve ``(dados, faltando, problemas)``:
    ``faltando`` = campos obrigatórios que ficaram vazios (rótulos); ``problemas`` = valores
    que não são opção válida de um select/radio.
    """
    dados = jsf.form_fields(form)
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name") and cb.has_attr("checked"):
            dados[cb["name"]] = cb.get("value") or "on"
    faltando: list[str] = []
    problemas: list[str] = []
    for c in campos_formulario(form):
        rot = _norm(c.rotulo)
        valor = next((v for rx, v in regras if re.search(rx, rot)), None)
        if valor is not None and clean(str(valor)):
            if c.tipo in {"select", "radio"}:
                escolhida, prob = _opcao(c.opcoes, str(valor), c.rotulo)
                if escolhida is None:
                    problemas.append(prob or c.rotulo)
                    continue
                c.valor = escolhida[0]
            elif c.tipo == "checkbox":
                c.valor = c.valor or "on"
            elif c.tipo != "file":
                c.valor = str(valor)
            dados[c.nome] = c.valor
        obrigatorio = c.obrigatorio or (c.tipo == "radio" and not c.valor)
        if obrigatorio and _vazio(c):
            faltando.append(c.rotulo or c.nome)
    return dados, faltando, problemas


def _botoes(form: Tag) -> list[Tag]:
    return [
        b
        for b in form.find_all(["input", "button"])
        if (b.get("type") or "submit").lower() in {"submit", "image"} or b.name == "button"
    ]


def _texto_botao(b: Tag) -> str:
    return _norm(b.get("value") or b.get_text(" ") or b.get("alt") or b.get("title") or "")


_BOTAO_PROIBIDO = re.compile(r"cancel|voltar|remov|exclu|limpar|sair|<<")


def escolher_botao(form: Tag, padrao: str) -> Tag | None:
    """Primeiro botão de envio cujo texto casa com ``padrao`` (nunca cancelar/voltar...)."""
    rx = re.compile(padrao)
    for b in _botoes(form):
        t = _texto_botao(b)
        if t and rx.search(t) and not _BOTAO_PROIBIDO.search(t):
            return b
    return None


def _aplicar_botao(dados: dict[str, str], b: Tag) -> None:
    if b.get("name"):
        dados[b["name"]] = b.get("value", "")
    # SIPAC: botões que trocam a "acao" por JavaScript (document.forms[0].acao.value=401)
    if m := re.search(r"acao\.value\s*=\s*'?(\d+)", b.get("onclick") or ""):
        dados["acao"] = m.group(1)


# --------------------------------------------------------------------------- navegação comum


async def _abrir_menu(nav: Navegador, menu: str) -> httpx.Response:
    portal = await nav.portal()
    if jsf.find_link(soup_of(portal.text), menu) is None:
        msgs = mensagens(portal.text)
        raise SigaaError(
            "; ".join(msgs) or f"Item de menu '{menu}' não encontrado no portal do discente."
        )
    return await nav.clicar(portal, menu)


async def _hrefs_menu(nav: Navegador, links: dict[str, str]) -> dict[str, str]:
    """URLs de links GET do menu (compras de livro, que levam ao SIPAC): texto -> href
    (``links`` dá o fallback de cada um, caso o link não esteja no portal)."""
    soup = soup_of((await nav.portal()).text)
    out = dict(links)
    for a in soup.find_all("a", href=True):
        texto = _norm(a.get_text(" "))
        for nome in links:
            if texto == _norm(nome) and "entrarSistema" in a["href"]:
                out[nome] = a["href"]
    return out


# =========================================================================== 1. DSI


@dataclass
class _FormPerfil:
    """Formulário "Meu Perfil de Interesse" (DSI) já aberto."""

    url: str
    base: dict[str, str]
    campo: dict[str, str]  # assunto/autor -> name do campo de texto
    sugestao: dict[str, str]  # assunto/autor -> id do suggestionbox
    selecao: dict[str, str]  # assunto/autor -> onclick (A4J) do onselect
    adicionar: dict[str, str]  # assunto/autor -> onclick (A4J) do link de adicionar
    tabela: dict[str, str]  # assunto/autor -> sufixo do id da tabela no perfil
    cb_todas: str | None
    cb_bibliotecas: str | None
    bibliotecas: list[tuple[str, str]]  # (valor, nome)
    cb_informativo: str | None
    onclick_informativo: str
    combo_area: str | None
    areas: list[tuple[str, str]]
    botao: tuple[str, str]
    perfil: dict[str, Any]


_TABELAS_DSI = {
    "assunto": "dtTblAutoridadesAssuntoDoUsuario",
    "autor": "dtTblAutoresAutorDoUsuario",
}


def _itens_tabela_dsi(soup: BeautifulSoup | Tag, sufixo: str) -> list[str]:
    tabela = soup.find("table", id=re.compile(re.escape(sufixo) + "$"))
    if tabela is None:
        return []
    itens: list[str] = []
    for tr in tabela.find_all("tr"):
        partes = [
            t
            for td in tr.find_all("td")
            if (t := clean(td.get_text(" "))) and not re.fullmatch(r"\d+\s*[.\-)]?", t)
        ]
        if partes and (texto := " ".join(partes)) not in itens:
            itens.append(texto)
    return itens


def parse_perfil_interesse(html: str) -> dict[str, Any]:
    """Página "Visualizar Meu Perfil de Interesse" (``listaMeuPerfilDeInteresse.jsf``).

    Sem cadastro na biblioteca (portal com "Ops! ..."): ``perfil=None`` + ``mensagens``.
    """
    soup = soup_of(html)
    msgs = mensagens(soup)
    form = _form_com(soup, "MeuPerfilDeInteresse")
    if form is None:
        if msgs:
            return {"perfil": None, "mensagens": msgs}
        raise _sem_acesso(msgs, "Perfil de interesse (DSI)")
    todas = form.find("input", attrs={"name": re.compile(r"checkBoxTodasBibliotecas$")})
    especificas = []
    marcadas = []
    for cb in form.find_all("input", attrs={"name": re.compile(r"checkBibliotecaEspecifica$")}):
        nome = clean(cb.find_parent("label").get_text(" ")) if cb.find_parent("label") else ""
        nome = nome or cb.get("value", "")
        especificas.append(nome)
        if cb.has_attr("checked"):
            marcadas.append(nome)
    info = form.find("input", attrs={"name": re.compile(r"checkReceberInformativoMensal$")})
    combo = form.find("select", attrs={"name": re.compile(r"comboAreaConhec")})
    area = None
    areas: list[str] = []
    if combo is not None:
        areas = [t for _, t in _opcoes_select(combo)]
        sel = combo.find("option", selected=True)
        area = clean(sel.get_text()) if sel else None
    recebe = bool(info is not None and info.has_attr("checked"))
    perfil = {
        "assuntos": _itens_tabela_dsi(form, _TABELAS_DSI["assunto"]),
        "autores": _itens_tabela_dsi(form, _TABELAS_DSI["autor"]),
        "todas_as_bibliotecas": bool(todas is not None and todas.has_attr("checked")),
        "bibliotecas": marcadas,
        "informativo_novas_aquisicoes": recebe,
        "area_conhecimento_informativo": area if recebe else None,
    }
    return {
        "perfil": perfil,
        "bibliotecas_disponiveis": especificas,
        "areas_conhecimento": areas,
        "mensagens": msgs,
    }


def _script_sugestao(soup: BeautifulSoup, campo_id: str) -> str:
    for s in soup.find_all("script"):
        txt = s.string or s.get_text()
        if "Suggestion(" in txt and f"'{campo_id}'" in txt:
            return txt
    return ""


def parse_form_perfil(html: str, base_url: str) -> _FormPerfil:
    soup = soup_of(html)
    form = _form_com(soup, "MeuPerfilDeInteresse")
    dados = parse_perfil_interesse(html)
    if form is None or dados["perfil"] is None:
        raise _sem_acesso(dados["mensagens"], "Formulário do perfil de interesse (DSI)")
    campo: dict[str, str] = {}
    sugestao: dict[str, str] = {}
    selecao: dict[str, str] = {}
    adicionar: dict[str, str] = {}
    for tipo, sufixo, classe in (
        ("assunto", "descricaoAutoridadeAssuntoBuscada", "botaoAdicionarAutoridadeAssunto"),
        ("autor", "descricaoAutoridadeAutorBuscada", "botaoAdicionarAutoridadeAutor"),
    ):
        inp = form.find("input", attrs={"name": re.compile(re.escape(sufixo) + "$")})
        link = form.find("a", class_=classe)
        if inp is None or link is None:
            raise SigaaError(f"Campo de {tipo}s do perfil DSI não encontrado (layout mudou?).")
        campo[tipo] = inp["name"]
        script = _script_sugestao(soup, inp.get("id") or inp["name"])
        m = re.search(r"Suggestion\('[^']*','[^']*','([^']+)'", script)
        sugestao[tipo] = m.group(1) if m else f"{form.get('id')}:suggestion{tipo.title()}"
        sel = re.search(r"'onselect'\s*:\s*function[^{]*\{(.*?)\}\s*\)\s*\}", script, re.DOTALL)
        selecao[tipo] = sel.group(1) if sel else ""
        adicionar[tipo] = link.get("onclick", "")
    todas = form.find("input", attrs={"name": re.compile(r"checkBoxTodasBibliotecas$")})
    especificas = form.find_all("input", attrs={"name": re.compile(r"checkBibliotecaEspecifica$")})
    bibliotecas = [
        (
            cb.get("value", ""),
            clean(cb.find_parent("label").get_text(" ")) if cb.find_parent("label") else "",
        )
        for cb in especificas
    ]
    info = form.find("input", attrs={"name": re.compile(r"checkReceberInformativoMensal$")})
    combo = form.find("select", attrs={"name": re.compile(r"comboAreaConhec")})
    botao = form.find("input", attrs={"type": "submit", "value": re.compile(r"Atualizar Perfil")})
    if botao is None:
        raise SigaaError("Botão 'Atualizar Perfil de Interesse' não encontrado (layout mudou?).")
    base = jsf.form_fields(form)
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name"):
            base.pop(cb["name"], None)  # checkboxes são remontados no envio
    return _FormPerfil(
        url=_url_form(form, base_url),
        base=base,
        campo=campo,
        sugestao=sugestao,
        selecao=selecao,
        adicionar=adicionar,
        tabela=dict(_TABELAS_DSI),
        cb_todas=todas["name"] if todas is not None else None,
        cb_bibliotecas=especificas[0]["name"] if especificas else None,
        bibliotecas=bibliotecas,
        cb_informativo=info["name"] if info is not None else None,
        onclick_informativo=info.get("onclick", "") if info is not None else "",
        combo_area=combo["name"] if combo is not None else None,
        areas=_opcoes_select(combo) if combo is not None else [],
        botao=(botao["name"], botao.get("value", "")),
        perfil=dados["perfil"],
    )


def parse_sugestoes(xml: str) -> list[str]:
    """Sugestões do autocomplete (``tr.richfaces_suggestionEntry``; 1º ``td`` oculto)."""
    soup = _soup_ajax(xml)
    tabela = soup.find("table", id=re.compile(r":suggest$"))
    if tabela is None:
        return []
    out: list[str] = []
    for tr in tabela.select("tr.richfaces_suggestionEntry"):
        tds = tr.find_all("td")
        if not tds:
            continue
        valor = clean(tds[-1].get_text(" ")) or clean(tds[0].get_text(" "))
        if valor:
            out.append(valor)
    return out


def _campos_perfil(fp: _FormPerfil) -> dict[str, Any]:
    """Estado atual dos checkboxes (o AJAX do SIGAA envia o formulário inteiro)."""
    dados = dict(fp.base)
    p = fp.perfil
    if fp.cb_todas and p["todas_as_bibliotecas"]:
        dados[fp.cb_todas] = "on"
    elif fp.cb_bibliotecas:
        nomes = {_norm(n) for n in p["bibliotecas"]}
        marcadas = [valor for valor, nome in fp.bibliotecas if _norm(nome) in nomes]
        if marcadas:
            dados[fp.cb_bibliotecas] = marcadas
    if fp.cb_informativo and p["informativo_novas_aquisicoes"]:
        dados[fp.cb_informativo] = "on"
    return dados


async def _sugerir(nav: Navegador, fp: _FormPerfil, tipo: str, termo: str) -> list[str]:
    """Busca no autocomplete de assuntos/autores (consulta; não altera o perfil)."""
    sug = fp.sugestao[tipo]
    consulta = clean(termo).upper()  # o campo do SIGAA converte para maiúsculas (CAPS)
    dados = _campos_perfil(fp)
    dados.update(
        {
            fp.campo[tipo]: consulta,
            sug: sug,
            "ajaxSingle": sug,
            "inputvalue": consulta,
            "AJAXREQUEST": a4j_parametros(fp.adicionar[tipo])[1],
            "AJAX:EVENTS_COUNT": "1",
        }
    )
    resp = await _consultar(nav, jsf.FormSubmission(url=fp.url, data=dados))
    return parse_sugestoes(resp.text)


def _escolher_sugestao(termo: str, sugestoes: list[str]) -> tuple[str | None, str | None]:
    alvo = _norm(termo)
    iguais = [s for s in sugestoes if _norm(s) == alvo]
    if len(iguais) >= 1:
        return iguais[0], None
    if len(sugestoes) == 1:
        return sugestoes[0], None
    if not sugestoes:
        return None, f"'{termo}' não foi encontrado no catálogo de autoridades da biblioteca."
    opcoes = "; ".join(sugestoes[:15])
    return None, f"'{termo}' corresponde a {len(sugestoes)} entradas; escolha uma exata: {opcoes}"


async def _adicionar_dsi(
    nav: Navegador, fp: _FormPerfil, tipo: str, termo: str, valor: str
) -> None:
    """Seleciona a sugestão e clica no "+" (AJAX); confere que o item entrou na tabela."""
    sugestoes = await _sugerir(nav, fp, tipo, termo)
    if valor not in sugestoes:
        raise SigaaError(f"O SIGAA não sugeriu mais '{valor}'; nada foi atualizado.")
    sug = fp.sugestao[tipo]
    escolha = {fp.campo[tipo]: valor, f"{sug}_selection": str(sugestoes.index(valor))}
    if fp.selecao[tipo]:
        await _escrever(nav, a4j_submissao(_campos_perfil(fp), fp.url, fp.selecao[tipo], escolha))
    resp = await _escrever(
        nav, a4j_submissao(_campos_perfil(fp), fp.url, fp.adicionar[tipo], escolha)
    )
    itens = _itens_tabela_dsi(_soup_ajax(resp.text), fp.tabela[tipo])
    if itens and not any(_norm(valor) in _norm(i) for i in itens):
        raise SigaaError(f"Não foi possível incluir '{valor}' no perfil; nada foi atualizado.")


async def dados_interesses_dsi(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await _abrir_menu(nav, MENU_DSI)
    return parse_perfil_interesse(pagina.text)


@ferramenta(SOMENTE_LEITURA)
async def interesses_dsi(atualizar: bool = False) -> Any:
    """Perfil de interesse da Disseminação Seletiva da Informação (DSI) da biblioteca
    (Biblioteca > Disseminação Seletiva da Informação > Cadastrar Interesse do SIGAA).

    Devolve os assuntos e autores de interesse cadastrados, as bibliotecas escolhidas (ou
    todas), se recebe o Informativo de Novas Aquisições e a área de conhecimento, além das
    bibliotecas e áreas disponíveis. Sem cadastro na biblioteca: perfil=null e a mensagem do
    SIGAA em "mensagens". Só consulta: nada é alterado.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}dsi", lambda: dados_interesses_dsi(get_client()), atualizar)


@ferramenta(ESCRITA)
async def cadastrar_interesse_dsi(
    assuntos: list[str] | None = None,
    autores: list[str] | None = None,
    bibliotecas: list[str] | None = None,
    informativo_novas_aquisicoes: bool | None = None,
    area_conhecimento: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Atualiza o perfil de interesse da DSI da biblioteca (Biblioteca > Disseminação
    Seletiva da Informação > Cadastrar Interesse). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é alterado: devolve uma prévia com o perfil atual, os assuntos e
    autores que serão incluídos (já conferidos no catálogo de autoridades da biblioteca),
    as bibliotecas e o informativo resultantes, e um token_confirmacao. Mostre a prévia ao
    usuário e só chame de novo com os mesmos parâmetros, confirmar=true e o
    token_confirmacao depois de confirmação explícita. Itens já cadastrados são
    mantidos (esta ferramenta não remove itens). Termos que não existirem no catálogo, ou que
    forem ambíguos, aparecem em "problemas" com as opções exatas.

    Args:
        assuntos: assuntos a incluir (ao menos 4 letras; ex.: "Computação gráfica").
        autores: autores a incluir, como no catálogo (ex.: "Machado de, Assis 1839-1908").
        bibliotecas: bibliotecas das quais receber o informativo; ["todas"] para todas.
            Omitido: mantém a escolha atual.
        informativo_novas_aquisicoes: true/false para receber (ou não) o informativo
            mensal de novas aquisições. Omitido: mantém.
        area_conhecimento: área do informativo de novas aquisições (ex.: "Ciências Exatas
            e da Terra"); padrão "Todas".
        confirmar: true somente após confirmação explícita do usuário.
    """
    assuntos = [clean(a) for a in assuntos or [] if clean(a)]
    autores = [clean(a) for a in autores or [] if clean(a)]
    if not (
        assuntos
        or autores
        or bibliotecas
        or informativo_novas_aquisicoes is not None
        or area_conhecimento
    ):
        raise SigaaError(
            "Informe o que incluir/alterar: assuntos, autores, bibliotecas, "
            "informativo_novas_aquisicoes ou area_conhecimento."
        )
    async with get_client().navegar() as nav:
        pagina = await _abrir_menu(nav, MENU_DSI)
        fp = parse_form_perfil(pagina.text, str(pagina.url))
        atual = fp.perfil
        problemas: list[str] = []
        incluir: dict[str, list[tuple[str, str]]] = {"assunto": [], "autor": []}
        for tipo, termos in (("assunto", assuntos), ("autor", autores)):
            ja = {_norm(i) for i in atual[f"{tipo}es" if tipo == "autor" else f"{tipo}s"]}
            for termo in termos:
                if len(_norm(termo).replace(" ", "")) < MIN_TERMO_DSI:
                    problemas.append(f"'{termo}': digite ao menos {MIN_TERMO_DSI} letras.")
                    continue
                valor, prob = _escolher_sugestao(termo, await _sugerir(nav, fp, tipo, termo))
                if valor is None:
                    problemas.append(f"{tipo.title()} {prob}")
                elif _norm(valor) in ja or valor in [v for _, v in incluir[tipo]]:
                    continue  # já está no perfil (ou repetido no pedido)
                else:
                    incluir[tipo].append((termo, valor))

        # bibliotecas
        todas = atual["todas_as_bibliotecas"]
        escolhidas: list[tuple[str, str]] = []
        if bibliotecas:
            if [_norm(b) for b in bibliotecas] in (["todas"], ["*"]):
                todas = True
            else:
                todas = False
                for b in bibliotecas:
                    op, prob = _opcao(fp.bibliotecas, b, "Biblioteca")
                    if op is None:
                        problemas.append(prob or b)
                    elif op not in escolhidas:
                        escolhidas.append(op)
        else:
            marcadas = {_norm(n) for n in atual["bibliotecas"]}
            escolhidas = [o for o in fp.bibliotecas if _norm(o[1]) in marcadas]
        if not todas and not escolhidas:
            problemas.append("Escolha ao menos uma biblioteca (ou 'todas').")

        # informativo
        recebe = atual["informativo_novas_aquisicoes"]
        if informativo_novas_aquisicoes is not None:
            recebe = bool(informativo_novas_aquisicoes)
        area: tuple[str, str] | None = None
        if recebe and fp.areas:
            pedido = area_conhecimento or atual["area_conhecimento_informativo"] or "Todas"
            area, prob = _opcao(fp.areas, pedido, "Área de conhecimento")
            if area is None:
                problemas.append(prob or pedido)
        elif area_conhecimento and not recebe:
            problemas.append("area_conhecimento só vale com informativo_novas_aquisicoes=true.")
        if recebe and not fp.cb_informativo:
            problemas.append("Opção do Informativo de Novas Aquisições não encontrada.")

        resultado = {
            "assuntos": atual["assuntos"] + [v for _, v in incluir["assunto"]],
            "autores": atual["autores"] + [v for _, v in incluir["autor"]],
            "todas_as_bibliotecas": todas,
            "bibliotecas": [] if todas else [n for _, n in escolhidas],
            "informativo_novas_aquisicoes": recebe,
            "area_conhecimento_informativo": area[1] if area else None,
        }
        previa = {
            "operacao": "Atualizar Perfil de Interesse (DSI)",
            "perfil_atual": atual,
            "incluir_assuntos": [{"pedido": t, "no_catalogo": v} for t, v in incluir["assunto"]],
            "incluir_autores": [{"pedido": t, "no_catalogo": v} for t, v in incluir["autor"]],
            "perfil_resultante": resultado,
            "aviso_irreversivel": AVISO_DSI,
        }

        parametros = {
            "assuntos": [v for _, v in incluir["assunto"]],
            "autores": [v for _, v in incluir["autor"]],
            "todas_as_bibliotecas": todas,
            "bibliotecas": [] if todas else [v for v, _ in escolhidas],
            "informativo_novas_aquisicoes": recebe,
            "area_conhecimento": area[0] if area else None,
        }

        @_parar_sem_gravar
        async def executar() -> dict[str, Any]:
            for tipo in ("assunto", "autor"):
                for termo, valor in incluir[tipo]:
                    await _adicionar_dsi(nav, fp, tipo, termo, valor)
            dados = dict(fp.base)
            if recebe != atual["informativo_novas_aquisicoes"] and fp.cb_informativo:
                extra = {fp.cb_informativo: "on"} if recebe else {}
                base_ajax = {k: v for k, v in _campos_perfil(fp).items() if k != fp.cb_informativo}
                await _escrever(
                    nav, a4j_submissao(base_ajax, fp.url, fp.onclick_informativo, extra)
                )
            if todas and fp.cb_todas:
                dados[fp.cb_todas] = "on"
            elif fp.cb_bibliotecas and escolhidas:
                dados[fp.cb_bibliotecas] = [valor for valor, _ in escolhidas]
            if recebe and fp.cb_informativo:
                dados[fp.cb_informativo] = "on"
                if fp.combo_area and area:
                    dados[fp.combo_area] = area[0]
            dados[fp.botao[0]] = fp.botao[1]
            resp = await _escrever(nav, jsf.FormSubmission(url=fp.url, data=dados))
            return resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros=parametros,
            executar=executar,
            aviso="NADA foi alterado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita. " + AVISO_DSI,
            consulta="interesses_dsi(atualizar=true)",
            cache_prefixo=CACHE,
            recusa="O SIGAA recusou a atualização do perfil",
        )


# =========================================================================== 2. ficha catalográfica


def parse_minhas_solicitacoes_ficha(html: str) -> dict[str, Any]:
    """Página "Minhas Solicitações de Normalização e Ficha Catalográfica"
    (``minhasSolicitacoes.jsf``): uma linha por solicitação (colunas lidas do cabeçalho)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    form = _form_com(soup, r"normalizacao_catalogacao/minhasSolicitacoes")
    tabela = _tabela_por_caption(form or soup, r"solicitac.*(normaliza|ficha)")
    if tabela is None:
        if msgs:
            return {"solicitacoes": [], "total": 0, "mensagens": msgs}
        raise _sem_acesso(msgs, "Lista de solicitações de ficha catalográfica")
    registros, avisos = linhas_tabela(tabela)
    return {
        "solicitacoes": registros,
        "total": len(registros),
        "mensagens": msgs + [a for a in avisos if a not in msgs],
    }


async def dados_fichas(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await _abrir_menu(nav, MENU_FICHA)
    return parse_minhas_solicitacoes_ficha(pagina.text)


@ferramenta(SOMENTE_LEITURA)
async def minhas_fichas_catalograficas(atualizar: bool = False) -> Any:
    """Solicitações de ficha catalográfica e de normalização já feitas na biblioteca
    (Biblioteca > Serviços ao Usuário > Serviços Diretos > Ficha Catalográfica).

    Para cada solicitação devolve as colunas mostradas pelo SIGAA (número, tipo, data,
    situação...) e as ações disponíveis na tela (ex.: Visualizar). Quando a biblioteca
    atende, a ficha fica anexada à solicitação no SIGAA. Sem solicitações: lista vazia e a
    mensagem do SIGAA. Só consulta.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}fichas", lambda: dados_fichas(get_client()), atualizar)


@dataclass
class _FormFicha:
    """Formulário "Nova Solicitação de Ficha Catalográfica" (campos achados pelo rótulo)."""

    url: str
    base: dict[str, str]
    campos: dict[str, str]  # chave lógica -> name
    rotulos: dict[str, str]  # chave lógica -> rótulo no SIGAA
    obrigatorios: set[str]
    opcoes: dict[str, list[tuple[str, str]]]
    orientadores: list[str]  # names das linhas existentes
    palavras: list[str]
    add_orientador: str  # onclick A4J do "+"
    add_palavra: str
    botao: tuple[str, str]
    desconhecidos_obrigatorios: list[str]


_ROTULOS_FICHA: list[tuple[str, str]] = [
    (r"^biblioteca", "biblioteca"),
    (r"^tipo de obra", "tipo_obra"),
    (r"^especifique", "tipo_outro"),
    (r"^arquivo", "arquivo"),
    (r"^titulo", "titulo"),
    (r"^autor$", "autor"),
    (r"^ano$", "ano"),
    (r"^local", "local_publicacao"),
    (r"paginas", "paginas"),
    (r"^isbn", "isbn"),
    (r"^orientador", "orientadores"),
    (r"^tipo de trabalho", "tipo_trabalho"),
    (r"^coordena", "coordenacao"),
    (r"^institui", "instituicao"),
    (r"^palavras", "palavras_chave"),
]


def _th_obrigatorio(th: Tag) -> bool:
    classes = set(th.get("class") or [])
    return bool(classes & {"obrigatorio", "required"} or th.select(".obrigatorio, .required"))


def parse_form_ficha(html: str, base_url: str) -> _FormFicha:
    soup = soup_of(html)
    form = _form_com(soup, r"novaSolicitacaoCatalogacao|formSolicitaCatalogacao")
    if form is None:
        raise _sem_acesso(mensagens(soup), "Formulário de solicitação de ficha catalográfica")
    campos: dict[str, str] = {}
    rotulos: dict[str, str] = {}
    obrig: set[str] = set()
    opcoes: dict[str, list[tuple[str, str]]] = {}
    listas: dict[str, list[str]] = {"orientadores": [], "palavras_chave": []}
    adds: dict[str, str] = {}
    desconhecidos: list[str] = []
    for th in form.find_all("th"):
        rotulo = _rotulo_limpo(th.get_text(" "))
        tr = th.find_parent("tr")
        if not rotulo or tr is None:
            continue
        chave = next((k for rx, k in _ROTULOS_FICHA if re.search(rx, _norm(rotulo))), None)
        els = [
            e
            for e in tr.find_all(["input", "select", "textarea"])
            if (e.get("type") or "text").lower() not in _IGNORAR_TIPOS and e.get("name")
        ]
        if chave is None:
            if _th_obrigatorio(th) and els:
                desconhecidos.append(rotulo)
            continue
        rotulos[chave] = rotulo
        if _th_obrigatorio(th):
            obrig.add(chave)
        if chave in listas:
            listas[chave] = [e["name"] for e in els if e.name == "input"]
            mais = jsf.find_link_por_titulo(tr, r"adicionar")
            adds[chave] = mais.get("onclick", "") if mais is not None else ""
            continue
        if not els:
            continue
        campos[chave] = els[0]["name"]
        if els[0].name == "select":
            opcoes[chave] = _opcoes_select(els[0])
    botao = form.find("input", attrs={"type": "submit", "value": re.compile(r"Cadastrar")})
    faltam = [r for r in ("biblioteca", "tipo_obra", "titulo", "arquivo") if r not in campos]
    if botao is None or faltam:
        raise SigaaError(
            "Formulário de ficha catalográfica não reconhecido (layout mudou?): "
            + ", ".join(faltam or ["botão Cadastrar Solicitação"])
        )
    return _FormFicha(
        url=_url_form(form, base_url),
        base=jsf.form_fields(form),
        campos=campos,
        rotulos=rotulos,
        obrigatorios=obrig,
        opcoes=opcoes,
        orientadores=listas["orientadores"],
        palavras=listas["palavras_chave"],
        add_orientador=adds.get("orientadores", ""),
        add_palavra=adds.get("palavras_chave", ""),
        botao=(botao["name"], botao.get("value", "")),
        desconhecidos_obrigatorios=desconhecidos,
    )


def nomes_linhas(xml: str, modelo: str) -> list[str]:
    """Names das linhas de uma tabela dinâmica (``...:dtTblAssuntos:N:campo``) na resposta
    AJAX, a partir do name de uma linha existente (``modelo``)."""
    m = re.match(r"^(.*:)\d+(:.*)$", modelo)
    if m is None:
        return []
    rx = re.compile("^" + re.escape(m.group(1)) + r"\d+" + re.escape(m.group(2)) + "$")
    soup = _soup_ajax(xml)
    return [i["name"] for i in soup.find_all("input", attrs={"name": rx})]


def _paginas(v: str | int | None) -> str | None:
    if v is None or not clean(str(v)):
        return None
    t = clean(str(v))
    return f"{t}f" if t.isdigit() else t


def _vazio_ficha(chave: str, valor: str | None) -> bool:
    if valor is None or not clean(valor):
        return True
    return chave == "paginas" and re.fullmatch(r"0+\s*f?\.?", clean(valor)) is not None


@ferramenta(ESCRITA)
async def solicitar_ficha_catalografica(
    biblioteca: str | None = None,
    tipo_obra: str | None = None,
    titulo: str | None = None,
    ano: str | int | None = None,
    local_publicacao: str | None = None,
    paginas: str | int | None = None,
    orientadores: list[str] | None = None,
    palavras_chave: list[str] | None = None,
    arquivo: str | None = None,
    autor: str | None = None,
    isbn: str | None = None,
    tipo_trabalho: str | None = None,
    coordenacao: str | None = None,
    instituicao: str | None = None,
    tipo_outro: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita à biblioteca a ficha catalográfica de um trabalho (Biblioteca > Serviços ao
    Usuário > Serviços Diretos > Ficha Catalográfica > Solicitar Ficha Catalográfica).
    AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é enviado: devolve uma prévia com cada campo exatamente como
    será preenchido no formulário do SIGAA (campos já preenchidos pelo SIGAA, como autor,
    ano, local e instituição, são mantidos se não forem informados) e a lista de campos
    obrigatórios que faltam, com um token_confirmacao. Mostre a prévia ao usuário e só
    chame de novo com os mesmos parâmetros, confirmar=true e o token_confirmacao depois de
    confirmação explícita. O arquivo passa pelas restrições de upload do servidor (nada de
    arquivos ocultos, de chaves/senhas ou da pasta do sigaa-mcp) e o token fica amarrado ao
    conteúdo dele (SHA-256). A biblioteca atende em até 3 dias úteis
    e a ficha aparece em minhas_fichas_catalograficas.

    Args:
        biblioteca: biblioteca que atenderá (ex.: "Biblioteca Porto Velho").
        tipo_obra: Dissertação, Eventos, Livro, Monografia, Outro, Periódico da UNIR,
            Produto técnico tecnológico ou Tese.
        titulo: título do trabalho.
        ano: ano de publicação (padrão do SIGAA: ano atual).
        local_publicacao: cidade (padrão do SIGAA: a do campus).
        paginas: número da última página numerada (ex.: 85 ou "85f").
        orientadores: orientador(es) com titulação (ex.: ["Prof. Dr. Fulano de Tal"]).
        palavras_chave: de 3 a 6 palavras-chave.
        arquivo: caminho local do trabalho (.pdf, .doc ou .docx); obrigatório.
        autor: "Sobrenome, Nome" (padrão do SIGAA: o próprio estudante).
        isbn: ISBN, se houver.
        tipo_trabalho: ex.: "Monografia (Graduação)".
        coordenacao: ex.: "Coordenação de Ciência da Computação. Campus X".
        instituicao: padrão do SIGAA: a universidade.
        tipo_outro: descrição do tipo quando tipo_obra="Outro".
        confirmar: true somente após confirmação explícita do usuário.
    """
    async with get_client().navegar() as nav:
        lista = await _abrir_menu(nav, MENU_FICHA)
        if jsf.find_link(soup_of(lista.text), LINK_NOVA_FICHA) is None:
            raise _sem_acesso(mensagens(lista.text), f"Link '{LINK_NOVA_FICHA}'")
        pagina = await nav.clicar(lista, LINK_NOVA_FICHA)
        ff = parse_form_ficha(pagina.text, str(pagina.url))
        problemas: list[str] = [
            f"Campo obrigatório que esta ferramenta não sabe preencher: {r}."
            for r in ff.desconhecidos_obrigatorios
        ]
        pedidos: dict[str, str | None] = {
            "biblioteca": biblioteca,
            "tipo_obra": tipo_obra,
            "tipo_outro": tipo_outro,
            "titulo": titulo,
            "autor": autor,
            "ano": None if ano is None else str(ano),
            "local_publicacao": local_publicacao,
            "paginas": _paginas(paginas),
            "isbn": isbn,
            "tipo_trabalho": tipo_trabalho,
            "coordenacao": coordenacao,
            "instituicao": instituicao,
        }
        valores: dict[str, str] = {}
        exibir: dict[str, Any] = {}
        faltando: list[str] = []
        for chave, nome in ff.campos.items():
            if chave == "arquivo":
                continue
            rotulo = ff.rotulos.get(chave, chave)
            pedido = pedidos.get(chave)
            if chave in ff.opcoes:
                if pedido:
                    op, prob = _opcao(ff.opcoes[chave], pedido, rotulo)
                    if op is None:
                        problemas.append(prob or rotulo)
                    else:
                        valores[nome] = op[0]
                        exibir[rotulo] = op[1]
                        continue
                if chave in ff.obrigatorios:
                    faltando.append(rotulo)
                continue
            valor = clean(pedido) if pedido else clean(ff.base.get(nome, ""))
            outro = _norm(exibir.get(ff.rotulos.get("tipo_obra", ""), "")) == "outro"
            exigido = chave in ff.obrigatorios and (chave != "tipo_outro" or outro)
            if chave == "tipo_outro" and not outro:
                valor = ""
            if exigido and _vazio_ficha(chave, valor):
                faltando.append(rotulo)
            valores[nome] = valor
            if valor:
                exibir[rotulo] = valor
        orient = [clean(o) for o in orientadores or [] if clean(o)]
        palavras = [clean(p) for p in palavras_chave or [] if clean(p)]
        if not orient and "orientadores" in ff.obrigatorios:
            faltando.append(ff.rotulos.get("orientadores", "Orientadores"))
        if len(orient) > MAX_ORIENTADORES:
            problemas.append(f"No máximo {MAX_ORIENTADORES} orientadores.")
        if not MIN_PALAVRAS <= len(palavras) <= MAX_PALAVRAS:
            problemas.append(
                f"Informe de {MIN_PALAVRAS} a {MAX_PALAVRAS} palavras-chave "
                f"(recebidas: {len(palavras)})."
            )
        if len(orient) > len(ff.orientadores) and not ff.add_orientador:
            problemas.append("O formulário não permite adicionar mais orientadores.")
        if len(palavras) > len(ff.palavras) and not ff.add_palavra:
            problemas.append("O formulário não permite adicionar mais palavras-chave.")
        exibir[ff.rotulos.get("orientadores", "Orientadores")] = orient
        exibir[ff.rotulos.get("palavras_chave", "Palavras-chave")] = palavras

        upload: ArquivoUpload | None = None
        rot_arq = ff.rotulos.get("arquivo", "Arquivo do Trabalho")
        if not arquivo:
            faltando.append(rot_arq)
        else:
            try:
                upload = preparar_upload(arquivo)
            except SigaaError as e:  # não existe ou recusado por segurança: vira problema
                problemas.append(str(e))
            if upload is not None and upload.caminho.suffix.casefold() not in EXTENSOES_FICHA:
                problemas.append(f"O arquivo deve ser {', '.join(EXTENSOES_FICHA)}.")
                upload = None
            if upload is not None:
                exibir[rot_arq] = {
                    "nome": upload.nome,
                    "tamanho_bytes": upload.tamanho,
                    "sha256": upload.sha256,
                }
        if faltando:
            problemas.insert(0, "Campos obrigatórios não informados: " + ", ".join(faltando) + ".")
        previa = {
            "operacao": "Cadastrar Solicitação de Ficha Catalográfica",
            "campos": exibir,
            "aviso_irreversivel": AVISO_IRREVERSIVEL,
        }

        parametros = {
            "campos": exibir,
            "arquivo": str(upload.caminho) if upload else None,
            "arquivo_sha256": upload.sha256 if upload else None,
        }

        @_parar_sem_gravar
        async def executar() -> dict[str, Any]:
            assert upload is not None
            linhas = {"orientadores": list(ff.orientadores), "palavras": list(ff.palavras)}
            for chave, pedido, onclick in (
                ("orientadores", orient, ff.add_orientador),
                ("palavras", palavras, ff.add_palavra),
            ):
                while len(linhas[chave]) < len(pedido):
                    if not linhas[chave] or not onclick:
                        raise SigaaError(f"Não foi possível adicionar linhas em {chave}.")
                    sub = a4j_submissao({**ff.base, **valores}, ff.url, onclick)
                    resp = await _escrever(nav, sub)
                    novas = nomes_linhas(resp.text, linhas[chave][0])
                    if len(novas) <= len(linhas[chave]):
                        raise SigaaError(f"Não foi possível adicionar linhas em {chave}.")
                    linhas[chave] = novas
            dados = {**ff.base, **valores}
            for nomes, itens in ((linhas["orientadores"], orient), (linhas["palavras"], palavras)):
                for i, nome in enumerate(nomes):
                    dados[nome] = itens[i] if i < len(itens) else ""
            dados[ff.botao[0]] = ff.botao[1]
            files = {ff.campos["arquivo"]: (upload.nome, upload.conteudo, upload.mime)}
            resp = await _escrever(nav, jsf.FormSubmission(url=ff.url, data=dados), files)
            return resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros=parametros,
            executar=executar,
            aviso="NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita. " + AVISO_IRREVERSIVEL,
            consulta="minhas_fichas_catalograficas(atualizar=true)",
            cache_prefixo=CACHE,
            chave="enviado",
            recusa="O SIGAA recusou a solicitação",
        )


# =========================================================================== 3. empréstimo entre bibliotecas


def parse_solicitacoes_eeb(html: str) -> dict[str, Any]:
    """Página "Minhas Solicitações de Empréstimo entre Bibliotecas"
    (``paginaListaMinhasSolicitacoesEmprestimosEntreBibliotecas.jsf``)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    form = _form_com(soup, r"MinhasSolicitacoesEmprestimosEntreBibliotecas")
    tabela = _tabela_por_caption(form or soup, r"emprestimos? entre bibliotecas")
    if form is None or tabela is None:
        if msgs:
            return {"solicitacoes": [], "total": 0, "mensagens": msgs}
        raise _sem_acesso(msgs, "Lista de empréstimos entre bibliotecas")
    registros, avisos = linhas_tabela(tabela)
    return {
        "solicitacoes": registros,
        "total": len(registros),
        "mensagens": msgs + [a for a in avisos if a not in msgs],
    }


def montar_filtro_eeb(html: str, base_url: str, situacao: str) -> jsf.FormSubmission | None:
    """POST "Buscar" com o filtro de status (consulta). ``None`` se o filtro não existir."""
    soup = soup_of(html)
    form = _form_com(soup, r"MinhasSolicitacoesEmprestimosEntreBibliotecas")
    sel = form.find("select") if form is not None else None
    botao = escolher_botao(form, r"^buscar") if form is not None else None
    if form is None or sel is None or botao is None:
        return None
    op, prob = _opcao(_opcoes_select(sel), situacao, "Situação")
    if op is None:
        raise SigaaError(prob or situacao)
    dados = jsf.form_fields(form)
    dados[sel["name"]] = op[0]
    _aplicar_botao(dados, botao)
    return jsf.FormSubmission(url=_url_form(form, base_url), data=dados)


async def dados_eeb(client: Any, situacao: str) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await _abrir_menu(nav, MENU_EEB)
        sub = montar_filtro_eeb(pagina.text, str(pagina.url), situacao)
        if sub is not None:
            pagina = await _consultar(nav, sub)
    return {"situacao": situacao, **parse_solicitacoes_eeb(pagina.text)}


@ferramenta(SOMENTE_LEITURA)
async def emprestimos_entre_bibliotecas(situacao: str = "todos", atualizar: bool = False) -> Any:
    """Solicitações de empréstimo entre bibliotecas já feitas (Biblioteca > Serviços ao
    Usuário > Serviços Diretos > Solicitar Empréstimo entre Bibliotecas).

    Para cada solicitação devolve as colunas do SIGAA (material, bibliotecas, data, status...)
    e as ações disponíveis. Sem solicitações: lista vazia e a mensagem do SIGAA. Só consulta.

    Args:
        situacao: filtro de status: todos (padrão), ativos, solicitado, cancelado, enviado,
            recebido, negado, retornando ou finalizado.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    situacao = _norm(situacao) or "todos"
    if situacao not in SITUACOES_EEB:
        raise SigaaError(f"Situação inválida: use uma de {', '.join(SITUACOES_EEB)}.")
    return await cached(
        f"{CACHE}eeb:{situacao}", lambda: dados_eeb(get_client(), situacao), atualizar
    )


def _link_selecionar(soup: BeautifulSoup, id_titulo: str) -> Tag | None:
    rx = re.compile(rf"'idTitulo'\s*:\s*'{re.escape(id_titulo)}'")
    for a in soup.find_all("a", onclick=rx):
        if re.search(r"selecionar", jsf.titulo_link(a), re.IGNORECASE):
            return a
    return None


def _link_detalhes(soup: BeautifulSoup, id_titulo: str) -> Tag | None:
    rx = re.compile(rf"'idTitulo'\s*:\s*'{re.escape(id_titulo)}'")
    for a in soup.find_all("a", onclick=rx):
        if re.search(r"visualizar", jsf.titulo_link(a), re.IGNORECASE):
            return a
    return None


def _escolher_titulo(
    titulos: list[TituloAcervo], material: str, id_titulo: str | None, total: int = 0
) -> tuple[TituloAcervo | None, str | None]:
    resumo = "; ".join(
        f"id_titulo={t.id_titulo}: {t.titulo} ({t.autor or 's/ autor'}, {t.ano or 's/ ano'})"
        for t in titulos[:10]
    )
    if id_titulo:
        achado = next((t for t in titulos if t.id_titulo == str(id_titulo)), None)
        if achado is None:
            return None, f"id_titulo {id_titulo} não está no resultado da busca. Opções: {resumo}"
        return achado, None
    if not titulos:
        return None, f"Nenhum título encontrado no acervo para '{material}'."
    iguais = [t for t in titulos if _norm(t.titulo).rstrip(" /:;.") == _norm(material)]
    if len(titulos) == 1 or len(iguais) == 1:
        return (titulos[0] if len(titulos) == 1 else iguais[0]), None
    mostrados = min(len(titulos), 10)
    return None, (
        f"A busca por '{material}' encontrou {total or len(titulos)} títulos (primeiros "
        f"{mostrados} abaixo); informe id_titulo de um deles ou refine o termo: {resumo}"
    )


def _regras_eeb(origem: str | None, destino: str | None, obs: str | None) -> list:
    return [
        (r"destino|retirada|receb|entrega|para a biblioteca", destino),
        (r"origem|emprest|acervo|exemplar|de qual", origem),
        (r"^biblioteca", origem or destino),
        (r"observa|justific|motivo|coment|mensagem", obs),
    ]


@ferramenta(ESCRITA)
async def solicitar_emprestimo_entre_bibliotecas(
    material: str,
    campo: str = "titulo",
    id_titulo: str | None = None,
    biblioteca_origem: str | None = None,
    biblioteca_destino: str | None = None,
    observacao: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita o empréstimo de um material de outra biblioteca da UNIR (Biblioteca >
    Serviços ao Usuário > Serviços Diretos > Solicitar Empréstimo entre Bibliotecas).
    AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é solicitado: busca o material no acervo (como o SIGAA faz nesta
    operação) e devolve uma prévia com o título escolhido, os exemplares por biblioteca e o
    que será informado. Se a busca achar vários títulos, devolve as opções com id_titulo em
    "problemas". Mostre a prévia ao usuário e só chame de novo com os mesmos parâmetros,
    confirmar=true e o token_confirmacao da prévia depois de confirmação explícita. Com
    confirmar=true seleciona o título e preenche o formulário do
    SIGAA; se ele pedir algum campo obrigatório que não foi informado, nada é enviado e o
    erro lista os campos.

    Args:
        material: título (ou autor/assunto, conforme "campo") do material.
        campo: onde buscar: "titulo" (padrão), "autor", "assunto", "editora" ou "local".
        id_titulo: id do título escolhido (das opções devolvidas pela prévia).
        biblioteca_origem: biblioteca que tem o material (ex.: "Biblioteca de Cacoal").
        biblioteca_destino: biblioteca onde o material será retirado, se o SIGAA pedir.
        observacao: observação/justificativa, se o SIGAA pedir.
        confirmar: true somente após confirmação explícita do usuário.
    """
    campo = _norm(campo)
    if campo not in CAMPOS_BUSCA:
        raise SigaaError(f"Campo inválido: use um de {', '.join(CAMPOS_BUSCA)}.")
    material = clean(material)
    if len(material) < 2:
        raise SigaaError("Informe o material com pelo menos 2 caracteres.")
    async with get_client().navegar() as nav:
        lista = await _abrir_menu(nav, MENU_EEB)
        if jsf.find_link(soup_of(lista.text), MENU_EEB) is None:
            raise _sem_acesso(mensagens(lista.text), f"Link '{MENU_EEB}'")
        busca = await nav.clicar(lista, MENU_EEB)
        resp = await _consultar(nav, montar_busca_acervo(busca, material, campo, 25))
        res = parse_resultados_acervo(resp.text)
        titulo, prob = _escolher_titulo(res["titulos"], material, id_titulo, res["total"])
        problemas = [prob] if prob else []
        exemplares: list[dict[str, Any]] = []
        soup = soup_of(resp.text)
        if titulo is not None and titulo.id_titulo:
            if _link_selecionar(soup, titulo.id_titulo) is None:
                problemas.append("O SIGAA não oferece 'Selecionar' para este título.")
            if (det := _link_detalhes(soup, titulo.id_titulo)) is not None:
                exemplares = to_dict(parse_exemplares((await nav.clicar_link(resp, det)).text))
        if titulo is not None and biblioteca_origem and exemplares:
            nomes = [e["biblioteca"] for e in exemplares]
            if not any(_norm(biblioteca_origem) in _norm(n) for n in nomes):
                problemas.append(
                    f"Nenhum exemplar na biblioteca '{biblioteca_origem}'. Bibliotecas com "
                    f"exemplares: {', '.join(nomes)}"
                )
        previa = {
            "operacao": "Solicitar Empréstimo entre Bibliotecas",
            "busca": {"campo": campo, "termo": material, "total": res["total"]},
            "titulo": to_dict(titulo) if titulo else None,
            "exemplares_por_biblioteca": exemplares,
            "biblioteca_origem": biblioteca_origem,
            "biblioteca_destino": biblioteca_destino,
            "observacao": observacao,
            "aviso_irreversivel": AVISO_IRREVERSIVEL,
            "nao_validado": "O formulário depois de 'Selecionar' não pôde ser mapeado sem "
            "fazer uma solicitação real; com confirmar=true, campos obrigatórios não "
            "informados impedem o envio.",
        }

        parametros = {
            "id_titulo": titulo.id_titulo if titulo else None,
            "biblioteca_origem": biblioteca_origem,
            "biblioteca_destino": biblioteca_destino,
            "observacao": observacao,
        }

        @_parar_sem_gravar
        async def executar() -> dict[str, Any]:
            assert titulo is not None and titulo.id_titulo
            link = _link_selecionar(soup, titulo.id_titulo)
            acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link is not None else None
            if acao is None:
                raise SigaaError("Link 'Selecionar' do título não encontrado; nada foi enviado.")
            sub = jsf.build_submission(soup, acao, str(resp.url))
            pagina = await _escrever(nav, sub)
            return await _concluir_formulario(
                nav,
                pagina,
                _regras_eeb(biblioteca_origem, biblioteca_destino, observacao),
                r"solicitar|confirmar|cadastrar|enviar|salvar",
            )

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros=parametros,
            executar=executar,
            aviso="NADA foi solicitado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita (se houver várias opções, gere antes uma nova prévia com id_titulo). "
            + AVISO_IRREVERSIVEL,
            consulta="emprestimos_entre_bibliotecas(atualizar=true)",
            cache_prefixo=CACHE,
            chave="enviado",
            recusa="O SIGAA recusou a solicitação",
        )


async def _concluir_formulario(
    nav: Navegador, pagina: httpx.Response, regras: list, botao_final: str
) -> dict[str, Any]:
    """Preenche e envia um formulário ainda não mapeado; recusa se faltar algo obrigatório."""
    res = resultado_operacao(pagina.text)
    if res["confirmado"] is not None:
        return res  # o SIGAA já respondeu (sucesso ou erro) ao selecionar
    soup = soup_of(pagina.text)
    form = next((f for f in soup.find_all("form") if escolher_botao(f, botao_final)), None)
    if form is None:
        raise SigaaError(
            "Formulário de confirmação não reconhecido; nada foi enviado. "
            + "; ".join(mensagens(soup))
        )
    dados, faltando, problemas = preencher(form, regras)
    if faltando or problemas:
        raise SigaaError(
            "O formulário do SIGAA pede campos não informados; nada foi enviado. "
            + (f"Obrigatórios: {', '.join(faltando)}. " if faltando else "")
            + " ".join(problemas)
        )
    botao = escolher_botao(form, botao_final)
    assert botao is not None
    _aplicar_botao(dados, botao)
    resp = await _escrever(
        nav, jsf.FormSubmission(url=_url_form(form, str(pagina.url)), data=dados)
    )
    return resultado_operacao(resp.text)


# =========================================================================== 4. compra de livros (SIPAC)


def parse_requisicoes_compra(html: str) -> dict[str, Any]:
    """SIPAC "Requisição de Materiais Informacionais" (``listaReqBiblioteca.do?acao=474``):
    tabelas "Requisições Cadastradas ou Enviadas" e "Requisições Compartilhadas"."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    proprias = _tabela_por_caption(soup, r"requisicoes cadastradas")
    compartilhadas = _tabela_por_caption(soup, r"requisicoes compartilhadas")
    if proprias is None:
        if msgs:
            return {"requisicoes": [], "compartilhadas": [], "mensagens": msgs}
        raise _sem_acesso(msgs, "Lista de requisições de compra (SIPAC)")
    regs, avisos = linhas_tabela(proprias)
    comp, avisos2 = linhas_tabela(compartilhadas) if compartilhadas is not None else ([], [])
    return {
        "requisicoes": regs,
        "compartilhadas": comp,
        "mensagens": msgs + [a for a in avisos + avisos2 if a not in msgs],
    }


def parse_atendidos(html: str) -> dict[str, Any]:
    """SIPAC "Lista de Materiais Informacionais Atendidos" (``manipulaReqBiblioteca.do``)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    registros: list[dict[str, Any]] = []
    for t in soup.find_all("table", class_="listagem"):
        if t.find_parent("form") is not None and t.find("select") is not None:
            continue  # quadro do filtro
        regs, avisos = linhas_tabela(t)
        registros += regs
        msgs += [a for a in avisos if a not in msgs]
    return {"atendidos": registros, "mensagens": msgs}


def montar_filtro_atendidos(html: str, base_url: str, tipo: str = "livro") -> jsf.FormSubmission:
    soup = soup_of(html)
    form = _form_com(soup, r"manipulaReqBiblioteca")
    sel = (
        form.find("select", attrs={"name": "tipoMaterialInformacional"})
        if form is not None
        else None
    )
    if form is None or sel is None:
        raise _sem_acesso(mensagens(soup), "Filtro de materiais atendidos (SIPAC)")
    op, prob = _opcao(_opcoes_select(sel), tipo, "Tipo de Material Informacional")
    if op is None:
        raise SigaaError(prob or tipo)
    dados = jsf.form_fields(form)
    dados[sel["name"]] = op[0]
    return jsf.FormSubmission(url=_url_form(form, base_url), data=dados)


async def dados_compras(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        urls = await _hrefs_menu(
            nav, {MENU_COMPRA: URL_COMPRA_LISTA, MENU_COMPRA_ACOMPANHAR: URL_COMPRA_ATENDIDOS}
        )
        lista = await nav.get(urls[MENU_COMPRA], timeout=TIMEOUT_SIPAC)
        pagina = await nav.get(urls[MENU_COMPRA_ACOMPANHAR], timeout=TIMEOUT_SIPAC)
        filtro = montar_filtro_atendidos(pagina.text, str(pagina.url))
        atendidos = parse_atendidos((await _consultar(nav, filtro, TIMEOUT_SIPAC)).text)
        lista = parse_requisicoes_compra(lista.text)
    return {
        "requisicoes": lista["requisicoes"],
        "compartilhadas": lista["compartilhadas"],
        "livros_atendidos": atendidos["atendidos"],
        "mensagens": lista["mensagens"] + [m for m in atendidos["mensagens"]],
    }


@ferramenta(SOMENTE_LEITURA)
async def solicitacoes_compra_livros(atualizar: bool = False) -> Any:
    """Requisições de compra de livros feitas pelo estudante (Biblioteca > Compras de Livro;
    as telas ficam no SIPAC, acessado pelo próprio SIGAA).

    Devolve "requisicoes" (cadastradas ou enviadas: número, unidade, fonte orçamentária,
    status, valor), "compartilhadas" e "livros_atendidos" (livros já atendidos pela
    biblioteca, da tela Acompanhar Solicitações). Sem requisições: listas vazias e as
    mensagens do SIPAC. Só consulta.

    Args:
        atualizar: ignora o cache e consulta de novo.
    """
    return await cached(f"{CACHE}compras", lambda: dados_compras(get_client()), atualizar)


def _regras_compra(d: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [
        (r"titulo", d["titulo"]),
        (r"autor", d["autor"]),
        (r"editora", d["editora"]),
        (r"edicao", d["edicao"]),
        (r"^ano|ano de public", d["ano"]),
        (r"isbn", d["isbn"]),
        (r"quantidade|^qtd", str(d["quantidade"])),
        (r"justific|observa|motivo|finalidade", d["justificativa"]),
        (r"biblioteca|destino", d["biblioteca"]),
    ]


async def _assistente_sipac(
    nav: Navegador, pagina: httpx.Response, dados_livro: dict[str, Any]
) -> dict[str, Any]:
    """Percorre o assistente de requisição do SIPAC (passo 1 = nacional/importado).

    Em cada passo preenche os campos pelos rótulos; "Adicionar" o livro uma vez, depois
    "Continuar"/"Enviar". Campo obrigatório não informado = para sem enviar o passo.
    """
    regras = _regras_compra(dados_livro)
    adicionado = False
    for passo in range(1, MAX_PASSOS_SIPAC + 1):
        soup = soup_of(pagina.text)
        res = resultado_operacao(soup)
        if res["confirmado"] is True or (res["confirmado"] is False and passo > 1):
            return res
        form = next((f for f in soup.find_all("form") if _botoes(f)), None)
        if form is None:
            raise SigaaError(
                f"Passo {passo} do SIPAC não reconhecido; a requisição não foi enviada."
            )
        dados, faltando, problemas = preencher(form, regras)
        if "tipoNacionalidade" in dados or form.find("input", attrs={"name": "tipoNacionalidade"}):
            dados["tipoNacionalidade"] = "I" if dados_livro["importado"] else "N"
        if faltando or problemas:
            raise SigaaError(
                f"O SIPAC pede campos não informados (passo {passo}); a requisição não foi "
                "enviada. "
                + (f"Obrigatórios: {', '.join(faltando)}. " if faltando else "")
                + " ".join(problemas)
            )
        botao = None
        if not adicionado:
            botao = escolher_botao(form, r"adicionar|incluir")
            adicionado = botao is not None
        botao = (
            botao
            or escolher_botao(form, r"gravar e enviar|enviar|finalizar|concluir")
            or escolher_botao(form, r"continuar|proximo|avancar")
            or escolher_botao(form, r"confirmar|cadastrar|gravar|salvar")
        )
        if botao is None:
            raise SigaaError(
                f"Passo {passo} do SIPAC sem botão reconhecido; nada mais foi enviado."
            )
        _aplicar_botao(dados, botao)
        url = _url_form(form, str(pagina.url))
        pagina = await _escrever(
            nav, jsf.FormSubmission(url=url, data=dados), timeout=TIMEOUT_SIPAC
        )
    raise SigaaError("O assistente do SIPAC tem mais passos que o esperado; confira no SIGAA.")


def _link_cadastrar_requisicao(html: str, base_url: str) -> str | None:
    for a in soup_of(html).find_all("a", href=True):
        if re.search(r"cadastrar nova requisi", _norm(a.get_text(" "))):
            return urljoin(base_url, a["href"])
    return None


@ferramenta(ESCRITA)
async def solicitar_compra_livro(
    titulo: str,
    autor: str,
    editora: str | None = None,
    edicao: str | None = None,
    ano: str | int | None = None,
    isbn: str | None = None,
    quantidade: int = 1,
    justificativa: str | None = None,
    biblioteca: str | None = None,
    importado: bool = False,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Requisita à biblioteca a compra de um livro (Biblioteca > Compras de Livro > Solicitar
    Compra de Livros; a requisição é feita no SIPAC). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é enviado: confere o acesso à tela de requisições e devolve uma
    prévia com os dados do livro exatamente como serão informados e um token_confirmacao.
    Mostre a prévia ao usuário e só chame de novo com os mesmos parâmetros, confirmar=true
    e o token_confirmacao depois de confirmação explícita. Com
    confirmar=true percorre o assistente do SIPAC preenchendo os campos pelos rótulos; se
    algum passo pedir um campo obrigatório não informado, para sem enviar e lista os campos.

    Args:
        titulo: título do livro.
        autor: autor(es).
        editora: editora.
        edicao: edição (ex.: "3").
        ano: ano de publicação.
        isbn: ISBN.
        quantidade: exemplares desejados (padrão 1).
        justificativa: por que a biblioteca deve comprar (ex.: bibliografia da disciplina X).
        biblioteca: biblioteca/campus de destino, se o SIPAC pedir.
        importado: true para material importado (padrão: nacional).
        confirmar: true somente após confirmação explícita do usuário.
    """
    titulo, autor = clean(titulo), clean(autor)
    problemas: list[str] = []
    if not titulo or not autor:
        problemas.append("Campos obrigatórios não informados: título e autor.")
    if quantidade < 1:
        problemas.append("A quantidade deve ser pelo menos 1.")
    dados_livro = {
        "titulo": titulo,
        "autor": autor,
        "editora": clean(editora) or None,
        "edicao": clean(edicao) or None,
        "ano": None if ano is None else clean(str(ano)),
        "isbn": clean(isbn) or None,
        "quantidade": quantidade,
        "justificativa": clean(justificativa) or None,
        "biblioteca": clean(biblioteca) or None,
        "importado": importado,
    }
    async with get_client().navegar() as nav:
        urls = await _hrefs_menu(nav, {MENU_COMPRA: URL_COMPRA_LISTA})
        lista = await nav.get(urls[MENU_COMPRA], timeout=TIMEOUT_SIPAC)
        res = parse_requisicoes_compra(lista.text)
        link = _link_cadastrar_requisicao(lista.text, str(lista.url))
        if link is None:
            problemas.append(
                "Opção 'Cadastrar Nova Requisição' não disponível no SIPAC. "
                + "; ".join(res["mensagens"])
            )
        previa = {
            "operacao": "Requisição de compra de material informacional (SIPAC)",
            "material": "importado" if importado else "nacional",
            "livro": {k: v for k, v in dados_livro.items() if k != "importado"},
            "requisicoes_existentes": len(res["requisicoes"]),
            "aviso_irreversivel": AVISO_IRREVERSIVEL,
            "nao_validado": "Os passos do assistente do SIPAC depois do primeiro não puderam "
            "ser mapeados sem criar uma requisição real; com confirmar=true, campos "
            "obrigatórios não informados impedem o envio.",
        }

        parametros = dados_livro

        @_parar_sem_gravar
        async def executar() -> dict[str, Any]:
            assert link is not None
            pagina = await nav.get(link, timeout=TIMEOUT_SIPAC)
            return await _assistente_sipac(nav, pagina, dados_livro)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros=parametros,
            executar=executar,
            aviso="NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita. " + AVISO_IRREVERSIVEL,
            consulta="solicitacoes_compra_livros(atualizar=true)",
            cache_prefixo=CACHE,
            chave="enviado",
            recusa="O SIPAC recusou a requisição",
            sem_confirmacao="O SIPAC não exibiu mensagem de sucesso; confira com "
            "solicitacoes_compra_livros(atualizar=true) antes de tentar de novo.",
        )
