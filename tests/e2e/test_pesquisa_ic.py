"""E2E de pesquisa_ic contra o SIGAA REAL (somente leitura; asserções de formato).

A busca de projetos envia o formulário de consulta (leitura), por isso só os testes sem
busca usam ``proibir_envio``. Nada é impresso e nenhum valor pessoal é conferido.

uv run --env-file .env pytest -m e2e tests/e2e/test_pesquisa_ic.py
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import pesquisa_ic as p

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

DATA = re.compile(r"\d{2}/\d{2}/\d{4}")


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


@pytest.mark.usefixtures("proibir_envio")
async def test_meus_planos(client):
    r = await p.buscar_planos(client)
    assert r["planos"] or r["mensagens"]
    for plano in r["planos"]:
        assert plano["projeto"] and plano["situacao"]
        assert plano["erro_detalhe"] is None
        assert plano["titulo"]
        for d in (plano["vigencia_inicio"], plano["vigencia_fim"]):
            assert d is None or DATA.fullmatch(d)
    assert not re.search(r"\b\d{9,}\b", str(r))  # nada de matrícula


@pytest.mark.usefixtures("proibir_envio")
async def test_projetos_que_participo(client):
    projetos, msgs = await p.buscar_projetos_que_participo(client)
    assert projetos or msgs
    for x in projetos:
        assert x.titulo


async def test_busca_projetos(client):
    projetos, msgs = await p.buscar_projetos(client, "dados", None)
    assert projetos or msgs
    for x in projetos:
        assert x.titulo and x.codigo
        assert x.data_cadastro is None or DATA.fullmatch(x.data_cadastro)
        assert x.ano is None or re.fullmatch(r"\d{4}", x.ano)


@pytest.mark.usefixtures("proibir_envio")
async def test_relatorios_e_trabalhos(client):
    r = await p.buscar_relatorios(client)
    assert set(r) == {"parcial", "final"}
    for v in r.values():
        assert v["relatorios"] or v["mensagens"]
        for rel in v["relatorios"]:
            assert rel["submetido"] in (True, False, None)
            assert rel["parecer_emitido"] in (True, False, None)
    trabalhos, msgs = await p.buscar_trabalhos_cic(client)
    assert trabalhos or msgs
    for t in trabalhos:
        assert t.titulo and t.edicao and "CIC" in t.edicao


@pytest.mark.usefixtures("proibir_envio")
async def test_certificados_e_download(client, tmp_path: Path):
    lista = await p.listar_certificados(client)
    assert lista.certificados or lista.trabalhos_cic_sem_certificado or lista.mensagens
    for c in lista.certificados:
        assert re.fullmatch(r"c?ic\d+", c.item) and c.titulo
    if not lista.certificados:
        pytest.skip("conta sem certificados de IC/CIC")
    arq = await p.baixar_certificado(client, lista.certificados[0].item, str(tmp_path))
    caminho = Path(arq.caminho)
    assert caminho.parent == tmp_path and caminho.stat().st_size == arq.tamanho > 0
    assert arq.mime == "application/pdf" and caminho.read_bytes()[:5] == b"%PDF-"
