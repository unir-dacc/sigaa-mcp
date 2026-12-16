"""Mobilidade acadêmica (Relações Internacionais): editais e inscrições do estudante
(somente consulta).

Origem: menu *Relações Internacionais > Mobilidade > Editais de Mobilidade* do portal do
discente (mapeamento em ``docs/features/mobilidade.md``):

* "Realizar Inscrição" abre a **lista** de editais do ano atual
  (``/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf``, form ``formListaEditais``);
  só a lista é lida e, com filtros, o formulário de busca é enviado. O ícone "Realizar
  Inscrição" de cada edital **nunca** é clicado.
* "Visualizar Inscrição/Processo de Mobilidade" (``inscricao_mobilidade/list.jsf``, form
  ``busca``) exige ao menos um filtro: sem filtros, a consulta é feita por tipo de
  mobilidade (internacional e nacional).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features import _consultas_portal as cp
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import soup_of

SECAO = "Editais de Mobilidade"
LINK_EDITAIS = "Realizar Inscrição"  # abre só a lista de editais
LINK_INSCRICOES = "Visualizar Inscrição/Processo de Mobilidade"

_ANO_RE = re.compile(r"^\d{4}$")


@dataclass
class ConsultaMobilidade:
    """Resultado de uma consulta: linhas com as colunas do SIGAA (sem dados pessoais)."""

    itens: list[dict[str, str]] = field(default_factory=list)
    filtros: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers


def parse_lista(html: str | BeautifulSoup) -> tuple[list[dict[str, str]], list[str]]:
    """Linhas das ``table.listagem`` (editais ou inscrições) e mensagens do SIGAA ("Ops! Não
    foram encontrados resultados para a busca com estes parâmetros.")."""
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = cp.mensagens(soup)
    itens: list[dict[str, str]] = []
    for tabela in soup.select("table.listagem"):
        linhas, vazias = cp.linhas_tabela(tabela)
        itens += linhas
        msgs += [v for v in vazias if v not in msgs]
    if (
        not itens
        and not msgs
        and soup.select_one("table.listagem") is None
        and soup.find("form", id=re.compile(r"^(busca|formListaEditais)$")) is None
    ):
        raise SigaaError("Página de mobilidade não reconhecida (o layout do SIGAA mudou?).")
    return itens, msgs


# --------------------------------------------------------------------------- navegação


async def _abrir(nav: Navegador, texto: str) -> httpx.Response:
    pagina = await cp.abrir_menu(nav, texto, SECAO)
    if cp.eh_portal(pagina.text):
        msgs = cp.mensagens(pagina.text)
        raise SigaaError(
            f"O SIGAA não abriu '{texto}'" + (": " + " | ".join(msgs) if msgs else ".")
        )
    return pagina


def _validar_ano(ano: int | str | None) -> str | None:
    if ano is None or str(ano).strip() == "":
        return None
    a = str(ano).strip()
    if not _ANO_RE.match(a):
        raise SigaaError(f"Ano inválido: '{ano}'. Use 4 dígitos (ex.: 2026).")
    return a


async def buscar_editais(
    client: SigaaClient, ano: int | str | None = None, tipo: str | None = None
) -> ConsultaMobilidade:
    ano_txt = _validar_ano(ano)
    async with client.navegar() as nav:
        pagina = await _abrir(nav, LINK_EDITAIS)
        filtros: dict[str, str] = {}
        if ano_txt or tipo:
            form = cp.form_da_pagina(pagina, "formListaEditais", "busca de editais")
            data = cp.campos_form(form)
            data.pop("formListaEditais:CancelarBusca", None)
            if ano_txt:
                data["formListaEditais:chkAno"] = "on"
                data["formListaEditais:filtroAno"] = ano_txt
                filtros["ano"] = ano_txt
            else:
                data.pop("formListaEditais:chkAno", None)
            if tipo:
                sel = form.find("select", id="formListaEditais:tipoMobilidade")
                if sel is None:
                    raise SigaaError("Filtro 'Tipo de Mobilidade' não encontrado.")
                valor, texto = cp.opcao(sel, tipo, "tipos de mobilidade")
                data["formListaEditais:checkTipo"] = "on"
                data[sel["name"]] = valor
                filtros["tipo"] = texto
            nome, rotulo = cp.botao(form, "Buscar")
            data[nome] = rotulo
            pagina = await nav.enviar(cp.submissao(pagina, form, data), timeout=60)
        itens, msgs = parse_lista(pagina.text)
    # nunca expor o ícone/ação "Realizar Inscrição": as linhas só têm texto das colunas
    return ConsultaMobilidade(itens=itens, filtros=filtros, mensagens=msgs)


async def buscar_inscricoes(
    client: SigaaClient,
    ano: int | str | None = None,
    tipo: str | None = None,
    status: str | None = None,
) -> ConsultaMobilidade:
    ano_txt = _validar_ano(ano)
    async with client.navegar() as nav:
        pagina = await _abrir(nav, LINK_INSCRICOES)
        form = cp.form_da_pagina(pagina, "busca", "busca de inscrições")
        base = cp.campos_form(form)
        base.pop("busca:CancelarBusca", None)
        nome_botao, rotulo = cp.botao(form, "Buscar")
        filtros: dict[str, str] = {}
        if ano_txt:
            base.update({"busca:filtrarAno": "on", "busca:filtroAno": ano_txt})
            filtros["ano"] = ano_txt
        if status:
            sel = form.find("select", id="busca:status")
            if sel is None:
                raise SigaaError("Filtro 'Status da Inscrição' não encontrado.")
            v, t = cp.opcao(sel, status, "status de inscrição")
            base.update({"busca:filtrarStatus": "on", sel["name"]: v})
            filtros["status"] = t
        sel_tipo = form.find("select", id="busca:tipo")
        if tipo:
            if sel_tipo is None:
                raise SigaaError("Filtro 'Tipo de Mobilidade' não encontrado.")
            tipos = [cp.opcao(sel_tipo, tipo, "tipos de mobilidade")]
        elif not filtros and sel_tipo is not None:
            tipos = cp.opcoes(sel_tipo)  # o SIGAA exige um filtro: consulta cada tipo
        else:
            tipos = [None]
        itens: list[dict[str, str]] = []
        msgs: list[str] = []
        for t in tipos:
            data = dict(base)
            if t is not None:
                data.update({"busca:filtrarTipo": "on", sel_tipo["name"]: t[0]})
            data[nome_botao] = rotulo
            resp = await nav.enviar(cp.submissao(pagina, form, data), timeout=60)
            novos, m = parse_lista(resp.text)
            for item in novos:
                if t is not None and len(tipos) > 1:
                    item.setdefault("Tipo de Mobilidade", t[1])
                itens.append(item)
            msgs += [x for x in m if x not in msgs]
            # a resposta tem o mesmo formulário (novo ViewState) para a próxima consulta
            if soup_of(resp.text).find("form", id="busca") is not None:
                pagina = resp
                form = cp.form_da_pagina(pagina, "busca", "busca de inscrições")
                base["javax.faces.ViewState"] = cp.campos_form(form).get(
                    "javax.faces.ViewState", base.get("javax.faces.ViewState", "")
                )
        if tipo and tipos[0] is not None:
            filtros["tipo"] = tipos[0][1]
        elif len(tipos) > 1:
            filtros["tipo"] = "todos (" + "; ".join(t[1] for t in tipos) + ")"
    if itens:  # "não encontrado" de um tipo não vale quando outro tipo trouxe resultados
        msgs = [m for m in msgs if not re.search(r"n[ãa]o foram encontrados", m, re.IGNORECASE)]
    return ConsultaMobilidade(itens=itens, filtros=filtros, mensagens=msgs)


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def editais_mobilidade(
    ano: int | None = None, tipo: str | None = None, atualizar: bool = False
) -> Any:
    """Editais de mobilidade acadêmica (Relações Internacionais > Mobilidade > Editais de
    Mobilidade). Sem filtros: os editais do ano atual, como o SIGAA lista.

    Retorna ``itens`` (cada edital com as colunas do SIGAA), ``filtros`` usados e
    ``mensagens`` (ex.: "Não foram encontrados resultados para a busca com estes
    parâmetros." quando não há edital). Somente consulta: não faz inscrição.

    Args:
        ano: ano dos editais (ex.: 2025). Padrão: ano atual.
        tipo: "internacional" ou "nacional" (tipo de mobilidade).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await buscar_editais(get_client(), ano, tipo))

    return await cached(f"mobilidade:editais:{ano or ''}:{cp.norm(tipo)}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def minha_mobilidade(
    ano: int | None = None,
    tipo: str | None = None,
    status: str | None = None,
    atualizar: bool = False,
) -> Any:
    """Inscrições e processos de mobilidade do estudante (Relações Internacionais >
    Mobilidade > Visualizar Inscrição/Processo de Mobilidade).

    Retorna ``itens`` (cada inscrição com as colunas do SIGAA, ex.: edital, programa,
    status), ``filtros`` usados e ``mensagens`` (lista vazia + "Não foram encontrados
    resultados..." = nenhuma inscrição). Sem filtros, consulta os dois tipos de mobilidade
    (o SIGAA exige ao menos um filtro): até 4 requisições.

    Args:
        ano: ano da inscrição (ex.: 2026).
        tipo: "internacional" ou "nacional".
        status: status da inscrição (ex.: "submetida", "deferida", "selecionado").
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await buscar_inscricoes(get_client(), ano, tipo, status))

    chave = f"mobilidade:inscricoes:{ano or ''}:{cp.norm(tipo)}:{cp.norm(status)}"
    return await cached(chave, f, atualizar)
