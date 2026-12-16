"""E2E de bolsas contra o SIGAA REAL (somente consulta; asserções de formato).

As consultas só clicam em itens de leitura do menu Bolsas (``proibir_envio`` garante que
nenhum formulário é enviado). A busca de oportunidades envia o formulário de BUSCA
(``Navegador.enviar``, só leitura), por isso fica num teste sem ``proibir_envio``.

uv run --env-file .env pytest -m e2e tests/e2e/test_bolsas.py
"""

import json
import os
import re

import pytest

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import bolsas as b

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

_PERIODO = re.compile(r"^\d{4}\.\d$")
_DATA = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def _cliente() -> SigaaClient:
    return SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
        intervalo=float(os.environ.get("SIGAA_INTERVALO", "1.0")),
    )


def _sem_matricula(obj) -> None:
    assert not re.search(r"\b\d{9,}\b", json.dumps(obj, ensure_ascii=False, default=str))


@pytest.mark.usefixtures("proibir_envio")
async def test_consultas_do_menu_bolsas():
    c = _cliente()
    try:
        adesoes, msgs = b.parse_adesoes(await b.html_item(c, b.CONSULTAR_ADESOES))
        assert adesoes or msgs
        for a in adesoes:
            assert a.ano_periodo is None or _PERIODO.match(a.ano_periodo)
            assert a.data_adesao is None or _DATA.match(a.data_adesao)
            assert a.situacao
        _sem_matricula([a.__dict__ for a in adesoes])

        regs, msgs = b.parse_registros_interesse(await b.html_item(c, b.REGISTROS_INTERESSE))
        assert regs or msgs
        assert all(r.descricao and r.status for r in regs)

        for item in (b.MINHAS_BOLSAS, b.VISUALIZAR_ASSINATURAS, b.DESBLOQUEIO_RU):
            consulta = b.parse_consulta(await b.html_item(c, item), item)
            linhas = [linha for t in consulta.tabelas for linha in t.linhas]
            # vazio = lista vazia + mensagem do SIGAA explicando
            assert linhas or consulta.mensagens, item
            _sem_matricula(linhas)

        consulta = b.parse_consulta(await b.html_item(c, b.BOLSA_AUXILIO), b.BOLSA_AUXILIO)
        assert b._tabela(consulta, r"solicita") is not None
    finally:
        await c.aclose()


async def test_oportunidades_de_pesquisa():
    c = _cliente()
    try:
        (r,) = await b.buscar_oportunidades(c, ["pesquisa"])
    finally:
        await c.aclose()
    assert r.tipo == "pesquisa"
    assert r.oportunidades or r.mensagens or r.total_encontrado == 0
    assert r.total_encontrado >= len(r.oportunidades)
    for o in r.oportunidades:
        assert o.titulo and o.tipo == "pesquisa"
        assert o.vagas_remuneradas is None or o.vagas_remuneradas >= 0


@pytest.mark.usefixtures("proibir_envio")
async def test_baixar_declaracao_prioritario(tmp_path):
    c = _cliente()
    try:
        try:
            doc = await b.baixar_prioritario(c, str(tmp_path))
        except b.SigaaError as e:  # conta sem adesão validada: erro explicativo
            assert "declaração" in str(e)
            return
    finally:
        await c.aclose()
    assert doc.mime == "application/pdf" and doc.tamanho > 1000
    arquivo = tmp_path / os.path.basename(doc.caminho)
    assert arquivo.read_bytes()[:5] == b"%PDF-"
    # o nome do arquivo não leva a matrícula (o SIGAA sugere um nome com ela)
    assert re.fullmatch(r"declaracao_prioritario_\d{4}-\d{2}-\d{2}( \(\d+\))?\.pdf", arquivo.name)
