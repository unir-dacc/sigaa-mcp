"""Calendário acadêmico (portal do discente > Ensino > "Calendário Acadêmico").

Fluxo no SIGAA (mapeado em ``docs/features/calendario.md``):

1. Portal → link JSF "Calendário Acadêmico" → ``/sigaa/administracao/calendario_academico/
   consulta.jsf``: ``table.listagem`` com uma seção (``tr.secao``, "Calendário 2026.2") por
   período e linhas com a descrição ("CALENDÁRIO GERAL", "ENSINO A DISTÂNCIA") e um ícone de
   visualizar (link ``jsfcljs`` sem texto, com parâmetro ``id``).
2. Ícone → página de visualização: ``table.visualizacao`` com pares ``th``/``td``
   ("Período Letivo:" → "De 05/08/2026 até 16/12/2026") agrupados por ``td.subFormulario``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from bs4 import Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, get_client, mcp
from sigaa_mcp.client import SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

#: Fuso da UNIR (Porto Velho, UTC-4, sem horário de verão). Fixo para não depender de tzdata.
FUSO_UNIR = timezone(timedelta(hours=-4))

_DATA_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_PERIODO_RE = re.compile(r"(\d{4})\s*[./-]\s*(\d)")
_NAO_DEFINIDO_RE = re.compile(r"^n[ãa]o\s+defin", re.IGNORECASE)
# Linhas de "dados" do calendário (não são eventos com data).
_CAMPOS_INFO = {
    "unidade responsável": "unidade",
    "nível de ensino": "nivel",
    "ano/semestre": "ano_semestre",
    "vigente": "vigente",
}


@dataclass
class EventoCalendario:
    """Um prazo do calendário. Datas em ISO 8601 (``YYYY-MM-DD``); ``texto`` é o original."""

    evento: str
    inicio: str | None
    fim: str | None
    texto: str
    secao: str | None = None


@dataclass
class CalendarioDisponivel:
    """Linha da lista de calendários (consulta.jsf)."""

    periodo: str
    descricao: str


@dataclass
class CalendarioAcademico:
    periodo: str
    descricao: str | None = None
    unidade: str | None = None
    nivel: str | None = None
    vigente: bool | None = None
    periodo_letivo: EventoCalendario | None = None
    eventos: list[EventoCalendario] = field(default_factory=list)
    #: Prazos que o SIGAA mostra como "Não Definido".
    nao_definidos: list[str] = field(default_factory=list)
    #: Outros campos sem data (ex.: "Ano - Período de Férias Vigente": "2026-4").
    informacoes: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- utilitários puros


def data_iso(texto: str) -> str | None:
    """'05/08/2026' → '2026-08-05'. Devolve ``None`` se não houver data válida."""
    m = _DATA_RE.search(texto or "")
    if not m:
        return None
    dia, mes, ano = (int(g) for g in m.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def intervalo_iso(texto: str) -> tuple[str | None, str | None]:
    """'De 05/08/2026 até 16/12/2026' → ('2026-08-05', '2026-12-16').

    Uma única data vira início = fim (evento de um dia); "a partir de" deixa o fim em aberto.
    """
    datas = [d for d in (data_iso(m.group(0)) for m in _DATA_RE.finditer(texto or "")) if d]
    if not datas:
        return None, None
    if len(datas) == 1:
        aberto = "a partir" in (texto or "").casefold()
        return datas[0], None if aberto else datas[0]
    return datas[0], datas[-1]


def normalizar_periodo(texto: str) -> str | None:
    """'2026/2', '2026-2', 'Calendário 2026.2' → '2026.2'."""
    m = _PERIODO_RE.search(texto or "")
    return f"{m.group(1)}.{m.group(2)}" if m else None


def hoje_unir() -> date:
    return datetime.now(FUSO_UNIR).date()


def filtrar_futuros(eventos: list[EventoCalendario], hoje: date) -> list[EventoCalendario]:
    """Eventos que ainda não terminaram (fim ≥ hoje; sem fim = em aberto, mantido)."""
    ref = hoje.isoformat()
    return [ev for ev in eventos if ev.fim is None or ev.fim >= ref]


# --------------------------------------------------------------------------- parsers


def parse_lista_calendarios(html: str) -> list[tuple[CalendarioDisponivel, Tag]]:
    """Lista de calendários: (período, descrição) e o ``<a>`` de visualizar de cada linha."""
    soup = soup_of(html)
    tabela = soup.select_one("table.listagem")
    if tabela is None:
        return []
    itens: list[tuple[CalendarioDisponivel, Tag]] = []
    periodo: str | None = None
    for tr in tabela.find_all("tr"):
        classes = tr.get("class") or []
        if "secao" in classes:
            periodo = normalizar_periodo(clean(tr.get_text(" ")))
            continue
        link = tr.find("a", onclick=re.compile(r"jsfcljs"))
        if periodo is None or link is None:
            continue
        primeira = tr.find("td")
        descricao = clean(primeira.get_text(" ")) if primeira else ""
        itens.append((CalendarioDisponivel(periodo=periodo, descricao=descricao), link))
    return itens


def semestre_atual(html: str) -> str | None:
    """'Semestre atual: 2026.2' do cabeçalho do portal (``.painel-usuario-identificacao``)."""
    soup = soup_of(html)
    node = soup.select_one(".painel-usuario-identificacao .matricula") or soup.find(
        string=re.compile(r"Semestre atual", re.IGNORECASE)
    )
    if node is None:
        return None
    texto = node.get_text(" ") if isinstance(node, Tag) else str(node.parent.get_text(" "))
    return normalizar_periodo(texto)


def escolher_calendario(
    itens: list[tuple[CalendarioDisponivel, Tag]], periodo: str | None
) -> tuple[CalendarioDisponivel, Tag] | None:
    """Calendário do período pedido, preferindo o 'CALENDÁRIO GERAL'."""
    candidatos = [it for it in itens if periodo is None or it[0].periodo == periodo]
    if not candidatos:
        return None
    for it in candidatos:
        if "geral" in it[0].descricao.casefold():
            return it
    return candidatos[0]


def parse_calendario(html: str) -> CalendarioAcademico:
    """Página de visualização do calendário (``table.visualizacao``)."""
    soup = soup_of(html)
    tabela = soup.select_one("table.visualizacao")
    if tabela is None:
        raise SigaaError(
            "Página do calendário acadêmico em formato inesperado (sem table.visualizacao)."
        )
    cal = CalendarioAcademico(periodo="", mensagens=extract_messages(soup))
    secao: str | None = None
    for tr in tabela.find_all("tr"):
        sub = tr.find("td", class_="subFormulario", recursive=False)
        if sub is not None:
            secao = clean(sub.get_text(" ")) or None
            continue
        th = tr.find("th", recursive=False)
        td = tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = clean(th.get_text(" ")).rstrip(":").strip()
        valor = clean(td.get_text(" "))
        if not rotulo:
            continue
        chave = _CAMPOS_INFO.get(rotulo.casefold())
        if chave == "unidade":
            cal.unidade = valor or None
        elif chave == "nivel":
            cal.nivel = valor or None
        elif chave == "ano_semestre":
            cal.periodo = normalizar_periodo(valor) or valor
        elif chave == "vigente":
            cal.vigente = {"sim": True, "não": False, "nao": False}.get(valor.casefold())
        elif _NAO_DEFINIDO_RE.match(valor) or not valor:
            cal.nao_definidos.append(rotulo)
        else:
            inicio, fim = intervalo_iso(valor)
            if inicio is None:
                cal.informacoes[rotulo] = valor
                continue
            ev = EventoCalendario(evento=rotulo, inicio=inicio, fim=fim, texto=valor, secao=secao)
            if rotulo.casefold() == "período letivo":
                cal.periodo_letivo = ev
            cal.eventos.append(ev)
    if not cal.periodo and not cal.eventos:
        raise SigaaError("Calendário acadêmico sem período nem datas (o SIGAA mudou?).")
    return cal


def arquivos_na_pagina(html: str) -> list[dict[str, str]]:
    """Links para arquivos (PDF etc.), caso o calendário seja publicado como documento."""
    soup = soup_of(html)
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"\.pdf\b|verArquivo|downloadArquivo", href, re.IGNORECASE):
            links.append({"texto": clean(a.get_text(" ")) or href, "url": href})
    return links


# --------------------------------------------------------------------------- navegação


async def html_calendario(client, periodo: str | None = None) -> tuple[str, str, str | None]:
    """Portal → "Calendário Acadêmico" → ícone de visualizar do período.

    Devolve ``(html, descricao_do_calendario, content_type)``. Sem ``periodo``, usa o
    "Semestre atual" do cabeçalho do SIGAA (ou o primeiro da lista).
    """
    async with client.navegar() as nav:
        portal = await nav.portal()
        lista = await nav.clicar(portal, "Calendário Acadêmico")
        itens = parse_lista_calendarios(lista.text)
        if not itens:
            arquivos = arquivos_na_pagina(lista.text)
            if arquivos:
                raise _CalendarioArquivo(arquivos)
            msgs = extract_messages(lista.text)
            raise SigaaError(
                "Lista de calendários acadêmicos não encontrada"
                + (f": {'; '.join(msgs)}" if msgs else " (o SIGAA mudou?).")
            )
        alvo_periodo = periodo or semestre_atual(lista.text) or semestre_atual(portal.text)
        escolhido = escolher_calendario(itens, alvo_periodo)
        if escolhido is None and periodo is None:
            escolhido = escolher_calendario(itens, None)
        if escolhido is None:
            disponiveis = ", ".join(dict.fromkeys(c.periodo for c, _ in itens[:10]))
            raise SigaaError(
                f"Calendário do período '{periodo}' não encontrado. Mais recentes: {disponiveis}"
            )
        info, link = escolhido
        detalhe = await nav.clicar_link(lista, link)
        return detalhe.text, info.descricao, detalhe.headers.get("content-type")


class _CalendarioArquivo(Exception):
    def __init__(self, arquivos: list[dict[str, str]]) -> None:
        super().__init__("calendário publicado como arquivo")
        self.arquivos = arquivos


def _eh_arquivo(content_type: str | None) -> bool:
    """PDF/binário em vez de página (o SIGAA serve HTML como ``text/html``)."""
    ct = (content_type or "").casefold()
    return ct.startswith(("application/", "image/")) and "html" not in ct and "xml" not in ct


async def obter_calendario(client, periodo: str | None = None) -> dict[str, Any]:
    """Calendário do período (padrão: semestre atual) como dict, ou aviso de arquivo."""
    try:
        html, descricao, content_type = await html_calendario(client, periodo)
    except _CalendarioArquivo as e:
        return {
            "aviso": "O calendário acadêmico está publicado como arquivo; abra o link no SIGAA.",
            "arquivos": e.arquivos,
        }
    if _eh_arquivo(content_type):
        return {
            "aviso": f"O SIGAA devolveu um arquivo ({content_type}) em vez da página do "
            "calendário; consulte-o diretamente no SIGAA."
        }
    try:
        cal = parse_calendario(html)
    except SigaaError:
        arquivos = arquivos_na_pagina(html)
        if arquivos:
            return {
                "aviso": "O calendário acadêmico está publicado como arquivo.",
                "arquivos": arquivos,
            }
        raise
    cal.descricao = descricao or None
    return to_dict(cal)


# --------------------------------------------------------------------------- ferramenta MCP


@mcp.tool(annotations=SOMENTE_LEITURA)
async def calendario_academico(
    periodo: str | None = None, apenas_futuros: bool = False, atualizar: bool = False
):
    """Calendário acadêmico da graduação (portal > Ensino > Calendário Acadêmico).

    Retorna o período (ex.: "2026.2"), se é o vigente, o período letivo e a lista de
    eventos/prazos (período letivo, férias, consolidação, trancamento, matrícula,
    rematrícula, processamentos...). Cada evento tem `evento`, `inicio` e `fim` em ISO 8601
    (YYYY-MM-DD), `texto` original do SIGAA e `secao` (ex.: "Datas para Turmas Regulares").
    `nao_definidos` lista os prazos que o SIGAA mostra como "Não Definido".

    Args:
        periodo: "AAAA.S" (ex.: "2027.1"); padrão: semestre atual do estudante.
        apenas_futuros: só eventos que ainda não terminaram (data de hoje, horário de
            Porto Velho).
        atualizar: ignora o cache.
    """
    try:
        alvo = None
        if periodo:
            alvo = normalizar_periodo(periodo)
            if alvo is None:
                return {"erro": f"Período inválido: '{periodo}'. Use o formato AAAA.S."}

        async def f():
            return await obter_calendario(get_client(), alvo)

        resultado = await cached(f"calendario:{alvo or 'atual'}", f, atualizar)
        if apenas_futuros and "eventos" in resultado:
            eventos = [EventoCalendario(**e) for e in resultado["eventos"]]
            resultado = {
                **resultado,
                "eventos": to_dict(filtrar_futuros(eventos, hoje_unir())),
                "referencia": hoje_unir().isoformat(),
            }
        return resultado
    except SigaaError as e:
        return erro(e)
