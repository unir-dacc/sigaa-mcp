"""Turmas de semestres anteriores ("Ver turmas anteriores" no portal do discente).

Página: ``GET /sigaa/portais/discente/turmas.jsf`` ("Todas as Turmas Virtuais"). Lista
todas as turmas já cursadas (inclusive as do semestre atual), agrupadas por período, cada
uma com um link JSF ("Acessar Turma Virtual") que abre a turma virtual antiga. Mapeamento em
``docs/features/turmas_anteriores.md``.

O parser e a abertura da turma ficam no núcleo (``parsers.linhas_turmas_anteriores``,
``parsers.escolher_turma_anterior`` e ``Navegador.abrir_turma_anterior``), porque
``Navegador.abrir_turma(turma, periodo)`` também os usa para turmas antigas.
"""

from __future__ import annotations

from typing import Any

from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, ferramenta, get_client
from sigaa_mcp.client import TURMAS_ANTERIORES, SigaaClient, SigaaError
from sigaa_mcp.models import TurmaAnterior, to_dict
from sigaa_mcp.parsers import (
    cabecalho_turma_virtual,
    escolher_turma_anterior,
    parse_turma_virtual,
    parse_turmas_anteriores,
)

__all__ = [
    "URL_TURMAS_ANTERIORES",
    "TurmaAnterior",
    "cabecalho_turma_virtual",
    "escolher_turma",
    "html_turma_virtual_anterior",
    "html_turmas_anteriores",
    "listar_turmas_anteriores",
    "parse_turmas_anteriores",
    "turma_virtual_anterior",
]

URL_TURMAS_ANTERIORES = TURMAS_ANTERIORES
#: Mantido por compatibilidade; use ``parsers.escolher_turma_anterior``.
escolher_turma = escolher_turma_anterior


# --------------------------------------------------------------------------- navegação


async def html_turmas_anteriores(client: SigaaClient) -> str:
    """GET da lista 'Todas as Turmas Virtuais' (login/re-login garantido por ``nav.get``)."""
    async with client.navegar() as nav:
        return (await nav.get(URL_TURMAS_ANTERIORES)).text


async def html_turma_virtual_anterior(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> tuple[TurmaAnterior, str]:
    """Abre a turma virtual antiga pelo link da lista (POST JSF com ``frontEndIdTurma``) e
    confere código/período no cabeçalho da turma aberta."""
    async with client.navegar() as nav:
        alvo, pagina = await nav.abrir_turma_anterior(turma, periodo)
    return alvo, pagina.text


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def listar_turmas_anteriores(periodo: str | None = None, atualizar: bool = False) -> Any:
    """Todas as turmas que o estudante já cursou (página 'Ver turmas anteriores' do portal),
    inclusive as do semestre atual: período, código, nome, turma (T01...), carga horária e
    horário. Use o código + período em turma_virtual_anterior para abrir a turma virtual.

    Args:
        periodo: filtra por período letivo, ex.: "2025.2". Vazio = todos.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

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


@ferramenta(SOMENTE_LEITURA)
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

    async def f():
        alvo, html = await html_turma_virtual_anterior(get_client(), turma, periodo)
        rotulo = f"{alvo.codigo} - {alvo.nome} ({alvo.periodo})"
        return to_dict(parse_turma_virtual(html, rotulo))

    chave = f"turma_virtual_anterior:{turma.strip().casefold()}:{(periodo or '').strip()}"
    return await cached(chave, f, atualizar)
