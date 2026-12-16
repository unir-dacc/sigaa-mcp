"""Utilitários compartilhados pelas features do menu *Outros* do portal do discente
(``atendimento_coordenacao``, ``ouvidoria``, ``comunidades`` e ``dossie``).

Módulo privado (começa com ``_``: não é carregado como feature). Tudo aqui é puro (sem I/O):
mensagens do portal beta, leitura de ``table.listagem`` com cabeçalho dinâmico, pares
rótulo/valor de páginas de detalhe, escolha de um item por nome e filtros de privacidade.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf, parsers
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import (
    COLUNAS_PESSOAIS,
    cabecalho_tabela,
    clean,
    clean_multiline,
    extract_messages,
    ler_tabela,
    linhas_proprias,
    normalizar,
)
from sigaa_mcp.parsers import anonimizar as parsers_anonimizar

#: Rótulos de campos com dados pessoais (do estudante ou de terceiros): nunca devolvidos
#: (``parsers.COLUNAS_PESSOAIS``).
ROTULO_PESSOAL = COLUNAS_PESSOAIS


#: Minúsculas, sem acentos e com espaços simples (``parsers.normalizar``).
norm = normalizar


#: Remove matrícula, CPF, telefones e e-mails não institucionais (``parsers.anonimizar``).
anonimizar = parsers_anonimizar


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens da página (``parsers.extract_messages``, que já lê o "Ops!" do portal beta e
    ignora avisos globais), sem a matrícula do estudante (que o SIGAA põe em algumas)."""
    out: list[str] = []
    for m in extract_messages(html):
        t = anonimizar(m)
        if t and t.casefold() not in {"ops!", "ops"} and t not in out:
            out.append(t)
    return out


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal beta (o SIGAA volta a ele quando não há dados)?"""
    return parsers.eh_portal(html)


#: Rótulos das colunas, ``colspan`` expandido (``parsers.cabecalho_tabela``).
cabecalho = cabecalho_tabela


@dataclass
class Linha:
    """Uma linha de dados de ``table.listagem``: ``campos`` (rótulo -> texto, só colunas
    com rótulo e valor, sem colunas pessoais), ``grupo`` (linha de agrupamento anterior,
    ex.: "Dossiê Eletrônico") e o ``tr`` original (para achar os ícones de ação)."""

    campos: dict[str, str]
    tr: Tag
    grupo: str | None = None


def linhas_listagem(
    soup: BeautifulSoup | Tag, filtrar: re.Pattern[str] = ROTULO_PESSOAL
) -> tuple[list[Linha], list[str]]:
    """Linhas de todas as ``table.listagem`` (exceto tabelas aninhadas) e as mensagens de
    linhas vazias (``tr.vazio`` ou célula única com ``colspan``, como "Nenhum item..."):
    ``parsers.ler_tabela`` com agrupamentos e textos anonimizados."""
    linhas: list[Linha] = []
    msgs: list[str] = []
    for tabela in soup.select("table.listagem"):
        if tabela.find_parent("table", class_="listagem") is not None:
            continue
        lidas, vazias = ler_tabela(tabela, excluir=filtrar, grupos=True, anonimizar_textos=True)
        linhas += [Linha(campos=li.campos, tr=li.tr, grupo=li.grupo) for li in lidas]
        msgs += [m for m in vazias if m not in msgs]
    return linhas, msgs


def _eh_agrupamento(celula: Tag) -> bool:
    return (
        "subFormulario" in (celula.get("class") or [])
        or "bold" in (celula.get("style") or "")
        or celula.find(["b", "strong"]) is not None
    )


def _texto_grupo(celula: Tag) -> str | None:
    """Texto da linha de agrupamento sem a contagem final ("Minhas Manifestações(2)")."""
    return re.sub(r"\s*\(\d+\)\s*$", "", clean(celula.get_text(" "))) or None


def _grupo_da_externa(tabela: Tag) -> str | None:
    """Agrupamento (``td.subFormulario``) da tabela externa que precede a linha onde
    ``tabela`` está aninhada."""
    pai = tabela.find_parent("tr")
    while pai is not None:
        for tr in pai.find_previous_siblings("tr"):
            cels = tr.find_all(["td", "th"], recursive=False)
            if len(cels) == 1 and tr.find("table") is None and _eh_agrupamento(cels[0]):
                return _texto_grupo(cels[0])
        pai = pai.find_parent("tr")
    return None


def linhas_listagem_aninhada(
    soup: BeautifulSoup | Tag, filtrar: re.Pattern[str] = ROTULO_PESSOAL
) -> tuple[list[Linha], list[str]]:
    """Linhas de dados de todas as ``table.listagem``, **inclusive as aninhadas** em outra
    ``table.listagem`` e com células ``th`` nas linhas de dados (JSP
    ``ouvidoria/Manifestacao/discente/acompanhar.jsp``: a lista "Manifestações
    Encontradas(n)" tem uma tabela por grupo, "Minhas Manifestações"/"Manifestações Copiadas
    Para Mim", dentro de ``<tr><td>`` da tabela externa).

    Cada tabela usa o próprio cabeçalho (``cabecalho_tabela``: ``thead``, com ``th`` ou
    ``td``). Linhas que contêm outra tabela ficam de fora (suas linhas entram pela tabela
    interna); linha de uma célula vira agrupamento (``td.subFormulario``/negrito: vale para
    as tabelas aninhadas seguintes) ou mensagem ("Não foi encontrada nenhuma..."); sem
    ``thead``, a linha só de ``th`` igual ao cabeçalho é pulada. Colunas sem rótulo, vazias
    ou pessoais (``filtrar``) ficam de fora e os textos são anonimizados. Sem nenhum rótulo
    no cabeçalho, as colunas viram "coluna 1", "coluna 2"..."""
    linhas: list[Linha] = []
    msgs: list[str] = []
    for tabela in soup.select("table.listagem"):
        cab = cabecalho_tabela(tabela)
        tem_thead = any(t.find_parent("table") is tabela for t in tabela.find_all("thead"))
        grupo = _grupo_da_externa(tabela)
        for tr in linhas_proprias(tabela):
            if tr.find("table") is not None:
                continue
            celulas = tr.find_all(["td", "th"], recursive=False)
            textos = [clean(c.get_text(" ")) for c in celulas]
            if len(celulas) == 1:
                if not textos[0]:
                    continue
                if "vazio" not in (tr.get("class") or []) and _eh_agrupamento(celulas[0]):
                    grupo = _texto_grupo(celulas[0])
                else:
                    t = anonimizar(textos[0])
                    if t not in msgs:
                        msgs.append(t)
                continue
            if not any(textos):
                continue
            if not tem_thead and tr.find("td", recursive=False) is None and textos == cab:
                continue  # linha de cabeçalho
            if any(cab):
                campos = {
                    r: anonimizar(t)
                    for r, t in zip(cab, textos, strict=False)
                    if r and t not in parsers.VAZIOS and not filtrar.match(norm(r))
                }
            else:
                campos = {f"coluna {i + 1}": anonimizar(t) for i, t in enumerate(textos) if t}
            if campos:
                linhas.append(Linha(campos=campos, tr=tr, grupo=grupo))
    return linhas, msgs


def atalho(campos: dict[str, str], *padroes: str) -> str | None:
    """Valor do 1º campo cujo rótulo (normalizado) casa com algum dos padrões (regex)."""
    for p in padroes:
        rx = re.compile(p)
        for rotulo, valor in campos.items():
            if rx.search(norm(rotulo)):
                return valor
    return None


def pares_rotulo_valor(
    soup: BeautifulSoup | Tag, filtrar: re.Pattern[str] = ROTULO_PESSOAL
) -> dict[str, str]:
    """Pares rótulo/valor de páginas de detalhe: ``tr`` com ``th`` + ``td`` (ou ``td.label``
    / ``td`` terminado em ":" + ``td``) e ``dl > dt + dd``. Rótulos pessoais ficam de fora."""
    out: dict[str, str] = {}

    def add(rotulo: str, valor: str) -> None:
        rotulo = clean(rotulo).rstrip(":").strip()
        if rotulo and valor and not filtrar.match(norm(rotulo)):
            out.setdefault(rotulo, anonimizar(valor))

    for tr in soup.find_all("tr"):
        if tr.find("tr") is not None or tr.find_parent("table", class_="listagem") is not None:
            continue
        celulas = tr.find_all(["th", "td"], recursive=False)
        i = 0
        while i < len(celulas) - 1:
            a, b = celulas[i], celulas[i + 1]
            rot = clean(a.get_text(" "))
            eh_rotulo = (
                a.name == "th" or "label" in (a.get("class") or []) or rot.endswith(":")
            ) and b.name == "td"
            if eh_rotulo:
                add(rot, clean_multiline(b))
                i += 2
            else:
                i += 1
    for dt in soup.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd is not None:
            add(dt.get_text(" "), clean_multiline(dd))
    return out


def escolher[T](
    itens: Sequence[T],
    alvo: str,
    nome: Callable[[T], str],
    o_que: str = "item",
    outros: Callable[[T], list[str]] | None = None,
) -> T:
    """Item pelo nome exato, pela posição na lista ("1" = primeiro) ou por um trecho único
    do nome (sem acentos/caixa), nessa ordem. ``outros`` dá textos extras do item (ex.:
    assunto) aceitos também como nome ou trecho. Lança ``SigaaError`` com as opções se não
    achar ou se o trecho for ambíguo."""
    alvo_n = norm(alvo)
    if not alvo_n:
        raise SigaaError(f"Informe {o_que} (nome, trecho do nome ou posição na lista).")

    def textos(i: T) -> list[str]:
        return [norm(t) for t in [nome(i), *(outros(i) if outros else [])] if t]

    exatos = [i for i in itens if alvo_n in textos(i)]
    if exatos:
        return exatos[0]
    if alvo_n.isdigit() and 1 <= int(alvo_n) <= len(itens):
        return itens[int(alvo_n) - 1]
    parciais = [i for i in itens if any(alvo_n in t for t in textos(i))]
    if len(parciais) == 1:
        return parciais[0]
    if len(parciais) > 1:
        raise SigaaError(
            f"'{alvo}' é ambíguo; corresponde a: "
            + "; ".join(dict.fromkeys(nome(i) for i in parciais))
            + ". Use o nome completo."
        )
    opcoes = "; ".join(dict.fromkeys(nome(i) for i in itens)) or "nenhuma"
    raise SigaaError(f"Nada corresponde a '{alvo}' ({o_que}). Opções: {opcoes}")


def texto_titulo(soup: BeautifulSoup) -> str:
    """Último trecho do ``h2`` (breadcrumb "Portal do Discente > ...")."""
    h2 = soup.find("h2")
    return clean(h2.get_text(" ")).split(">")[-1].strip() if h2 is not None else ""


#: Ícones/links de ação que estas features nunca acionam (só consulta).
ACAO_PROIBIDA = jsf.acoes_proibidas(r"responder", r"participar", r"sair")
_VISUALIZAR = re.compile(r"visualizar|abrir|\bver\b|detalh|exibir|ler\b", re.IGNORECASE)
_SRC_PROIBIDO = re.compile(r"email_go|delete|remov|cross|alterar|edit", re.IGNORECASE)


def _rotulo_acao(el: Tag) -> tuple[str, str]:
    img = el if el.name == "input" else el.find("img")
    src = (img.get("src") or "") if img is not None else ""
    rot = (
        jsf.titulo_link(el)
        if el.name == "a"
        else (el.get("title") or el.get("alt") or el.get("value") or "")
    )
    return clean(rot or el.get_text(" ")), src


async def abrir_visualizar(nav: Navegador, pagina: httpx.Response, tr: Tag) -> httpx.Response:
    """Aciona o ícone "Visualizar/Abrir" de uma linha (link ``jsfcljs`` ou botão-imagem do
    formulário). Recusa ações de escrita (``ACAO_PROIBIDA``) e falha se não houver ícone."""
    for el in tr.find_all(["a", "input"]):
        if el.name == "input" and (el.get("type") or "").lower() != "image":
            continue
        rot, src = _rotulo_acao(el)
        if ACAO_PROIBIDA.search(rot) or _SRC_PROIBIDO.search(src):
            continue
        if not (_VISUALIZAR.search(rot) or re.search(r"view|zoom|lupa", src, re.IGNORECASE)):
            continue
        if el.name == "a":
            if "jsfcljs" in (el.get("onclick") or ""):
                return await nav.clicar_link(pagina, el)
            href = el.get("href") or ""
            if href and not href.startswith(("#", "javascript")):
                return await nav.get(href)
            continue
        form = el.find_parent("form")
        if form is None or not el.get("name"):
            continue
        dados = jsf.form_fields(form)
        dados[f"{el['name']}.x"] = "1"
        dados[f"{el['name']}.y"] = "1"
        url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
        return await nav.enviar(jsf.FormSubmission(url=url, data=dados))
    raise SigaaError("Ícone de visualização não encontrado na linha (o layout do SIGAA mudou?).")
