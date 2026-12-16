"""E2E da foto do perfil contra o SIGAA REAL: consulta e PRÉVIA da troca (nunca confirmar=True).

uv run --env-file .env pytest -m e2e tests/e2e/test_foto_perfil.py
"""

import os
import struct
import zlib

import pytest
import pytest_asyncio

from sigaa_mcp import app
from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import foto_perfil as F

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
    app.invalidar_cache("foto_perfil:")
    yield c
    app._client = anterior
    app.invalidar_cache("foto_perfil:")
    await c.aclose()


def _png(largura: int, altura: int) -> bytes:
    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return (
            struct.pack(">I", len(dados))
            + tipo
            + dados
            + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, 0, 0, 0, 0)
    linhas = b"".join(b"\x00" + b"\x80" * largura for _ in range(altura))
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", zlib.compress(linhas))


async def test_foto_perfil(client):
    res = await F.foto_perfil(atualizar=True)
    assert "erro" not in res, res.get("erro")
    assert res["tem_foto"] in {True, False}
    assert set(res["formatos_aceitos"]) >= {"jpg", "png"}
    assert res["tamanho_maximo_local"]
    assert res["dimensao_minima_recomendada"] is None or "x" in res["dimensao_minima_recomendada"]
    assert isinstance(res["confirmacao_exigida"], list)
    assert res["visibilidade"] is None or isinstance(res["visibilidade"], str)
    assert isinstance(res["mensagens"], list)


async def test_previa_alterar_foto_sem_confirmar(client, tmp_path, proibir_envio):
    arq = tmp_path / "previa_teste.png"
    arq.write_bytes(_png(100, 125))
    out = await F.alterar_foto(str(arq))  # confirmar=False, sem data de nascimento nem CPF
    assert "erro" not in out, out.get("erro")
    assert out["alterado"] is False
    p = out["previa"]
    assert p["arquivo"] == "previa_teste.png" and p["tamanho_bytes"] == arq.stat().st_size
    assert (p["formato"], p["dimensoes"]) == ("PNG", "100x125")
    assert p["substitui_foto_atual"] in {True, False}
    assert p["dados_informados"] == []
    # o SIGAA alterna o dado de confirmação; o servidor recarrega buscando "só senha"
    pedidos = [r for r in p["confirmacao_pedida_pelo_sigaa"] if r != "Senha"]
    if pedidos:  # com problemas o aviso manda corrigir (sem token), não confirmar
        assert any(pedidos[0] in x for x in out["problemas"])
        assert out["token_confirmacao"] is None and "corrija" in out["aviso"]
    else:
        assert out["problemas"] == [] and out["token_confirmacao"]
        assert "confirmar=true" in out["aviso"]
    assert proibir_envio == []
