"""Testa o servidor pelo protocolo MCP real (subprocesso via stdio), sem acessar o SIGAA."""

import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Núcleo; features novas são verificadas nos próprios testes (tests/features/).
FERRAMENTAS = {
    "listar_turmas",
    "consultar_notas",
    "consultar_frequencia",
    "turma_virtual",
    "atividades_pendentes",
}


def _params() -> StdioServerParameters:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SIGAA_")}
    env.update({"SIGAA_USUARIO": "", "SIGAA_SENHA": ""})
    return StdioServerParameters(command=sys.executable, args=["-m", "sigaa_mcp.server"], env=env)


async def test_servidor_lista_ferramentas_somente_leitura():
    async with stdio_client(_params()) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = {t.name: t for t in (await s.list_tools()).tools}
        assert FERRAMENTAS <= set(tools)
        for nome in FERRAMENTAS:
            assert tools[nome].annotations.read_only_hint is True
        for t in tools.values():
            assert t.annotations is not None, f"{t.name} sem annotations"
            assert t.description, f"{t.name} sem descrição"
            # escrita no SIGAA (não idempotente) => confirmação obrigatória
            if not t.annotations.read_only_hint and not t.annotations.idempotent_hint:
                assert "confirmar" in t.input_schema["properties"], t.name


async def test_sem_credenciais_retorna_erro_amigavel():
    async with stdio_client(_params()) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        res = await s.call_tool("listar_turmas", {})
        assert "SIGAA_USUARIO" in res.content[0].text


async def test_transporte_http_lista_ferramentas():
    """Mesmo servidor via Streamable HTTP (para clientes que só aceitam URL)."""
    import asyncio
    import socket

    import httpx
    from mcp.client.streamable_http import streamable_http_client

    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        porta = sk.getsockname()[1]
    p = _params()
    proc = await asyncio.create_subprocess_exec(
        *[sys.executable, "-m", "sigaa_mcp.server", "--transport", "http", "--port", str(porta)],
        env=p.env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        url = f"http://127.0.0.1:{porta}/mcp"
        async with httpx.AsyncClient() as h:
            for _ in range(100):
                try:
                    await h.get(url, timeout=0.2)
                    break
                except httpx.HTTPError:
                    await asyncio.sleep(0.1)
        async with streamable_http_client(url) as streams, ClientSession(*streams[:2]) as s:
            await s.initialize()
            tools = {t.name for t in (await s.list_tools()).tools}
            assert FERRAMENTAS <= tools
    finally:
        proc.terminate()
        await asyncio.wait_for(proc.wait(), timeout=10)


def test_http_recusa_host_externo_sem_flag():
    import subprocess

    r = subprocess.run(
        [sys.executable, "-m", "sigaa_mcp.server", "--transport", "http", "--host", "0.0.0.0"],
        env=_params().env,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode != 0
    assert "permitir-rede" in r.stderr
