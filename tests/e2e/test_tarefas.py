"""E2E de tarefas contra o SIGAA REAL: listagem, download do próprio envio e PRÉVIA do envio
(nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_tarefas.py
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp import app, parsers
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import tarefas as T

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    # garantia extra (tests/e2e/conftest.py): qualquer submissão de formulário falha o teste
    pytest.mark.usefixtures("proibir_envio"),
]

DATA_HORA_RE = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    anterior = app._client
    app._client = c
    app.invalidar_cache("tarefas:")
    yield c
    app._client = anterior
    app.invalidar_cache("tarefas:")
    await c.aclose()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def turma_com_tarefas(client):
    turmas = parsers.parse_turmas_portal(await client.html_portal())
    if not turmas:
        pytest.skip("conta sem turmas")
    for t in turmas:
        res = await T.listar_tarefas(t.codigo)
        assert "erro" not in res, res.get("erro")
        if res["tarefas"]:
            return t.codigo, res
    pytest.skip("nenhuma turma com tarefas")


async def test_listar_tarefas(turma_com_tarefas):
    _, res = turma_com_tarefas
    assert isinstance(res["mensagens"], list)
    for t in res["tarefas"]:
        assert t["titulo"]
        assert t["tipo"] in {"individual", "grupo"}
        for campo in ("inicio", "fim"):
            assert t[campo] is None or DATA_HORA_RE.match(t[campo])
        assert t["aberta"] in {True, False, None}
        assert isinstance(t["enviada"], bool) and isinstance(t["corrigida"], bool)
        for a in t["anexos"]:
            assert a["url"].startswith("/sigaa/")


async def test_previa_envio_sem_confirmar(turma_com_tarefas, tmp_path):
    codigo, res = turma_com_tarefas
    alvo = next((t for t in res["tarefas"] if t["aberta"]), res["tarefas"][0])
    arq = tmp_path / "previa_teste.txt"
    arq.write_text("arquivo de teste (não enviado)\n")
    out = await T.enviar_tarefa(codigo, alvo["titulo"], str(arq))  # confirmar=False
    assert "erro" not in out, out.get("erro")
    assert out["enviado"] is False
    p = out["previa"]
    assert p["tarefa"] == alvo["titulo"]
    assert p["arquivo"] == "previa_teste.txt" and p["tamanho_bytes"] == arq.stat().st_size
    assert p["ja_enviada"] == alvo["enviada"]
    if p["aberta"]:
        assert p["tamanho_maximo"], "limite de tamanho não encontrado no formulário real"
        assert out["problemas"] == []
    else:
        assert out["problemas"] and p["mensagens_sigaa"]
    assert "confirmar=true" in out["aviso"]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tarefa_enviada(client):
    """Primeira tarefa com resposta enviada (procura nas turmas atuais; usa o cache)."""
    for t in parsers.parse_turmas_portal(await client.html_portal()):
        res = await T.listar_tarefas(t.codigo)
        assert "erro" not in res, res.get("erro")
        alvo = next((x for x in res["tarefas"] if x["enviada"]), None)
        if alvo is not None:
            return t.codigo, alvo["titulo"]
    pytest.skip("nenhuma tarefa enviada nas turmas atuais")


async def test_listar_com_arquivo_enviado(tarefa_enviada):
    codigo, _ = tarefa_enviada
    res = await T.listar_tarefas(codigo, com_arquivo_enviado=True)
    assert "erro" not in res, res.get("erro")
    for t in res["tarefas"]:
        if t["enviada"]:
            assert isinstance(t["arquivo_enviado"], str) and t["arquivo_enviado"]
        else:
            assert t["arquivo_enviado"] is None


async def test_baixar_envio(tarefa_enviada, tmp_path):
    codigo, titulo = tarefa_enviada
    res = await T.baixar_envio(codigo, titulo, pasta=str(tmp_path))
    assert "erro" not in res, res.get("erro")
    caminho = Path(res["caminho"])
    try:
        assert caminho.parent == tmp_path.resolve()
        assert res["tarefa"] == titulo and res["turma"] == codigo
        assert res["tamanho"] > 0 and caminho.stat().st_size == res["tamanho"]
        assert res["mime"] and "html" not in res["mime"]
        assert res["comentario"] is None or isinstance(res["comentario"], str)
        if res["mime"] == "application/pdf":
            assert caminho.read_bytes()[:4] == b"%PDF"
        # o arquivo baixado é o da própria tarefa (linhas aninhadas na lista)
        lista = await T.listar_tarefas(codigo, com_arquivo_enviado=True)
        nomes = {t["titulo"]: t["arquivo_enviado"] for t in lista["tarefas"]}
        assert nomes[titulo] == res["arquivo"]
    finally:
        caminho.unlink(missing_ok=True)


async def test_baixar_anexo_tarefa(client, tmp_path):
    """Baixa o anexo do professor da primeira tarefa que tiver anexo (turmas atuais)."""
    for t in parsers.parse_turmas_portal(await client.html_portal()):
        res = await T.listar_tarefas(t.codigo)
        alvo = next((x for x in res.get("tarefas", []) if x["anexos"]), None)
        if alvo is None:
            continue
        out = await T.baixar_anexo_tarefa(t.codigo, alvo["titulo"], pasta=str(tmp_path))
        assert "erro" not in out, out.get("erro")
        arq = out["arquivos"][0]
        caminho = Path(arq["caminho"])
        assert caminho.parent == tmp_path.resolve() and caminho.stat().st_size == arq["tamanho"]
        assert arq["tamanho"] > 0 and "html" not in (arq["mime"] or "")
        if arq["mime"] == "application/pdf":
            assert caminho.read_bytes()[:4] == b"%PDF"
        return
    pytest.skip("nenhuma tarefa com anexo nas turmas atuais")
