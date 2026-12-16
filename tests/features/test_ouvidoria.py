"""Ouvidoria (manifestações) e processos do aluno: parsers (HTML sintético) e fluxo no
FakeSigaa. As páginas vazias seguem o HTML real; as listas com dados e o detalhe seguem o
padrão ``table.listagem``/``table.visualizacao`` do SIGAA (não vistos com dados)."""

import json

import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import ouvidoria

from ..fake_sigaa import FakeSigaa, make_client
from .portal_outros import interna, link, portal, rotas

ACOMPANHAR = "/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf"
LEGENDA = """<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Detalhes da
Manifestação <img src="/sigaa/img/email_go.png"/>: Responder Pedido de Esclarecimento</div>"""


def _manifestacoes(n: int, linhas: str) -> str:
    return interna(
        "Acompanhar Manifestações",
        f"""<div class="descricaoOperacao"><p>Caro discente,</p></div>
<form action="{ACOMPANHAR}" enctype="application/x-www-form-urlencoded" id="formBusca"
 method="post" name="formBusca"><input name="formBusca" type="hidden" value="formBusca"/>
{LEGENDA}<table cellpadding="3px" class="listagem" width="100%">
<caption>Manifestações Encontradas({n})</caption>{linhas}</table>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id3"/>
</form>""",
    )


VAZIO = _manifestacoes(
    0,
    """<tr class="vazio" style="text-align: center;"><td>
 Não foi encontrada nenhuma manifestação cadastrada para seu usuário.</td></tr>""",
)


def _icones(i: int) -> str:
    ver = link(
        "formBusca",
        f"j_id_jsp_5_{i}0",
        '<img src="/sigaa/img/view.gif"/>',
        f"'idManifestacao':'{i}'",
        title="Visualizar Detalhes da Manifestação",
    )
    responder = link(
        "formBusca",
        f"j_id_jsp_5_{i}1",
        '<img src="/sigaa/img/email_go.png"/>',
        f"'idManifestacao':'{i}'",
        title="Responder Pedido de Esclarecimento",
    )
    return f"<td>{responder}</td><td>{ver}</td>"


COM_DADOS = _manifestacoes(
    2,
    f"""<thead><tr><th>Número/Ano</th><th>Data de Cadastro</th><th>Categoria do Assunto</th>
<th>Assunto</th><th>Status</th><th></th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>12/2030</td><td>01/03/2030</td><td>Ensino</td>
<td>Sala sem ventilação</td><td>RESPONDIDA</td>{_icones(1)}</tr>
<tr class="linhaImpar"><td>34/2030</td><td>05/04/2030</td><td>Infraestrutura</td>
<td>Bebedouro quebrado</td><td>EM ANÁLISE</td>{_icones(2)}</tr></tbody>""",
)

DETALHE = interna(
    "Acompanhar Manifestações &gt; Detalhes",
    """<table class="visualizacao"><caption>Dados da Manifestação</caption>
<tr><th>Número/Ano:</th><td>12/2030</td></tr>
<tr><th>Nome:</th><td>FULANO FICTÍCIO</td></tr>
<tr><th>E-mail:</th><td>fulano@exemplo.com</td></tr>
<tr><th>CPF:</th><td>000.000.000-00</td></tr>
<tr><th>Assunto:</th><td>Sala sem ventilação</td></tr>
<tr><th>Status:</th><td>RESPONDIDA</td></tr>
<tr><th>Manifestação:</th><td>A sala 1 está sem ventilação.<br/>Ligue 99999-0000.</td></tr>
</table>
<table class="visualizacao"><caption>Resposta</caption>
<tr><th>Resposta:</th><td>O reparo foi agendado.</td></tr>
<tr><th>Data da Resposta:</th><td>10/03/2030</td></tr></table>""",
)

PROCESSOS = interna(
    "Consultar Processos do Aluno",
    """<table class="listagem"><caption>Processos (1)</caption><thead><tr>
<th>Processo</th><th>Assunto</th><th>Interessado</th><th>Data de Autuação</th>
<th>Status</th><th>Unidade Atual</th></tr></thead><tbody>
<tr class="linhaPar"><td>99999.000001/2030-01</td><td>Aproveitamento de estudos</td>
<td>FULANO FICTÍCIO</td><td>02/02/2030</td><td>ATIVO</td><td>COORDENAÇÃO FICTÍCIA</td></tr>
</tbody></table>""",
)
PROCESSOS_OPS = portal(
    "Não existe nenhum processo cujo identificador é sua matricula. Matricula: 209900001"
)


# --------------------------------------------------------------------------- unitários


def test_parse_manifestacoes_vazio_real():
    assert ouvidoria.parse_manifestacoes(VAZIO) == (
        [],
        ["Não foi encontrada nenhuma manifestação cadastrada para seu usuário."],
    )


def test_parse_manifestacoes_com_dados():
    mans, msgs = ouvidoria.parse_manifestacoes(COM_DADOS)
    assert msgs == []
    assert [(m.protocolo, m.assunto, m.data, m.situacao) for m in mans] == [
        ("12/2030", "Sala sem ventilação", "01/03/2030", "RESPONDIDA"),
        ("34/2030", "Bebedouro quebrado", "05/04/2030", "EM ANÁLISE"),
    ]
    assert mans[0].campos["Categoria do Assunto"] == "Ensino"


def test_parse_processos_ops_sem_matricula():
    procs, msgs = ouvidoria.parse_processos(PROCESSOS_OPS)
    assert procs == []
    assert msgs == ["Ops! Não existe nenhum processo cujo identificador é sua matricula."]


def test_parse_processos_com_dados_sem_interessado():
    (p,), msgs = ouvidoria.parse_processos(PROCESSOS)
    assert msgs == []
    assert (p.numero, p.assunto, p.data, p.situacao, p.unidade_atual) == (
        "99999.000001/2030-01",
        "Aproveitamento de estudos",
        "02/02/2030",
        "ATIVO",
        "COORDENAÇÃO FICTÍCIA",
    )
    assert "FULANO" not in json.dumps(p.campos, ensure_ascii=False)


def test_parse_processos_layout_desconhecido():
    with pytest.raises(SigaaError, match="layout"):
        ouvidoria.parse_processos(interna("Consultar Processos", "<p>?</p>"))


def test_parse_detalhe_sem_dados_pessoais():
    d = ouvidoria.parse_detalhe_manifestacao(DETALHE)
    assert (d.protocolo, d.assunto, d.situacao) == ("12/2030", "Sala sem ventilação", "RESPONDIDA")
    assert d.manifestacao == "A sala 1 está sem ventilação.\nLigue [telefone omitido]."
    assert d.resposta == "O reparo foi agendado."
    assert d.campos["Data da Resposta"] == "10/03/2030"
    texto = json.dumps(d.__dict__, ensure_ascii=False)
    assert "FULANO" not in texto and "exemplo.com" not in texto and "000.000" not in texto


# --------------------------------------------------------------------------- integração


def _fake(manifestacoes: str = COM_DADOS) -> FakeSigaa:
    return FakeSigaa(
        rotas=rotas(
            {
                "Acompanhar Manifestações": manifestacoes,
                "Consultar Processos do Aluno": PROCESSOS_OPS,
            },
            {(ACOMPANHAR, "formBusca:j_id_jsp_5_10"): DETALHE},
        )
    )


async def test_listar_manifestacoes_total_do_caption():
    c = make_client(_fake())
    r = await ouvidoria.listar_manifestacoes(c)
    assert r["total"] == 2 and len(r["manifestacoes"]) == 2
    json.dumps(r)
    await c.aclose()


async def test_ler_manifestacao_clica_so_no_visualizar():
    fake = _fake()
    c = make_client(fake)
    r = await ouvidoria.ler(c, "12/2030")
    assert r["resposta"] == "O reparo foi agendado."
    path, dados = fake.posts[-1]
    assert path == ACOMPANHAR
    assert "formBusca:j_id_jsp_5_10" in dados and dados["idManifestacao"] == "1"
    # o ícone "Responder Pedido de Esclarecimento" nunca é clicado
    assert not any("formBusca:j_id_jsp_5_11" in d for _, d in fake.posts)
    await c.aclose()


async def test_ler_manifestacao_erros():
    c = make_client(_fake())
    with pytest.raises(SigaaError, match="Nada corresponde"):
        await ouvidoria.ler(c, "99/2030")
    await c.aclose()
    c = make_client(_fake(VAZIO))
    with pytest.raises(SigaaError, match="Não foi encontrada nenhuma manifestação"):
        await ouvidoria.ler(c, "1")
    await c.aclose()


async def test_ler_manifestacao_sem_icone_de_visualizar():
    sem_ver = COM_DADOS.replace('Visualizar Detalhes da Manifestação"', 'Outro"').replace(
        "view.gif", "outro.gif"
    )
    c = make_client(_fake(sem_ver))
    with pytest.raises(SigaaError, match="Ícone de visualização"):
        await ouvidoria.ler(c, "Bebedouro")
    await c.aclose()


async def test_listar_processos_volta_ao_portal():
    c = make_client(_fake())
    r = await ouvidoria.listar_processos(c)
    assert r["total"] == 0 and "Nenhum processo" in r["observacao"]
    assert "209900001" not in json.dumps(r)
    await c.aclose()


async def test_ferramentas(monkeypatch):
    monkeypatch.setattr(app, "_client", make_client(_fake()))
    app.invalidar_cache("ouvidoria:")
    assert (await ouvidoria.manifestacoes_ouvidoria())["total"] == 2
    assert (await ouvidoria.ler_manifestacao("Sala"))["protocolo"] == "12/2030"
    assert (await ouvidoria.processos_aluno())["processos"] == []
    assert "erro" in await ouvidoria.ler_manifestacao("inexistente")
