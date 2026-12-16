"""Utilitários para navegar em páginas JSF (JavaServer Faces) do SIGAA.

No SIGAA quase todo link é ``<a href="#" onclick="...jsfcljs(document.getElementById('form'),
{'form:j_id_jsp_123_41':'form:j_id_jsp_123_41','frontEndIdTurma':'ABC'},'');...">``.

"Clicar" num link desses significa enviar um POST para o ``action`` do formulário com:
  * todos os campos do formulário (inclusive ``javax.faces.ViewState``);
  * os pares chave/valor passados para ``jsfcljs``.

Os ids ``j_id_jsp_*`` mudam a cada versão do SIGAA, por isso nunca os fixamos no código:
localizamos o link pelo texto e lemos os parâmetros do próprio ``onclick``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .erros import SigaaError
from .parsers import clean, normalizar

# jsfcljs(document.getElementById('form'), {...}, '')  ou  jsfcljs(document.forms['form'], {...}, '')
_JSFCLJS_RE = re.compile(
    r"jsfcljs\(\s*document\.(?:getElementById\(\s*'(?P<id>[^']+)'\s*\)|forms\[\s*'(?P<name>[^']+)'\s*\])"
    r"\s*,\s*\{(?P<params>.*?)\}\s*,\s*'(?P<target>[^']*)'\s*\)",
    re.DOTALL,
)
_PAIR_RE = re.compile(r"'((?:[^'\\]|\\.)*)'\s*:\s*'((?:[^'\\]|\\.)*)'")


class JsfError(RuntimeError):
    """Erro ao interpretar uma página/link JSF."""


@dataclass
class JsfAction:
    """Uma ação JSF extraída de um ``onclick``."""

    form_id: str
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class FormSubmission:
    """Requisição pronta para ser enviada. Valores podem ser listas (chave repetida no POST,
    ex.: vários checkboxes marcados com o mesmo ``name``)."""

    url: str
    data: dict[str, Any]


def parse_jsfcljs(onclick: str) -> JsfAction | None:
    """Extrai formulário e parâmetros de um ``onclick`` com ``jsfcljs``."""
    if not onclick:
        return None
    m = _JSFCLJS_RE.search(onclick)
    if not m:
        return None
    form_id = m.group("id") or m.group("name")
    params = {k: v for k, v in _PAIR_RE.findall(m.group("params"))}
    return JsfAction(form_id=form_id, params=params)


def find_form(soup: BeautifulSoup, form_id: str) -> Tag:
    form = soup.find("form", id=form_id) or soup.find("form", attrs={"name": form_id})
    if form is None:
        raise JsfError(f"Formulário '{form_id}' não encontrado na página")
    return form


def texto_textarea(ta: Tag) -> str:
    """Valor de um ``<textarea>`` como o navegador envia: sem a 1ª quebra de linha logo após
    a tag (o HTML a ignora; o lxml a mantém)."""
    t = ta.get_text()
    if t.startswith("\r\n"):
        return t[2:]
    return t.removeprefix("\n")


def form_fields(form: Tag) -> dict[str, str]:
    """Campos que o navegador enviaria por padrão (hidden, text, selects marcados...).

    Como o navegador: checkbox/radio marcado sem ``value`` vai como ``"on"``; ``textarea``
    sem a 1ª quebra de linha; ``select`` sem opções ou ``multiple`` sem opção marcada não
    vai; ``select`` simples sem opção marcada vai com a 1ª opção."""
    data: dict[str, str] = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        typ = (inp.get("type") or "text").lower()
        if typ in {"submit", "button", "image", "reset", "file"}:
            continue
        if typ in {"checkbox", "radio"}:
            if not inp.has_attr("checked"):
                continue
            data[name] = inp.get("value", "on")
            continue
        data[name] = inp.get("value", "")
    for sel in form.find_all("select"):
        name = sel.get("name")
        if not name:
            continue
        opt = sel.find("option", selected=True)
        if opt is None and not sel.has_attr("multiple"):
            opt = sel.find("option")
        if opt is not None:
            data[name] = opt.get("value", opt.get_text(strip=True))
    for ta in form.find_all("textarea"):
        if ta.get("name"):
            data[ta["name"]] = texto_textarea(ta)
    return data


def botao_por_valor(form: Tag, padrao: str | re.Pattern[str], *, exato: bool = False) -> Tag | None:
    """``input[type=submit]`` (com ``name``) pelo texto (``value``) do botão.

    ``exato=True``: texto igual a ``padrao`` sem acentos/maiúsculas/espaços extras
    (``parsers.normalizar``); senão ``padrao`` é uma regex (string = sem diferenciar
    maiúsculas) buscada com ``search``. Ex.: ``botao_por_valor(form, r"^Cadastrar$")``."""
    if exato:
        alvo = normalizar(padrao if isinstance(padrao, str) else padrao.pattern)
        casa = lambda v: normalizar(v) == alvo
    else:
        rx = re.compile(padrao, re.IGNORECASE) if isinstance(padrao, str) else padrao
        casa = lambda v: rx.search(clean(v)) is not None
    for b in form.find_all("input", attrs={"type": re.compile(r"^submit$", re.IGNORECASE)}):
        if b.get("name") and casa(b.get("value") or ""):
            return b
    return None


def opcoes_select(select: Tag) -> list[tuple[str, str]]:
    """``(valor, texto)`` das opções reais de um ``select``, sem as de "nenhum filtro"
    (valor ``""``, ``"0"`` ou ``"-1"``, ou texto começando com "-", como "-- SELECIONE --")."""
    out = []
    for o in select.find_all("option"):
        v, t = o.get("value") or "", clean(o.get_text(" "))
        if v in {"", "0", "-1"} or t.startswith("-"):
            continue
        out.append((v, t))
    return out


def opcao_por_texto(select: Tag, texto: str, descricao: str) -> tuple[str, str]:
    """Opção ``(valor, texto)`` do ``select`` cujo texto casa com ``texto`` (sem
    acento/maiúsculas): igual > começa com > palavra inteira > contém (o 1º critério com
    alguma opção decide). Ambíguo ou inexistente -> ``SigaaError`` citando as opções
    (``descricao`` no plural, ex.: "cursos")."""
    alvo = normalizar(texto)
    todas = opcoes_select(select)
    for criterio in (
        lambda t: t == alvo,
        lambda t: t.startswith(alvo),
        lambda t: re.search(rf"\b{re.escape(alvo)}\b", t) is not None,
        lambda t: alvo in t,
    ):
        achadas = [o for o in todas if criterio(normalizar(o[1]))]
        if len(achadas) == 1:
            return achadas[0]
        if len(achadas) > 1:
            nomes = "; ".join(o[1] for o in achadas[:10])
            mais = f" (e mais {len(achadas) - 10})" if len(achadas) > 10 else ""
            raise SigaaError(f"'{texto}' corresponde a vários {descricao}: {nomes}{mais}.")
    disponiveis = "; ".join(o[1] for o in todas[:15]) or "nenhuma"
    raise SigaaError(f"{descricao.capitalize()} '{texto}' não encontrado. Opções: {disponiveis}.")


def build_submission(soup: BeautifulSoup, action: JsfAction, base_url: str) -> FormSubmission:
    form = find_form(soup, action.form_id)
    data = form_fields(form)
    data.update(action.params)
    url = urljoin(base_url, form.get("action") or base_url)
    return FormSubmission(url=url, data=data)


# --------------------------------------------------------------------------- A4J (RichFaces 3.3)

_A4J_RE = re.compile(r"A4J\.AJAX\.Submit\(\s*'(?P<form>[^']+)'")
_A4J_PARAMS_RE = re.compile(r"'parameters'\s*:\s*\{(.*?)\}", re.DOTALL)
_A4J_PARAM_RE = re.compile(r"'([^']+)'\s*:\s*(?:'([^']*)'|(-?\d+))")
_A4J_CONTAINER_RE = re.compile(r"'containerId'\s*:\s*'([^']+)'")


def a4j_form(js: str | None) -> str | None:
    """Id do formulário de um ``A4J.AJAX.Submit('form', event, {...})``; ``None`` se o
    JavaScript não for uma submissão A4J."""
    m = _A4J_RE.search(js or "")
    return m.group("form") if m else None


def a4j_parametros(js: str | None) -> tuple[dict[str, str], str]:
    """``parameters`` (valores entre aspas ou numéricos) e ``containerId`` (padrão
    ``_viewRoot``, que vira o ``AJAXREQUEST``) de um ``A4J.AJAX.Submit(...)``."""
    params_m = _A4J_PARAMS_RE.search(js or "")
    container_m = _A4J_CONTAINER_RE.search(js or "")
    params = {k: v or n for k, v, n in _A4J_PARAM_RE.findall(params_m[1])} if params_m else {}
    return params, (container_m.group(1) if container_m else "_viewRoot")


def a4j_submission(
    raiz: BeautifulSoup | Tag,
    js: str | None,
    base_url: str,
    *,
    dados: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
    contar_eventos: bool = True,
) -> FormSubmission | None:
    """POST AJAX de um ``A4J.AJAX.Submit('form', event, {...})`` (``onclick``/``onchange``
    de botões, ``a4j:support`` e autocompletes do RichFaces 3.3), como o navegador monta:
    campos do formulário (``form_fields``) + ``dados`` + ``parameters`` do JavaScript +
    ``AJAXREQUEST`` (= ``containerId`` ou ``_viewRoot``) + ``AJAX:EVENTS_COUNT=1`` (se
    ``contar_eventos``) + ``extra``.

    ``raiz`` é a página (o formulário é achado pelo id no JavaScript) ou o próprio ``<form>``.
    Devolve ``None`` se ``js`` não for uma submissão A4J."""
    form_id = a4j_form(js)
    if form_id is None:
        return None
    form = raiz if raiz.name == "form" else find_form(raiz, form_id)
    params, container = a4j_parametros(js)
    data: dict[str, Any] = form_fields(form)
    data.update(dados or {})
    data.update(params)
    data["AJAXREQUEST"] = container
    if contar_eventos:
        data["AJAX:EVENTS_COUNT"] = "1"
    data.update(extra or {})
    return FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=data)


def viewstate(raiz: BeautifulSoup | Tag) -> str | None:
    """``javax.faces.ViewState`` da página ou de uma resposta A4J: prefere o
    ``span#ajax-view-state`` (o ViewState novo que o RichFaces devolve) e, sem ele, o
    primeiro ``input[name=javax.faces.ViewState]``."""
    inp = raiz.select_one("#ajax-view-state input") or raiz.find(
        "input", attrs={"name": "javax.faces.ViewState"}
    )
    return inp.get("value") if inp is not None else None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def find_link(soup: BeautifulSoup | Tag, text: str, *, exact: bool = True) -> Tag | None:
    """Acha um ``<a>`` com ``onclick`` JSF pelo texto visível."""
    alvo = _norm(text)
    for a in soup.find_all("a"):
        if "jsfcljs" not in (a.get("onclick") or ""):
            continue
        t = _norm(a.get_text(" "))
        if (t == alvo) if exact else (alvo in t):
            return a
    return None


#: Ações de escrita que as consultas nunca acionam (inscrição, cadastro, envio, assinatura,
#: aceite, solicitação, trancamento...). Defesa extra das features só de leitura: recuse o
#: link antes de clicar (``eh_acao_proibida``). Sem ``\\b``: pega também "Reenviar".
_VERBOS_PROIBIDOS = (
    r"inscrever|inscri[çc][ãa]o|aderir|aceitar|recusar|assinar|solicitar|realizar|efetuar|"
    r"cadastrar|alterar|editar|enviar|submeter|remover|excluir|apagar|cancelar|renovar|"
    r"trancar|rescindir|desativar|inativar"
)
ACOES_PROIBIDAS = re.compile(_VERBOS_PROIBIDOS, re.IGNORECASE)


def acoes_proibidas(*extras: str) -> re.Pattern[str]:
    """``ACOES_PROIBIDAS`` com termos extras da feature (regex), ex.:
    ``acoes_proibidas(r"frequ[êe]ncia", r"banc[áa]ri")``."""
    return re.compile("|".join((_VERBOS_PROIBIDOS, *extras)), re.IGNORECASE)


def eh_acao_proibida(texto: str | None, proibidas: re.Pattern[str] = ACOES_PROIBIDAS) -> bool:
    """O rótulo (texto do link/botão, ``title`` do ícone) é de uma ação de escrita?"""
    return bool(texto) and proibidas.search(texto) is not None


def _rotulo_secao(li: Tag) -> str:
    """Rótulo de um item de menu ``li``: o 1º ``span``/``a`` filho direto."""
    rotulo = li.find(["span", "a"], recursive=False)
    return normalizar(rotulo.get_text(" ")) if rotulo is not None else ""


def link_na_secao(
    raiz: str | BeautifulSoup | Tag,
    secao: str | tuple[str, ...],
    texto: str,
    *,
    exact: bool = True,
    somente_jsf: bool = False,
) -> Tag | None:
    """Link ``texto`` do menu do portal dentro da seção ``secao``: o ``li`` cujo rótulo (1º
    ``span``/``a`` filho direto) é ``secao``. ``secao`` pode ser um caminho de seções
    aninhadas, ex.: ``("Monitoria", "Meus Certificados")``.

    Desambigua textos repetidos em seções diferentes ("Consultar Projetos" de Pesquisa e de
    Monitoria). Textos comparados sem acentos/maiúsculas (``parsers.normalizar``);
    ``exact=False`` aceita o texto no início (de preferência) ou no meio do link (ex.:
    "Certificados e Declara" para a grafia "Declaracões"), mas um link de texto igual vence.
    Aceita links ``jsfcljs`` e links GET (``href`` real); ``somente_jsf=True`` só ``jsfcljs``.
    """
    soup = BeautifulSoup(raiz, "lxml") if isinstance(raiz, str) else raiz
    secoes = [secao] if isinstance(secao, str) else list(secao)
    alvo = normalizar(texto)

    raizes: list[Tag] = [soup]
    for s in secoes:
        rotulo = normalizar(s)
        raizes = [li for r in raizes for li in r.find_all("li") if _rotulo_secao(li) == rotulo]

    candidatos: list[tuple[int, Tag]] = []
    for r in raizes:
        for a in r.find_all("a"):
            eh_jsf = "jsfcljs" in (a.get("onclick") or "")
            if not eh_jsf and (somente_jsf or (a.get("href") or "") in {"", "#"}):
                continue
            t = normalizar(a.get_text(" "))
            if t == alvo:
                return a
            if not exact and alvo and alvo in t:
                candidatos.append((0 if t.startswith(alvo) else 1, a))
    return min(candidatos, key=lambda c: c[0])[1] if candidatos else None


def titulo_link(a: Tag) -> str:
    """Rótulo de um link-ícone: ``title`` do ``<a>`` ou ``title``/``alt`` da ``<img>`` interna."""
    if t := (a.get("title") or "").strip():
        return t
    img = a.find("img")
    if img is not None:
        return (img.get("title") or img.get("alt") or "").strip()
    return ""


def find_link_por_titulo(
    raiz: BeautifulSoup | Tag, padrao: str | re.Pattern[str], *, somente_jsf: bool = False
) -> Tag | None:
    """Acha um ``<a>`` de ícone (sem texto) pelo ``title``/``alt`` (veja ``titulo_link``).

    ``padrao`` é uma regex (string = sem diferenciar maiúsculas), buscada com ``search``;
    use ``^...$`` para exigir o rótulo inteiro. Ex.: ``find_link_por_titulo(tr, "^Visualizar")``.
    """
    rx = re.compile(padrao, re.IGNORECASE) if isinstance(padrao, str) else padrao
    for a in raiz.find_all("a"):
        if somente_jsf and "jsfcljs" not in (a.get("onclick") or ""):
            continue
        if rx.search(titulo_link(a)):
            return a
    return None


def linhas_internas(tabela: Tag) -> list[Tag]:
    """``<tr>`` da tabela que não contêm outro ``<tr>`` (as linhas "de verdade").

    Algumas páginas (ex.: Tarefas) aninham tabelas; ``tr.find(...)`` numa linha externa
    acharia links de outras linhas. Use isto antes de procurar links por linha.
    """
    return [tr for tr in tabela.find_all("tr") if tr.find("tr") is None]


def submission_for_link(
    soup: BeautifulSoup, link_text: str, base_url: str, *, exact: bool = True
) -> FormSubmission:
    a = find_link(soup, link_text, exact=exact)
    if a is None:
        raise JsfError(f"Link '{link_text}' não encontrado na página")
    action = parse_jsfcljs(a.get("onclick", ""))
    if action is None:
        raise JsfError(f"Link '{link_text}' não usa jsfcljs; formato não suportado")
    return build_submission(soup, action, base_url)
