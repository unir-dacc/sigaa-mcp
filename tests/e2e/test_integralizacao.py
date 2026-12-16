"""E2E da feature integralizacao contra o SIGAA REAL (somente leitura; asserções de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_integralizacao.py
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import integralizacao as ig
from sigaa_mcp.models import to_dict

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )
    yield c
    await c.aclose()


async def test_integralizacao(client):
    r = await ig.buscar_integralizacao(client)
    assert r.fonte in {"portal_classico", "portal_beta"}
    assert r.percentual_integralizado is not None
    assert 0 <= r.percentual_integralizado <= 100
    for ch in (r.ch_obrigatoria_pendente, r.ch_optativa_pendente, r.ch_total_curriculo):
        assert isinstance(ch, int) and ch >= 0
    assert r.ch_total_curriculo > 0
    assert r.ch_complementar_pendente is None or r.ch_complementar_pendente >= 0
    assert r.semestre_atual is None or re.fullmatch(r"\d{4}\.\d", r.semestre_atual)
    assert r.entrada is None or re.fullmatch(r"\d{4}\.\d", r.entrada)
    assert r.curso
    # nada de matrícula/e-mail no retorno
    texto = json.dumps(to_dict(r), ensure_ascii=False)
    assert "@" not in texto
    assert not re.search(r"\b\d{9,}\b", texto)


async def test_componentes_pendentes(client):
    r = await ig.buscar_pendentes(client)
    assert r.curriculo.get("codigo")
    assert r.total_obrigatorios > 0
    assert r.ch_obrigatoria_pendente_sigaa is None or r.ch_obrigatoria_pendente_sigaa >= 0
    assert isinstance(r.conferido, bool) and r.observacao
    if r.conferido:
        assert r.ch_pendentes_listados == r.ch_obrigatoria_pendente_sigaa
    for c in [*r.pendentes, *r.possivelmente_pendentes]:
        assert re.fullmatch(r"[A-Z]{2,5}\d{3,6}", c.codigo), c.codigo
        assert c.nome and (c.ch is None or c.ch > 0)
        assert c.situacao in {"em_andamento", "nao_cursado", "sem_aprovacao"}
