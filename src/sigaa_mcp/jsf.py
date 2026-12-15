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
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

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
    """Requisição pronta para ser enviada."""

    url: str
    data: dict[str, str]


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


def form_fields(form: Tag) -> dict[str, str]:
    """Campos que o navegador enviaria por padrão (hidden, text, selects marcados...)."""
    data: dict[str, str] = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        typ = (inp.get("type") or "text").lower()
        if typ in {"submit", "button", "image", "reset", "file"}:
            continue
        if typ in {"checkbox", "radio"} and not inp.has_attr("checked"):
            continue
        data[name] = inp.get("value", "")
    for sel in form.find_all("select"):
        name = sel.get("name")
        if not name:
            continue
        opt = sel.find("option", selected=True) or sel.find("option")
        data[name] = opt.get("value", opt.get_text(strip=True)) if opt else ""
    for ta in form.find_all("textarea"):
        if ta.get("name"):
            data[ta["name"]] = ta.get_text()
    return data


def build_submission(soup: BeautifulSoup, action: JsfAction, base_url: str) -> FormSubmission:
    form = find_form(soup, action.form_id)
    data = form_fields(form)
    data.update(action.params)
    url = urljoin(base_url, form.get("action") or base_url)
    return FormSubmission(url=url, data=data)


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
