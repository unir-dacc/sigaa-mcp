"""Avaliação Institucional: parsers (HTML sintético com a estrutura real) e fluxo contra o
FakeSigaa (prévia sem POST, salvar parcial, finalizar, respostas inválidas, fora do período).
"""

from __future__ import annotations

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import avaliacao_institucional as A
from sigaa_mcp.parsers import extract_messages, resultado_operacao

from ..escrita import confirmar
from ..fake_sigaa import PORTAL_PATH, FakeSigaa, make_client

# ----------------------------------------------------------------------------- fixtures

LOGOFF = '<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>'
AVISO_GLOBAL = """
<div class="alert alert-warning alert-dismissible" role="alert">
  <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar</span>
  </button><div class="conteudo"><ul><li>O sistema será reiniciado às 22:00.</li></ul></div>
</div>"""


def _menu(jid: str, texto: str) -> str:
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs(document.'
        f"getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\"> {texto} </a>"
    )


def portal(alerta: str = "") -> str:
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{alerta}{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="/sigaa/portais/discente/beta/discente.jsf">
  <input type="hidden" name="form" value="form">
  <input type="hidden" name="javax.faces.ViewState" value="j_id1">
  <ul><li><a href="#">Avalia&#231;&#227;o Institucional</a><ul>
    <li>{_menu("j_id_jsp_1_24", "Preencher a Avalia&#231;&#227;o Institucional")}</li>
    <li>{_menu("j_id_jsp_1_25", "Rever a Avalia&#231;&#227;o Anterior")}</li>
    <li>{_menu("j_id_jsp_1_26", "Consultar o Resultado da Avalia&#231;&#227;o")}</li>
    <li>{_menu("j_id_jsp_1_27", "Observa&#231;&#245;es sobre as minhas Turmas")}</li>
  </ul></li></ul>
</form></body></html>"""


OPS = """
<div class="alert alert-danger alert-dismissible" role="alert">
  <button type="button" class="close"><span>&times;</span><span class="sr-only">Fechar</span>
  </button><div class="conteudo"><p><b>Ops!</b></p>
  <ul><li>N&#227;o h&#225; resultados liberados para consulta.</li></ul></div>
</div>"""


def _linha_lista(ano, formulario, per, ead, periodo, n, acao="Preencher", forms="form"):
    return f"""
  <tr class="linhaPar">
    <td style="text-align: center">{ano}</td><td>{formulario}</td>
    {f"<td>{per}</td>" if per is not None else ""}
    <td style="text-align: center">{ead}</td><td style="text-align: center">{periodo}</td>
    <td width="5%"><a href="#" id="{forms}:{acao.lower()}{n}" onclick="if(typeof jsfcljs ==
      'function'){{jsfcljs(document.getElementById('{forms}'),{{'{forms}:{acao.lower()}{n}':
      '{forms}:{acao.lower()}{n}','id':'{n}'}},'');}}return false">
      <img src="/sigaa/img/seta.gif" title="{acao} Avalia&#231;&#227;o Institucional"/></a></td>
  </tr>"""


def lista(linhas: str = "") -> str:
    return f"""<html><body>{LOGOFF}
<div id="painel-mensagens">{AVISO_GLOBAL}</div>
<form id="form" name="form" method="post" action="/sigaa/avaliacao/calendario/lista.jsf">
  <input type="hidden" name="form" value="form"/>
  <h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Lista de Avalia&#231;&#245;es
  Institucionais</h2>
  <div class="infoAltRem"><img src="/sigaa/img/seta.gif"/>: Preencher Avalia&#231;&#227;o
  Institucional</div>
  <table class="formulario" width="100%"><caption>Lista de Avalia&#231;&#245;es Institucionais
  </caption>
    <thead><tr><td>Ano-Per&#237;odo</td><td>Formul&#225;rio</td><td>Perfil Entrevistado</td>
      <td>Ensino &#224; Dist&#226;ncia</td><td>Per&#237;odo de Resposta</td><td></td></tr></thead>
    <tbody>{linhas}</tbody>
    <tfoot><tr><td colspan="6"><input type="submit" name="form:j_id_jsp_2_20" value="Cancelar"
      onclick="return confirm('Deseja cancelar?');"/></td></tr></tfoot>
  </table>
  <input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3"/>
</form></body></html>"""


LINHA_ABERTA = _linha_lista(
    "2026.2", "AVALIA&#199;&#195;O DOCENTE PELO DISCENTE", "DISCENTE", "N&#227;o",
    "01/01/2020 &#224; 31/12/2099", 900,
)  # fmt: skip
LINHA_INST = _linha_lista(
    "2026.2", "AVALIA&#199;&#195;O INSTITUCIONAL DISCENTE", "DISCENTE", "Sim",
    "01/01/2020 &#224; 31/12/2099", 901,
)  # fmt: skip

INTRO = f"""<html><body>{LOGOFF}
<div id="conteudo"><h2>Avalia&#231;&#227;o Institucional</h2>
<form id="intro" name="intro" method="post" action="/sigaa/avaliacao/introDiscente.jsf">
  <input type="hidden" name="intro" value="intro">
  <input type="hidden" name="javax.faces.ViewState" value="j_id4">
  <p>Texto de apresenta&#231;&#227;o fict&#237;cio.</p>
  <a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById(
    'intro'),{{'intro:abrir':'intro:abrir'}},'');}}return false">Preencher Avalia&#231;&#227;o</a>
</form></div></body></html>"""

ESCALA = "".join(
    f'<option value="{v}">{r}</option>'
    for v, r in [("10", "10"), ("9", "9"), ("8", "8"), ("1", "1"), ("0", "0"), ("-1", "N/A")]
)


def _select(nome: str, sel: str | None = None, disabled: bool = False) -> str:
    ops = ESCALA.replace(f'value="{sel}"', f'value="{sel}" selected="selected"') if sel else ESCALA
    dis = ' disabled=""' if disabled else ""
    return f'<td style="text-align: center;" width="50"><select name="{nome}"{dis}>' \
        f'<option value=""></option>{ops}</select></td>'  # fmt: skip


def _escolha(pid, letra, valor, rotulo, tipo="radio", checked=False, livre=False, dis=False):
    extra = (
        f' <input type="text" name="c_{pid}" maxlength="60" size="30" value=""'
        f"{' disabled' if dis else ''}/>"
        if livre
        else ""
    )
    return f"""
    <tr class="pergunta linhaPar">
      <td style="text-align: right;" width="10px"><input type="{tipo}" name="p_{pid}"
        value="{valor}"{' checked="checked"' if checked else ""}{" disabled" if dis else ""}/></td>
      <td style="text-align: right;" width="2%">{letra})</td>
      <td width="395">{rotulo}{extra}</td>
    </tr>"""


def formulario(editavel: bool = True, salvo: bool = False) -> str:
    """Formulário com 2 dimensões: escala por turma (2 turmas + turma com 2 docentes) e
    múltipla escolha; comentários por turma e geral; trancamento; botões Salvar/Finalizar."""
    d = not editavel
    t = "radio" if editavel else "checkbox"
    botoes = (
        """
  <table class="botoes"><tr><td>
    <a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById(
      'form'),{'form:salvar':'form:salvar'},'');}return false">Salvar</a>
    <a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById(
      'form'),{'form:finalizar':'form:finalizar'},'');}return false">Finalizar</a>
    <input type="submit" name="form:cancelar" value="Cancelar"/>
  </td></tr></table>"""
        if editavel
        else ""
    )
    acao = "/sigaa/avaliacao/discente.jsf" if editavel else "/sigaa/avaliacao/view_discente.jsf"
    obs = 'onkeyup="if (this.value.length &gt; 600) this.value = this.value.substring(0, 600);"'
    return f"""<html><body>{LOGOFF}
<div id="conteudo">
<form id="form" name="form" method="post" action="{acao}">
  <input type="hidden" name="form" value="form"/>
  <input type="hidden" name="aba" id="aba"/>
  <h2><a href="/sigaa/verPortalDiscente.do">Portal Discente</a> &gt; Question&#225;rio da
  Avalia&#231;&#227;o da Doc&#234;ncia pelo Aluno</h2>
  <div class="descricaoOperacao"><p>Avalie com sinceridade (texto fict&#237;cio).</p></div>
  <div class="reduzido" id="dimensoes-avaliacao-100">
   <div class="ytab-wrap"><table class="ytab-strip"><tbody><tr><td class="on"><a href="#">
     <span class="ytab-text">Dimens&#227;o 1</span></a></td></tr></tbody></table></div>
   <div class="aba" id="dim100">
    <h3>Avalia&#231;&#227;o do Professor pelo Aluno</h3>
    <table width="100%"><tr style="background-color: #FFFFE4">
      <td valign="top" width="3%">1.1</td><td style="text-align: left;"><p>Docentes do
      per&#237;odo.</p></td></tr></table>
    <table class="turma" width="100%"><tr><td width="425"></td>
      <td><a href="javascript:void(0);" onclick="PainelTurma.show(11)"
        title="111 - DOCENTE UM">TST00001</a></td>
      <td><a href="javascript:void(0);" onclick="PainelTurma.show(12)"
        title="222 - DOCENTE DOIS">TST00002</a></td><td></td></tr></table>
    <table width="100%"><tr class="pergunta linhaPar">
      <td width="425">1.1.1. O plano de ensino foi apresentado?</td>
      {_select("p_10_501", "10" if salvo else None, d)}{_select("p_10_502", "9", d)}<td></td>
    </tr></table>
    <table width="100%"><tr class="pergunta linhaImpar">
      <td width="425">1.1.2. A metodologia foi adequada?</td>
      {_select("p_11_501", "8" if salvo else None, d)}{_select("p_11_502", None, d)}<td></td>
    </tr></table>
    <h4>Turmas com mais de um professor</h4>
    <table><tr>
      <td><a onclick="PainelTurma.show(13)">TST00003 - COMPONENTE</a></td>
      <td><acronym title="333 - DOCENTE TRES">TRES</acronym></td>
      <td><acronym title="444 - DOCENTE QUATRO">QUATRO</acronym></td>
    </tr></table>
    <table><tr class="pergunta">
      <td>1.1.1. O plano de ensino foi apresentado?</td>
      {_select("p_10_601", None, d)}{_select("p_10_602", None, d)}
    </tr></table>
   </div>
   <div class="aba" id="dim200">
    <h3>AVALIA&#199;&#195;O DA INSTITUI&#199;&#195;O</h3>
    <table width="100%"><tr style="background-color: #FFFFE4">
      <td valign="top" width="3%">2.1</td><td><p><strong>Infraestrutura.</strong></p></td>
    </tr></table>
    <table width="100%">
      <tr><td colspan="12" width="425">2.1.1. A biblioteca atende &#224;s necessidades?</td></tr>
      {_escolha(20, "a", "7001", "Sim", t, checked=salvo, dis=d)}
      {_escolha(20, "b", "7002", "N&#227;o", t, dis=d)}
      {_escolha(20, "c", "7003", "Outros?", t, livre=True, dis=d)}
    </table>
    <table width="100%">
      <tr><td colspan="12" width="425">2.1.2. Os laborat&#243;rios atendem?</td></tr>
      {_escolha(21, "a", "7011", "Sempre", t, dis=d)}
      {_escolha(21, "b", "7012", "Nunca", t, dis=d)}
    </table>
   </div>
  </div>
  <div class="reduzido" id="dimensao-comentario"><div class="aba" id="comentario">
    <h3>ESPA&#199;O DESTINADO PARA COMENT&#193;RIOS OPCIONAIS</h3>
    Realizou trancamento de disciplina(s) neste per&#237;odo letivo?
    <input type="radio" name="form:trancamento" id="tr1" value="true"{" disabled" if d else ""}/>
    <label for="tr1">Sim</label>
    <input type="radio" name="form:trancamento" id="tr2" value="false" checked="checked"
      {" disabled" if d else ""}/><label for="tr2">N&#227;o</label>
    <center><h5>Deseja comentar sobre quais disciplinas/professores?</h5>
    <table width="100%">
      <tr><td><input type="checkbox" onclick="mostrar()"/> TST00001  - DOCENTE UM<br/>
        <div id="obs_ts_501" style="display: none;"><textarea cols="105" id="obs_501"
          name="obs_501" {obs}>{"Coment&#225;rio salvo" if salvo else ""}</textarea></div></td></tr>
      <tr><td><input type="checkbox" onclick="mostrar()"/> TST00002  - DOCENTE DOIS<br/>
        <div><textarea cols="105" name="obs_502" {obs}></textarea></div></td></tr>
      <tr><td><input type="checkbox"/>TST00003 - TRES, QUATRO
        <div><select name="opcao_tmd_601"><option value="0">Nenhum</option>
          <option value="601">TRES</option><option value="602">QUATRO</option>
          <option value="-1">Todos</option></select>
        <textarea name="obs_tmd_601" {obs}></textarea></div></td></tr>
    </table>
    <h5>Coment&#225;rios gerais</h5>
    <textarea cols="105" rows="8" name="form:j_id_jsp_9_3"{" disabled" if d else ""}></textarea>
    </center>
  </div></div>
  {botoes}
  <input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id5"/>
</form></div></body></html>"""


def pagina_msg(classe: str, texto: str) -> str:
    return f"""<html><body>{LOGOFF}<div id="painel-erros"><ul class="{classe}"><li>{texto}
    </li></ul></div><div id="conteudo"><h2>Portal Discente</h2></div></body></html>"""


SUCESSO = pagina_msg("info", "Avalia&#231;&#227;o Institucional cadastrado(a) com sucesso!")
ERRO = pagina_msg("erros", "Responda todas as perguntas obrigat&#243;rias.")
JA_REALIZADA = pagina_msg("erros", "Avalia&#231;&#227;o Institucional j&#225; realizada.")

LISTA_ANTERIOR = (
    lista(
        _linha_lista("2026.1", "AVALIA&#199;&#195;O DO PROFESSOR PELO ALUNO", None, "N&#227;o",
                     "22/07/2026 &#224; 02/08/2026", 101, "Rever", "j_id_1")
        + _linha_lista("2025.2", "AVALIA&#199;&#195;O INSTITUCIONAL DISCENTE", None, "N&#227;o",
                       "02/12/2025 &#224; 27/01/2026", 102, "Rever", "j_id_1")
    )
    .replace('id="form" name="form"', 'id="j_id_1" name="j_id_1"')
    .replace("calendario/lista.jsf", "calendario/lista_anterior.jsf")
    .replace("<td>Perfil Entrevistado</td>", "")
)  # fmt: skip

ACESSO_NEGADO = """<html><body><table><tr><td class="erro" align="center"><br><img
  src="/shared/img/erro_autorizacao.gif" /><br><font color="white"> Acesso Negado<br>
  Usu&#225;rio N&#227;o Autorizado<br><br></font></td></tr></table></body></html>"""

RESULTADO = f"""<html><body>{LOGOFF}<div id="conteudo">
<h2><a href="#">Portal do Discente</a> &gt; Resultado da Avalia&#231;&#227;o</h2>
<table class="listagem"><caption>Resultados</caption>
  <thead><tr><th>Ano-Per&#237;odo</th><th>Turma</th><th>M&#233;dia</th><th></th></tr></thead>
  <tbody><tr class="linhaPar"><td>2026.1</td><td>TST00001</td><td>8,5</td>
    <td><a href="#" onclick="jsfcljs(document.getElementById('f'),{{'f:v':'f:v'}},'')">
    <img title="Visualizar"/></a></td></tr></tbody>
</table></div></body></html>"""


# ----------------------------------------------------------------------------- unitários


def test_parse_lista_vazia_e_com_linhas():
    assert A.parse_lista(lista()) == []
    itens = A.parse_lista(lista(LINHA_ABERTA + LINHA_INST))
    a, link = itens[0]
    assert a.ano_periodo == "2026.2" and a.formulario == "AVALIAÇÃO DOCENTE PELO DISCENTE"
    assert a.perfil == "DISCENTE" and a.ensino_a_distancia is False
    assert (a.inicio, a.fim, a.no_prazo) == ("2020-01-01", "2099-12-31", True)
    assert a.acao == "Preencher Avaliação Institucional" and link is not None
    assert itens[1][0].ensino_a_distancia is True
    with pytest.raises(SigaaError, match="não encontrada"):
        A.parse_lista("<html><body><p>outra página</p></body></html>")


def test_parse_lista_anterior_sem_perfil():
    itens = A.parse_lista(LISTA_ANTERIOR)
    assert [(a.ano_periodo, a.perfil, a.no_prazo) for a, _ in itens] == [
        ("2026.1", None, False),
        ("2025.2", None, False),
    ]
    assert itens[0][0].periodo_resposta == "22/07/2026 à 02/08/2026"
    assert itens[0][0].acao == "Rever Avaliação Institucional"


def test_escolher_avaliacao():
    itens = A.parse_lista(lista(LINHA_ABERTA + LINHA_INST))
    assert A.escolher_avaliacao(itens, "institucional")[0].formulario.endswith("DISCENTE")
    assert A.escolher_avaliacao(itens, "2")[0] is itens[1][0]
    assert A.escolher_avaliacao(itens, "2026.2 docente")[0] is itens[0][0]
    with pytest.raises(SigaaError, match="ambígua"):
        A.escolher_avaliacao(itens, "2026.2")
    with pytest.raises(SigaaError, match="mais de uma"):
        A.escolher_avaliacao(itens, None)
    with pytest.raises(SigaaError, match="não encontrada"):
        A.escolher_avaliacao(itens, "2019.1")
    with pytest.raises(SigaaError, match="Nenhuma"):
        A.escolher_avaliacao([], None)


def test_parse_formulario_editavel():
    f = A.parse_formulario(formulario(salvo=True))
    assert f is not None and f.somente_leitura is False
    assert f.titulo == "Questionário da Avaliação da Docência pelo Aluno"
    assert f.action == "/sigaa/avaliacao/discente.jsf"
    assert f.dimensoes[:2] == ["Avaliação do Professor pelo Aluno", "AVALIAÇÃO DA INSTITUIÇÃO"]
    por_id = {p.id: p for p in f.perguntas}
    p10 = por_id["10"]
    assert (p10.numero, p10.texto, p10.tipo) == (
        "1.1.1",
        "O plano de ensino foi apresentado?",
        "nota_por_turma",
    )
    assert p10.grupo == "1.1 Docentes do período." and p10.dimensao.startswith("Avaliação do")
    assert [o.rotulo for o in p10.opcoes] == ["10", "9", "8", "1", "0", "N/A"]
    assert [(t.turma, t.docente, t.resposta, t.campo) for t in p10.turmas] == [
        ("TST00001", "DOCENTE UM", "10", "p_10_501"),
        ("TST00002", "DOCENTE DOIS", "9", "p_10_502"),
        ("TST00003 - COMPONENTE", "DOCENTE TRES", None, "p_10_601"),
        ("TST00003 - COMPONENTE", "DOCENTE QUATRO", None, "p_10_602"),
    ]
    p20 = por_id["20"]
    assert (p20.numero, p20.tipo, p20.resposta, p20.multipla) == ("2.1.1", "escolha", "Sim", False)
    assert [(o.letra, o.rotulo, o.aceita_texto) for o in p20.opcoes] == [
        ("a", "Sim", False),
        ("b", "Não", False),
        ("c", "Outros?", True),
    ]
    assert (p20.campo_complemento, p20.limite_complemento) == ("c_20", 60)
    assert p20.grupo == "2.1 Infraestrutura."
    tranc = por_id["form:trancamento"]
    assert tranc.texto.startswith("Realizou trancamento") and tranc.resposta == "Não"
    assert [o.rotulo for o in tranc.opcoes] == ["Sim", "Não"]
    com = {c.campo: c for c in f.comentarios}
    assert (com["obs_501"].turma, com["obs_501"].limite, com["obs_501"].texto) == (
        "TST00001",
        600,
        "Comentário salvo",
    )
    assert com["obs_tmd_601"].destinatarios == ["Nenhum", "TRES", "QUATRO", "Todos"]
    assert com["obs_tmd_601"].destinatario == "Nenhum"
    assert com["form:j_id_jsp_9_3"].rotulo == "Comentários gerais"
    assert [b.rotulo for b in f.botoes] == ["Salvar", "Finalizar"]
    assert A.progresso(f) == {"respondidas": 5, "total": 9}


def test_parse_formulario_somente_leitura_e_ausente():
    f = A.parse_formulario(formulario(editavel=False))
    assert f is not None and f.somente_leitura is True and f.botoes == []
    p20 = next(p for p in f.perguntas if p.id == "20")
    assert p20.multipla is False  # checkbox desabilitado (tela "Rever")
    assert A.parse_formulario(lista()) is None
    exp = A.exportar(f)
    assert exp["somente_leitura"] is True and exp["acoes_disponiveis"] == []
    assert {"turma": "TST00001", "docente": "DOCENTE UM"} in exp["turmas_avaliadas"]
    p10 = next(p for p in exp["perguntas"] if p["id"] == "10")
    assert "turmas" in p10 and "resposta" not in p10


def test_mensagens_do_portal_beta():
    html = portal(OPS)
    assert extract_messages(html) == ["Ops! Não há resultados liberados para consulta."]
    assert extract_messages(ACESSO_NEGADO) == ["Acesso Negado Usuário Não Autorizado"]


def test_resultado_envio():
    assert resultado_operacao(SUCESSO)["confirmado"] is True
    r = resultado_operacao(ERRO)
    assert r == {"confirmado": False, "mensagens": ["Responda todas as perguntas obrigatórias."]}
    assert resultado_operacao(formulario())["confirmado"] is None


def test_planejar_respostas():
    f = A.parse_formulario(formulario())
    plano = A.planejar(
        f,
        {
            "1.1.1": 10,  # todas as turmas
            "1.1.2|TST00002": "N/A",
            "metodologia": {"DOCENTE UM": "9"},
            "2.1.1": {"opcao": "c", "texto": "Faltam livros"},
            "laboratórios": "sempre",
            "trancamento": "Não",
        },
        {"geral": "Tudo certo.", "TST00002": "Boa disciplina.", "TST00003": "Ótimos."},
    )
    assert plano.problemas == []
    v = plano.valores
    assert v["p_10_501"] == v["p_10_502"] == v["p_10_601"] == v["p_10_602"] == "10"
    assert v["p_11_502"] == "-1" and v["p_11_501"] == "9"
    assert v["p_20"] == "7003" and v["c_20"] == "Faltam livros"
    assert v["p_21"] == "7011" and v["form:trancamento"] == "false"
    assert v["form:j_id_jsp_9_3"] == "Tudo certo." and v["obs_502"] == "Boa disciplina."
    assert v["obs_tmd_601"] == "Ótimos." and v["opcao_tmd_601"] == "-1"  # "Todos"
    alt = {(a.get("pergunta"), a.get("turma")): a for a in plano.alteracoes}
    assert alt[("1.1.1", "TST00002")] == {
        "pergunta": "1.1.1",
        "texto": "O plano de ensino foi apresentado?",
        "turma": "TST00002",
        "de": "9",
        "para": "10",
    }
    assert alt[("2.1.1", None)]["texto_livre"] == "Faltam livros"
    assert A.sem_resposta(f, plano) == []


def test_planejar_problemas():
    f = A.parse_formulario(formulario())
    plano = A.planejar(
        f,
        {
            "1.1.1": "11",
            "9.9.9": "10",
            "o": "10",
            "1.1.2|TST09999": "10",
            "2.1.2": {"opcao": "Sempre", "texto": "x"},
            "2.1.1": ["a", "b"],
        },
        {"TST00001": "x" * 601, "inexistente": "oi"},
    )
    p = " | ".join(plano.problemas)
    assert "Opção '11' inválida para a pergunta 1.1.1" in p and "Opções: 10; 9" in p
    assert "'9.9.9' não encontrada" in p
    assert "'o' é ambígua" in p
    assert "'TST09999' não aparece" in p and "TST00001" in p
    assert "não tem campo de texto" in p
    assert "uma opção por envio" in p
    assert "limite de 600" in p and "'inexistente' não encontrado" in p
    assert len(plano.problemas) == 8


def test_sem_resposta_lista_campos_vazios():
    f = A.parse_formulario(formulario())
    faltam = A.sem_resposta(f, A.Plano())
    assert "1.1.1 (TST00001)" in faltam and "1.1.2 (TST00002)" in faltam
    assert any(x.startswith("2.1.1 ") for x in faltam)


def test_consulta_generica():
    r = A._consulta(portal(OPS))
    assert r["disponivel"] is False and r["mensagens"] == [
        "Ops! Não há resultados liberados para consulta."
    ]
    r = A._consulta(ACESSO_NEGADO)
    assert r["disponivel"] is False and "Acesso Negado" in r["mensagens"][0]
    r = A._consulta(RESULTADO)
    assert r["disponivel"] is True and r["titulo"] == "Resultado da Avaliação"
    assert r["tabelas"][0]["linhas"] == [
        {"Ano-Período": "2026.1", "Turma": "TST00001", "Média": "8,5", "": "", "acoes": [
            "Visualizar"
        ]}
    ]  # fmt: skip


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, lista_html: str | None = None, envio: str = SUCESSO, intro: bool = True):
        self.lista = lista(LINHA_ABERTA) if lista_html is None else lista_html
        self.envio = envio
        self.intro = intro
        self.salvo = False
        self.envios: list[dict] = []

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET":
            return httpx.Response(200, html=portal()) if path == PORTAL_PATH else None
        if path == PORTAL_PATH:
            if "form:j_id_jsp_1_24" in dados:
                return httpx.Response(200, html=self.lista)
            if "form:j_id_jsp_1_25" in dados:
                return httpx.Response(200, html=LISTA_ANTERIOR)
            if "form:j_id_jsp_1_26" in dados:
                return httpx.Response(200, html=portal(OPS))
            if "form:j_id_jsp_1_27" in dados:
                return httpx.Response(200, html=ACESSO_NEGADO)
        if path == "/sigaa/avaliacao/calendario/lista.jsf" and dados.get("id") in {"900", "901"}:
            assert dados["javax.faces.ViewState"] == "j_id3"
            return httpx.Response(200, html=INTRO if self.intro else formulario(salvo=self.salvo))
        if path == "/sigaa/avaliacao/introDiscente.jsf" and "intro:abrir" in dados:
            return httpx.Response(200, html=formulario(salvo=self.salvo))
        if path == "/sigaa/avaliacao/calendario/lista_anterior.jsf" and dados.get("id"):
            return httpx.Response(200, html=formulario(editavel=False, salvo=True))
        if path == "/sigaa/avaliacao/discente.jsf":
            self.envios.append(dados)
            return httpx.Response(200, html=self.envio)
        return None


@pytest.fixture
def ambiente(monkeypatch):
    def criar(**kw):
        rotas = Rotas(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


async def test_formulario_aberto(ambiente):
    ambiente()
    res = await A.formulario_avaliacao_institucional()
    assert res["aberta"] is True and res["mensagens"] == []
    assert res["avaliacao"]["formulario"] == "AVALIAÇÃO DOCENTE PELO DISCENTE"
    f = res["formulario"]
    assert f["acoes_disponiveis"] == ["Salvar", "Finalizar"]
    assert f["progresso"] == {"respondidas": 2, "total": 9}
    assert [p["numero"] for p in f["perguntas"]][:4] == ["1.1.1", "1.1.2", "2.1.1", "2.1.2"]


async def test_formulario_sem_tela_intermediaria(ambiente):
    ambiente(intro=False)
    res = await A.formulario_avaliacao_institucional()
    assert res["aberta"] is True and res["formulario"]["titulo"].startswith("Questionário")


async def test_formulario_fora_do_periodo(ambiente):
    _rotas, fake = ambiente(lista_html=lista())
    res = await A.formulario_avaliacao_institucional()
    assert res["aberta"] is False and res["formulario"] is None
    assert res["avaliacoes_disponiveis"] == []
    assert "fora do período" in res["mensagens"][0]
    assert not any(p.startswith("/sigaa/avaliacao/") for p, _ in fake.posts)


async def test_formulario_varias_avaliacoes_pede_escolha(ambiente):
    ambiente(lista_html=lista(LINHA_ABERTA + LINHA_INST))
    res = await A.formulario_avaliacao_institucional()
    assert res["formulario"] is None and len(res["avaliacoes_disponiveis"]) == 2
    assert "informe 'avaliacao'" in res["mensagens"][-1]
    res = await A.formulario_avaliacao_institucional(avaliacao="institucional")
    assert res["aberta"] is True and res["avaliacao"]["ensino_a_distancia"] is True


async def test_formulario_ja_realizada(ambiente):
    ambiente(lista_html=JA_REALIZADA)
    res = await A.formulario_avaliacao_institucional()
    assert res["aberta"] is False and res["mensagens"] == ["Avaliação Institucional já realizada."]


RESPOSTAS = {"1.1.1": "10", "1.1.2": {"TST00001": 9, "TST00002": "N/A"}}


async def test_previa_sem_confirmar_nao_envia(ambiente):
    rotas, fake = ambiente()
    res = await A.preencher_avaliacao_institucional(RESPOSTAS, {"geral": "Obrigado."})
    assert res["enviado"] is False and rotas.envios == []
    assert not any(p == "/sigaa/avaliacao/discente.jsf" for p, _ in fake.posts)
    p = res["previa"]
    assert p["acao"] == "salvar" and p["avaliacao"]["ano_periodo"] == "2026.2"
    assert p["total_alteracoes"] == 7  # 4 (1.1.1) + 2 (1.1.2) + comentário geral
    assert p["progresso_atual"] == {"respondidas": 2, "total": 9}
    assert p["sem_resposta"] == [
        "2.1.1 A biblioteca atende às necessidades?",
        "2.1.2 Os laboratórios atendem?",
    ]
    assert res["problemas"] == []
    assert "confirmar=true" in res["aviso"] and "Salvar" in res["aviso"]


async def test_salvar_parcial_confirmado(ambiente):
    rotas, _ = ambiente()
    app._cache[f"{A.CACHE}form:"] = (0.0, "velho")
    res = await confirmar(
        A.preencher_avaliacao_institucional, RESPOSTAS, {"TST00001": "Ótima didática."}
    )
    assert res["enviado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Avaliação Institucional cadastrado(a) com sucesso!"]
    assert len(rotas.envios) == 1
    d = rotas.envios[0]
    assert d["form:salvar"] == "form:salvar" and "form:finalizar" not in d
    assert "form:cancelar" not in d
    assert d["p_10_501"] == d["p_10_602"] == "10"
    assert (d["p_11_501"], d["p_11_502"], d.get("p_11_601", None)) == (
        "9",
        "-1",
        None,
    )
    assert d["obs_501"] == "Ótima didática."  # decodificado de ISO-8859-1 pelo FakeSigaa
    assert d["form:trancamento"] == "false"  # resposta já marcada é mantida
    assert d["javax.faces.ViewState"] == "j_id5" and d["form"] == "form"
    assert f"{A.CACHE}form:" not in app._cache  # cache invalidado


async def test_finalizar_exige_tudo_respondido(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(A.preencher_avaliacao_institucional, RESPOSTAS, finalizar=True)
    assert res["enviado"] is False and "sem resposta" in res["erro"]
    assert rotas.envios == []
    previa = await A.preencher_avaliacao_institucional(RESPOSTAS, finalizar=True)
    assert previa["previa"]["acao"] == "finalizar" and "definitivo" in previa["aviso"]


async def test_finalizar_confirmado(ambiente):
    rotas, _ = ambiente()
    tudo = {"1.1.1": 10, "1.1.2": 9, "2.1.1": "a", "2.1.2": "b"}
    res = await confirmar(A.preencher_avaliacao_institucional, tudo, finalizar=True)
    assert res["enviado"] is True, res
    d = rotas.envios[0]
    assert d["form:finalizar"] == "form:finalizar" and "form:salvar" not in d
    assert (d["p_20"], d["p_21"], d["p_11_502"]) == ("7001", "7012", "9")


async def test_respostas_invalidas_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        A.preencher_avaliacao_institucional, {"1.1.1": "excelente", "pergunta que não existe": 10}
    )
    assert res["enviado"] is False
    assert "inválida" in res["erro"] and "não encontrada" in res["erro"]
    assert rotas.envios == []
    previa = await A.preencher_avaliacao_institucional({"1.1.1": "excelente"})
    assert len(previa["problemas"]) == 1


async def test_sigaa_recusa_envio(ambiente):
    ambiente(envio=ERRO)
    res = await confirmar(A.preencher_avaliacao_institucional, RESPOSTAS)
    assert res["enviado"] is False and "obrigatórias" in res["erro"]


async def test_confirmar_sem_token_valido_nao_envia(ambiente):
    rotas, _ = ambiente()
    res = await A.preencher_avaliacao_institucional(RESPOSTAS, confirmar=True)
    assert res["enviado"] is False and "falta o token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.envios == []
    # token de outra ação (finalizar=False) não vale para outras respostas
    previa = await A.preencher_avaliacao_institucional(RESPOSTAS)
    res = await A.preencher_avaliacao_institucional(
        {"1.1.1": "9"}, confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert res["enviado"] is False and "parâmetros mudaram" in res["erro"]
    assert rotas.envios == []


async def test_preencher_fora_do_periodo(ambiente):
    rotas, _ = ambiente(lista_html=lista())
    res = await A.preencher_avaliacao_institucional(RESPOSTAS)
    assert res["enviado"] is False and "Não há formulário" in res["problemas"][0]
    res = await confirmar(A.preencher_avaliacao_institucional, RESPOSTAS)
    assert "Não há formulário" in res["erro"] and rotas.envios == []


async def test_preencher_respostas_nao_objeto(ambiente):
    ambiente()
    res = await A.preencher_avaliacao_institucional(["1.1.1"])  # type: ignore[arg-type]
    assert "objeto" in res["erro"]


async def test_rever_lista_e_avaliacao(ambiente):
    ambiente()
    res = await A.rever_avaliacao_anterior()
    assert [a["ano_periodo"] for a in res["avaliacoes"]] == ["2026.1", "2025.2"]
    assert "formulario" not in res
    res = await A.rever_avaliacao_anterior("2025.2")
    assert res["avaliacao"]["formulario"] == "AVALIAÇÃO INSTITUCIONAL DISCENTE"
    f = res["formulario"]
    assert f["somente_leitura"] is True
    p10 = f["perguntas"][0]
    assert [t["resposta"] for t in p10["turmas"]][:2] == ["10", "9"]


async def test_resultado_e_observacoes(ambiente):
    ambiente()
    res = await A.resultado_avaliacao_institucional()
    assert res["disponivel"] is False
    assert res["mensagens"] == ["Ops! Não há resultados liberados para consulta."]
    res = await A.observacoes_turmas()
    assert res["disponivel"] is False and "Acesso Negado" in res["mensagens"][0]


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    for nome in (
        "formulario_avaliacao_institucional",
        "rever_avaliacao_anterior",
        "resultado_avaliacao_institucional",
        "observacoes_turmas",
    ):
        assert tools[nome].annotations.read_only_hint is True
    esc = tools["preencher_avaliacao_institucional"]
    assert esc.annotations.read_only_hint is False
    assert esc.input_schema["properties"]["confirmar"]["default"] is False
    assert "confirmar=true" in esc.description
