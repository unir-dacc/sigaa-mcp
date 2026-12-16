"""Servidor MCP (stdio ou HTTP): ferramentas do núcleo + carregamento de ``features/``."""

from __future__ import annotations

import os
import re
from typing import Any

from . import features, parsers
from .app import SOMENTE_LEITURA as _SOMENTE_LEITURA
from .app import cached as _cached
from .app import chave_turma, mcp
from .app import erro as _erro
from .app import ferramenta as _ferramenta
from .app import get_client as _get_client
from .models import to_dict


@_ferramenta(_SOMENTE_LEITURA)
async def listar_turmas(atualizar: bool = False) -> Any:
    """Lista as turmas do semestre atual (código, nome, local, horário)."""

    async def f():
        html = await _get_client().html_portal()
        return to_dict(parsers.parse_turmas_portal(html))

    return await _cached("turmas", f, atualizar)


@_ferramenta(_SOMENTE_LEITURA)
async def consultar_notas(periodo: str | None = None, atualizar: bool = False) -> Any:
    """Notas de todas as disciplinas cursadas (relatório 'Consultar Minhas Notas').

    Args:
        periodo: filtra por período letivo, ex.: "2026.2" (também aceita "2026/2" ou
            "2026-2"). Vazio = todos.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    per = None
    if periodo and periodo.strip():
        per = parsers.normalizar_periodo(periodo)
        if per is None or not re.fullmatch(r"\s*\d{4}\s*[./-]\s*\d\s*", periodo):
            return _erro(f"Período inválido: '{periodo}'. Use o formato AAAA.S (ex.: 2026.2).")

    async def f():
        html = await _get_client().html_relatorio_notas()
        return to_dict(parsers.parse_relatorio_notas(html))

    dados = await _cached("notas", f, atualizar)
    if per:
        dados = [p for p in dados if parsers.normalizar_periodo(p["periodo"]) == per]
    return dados


@_ferramenta(_SOMENTE_LEITURA)
async def consultar_frequencia(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> Any:
    """Mapa de frequência de uma turma: presenças/faltas por aula e percentuais.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores. Vazio =
            semestre atual (ou a única turma com esse código em "Ver turmas anteriores").
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await _get_client().html_turma_menu(turma, "Frequência", periodo)
        return to_dict(parsers.parse_frequencia(html))

    return await _cached(chave_turma("freq", turma, periodo), f, atualizar)


@_ferramenta(_SOMENTE_LEITURA)
async def turma_virtual(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Conteúdo da página inicial da turma virtual: tópicos de aula (com materiais e
    links), notícias, atividades/tarefas e avaliações agendadas.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores. Vazio =
            semestre atual (ou a única turma com esse código em "Ver turmas anteriores").
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await _get_client().html_turma(turma, periodo)
        return to_dict(parsers.parse_turma_virtual(html, turma))

    return await _cached(chave_turma("tv", turma, periodo), f, atualizar)


@_ferramenta(_SOMENTE_LEITURA)
async def atividades_pendentes(atualizar: bool = False) -> Any:
    """Resumo das atividades e avaliações de todas as turmas do semestre, a partir dos
    blocos 'Atividades' e 'Avaliações' de cada turma virtual."""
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


features.carregar()


_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main(argv: list[str] | None = None) -> None:
    """Ponto de entrada. stdio (padrão) serve para clientes locais (Claude, Cursor, VS Code,
    Gemini CLI, Codex...); HTTP (streamable-http) para clientes que só falam com servidores
    remotos/URL."""
    import argparse

    ap = argparse.ArgumentParser(prog="sigaa-mcp", description="Servidor MCP do SIGAA/UNIR")
    ap.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default=os.environ.get("SIGAA_TRANSPORT", "stdio"),
        help="stdio (padrão) ou http (Streamable HTTP em /mcp)",
    )
    ap.add_argument("--host", default=os.environ.get("SIGAA_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SIGAA_PORT", "8000")))
    ap.add_argument(
        "--permitir-rede",
        action="store_true",
        help="permite escutar fora do localhost (PERIGOSO: não há autenticação)",
    )
    args = ap.parse_args(argv)
    if args.transport == "stdio":
        mcp.run()
        return
    if args.host not in _LOOPBACK and not args.permitir_rede:
        ap.error(
            f"--host {args.host} exporia sua conta do SIGAA na rede sem autenticação. "
            "Use 127.0.0.1 ou passe --permitir-rede se souber o que está fazendo."
        )
    mcp.run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
