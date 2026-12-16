"""Testa o servidor pelo protocolo MCP real (subprocesso via stdio), sem acessar o SIGAA."""

import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

#: TODAS as ferramentas, por categoria de anotação. Ferramenta nova => acrescente aqui.
SOMENTE_LEITURA = {
    "listar_turmas",
    "consultar_notas",
    "consultar_frequencia",
    "turma_virtual",
    "atividades_pendentes",
    "listar_turmas_anteriores",
    "turma_virtual_anterior",
    "listar_noticias",
    "noticias_recentes",
    "listar_tarefas",
    "listar_materiais",
    "indices_academicos",
    "calendario_academico",
    "listar_aacc",
    "detalhar_aacc",
    "tipos_aacc",
    "plano_de_curso",
    "programa_componente",
    "avaliacoes_turma",
    "integralizacao",
    "componentes_pendentes",
    "emprestimos_ativos",
    "historico_emprestimos",
    "pesquisar_acervo",
    "foruns_turma",
    "topicos_forum_turma",
    "ler_topico_turma",
    "forum_curso",
    "ler_topico_curso",
    "listar_questionarios",
    "listar_enquetes",
    "notas_da_turma",
    "listar_mensagens",
    "buscar_destinatarios",
    "perfil_usuario",
}
DOWNLOAD_LOCAL = {
    "baixar_material",
    "baixar_historico",
    "baixar_atestado_matricula",
    "baixar_declaracao_vinculo",
    "baixar_comprovante_aacc",
    # não altera o SIGAA de forma relevante, mas muda estado (marca a mensagem como lida)
    "ler_mensagem",
}
ESCRITA = {
    "enviar_tarefa",
    "registrar_aacc",
    "renovar_emprestimos",
    "postar_topico_turma",
    "responder_topico_turma",
    "postar_topico_curso",
    "responder_topico_curso",
    "votar_enquete",
    "enviar_mensagem",
}
FERRAMENTAS = SOMENTE_LEITURA | DOWNLOAD_LOCAL | ESCRITA
#: Ferramentas por turma que aceitam ``periodo`` (turmas de semestres anteriores).
COM_PERIODO = {
    "consultar_frequencia",
    "turma_virtual",
    "listar_tarefas",
    "listar_materiais",
    "baixar_material",
    "listar_noticias",
    "turma_virtual_anterior",
    "notas_da_turma",
}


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
