"""Utilitários das escritas de Ensino (``solicitar_turmas`` e ``trancamento``).

Não registra ferramentas (módulos que começam com ``_`` não são carregados por
``features.carregar()``). Candidatos ao núcleo (``jsf``/``parsers``): submissão por botão
(inclusive ``input type=image``), formulário do botão quando o HTML aninha ``<form>`` em
``<tbody>``, campos visíveis/desconhecidos de um formulário e a caixa "Confirme Seus Dados"
(senha do servidor; data de nascimento/CPF do usuário), que reaproveita ``foto_perfil``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import foto_perfil
from sigaa_mcp.features import solicitacoes_academicas as sa
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, normalizar

#: Código de componente curricular (ex.: DIN00059, PPGREN005).
CODIGO_RE = re.compile(r"\b([A-Z]{2,}[A-Z0-9]*\d{2,})\b")
#: Tipos de campo que o navegador não mostra/edita.
_INVISIVEIS = {"hidden", "submit", "image", "button", "reset"}
#: Cargas do formulário de confirmação (o SIGAA alterna o dado pedido além da senha).
TENTATIVAS = foto_perfil.TENTATIVAS


def codigo_componente(texto: str | None) -> str | None:
    """Primeiro código de componente do texto ("DIN00059 - NOME - 60h" -> "DIN00059")."""
    m = CODIGO_RE.search(texto or "")
    return m.group(1) if m else None


def parece_codigo(texto: str | None) -> str | None:
    """O texto é um código de componente? Devolve o código em maiúsculas (ou ``None``)."""
    t = (texto or "").strip().upper()
    return t if re.fullmatch(r"[A-Z]{2,}[A-Z0-9]*\d{2,}", t) else None


def nada_enviado(motivo: str, mensagens: list[str] | None = None) -> dict[str, Any]:
    """Retorno de ``executar`` quando o fluxo parou ANTES do POST de escrita (nada gravado)."""
    return {"erro": f"NADA foi enviado ao SIGAA: {motivo}", "mensagens": list(mensagens or [])}


# --------------------------------------------------------------------------- formulários


def form_do_botao(soup: BeautifulSoup, botao: Tag) -> Tag | None:
    """``<form>`` de um botão. Se o HTML aninha o ``<form>`` em ``<tbody>`` (o parser o
    fecha antes das linhas), procura pelo prefixo do ``name`` do botão (``form:botao``)."""
    form = botao.find_parent("form")
    if form is not None:
        return form
    prefixo = (botao.get("name") or "").split(":")[0]
    return soup.find("form", id=prefixo) if prefixo else None


def submissao_botao(
    soup: BeautifulSoup,
    botao: Tag,
    base_url: str,
    extra: dict[str, Any] | None = None,
    form: Tag | None = None,
) -> jsf.FormSubmission:
    """POST de um clique em ``botao`` (``submit`` ou ``image``), como o navegador: campos do
    formulário + o botão (``name=value``; imagem: ``name.x``/``name.y``) + ``extra``."""
    form = form if form is not None else form_do_botao(soup, botao)
    if form is None:
        raise SigaaError("Formulário do botão não encontrado na página (o SIGAA mudou?).")
    data: dict[str, Any] = jsf.form_fields(form)
    nome = form.get("id") or form.get("name")
    if nome and nome not in data:  # marcador do h:form (fora do <form> se o HTML for inválido)
        data[nome] = nome
    if "javax.faces.ViewState" not in data and (vs := jsf.viewstate(soup)):
        data["javax.faces.ViewState"] = vs
    nome_botao = botao.get("name") or ""
    if (botao.get("type") or "").lower() == "image":
        data[f"{nome_botao}.x"] = "1"
        data[f"{nome_botao}.y"] = "1"
    else:
        data[nome_botao] = botao.get("value", "")
    data.update(extra or {})
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=data)


def botao_submit(raiz: BeautifulSoup | Tag, padrao: str) -> Tag | None:
    """``input`` submit/image com ``name`` cujo ``value``/``title``/``alt`` casa com a regex
    ``padrao`` (sem diferenciar maiúsculas)."""
    rx = re.compile(padrao, re.IGNORECASE)
    for b in raiz.find_all("input", attrs={"type": re.compile(r"^(submit|image)$", re.IGNORECASE)}):
        rotulo = " ".join(filter(None, (b.get("value"), b.get("title"), b.get("alt"))))
        if b.get("name") and rx.search(clean(rotulo)):
            return b
    return None


def rotulo_campo(soup: BeautifulSoup, campo: Tag) -> str:
    """Rótulo de um campo: ``<label for=id>``, o ``th`` da linha ou o ``name``."""
    if (cid := campo.get("id")) and (lab := soup.find("label", attrs={"for": cid})):
        return clean(lab.get_text(" "))
    tr = campo.find_parent("tr")
    if tr is not None and (th := tr.find("th")):
        return clean(th.get_text(" ")).rstrip(":").strip()
    return campo.get("name") or "?"


def campos_visiveis(form: Tag) -> list[Tag]:
    """Campos que o usuário preencheria (fora a caixa "Confirme Seus Dados")."""
    out = []
    for c in form.find_all(["input", "select", "textarea"]):
        if not c.get("name") or c.find_parent("table", class_="confirmacao") is not None:
            continue
        if c.name == "input" and (c.get("type") or "text").lower() in _INVISIVEIS:
            continue
        out.append(c)
    return out


# --------------------------------------------------------------------------- confirmação


@dataclass
class Confirmacao:
    """Caixa "Confirme Seus Dados"/"Confirme Sua Senha" (``confirma_senha.jsp``)."""

    confirmacao: list[foto_perfil.CampoConfirmacao] = field(default_factory=list)

    @property
    def rotulos(self) -> list[str]:
        return [c.rotulo for c in self.confirmacao]


def confirmacao_do_form(form: Tag) -> Confirmacao:
    return Confirmacao(foto_perfil._campos_confirmacao(form))


def dados_confirmacao(data_nascimento: str | None, cpf: str | None) -> dict[str, str | None]:
    return {"data_nascimento": data_nascimento, "cpf": cpf}


def parametros_confirmacao(data_nascimento: str | None, cpf: str | None) -> dict[str, Any]:
    """Data de nascimento/CPF normalizados para o HMAC do token (nunca devolvidos)."""
    return {
        "data_nascimento": foto_perfil.normalizar_data(data_nascimento) or data_nascimento,
        "cpf": foto_perfil.normalizar_cpf(cpf) or cpf,
    }


def problemas_dados(data_nascimento: str | None, cpf: str | None) -> list[str]:
    """Valida localmente data de nascimento/CPF informados (antes de acessar o SIGAA)."""
    probs = []
    if data_nascimento and foto_perfil.normalizar_data(data_nascimento) is None:
        probs.append("data_nascimento inválida; use dd/mm/aaaa.")
    if cpf and foto_perfil.normalizar_cpf(cpf) is None:
        probs.append("cpf inválido; confira os dígitos.")
    return probs


def preencher_confirmacao(
    conf: Confirmacao, dados: dict[str, str | None], senha: str
) -> tuple[dict[str, str], list[str]]:
    """({name: valor}, problemas) para a caixa de confirmação (``foto_perfil``)."""
    return foto_perfil.valores_confirmacao(conf, dados, senha)  # type: ignore[arg-type]


def satisfaz(conf: Confirmacao, dados: dict[str, str | None]) -> bool:
    return foto_perfil.satisfaz(conf, dados)  # type: ignore[arg-type]


def senha_servidor(nav: Navegador) -> str:
    """Senha do login (``SIGAA_SENHA``), pedida pelo SIGAA para confirmar; nunca exibida."""
    return foto_perfil._senha_configurada(nav)


def nota_confirmacao() -> str:
    return (
        "Na confirmação o SIGAA pede a senha (a do login, já configurada no servidor; nunca "
        "exibida) e, às vezes, data de nascimento ou CPF: informe data_nascimento/cpf se "
        "quiser; sem eles o servidor recarrega a tela (até 3 vezes) buscando a variante só "
        "com senha."
    )


# --------------------------------------------------------------------------- conferência


async def conferir_andamento(nav: Navegador, chave: str) -> dict[str, Any] | None:
    """Lista de solicitações do tipo ``chave`` de ``solicitacoes_academicas`` (consulta, no
    mesmo navegador). Falha vira ``None``: a escrita já aconteceu e não pode virar erro."""
    try:
        tipo = sa.POR_CHAVE[chave]
        portal = await nav.portal()
        link = sa.link_na_secao(portal.text, tipo.secao, tipo.link)
        if link is None:
            return None
        resp = await nav.clicar_link(portal, link)
        sols, msgs = sa.parse_solicitacoes(resp.text)
    except (SigaaError, httpx.HTTPError):
        return None
    return {"tipo": chave, "solicitacoes": to_dict(sols), "mensagens": msgs}


def eh_mesmo(a: str | None, b: str | None) -> bool:
    return normalizar(a) == normalizar(b)
