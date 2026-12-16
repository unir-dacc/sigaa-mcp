"""E2E da feature extensao contra o SIGAA REAL (somente leitura; asserções de formato).

Nenhum formulário de escrita é enviado: só a busca de "Consultar Ações" (consulta) usa
``Navegador.enviar``. A carga horária é conferida numa amostra (um membro da equipe e um
público-alvo) para gastar poucas requisições; um único certificado é baixado para tmp_path.

uv run --env-file .env pytest -m e2e tests/e2e/test_extensao.py
"""

import json
import os
import re
from pathlib import Path

import pytest
import pytest_asyncio

from sigaa_mcp.client import SigaaClient
from sigaa_mcp.features import extensao as ex

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.skipif(
        not (os.environ.get("SIGAA_USUARIO") and os.environ.get("SIGAA_SENHA")),
        reason="defina SIGAA_USUARIO/SIGAA_SENHA (uv run --env-file .env pytest -m e2e)",
    ),
]

_DATA = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\b\d{11}\b")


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


def _sem_dados_pessoais(obj) -> None:
    texto = json.dumps(obj, ensure_ascii=False)
    assert not _CPF.search(texto), "CPF/matrícula no retorno"
    assert "@" not in texto, "e-mail no retorno"


async def test_certificados(client):
    r = await ex.buscar_certificados(client, incluir_carga_horaria=False)
    assert r["total"] == len(r["certificados"])
    assert r["certificados"] or r["mensagens"]
    for n, c in enumerate(r["certificados"], start=1):
        assert c["numero"] == n
        assert c["tipo_participacao"] in {"membro_equipe", "publico_alvo", "discente", "outro"}
        assert c["acao"]
        assert set(c["documentos"]) <= {"certificado", "declaracao"}
        for campo in ("inicio", "fim", "data_cadastro"):
            assert c[campo] is None or _DATA.match(c[campo]), (campo, c[campo])
        assert c["carga_horaria"] is None
    _sem_dados_pessoais(r)


async def test_carga_horaria_amostra(client):
    """CH de um membro da equipe (Visualizar) e de um público-alvo (PDF), se houver."""
    async with client.navegar() as nav:
        lista = await ex.abrir_menu(nav, ex.MENU_CERTIFICADOS)
        itens, _ = ex.certificados_com_links(lista.text)
        amostra = []
        for tipo in ("membro_equipe", "publico_alvo"):
            alvo = next(
                (
                    (c, ln)
                    for c, ln in itens
                    if c.tipo_participacao == tipo
                    and ("visualizar" in ln if tipo == "membro_equipe" else "certificado" in ln)
                ),
                None,
            )
            if alvo is not None:
                await ex._carga_horaria(nav, lista, *alvo)
                amostra.append(alvo[0])
    if not amostra:
        pytest.skip("conta sem participações em extensão")
    for c in amostra:
        assert isinstance(c.carga_horaria, int | float) and c.carga_horaria > 0, c.observacao
        assert c.carga_horaria_origem in {"visualizar (CH Total)", "pdf (certificado)"}
    _sem_dados_pessoais(ex.to_dict(amostra))


async def test_baixar_um_certificado(client, tmp_path: Path):
    r = await ex.buscar_certificados(client, incluir_carga_horaria=False)
    com_doc = [c for c in r["certificados"] if c["documentos"]]
    if not com_doc:
        pytest.skip("nenhum certificado/declaração disponível")
    b = await ex.baixar_certificado(client, str(com_doc[0]["numero"]), str(tmp_path))
    caminho = Path(b.caminho)
    assert caminho.parent == tmp_path and caminho.suffix == ".pdf"
    assert caminho.read_bytes()[:4] == b"%PDF"
    assert b.tamanho > 1000 and b.documento in {"certificado", "declaracao"}
    assert b.carga_horaria is None or b.carga_horaria > 0


async def test_minhas_acoes(client):
    r = await ex.buscar_minhas_acoes(client)
    assert r["total"] == len(r["acoes"])
    for a in r["acoes"]:
        assert a["titulo"]
        assert a["codigo"] is None or re.match(r"^[A-Z]{2}[\dx]{3}-\d{4}$", a["codigo"])
        assert a["data_cadastro"] is None or _DATA.match(a["data_cadastro"])
        assert a["documento_disponivel"] in {None, "certificado", "declaracao"}
    _sem_dados_pessoais(r)


@pytest.mark.parametrize(
    ("menu", "parser"),
    [
        ("Meus Planos de Trabalho", ex.parse_planos),
        ("Meus Relatórios", ex.parse_relatorios),
        ("Visualizar Resultados das Inscrições", ex.parse_resultados),
    ],
)
async def test_listas_simples(client, menu, parser):
    itens, msgs = parser(await ex.html_menu(client, menu))
    assert itens or msgs, menu  # vazio = mensagem do SIGAA explicando
    _sem_dados_pessoais(ex.to_dict(itens))


async def test_acoes_busca(client):
    acoes, _ = ex.parse_busca_acoes(await ex.html_busca_acoes(client, "computação", None))
    assert acoes, "a busca por 'computação' deveria achar ações"
    for a in acoes:
        assert a.titulo and a.situacao
        assert a.codigo is None or re.match(r"^[A-Z]{2}[\dx]{3}-\d{4}$", a.codigo)
