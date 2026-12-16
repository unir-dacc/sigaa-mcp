"""Ouvidoria (manifestações) e processos do aluno: parsers (HTML sintético) e fluxo no
FakeSigaa. As páginas vazias seguem o HTML real; a lista de manifestações com dados segue o
JSP público ``ouvidoria/Manifestacao/discente/acompanhar.jsp`` (tabelas aninhadas, linhas
de ``th``, botão-imagem de visualizar); processos e detalhe seguem o padrão
``table.listagem``/``table.visualizacao`` do SIGAA (não vistos com dados)."""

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


def _visualizar(jid: str) -> str:
    """``h:commandButton image="/img/view.gif"`` do JSP (botão-imagem do ``formBusca``)."""
    return (
        f'<input type="image" id="formBusca:{jid}" name="formBusca:{jid}" '
        'src="/sigaa/img/view.gif" title="Visualizar Detalhes da Manifestação"/>'
    )


def _esclarecimento(i: int) -> str:
    return link(
        "formBusca",
        f"j_id_jsp_5_{i}1",
        '<img src="/sigaa/img/email_go.png"/>',
        f"'idManifestacao':'{i}'",
        title="Responder Pedido de Esclarecimento",
    )


_CAB_JSP = """<thead><tr><th style="text-align: center;">Data de Cadastro</th>
<th style="padding-right: 10%; text-align: right;">Número/Ano</th><th>Status</th>
<th>Categoria do Solicitante</th><th>Título</th><th></th><th></th><th></th></tr></thead>"""


def _linha_jsp(i: int, data: str, numero: str, status: str, cat: str, titulo: str, escl: str):
    cor = "linhaPar" if i % 2 else "linhaImpar"
    return f"""<tr class="{cor}"><th style="text-align: center;">{data}</th>
<th style="padding-right: 10%; text-align: right;">{numero}</th>
<th style="text-align: left;"><p style='color:#00AA00; font-weight: bold;'>
{status}</th><th style="text-align: left;">{cat}</th><th style="text-align: left;">{titulo}</th>
<th>{_visualizar(f"j_id_jsp_5_{i}0")}</th><th>{escl}</th><th></th></tr>"""


#: Estrutura do JSP: tabela externa com o caption, grupo "Minhas Manifestações(n)" e a
#: tabela de dados aninhada (linhas de ``th``); depois o grupo de cópias.
COM_DADOS = _manifestacoes(
    3,
    f"""<tr><td colspan="7" class="subFormulario" style="text-align: center;">Minhas
Manifestações(2)</td></tr>
<tr><td><table class="listagem" width="100%" cellpadding="3px">{_CAB_JSP}<tbody>
{_linha_jsp(1, "01/03/2030 10:00", "12/2030", "RESPONDIDA", "Discente", "Sala sem ventilação", "")}
{
        _linha_jsp(
            2,
            "05/04/2030 08:30",
            "34/2030",
            "ESPERANDO ESCLARECIMENTO",
            "Discente",
            "Bebedouro quebrado",
            _esclarecimento(2),
        )
    }
</tbody></table></td></tr>
<tr><td colspan="8" class="subFormulario" style="text-align: center;">Manifestações Copiadas
Para Mim(1)</td></tr>
<tr><td><table class="listagem" width="100%" cellpadding="3px">{_CAB_JSP}<tbody>
{
        _linha_jsp(
            3,
            "07/05/2030 09:00",
            "56/2030",
            "EM ANÁLISE",
            "<i>Manifestação Sigilosa</i>",
            "Iluminação do estacionamento",
            "",
        )
    }
</tbody></table></td></tr>""",
)

#: Variante sem aninhamento e com ``td`` (formato suposto antes do JSP): continua aceita.
COM_DADOS_TD = _manifestacoes(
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


def test_parse_manifestacoes_jsp_tabela_aninhada_com_th():
    """Regressão: a lista real tem a tabela de dados DENTRO da externa e células ``th``; antes
    voltava lista vazia + uma "mensagem" com o texto da tabela inteira."""
    mans, msgs = ouvidoria.parse_manifestacoes(COM_DADOS)
    assert msgs == []
    assert [(m.protocolo, m.assunto, m.data, m.situacao, m.grupo) for m in mans] == [
        (
            "12/2030",
            "Sala sem ventilação",
            "01/03/2030 10:00",
            "RESPONDIDA",
            "Minhas Manifestações",
        ),
        (
            "34/2030",
            "Bebedouro quebrado",
            "05/04/2030 08:30",
            "ESPERANDO ESCLARECIMENTO",
            "Minhas Manifestações",
        ),
        (
            "56/2030",
            "Iluminação do estacionamento",
            "07/05/2030 09:00",
            "EM ANÁLISE",
            "Manifestações Copiadas Para Mim",
        ),
    ]
    assert mans[0].campos == {
        "Data de Cadastro": "01/03/2030 10:00",
        "Número/Ano": "12/2030",
        "Status": "RESPONDIDA",
        "Categoria do Solicitante": "Discente",
        "Título": "Sala sem ventilação",
    }
    assert mans[2].campos["Categoria do Solicitante"] == "Manifestação Sigilosa"


def test_parse_manifestacoes_formato_td_sem_aninhamento():
    mans, msgs = ouvidoria.parse_manifestacoes(COM_DADOS_TD)
    assert msgs == []
    assert [(m.protocolo, m.assunto, m.data, m.situacao) for m in mans] == [
        ("12/2030", "Sala sem ventilação", "01/03/2030", "RESPONDIDA"),
        ("34/2030", "Bebedouro quebrado", "05/04/2030", "EM ANÁLISE"),
    ]
    assert mans[0].campos["Categoria do Assunto"] == "Ensino"
    assert mans[0].grupo is None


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
            {
                # botão-imagem do JSP (``name.x``/``name.y``) e link ``jsfcljs`` (formato td)
                (ACOMPANHAR, "formBusca:j_id_jsp_5_10.x"): DETALHE,
                (ACOMPANHAR, "formBusca:j_id_jsp_5_20.x"): DETALHE,
                (ACOMPANHAR, "formBusca:j_id_jsp_5_10"): DETALHE,
            },
        )
    )


async def test_listar_manifestacoes_total_do_caption():
    c = make_client(_fake())
    r = await ouvidoria.listar_manifestacoes(c)
    assert r["total"] == 3 and len(r["manifestacoes"]) == 3
    assert r["mensagens"] == [] and "ler_manifestacao" in r["observacao"]
    json.dumps(r)
    await c.aclose()


async def test_ler_manifestacao_clica_so_no_visualizar():
    fake = _fake()
    c = make_client(fake)
    r = await ouvidoria.ler(c, "12/2030")
    assert r["resposta"] == "O reparo foi agendado."
    path, dados = fake.posts[-1]
    assert path == ACOMPANHAR
    assert dados["formBusca:j_id_jsp_5_10.x"] == "1" and "formBusca:j_id_jsp_5_10.y" in dados
    # linha com "Responder Pedido de Esclarecimento": só o botão de visualizar é acionado
    await ouvidoria.ler(c, "Bebedouro")
    assert "formBusca:j_id_jsp_5_20.x" in fake.posts[-1][1]
    assert not any("formBusca:j_id_jsp_5_21" in d for _, d in fake.posts)
    await c.aclose()


async def test_ler_manifestacao_formato_td_com_link():
    fake = _fake(COM_DADOS_TD)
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
    r = await ouvidoria.manifestacoes_ouvidoria()
    assert r["total"] == 3 and r["manifestacoes"][2]["grupo"] == "Manifestações Copiadas Para Mim"
    assert (await ouvidoria.ler_manifestacao("Sala"))["protocolo"] == "12/2030"
    assert (await ouvidoria.processos_aluno())["processos"] == []
    assert "erro" in await ouvidoria.ler_manifestacao("inexistente")
