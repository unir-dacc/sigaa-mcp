"""Plano de curso, programa do componente e datas de avaliações da turma virtual.

Páginas (mapeamento em ``docs/features/plano_curso.md``), todas a partir da turma virtual:

* **Turma > Plano de Curso** → ``/sigaa/ava/PlanoCurso/visualizar.jsf``: ``table.listagem``
  "Metodologia de Ensino e Avaliação" (pares ``th``/``td``), ``#listaTopicosAula``
  (cronograma), ``#listaAvaliacoes`` e tabelas "Referências Básicas/Complementares". Sem
  plano, o SIGAA devolve a página principal da turma com o aviso
  "Esta turma ainda não possui um plano cadastrado." (``ul.warning``).
* **Turma > Visualizar Programa** → página de impressão (``#relatorio``):
  ``table.visualizacao`` (componente, CH, ementa...), ``table.programaRelatorio``
  (Ano-Período, Objetivos, Conteúdo...) e ``#listaIndicacoesBasicas`` (rich-table).
* **Atividades > Avaliações** → ``/sigaa/ava/DataAvaliacao/listar.jsf``: ``fieldset`` com
  ``legend`` "Datas de Avaliações" e ``table.listing`` (Data | Hora | Descrição | ícone), ou
  ``p.empty-listing``. O detalhe (ícone Visualizar) só repete descrição, data e hora, por isso
  não é aberto.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, chave_turma, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

_DATA_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_HORA_RE = re.compile(r"\b(\d{1,2})[:h](\d{2})\b")
_NAO_CADASTRADO_RE = re.compile(
    r"^(?:[\w ]+\s)?n[ãa]o\s+(?:cadastrad|informad|definid)\w*\.?$", re.IGNORECASE
)
_QUEBRA = "\x00"
_BLOCOS = ("p", "div", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6")


# --------------------------------------------------------------------------- modelos


@dataclass
class AulaCronograma:
    """Linha do cronograma de aulas. Datas em ISO 8601; ``periodo_texto`` é o original."""

    inicio: str | None
    fim: str | None
    periodo_texto: str
    conteudo: str


@dataclass
class AvaliacaoPrevista:
    """Avaliação com data. ``data`` em ISO 8601; ``data_texto`` é o texto do SIGAA."""

    data: str | None
    data_texto: str
    descricao: str
    hora: str | None = None
    local: str | None = None
    observacao: str | None = None


@dataclass
class Referencia:
    descricao: str
    tipo: str | None = None
    #: Marcada pelo SIGAA como existente no acervo da biblioteca.
    na_biblioteca: bool = False


@dataclass
class PlanoCurso:
    turma: str
    #: ``False`` quando o docente ainda não cadastrou o plano (ver ``mensagens``).
    cadastrado: bool = False
    objetivos: str | None = None
    metodologia: str | None = None
    procedimentos_avaliacao: str | None = None
    horario_atendimento: str | None = None
    cronograma: list[AulaCronograma] | None = None
    avaliacoes: list[AvaliacaoPrevista] | None = None
    referencias_basicas: list[Referencia] | None = None
    referencias_complementares: list[Referencia] | None = None
    #: Outros campos do plano sem correspondência fixa (rótulo → texto).
    outros: dict[str, str] | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ProgramaComponente:
    turma: str
    codigo: str | None = None
    componente: str | None = None
    carga_horaria: str | None = None
    unidade: str | None = None
    tipo: str | None = None
    modalidade: str | None = None
    ementa: str | None = None
    ano_periodo: str | None = None
    objetivos: str | None = None
    conteudo: str | None = None
    competencias: str | None = None
    pre_requisitos: str | None = None
    co_requisitos: str | None = None
    equivalencias: str | None = None
    referencias_basicas: list[Referencia] | None = None
    referencias_complementares: list[Referencia] | None = None
    outros: dict[str, str] | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class AvaliacoesTurma:
    turma: str
    avaliacoes: list[AvaliacaoPrevista] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- utilitários puros


def data_iso(texto: str | None) -> str | None:
    """'09/10/2026' → '2026-10-09'. ``None`` se não houver data válida."""
    m = _DATA_RE.search(texto or "")
    if not m:
        return None
    dia, mes, ano = (int(g) for g in m.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def hora_de(texto: str | None) -> str | None:
    """'14:00' / '14h00' → '14:00'."""
    m = _HORA_RE.search(texto or "")
    if not m or int(m.group(1)) > 23:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def texto_formatado(node: Tag | None) -> str | None:
    """Texto de um bloco rico (parágrafos, listas), uma linha por parágrafo e ``- `` por item.

    Diferente de ``parsers.clean_multiline``, não quebra linha em tags inline (``strong``...).
    """
    if node is None:
        return None
    node = copy.copy(node)
    for br in node.find_all("br"):
        br.replace_with(NavigableString(_QUEBRA))
    for li in node.find_all("li"):
        li.insert(0, NavigableString(_QUEBRA + "- "))
    for el in node.find_all(_BLOCOS):
        el.insert_before(NavigableString(_QUEBRA))
        el.insert_after(NavigableString(_QUEBRA))
    # Quebras de linha do código-fonte HTML são só espaço; as reais vêm das tags acima.
    linhas: list[str] = []
    for bruta in node.get_text().split(_QUEBRA):
        linha = re.sub(r"\s+", " ", bruta).strip()
        if not linha:
            continue
        if linhas and linhas[-1] == "-":
            linhas[-1] = f"- {linha}"
        else:
            linhas.append(linha)
    linhas = [ln for ln in linhas if ln != "-"]
    return valor_ou_none("\n".join(linhas))


def valor_ou_none(texto: str | None) -> str | None:
    """Vazio, '--' ou 'ementa não cadastrada' → ``None``."""
    t = (texto or "").strip()
    if not t or t in {"-", "--", "---"} or _NAO_CADASTRADO_RE.match(t):
        return None
    return t


def _chave(rotulo: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", rotulo).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento.replace("-", " ")).strip().rstrip(":").strip().casefold()


def _linhas(tabela: Tag) -> list[Tag]:
    """``tr`` da própria tabela (ignora tabelas aninhadas no conteúdo)."""
    return [tr for tr in tabela.find_all("tr") if tr.find_parent("table") is tabela]


def _celulas(tr: Tag) -> list[Tag]:
    return tr.find_all(["td", "th"], recursive=False)


def _cabecalho(tabela: Tag) -> list[str]:
    thead = tabela.find("thead")
    if thead is None or thead.find_parent("table") is not tabela:
        return []
    tr = thead.find("tr")
    return [_chave(clean(th.get_text(" "))) for th in tr.find_all("th")] if tr else []


def _linhas_dados(tabela: Tag) -> list[list[Tag]]:
    """Linhas de dados (fora do ``thead``) com ao menos uma célula ``td``."""
    saida = []
    for tr in _linhas(tabela):
        if tr.find_parent("thead") is not None:
            continue
        tds = tr.find_all("td", recursive=False)
        if tds:
            saida.append(tds)
    return saida


def _coluna(cab: list[str], *nomes: str, padrao: int | None = None) -> int | None:
    for i, c in enumerate(cab):
        if any(c.startswith(n) for n in nomes):
            return i
    return padrao


def _cel(tds: list[Tag], i: int | None) -> str:
    return clean(tds[i].get_text(" ")) if i is not None and i < len(tds) else ""


def parse_referencias(tabela: Tag) -> list[Referencia]:
    """Tabela "Tipo de material | Descrição" (listagem ou rich-table)."""
    cab = _cabecalho(tabela)
    i_tipo = _coluna(cab, "tipo", padrao=0)
    i_desc = _coluna(cab, "descricao", "referencia", padrao=1)
    refs = []
    for tds in _linhas_dados(tabela):
        if len(tds) == 1:
            i_tipo, i_desc = None, 0
        descricao = _cel(tds, i_desc)
        if not descricao:
            continue
        refs.append(
            Referencia(
                descricao=descricao,
                tipo=valor_ou_none(_cel(tds, i_tipo)),
                na_biblioteca=any(
                    "destaque" in (img.get("src") or "") for td in tds for img in td.find_all("img")
                ),
            )
        )
    return refs


def parse_avaliacoes_tabela(tabela: Tag) -> list[AvaliacaoPrevista]:
    """Tabela de avaliações (Data | [Hora] | Descrição | [Local] | [Observação])."""
    cab = _cabecalho(tabela)
    i_data = _coluna(cab, "data", padrao=0)
    i_hora = _coluna(cab, "hora")
    i_desc = _coluna(cab, "descricao", "avaliacao", "titulo")
    if i_desc is None:
        i_desc = 2 if i_hora is not None else 1
    i_local = _coluna(cab, "local", "sala")
    i_obs = _coluna(cab, "observ")
    avaliacoes = []
    for tds in _linhas_dados(tabela):
        data_texto = _cel(tds, i_data)
        descricao = _cel(tds, i_desc)
        if not data_texto and not descricao:
            continue
        avaliacoes.append(
            AvaliacaoPrevista(
                data=data_iso(data_texto),
                data_texto=data_texto,
                descricao=descricao,
                hora=hora_de(_cel(tds, i_hora)) or hora_de(data_texto),
                local=valor_ou_none(_cel(tds, i_local)),
                observacao=valor_ou_none(_cel(tds, i_obs)),
            )
        )
    return avaliacoes


def parse_cronograma(tabela: Tag) -> list[AulaCronograma]:
    """``#listaTopicosAula``: Início | Fim | Descrição."""
    cab = _cabecalho(tabela)
    i_ini = _coluna(cab, "inicio", "data", padrao=0)
    i_fim = _coluna(cab, "fim")
    i_desc = _coluna(cab, "descricao", "conteudo", "topico")
    if i_desc is None:
        i_desc = 2 if i_fim is not None else 1
    aulas = []
    for tds in _linhas_dados(tabela):
        ini_txt, fim_txt = _cel(tds, i_ini), _cel(tds, i_fim)
        conteudo = _cel(tds, i_desc)
        if not (ini_txt or conteudo):
            continue
        if fim_txt and fim_txt != ini_txt:
            periodo = f"{ini_txt} a {fim_txt}"
        else:
            periodo = ini_txt
        inicio = data_iso(ini_txt)
        aulas.append(
            AulaCronograma(
                inicio=inicio,
                fim=data_iso(fim_txt) or inicio,
                periodo_texto=periodo,
                conteudo=conteudo,
            )
        )
    return aulas


# --------------------------------------------------------------------------- plano de curso

_CAMPOS_PLANO = (
    ("objetivo", "objetivos"),
    ("metodologia", "metodologia"),
    ("procedimento", "procedimentos_avaliacao"),
    ("criterio", "procedimentos_avaliacao"),
    ("avaliacao", "procedimentos_avaliacao"),
    ("horario", "horario_atendimento"),
)


def _eh_pagina_plano(conteudo: Tag | BeautifulSoup) -> bool:
    if conteudo.select_one("#listaTopicosAula, #listaAvaliacoes"):
        return True
    for legend in conteudo.find_all("legend"):
        if _chave(clean(legend.get_text(" "))) == "plano de curso":
            return True
    return False


def parse_plano_curso(html: str, turma: str = "") -> PlanoCurso:
    """Página "Plano de Curso" da turma virtual."""
    soup = soup_of(html)
    conteudo = soup.select_one("#conteudo") or soup
    plano = PlanoCurso(turma=turma, mensagens=extract_messages(soup))
    if not _eh_pagina_plano(conteudo):
        if plano.mensagens:  # ex.: "Esta turma ainda não possui um plano cadastrado."
            return plano
        raise SigaaError("Página do plano de curso em formato inesperado (o SIGAA mudou?).")
    plano.cadastrado = True
    outros: dict[str, str] = {}
    for tabela in conteudo.select("table.listagem"):
        if tabela.find_parent("table") is not None:
            continue
        cap_tag = tabela.find("caption")
        cap = _chave(clean(cap_tag.get_text(" "))) if cap_tag else ""
        ident = tabela.get("id") or ""
        if ident == "listaTopicosAula" or cap.startswith("cronograma"):
            plano.cronograma = parse_cronograma(tabela) or None
        elif ident == "listaAvaliacoes" or cap.startswith("avaliac"):
            plano.avaliacoes = parse_avaliacoes_tabela(tabela) or None
        elif cap.startswith("referencias complementares"):
            plano.referencias_complementares = parse_referencias(tabela) or None
        elif cap.startswith(("referencia", "bibliografia")):
            plano.referencias_basicas = parse_referencias(tabela) or None
        elif cap == "programa":
            continue  # só o ícone para o programa (use programa_componente)
        else:
            _pares_plano(tabela, plano, outros)
    plano.outros = outros or None
    return plano


def _pares_plano(tabela: Tag, plano: PlanoCurso, outros: dict[str, str]) -> None:
    for tr in _linhas(tabela):
        th = tr.find("th", recursive=False)
        td = tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = clean(th.get_text(" ")).rstrip(":").strip()
        valor = texto_formatado(td)
        if not rotulo or valor is None:
            continue
        chave = _chave(rotulo)
        for prefixo, campo in _CAMPOS_PLANO:
            if chave.startswith(prefixo) and getattr(plano, campo) is None:
                setattr(plano, campo, valor)
                break
        else:
            outros[rotulo] = valor


# --------------------------------------------------------------------------- programa

_CAMPOS_PROGRAMA = (
    ("carga horaria", "carga_horaria"),
    ("ch total", "carga_horaria"),
    ("unidade", "unidade"),
    ("tipo", "tipo"),
    ("modalidade", "modalidade"),
    ("ementa", "ementa"),
    ("ano periodo", "ano_periodo"),
    ("objetivo", "objetivos"),
    ("conteudo", "conteudo"),
    ("competencia", "competencias"),
    ("pre requisito", "pre_requisitos"),
    ("co requisito", "co_requisitos"),
    ("equivalencia", "equivalencias"),
)


def _atribuir_programa(prog: ProgramaComponente, rotulo: str, valor: str | None) -> None:
    valor = valor_ou_none(valor)
    if not rotulo or valor is None:
        return
    chave = _chave(rotulo)
    if chave.startswith("componente"):
        codigo, _, nome = valor.partition(" - ")
        if nome:
            prog.codigo, prog.componente = clean(codigo), clean(nome)
        else:
            prog.componente = valor
        return
    for prefixo, campo in _CAMPOS_PROGRAMA:
        if chave.startswith(prefixo) and getattr(prog, campo) is None:
            setattr(prog, campo, valor)
            return
    if prog.outros is None:
        prog.outros = {}
    prog.outros[rotulo.rstrip(":").strip()] = valor


def parse_programa(html: str, turma: str = "") -> ProgramaComponente:
    """Página de impressão "Visualizar Programa" do componente curricular."""
    soup = soup_of(html)
    prog = ProgramaComponente(turma=turma, mensagens=extract_messages(soup))
    visualizacao = soup.select_one("table.visualizacao")
    relatorio = soup.select_one("table.programaRelatorio")
    if visualizacao is None and relatorio is None:
        if prog.mensagens:
            return prog
        raise SigaaError("Página do programa do componente em formato inesperado.")
    if visualizacao is not None:
        for tr in _linhas(visualizacao):
            th = tr.find("th", recursive=False)
            td = tr.find("td", recursive=False)
            if th is not None and td is not None:
                _atribuir_programa(prog, clean(th.get_text(" ")), texto_formatado(td))
    if relatorio is not None:
        rotulo: str | None = None
        for tr in _linhas(relatorio):
            th = tr.find("th", recursive=False)
            if th is not None:
                rotulo = clean(th.get_text(" "))
                continue
            td = tr.find("td", recursive=False)
            if td is None:
                continue
            b = td.find("b")
            if b is not None and clean(b.get_text()).endswith(":") and rotulo is None:
                rot_b = clean(b.get_text())
                resto = clean(td.get_text(" "))[len(rot_b) :]
                _atribuir_programa(prog, rot_b, resto)
            elif rotulo is not None:
                _atribuir_programa(prog, rotulo, texto_formatado(td))
                rotulo = None
    for tabela in soup.find_all("table", id=re.compile(r"^listaIndicacoes")):
        refs = parse_referencias(tabela) or None
        if "complement" in tabela["id"].casefold():
            prog.referencias_complementares = refs
        else:
            prog.referencias_basicas = refs
    return prog


def _eh_arquivo(content_type: str | None) -> bool:
    """PDF/binário em vez de página HTML."""
    ct = (content_type or "").casefold()
    return ct.startswith(("application/", "image/")) and "html" not in ct and "xml" not in ct


# --------------------------------------------------------------------------- avaliações


def parse_avaliacoes(html: str, turma: str = "") -> AvaliacoesTurma:
    """Atividades > Avaliações ("Datas de Avaliações")."""
    soup = soup_of(html)
    conteudo = soup.select_one("#conteudo") or soup
    res = AvaliacoesTurma(turma=turma, mensagens=extract_messages(soup))
    fieldset = None
    for legend in conteudo.find_all("legend"):
        if _chave(clean(legend.get_text(" "))).startswith("datas de avaliac"):
            fieldset = legend.find_parent("fieldset")
            break
    escopo = fieldset or conteudo
    tabela = escopo.select_one("table.listing")
    vazio = escopo.select_one("p.empty-listing")
    if tabela is None and vazio is None and fieldset is None:
        if res.mensagens:
            return res
        raise SigaaError("Página de datas de avaliações em formato inesperado (o SIGAA mudou?).")
    if tabela is not None:
        res.avaliacoes = parse_avaliacoes_tabela(tabela)
    if not res.avaliacoes:
        texto = clean(vazio.get_text(" ")) if vazio else ""
        msg = texto or "Nenhuma avaliação cadastrada nesta turma."
        if msg not in res.mensagens:
            res.mensagens.append(msg)
    return res


# --------------------------------------------------------------------------- navegação


async def html_plano(client: SigaaClient, turma: str, periodo: str | None = None) -> str:
    """Turma → menu "Plano de Curso"."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        return (await nav.clicar(pagina, "Plano de Curso")).text


async def html_programa(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> tuple[str, str | None]:
    """Turma → menu "Visualizar Programa". Devolve ``(html, content_type)``."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        r = await nav.clicar(pagina, "Visualizar Programa")
        return r.text, r.headers.get("content-type")


async def html_avaliacoes(client: SigaaClient, turma: str, periodo: str | None = None) -> str:
    """Turma → menu Atividades > "Avaliações"."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        return (await nav.clicar(pagina, "Avaliações")).text


async def obter_plano(client: SigaaClient, turma: str, periodo: str | None = None) -> dict:
    return to_dict(parse_plano_curso(await html_plano(client, turma, periodo), turma))


async def obter_programa(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    html, content_type = await html_programa(client, turma, periodo)
    if _eh_arquivo(content_type):
        return {
            "turma": turma,
            "aviso": f"O SIGAA devolveu um arquivo ({content_type}) em vez da página do "
            "programa; consulte-o diretamente no SIGAA.",
        }
    return to_dict(parse_programa(html, turma))


async def obter_avaliacoes(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    return to_dict(parse_avaliacoes(await html_avaliacoes(client, turma, periodo), turma))


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def plano_de_curso(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Plano de curso definido pelo docente (turma virtual, menu Turma > Plano de Curso).

    Retorna `cadastrado` (false se o docente ainda não cadastrou; veja `mensagens`),
    `objetivos`, `metodologia`, `procedimentos_avaliacao` (critérios e fórmula da média),
    `horario_atendimento` do docente, `cronograma` (aulas com `inicio`/`fim` em ISO 8601,
    `periodo_texto` original e `conteudo`), `avaliacoes` previstas (`data` ISO, `data_texto`,
    `hora`, `descricao`), `referencias_basicas`/`referencias_complementares` (`tipo`,
    `descricao`, `na_biblioteca`) e `outros` campos. Seções que não existem vêm como null.
    Ementa e conteúdo oficial do componente estão em programa_componente.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("plano_curso", turma, periodo),
        lambda: obter_plano(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def programa_componente(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Programa oficial do componente curricular da turma (turma virtual, menu Turma >
    Visualizar Programa).

    Retorna `codigo`, `componente` (nome), `carga_horaria`, `unidade`, `tipo`, `modalidade`,
    `ementa`, `ano_periodo` do programa, `objetivos`, `conteudo` (programático),
    `competencias`, `pre_requisitos`, `co_requisitos`, `equivalencias`,
    `referencias_basicas`/`referencias_complementares` (`tipo`, `descricao`) e `outros`. O que
    o SIGAA não informa (ex.: "ementa não cadastrada") vem como null.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("programa_componente", turma, periodo),
        lambda: obter_programa(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def avaliacoes_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Todas as datas de avaliações cadastradas na turma (turma virtual, menu Atividades >
    Avaliações), não só as próximas.

    Cada avaliação tem `data` (ISO 8601, YYYY-MM-DD), `data_texto` original, `hora` (HH:MM),
    `descricao`, `local` e `observacao` (null quando o SIGAA não informa). Turma sem
    avaliações devolve lista vazia com a mensagem do SIGAA em `mensagens`.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("avaliacoes_turma", turma, periodo),
        lambda: obter_avaliacoes(get_client(), turma, periodo),
        atualizar,
    )
