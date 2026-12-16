"""Matrícula on-line (portal do discente > Ensino > Matrícula On-Line), SOMENTE LEITURA.

Mapeamento em ``docs/features/matricula.md``. Todas as páginas são abertas por links
``jsfcljs`` do menu do portal, localizados pelo texto exato:

* "Ver Comprovante de Matrícula" e "Ver Resultado do Processamento" → a mesma página de
  impressão ``/sigaa/graduacao/matricula/comprovante_solicitacoes.jsf``: ``h3`` "Comprovante
  de Solicitação de Matrícula N° ...", ``h4`` "Período AAAA.P", ``table.visualizacao`` (dados
  do discente), ``table.listagem`` "Turmas selecionadas" (Componente, Turma, Local, Situação,
  com link para ``/sigaa/relatorioProcessamento?idTurma=N``) e ``table.formulario`` (grade de
  horários preenchida por JavaScript: ``elem = document.getElementById('5_100'); ...
  elem.innerHTML = 'DIN00001'``).
* ``/sigaa/relatorioProcessamento?idTurma=N`` (GET): resultado do processamento da turma
  (capacidade, vagas reservadas e a lista ordenada de TODOS os alunos processados). Só a linha
  do próprio estudante é usada; nomes e matrículas de outros alunos nunca são devolvidos.
* "Ver Orientações de Matrícula" → ``turmas_analisadas.jsf``: solicitações analisadas
  (``table.listagem``) + "Orientação geral de matrícula".
* "Meu Plano de Matrículas" → ``plano_matricula/plano.jsf``: ``table.listagem`` "Plano de
  Matrícula" com seções ``td.subFormulario``. Editar o plano NÃO é suportado.
* "Ver Comprovante de Matrícula para Turmas de Férias/Suplementares" e "Consultar Turmas do
  Próx. Semestre": fora do período / sem dados, o SIGAA volta ao portal com
  ``#painel-mensagens .alert-danger`` ("Ops!" + ``ul > li``).

Realizar/confirmar/solicitar matrícula está FORA DO ESCOPO: este módulo nunca clica nesses
itens (``_conferir_item_leitura``).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_anexo,
    eh_html,
    extensao_de,
    mime_de,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    clean_multiline,
    extract_messages,
    normalizar_periodo,
    soup_of,
)

# --------------------------------------------------------------------------- itens do menu

#: Itens do submenu "Matrícula On-Line" (e "Consultar Turmas do Próx. Semestre") usados aqui.
ITENS: dict[str, str] = {
    "comprovante": "Ver Comprovante de Matrícula",
    "comprovante_ferias": "Ver Comprovante de Matrícula para Turmas de Férias",
    "comprovante_suplementar": "Ver Comprovante de Matrícula para Turmas Suplementares",
    "orientacoes": "Ver Orientações de Matrícula",
    "resultado": "Ver Resultado do Processamento",
    "plano": "Meu Plano de Matrículas",
    "proximo_semestre": "Consultar Turmas do Próx. Semestre",
}
#: tipo de comprovante -> chave em ``ITENS``.
TIPOS_COMPROVANTE = {
    "regular": "comprovante",
    "ferias": "comprovante_ferias",
    "suplementar": "comprovante_suplementar",
}
_ITEM_ESCRITA_RE = re.compile(
    r"^\s*(realizar|confirmar|solicitar|cancelar|trancar|excluir|alterar)", re.IGNORECASE
)


def _conferir_item_leitura(texto: str) -> None:
    """Defesa extra: este módulo só abre itens de VISUALIZAÇÃO do menu de matrícula."""
    if _ITEM_ESCRITA_RE.match(texto):
        raise SigaaError(f"'{texto}' altera dados no SIGAA e está fora do escopo.")


# --------------------------------------------------------------------------- modelos


@dataclass
class Autenticacao:
    """Rodapé do comprovante: dados para verificar a autenticidade no SIGAA."""

    numero_documento: str | None = None
    codigo_verificacao: str | None = None
    data_emissao: str | None = None
    url_verificacao: str | None = None


@dataclass
class TurmaComprovante:
    codigo: str | None
    componente: str
    carga_horaria: str | None = None  # ex.: "80h"
    turma: str | None = None  # ex.: "01"
    local: str | None = None
    situacao: str | None = None  # ex.: "DEFERIDA", "INDEFERIDA", "MATRICULADA"
    horarios: list[str] = field(default_factory=list)  # ex.: ["Qui 13:50-16:20"]


@dataclass
class ComprovanteMatricula:
    tipo: str  # "regular", "ferias" ou "suplementar"
    numero: str | None = None
    periodo: str | None = None
    emitido_em: str | None = None
    # curso, status e tipo do vínculo (o comprovante também mostra nome e matrícula)
    discente: dict[str, str] = field(default_factory=dict)
    turmas: list[TurmaComprovante] = field(default_factory=list)
    autenticacao: Autenticacao | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ResultadoTurma:
    """Resultado do processamento de uma turma solicitada (só dados do próprio estudante)."""

    codigo: str | None
    componente: str
    turma: str | None = None
    situacao: str | None = None  # no comprovante: "DEFERIDA", "INDEFERIDA"...
    deferida: bool | None = None
    horario: str | None = None  # ex.: "6T1234 (05/08/2026 - 16/12/2026)"
    capacidade: int | None = None
    situacao_no_processamento: str | None = None  # ex.: "MATRICULADO"
    posicao: int | None = None  # posição do estudante na lista do processamento
    total_processados: int | None = None  # alunos na mesma lista (grupo)
    grupo: str | None = None  # ex.: "OUTROS" (grupo de vagas da lista)
    prioridade: str | None = None  # ex.: "II"
    prioridade_descricao: str | None = None  # ex.: "Aluno Pré-concluinte"
    vagas_reservadas: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ResultadoProcessamento:
    numero: str | None = None
    periodo: str | None = None
    turmas: list[ResultadoTurma] = field(default_factory=list)
    deferidas: int = 0
    indeferidas: int = 0
    outras: int = 0
    mensagens: list[str] = field(default_factory=list)


@dataclass
class SolicitacaoAnalisada:
    codigo: str | None
    componente: str
    turma: str | None = None
    situacao: str | None = None  # situação da solicitação (ex.: "SUBMETIDA")
    resultado: str | None = None  # última coluna (ex.: "DEFERIDA")
    submetida_em: str | None = None
    analisada_em: str | None = None
    analisada_por: str | None = None
    observacao: str | None = None


@dataclass
class OrientacoesMatricula:
    solicitacoes: list[SolicitacaoAnalisada] = field(default_factory=list)
    orientacao_geral: str | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ItemPlano:
    secao: str | None  # ex.: "Solicitações de Matrícula"
    codigo: str | None
    componente: str
    turma: str | None = None
    cadastrada_em: str | None = None
    situacao_solicitacao: str | None = None  # ex.: "SUBMETIDA"
    situacao: str | None = None  # ex.: "DEFERIDA", "MATRICULADO"
    analisada_em: str | None = None
    analisada_por: str | None = None
    docentes: str | None = None


@dataclass
class PlanoMatriculas:
    periodo: str | None = None
    discente: dict[str, str] = field(default_factory=dict)
    itens: list[ItemPlano] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class TurmaOfertada:
    codigo: str | None
    componente: str
    turma: str | None = None
    docente: str | None = None
    horario: str | None = None
    vagas: str | None = None
    local: str | None = None
    secao: str | None = None
    # todas as colunas da linha, pelo cabeçalho da tabela (para colunas não previstas)
    colunas: dict[str, str] = field(default_factory=dict)


@dataclass
class TurmasProximoSemestre:
    periodo: str | None = None
    turmas: list[TurmaOfertada] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ComprovanteBaixado:
    tipo: str
    caminho: str
    tamanho: int
    mime: str
    numero: str | None = None
    periodo: str | None = None
    autenticacao: Autenticacao | None = None


# --------------------------------------------------------------------------- helpers


def _vazio(v: str | None) -> str | None:
    v = clean(v)
    return None if v in {"", "-", "--", "---"} else v


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).casefold()


def mensagens_pagina(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, incluindo os alertas "Ops!" do portal beta com lista interna.

    No portal real o alerta é ``div.alert-danger > div.conteudo > p "Ops!" + ul > li``;
    ``parsers.extract_messages`` (núcleo) pula o ``div`` por ter ``li`` e não lê esses ``li``
    (não estão em ``ul.erros``). Aqui cada ``li`` vira "Ops! <texto>".
    """
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = extract_messages(soup)
    for div in soup.select("#painel-mensagens div.alert-danger"):
        itens = [clean(li.get_text(" ")) for li in div.find_all("li")]
        for t in itens:
            t = f"Ops! {t}" if t and not t.casefold().startswith("ops") else t
            if t and t not in msgs and not any(t.endswith(m) or m.endswith(t) for m in msgs):
                msgs.append(t)
    return msgs


_COMPONENTE_RE = re.compile(
    r"^(?P<codigo>[A-Z]{2,8}\d{2,6}[A-Z]?)\s+-\s+(?P<nome>.+?)(?:\s+-\s+(?P<ch>\d+\s*h))?$"
)


def separar_componente(texto: str | None) -> tuple[str | None, str, str | None]:
    """'DIN00001 - Disciplina Exemplo - 80h' -> ('DIN00001', 'Disciplina Exemplo', '80h')."""
    t = clean(texto)
    m = _COMPONENTE_RE.match(t)
    if not m:
        return None, t, None
    ch = m.group("ch")
    return m.group("codigo"), m.group("nome").strip(), ch.replace(" ", "") if ch else None


def _turma(texto: str | None) -> str | None:
    """'Turma 01' -> '01'."""
    t = _vazio(texto)
    return re.sub(r"^turma\s+", "", t, flags=re.IGNORECASE) if t else None


def _dados_discente(soup: BeautifulSoup) -> tuple[dict[str, str], str | None]:
    """``table.visualizacao`` (Matrícula, Discente, Curso, Status, Tipo).

    Devolve só curso/status/tipo (o nome e a matrícula ficam de fora) e, à parte, a
    matrícula, usada apenas para achar a linha do próprio estudante no processamento.
    """
    dados: dict[str, str] = {}
    matricula = None
    tabela = soup.select_one("table.visualizacao")
    if tabela is None:
        return dados, None
    for th in tabela.find_all("th"):
        rotulo = clean(th.get_text(" ")).rstrip(":").strip().casefold()
        td = th.find_next_sibling("td")
        valor = _vazio(td.get_text(" ")) if td else None
        if not valor:
            continue
        if rotulo == "matrícula":
            matricula = valor
        elif rotulo in {"curso", "status", "tipo"}:
            dados[rotulo] = valor
    return dados, matricula


def _cabecalho(tabela: Tag) -> list[str]:
    thead = tabela.find("thead")
    tr = thead.find("tr") if thead else None
    if tr is None:
        tr = next((t for t in tabela.find_all("tr") if t.find("th")), None)
    if tr is None:
        return []
    return [clean(c.get_text(" ")) for c in tr.find_all(["th", "td"], recursive=False)]


def _coluna(cabecalho: list[str], *nomes: str) -> int | None:
    """Índice da primeira coluna cujo cabeçalho começa com um dos ``nomes`` (sem acento)."""
    cab = [_sem_acento(c) for c in cabecalho]
    for nome in nomes:
        alvo = _sem_acento(nome)
        for i, c in enumerate(cab):
            if c.startswith(alvo):
                return i
    return None


def _celula(tds: list[Tag], i: int | None) -> Tag | None:
    return tds[i] if i is not None and i < len(tds) else None


def _texto(td: Tag | None) -> str | None:
    return _vazio(td.get_text(" ")) if td is not None else None


def _sem_dados(soup: BeautifulSoup, oque: str) -> list[str]:
    """Página sem o conteúdo esperado: devolve as mensagens do SIGAA (estado válido, ex.:
    fora do período) ou lança ``SigaaError`` se não houver nenhuma (layout mudou)."""
    msgs = mensagens_pagina(soup)
    if msgs:
        return msgs
    raise SigaaError(f"{oque} não encontrado na resposta do SIGAA (o layout do SIGAA mudou?).")


# --------------------------------------------------------------------------- comprovante

_NUMERO_RE = re.compile(r"N\s*[°ºo.]\s*(\d+)", re.IGNORECASE)
_ELEM_RE = re.compile(
    r"getElementById\(\s*'(?P<id>[^']+)'\s*\)\s*;?\s*if\s*\(\s*elem\s*\)\s*\{\s*"
    r"elem\.innerHTML\s*=\s*'(?P<valor>[^']*)'",
)
_HORA_RE = re.compile(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})")


def _horarios_grade(soup: BeautifulSoup) -> dict[str, list[str]]:
    """Grade ``table.formulario`` do comprovante -> {código: ["Qui 13:50-16:20", ...]}.

    As células (``span#<dia>_<slot>``) vêm com "---" e são preenchidas por JavaScript
    (``elem.innerHTML = 'DIN00001'``); lemos essas atribuições e também células já
    preenchidas no HTML. Horários seguidos do mesmo componente no mesmo dia são unidos.
    """
    preenchido = {m.group("id"): clean(m.group("valor")) for m in _ELEM_RE.finditer(str(soup))}
    tabela = None
    for t in soup.select("table.formulario"):
        if _HORA_RE.search(t.get_text(" ")) and t.find("span", id=True):
            tabela = t
            break
    if tabela is None:
        return {}
    linhas = tabela.find_all("tr")
    dias: list[str] = []
    # (código, dia) -> [(índice da linha, início, fim)]
    slots: dict[tuple[str, str], list[tuple[int, str, str]]] = {}
    for i, tr in enumerate(linhas):
        tds = tr.find_all("td", recursive=False)
        if not dias and "titulo" in (tr.get("class") or []):
            dias = [clean(td.get_text(" ")) for td in tds]
            continue
        if not tds:
            continue
        m = _HORA_RE.search(tds[0].get_text(" "))
        if not m:
            continue
        for j, td in enumerate(tds[1:], start=1):
            span = td.find("span")
            valor = preenchido.get(span.get("id")) if span is not None else None
            valor = _vazio(valor if valor is not None else td.get_text(" "))
            if not valor:
                continue
            dia = dias[j] if j < len(dias) else str(j)
            for codigo in re.split(r"[\s,/]+", valor):
                if codigo:
                    slots.setdefault((codigo, dia), []).append((i, m.group(1), m.group(2)))
    ordem_dias = {d: k for k, d in enumerate(dias)}
    out: dict[str, list[tuple[int, str]]] = {}
    for (codigo, dia), lista in slots.items():
        lista.sort()
        blocos: list[list[Any]] = []
        for i, ini, fim in lista:
            if blocos and blocos[-1][0] == i - 1:
                blocos[-1][0], blocos[-1][2] = i, fim
            else:
                blocos.append([i, ini, fim])
        for _, ini, fim in blocos:
            out.setdefault(codigo, []).append((ordem_dias.get(dia, 99), f"{dia} {ini}-{fim}"))
    return {c: [t for _, t in sorted(v)] for c, v in out.items()}


def _autenticacao_comprovante(soup: BeautifulSoup) -> Autenticacao | None:
    """Rodapé: "Data de Emissão:", "Número do Documento:", "Código de Verificação:"."""
    texto = clean(soup.get_text(" "))

    def achar(rx: str) -> str | None:
        m = re.search(rx, texto, re.IGNORECASE)
        return m.group(1) if m else None

    aut = Autenticacao(
        numero_documento=achar(r"n[úu]mero do documento\s*:?\s*(\d+)"),
        codigo_verificacao=achar(r"c[óo]digo de verifica[çc][ãa]o\s*:?\s*([0-9A-Za-z]+)"),
        data_emissao=achar(r"data de emiss[ãa]o\s*:?\s*(\d{2}/\d{2}/\d{4})"),
        url_verificacao=achar(r"autenticidade deste documento acesse\s+(https?://[^\s,]+)"),
    )
    return aut if any(vars(aut).values()) else None


def _titulo_comprovante(soup: BeautifulSoup) -> Tag | None:
    for h in soup.find_all(["h3", "h2"]):
        if "comprovante" in clean(h.get_text(" ")).casefold():
            return h
    return None


def _tabela_turmas_comprovante(soup: BeautifulSoup) -> Tag | None:
    for t in soup.select("table.listagem"):
        cab = _cabecalho(t)
        if _coluna(cab, "componente") is not None and _coluna(cab, "situa") is not None:
            return t
    return None


def parse_comprovante(html: str, tipo: str = "regular") -> ComprovanteMatricula:
    """Página de impressão "Comprovante de Solicitação de Matrícula" (ou o portal com
    "Ops!" quando não há comprovante)."""
    soup = soup_of(html)
    titulo = _titulo_comprovante(soup)
    tabela = _tabela_turmas_comprovante(soup)
    res = ComprovanteMatricula(tipo=tipo)
    if titulo is None and tabela is None:
        res.mensagens = _sem_dados(soup, "Comprovante de matrícula")
        return res
    res.mensagens = mensagens_pagina(soup)
    if titulo is not None and (m := _NUMERO_RE.search(titulo.get_text(" "))):
        res.numero = m.group(1)
    for h in soup.find_all(["h4", "h3"]):
        if (t := clean(h.get_text(" "))).casefold().startswith("período"):
            res.periodo = normalizar_periodo(t)
            break
    if (data := soup.select_one(".dataAtual")) is not None:
        m = re.search(r"\d{2}/\d{2}/\d{4}(?:\s+\d{2}:\d{2})?", data.get_text(" "))
        res.emitido_em = clean(m.group(0)) if m else None
    res.discente, _ = _dados_discente(soup)
    res.autenticacao = _autenticacao_comprovante(soup)
    horarios = _horarios_grade(soup)
    if tabela is None:
        return res
    cab = _cabecalho(tabela)
    i_comp, i_turma = _coluna(cab, "componente"), _coluna(cab, "turma")
    i_local, i_sit = _coluna(cab, "local"), _coluna(cab, "situa")
    for tr in tabela.select("tbody tr") or tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2 or _celula(tds, i_comp) is None:
            continue
        codigo, nome, ch = separar_componente(_celula(tds, i_comp).get_text(" "))
        if not nome:
            continue
        res.turmas.append(
            TurmaComprovante(
                codigo=codigo,
                componente=nome,
                carga_horaria=ch,
                turma=_turma(_texto(_celula(tds, i_turma))),
                local=_texto(_celula(tds, i_local)),
                situacao=_texto(_celula(tds, i_sit)),
                horarios=horarios.get(codigo or "", []),
            )
        )
    return res


def links_processamento(html: str) -> dict[str, str]:
    """{código do componente: URL de ``/sigaa/relatorioProcessamento?idTurma=N``} do
    comprovante (links ``window.open(...)`` na coluna Situação)."""
    soup = soup_of(html)
    tabela = _tabela_turmas_comprovante(soup)
    out: dict[str, str] = {}
    if tabela is None:
        return out
    for tr in tabela.find_all("tr"):
        a = tr.find("a", onclick=re.compile(r"relatorioProcessamento"))
        td = tr.find("td")
        if a is None or td is None:
            continue
        m = re.search(r"'(/sigaa/relatorioProcessamento\?[^']+)'", a.get("onclick", ""))
        codigo, _, _ = separar_componente(td.get_text(" "))
        if m and codigo:
            out[codigo] = m.group(1)
    return out


# --------------------------------------------------------------------------- processamento

_PRIORIDADE_RE = re.compile(r"^\s*(I{1,3}\*?|IV\*?|V\*?|VI\*?)\s+-\s+(.+?)\s*$")


def _info_turma_relatorio(soup: BeautifulSoup) -> dict[str, str]:
    """Pares "Componente Curricular"/"Turma"/"Horário"/"Capacidade" (``td`` + ``td``)."""
    info: dict[str, str] = {}
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) == 2 and not tds[0].find("table"):
            k, v = clean(tds[0].get_text(" ")), clean(tds[1].get_text(" "))
            if k and len(k) < 40 and k not in info:
                info[k] = v
    return info


def _legenda_prioridades(soup: BeautifulSoup) -> dict[str, str]:
    for h in soup.find_all("h2"):
        if "prioridade" in clean(h.get_text(" ")).casefold():
            bloco = h.find_parent("td") or h.parent
            out: dict[str, str] = {}
            texto = clean(bloco.get_text(" "))
            # cada item: "II - Aluno Pré-concluinte" (separados por <br/>)
            for parte in re.split(r"(?=\b(?:I{1,3}\*?|IV|V|VI)\s+-\s)", texto):
                if m := _PRIORIDADE_RE.match(parte.split("§")[0]):
                    out[m.group(1)] = clean(m.group(2))
            return out
    return {}


def parse_relatorio_processamento(html: str, matricula: str | None) -> dict[str, Any]:
    """``/sigaa/relatorioProcessamento?idTurma=N``: dados da turma e a linha do próprio
    estudante (pela ``matricula``). Linhas de outros alunos são contadas, nunca devolvidas."""
    soup = soup_of(html)
    if soup.find(string=re.compile(r"Resultado\s+do\s+Processamento", re.IGNORECASE)) is None:
        msgs = _sem_dados(soup, "Resultado do processamento da turma")
        return {"mensagens": msgs}
    info = _info_turma_relatorio(soup)
    res: dict[str, Any] = {"mensagens": mensagens_pagina(soup)}
    res["horario"] = _vazio(info.get("Horário"))
    cap = re.search(r"\d+", info.get("Capacidade", ""))
    res["capacidade"] = int(cap.group(0)) if cap else None
    reservas = soup.select_one("table.reservas")
    if reservas is not None:
        cab = [clean(th.get_text(" ")) for th in reservas.find_all("th")]
        for tr in reservas.find_all("tr"):
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            if tds and tds[0].casefold() == "total":
                res["vagas_reservadas"] = {
                    k: v for k, v in zip(cab[1:], tds[1:], strict=False) if k and v
                }
    legenda = _legenda_prioridades(soup)
    alvo = clean(matricula) if matricula else None
    for tabela in soup.find_all("table"):
        if tabela.find("table") is not None:
            continue  # tabela de layout que contém outras
        cab = _cabecalho(tabela)
        i_mat = _coluna(cab, "matr")
        if i_mat is None:
            continue
        i_no, i_sit, i_pri = _coluna(cab, "#"), _coluna(cab, "situa"), _coluna(cab, "prior")
        linhas = [
            tds
            for tr in tabela.find_all("tr")
            if len(tds := tr.find_all("td", recursive=False)) > i_mat
        ]
        for pos, tds in enumerate(linhas, start=1):
            if alvo is None or clean(tds[i_mat].get_text(" ")) != alvo:
                continue
            no = _texto(_celula(tds, i_no))
            prioridade = _texto(_celula(tds, i_pri))
            cap_tab = tabela.find("caption")
            res.update(
                posicao=int(no) if no and no.isdigit() else pos,
                total_processados=len(linhas),
                grupo=_vazio(cap_tab.get_text(" ")) if cap_tab else None,
                situacao_no_processamento=_texto(_celula(tds, i_sit)),
                prioridade=prioridade,
                prioridade_descricao=legenda.get(prioridade or ""),
            )
            return res
    return res


def _deferida(situacao: str | None) -> bool | None:
    s = _sem_acento(situacao or "")
    if not s:
        return None
    if s.startswith(("indefer", "negad", "cancel", "excluid", "rejeit")):
        return False
    if s.startswith(("defer", "matricul", "aprovad", "aceit")):
        return True
    return None


_RELATORIO_INDISPONIVEL = "Relatório do processamento desta turma indisponível no SIGAA."


def montar_resultado(
    comprovante_html: str, relatorios: dict[str, str | None] | None = None
) -> ResultadoProcessamento:
    """Junta o comprovante ("Ver Resultado do Processamento") com o relatório de cada turma
    (``relatorios``: {código: HTML de ``relatorioProcessamento``, ou ``None`` se o SIGAA
    não o devolveu}). Um relatório ausente ou ilegível vira mensagem só naquela turma."""
    comp = parse_comprovante(comprovante_html)
    _, matricula = _dados_discente(soup_of(comprovante_html))
    res = ResultadoProcessamento(numero=comp.numero, periodo=comp.periodo, mensagens=comp.mensagens)
    for t in comp.turmas:
        rt = ResultadoTurma(
            codigo=t.codigo,
            componente=t.componente,
            turma=t.turma,
            situacao=t.situacao,
            deferida=_deferida(t.situacao),
        )
        if relatorios and t.codigo in relatorios:
            html = relatorios[t.codigo]
            try:
                det = parse_relatorio_processamento(html, matricula) if html else None
            except SigaaError:
                det = None
            if det is None:
                rt.mensagens = [_RELATORIO_INDISPONIVEL]
            else:
                for k, v in det.items():
                    setattr(rt, k, v)
        res.turmas.append(rt)
        if rt.deferida is True:
            res.deferidas += 1
        elif rt.deferida is False:
            res.indeferidas += 1
        else:
            res.outras += 1
    return res


# --------------------------------------------------------------------------- orientações


def _secao_por_titulo(soup: BeautifulSoup, titulo: str) -> Tag | None:
    alvo = _sem_acento(titulo)
    for h in soup.find_all(["h3", "h4", "h2"]):
        if alvo in _sem_acento(clean(h.get_text(" "))):
            return h.find_parent("div", class_="box-secao") or h.parent
    return None


def parse_orientacoes(html: str) -> OrientacoesMatricula:
    """ "Ver Orientações de Matrícula" (``turmas_analisadas.jsf``)."""
    soup = soup_of(html)
    res = OrientacoesMatricula()
    secao = _secao_por_titulo(soup, "Solicitações de matrícula analisadas")
    tabela = None
    for t in ([secao] if secao else []) + [soup]:
        for cand in t.select("table.listagem"):
            if _coluna(_cabecalho(cand), "componente") is not None:
                tabela = cand
                break
        if tabela is not None:
            break
    geral = _secao_por_titulo(soup, "Orientação geral de matrícula")
    if tabela is None and geral is None:
        res.mensagens = _sem_dados(soup, "Orientações de matrícula")
        return res
    res.mensagens = mensagens_pagina(soup)
    if geral is not None:
        for t in geral.select(".titulo, h3"):
            t.extract()
        res.orientacao_geral = clean_multiline(geral) or None
    if tabela is None:
        return res
    cab = _cabecalho(tabela)
    i_comp = _coluna(cab, "componente")
    i_sit, i_sub = _coluna(cab, "situa"), _coluna(cab, "submetida")
    i_an_em, i_an_por = _coluna(cab, "analisada em"), _coluna(cab, "analisada por")
    # última coluna sem título: resultado da solicitação (ex.: "DEFERIDA")
    i_res = len(cab) - 1 if len(cab) > 1 and not cab[-1] else None
    for tr in tabela.select("tbody tr") or tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        comp_td = _celula(tds, i_comp)
        codigo, nome, _ = separar_componente(comp_td.get_text(" ") if comp_td else "")
        if len(tds) < 3 or not codigo:
            # linha de observação (orientação negativa) da solicitação anterior
            obs = _vazio(tr.get_text(" "))
            if obs and res.solicitacoes:
                ant = res.solicitacoes[-1]
                ant.observacao = f"{ant.observacao}\n{obs}" if ant.observacao else obs
            continue
        turma_td = next((td for td in tds if td.find("a", title=_TITULO_TURMA_RE)), None)
        res.solicitacoes.append(
            SolicitacaoAnalisada(
                codigo=codigo,
                componente=nome,
                turma=_turma(_texto(turma_td if turma_td is not None else tds[0])),
                situacao=_texto(_celula(tds, i_sit)),
                submetida_em=_texto(_celula(tds, i_sub)),
                analisada_em=_texto(_celula(tds, i_an_em)),
                analisada_por=_texto(_celula(tds, i_an_por)),
                resultado=_texto(_celula(tds, i_res)),
            )
        )
    return res


# --------------------------------------------------------------------------- plano

_TITULO_TURMA_RE = re.compile("turma", re.IGNORECASE)
_USUARIO_RE = re.compile(r"\(\s*Usu[áa]rio\s*:[^)]*\)", re.IGNORECASE)


def parse_plano(html: str) -> PlanoMatriculas:
    """ "Meu Plano de Matrículas" (``plano_matricula/plano.jsf``), só visualização."""
    soup = soup_of(html)
    res = PlanoMatriculas()
    tabela = None
    for t in soup.select("table.listagem"):
        cab = _cabecalho(t)
        if _coluna(cab, "componente") is not None and _coluna(cab, "cadastrada") is not None:
            tabela = t
            break
    if tabela is None:
        res.mensagens = _sem_dados(soup, "Plano de matrícula")
        return res
    res.mensagens = mensagens_pagina(soup)
    for h in soup.find_all(["h2", "caption"]):
        if "plano de matr" in _sem_acento(clean(h.get_text(" "))) and (
            p := normalizar_periodo(h.get_text(" "))
        ):
            res.periodo = p
            break
    res.discente, _ = _dados_discente(soup)
    cab = _cabecalho(tabela)
    i_turma, i_comp = _coluna(cab, "turma"), _coluna(cab, "componente")
    i_cad, i_sit = _coluna(cab, "cadastrada"), _coluna(cab, "situa")
    i_an_em, i_an_por = _coluna(cab, "analisada em"), _coluna(cab, "analisada por")
    secao = None
    for tr in tabela.select("tbody tr") or tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        if len(tds) == 1 and "subFormulario" in (tds[0].get("class") or []):
            secao = _vazio(tds[0].get_text(" "))
            continue
        textos = [clean(td.get_text(" ")) for td in tds]
        if any(t.casefold().startswith("docente") for t in textos[:2]):
            if res.itens:
                k = next(i for i, t in enumerate(textos) if t.casefold().startswith("docente"))
                resto = " ".join(textos[k:])
                resto = re.sub(r"^docente\(?s?\)?\s*:?", "", resto, flags=re.IGNORECASE)
                res.itens[-1].docentes = _vazio(_USUARIO_RE.sub("", resto))
            continue
        comp_td = _celula(tds, i_comp)
        codigo, nome, _ = separar_componente(comp_td.get_text(" ") if comp_td else "")
        if not nome:
            continue
        sit_td = _celula(tds, i_sit)
        sit_solic = situacao = None
        if sit_td is not None:
            span = sit_td.select_one(".statusProcessamento")
            if span is not None:
                sit_solic = _vazio(span.get_text(" "))
                span.extract()
            situacao = _vazio(sit_td.get_text(" "))
        res.itens.append(
            ItemPlano(
                secao=secao,
                codigo=codigo,
                componente=nome,
                turma=_turma(_texto(_celula(tds, i_turma))),
                cadastrada_em=_texto(_celula(tds, i_cad)),
                situacao_solicitacao=sit_solic,
                situacao=situacao,
                analisada_em=_texto(_celula(tds, i_an_em)),
                analisada_por=_texto(_celula(tds, i_an_por)),
            )
        )
    return res


# --------------------------------------------------------------------------- próx. semestre


def parse_turmas_proximo_semestre(html: str) -> TurmasProximoSemestre:
    """ "Consultar Turmas do Próx. Semestre". Sem solicitações da coordenação o SIGAA volta
    ao portal com "Ops! A coordenação de curso ainda não realizou nenhuma solicitação de
    turma para AAAA.P". As colunas são lidas pelo cabeçalho (layout com dados não
    validado no SIGAA real; veja ``docs/features/matricula.md``)."""
    soup = soup_of(html)
    res = TurmasProximoSemestre()
    tabela = None
    for t in soup.select("table.listagem, table.listing, table.tabelaRelatorio"):
        cab = _cabecalho(t)
        if _coluna(cab, "componente", "disciplina", "código") is not None:
            tabela = t
            break
    if tabela is None:
        res.mensagens = _sem_dados(soup, "Lista de turmas do próximo semestre")
        for m in res.mensagens:
            if p := normalizar_periodo(m):
                res.periodo = p
        return res
    res.mensagens = mensagens_pagina(soup)
    for n in [tabela.find("caption"), *soup.find_all(["h2", "h3", "h4"])]:
        if n is not None and (p := normalizar_periodo(n.get_text(" "))):
            res.periodo = p
            break
    cab = _cabecalho(tabela)
    i_cod = _coluna(cab, "código", "codigo")
    i_comp = _coluna(cab, "componente", "disciplina", "nome")
    i_turma, i_doc = _coluna(cab, "turma"), _coluna(cab, "docente", "professor")
    i_hor, i_vag = _coluna(cab, "horário", "horario"), _coluna(cab, "vagas", "capacidade")
    i_local = _coluna(cab, "local")
    secao = None
    corpo = tabela.find("tbody") or tabela
    for tr in corpo.find_all("tr"):
        if tr.find_parent("thead"):
            continue
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        if len(tds) == 1:
            secao = _vazio(tds[0].get_text(" "))
            continue
        colunas = {
            c: v
            for c, td in zip(cab, tds, strict=False)
            if c and (v := _vazio(td.get_text(" "))) is not None
        }
        comp_txt = _texto(_celula(tds, i_comp)) or ""
        codigo, nome, _ = separar_componente(comp_txt)
        if i_cod is not None and i_cod != i_comp:
            codigo = _texto(_celula(tds, i_cod)) or codigo
        if not nome and not codigo:
            continue
        res.turmas.append(
            TurmaOfertada(
                codigo=codigo,
                componente=nome or (codigo or ""),
                turma=_turma(_texto(_celula(tds, i_turma))),
                docente=_texto(_celula(tds, i_doc)),
                horario=_texto(_celula(tds, i_hor)),
                vagas=_texto(_celula(tds, i_vag)),
                local=_texto(_celula(tds, i_local)),
                secao=secao,
                colunas=colunas,
            )
        )
    return res


def filtrar_turmas(res: TurmasProximoSemestre, componente: str | None) -> TurmasProximoSemestre:
    """Filtra por código ou trecho do nome do componente (sem diferenciar acentos)."""
    if not componente or not componente.strip():
        return res
    alvo = _sem_acento(clean(componente))
    turmas = [
        t
        for t in res.turmas
        if alvo == _sem_acento(t.codigo or "") or alvo in _sem_acento(t.componente)
    ]
    return TurmasProximoSemestre(periodo=res.periodo, turmas=turmas, mensagens=res.mensagens)


# --------------------------------------------------------------------------- navegação


async def _abrir_item(nav: Navegador, chave: str) -> httpx.Response:
    """Portal → item do menu (link ``jsfcljs`` pelo texto exato)."""
    texto = ITENS[chave]
    _conferir_item_leitura(texto)
    portal = await nav.portal()
    return await nav.clicar(portal, texto)


async def html_item(client: SigaaClient, chave: str) -> str:
    async with client.navegar() as nav:
        return (await _abrir_item(nav, chave)).text


async def resultado_processamento(client: SigaaClient) -> ResultadoProcessamento:
    """ "Ver Resultado do Processamento" + um GET por turma em ``relatorioProcessamento``."""
    async with client.navegar() as nav:
        comp = await _abrir_item(nav, "resultado")
        relatorios: dict[str, str | None] = {}
        for codigo, url in links_processamento(comp.text).items():
            try:
                relatorios[codigo] = (await nav.get(url)).text
            except httpx.HTTPStatusError:
                relatorios[codigo] = None
    return montar_resultado(comp.text, relatorios)


def _html_autonomo(html: bytes, base: str, charset: str | None) -> bytes:
    """HTML salvo que abre fora do SIGAA: ``<meta charset>`` e ``<base href>``."""
    tags = b""
    if charset and not re.search(rb"<meta[^>]+charset", html, re.IGNORECASE):
        tags += f'<meta charset="{charset}">'.encode("ascii")
    if not re.search(rb"<base\b", html, re.IGNORECASE):
        tags += f'<base href="{base}">'.encode("ascii")
    if m := re.search(rb"<head\b[^>]*>", html, re.IGNORECASE):
        return html[: m.end()] + tags + html[m.end() :]
    return tags + html


async def baixar_comprovante(
    client: SigaaClient, tipo: str = "regular", pasta: str | None = None
) -> ComprovanteBaixado:
    """Abre o comprovante e salva (PDF, se o SIGAA mandar arquivo; senão o HTML imprimível)."""
    if tipo not in TIPOS_COMPROVANTE:
        raise SigaaError(
            f"Tipo de comprovante inválido: '{tipo}'. Use regular, ferias ou suplementar."
        )
    async with client.navegar() as nav:
        r = await _abrir_item(nav, TIPOS_COMPROVANTE[tipo])
    mime = mime_de(r)
    conteudo = r.content
    numero = periodo = None
    autenticacao = None
    if eh_html(r) and not eh_anexo(r):
        comp = parse_comprovante(r.text, tipo)
        if not comp.turmas and comp.numero is None:
            msgs = " | ".join(comp.mensagens) or "resposta inesperada"
            raise SigaaError(f"O SIGAA não emitiu o comprovante de matrícula ({tipo}): {msgs}")
        numero, periodo, autenticacao = comp.numero, comp.periodo, comp.autenticacao
        url = httpx.URL(str(r.url))
        conteudo = _html_autonomo(conteudo, f"{url.scheme}://{url.host}/", r.charset_encoding)
        mime = "text/html"
    ext = extensao_de(r, mime)
    sufixo = "" if tipo == "regular" else f"_{tipo}"
    nome = f"comprovante_matricula{sufixo}_{periodo or f'{date.today():%Y-%m-%d}'}{ext}"
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "matricula"), nome, conteudo)
    return ComprovanteBaixado(
        tipo=tipo,
        caminho=str(caminho),
        tamanho=len(conteudo),
        mime=mime,
        numero=numero,
        periodo=periodo,
        autenticacao=autenticacao,
    )


# --------------------------------------------------------------------------- ferramentas


async def _comprovante(tipo: str, atualizar: bool) -> ComprovanteMatricula:
    async def f():
        html = await html_item(get_client(), TIPOS_COMPROVANTE[tipo])
        return parse_comprovante(html, tipo)

    return await cached(f"matricula:comprovante:{tipo}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def comprovante_matricula(periodo: str | None = None, atualizar: bool = False) -> Any:
    """Comprovante de matrícula do período atual (Ensino > Matrícula On-Line > Ver
    Comprovante de Matrícula). Somente consulta.

    Retorna número do comprovante, período, data de emissão, curso/status/tipo do vínculo,
    as turmas (código, componente, carga horária, turma, local, situação como DEFERIDA e
    horários por dia, ex.: "Qui 13:50-16:20") e o código de verificação do documento. Sem
    comprovante (fora do período de matrícula), ``turmas`` vem vazio com a mensagem do SIGAA.

    Args:
        periodo: período esperado (ex.: "2026.2"). O SIGAA só mostra o comprovante do
            período de matrícula vigente; se for outro, ``turmas`` vem vazio com um aviso.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    per = None
    if periodo and periodo.strip():
        per = normalizar_periodo(periodo)
        if per is None:
            raise SigaaError(f"Período inválido: '{periodo}'. Use o formato AAAA.P (ex.: 2026.2).")
    comp = await _comprovante("regular", atualizar)
    if per and comp.periodo and comp.periodo != per:
        aviso = (
            f"O SIGAA só exibe o comprovante do período {comp.periodo}; não há comprovante "
            f"de {per} disponível por esta consulta."
        )
        return to_dict(ComprovanteMatricula(tipo="regular", periodo=per, mensagens=[aviso]))
    return to_dict(comp)


@ferramenta(SOMENTE_LEITURA)
async def comprovante_matricula_ferias(atualizar: bool = False) -> Any:
    """Comprovante de matrícula em turmas de férias (Ensino > Matrícula On-Line > Ver
    Comprovante de Matrícula para Turmas de Férias). Somente consulta.

    Mesmo formato de ``comprovante_matricula``. Sem matrícula em turmas de férias,
    ``turmas`` vem vazio com a mensagem do SIGAA ("Ops! O discente selecionado não possui
    matrículas em componentes do período de férias vigente.").

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    return to_dict(await _comprovante("ferias", atualizar))


@ferramenta(SOMENTE_LEITURA)
async def comprovante_matricula_suplementar(atualizar: bool = False) -> Any:
    """Comprovante de matrícula em turmas do período suplementar (Ensino > Matrícula
    On-Line > Ver Comprovante de Matrícula para Turmas Suplementares). Somente consulta.

    Mesmo formato de ``comprovante_matricula``; sem matrícula no período suplementar,
    ``turmas`` vem vazio com a mensagem do SIGAA.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    return to_dict(await _comprovante("suplementar", atualizar))


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_comprovante_matricula(pasta: str | None = None, tipo: str = "regular") -> Any:
    """Salva localmente o comprovante de matrícula (Ensino > Matrícula On-Line > Ver
    Comprovante de Matrícula). Não altera nada no SIGAA.

    O comprovante do SIGAA é uma página de impressão: é salvo como ``.html`` (abra no
    navegador e imprima/salve em PDF); se o SIGAA devolver um PDF, salva o PDF. Nome:
    ``comprovante_matricula_<período>.html``, sem sobrescrever (acrescenta (1), (2)...).
    Retorna caminho, tamanho, mime, número, período e o código de verificação.

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/matricula``
            (``~/Downloads/sigaa/matricula``).
        tipo: "regular" (padrão), "ferias" (turmas de férias) ou "suplementar".
    """
    return to_dict(await baixar_comprovante(get_client(), tipo, pasta))


@ferramenta(SOMENTE_LEITURA)
async def orientacoes_matricula(atualizar: bool = False) -> Any:
    """Orientações de matrícula (Ensino > Matrícula On-Line > Ver Orientações de
    Matrícula). Somente consulta.

    Retorna as solicitações de matrícula analisadas (código, componente, turma, situação
    da solicitação, resultado como DEFERIDA, submetida em, analisada em/por e a observação
    da coordenação, quando houver) e o texto da "Orientação geral de matrícula".

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(parse_orientacoes(await html_item(get_client(), "orientacoes")))

    return await cached("matricula:orientacoes", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def resultado_processamento_matricula(atualizar: bool = False) -> Any:
    """Resultado do processamento da matrícula (Ensino > Matrícula On-Line > Ver Resultado
    do Processamento). Somente consulta.

    Para cada turma solicitada: situação (DEFERIDA/INDEFERIDA...), ``deferida``
    (true/false/null), horário, capacidade, a situação do estudante no processamento (ex.:
    MATRICULADO), a posição dele na lista e o total de alunos processados, a prioridade
    (ex.: "II" = "Aluno Pré-concluinte") e as vagas reservadas. Traz também os totais de
    deferidas/indeferidas. Dados de outros alunos nunca são devolvidos.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await resultado_processamento(get_client()))

    return await cached("matricula:resultado", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def plano_matriculas(atualizar: bool = False) -> Any:
    """Plano de matrículas do estudante (Ensino > Matrícula On-Line > Meu Plano de
    Matrículas), somente visualização (editar o plano não é suportado).

    Retorna o período, curso/status/tipo do vínculo e os itens do plano: seção (ex.:
    "Solicitações de Matrícula", "Matrículas sem Solicitação pelo Discente"), código,
    componente, turma, cadastrada em, situação da solicitação (ex.: SUBMETIDA), situação
    (ex.: DEFERIDA, MATRICULADO), analisada em/por e docentes.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(parse_plano(await html_item(get_client(), "plano")))

    return await cached("matricula:plano", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def turmas_proximo_semestre(componente: str | None = None, atualizar: bool = False) -> Any:
    """Turmas solicitadas pela coordenação para o próximo semestre (Ensino > Consultar
    Turmas do Próx. Semestre). Somente consulta.

    Retorna o período e as turmas (código, componente, turma, docente, horário, vagas,
    local e todas as colunas exibidas). Se a coordenação ainda não solicitou turmas,
    ``turmas`` vem vazio com a mensagem do SIGAA ("Ops! A coordenação de curso ainda não
    realizou nenhuma solicitação de turma para AAAA.P").

    Args:
        componente: filtra por código (ex.: DIN00001) ou trecho do nome do componente.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return parse_turmas_proximo_semestre(await html_item(get_client(), "proximo_semestre"))

    res = await cached("matricula:proximo_semestre", f, atualizar)
    return to_dict(filtrar_turmas(res, componente))
