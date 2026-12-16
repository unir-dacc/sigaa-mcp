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
    def __init__(self, resultado: dict | BaseException):
        self.resultado = resultado
        self.chamadas = 0

    async def __call__(self) -> dict:
        self.chamadas += 1
        if isinstance(self.resultado, BaseException):
            raise self.resultado
        return self.resultado


PARAMS = {"turma": "T", "texto": "Olá"}


def _args(executor, **kw):
    base = {
        "previa": {"turma": "T"},
        "problemas": [],
        "confirmar": True,
        "token": app.gerar_token_confirmacao("fazer_algo", PARAMS),
        "parametros": PARAMS,
        "executar": executor,
        "aviso": "Mostre a prévia e peça confirmação.",
        "consulta": "listar_algo(atualizar=true)",
        "nome_ferramenta": "fazer_algo",
        "cache_prefixo": "algo:",
    }
    return base | kw


async def test_acao_escrita_sem_confirmar_so_previa_com_token():
    ex = Executor({"confirmado": True})
    r = await app.acao_escrita(**_args(ex, confirmar=False, token=None))
    assert r["executado"] is False and r["previa"] == {"turma": "T"} and r["problemas"] == []
    assert r["aviso"].startswith("Mostre a prévia e peça confirmação.")
    assert "token_confirmacao" in r["aviso"]
    assert r["token_validade_segundos"] == int(app.VALIDADE_CONFIRMACAO)
    assert (
        app.verificar_token_confirmacao(r["token_confirmacao"], "fazer_algo", PARAMS, False) is None
    )
    assert ex.chamadas == 0
    # com problemas não há token (não daria para confirmar)
    r = await app.acao_escrita(**_args(ex, confirmar=False, problemas=["p"]))
    assert r["token_confirmacao"] is None and r["problemas"] == ["p"]


async def test_acao_escrita_recusa_com_problemas():
    ex = Executor({"confirmado": True})
    r = await app.acao_escrita(**_args(ex, problemas=["Arquivo vazio.", "Fora do prazo."]))
    assert r == {
        "erro": "Arquivo vazio. Fora do prazo.",
        "executado": False,
        "previa": {"turma": "T"},
    }
    assert ex.chamadas == 0


@pytest.mark.parametrize(
    ("token", "motivo"),
    [
        (None, "falta o token_confirmacao"),
        ("", "falta o token_confirmacao"),
        ("lixo", "inválido"),
        ("outra", "não corresponde"),
        ("parametros", "não corresponde"),
        ("expirado", "expirou"),
    ],
)
async def test_acao_escrita_sem_token_valido_nao_executa(monkeypatch, token, motivo):
    if token == "outra":
        token = app.gerar_token_confirmacao("outra_ferramenta", PARAMS)
    elif token == "parametros":
        token = app.gerar_token_confirmacao("fazer_algo", PARAMS | {"texto": "Outro"})
    elif token == "expirado":
        monkeypatch.setattr(app, "VALIDADE_CONFIRMACAO", -1)
        token = app.gerar_token_confirmacao("fazer_algo", PARAMS)
        monkeypatch.setattr(app, "VALIDADE_CONFIRMACAO", 600.0)
    ex = Executor({"confirmado": True})
    r = await app.acao_escrita(**_args(ex, token=token))
    assert ex.chamadas == 0
    assert r["executado"] is False and r["erro"].startswith("NADA foi feito")
    assert motivo in r["erro"]
    # devolve a prévia de novo, com um token novo que vale
    assert r["previa"] == {"turma": "T"} and r["token_confirmacao"]
    r2 = await app.acao_escrita(**_args(ex, token=r["token_confirmacao"]))
    assert r2["executado"] is True and ex.chamadas == 1


async def test_token_normaliza_parametros_e_e_de_uso_unico():
    tok = app.gerar_token_confirmacao("f", {"a": " Olá ", "b": None, "c": ["x"]})
    # espaços nas pontas, NFD/NFC e "" == None não mudam a ação
    nfd = "Ola\u0301"
    assert app.verificar_token_confirmacao(tok, "f", {"c": ["x"], "b": "", "a": nfd}) is None
    assert "já foi usado" in app.verificar_token_confirmacao(tok, "f", {"a": "Olá", "c": ["x"]})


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


async def test_acao_escrita_recusada_sem_confirmacao_e_extras():
    r = await app.acao_escrita(
        **_args(Executor({"confirmado": False, "mensagens": ["Prazo encerrado."]}), recusa="Não")
    )
    assert r == {"erro": "Não: Prazo encerrado.", "executado": False, "previa": {"turma": "T"}}
    r = await app.acao_escrita(**_args(Executor({"confirmado": None, "mensagens": []})))
    assert r["executado"] is True and r["confirmado_pelo_sigaa"] is None
    assert "listar_algo(atualizar=true)" in r["aviso"]
    r = await app.acao_escrita(
        **_args(Executor({"confirmado": True, "verificado": True, "aviso": "Confira X."}))
    )
    assert r["verificado"] is True and r["aviso"] == "Confira X."
    r = await app.acao_escrita(**_args(Executor({"erro": "Etapa estranha.", "botoes": ["A"]})))
    assert r["erro"] == "Etapa estranha." and r["executado"] is False and r["botoes"] == ["A"]


@pytest.mark.parametrize(
    "exc",
    [
        httpx.ReadTimeout("lento"),
        httpx.ConnectError("caiu"),
        httpx.HTTPStatusError(
            "502",
            request=httpx.Request("POST", "https://x"),
            response=httpx.Response(502, request=httpx.Request("POST", "https://x")),
        ),
        ConnectionResetError(104, "reset"),
        KeyError("bug"),
    ],
)
async def test_acao_escrita_erro_durante_execucao_e_resultado_incerto(exc):
    app._cache["algo:x"] = (0.0, "velho")
    r = await app.acao_escrita(**_args(Executor(exc), chave="enviado"))
    assert r["enviado"] is None and r["resultado_incerto"] is True
    assert r["erro"].startswith("Resultado incerto:")
    assert "PODE ter sido registrada" in r["erro"] and "NÃO repita" in r["erro"]
    assert "listar_algo(atualizar=true)" in r["erro"]
    assert "tente novamente" not in r["erro"]
    assert "algo:x" not in app._cache


async def test_acao_escrita_sigaa_error_na_execucao_propaga():
    with pytest.raises(SigaaError):
        await app.acao_escrita(**_args(Executor(SigaaError("Sessão expirou."))))


async def test_acao_escrita_timeout_maior_durante_a_escrita():
    from sigaa_mcp import client

    vistos = []

    async def executar():
        vistos.append(client.timeout_post(None, False))
        vistos.append(client.timeout_post(None, True))
        return {"confirmado": True}

    assert client.timeout_post(None, False) is None
    assert client.timeout_post(5, True) == 5
    await app.acao_escrita(**_args(executar))
    assert vistos == [client.TIMEOUT_ESCRITA, max(client.TIMEOUT_ESCRITA, client.TIMEOUT_UPLOAD)]
    assert client.timeout_post(None, False) is None


async def test_ferramenta_de_escrita_nunca_sugere_tentar_de_novo(servidor):
    for exc in (
        httpx.ReadTimeout("lento"),
        SigaaError("Sessão do SIGAA expirou durante a navegação; tente novamente."),
        KeyError("x"),
    ):
        r = await app.ferramenta(app.ESCRITA)(_falha(exc))("T")
        assert "tente novamente" not in r["erro"] and "tente de novo" not in r["erro"]
        assert app.CONFIRA_ANTES in r["erro"], r


async def test_ferramenta_informa_o_nome_para_acao_escrita(servidor):
    @app.ferramenta(app.ESCRITA)
    async def fazer_algo(
        texto: str, confirmar: bool = False, token_confirmacao: str | None = None
    ) -> dict:
        """Escrita de teste."""
        return await app.acao_escrita(
            previa={"texto": texto},
            problemas=[],
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={"texto": texto},
            executar=Executor({"confirmado": True}),
            aviso="Mostre.",
            consulta="listar",
        )

    p = await fazer_algo("oi")
    assert (
        app.verificar_token_confirmacao(
            p["token_confirmacao"], "fazer_algo", {"texto": "oi"}, False
        )
        is None
    )
    r = await fazer_algo("oi", confirmar=True, token_confirmacao=p["token_confirmacao"])
    assert r["executado"] is True
    r = await fazer_algo("oi", confirmar=True, token_confirmacao=p["token_confirmacao"])
    assert r["executado"] is False and "já foi usado" in r["erro"]


def test_logs_http_silenciados_por_padrao():
    """URLs com login (salto para o SIPAC) não podem ir para o log por padrão."""
    import logging

    from sigaa_mcp import app  # noqa: F401

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING


def test_sem_token_para_checagens_de_digitos():
    import json
    import re

    from .escrita import sem_token

    token = app.gerar_token_confirmacao("fazer_algo", PARAMS)
    res = {"executado": False, "token_confirmacao": token, "previa": {"lista": [{"a": 1}]}}
    assert re.search(r"\b\d{9,}\b", json.dumps(res))  # o timestamp do token casaria
    limpo = sem_token(res)
    assert limpo == {"executado": False, "previa": {"lista": [{"a": 1}]}}
    assert not re.search(r"\d{9,}", json.dumps(limpo))
    assert "token_confirmacao" in res  # o original não muda
    assert sem_token({"x": [{"token_confirmacao": "1"}, ("t",)]}) == {"x": [{}, ["t"]]}
