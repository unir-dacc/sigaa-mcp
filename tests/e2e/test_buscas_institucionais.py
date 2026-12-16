"""E2E de buscas_institucionais contra o SIGAA REAL (somente consulta; asserções de
formato). Só os formulários de busca/relatório podem ser enviados (``somente_buscas``).
Nenhum nome real fica no código: o docente do relatório vem das sugestões do próprio SIGAA.

uv run --env-file .env pytest -m e2e tests/e2e/test_buscas_institucionais.py
"""

import json
import os
import re

import pytest

from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features import buscas_institucionais as bi

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

BUSCAS = ("/sigaa/stricto/banca_pos/consulta_defesas.jsf", "/sigaa/extrator/lista_publica.jsf")
_MATRICULA = re.compile(r"\b\d{9,}\b")


@pytest.fixture
def somente_buscas(monkeypatch):
    original = Navegador.enviar

    async def enviar(self, sub, files=None, **kw):
        assert files is None and sub.url.split("?")[0].endswith(BUSCAS), sub.url
        return await original(self, sub, files, **kw)

    monkeypatch.setattr(Navegador, "enviar", enviar)


def _cliente() -> SigaaClient:
    return SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )


@pytest.mark.usefixtures("somente_buscas")
async def test_defesas_proximos_dias():
    c = _cliente()
    try:
        r = await bi.buscar_defesas(c, limite=10)
    finally:
        await c.aclose()
    assert set(r.filtros) == {"data_inicio", "data_fim"}
    assert r.defesas or r.mensagens or r.total == 0
    assert len(r.defesas) <= 10 and r.total >= len(r.defesas)
    for d in r.defesas:
        assert d.titulo and d.programa
        assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", d.data or ""), d.data
        assert d.tipo in {"DEFESA", "QUALIFICAÇÃO"} and d.nivel in {"MESTRADO", "DOUTORADO"}
    assert not _MATRICULA.search(json.dumps(bi.to_dict(r)))


@pytest.mark.usefixtures("proibir_envio")
async def test_acervo_docentes():
    c = _cliente()
    try:
        r = await bi.buscar_acervo(c, None, 5)
    except SigaaError as e:  # em 15/12/2026 a página dava erro interno do SIGAA
        assert "erro interno" in str(e) or "não reconhecida" in str(e)
        return
    finally:
        await c.aclose()
    assert r["itens"] or r["mensagens"]


@pytest.mark.usefixtures("somente_buscas")
async def test_carga_horaria_docente():
    c = _cliente()
    try:
        r = await bi.relatorio_ch(c, "maria")  # consulta genérica: devolve candidatos
        if r["docente_encontrado"] is False:
            assert r["candidatos"], r
            r = await bi.relatorio_ch(c, r["candidatos"][0])
    finally:
        await c.aclose()
    assert r["docente_encontrado"] is True
    assert re.fullmatch(r"\d{2}/\d{4} a \d{2}/\d{4}", r["periodo"])
    titulos = [g["titulo"] for g in r["grupos"]]
    assert any("Aulas" in t for t in titulos), titulos
    for g in r["grupos"]:
        for s in g["subgrupos"]:
            assert s["quantidade"] >= len(s["itens"])
            if "Aulas" not in g["titulo"]:
                assert s["itens"] == []  # só aulas são detalhadas
    assert not _MATRICULA.search(json.dumps(r))  # nada de matrícula de orientandos
