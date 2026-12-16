"""E2E da feature matricula contra o SIGAA REAL (somente leitura; asserções de formato).

uv run --env-file .env pytest -m e2e tests/e2e/test_matricula.py

Fora do período de matrícula várias páginas voltam ao portal com "Ops! ...": nesse caso o
teste só confere que a lista vem vazia e que há mensagem do SIGAA. Nenhum item "Realizar
..."/"Confirmar"/"Solicitar" é clicado (``proibir_envio`` + checagem dos POSTs).
"""

import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import Navegador, SigaaClient
from sigaa_mcp.features import matricula as mat

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
    pytest.mark.usefixtures("proibir_envio"),
]

_PERIODO = re.compile(r"\d{4}\.\d")
_DATA = re.compile(r"\d{2}/\d{2}/\d{4}")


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


@pytest.fixture(autouse=True)
def so_itens_de_leitura(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Garante que só itens de visualização do menu são clicados."""
    clicados: list[str] = []
    original = Navegador.clicar

    async def clicar(self, pagina, texto, **kw):
        assert texto in mat.ITENS.values(), f"clique inesperado: {texto}"
        assert not re.match(r"\s*(realizar|confirmar|solicitar)", texto, re.IGNORECASE)
        clicados.append(texto)
        return await original(self, pagina, texto, **kw)

    monkeypatch.setattr(Navegador, "clicar", clicar)
    return clicados


def _sem_dados_ou(lista: list, mensagens: list[str]) -> bool:
    """True se a página está "sem dados" (lista vazia com mensagem do SIGAA)."""
    if not lista:
        assert mensagens, "lista vazia sem mensagem do SIGAA"
        assert all(isinstance(m, str) and m for m in mensagens)
        return True
    return False


async def test_comprovante_matricula(client):
    c = mat.parse_comprovante(await mat.html_item(client, "comprovante"))
    if _sem_dados_ou(c.turmas, c.mensagens):
        return
    assert c.numero and c.numero.isdigit()
    assert c.periodo and _PERIODO.fullmatch(c.periodo)
    assert set(c.discente) <= {"curso", "status", "tipo"}
    for t in c.turmas:
        assert t.codigo and re.fullmatch(r"[A-Z]{2,8}\d{2,6}[A-Z]?", t.codigo), t.codigo
        assert t.componente and t.situacao
        assert t.carga_horaria is None or re.fullmatch(r"\d+h", t.carga_horaria)
        for h in t.horarios:
            assert re.fullmatch(r"\S+ \d{2}:\d{2}-\d{2}:\d{2}", h), h
    assert any(t.horarios for t in c.turmas)
    assert c.autenticacao and c.autenticacao.codigo_verificacao


@pytest.mark.parametrize("chave", ["comprovante_ferias", "comprovante_suplementar"])
async def test_comprovantes_ferias_suplementar(client, chave):
    c = mat.parse_comprovante(await mat.html_item(client, chave), chave)
    if not _sem_dados_ou(c.turmas, c.mensagens):
        assert c.numero and all(t.componente for t in c.turmas)


async def test_resultado_processamento(client):
    r = await mat.resultado_processamento(client)
    if _sem_dados_ou(r.turmas, r.mensagens):
        return
    assert r.deferidas + r.indeferidas + r.outras == len(r.turmas)
    for t in r.turmas:
        assert t.deferida in {True, False, None}
        assert t.capacidade is None or t.capacidade > 0
        if t.posicao is not None:
            assert 1 <= t.posicao <= (t.total_processados or 0)
            assert t.situacao_no_processamento
    assert any(t.capacidade for t in r.turmas), "nenhum relatório de processamento lido"


async def test_orientacoes(client):
    o = mat.parse_orientacoes(await mat.html_item(client, "orientacoes"))
    if _sem_dados_ou(o.solicitacoes, o.mensagens):
        return
    for s in o.solicitacoes:
        assert s.codigo and s.componente
        assert s.submetida_em is None or _DATA.fullmatch(s.submetida_em)


async def test_plano(client):
    p = mat.parse_plano(await mat.html_item(client, "plano"))
    if _sem_dados_ou(p.itens, p.mensagens):
        return
    assert p.periodo and _PERIODO.fullmatch(p.periodo)
    for i in p.itens:
        assert i.componente and i.situacao
        assert i.cadastrada_em is None or _DATA.match(i.cadastrada_em)
        assert i.docentes is None or "usuário" not in i.docentes.casefold()


async def test_turmas_proximo_semestre(client):
    r = mat.parse_turmas_proximo_semestre(await mat.html_item(client, "proximo_semestre"))
    assert r.periodo is None or _PERIODO.fullmatch(r.periodo)
    if not _sem_dados_ou(r.turmas, r.mensagens):
        assert all(t.componente for t in r.turmas)


async def test_baixar_comprovante(client, tmp_path: Path):
    try:
        r = await mat.baixar_comprovante(client, "regular", str(tmp_path))
    except mat.SigaaError as e:  # fora do período: sem comprovante
        assert "não emitiu" in str(e)
        return
    caminho = Path(r.caminho)
    assert caminho.parent == tmp_path and r.tamanho == caminho.stat().st_size > 1000
    assert r.mime in {"text/html", "application/pdf"}
