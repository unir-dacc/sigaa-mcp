"""Servidor MCP (stdio) expondo o SIGAA como ferramentas somente leitura."""

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__, parsers
from .client import SigaaClient, SigaaError
from .models import to_dict

logging.basicConfig(stream=sys.stderr, level=os.environ.get("SIGAA_LOG", "INFO"))

mcp = MCPServer(
    "sigaa",
    version=__version__,
    instructions=(
        "Acesso somente leitura ao SIGAA da UNIR do próprio estudante: turmas, notas, "
        "frequência e conteúdo da turma virtual. Turmas são identificadas pelo código "
        "(ex.: DIN00059) ou pelo nome. Use listar_turmas primeiro se não souber o código."
    ),
)

_SOMENTE_LEITURA = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
_client: SigaaClient | None = None
_cache: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = float(os.environ.get("SIGAA_CACHE_TTL", "300"))


def _get_client() -> SigaaClient:
    global _client
    if _client is None:
        _client = SigaaClient(
            usuario=os.environ.get("SIGAA_USUARIO", ""),
            senha=os.environ.get("SIGAA_SENHA", ""),
            base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
            intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
        )
    return _client


async def _cached(chave: str, produtor, atualizar: bool = False) -> Any:
    agora = time.monotonic()
    if not atualizar and chave in _cache and agora - _cache[chave][0] < _CACHE_TTL:
        return _cache[chave][1]
    valor = await produtor()
    _cache[chave] = (agora, valor)
    return valor


def _erro(e: Exception) -> dict[str, str]:
    return {"erro": str(e)}


@mcp.tool(annotations=_SOMENTE_LEITURA)
async def listar_turmas(atualizar: bool = False) -> Any:
    """Lista as turmas do semestre atual (código, nome, local, horário)."""
    try:

        async def f():
            html = await _get_client().html_portal()
            return to_dict(parsers.parse_turmas_portal(html))

        return await _cached("turmas", f, atualizar)
    except SigaaError as e:
        return _erro(e)


@mcp.tool(annotations=_SOMENTE_LEITURA)
async def consultar_notas(periodo: str | None = None, atualizar: bool = False) -> Any:
    """Notas de todas as disciplinas cursadas (relatório 'Consultar Minhas Notas').

    Args:
        periodo: filtra por período letivo, ex.: "2026.2". Vazio = todos.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            html = await _get_client().html_relatorio_notas()
            return to_dict(parsers.parse_relatorio_notas(html))

        dados = await _cached("notas", f, atualizar)
        if periodo:
            dados = [p for p in dados if p["periodo"] == periodo.strip()]
        return dados
    except SigaaError as e:
        return _erro(e)


@mcp.tool(annotations=_SOMENTE_LEITURA)
async def consultar_frequencia(turma: str, atualizar: bool = False) -> Any:
    """Mapa de frequência de uma turma: presenças/faltas por aula e percentuais.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
    """
    try:

        async def f():
            html = await _get_client().html_turma_menu(turma, "Frequência")
            return to_dict(parsers.parse_frequencia(html))

        return await _cached(f"freq:{turma.casefold()}", f, atualizar)
    except SigaaError as e:
        return _erro(e)


@mcp.tool(annotations=_SOMENTE_LEITURA)
async def turma_virtual(turma: str, atualizar: bool = False) -> Any:
    """Conteúdo da página inicial da turma virtual: tópicos de aula (com materiais e
    links), notícias, atividades/tarefas e avaliações agendadas.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
    """
    try:

        async def f():
            html = await _get_client().html_turma(turma)
            return to_dict(parsers.parse_turma_virtual(html, turma))

        return await _cached(f"tv:{turma.casefold()}", f, atualizar)
    except SigaaError as e:
        return _erro(e)


@mcp.tool(annotations=_SOMENTE_LEITURA)
async def atividades_pendentes(atualizar: bool = False) -> Any:
    """Resumo das atividades e avaliações de todas as turmas do semestre, a partir dos
    blocos 'Atividades' e 'Avaliações' de cada turma virtual."""
    try:
        turmas = await listar_turmas(atualizar=atualizar)
        if isinstance(turmas, dict):
            return turmas
        resumo = []
        for t in turmas:
            tv = await turma_virtual(t["codigo"], atualizar=atualizar)
            if isinstance(tv, dict) and "erro" in tv:
                resumo.append({"turma": t["nome"], "erro": tv["erro"]})
                continue
            blocos = {
                b["titulo"]: b["itens"]
                for b in tv["blocos"]
                if b["titulo"] in {"Atividades", "Avaliações"}
            }
            resumo.append({"codigo": t["codigo"], "turma": t["nome"], **blocos})
        return resumo
    except SigaaError as e:
        return _erro(e)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
