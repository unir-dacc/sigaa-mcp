"""Turmas de semestres anteriores ("Ver turmas anteriores" no portal do discente).

Página: ``GET /sigaa/portais/discente/turmas.jsf`` ("Todas as Turmas Virtuais"). Lista
todas as turmas já cursadas (inclusive as do semestre atual), agrupadas por período, cada
uma com um link JSF ("Acessar Turma Virtual") que abre a turma virtual antiga. Mapeamento em
``docs/features/turmas_anteriores.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, get_client, mcp
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, is_login_page, parse_turma_virtual, soup_of

URL_TURMAS_ANTERIORES = "/sigaa/portais/discente/turmas.jsf"

_PERIODO_RE = re.compile(r"^\d{4}\.\d$")
# "DIN00000 - Nome da Disciplina"
_DISCIPLINA_RE = re.compile(r"^(?P<codigo>\S+)\s+-\s+(?P<nome>.+)$")
# " - T01 (2024.1 - 5T1234)" no cabeçalho da turma virtual
_CABECALHO_PERIODO_RE = re.compile(r"\((?P<periodo>\d{4}\.\d)\b")


@dataclass
class TurmaAnterior:
    """Uma linha da lista 'Todas as Turmas Virtuais'."""

    periodo: str
    codigo: str
    nome: str
    turma: str | None = None  # ex.: "T01" (a página mostra "01")
    carga_horaria: str | None = None  # ex.: "80h"
    horario: str | None = None  # ex.: "6T1234 (05/08/2026 - 16/12/2026)"


# --------------------------------------------------------------------------- parsers


def _vazio(v: str | None) -> str | None:
    v = clean(v)
    return None if v in {"", "-", "--"} else v


def _turma_rotulo(v: str | None) -> str | None:
    v = _vazio(v)
    if v and v.isdigit():
        return f"T{v}"
    return v


def _linhas(soup: BeautifulSoup) -> list[tuple[TurmaAnterior, Tag | None]]:
    """Turmas da tabela ``table.listagem`` com o ``<a>`` (jsfcljs) de acesso de cada uma.

    Linhas de período: ``tr.destaque > td.periodo`` ("2026.2"); as linhas seguintes
    (``tr.linhaPar|linhaImpar``) pertencem a esse período. O cabeçalho é lido dinamicamente.
    """
    tabela = soup.select_one("table.listagem")
    if tabela is None:
        return []
    cabecalho = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]

    def coluna(nome: str, padrao: int) -> int:
        for i, c in enumerate(cabecalho):
            if c.startswith(nome):
                return i
        return padrao

    i_disc = coluna("disciplina", 0)
    i_turma = coluna("turma", 1)
    i_ch = coluna("ch", 2)
    i_hor = coluna("horário", 3)

    linhas: list[tuple[TurmaAnterior, Tag | None]] = []
    periodo: str | None = None
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead") or tr.find_parent("tfoot"):
            continue
        td_periodo = tr.find("td", class_="periodo")
        if td_periodo is not None:
            texto = clean(td_periodo.get_text(" "))
            periodo = texto if _PERIODO_RE.match(texto) else None
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) <= i_disc:
            continue
        m = _DISCIPLINA_RE.match(clean(tds[i_disc].get_text(" ")))
        if m is None:
            continue
        if periodo is None:
            raise SigaaError("Turma anterior sem período na lista (o layout do SIGAA mudou?).")
        celula = [clean(td.get_text(" ")) for td in tds]

        def valor(i: int, celula: list[str] = celula) -> str | None:
            return celula[i] if i < len(celula) else None

        link = tr.find("a", onclick=re.compile(r"jsfcljs"))
        linhas.append(
            (
                TurmaAnterior(
                    periodo=periodo,
                    codigo=m.group("codigo"),
                    nome=m.group("nome"),
                    turma=_turma_rotulo(valor(i_turma)),
                    carga_horaria=_vazio(valor(i_ch)),
                    horario=_vazio(valor(i_hor)),
                ),
                link,
            )
        )
    return linhas


def parse_turmas_anteriores(html: str) -> list[TurmaAnterior]:
    """Todas as turmas (atuais e anteriores) da página 'Ver turmas anteriores'.

    Sem a tabela, só aceita como "sem dados" se o SIGAA disser que não há turmas; caso
    contrário é mudança de layout e lança ``SigaaError``.
    """
    soup = soup_of(html)
    if soup.select_one("table.listagem") is None:
        if "nenhuma turma" in clean(soup.get_text(" ")).casefold():
            return []
        msgs = " ".join(extract_messages(soup))
        raise SigaaError(
            "Lista de turmas anteriores não encontrada (o layout do SIGAA mudou?)."
            + (f" Mensagens do SIGAA: {msgs}" if msgs else "")
        )
    return [t for t, _ in _linhas(soup)]


def cabecalho_turma_virtual(html: str) -> dict[str, str | None]:
    """Código, nome e período do cabeçalho da turma virtual (``#linkCodigoTurma`` etc.)."""
    soup = soup_of(html)

    def texto(sel: str) -> str:
        n = soup.select_one(sel)
        return clean(n.get_text(" ")) if n else ""

    codigo = texto("#linkCodigoTurma").rstrip(" -").strip()
    m = _CABECALHO_PERIODO_RE.search(texto("#linkPeriodoTurma"))
    return {
        "codigo": codigo or None,
        "nome": texto("#linkNomeTurma") or None,
        "periodo": m.group("periodo") if m else None,
    }


def escolher_turma(
    linhas: list[tuple[TurmaAnterior, Tag | None]], turma: str, periodo: str | None = None
) -> tuple[TurmaAnterior, Tag | None]:
    """Escolhe uma turma pelo código (ou nome) e, se preciso, pelo período.

    Código igual vence nome; nome exato vence trecho do nome. Se sobrar mais de uma turma
    (ex.: disciplina cursada em dois períodos), exige ``periodo``.
    """
    alvo = clean(turma).casefold()
    if not alvo:
        raise SigaaError("Informe o código ou o nome da turma.")
    per = clean(periodo) if periodo else None
    candidatas = [(t, a) for t, a in linhas if per is None or t.periodo == per]

    def com(pred) -> list[tuple[TurmaAnterior, Tag | None]]:
        return [(t, a) for t, a in candidatas if pred(t)]

    achadas = (
        com(lambda t: t.codigo.casefold() == alvo)
        or com(lambda t: t.nome.casefold() == alvo)
        or com(lambda t: alvo in t.nome.casefold())
    )
    if not achadas:
        onde = f" no período {per}" if per else ""
        raise SigaaError(
            f"Turma '{turma}' não encontrada{onde} nas turmas anteriores. "
            "Use listar_turmas_anteriores para ver códigos e períodos."
        )
    if len(achadas) > 1:
        opcoes = "; ".join(f"{t.periodo} {t.codigo} {t.nome} {t.turma or ''}" for t, _ in achadas)
        periodos = {t.periodo for t, _ in achadas}
        dica = "informe o período" if len(periodos) > 1 else "use o código exato"
        raise SigaaError(f"Turma '{turma}' é ambígua ({dica}). Opções: {opcoes}")
    return achadas[0]


# --------------------------------------------------------------------------- navegação


def _checar_sessao(html: str) -> None:
    if is_login_page(html):
        raise SigaaError("Sessão do SIGAA expirou durante a navegação; tente novamente.")


async def html_turmas_anteriores(client: SigaaClient) -> str:
    """Portal (garante login) -> GET da lista 'Todas as Turmas Virtuais'."""
    async with client.navegar() as nav:
        await nav.portal()
        r = await nav.get(URL_TURMAS_ANTERIORES)
        _checar_sessao(r.text)
        return r.text


async def html_turma_virtual_anterior(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> tuple[TurmaAnterior, str]:
    """Abre a turma virtual antiga pelo link da lista (POST JSF com ``frontEndIdTurma``)."""
    async with client.navegar() as nav:
        await nav.portal()
        lista = await nav.get(URL_TURMAS_ANTERIORES)
        _checar_sessao(lista.text)
        soup = soup_of(lista.text)
        if soup.select_one("table.listagem") is None:
            parse_turmas_anteriores(lista.text)  # lança erro de layout (ou lista vazia)
        alvo, link = escolher_turma(_linhas(soup), turma, periodo)
        if link is None:
            raise SigaaError(
                f"A turma {alvo.codigo} ({alvo.periodo}) não tem link de acesso à turma virtual."
            )
        pagina = await nav.clicar_link(lista, link)
    cab = cabecalho_turma_virtual(pagina.text)
    if cab["codigo"] and cab["codigo"].casefold() != alvo.codigo.casefold():
        raise SigaaError(
            f"O SIGAA abriu outra turma ({cab['codigo']}) em vez de {alvo.codigo}; tente de novo."
        )
    if cab["periodo"] and cab["periodo"] != alvo.periodo:
        raise SigaaError(
            f"O SIGAA abriu a turma de {cab['periodo']} em vez de {alvo.periodo}; tente de novo."
        )
    return alvo, pagina.text


# --------------------------------------------------------------------------- ferramentas


@mcp.tool(annotations=SOMENTE_LEITURA)
async def listar_turmas_anteriores(periodo: str | None = None, atualizar: bool = False) -> Any:
    """Todas as turmas que o estudante já cursou (página 'Ver turmas anteriores' do portal),
    inclusive as do semestre atual: período, código, nome, turma (T01...), carga horária e
    horário. Use o código + período em turma_virtual_anterior para abrir a turma virtual.

    Args:
        periodo: filtra por período letivo, ex.: "2025.2". Vazio = todos.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            html = await html_turmas_anteriores(get_client())
            return to_dict(parse_turmas_anteriores(html))

        dados = await cached("turmas_anteriores", f, atualizar)
        if periodo:
            per = periodo.strip()
            filtradas = [t for t in dados if t["periodo"] == per]
            if not filtradas and dados:
                disponiveis = ", ".join(dict.fromkeys(t["periodo"] for t in dados))
                return erro(SigaaError(f"Nenhuma turma no período {per}. Períodos: {disponiveis}"))
            return filtradas
        return dados
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def turma_virtual_anterior(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> Any:
    """Turma virtual de uma turma já cursada (semestres anteriores): tópicos de aula (com
    materiais e links), notícias, atividades e avaliações, no mesmo formato de
    turma_virtual. Abre pelo link da página 'Ver turmas anteriores'.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo, ex.: "2025.1". Obrigatório se a disciplina foi cursada
            em mais de um período (veja listar_turmas_anteriores).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            alvo, html = await html_turma_virtual_anterior(get_client(), turma, periodo)
            rotulo = f"{alvo.codigo} - {alvo.nome} ({alvo.periodo})"
            return to_dict(parse_turma_virtual(html, rotulo))

        chave = f"turma_virtual_anterior:{turma.strip().casefold()}:{(periodo or '').strip()}"
        return await cached(chave, f, atualizar)
    except SigaaError as e:
        return erro(e)
