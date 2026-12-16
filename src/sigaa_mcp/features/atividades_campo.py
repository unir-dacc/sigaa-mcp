"""Atividades de Campo (portal do discente > Ensino > Atividades de Campo).

Busca de atividades de campo (filtros: título, período, turma envolvida, público geral e
inscrições abertas) e inscrição numa atividade. Mapeamento em
``docs/features/atividades_campo.md``.

A **busca** envia o formulário ``form#formulario`` (botão "Buscar"): é somente leitura.
A **inscrição** é escrita (``app.acao_escrita``): sem ``confirmar=True`` nada é clicado além da
busca e do "Visualizar" da atividade. A página de busca e a lista vazia foram mapeadas no
SIGAA real da UNIR (sem nenhuma atividade cadastrada em 15/12/2026); a lista com atividades,
a tela de detalhes e o fluxo de inscrição seguem as convenções do SIGAA (``table.listagem``
com cabeçalho, links-ícone ``jsfcljs`` com ``title``) e são lidos de forma defensiva: colunas
pelo texto do cabeçalho, links pelo rótulo do ícone, e qualquer campo a preencher na tela de
inscrição faz a ferramenta parar sem enviar nada.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    ferramenta,
    get_client,
    mensagem_erro,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    intervalo_iso,
    resultado_operacao,
    soup_of,
)

MENU = "Atividades de Campo"
CACHE = "atividades_campo:"
#: Formulário de busca (id explícito no JSP, não é ``j_id_jsp_*``).
FORM_BUSCA = "formulario"

_CAPTION_LISTA = re.compile(r"atividades?\s+de\s+campo", re.IGNORECASE)
_DATA_BR = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATA_ISO = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")
#: Botões que nunca são "confirmar inscrição".
_BOTAO_NEUTRO = re.compile(r"cancel|voltar|buscar|consultar|imprimir|fechar", re.IGNORECASE)
_BOTAO_CONFIRMA = re.compile(
    r"confirm|inscrev|inscri|salvar|cadastrar|enviar|finalizar|concluir", re.IGNORECASE
)
#: Rótulos (sem acento) de links-ícone da lista: leitura x inscrição.
_LINK_LEITURA = re.compile(r"visualizar|detalh|^ver\b|listar|consultar|imprimir|comprovante")
_LINK_INSCRICAO = re.compile(r"inscrev|^(realizar\s+|efetuar\s+|fazer\s+)?inscricao")
_CONFIRM_JS = re.compile(r"confirm\(\s*'((?:[^'\\]|\\.)*)'\s*\)")

AVISO_COMPROMISSO = (
    "A inscrição numa atividade de campo é um compromisso (vaga reservada, presença, "
    "deslocamento) e NÃO pode ser desfeita por este servidor MCP: um eventual cancelamento "
    "tem de ser feito no próprio SIGAA ou com o responsável pela atividade."
)

# Colunas da lista, pelo texto do cabeçalho (sem acentos, minúsculo). A ordem importa:
# "Período de Inscrição" precisa casar antes de "Período".
_COLUNAS: list[tuple[str, re.Pattern[str]]] = [
    ("periodo_inscricao", re.compile(r"inscri.*(periodo|prazo|data)|(periodo|prazo|data).*inscri")),
    ("titulo", re.compile(r"titulo|^atividade|^nome")),
    ("turma", re.compile(r"turma|componente|disciplina")),
    ("responsavel", re.compile(r"responsavel|docente|professor|coordenador|organizador")),
    ("periodo", re.compile(r"periodo|data|realizacao|inicio")),
    ("local", re.compile(r"local|destino|municipio|cidade")),
    ("vagas", re.compile(r"vaga")),
    ("situacao", re.compile(r"situacao|status")),
]


# --------------------------------------------------------------------------- modelos


@dataclass
class AtividadeCampo:
    """Uma linha da "Lista de Atividades de Campo". Datas em ISO (aaaa-mm-dd)."""

    titulo: str | None = None
    id: str | None = None  # id interno do SIGAA (parâmetro do link), use em inscrever_...
    indice: int | None = None  # posição (1, 2, ...) na lista desta busca
    turma: str | None = None  # componente/turma envolvida
    responsavel: str | None = None
    periodo: str | None = None  # como o SIGAA exibe
    inicio: str | None = None
    fim: str | None = None
    periodo_inscricao: str | None = None
    local: str | None = None
    vagas: str | None = None
    situacao: str | None = None
    grupo: str | None = None  # linha agrupadora acima da atividade, se houver
    aceita_inscricao: bool = False  # o SIGAA mostra a opção de inscrição
    inscrito: bool | None = None  # None = o SIGAA não indica
    outros: dict[str, str] | None = None  # colunas não reconhecidas (rótulo -> valor)


@dataclass
class LinhaAtividade:
    """Atividade + links da linha (uso interno)."""

    atividade: AtividadeCampo
    link_inscricao: Tag | None = None
    link_detalhe: Tag | None = None
    confirmacao_js: str | None = None  # texto do confirm('...') do link de inscrição


@dataclass
class OpcaoTurma:
    valor: str
    rotulo: str
    codigo: str | None = None


class CamposDesconhecidos(SigaaError):
    """A tela de inscrição pede algo que o servidor não sabe preencher (nada foi enviado)."""

    def __init__(self, campos: list[str], html: str = "") -> None:
        self.campos = campos
        self.html = html
        super().__init__(
            "A inscrição pede campos que este servidor não preenche automaticamente: "
            + "; ".join(campos)
            + ". NADA foi enviado; conclua a inscrição diretamente no SIGAA."
        )


# --------------------------------------------------------------------------- utilitários


def _norm(s: str | None) -> str:
    sem = unicodedata.normalize("NFKD", clean(s or ""))
    return "".join(c for c in sem if not unicodedata.combining(c)).casefold()


def _vazio(v: str | None) -> str | None:
    v = clean(v or "")
    return None if v in {"", "-", "--", "---"} else v


def data_br(texto: str | None, campo: str) -> str | None:
    """'2026-03-01' ou '01/03/2026' -> '01/03/2026' (formato do formulário do SIGAA)."""
    if texto is None or not texto.strip():
        return None
    if m := _DATA_BR.match(texto):
        d, mes, a = (int(g) for g in m.groups())
    elif m := _DATA_ISO.match(texto):
        a, mes, d = (int(g) for g in m.groups())
    else:
        raise SigaaError(f"{campo} inválida: '{texto}'. Use dd/mm/aaaa ou aaaa-mm-dd.")
    try:
        return date(a, mes, d).strftime("%d/%m/%Y")
    except ValueError as e:
        raise SigaaError(f"{campo} inválida: '{texto}'.") from e


def _rotulo_link(a: Tag) -> str:
    return clean(jsf.titulo_link(a) or a.get_text(" "))


def _id_do_link(a: Tag | None) -> str | None:
    """Parâmetro de id do ``jsfcljs`` (chaves sem ``:``, ex.: ``'id':'123'``)."""
    if a is None:
        return None
    acao = jsf.parse_jsfcljs(a.get("onclick", ""))
    if acao is None:
        return None
    for k, v in acao.params.items():
        if ":" not in k and k != acao.form_id and v:
            return v
    return None


def mensagens_pagina(html: str | BeautifulSoup) -> list[str]:
    """``extract_messages`` + o ``p.vazio`` da lista ("Nenhuma Atividade de Campo
    encontrada."), que o helper do núcleo não conhece."""
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = extract_messages(soup)
    for p in soup.select("p.vazio"):
        if (t := clean(p.get_text(" "))) and t not in msgs:
            msgs.append(t)
    return msgs


# --------------------------------------------------------------------------- parsers


def form_busca(soup: BeautifulSoup) -> Tag | None:
    form = soup.find("form", id=FORM_BUSCA)
    if form is not None:
        return form
    for cap in soup.find_all("caption"):
        if re.search(r"buscar\s+atividade", cap.get_text(" "), re.IGNORECASE):
            return cap.find_parent("form")
    return None


def _linhas_filtro(form: Tag) -> list[tuple[str, Tag]]:
    """(rótulo normalizado, tr) de cada linha do formulário de busca."""
    out = []
    for tr in jsf.linhas_internas(form):
        if tr.find("input", attrs={"type": "checkbox"}) is None:
            continue
        out.append((_norm(tr.get_text(" ")), tr))
    return out


def parse_filtros(html: str | BeautifulSoup) -> dict[str, Any]:
    """Filtros do formulário de busca: rótulos e as turmas do select "Turma Envolvida"."""
    soup = soup_of(html) if isinstance(html, str) else html
    form = form_busca(soup)
    if form is None:
        return {"filtros": [], "turmas": []}
    filtros, turmas = [], []
    for _, tr in _linhas_filtro(form):
        rotulo = clean(tr.get_text(" ")).split(":")[0].replace("--SELECIONE--", "").strip()
        filtros.append(rotulo)
        sel = tr.find("select")
        if sel is not None and re.search(r"turma", _norm(rotulo)):
            for o in sel.find_all("option"):
                valor = o.get("value", "")
                texto = clean(o.get_text(" "))
                if valor in {"", "0", "-1"} or texto.startswith("--"):
                    continue
                cod = texto.split(" - ")[0].strip() if " - " in texto else None
                turmas.append(OpcaoTurma(valor=valor, rotulo=texto, codigo=cod))
    return {"filtros": filtros, "turmas": turmas}


def escolher_turma(opcoes: list[OpcaoTurma], turma: str) -> OpcaoTurma:
    alvo = _norm(turma)
    exatas = [o for o in opcoes if _norm(o.codigo) == alvo or _norm(o.rotulo) == alvo]
    achadas = exatas or [o for o in opcoes if alvo and alvo in _norm(o.rotulo)]
    if len(achadas) == 1:
        return achadas[0]
    lista = ", ".join(o.rotulo for o in opcoes) or "nenhuma"
    if not achadas:
        raise SigaaError(f"Turma '{turma}' não está entre as opções do filtro ({lista}).")
    raise SigaaError(
        f"Turma '{turma}' ambígua: "
        + ", ".join(o.rotulo for o in achadas)
        + ". Seja mais específico."
    )


def montar_busca(
    pagina: httpx.Response,
    *,
    titulo: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    turma: str | None = None,
    publico_geral: bool = False,
    apenas_inscricoes_abertas: bool = False,
) -> jsf.FormSubmission:
    """POST do botão "Buscar" com os filtros marcados (campos achados pelo rótulo da linha)."""
    soup = soup_of(pagina.text)
    form = form_busca(soup)
    if form is None:
        raise SigaaError(
            "Formulário de busca de Atividades de Campo não encontrado (layout mudou?)."
        )
    data = jsf.form_fields(form)
    linhas = _linhas_filtro(form)

    def linha(padrao: str, nome: str) -> Tag:
        for rot, tr in linhas:
            if re.search(padrao, rot):
                cb = tr.find("input", attrs={"type": "checkbox"})
                data[cb["name"]] = "on"
                return tr
        raise SigaaError(f"Filtro '{nome}' não encontrado no formulário de busca (layout mudou?).")

    if titulo:
        tr = linha(r"titulo", "Título da Atividade")
        campo = tr.find("input", attrs={"type": "text"})
        if campo is None:
            raise SigaaError("Campo de título não encontrado no formulário de busca.")
        data[campo["name"]] = titulo
    if data_inicio or data_fim:
        tr = linha(r"periodo", "Período da Atividade")
        campos = tr.find_all("input", attrs={"type": "text"})
        if len(campos) < 2:
            raise SigaaError("Campos de data não encontrados no formulário de busca.")
        data[campos[0]["name"]] = data_inicio or ""
        data[campos[1]["name"]] = data_fim or ""
    if turma:
        tr = linha(r"turma", "Turma Envolvida")
        opcao = escolher_turma(parse_filtros(soup)["turmas"], turma)
        data[tr.find("select")["name"]] = opcao.valor
    if publico_geral:
        linha(r"publico geral", "Atividades de Campo para o Público Geral")
    if apenas_inscricoes_abertas:
        linha(r"inscricoes abertas", "Atividades de Campo com Inscrições abertas")
    botao = form.find(
        "input", attrs={"type": "submit", "value": re.compile(r"^\s*Buscar\s*$", re.IGNORECASE)}
    )
    if botao is None:
        raise SigaaError("Botão 'Buscar' não encontrado no formulário de Atividades de Campo.")
    data[botao["name"]] = botao.get("value", "Buscar")
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.get("action") or ""), data=data)


def _tabela_lista(soup: BeautifulSoup) -> Tag | None:
    for cap in soup.find_all("caption"):
        if _CAPTION_LISTA.search(cap.get_text(" ")) and not re.search(
            r"buscar", cap.get_text(" "), re.IGNORECASE
        ):
            return cap.find_parent("table")
    return None


def _cabecalhos(tabela: Tag) -> list[str]:
    tr = (tabela.find("thead") or tabela).find("tr")
    while tr is not None and not tr.find("th"):
        tr = tr.find_next_sibling("tr")
    return [clean(th.get_text(" ")) for th in tr.find_all("th")] if tr else []


def _aplicar(a: AtividadeCampo, rotulo: str, valor: str | None) -> None:
    chave = _norm(rotulo)
    if not chave or valor is None:
        return
    for campo, rx in _COLUNAS:
        if rx.search(chave) and getattr(a, campo) is None:
            setattr(a, campo, valor)
            return
    a.outros = {**(a.outros or {}), rotulo: valor}


def parse_lista(html: str) -> dict[str, Any]:
    """Lista de atividades da página de busca. Sem lista e sem mensagens => ``SigaaError``.

    ``{"linhas": [LinhaAtividade], "mensagens": [...]}``.
    """
    soup = soup_of(html)
    msgs = mensagens_pagina(soup)
    tabela = _tabela_lista(soup)
    if tabela is None:
        if msgs:
            return {"linhas": [], "mensagens": msgs}
        raise SigaaError("Lista de Atividades de Campo não encontrada na página (layout mudou?).")
    cabecalhos = _cabecalhos(tabela)
    linhas: list[LinhaAtividade] = []
    grupo: str | None = None
    for tr in jsf.linhas_internas(tabela):
        if tr.find("th") is not None or tr.find("p", class_="vazio") is not None:
            continue
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        links = [a for a in tr.find_all("a") if "jsfcljs" in (a.get("onclick") or "")]
        if len(tds) == 1 and not links:  # linha agrupadora (ex.: turma / unidade)
            grupo = _vazio(tds[0].get_text(" "))
            continue
        if not cabecalhos:
            raise SigaaError(
                "Lista de Atividades de Campo sem cabeçalho reconhecível (layout mudou?)."
            )
        a = AtividadeCampo(grupo=grupo)
        for rotulo, td in zip(cabecalhos, tds, strict=False):
            if rotulo:
                _aplicar(a, rotulo, _vazio(td.get_text(" ")))
        linha = LinhaAtividade(atividade=a)
        for link in links:
            rot = _norm(_rotulo_link(link))
            if re.search(r"cancelar\s+inscri|desist", rot):
                a.inscrito = True
            elif _LINK_LEITURA.search(rot):
                # "Visualizar Atividade" (e nunca "Visualizar Inscritos" como inscrição)
                if not re.search(r"inscrit", rot) and linha.link_detalhe is None:
                    linha.link_detalhe = link
            elif _LINK_INSCRICAO.search(rot):
                linha.link_inscricao = link
                if m := _CONFIRM_JS.search(link.get("onclick") or ""):
                    linha.confirmacao_js = clean(m.group(1).replace("\\'", "'"))
            elif a.titulo and _norm(link.get_text(" ")) == _norm(a.titulo):
                linha.link_detalhe = linha.link_detalhe or link
        if a.titulo is None:
            raise SigaaError("Atividade de campo sem título na lista (layout mudou?).")
        a.aceita_inscricao = linha.link_inscricao is not None
        a.id = _id_do_link(linha.link_inscricao) or _id_do_link(linha.link_detalhe)
        if a.inscrito is None and a.situacao:
            sit = _norm(a.situacao)
            if re.search(r"\binscrit[oa]\b|inscricao (realizada|confirmada)", sit) and not (
                re.search(r"\bnao\b", sit)
            ):
                a.inscrito = True
        a.inicio, a.fim = intervalo_iso(a.periodo)
        a.indice = len(linhas) + 1
        linhas.append(linha)
    return {"linhas": linhas, "mensagens": msgs}


def parse_detalhes(html: str) -> dict[str, Any]:
    """Tela "Visualizar" da atividade: pares rótulo -> valor (``th``/``td``) das tabelas de
    visualização. ``{"dados": {...}, "requisitos_e_termos": [...], "mensagens": [...]}``."""
    soup = soup_of(html)
    dados: dict[str, str] = {}
    for tabela in soup.select("table.visualizacao, table.formulario, table.subFormulario"):
        if tabela.find_parent("form", id=FORM_BUSCA) is not None:
            continue
        for tr in jsf.linhas_internas(tabela):
            th, td = tr.find("th"), tr.find("td")
            if th is None or td is None:
                continue
            rot = clean(th.get_text(" ")).rstrip(":").strip()
            val = _vazio(td.get_text(" "))
            if rot and val and rot not in dados:
                dados[rot] = val
    termos = [
        f"{k}: {v}"
        for k, v in dados.items()
        if re.search(r"requisit|termo|exig|observ|recomend|regra|document", _norm(k))
    ]
    return {"dados": dados, "requisitos_e_termos": termos, "mensagens": mensagens_pagina(soup)}


def _rotulo_campo(soup: BeautifulSoup, el: Tag) -> str:
    if el.get("id") and (lab := soup.find("label", attrs={"for": el["id"]})):
        return clean(lab.get_text(" "))
    tr = el.find_parent("tr")
    if tr is not None:
        if th := tr.find("th"):
            return clean(th.get_text(" ")).rstrip(":")
        texto = clean(tr.get_text(" "))
        if texto:
            return texto[:120]
    return el.get("title") or el.get("name") or el.name


def formulario_confirmacao(html: str) -> tuple[Tag, Tag, list[str]] | None:
    """Formulário de confirmação da inscrição, se a página tiver um: (form, botão, campos a
    preencher). Campos visíveis (texto, senha, select, checkbox de termo, arquivo...) são
    "desconhecidos": o servidor não inventa respostas nem aceita termos pelo usuário."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        if form.get("id") == FORM_BUSCA:
            continue
        botoes = [
            b
            for b in form.find_all(["input", "button"])
            if (b.get("type") or "submit").lower() in {"submit", "image"} or b.name == "button"
        ]
        confirma = next(
            (
                b
                for b in botoes
                if _BOTAO_CONFIRMA.search(b.get("value") or b.get_text(" ") or "")
                and not _BOTAO_NEUTRO.search(b.get("value") or b.get_text(" ") or "")
            ),
            None,
        )
        if confirma is None:
            continue
        campos: list[str] = []
        for el in form.find_all(["input", "select", "textarea"]):
            tipo = (el.get("type") or "text").lower() if el.name == "input" else el.name
            if tipo in {"hidden", "submit", "button", "image", "reset"}:
                continue
            if el.has_attr("disabled") or el.has_attr("readonly"):
                continue
            campos.append(_rotulo_campo(soup, el))
        return form, confirma, list(dict.fromkeys(campos))
    return None


def escolher_atividade(linhas: list[LinhaAtividade], atividade: str) -> LinhaAtividade:
    """Por id, índice (1, 2, ...) na lista ou trecho único do título."""
    alvo = clean(atividade)
    if not alvo:
        raise SigaaError("Informe a atividade (id, índice ou trecho do título).")
    if not linhas:
        raise SigaaError(
            f"Atividade '{atividade}' não encontrada: o SIGAA não listou nenhuma atividade de campo."
        )
    por_id = [li for li in linhas if li.atividade.id and li.atividade.id == alvo]
    if len(por_id) == 1:
        return por_id[0]
    if alvo.isdigit() and 1 <= int(alvo) <= len(linhas):
        return linhas[int(alvo) - 1]
    n = _norm(alvo)
    exatas = [li for li in linhas if _norm(li.atividade.titulo) == n]
    achadas = exatas or [li for li in linhas if n in _norm(li.atividade.titulo)]
    if len(achadas) == 1:
        return achadas[0]
    titulos = ", ".join(f"'{li.atividade.titulo}'" for li in (achadas or linhas)[:10])
    if not achadas:
        raise SigaaError(f"Atividade '{atividade}' não encontrada. Atividades listadas: {titulos}.")
    raise SigaaError(f"Atividade '{atividade}' ambígua: {titulos}. Use o id ou o título completo.")


# --------------------------------------------------------------------------- navegação


async def _abrir_busca(nav: Navegador) -> tuple[httpx.Response, list[str]]:
    """Portal > Ensino > Atividades de Campo. Sem formulário (ex.: "Ops!") devolve as
    mensagens do SIGAA."""
    portal = await nav.portal()
    pagina = await nav.clicar(portal, MENU)
    if form_busca(soup_of(pagina.text)) is None:
        msgs = mensagens_pagina(pagina.text)
        if not msgs:
            raise SigaaError("Página de Atividades de Campo não reconhecida (layout mudou?).")
        return pagina, msgs
    return pagina, []


async def _buscar(nav: Navegador, **filtros: Any) -> tuple[httpx.Response | None, dict[str, Any]]:
    """Abre a busca e envia o formulário ("Buscar"; somente leitura). Sem formulário devolve
    ``(None, {"linhas": [], "mensagens": [...]})``."""
    pagina, msgs = await _abrir_busca(nav)
    if msgs:
        return None, {"linhas": [], "mensagens": msgs}
    resp = await nav.enviar(montar_busca(pagina, **filtros))
    return resp, parse_lista(resp.text)


async def _clicar_inscricao(nav: Navegador, pagina: httpx.Response, link: Tag) -> httpx.Response:
    """Clique no link de inscrição (ESCRITA ou abertura da tela de confirmação). Só é chamado
    com ``confirmar=True``; os e2e substituem esta função por uma que falha."""
    return await nav.clicar_link(pagina, link)


async def _enviar_inscricao(nav: Navegador, sub: jsf.FormSubmission) -> httpx.Response:
    """POST do botão de confirmação da inscrição (ESCRITA). Só com ``confirmar=True``."""
    return await nav.enviar(sub)


def _filtros_aplicados(**f: Any) -> dict[str, Any]:
    return {k: v for k, v in f.items() if v not in (None, "", False)}


async def dados_busca(client: Any, **filtros: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        resp, res = await _buscar(nav, **filtros)
    disponiveis = parse_filtros(resp.text) if resp is not None else {"filtros": [], "turmas": []}
    atividades = [li.atividade for li in res["linhas"]]
    return {
        "atividades": to_dict(atividades),
        "total": len(atividades),
        "filtros_aplicados": _filtros_aplicados(**filtros),
        "filtros_disponiveis": {
            "filtros": disponiveis["filtros"],
            "turmas": to_dict(disponiveis["turmas"]),
        },
        "mensagens": res["mensagens"],
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def buscar_atividades_campo(
    titulo: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    turma: str | None = None,
    publico_geral: bool = False,
    apenas_inscricoes_abertas: bool = False,
    atualizar: bool = False,
) -> Any:
    """Busca atividades de campo (aulas/visitas de campo) no SIGAA (Ensino > Atividades de
    Campo). Só consulta: não inscreve.

    Para cada atividade: título, id, índice, turma/componente envolvido, responsável,
    período (texto e inicio/fim em ISO), período de inscrição, local, vagas, situação, se
    aceita inscrição agora (aceita_inscricao) e se o estudante já está inscrito (quando o
    SIGAA indica). Também devolve os filtros disponíveis (inclusive as turmas que podem ser
    usadas no filtro "turma") e as mensagens do SIGAA (ex.: "Nenhuma Atividade de Campo
    encontrada."). Sem filtros, lista o que o SIGAA mostrar para o estudante.

    Args:
        titulo: trecho do título da atividade.
        data_inicio: início do período da atividade (dd/mm/aaaa ou aaaa-mm-dd); exige data_fim.
        data_fim: fim do período da atividade (dd/mm/aaaa ou aaaa-mm-dd); exige data_inicio.
        turma: código (ex.: DIN00059) ou nome da turma envolvida (uma das turmas do estudante).
        publico_geral: true para só atividades abertas ao público geral.
        apenas_inscricoes_abertas: true para só atividades com inscrições abertas.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    ini = data_br(data_inicio, "data_inicio")
    fim = data_br(data_fim, "data_fim")
    if bool(ini) != bool(fim):
        raise SigaaError("Informe data_inicio e data_fim juntas (período da atividade).")
    filtros = {
        "titulo": clean(titulo) or None,
        "data_inicio": ini,
        "data_fim": fim,
        "turma": clean(turma) or None,
        "publico_geral": bool(publico_geral),
        "apenas_inscricoes_abertas": bool(apenas_inscricoes_abertas),
    }
    chave = CACHE + "busca:" + "|".join(f"{k}={_norm(str(v))}" for k, v in filtros.items())
    return await cached(chave, lambda: dados_busca(get_client(), **filtros), atualizar)


def _previa(linha: LinhaAtividade, detalhes: dict[str, Any] | None) -> dict[str, Any]:
    a = linha.atividade
    previa: dict[str, Any] = {
        "atividade": a.titulo,
        "id": a.id,
        "turma": a.turma,
        "responsavel": a.responsavel,
        "periodo": a.periodo,
        "inicio": a.inicio,
        "fim": a.fim,
        "periodo_inscricao": a.periodo_inscricao,
        "local": a.local,
        "vagas": a.vagas,
        "situacao": a.situacao,
        "aceita_inscricao": a.aceita_inscricao,
        "ja_inscrito": a.inscrito,
        "confirmacao_do_sigaa": linha.confirmacao_js,
        "detalhes": detalhes["dados"] if detalhes else None,
        "requisitos_e_termos": detalhes["requisitos_e_termos"] if detalhes else [],
        "compromisso": AVISO_COMPROMISSO,
    }
    if a.outros:
        previa["outros"] = a.outros
    if detalhes is None and linha.link_detalhe is not None:
        previa["detalhes_nota"] = "Detalhes não abertos nesta chamada (veja a prévia anterior)."
    return previa


def _problemas(linha: LinhaAtividade) -> list[str]:
    a = linha.atividade
    probs = []
    if a.inscrito:
        probs.append(f"Você já está inscrito em '{a.titulo}'.")
    if linha.link_inscricao is None:
        probs.append(
            f"A atividade '{a.titulo}' não aceita inscrição agora (o SIGAA não mostra a opção "
            "de inscrição)."
        )
    if a.vagas and re.fullmatch(r"0+(\s*/.*)?", a.vagas.strip()):
        probs.append(f"A atividade '{a.titulo}' está sem vagas.")
    return probs


async def _verificar(nav: Navegador, linha: LinhaAtividade) -> dict[str, Any]:
    """Refaz a busca pelo título e diz se o SIGAA mostra o estudante como inscrito."""
    a = linha.atividade
    try:
        _, res = await _buscar(nav, titulo=a.titulo)
    except (SigaaError, httpx.HTTPError) as e:  # a inscrição já foi enviada: só não conferiu
        return {"inscrito": None, "detalhe": f"Não foi possível conferir: {mensagem_erro(e)}"}
    for li in res["linhas"]:
        b = li.atividade
        if (a.id and b.id == a.id) or _norm(b.titulo) == _norm(a.titulo):
            return {"inscrito": b.inscrito, "situacao": b.situacao}
    return {"inscrito": None, "detalhe": "A atividade não apareceu na nova busca."}


@ferramenta(ESCRITA)
async def inscrever_atividade_campo(
    atividade: str, confirmar: bool = False, token_confirmacao: str | None = None
) -> Any:
    """Inscreve o estudante numa atividade de campo do SIGAA (Ensino > Atividades de Campo).
    AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia (atividade, turma, responsável,
    datas, local, vagas, situação, detalhes/requisitos exibidos pelo SIGAA e o aviso de que
    a inscrição é um compromisso que não pode ser desfeito por este servidor) e os
    problemas encontrados (sem inscrição aberta, já inscrito, sem vagas), com um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com confirmar=true e o
    token_confirmacao da prévia após confirmação explícita dele; nunca confirme por conta
    própria. Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    buscar_atividades_campo(atualizar=true). Com confirmar=true: abre a inscrição; se o SIGAA pedir
    algum campo ou termo a aceitar, PARA sem enviar e devolve a lista de campos; senão
    confirma, devolve a mensagem do SIGAA e confere na lista se a inscrição aparece.

    Args:
        atividade: id (campo "id" de buscar_atividades_campo), índice (1, 2, ...) na busca
            sem filtros, ou trecho único do título da atividade.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        lista, res = await _buscar(nav)
        if lista is None:  # o SIGAA não abriu a busca ("Ops! ...")
            raise SigaaError("; ".join(res["mensagens"]) or "Atividades de Campo indisponível.")
        linha = escolher_atividade(res["linhas"], atividade)
        detalhes = None
        if not confirmar and linha.link_detalhe is not None:
            detalhes = parse_detalhes((await nav.clicar_link(lista, linha.link_detalhe)).text)
        previa = _previa(linha, detalhes)
        verificacao: dict[str, Any] = {}

        async def executar() -> dict[str, Any]:
            assert linha.link_inscricao is not None  # sem link há "problemas"
            resp = await _clicar_inscricao(nav, lista, linha.link_inscricao)
            conf = formulario_confirmacao(resp.text)
            if conf is not None:
                form, botao, campos = conf
                if campos:
                    raise CamposDesconhecidos(campos, resp.text)
                data = jsf.form_fields(form)
                data[botao["name"]] = botao.get("value", "")
                sub = jsf.FormSubmission(urljoin(str(resp.url), form.get("action") or ""), data)
                resp = await _enviar_inscricao(nav, sub)
            out = resultado_operacao(resp.text)
            if out["confirmado"] is not False:
                verificacao.update(await _verificar(nav, linha))
                if out["confirmado"] is None and verificacao.get("inscrito"):
                    out["confirmado"] = True
            return out

        try:
            resultado = await acao_escrita(
                previa=previa,
                problemas=_problemas(linha),
                confirmar=confirmar,
                token=token_confirmacao,
                parametros={"id": linha.atividade.id, "atividade": linha.atividade.titulo},
                executar=executar,
                consulta="buscar_atividades_campo(atualizar=true)",
                aviso=(
                    "NADA foi feito. Mostre esta prévia ao usuário (inclusive o compromisso) e "
                    "peça confirmação explícita; só então chame inscrever_atividade_campo de "
                    "novo com confirmar=true."
                ),
                cache_prefixo=CACHE,
                chave="inscrito",
                recusa="O SIGAA recusou a inscrição",
                sem_confirmacao=(
                    "O SIGAA não exibiu mensagem de sucesso; confira com "
                    "buscar_atividades_campo(atualizar=true) se a inscrição aparece."
                ),
            )
        except CamposDesconhecidos as e:
            return {
                "erro": str(e),
                "inscrito": False,
                "campos": e.campos,
                "mensagens_sigaa": mensagens_pagina(e.html),
                "termos_exibidos": parse_detalhes(e.html)["requisitos_e_termos"],
                "previa": previa,
            }
        if verificacao:
            resultado["verificacao"] = verificacao
        return resultado
