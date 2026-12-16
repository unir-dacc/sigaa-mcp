"""Testa o servidor pelo protocolo MCP real (subprocesso via stdio), sem acessar o SIGAA."""

import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


# Ferramentas esperadas, por categoria de anotação. Cada feature nova declara as suas em
# tests/ferramentas/<feature>.py (conjuntos SOMENTE_LEITURA, DOWNLOAD_LOCAL, ESCRITA e,
# opcionalmente, COM_PERIODO); assim agentes em paralelo não editam este arquivo.
def _carregar_ferramentas() -> tuple[set[str], set[str], set[str], set[str]]:
    import importlib
    import pkgutil

    from tests import ferramentas as pacote

    cats: dict[str, set[str]] = {
        "SOMENTE_LEITURA": set(),
        "DOWNLOAD_LOCAL": set(),
        "ESCRITA": set(),
        "COM_PERIODO": set(),
    }
    for info in pkgutil.iter_modules(pacote.__path__):
        mod = importlib.import_module(f"tests.ferramentas.{info.name}")
        for cat, conj in cats.items():
            novos = set(getattr(mod, cat, set()))
            if cat != "COM_PERIODO":
                repetidas = novos & set().union(*(c for k, c in cats.items() if k != "COM_PERIODO"))
                assert not repetidas, f"{info.name}: ferramentas repetidas {repetidas}"
            conj |= novos
    return cats["SOMENTE_LEITURA"], cats["DOWNLOAD_LOCAL"], cats["ESCRITA"], cats["COM_PERIODO"]


SOMENTE_LEITURA, DOWNLOAD_LOCAL, ESCRITA, COM_PERIODO = _carregar_ferramentas()
FERRAMENTAS = SOMENTE_LEITURA | DOWNLOAD_LOCAL | ESCRITA


def _params() -> StdioServerParameters:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SIGAA_")}
    env.update({"SIGAA_USUARIO": "", "SIGAA_SENHA": ""})
    return StdioServerParameters(command=sys.executable, args=["-m", "sigaa_mcp.server"], env=env)


def _checar_ferramentas(tools: dict) -> None:
    """Conjunto exato de ferramentas e anotações coerentes com a categoria."""
    assert set(tools) == FERRAMENTAS, set(tools) ^ FERRAMENTAS
    for t in tools.values():
        a = t.annotations
        assert a is not None, f"{t.name} sem annotations"
        assert t.description, f"{t.name} sem descrição"
        assert a.open_world_hint is True, t.name
        if t.name in SOMENTE_LEITURA:
            assert a.read_only_hint is True, t.name
            assert "confirmar" not in t.input_schema["properties"], t.name
        elif t.name in DOWNLOAD_LOCAL:
            assert (a.read_only_hint, a.destructive_hint, a.idempotent_hint) == (
                False,
                False,
                True,
            ), t.name
        else:  # escrita no SIGAA => não idempotente e com confirmação obrigatória
            assert (a.read_only_hint, a.idempotent_hint) == (False, False), t.name
            props = t.input_schema["properties"]
            assert props["confirmar"]["default"] is False, t.name
            # a confirmação exige o token da prévia (amarrado aos parâmetros)
            assert "token_confirmacao" in props, t.name
            assert props["token_confirmacao"].get("default", "x") is None, t.name
            assert "token_confirmacao" not in t.input_schema.get("required", []), t.name
            assert "token_confirmacao" in t.description, t.name
        if t.name in COM_PERIODO:
            assert "periodo" in t.input_schema["properties"], t.name
            assert "periodo" not in t.input_schema.get("required", []), t.name


async def test_servidor_lista_ferramentas_e_anotacoes():
    async with stdio_client(_params()) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = {t.name: t for t in (await s.list_tools()).tools}
        _checar_ferramentas(tools)


async def test_sem_credenciais_retorna_erro_amigavel():
    async with stdio_client(_params()) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        res = await s.call_tool("listar_turmas", {})
        assert "SIGAA_USUARIO" in res.content[0].text
        # erros esperados viram {"erro": ...} legível em qualquer ferramenta, sem stack trace
        chamadas = {
            "turma_virtual": {"turma": "X", "periodo": "2025.1"},
            "baixar_historico": {},
            "listar_turmas_anteriores": {},
            "enviar_tarefa": {"turma": "X", "tarefa": "Y", "arquivo": __file__},
            "calendario_academico": {"periodo": "ontem"},
        }
        for nome, args in chamadas.items():
            res = await s.call_tool(nome, args)
            texto = "".join(c.text for c in res.content)
            assert '"erro"' in texto and "Traceback" not in texto, (nome, texto)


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
            tools = {t.name: t for t in (await s.list_tools()).tools}
            _checar_ferramentas(tools)
            res = await s.call_tool("listar_turmas", {})
            assert "SIGAA_USUARIO" in res.content[0].text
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
