"""E2E de consultas_gerais contra o SIGAA REAL (somente leitura; asserções de formato).

Só envia formulários de BUSCA (por isso não usa ``proibir_envio``). Os códigos usados vêm da
estrutura curricular do próprio estudante; nada é impresso.

uv run --env-file .env pytest -m e2e tests/e2e/test_consultas_gerais.py
"""

import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import consultas_gerais as cg
from sigaa_mcp.features import integralizacao as ig

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

CODIGO = re.compile(r"^[A-Z]{2,6}\d{2,6}[A-Z]?$")
PERIODO = re.compile(r"^\d{4}\.\d$")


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


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def estrutura(client):
    resumo, est = await ig.buscar_estrutura(client)
    return cg.organizar_estrutura(est, resumo)


async def test_estrutura_curricular(estrutura):
    e = estrutura
    assert e["curriculo"]["codigo"] and e["curriculo"]["ch_minima"] > 0
    assert e["periodos"] and all(p["componentes"] for p in e["periodos"])
    nums = [p["periodo"] for p in e["periodos"] if p["periodo"] is not None]
    assert nums == sorted(nums) and nums[0] >= 1
    for p in e["periodos"]:
        assert p["ch_total"] == sum(c["ch"] or 0 for c in p["componentes"])
        for c in p["componentes"]:
            assert CODIGO.match(c["codigo"]) and c["nome"]
    assert e["totais"]["obrigatorios"] > 0
    assert e["integralizacao_do_estudante"]["ch_optativa_pendente"] is not None


async def test_consultar_componente_por_codigo(client, estrutura):
    codigo = estrutura["periodos"][-1]["componentes"][0]["codigo"]
    r = await cg.buscar_componente(client, codigo)
    comp = r["componente"]
    assert comp["codigo"] == codigo and comp["nome"]
    assert comp["ch_total"] is None or comp["ch_total"] > 0
    assert comp["tipo"] and comp["unidade"]
    for chave in ("pre_requisitos", "co_requisitos", "equivalencias"):
        req = comp[chave]
        assert req is None or (req["expressao"] and isinstance(req["componentes"], list))
    for cur in comp["curriculos"]:
        assert cur["codigo"] and cur["obrigatoria"] in (True, False, None)
    assert any(cur["codigo"] == estrutura["curriculo"]["codigo"] for cur in comp["curriculos"])
    assert r["programa"] is None or isinstance(r["programa"], dict)


async def test_consultar_componente_inexistente(client):
    r = await cg.buscar_componente(client, "ZZZ99999", incluir_programa=False)
    assert r["encontrados"] == 0 and r["componentes"] == [] and r["mensagens"]


async def test_consultar_turmas_ofertadas(client, estrutura):
    codigo = estrutura["periodos"][0]["componentes"][0]["codigo"]
    r = await cg.buscar_turmas(client, componente=codigo)
    assert PERIODO.match(r["periodo"])
    assert r["total"] == len(r["turmas"])
    if not r["turmas"]:
        assert r["mensagens"]
    for t in r["turmas"]:
        assert t["componente_codigo"] == codigo and PERIODO.match(t["periodo"])
        assert t["vagas"] is None or t["vagas"] >= 0
        assert isinstance(t["docentes"], list)


async def test_consultar_turmas_sem_resultado(client):
    r = await cg.buscar_turmas(client, componente="ZZZ99999", periodo="2020.1")
    assert r["total"] == 0 and r["periodo"] == "2020.1"
    assert any("Nenhuma turma" in m for m in r["mensagens"])


async def test_optativas_disponiveis(client):
    r = await cg.buscar_optativas(client)
    assert r["curriculo"]["ch_optativa_minima"] is not None
    assert r["total"] == len(r["disponiveis"]) + len(r["em_andamento"]) + len(r["aprovadas"])
    for o in r["disponiveis"]:
        assert CODIGO.match(o["codigo"]) and o["situacao"] in {"nao_cursado", "sem_aprovacao"}


async def test_consultar_curso_e_unidades(client):
    r = await cg.buscar_cursos(client)  # todos os cursos de graduação
    assert r["total"] > 0 and all(c["nome"] for c in r["cursos"])
    assert {c["nivel"] for c in r["cursos"]} == {"GRADUAÇÃO"}
    u = await cg.buscar_unidades(client, tipo="Departamento")
    assert u["total"] > 0
    assert all(x["nome"] and x["ativa"] in (True, None) for x in u["unidades"])
