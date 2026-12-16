"""Instância do servidor MCP e utilitários compartilhados pelas ferramentas.

As ferramentas ficam em ``server.py`` (núcleo) e em ``features/<nome>.py`` (uma
funcionalidade por módulo, carregadas automaticamente).
"""

from __future__ import annotations

import functools
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__
from .client import SigaaClient
from .erros import SigaaError

logging.basicConfig(stream=sys.stderr, level=os.environ.get("SIGAA_LOG", "INFO"))
# As URLs de algumas requisições levam dados de login (ex.: o salto para o SIPAC usa
# ``logon.do?login=...&passaporte=...``). O httpx/httpcore registram cada URL em INFO/DEBUG:
# por padrão ficam em WARNING. SIGAA_LOG_HTTP=DEBUG reativa (só para depuração local).
for _nome in ("httpx", "httpcore"):
    logging.getLogger(_nome).setLevel(os.environ.get("SIGAA_LOG_HTTP", "WARNING"))
log = logging.getLogger(__name__)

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


def chave_turma(prefixo: str, turma: str, periodo: str | None = None) -> str:
    """Chave de cache por turma (e período, se informado): ``"freq:din00059[:2025.1]"``."""
    per = (periodo or "").strip()
    return f"{prefixo}:{turma.strip().casefold()}" + (f":{per}" if per else "")


def invalidar_cache(prefixo: str = "") -> None:
    """Remove entradas do cache (todas, ou as que começam com ``prefixo``)."""
    for k in [k for k in _cache if k.startswith(prefixo)]:
        del _cache[k]


def mensagem_erro(e: BaseException) -> str:
    """Mensagem legível (sem stack trace nem detalhes internos) para uma exceção."""
    if isinstance(e, SigaaError):
        return str(e)
    if isinstance(e, httpx.TimeoutException):
        return "O SIGAA demorou demais para responder; tente novamente mais tarde."
    if isinstance(e, httpx.HTTPStatusError):
        return (
            f"O SIGAA respondeu com erro HTTP {e.response.status_code}; tente novamente mais tarde."
        )
    if isinstance(e, httpx.HTTPError):
        return f"Falha de comunicação com o SIGAA ({type(e).__name__})."
    if isinstance(e, OSError):
        return f"Não foi possível acessar o arquivo local: {e.strerror or e}"
    return f"Erro inesperado no servidor sigaa-mcp ({type(e).__name__}); veja o log do servidor."


def erro(e: BaseException | str) -> dict[str, str]:
    """``{"erro": "..."}`` para exceções esperadas (``SigaaError``, ``httpx.HTTPError``,
    ``OSError``) ou para uma mensagem pronta."""
    return {"erro": e if isinstance(e, str) else mensagem_erro(e)}


def ferramenta(
    annotations: ToolAnnotations, **opcoes: Any
) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    """Registra uma ferramenta MCP (``mcp.tool``) com tratamento central de erros.

    Qualquer exceção vira ``{"erro": "..."}`` legível (``mensagem_erro``): ``SigaaError``
    pela própria mensagem, ``httpx.HTTPError`` (timeout, HTTP 5xx...), ``OSError`` (arquivo
    local) e, por último, erros inesperados (registrados no log com stack trace, que nunca
    vai para o cliente). Use no lugar de ``@mcp.tool``::

        @ferramenta(SOMENTE_LEITURA)
        async def algo(turma: str, atualizar: bool = False) -> Any:
            ...
    """

    def decorador(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        @functools.wraps(fn)
        async def envoltorio(*args: Any, **kwargs: Any) -> Any:
            try:
                return await fn(*args, **kwargs)
            except (SigaaError, httpx.HTTPError, OSError) as e:
                log.info("%s: %s", fn.__name__, mensagem_erro(e))
                return erro(e)
            except Exception as e:  # nunca deixar stack trace vazar para o cliente
                log.exception("Erro inesperado em %s", fn.__name__)
                return erro(e)

        return mcp.tool(annotations=annotations, **opcoes)(envoltorio)

    return decorador


async def acao_escrita(
    *,
    previa: dict[str, Any],
    problemas: list[str],
    confirmar: bool,
    executar: Callable[[], Awaitable[dict[str, Any]]],
    aviso: str,
    cache_prefixo: str | None = None,
    chave: str = "executado",
    recusa: str = "O SIGAA recusou a operação",
    sem_confirmacao: str = (
        "O SIGAA não exibiu mensagem de sucesso; consulte de novo (atualizar=true) para "
        "conferir se a operação foi registrada."
    ),
) -> dict[str, Any]:
    """Padrão único das ações de ESCRITA no SIGAA (prévia + confirmação no servidor).

    1. ``confirmar=False``: nada é feito; devolve ``{chave: False, "previa", "problemas",
       "aviso"}``. ``aviso`` deve mandar mostrar a prévia ao usuário e pedir confirmação.
    2. ``confirmar=True`` com ``problemas``: recusa sem executar
       (``{"erro", chave: False, "previa"}``).
    3. Executa ``executar()``, que devolve ``{"confirmado": True|False|None, "mensagens"}``
       (``parsers.resultado_operacao`` interpreta a resposta do SIGAA), e invalida o cache
       ``cache_prefixo``. ``False`` vira ``{"erro": "<recusa>: ...", chave: False, "previa"}``;
       senão ``{chave: True, "confirmado_pelo_sigaa", "previa", "mensagens"}`` (+ ``aviso``
       quando o SIGAA não confirmou).

    Chame dentro do ``client.navegar()`` que abriu o formulário (o POST precisa do
    ViewState daquela página).
    """
    if not confirmar:
        return {chave: False, "previa": previa, "problemas": problemas, "aviso": aviso}
    if problemas:
        return {"erro": " ".join(problemas), chave: False, "previa": previa}
    try:
        res = await executar()
    finally:
        if cache_prefixo is not None:
            invalidar_cache(cache_prefixo)
    mensagens = list(res.get("mensagens") or [])
    if res.get("confirmado") is False:
        return {"erro": f"{recusa}: " + "; ".join(mensagens), chave: False, "previa": previa}
    out: dict[str, Any] = {
        chave: True,
        "confirmado_pelo_sigaa": res.get("confirmado"),
        "previa": previa,
        "mensagens": mensagens,
    }
    if not res.get("confirmado"):
        out["aviso"] = sem_confirmacao
    return out
