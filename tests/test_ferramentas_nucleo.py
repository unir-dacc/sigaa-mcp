"""Ferramentas do núcleo (``server.py``) chamadas direto, contra o FakeSigaa."""

import pytest

from sigaa_mcp import app, server

from .fake_sigaa import FakeSigaa, make_client


@pytest.fixture
def fake(monkeypatch):
    fake = FakeSigaa()
    client = make_client(fake)
    monkeypatch.setattr(server, "_get_client", lambda: client)
    app.invalidar_cache()
    yield fake
    app.invalidar_cache()


async def test_frequencia_de_turma_antiga_com_periodo(fake):
    r = await server.consultar_frequencia("TST00010", periodo="2024.1")
    assert r["resumo"]["Presenças Registradas"] == "74"
    assert ("/sigaa/portais/discente/turmas.jsf", "ID10B") in [
        (p, d.get("frontEndIdTurma")) for p, d in fake.posts
    ]
    assert "freq:tst00010:2024.1" in app._cache


async def test_turma_virtual_atual_e_antiga(fake):
    atual = await server.turma_virtual("TST00001")
    assert atual["turma"] == "TST00001" and atual["topicos"]
    antiga = await server.turma_virtual("TST00009")  # sem período: única no histórico
    assert antiga["blocos"]
    r = await server.turma_virtual("TST00010")
    assert "erro" in r and "informe o período" in r["erro"]


@pytest.mark.parametrize("periodo", ["2026.2", "2026/2", " 2026.2 ", "2026-2"])
async def test_consultar_notas_normaliza_periodo(fake, periodo):
    r = await server.consultar_notas(periodo=periodo)
    assert [p["periodo"] for p in r] == ["2026.2"]


@pytest.mark.parametrize("periodo", ["ontem", "2026", "2026.2.1", "26.2"])
async def test_consultar_notas_periodo_invalido(fake, periodo):
    r = await server.consultar_notas(periodo=periodo)
    assert "Período inválido" in r["erro"]
    assert fake.posts == []  # nem acessou o SIGAA


async def test_erros_legiveis(fake):
    r = await server.turma_virtual("NAO00000")
    assert r["erro"].startswith("Turma 'NAO00000' não encontrada")
    r = await server.consultar_frequencia("TST00001", periodo="ontem")
    assert r == {"erro": "Período inválido: 'ontem'. Use o formato AAAA.S."}


async def test_atividades_pendentes(fake):
    r = await server.atividades_pendentes()
    assert [t["codigo"] for t in r] == ["TST00001", "TST00002"]
    assert r[0]["Atividades"] == ["07/12 - Nova tarefa: Projeto Final"]
