"""Utilitários de ``app.py``: ``@ferramenta`` (erros centralizados) e ``acao_escrita``."""

import httpx
import pytest
from mcp.server.mcpserver import MCPServer

from sigaa_mcp import app
from sigaa_mcp.erros import SigaaError


@pytest.fixture
def servidor(monkeypatch):
    """Servidor MCP isolado (não polui as ferramentas reais)."""
    s = MCPServer("teste")
    monkeypatch.setattr(app, "mcp", s)
    return s


def _falha(exc: BaseException):
    async def ferramenta_teste(turma: str, periodo: str | None = None) -> dict:
        """Docstring vira a descrição."""
        raise exc

    return ferramenta_teste


@pytest.mark.parametrize(
    ("exc", "esperado"),
    [
        (SigaaError("Turma 'X' não encontrada."), "Turma 'X' não encontrada."),
        (httpx.ReadTimeout("lento"), "O SIGAA demorou demais para responder"),
        (httpx.ConnectError("sem rede"), "Falha de comunicação com o SIGAA (ConnectError)"),
        (
            FileNotFoundError(2, "No such file or directory"),
            "Não foi possível acessar o arquivo local: No such",
        ),
        (KeyError("segredo interno"), "Erro inesperado no servidor sigaa-mcp (KeyError)"),
    ],
)
async def test_ferramenta_converte_excecoes(servidor, exc, esperado):
    f = app.ferramenta(app.SOMENTE_LEITURA)(_falha(exc))
    r = await f("TST00001")
    assert set(r) == {"erro"} and r["erro"].startswith(esperado)
    assert "Traceback" not in r["erro"] and "segredo" not in r["erro"]


async def test_ferramenta_http_status(servidor):
    req = httpx.Request("GET", "https://sigaa.unir.br/x")
    exc = httpx.HTTPStatusError("500", request=req, response=httpx.Response(503, request=req))
    r = await app.ferramenta(app.SOMENTE_LEITURA)(_falha(exc))("T")
    assert r == {"erro": "O SIGAA respondeu com erro HTTP 503; tente novamente mais tarde."}


async def test_ferramenta_registra_com_esquema_e_anotacoes(servidor):
    @app.ferramenta(app.SOMENTE_LEITURA)
    async def consulta(turma: str, periodo: str | None = None, atualizar: bool = False) -> dict:
        """Consulta de teste."""
        return {"turma": turma, "periodo": periodo}

    assert await consulta("A", periodo="2025.1") == {"turma": "A", "periodo": "2025.1"}
    (tool,) = await servidor.list_tools()
    assert tool.name == "consulta" and tool.description == "Consulta de teste."
    assert tool.annotations.read_only_hint is True
    props = tool.input_schema["properties"]
    assert set(props) == {"turma", "periodo", "atualizar"}
    assert tool.input_schema["required"] == ["turma"]
    res = await servidor.call_tool("consulta", {"turma": "B"})
    assert "B" in str(res)


def test_erro_aceita_mensagem_pronta():
    assert app.erro("Período inválido") == {"erro": "Período inválido"}
    assert app.erro(SigaaError("x")) == {"erro": "x"}


def test_chave_turma():
    assert app.chave_turma("freq", " DIN00059 ") == "freq:din00059"
    assert app.chave_turma("freq", "DIN00059", " 2025.1 ") == "freq:din00059:2025.1"


# --------------------------------------------------------------------------- acao_escrita


class Executor:
    def __init__(self, resultado: dict):
        self.resultado = resultado
        self.chamadas = 0

    async def __call__(self) -> dict:
        self.chamadas += 1
        return self.resultado


def _args(executor, **kw):
    base = {
        "previa": {"turma": "T"},
        "problemas": [],
        "confirmar": True,
        "executar": executor,
        "aviso": "Mostre a prévia e peça confirmação.",
        "cache_prefixo": "algo:",
    }
    return base | kw


async def test_acao_escrita_sem_confirmar_so_previa():
    ex = Executor({"confirmado": True})
    r = await app.acao_escrita(**_args(ex, confirmar=False, problemas=["p"]))
    assert r == {
        "executado": False,
        "previa": {"turma": "T"},
        "problemas": ["p"],
        "aviso": "Mostre a prévia e peça confirmação.",
    }
    assert ex.chamadas == 0


async def test_acao_escrita_recusa_com_problemas():
    ex = Executor({"confirmado": True})
    r = await app.acao_escrita(**_args(ex, problemas=["Arquivo vazio.", "Fora do prazo."]))
    assert r == {
        "erro": "Arquivo vazio. Fora do prazo.",
        "executado": False,
        "previa": {"turma": "T"},
    }
    assert ex.chamadas == 0


async def test_acao_escrita_executa_e_invalida_cache():
    app._cache["algo:x"] = (0.0, "velho")
    app._cache["outro:x"] = (0.0, "fica")
    ex = Executor({"confirmado": True, "mensagens": ["Operação realizada com sucesso!"]})
    r = await app.acao_escrita(**_args(ex, chave="enviado"))
    assert r == {
        "enviado": True,
        "confirmado_pelo_sigaa": True,
        "previa": {"turma": "T"},
        "mensagens": ["Operação realizada com sucesso!"],
    }
    assert ex.chamadas == 1
    assert "algo:x" not in app._cache and "outro:x" in app._cache
    app.invalidar_cache()


async def test_acao_escrita_recusada_e_sem_confirmacao():
    r = await app.acao_escrita(
        **_args(Executor({"confirmado": False, "mensagens": ["Prazo encerrado."]}), recusa="Não")
    )
    assert r == {"erro": "Não: Prazo encerrado.", "executado": False, "previa": {"turma": "T"}}
    r = await app.acao_escrita(**_args(Executor({"confirmado": None, "mensagens": []})))
    assert r["executado"] is True and r["confirmado_pelo_sigaa"] is None
    assert "atualizar=true" in r["aviso"]


def test_logs_http_silenciados_por_padrao():
    """URLs com login (salto para o SIPAC) não podem ir para o log por padrão."""
    import logging

    from sigaa_mcp import app  # noqa: F401

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING
