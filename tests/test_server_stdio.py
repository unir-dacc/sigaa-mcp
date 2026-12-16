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
