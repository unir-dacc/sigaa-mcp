"""Participantes e grupo da turma virtual (menus Turma > Participantes e Alunos > Ver Grupo).

Páginas (mapeamento em ``docs/features/participantes.md``):

* ``/sigaa/ava/participantes.jsf``: ``fieldset > legend`` "Docentes (n)" e "Discentes (n)",
  cada um seguido de uma ``table.participantes`` (uma ``td[valign=top]`` por pessoa, com o
  nome em ``strong`` e rótulos ``Departamento:``/``Formação:``/``Curso:``/``Matrícula:`` +
  ``em``). O parser é o de ``caixa_postal.parse_participantes``;
* ``/sigaa/ava/GrupoDiscentes/ver_grupo.jsf``: ``form#formAva``, ``span#formAva:grupo`` com
  "Nome do Grupo:" e "Número de Participantes:" (``th`` + ``td``) e os membros numa
  ``table.participantes``; sem grupo: ``p.empty-listing`` "Caro aluno, você ainda não foi
  cadastrado em nenhum grupo.". O link ``a[title="Alterar Nome do Grupo"]`` só aparece se o
  docente permitir que os alunos mudem o nome (veja ``grupo_perfil_turma``).

Privacidade: o SIGAA exibe matrícula, e-mail e login (em geral o CPF) de colegas; nada disso
é devolvido. Só nome, curso/departamento/formação e indicadores (foto, página pública).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, chave_turma, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.features.caixa_postal import parse_participantes
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

_CONTAGEM_RE = re.compile(r"(docentes|discentes)\s*\(\s*(\d+)\s*\)", re.IGNORECASE)


# --------------------------------------------------------------------------- modelos


@dataclass
class Docente:
    nome: str
    departamento: str | None = None
    formacao: str | None = None
    #: o nome é link para a página pública do docente no SIGAA (a URL não é devolvida)
    pagina_publica: bool = False
    tem_foto: bool = False


@dataclass
class Discente:
    nome: str
    curso: str | None = None
    tem_foto: bool = False


@dataclass
class Participantes:
    turma: str
    total_docentes: int
    total_discentes: int
    docentes: list[Docente] = field(default_factory=list)
    discentes: list[Discente] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class Grupo:
    nome: str
    numero_participantes: int | None
    membros: list[Discente] = field(default_factory=list)
    #: o docente permite que os alunos alterem o nome do grupo (há o ícone "Alterar Nome
    #: do Grupo" na página)
    pode_alterar_nome: bool = False


# --------------------------------------------------------------------------- parsers


def contagens(soup: BeautifulSoup) -> dict[str, int]:
    """``{"docentes": n, "discentes": m}`` lidos das legendas "Docentes (n)"/"Discentes (m)"."""
    out: dict[str, int] = {}
    for legend in soup.find_all("legend"):
        if m := _CONTAGEM_RE.search(clean(legend.get_text(" "))):
            out[m.group(1).casefold()] = int(m.group(2))
    return out


def parse_participantes_turma(html: str, turma: str = "") -> Participantes:
    """Turma > Participantes, sem matrícula, e-mail nem login."""
    soup = soup_of(html)
    tabelas = soup.select("table.participantes")
    cont = contagens(soup)
    if not tabelas and not cont:
        msgs = extract_messages(soup)
        if msgs:
            return Participantes(turma, 0, 0, mensagens=msgs)
        raise SigaaError("Página de participantes não reconhecida (o layout do SIGAA mudou?).")
    docentes: list[Docente] = []
    discentes: list[Discente] = []
    for p in parse_participantes(html):
        if p.vinculo == "docente":
            docentes.append(
                Docente(
                    nome=p.nome,
                    departamento=p.departamento,
                    formacao=p.formacao,
                    pagina_publica=p.pagina_publica,
                    tem_foto=p.tem_foto,
                )
            )
        else:
            discentes.append(Discente(nome=p.nome, curso=p.curso, tem_foto=p.tem_foto))
    return Participantes(
        turma=turma,
        total_docentes=cont.get("docentes", len(docentes)),
        total_discentes=cont.get("discentes", len(discentes)),
        docentes=docentes,
        discentes=discentes,
        mensagens=extract_messages(soup),
    )


def _campos_grupo(painel: Tag) -> dict[str, str]:
    """Pares ``th`` -> ``td`` da tabela do grupo ("Nome do Grupo:", "Número de Participantes:")."""
    out: dict[str, str] = {}
    for tr in painel.find_all("tr"):
        th, td = tr.find("th"), tr.find("td")
        if th is not None and td is not None:
            out[clean(th.get_text(" ")).rstrip(":").strip().casefold()] = clean(td.get_text(" "))
    return out


def _link_alterar_nome(soup: BeautifulSoup | Tag) -> Tag | None:
    return soup.find("a", title=re.compile(r"alterar nome do grupo", re.IGNORECASE))


def parse_grupo(html: str) -> Grupo | None:
    """Alunos > Ver Grupo. ``None`` se o aluno não está em nenhum grupo (mensagem do SIGAA)."""
    soup = soup_of(html)
    form = soup.find("form", id="formAva") or soup
    painel = form.find(id=re.compile(r"(^|:)grupo$"))
    if painel is None:
        vazio = form.select_one("p.empty-listing")
        if vazio is not None and "grupo" in vazio.get_text(" ").casefold():
            return None
        raise SigaaError("Página 'Ver Grupo' não reconhecida (o layout do SIGAA mudou?).")
    campos = _campos_grupo(painel)
    nome = campos.get("nome do grupo")
    if not nome:
        oculto = form.find("input", id=re.compile(r"idNomeGrupo$"))
        nome = clean(oculto.get("value")) if oculto is not None else ""
    numero = campos.get("número de participantes") or campos.get("numero de participantes")
    membros = [
        Discente(nome=p.nome, curso=p.curso, tem_foto=p.tem_foto) for p in parse_participantes(html)
    ]
    return Grupo(
        nome=nome,
        numero_participantes=int(numero) if numero and numero.isdigit() else None,
        membros=membros,
        pode_alterar_nome=_link_alterar_nome(form) is not None,
    )


# --------------------------------------------------------------------------- navegação


async def html_menu_turma(
    client: SigaaClient, turma: str, item: str, periodo: str | None = None
) -> str:
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        return (await nav.clicar(pagina, item)).text


async def dados_participantes(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    html = await html_menu_turma(client, turma, "Participantes", periodo)
    return to_dict(parse_participantes_turma(html, turma))


async def dados_grupo(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    html = await html_menu_turma(client, turma, "Ver Grupo", periodo)
    grupo = parse_grupo(html)
    return {
        "turma": turma,
        "tem_grupo": grupo is not None,
        "grupo": to_dict(grupo) if grupo else None,
        "mensagens": extract_messages(html),
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def participantes_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Participantes da turma virtual (menu Turma > Participantes).

    Retorna os docentes (nome, departamento, formação, se têm página pública no SIGAA) e os
    discentes (nome e curso), com as contagens exibidas pelo SIGAA. Por privacidade, nunca
    devolve matrícula, e-mail, login/CPF ou telefone, mesmo que o SIGAA os mostre.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("participantes", turma, periodo),
        lambda: dados_participantes(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def ver_grupo(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Grupo de estudos do estudante na turma (menu Alunos > Ver Grupo).

    Retorna o nome do grupo, o número de participantes, os membros (nome e curso) e se o
    docente permite que os alunos alterem o nome do grupo (use alterar_nome_grupo). Sem
    grupo: tem_grupo=false com a mensagem do SIGAA. Nunca devolve matrícula, e-mail nem login.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("grupo", turma, periodo),
        lambda: dados_grupo(get_client(), turma, periodo),
        atualizar,
    )
