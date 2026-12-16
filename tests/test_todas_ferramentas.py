"""Nenhuma ferramenta registrada deixa exceção escapar, com o SIGAA lento, fora do ar ou
devolvendo páginas estranhas: a resposta é sempre JSON (``{"erro": ...}`` legível), nunca
"Error executing tool" nem stack trace. Percorre TODAS as ferramentas do servidor, inclusive
as que outras features registrarem depois."""

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

import sigaa_mcp.server  # noqa: F401  (registra as ferramentas do núcleo e das features)
from sigaa_mcp import app

from .fake_sigaa import FakeSigaa, make_client


def _valor(nome: str, esquema: dict[str, Any], arquivo: str, pasta: str) -> Any:
    tipos = {esquema.get("type")} | {o.get("type") for o in esquema.get("anyOf", [])}
    if nome == "arquivo":
        return arquivo
    if nome == "pasta":
        return pasta
    if "array" in tipos:
        return ["X1"]
    if "object" in tipos:
        return {"1": "X1"}
    if "integer" in tipos:
        return 1
    if "number" in tipos:
        return 1.0
    if "boolean" in tipos:
        return False
    return "TST00001"


def _argumentos(tool, arquivo: str, pasta: str) -> dict[str, Any]:
    props = tool.input_schema.get("properties", {})
    return {n: _valor(n, props[n], arquivo, pasta) for n in tool.input_schema.get("required", [])}


def _timeout(req: httpx.Request, dados: dict):
    raise httpx.ReadTimeout("lento", request=req)


def _rede(req: httpx.Request, dados: dict):
    raise httpx.ConnectError("sem rede", request=req)


def _http_500(req: httpx.Request, dados: dict):
    return httpx.Response(500, text="erro interno")


def _html_estranho(req: httpx.Request, dados: dict):
    return httpx.Response(200, html="<html><body><p>Página nova do SIGAA</p></body></html>")


class TudoFalha:
    """Transporte em que toda requisição (inclusive o login) falha."""

    def __init__(self, rota):
        self.rota = rota

    def __call__(self, req: httpx.Request) -> httpx.Response:
        return self.rota(req, {})


CENARIOS = {
    "timeout_no_login": lambda: TudoFalha(_timeout),
    "rede_fora": lambda: TudoFalha(_rede),
    "http_500_no_login": lambda: TudoFalha(_http_500),
    "timeout_depois_do_login": lambda: FakeSigaa(rotas=[_timeout]),
    "http_500_depois_do_login": lambda: FakeSigaa(rotas=[_http_500]),
    "html_estranho_depois_do_login": lambda: FakeSigaa(rotas=[_html_estranho]),
}


@pytest.fixture
def ambiente(monkeypatch, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    arquivo = docs / "comprovante.pdf"
    arquivo.write_bytes(b"%PDF-1.4 teste")
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path / "downloads"))
    app.invalidar_cache()
    yield str(arquivo), str(tmp_path / "saida")
    app.invalidar_cache()


@pytest.mark.parametrize("cenario", sorted(CENARIOS))
async def test_nenhuma_ferramenta_deixa_excecao_escapar(monkeypatch, ambiente, cenario):
    arquivo, pasta = ambiente
    tools = await app.mcp.list_tools()
    assert len(tools) > 40
    falhas = []
    for tool in tools:
        args = _argumentos(tool, arquivo, pasta)
        variantes = [args]
        if "confirmar" in tool.input_schema.get("properties", {}):
            variantes.append(args | {"confirmar": True, "token_confirmacao": "1.ab.cd"})
        for a in variantes:
            transporte = CENARIOS[cenario]()
            client = make_client(transporte) if isinstance(transporte, FakeSigaa) else None
            if client is None:
                from sigaa_mcp.client import SigaaClient

                client = SigaaClient(
                    "aluno", "certa", intervalo=0, transport=httpx.MockTransport(transporte)
                )
            monkeypatch.setattr(app, "_client", client)
            app.invalidar_cache()
            try:
                res = await app.mcp.call_tool(tool.name, a)
            except Exception as e:  # noqa: BLE001  (é exatamente o que o teste procura)
                falhas.append(f"{tool.name}{a}: {type(e).__name__}: {e}")
                continue
            finally:
                await client.aclose()
            texto = "".join(getattr(c, "text", "") for c in res.content)
            if res.is_error or "Traceback" in texto or "Error executing tool" in texto:
                falhas.append(f"{tool.name}: {texto[:200]}")
                continue
            if a.get("confirmar"):  # escrita com token inválido nunca executa
                dados = json.loads(texto)
                executou = [
                    k for k, v in dados.items() if v is True or k in EXECUTADO and v is None
                ]
                if executou or "erro" not in dados:
                    falhas.append(f"{tool.name}: executou sem token válido: {texto[:200]}")
    assert not falhas, "\n".join(falhas)


#: Nomes do campo "executado" das ferramentas de escrita (parâmetro ``chave`` de
#: ``acao_escrita``), lidos do código: ``None`` neles (resultado incerto) também é execução.
EXECUTADO = {"executado"} | set(
    re.findall(
        r'chave="(\w+)"',
        "".join(p.read_text("utf-8") for p in Path(app.__file__).parent.rglob("*.py")),
    )
)
