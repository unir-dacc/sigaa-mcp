"""Instância do servidor MCP e utilitários compartilhados pelas ferramentas.

As ferramentas ficam em ``server.py`` (núcleo) e em ``features/<nome>.py`` (uma
funcionalidade por módulo, carregadas automaticamente).
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__
from .client import SigaaClient

logging.basicConfig(stream=sys.stderr, level=os.environ.get("SIGAA_LOG", "INFO"))

mcp = MCPServer(
    "sigaa",
    version=__version__,
    instructions=(
        "Acesso ao SIGAA da UNIR do próprio estudante: turmas, notas, frequência, turma "
        "virtual e outras consultas. Turmas são identificadas pelo código (ex.: DIN00059) "
        "ou pelo nome; use listar_turmas se não souber o código. Ferramentas que alteram "
        "dados (ex.: enviar_tarefa) exigem confirmação explícita do usuário antes de "
        "serem chamadas com confirmar=true."
    ),
)

#: Ferramentas de consulta.
SOMENTE_LEITURA = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
#: Ferramentas que alteram dados no SIGAA (exigem parâmetro de confirmação).
ESCRITA = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
)

#: Consultas que salvam arquivos localmente (ex.: baixar PDF). Não alteram o SIGAA.
DOWNLOAD_LOCAL = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True
)
#: Pasta padrão para downloads (SIGAA_DOWNLOAD_DIR).
DOWNLOAD_DIR = os.path.expanduser(os.environ.get("SIGAA_DOWNLOAD_DIR", "~/Downloads/sigaa"))

_client: SigaaClient | None = None
_cache: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = float(os.environ.get("SIGAA_CACHE_TTL", "300"))


def get_client() -> SigaaClient:
    global _client
    if _client is None:
        _client = SigaaClient(
            usuario=os.environ.get("SIGAA_USUARIO", ""),
            senha=os.environ.get("SIGAA_SENHA", ""),
            base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
            intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
        )
    return _client


async def cached(
    chave: str, produtor: Callable[[], Awaitable[Any]], atualizar: bool = False
) -> Any:
    """Cache em memória com TTL (``SIGAA_CACHE_TTL``). Não use para ações de escrita."""
    agora = time.monotonic()
    if not atualizar and chave in _cache and agora - _cache[chave][0] < _CACHE_TTL:
        return _cache[chave][1]
    valor = await produtor()
    _cache[chave] = (agora, valor)
    return valor


def invalidar_cache(prefixo: str = "") -> None:
    """Remove entradas do cache (todas, ou as que começam com ``prefixo``)."""
    for k in [k for k in _cache if k.startswith(prefixo)]:
        del _cache[k]


def erro(e: Exception) -> dict[str, str]:
    return {"erro": str(e)}
