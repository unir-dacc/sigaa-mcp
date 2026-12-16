"""E2E de busca de destinatários, perfil e PRÉVIA de envio contra o SIGAA REAL.

uv run --env-file .env pytest -m e2e tests/e2e/test_caixa_postal_envio.py

NUNCA envia: o clique em "Enviar" e qualquer POST não-AJAX ao formulário de envio fazem o
teste falhar. Asserções só de formato; nenhum nome é impresso.
"""

import json
import os
import re

import pytest
import pytest_asyncio

from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import caixa_postal as cp

from ..escrita import sem_token

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

REF_RE = re.compile(r"^[0-9a-f]{10}$")
LOGIN_RE = re.compile(r"\(\s*[\w.]+\s*\)|\d{11}")


@pytest.fixture(autouse=True)
def sem_envio(monkeypatch):
    """Garantia extra: nenhuma submissão pode enviar a mensagem."""
    original = Navegador.enviar

    async def guardado(self, sub, files=None):
        if "envia_mensagem" in sub.url:
            assert "AJAXREQUEST" in sub.data, "POST não-AJAX ao formulário de envio"
        assert "Enviar" not in sub.data.values(), "clique em Enviar"
        return await original(self, sub, files)

    async def proibido(*a, **k):
        raise AssertionError("envio real proibido em teste")

    monkeypatch.setattr(Navegador, "enviar", guardado)
    monkeypatch.setattr(cp, "_submeter_envio", proibido)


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


def _sem_login(obj) -> None:
    texto = json.dumps(sem_token(obj), ensure_ascii=False)
    assert not re.search(r"\d{11}", texto), "possível CPF/login no retorno"


async def test_buscar_por_sobrenome(client):
    r = await cp.buscar(client, "silva", 5)
    assert r["total"] >= 1
    assert 1 <= len(r["destinatarios"]) <= 5
    for d in r["destinatarios"]:
        assert REF_RE.match(d["ref"])
        assert d["nome"] and not LOGIN_RE.search(d["nome"])
        assert "silva" in cp._norm(d["nome"])
    _sem_login(r)


async def test_buscar_com_curinga(client):
    # % funciona como no SQL LIKE: "%silva" = Silva em qualquer parte do nome
    r = await cp.buscar(client, "%Silva", 5)
    assert r["consultas_sigaa"] == ["%silva"]
    assert r["total"] >= 1 and 1 <= len(r["destinatarios"]) <= 5
    for d in r["destinatarios"]:
        assert REF_RE.match(d["ref"])
        assert "silva" in cp._norm(d["nome"])
    _sem_login(r)
    # sem %, texto que não é o início do nome: repete com % entre as palavras
    r = await cp.buscar(client, "silva santos", 5)
    assert r["consultas_sigaa"][0] == "silva santos"
    if r["consultas_sigaa"][1:]:
        assert r["consultas_sigaa"][1:] == ["%silva%santos"]
    for d in r["destinatarios"]:
        assert all(t in cp._norm(d["nome"]) for t in ("silva", "santos"))
    _sem_login(r)


async def test_perfil_e_previa_de_um_docente(client):
    # um docente das turmas atuais: perfil por nome, depois busca e prévia por ref
    turmas = await _participantes(client)
    docentes = [p for _, _, lista in turmas for p in lista if p.vinculo == "docente"]
    if not docentes:
        pytest.skip("nenhum docente nas turmas atuais")
    p = await cp.perfil(client, docentes[0].nome)
    assert p["encontrado"] is True and p["vinculo"] == "docente"
    assert p["turmas_em_comum"] and REF_RE.match(p["ref"])
    assert isinstance(p["tem_foto"], bool)
    _sem_login(p)
    busca = await cp.buscar(client, docentes[0].nome)
    refs = [d["ref"] for d in busca["destinatarios"]]
    assert p["ref"] in refs, "a ref do perfil e a da busca devem coincidir"
    prev = await cp.enviar(client, [p["ref"]], "Assunto de teste", "Texto de teste")
    assert prev["enviado"] is False and "NADA foi enviado" in prev["aviso"]
    assert prev["previa"]["destinatarios"][0]["vinculo"] == "docente"
    _sem_login(prev)


async def test_perfil_de_discente_com_modal(client):
    turmas = await _participantes(client)
    alunos = [p for _, _, lista in turmas for p in lista if p.vinculo == "discente"]
    alvo = next((p for p in alunos if p.tem_perfil), None)
    if alvo is None:
        pytest.skip("nenhum discente com 'Visualizar Perfil'")
    p = await cp.perfil(client, alvo.nome)
    if "erro" in p:  # homônimos nas turmas
        pytest.skip("nome ambíguo entre participantes")
    assert p["vinculo"] == "discente"
    assert "matricula" not in p
    assert p.get("tipo") is None or isinstance(p["tipo"], str)
    _sem_login(p)


async def _participantes(client):
    async with client.navegar() as nav:
        return await cp._participantes_das_turmas(nav)
