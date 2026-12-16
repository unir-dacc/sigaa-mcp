"""Utilitários compartilhados pelas features do menu Outros (``features/_outros.py``)."""

import pytest

from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import _outros
from sigaa_mcp.parsers import soup_of

from .portal_outros import interna, portal


def test_mensagens_le_ops_do_portal_beta_sem_aviso_global_nem_matricula():
    html = portal(
        "Não existe nenhum processo cujo identificador é sua matricula. Matricula: 1234567"
    )
    assert _outros.mensagens(html) == [
        "Ops! Não existe nenhum processo cujo identificador é sua matricula."
    ]
    assert _outros.eh_portal(html)
    assert not _outros.eh_portal(interna("X", ""))


def test_anonimizar():
    t = _outros.anonimizar(
        "Fone (69) 9999-0000, cpf 123.456.789-09, a@gmail.com, b@unir.br, processo "
        "23118.000123/2030-45, data 15/12/2030"
    )
    assert t == (
        "Fone [telefone omitido], cpf [CPF omitido], [e-mail omitido], b@unir.br, processo "
        "23118.000123/2030-45, data 15/12/2030"
    )


def test_rotulos_pessoais():
    for r in ["Nome", "Nome do Discente", "Discente", "Matrícula", "CPF", "E-mail", "Criada por"]:
        assert _outros.ROTULO_PESSOAL.match(_outros.norm(r)), r
    for r in ["Nome da comunidade", "Assunto", "Documento", "Tipo", "Situação"]:
        assert not _outros.ROTULO_PESSOAL.match(_outros.norm(r)), r


def test_linhas_listagem_sem_thead_com_vazio_grupos_e_aninhadas():
    soup = soup_of(
        """<table class="listagem"><tr><th>Título</th><th>Discente</th><th>Situação</th></tr>
<tr><td colspan="3" class="subFormulario">Grupo A</td></tr>
<tr><td>Um</td><td>FULANO</td><td>OK</td></tr>
<tr><td colspan="3"><i>Nada mais.</i></td></tr>
<tr><td>Dois <table class="listagem"><tr><td>x</td><td>y</td></tr></table></td>
<td>FULANO</td><td>NOK</td></tr></table>
<table class="listagem"><tr class="vazio"><td>Nenhuma.</td></tr></table>"""
    )
    linhas, msgs = _outros.linhas_listagem(soup)
    assert [(ln.campos, ln.grupo) for ln in linhas] == [
        ({"Título": "Um", "Situação": "OK"}, "Grupo A"),
        ({"Título": "Dois x y", "Situação": "NOK"}, "Grupo A"),
    ]
    assert msgs == ["Nada mais.", "Nenhuma."]


def test_pares_rotulo_valor():
    soup = soup_of(
        """<table class="visualizacao"><tr><th>Assunto:</th><td>A</td><th>CPF:</th><td>1</td>
</tr><tr><td class="label">Status</td><td>B</td></tr><tr><td>Data:</td><td>C</td></tr>
<tr><td>sem rótulo</td><td>D</td></tr></table><dl><dt>Resposta</dt><dd>E<br/>F</dd></dl>"""
    )
    assert _outros.pares_rotulo_valor(soup) == {
        "Assunto": "A",
        "Status": "B",
        "Data": "C",
        "Resposta": "E\nF",
    }


def test_escolher():
    itens = ["Alfa 2030", "Beta", "Gama"]
    assert _outros.escolher(itens, "beta", str) == "Beta"
    assert _outros.escolher(itens, "2", str) == "Beta"  # posição tem prioridade sobre trecho
    assert _outros.escolher(itens, "2030", str) == "Alfa 2030"
    assert _outros.escolher(itens, "ga", str) == "Gama"
    assert _outros.escolher(itens, "x", str, outros=lambda i: ["x"] if i == "Gama" else []) == (
        "Gama"
    )
    with pytest.raises(SigaaError, match="ambíguo"):
        _outros.escolher(itens, "a", str)
    with pytest.raises(SigaaError, match="Nada corresponde"):
        _outros.escolher(itens, "delta", str)
    with pytest.raises(SigaaError, match="Informe"):
        _outros.escolher(itens, " ", str)


def test_acao_proibida():
    for t in ["Responder Pedido de Esclarecimento", "Inativar Comunidade Virtual", "Enviar"]:
        assert _outros.ACAO_PROIBIDA.search(t)
    assert not _outros.ACAO_PROIBIDA.search("Visualizar Detalhes da Manifestação")
