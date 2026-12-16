"""Inscrição em seleção de monitoria e aceite/recusa da convocação: parsers (HTML sintético
com a estrutura dos JSPs públicos do SIGAA e da busca real da UNIR) e fluxo no FakeSigaa."""

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import inscricao_monitoria as M

from ..escrita import confirmar, sem_token
from ..fake_sigaa import FakeSigaa, make_client
from .inscricoes_html import PORTAL_PATH, onclick, ops, pagina, portal, tempo_esgotado

BUSCA_PATH = "/sigaa/graduacao/agregador_bolsa/busca.jsf"
INSCRICAO_PATH = "/sigaa/monitoria/DiscenteMonitoria/inscricao_discente.jsf"
MEUS_PATH = "/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf"
ACEITE_PATH = "/sigaa/monitoria/DiscenteMonitoria/aceitar_recusar_monitoria.jsf"
RESULTADO_PATH = "/sigaa/monitoria/DiscenteMonitoria/resultado_selecao.jsf"
T = "j_id_jsp_5_1"
A = "j_id_jsp_8_2"

PORTAL = portal(
    {
        "Monitoria": [
            ("Inscrever-se em Seleção de Monitoria", "j_id_jsp_1_60"),
            ("Visualizar Resultado da Seleção", "j_id_jsp_1_61"),
        ]
    }
)
PORTAL_SUCESSO = portal(
    {"Monitoria": [("Inscrever-se em Seleção de Monitoria", "j_id_jsp_1_60")]},
    alerta='<div class="alert alert-info">Operação realizada com sucesso.<br/>E-mail de '
    "confirmação enviado para: pessoa.ficticia@exemplo.com</div>",
)

FORM_BUSCA = f"""<form id="busca" name="busca" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="busca" value="busca"/>
<table class="formulario"><caption>Buscar Oportunidades</caption>
<tr><td>Tipo de bolsa:</td><td><select name="busca:tipo">
<option value="0">-- SELECIONE --</option><option value="1">MONITORIA</option>
<option value="2">EXTENSÃO</option></select></td></tr>
<tr id="linhaAnoAtividade"><td>Ano:</td><td><input type="text" name="busca:buscaAnoAtividade"
value="2027"/></td></tr>
<tr id="linhaVoltadaCurso"><td><input type="checkbox" name="busca:voltadaCursoCheck"/></td></tr>
<tfoot><tr><td><input type="submit" name="busca:btaoBuscar" value="Buscar"/>
<input type="submit" name="busca:btaoCancel" value="Cancelar"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3"/></form>"""
BUSCA = pagina(FORM_BUSCA, "Portal do Discente > Vagas de Bolsas Disponíveis na UNIR")
BUSCA_VAZIA = pagina(ops("Nenhum registro localizado.") + FORM_BUSCA, "Portal > Vagas")


def _icones(id_projeto: str, id_selecao: str | None) -> str:
    L = "listagemResultado"
    out = (
        f'<a href="#" title="Detalhes do projeto" onclick="'
        f"{onclick(L, 'j_id_jsp_6_1:vetProjDetalhes', id=id_projeto, idTipoBolsa='1')}"
        '"><img src="/sigaa/img/view.gif"/></a>'
    )
    if id_selecao:
        out += (
            f'<a href="#" title="Inscrever-se neste projeto" onclick="'
            f"{onclick(L, 'j_id_jsp_6_1:inscreverseNoProj', id=id_selecao)}"
            '"><img src="/sigaa/img/graduacao/coordenador/aluno.png"/></a>'
        )
    return out + (
        f'<a href="#" title="Enviar Mensagem ao Responsável pela Bolsa" onclick="'
        f"{onclick(L, 'j_id_jsp_6_1:envMsgResponsavel', idUsuario='77')}"
        '"><img src="/sigaa/img/email_go.png"/></a>'
    )


RESULTADO = pagina(
    FORM_BUSCA
    + f"""<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Ver detalhes do projeto
<img src="/sigaa/img/graduacao/coordenador/aluno.png"/>: Cadastrar Interesse</div>
<form id="listagemResultado" name="listagemResultado" method="post" action="{BUSCA_PATH}">
<input type="hidden" name="listagemResultado" value="listagemResultado"/>
<table class="listagem"><caption>Oportunidades encontradas(3)</caption><thead><tr>
<th> Descrição da Bolsa </th><th> Vagas Remuneradas </th><th> Vagas Voluntárias </th>
<th> Responsável </th><th> </th></tr></thead><tbody>
<tr><td class="responsavelBolsa" colspan="6">DEPARTAMENTO FICTÍCIO DE COMPUTAÇÃO</td></tr>
<tr class="linhaPar"><td>MONITORIA FICTÍCIA DE ALGORITMOS</td><td>1</td><td>2</td>
<td>DOCENTE FICTÍCIO</td><td nowrap="nowrap">{_icones("301", "7001")}</td></tr>
<tr class="linhaImpar"><td>MONITORIA FICTÍCIA DE CÁLCULO</td><td>0</td><td>3</td>
<td>OUTRO DOCENTE</td><td>{_icones("302", "7002")}</td></tr>
<tr><td class="responsavelBolsa" colspan="6">DEPARTAMENTO FICTÍCIO DE FÍSICA</td></tr>
<tr class="linhaPar"><td>MONITORIA ENCERRADA DE FÍSICA</td><td>0</td><td>0</td>
<td>TERCEIRO DOCENTE</td><td>{_icones("303", None)}</td></tr>
</tbody></table><input type="hidden" name="javax.faces.ViewState" value="j_id4"/></form>""",
    "Portal do Discente > Vagas de Bolsas Disponíveis na UNIR",
)


def tela_inscricao(extra: str = "", maxlength: int = 8) -> str:
    return pagina(
        f"""<form id="{T}" name="{T}" method="post" action="{INSCRICAO_PATH}">
<input type="hidden" name="{T}" value="{T}"/>
<table width="100%" class="formulario"><caption class="listagem"> Dados da Prova Seletiva
</caption><tbody>
<tr><th width="30%"><b>Projeto Ensino:</b></th><td>MONITORIA FICTÍCIA DE ALGORITMOS</td></tr>
<tr><th><b>Título da Prova:</b></th><td>Prova Fictícia 2027</td></tr>
<tr><th><b>Inscrições até:</b></th><td>20/02/2027</td></tr>
<tr><th><b>Data da Prova:</b></th><td>25/02/2027</td></tr>
<tr><th><b>Vagas p/ Bolsistas:</b></th><td>1</td></tr>
<tr><th><b>Vagas p/ Voluntários:</b></th><td>2</td></tr>
<tr><th><b>Situação da Prova:</b></th><td>AGUARDANDO PROVA</td></tr>
<tr><th><b>Outras Informações:</b></th><td>Levar caneta.</td></tr>
<tr><td class="subFormulario" colspan="2">Lista de Requisitos:</td></tr>
<tr><td colspan="2"><table id="{T}:dtComponentesProva" class="listagem"><thead><tr>
<th><center>Obrigatório</center></th><th>Componente Curricular</th></tr></thead><tbody>
<tr class="linhaPar"><td><center>SIM</center></td><td>TST0001 - ALGORITMOS FICTÍCIOS</td></tr>
</tbody></table></td></tr>
<tr><td class="subFormulario" colspan="2">Dados bancários:</td></tr>
<tr><th><b>Banco:</b></th><td>001 - BANCO FICTÍCIO</td></tr>
<tr><th><b>Agência:</b></th><td>1234-5</td></tr>
<tr><th><b>Conta:</b></th><td>98765-4</td></tr>
<tr><td class="subFormulario" colspan="2">Dados do Aluno:</td></tr>
<tr><th class="obrigatorio"><b>Email:</b></th><td><input id="{T}:email_dados_aluno" type="text"
name="{T}:email_dados_aluno" value=""/></td></tr>
<tr><th class="obrigatorio"><b>Telefone:</b></th><td><input id="{T}:telefone_dados_aluno"
type="text" name="{T}:telefone_dados_aluno" maxlength="{maxlength}" value=""/></td></tr>
<tr><th class="obrigatorio"><b>Qualificações:</b></th><td><textarea
id="{T}:qualificacoes_dados_aluno" name="{T}:qualificacoes_dados_aluno" rows="5"></textarea></td>
</tr><tr><th><b>Currículo Lattes:</b></th><td><input id="{T}:lattes_dados_aluno" type="text"
name="{T}:lattes_dados_aluno" value=""/></td></tr>{extra}
</tbody><tfoot><tr><td colspan="2"><center><input type="hidden" value="7001" name="id"/>
<input type="submit" name="{T}:voltar" value="&lt;&lt; Voltar"/>
<input type="submit" name="{T}:inscrever" value="Inscrever-se na Seleção"/>
<input type="submit" name="{T}:cancelar" value="Cancelar"/></center></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id9"/></form>
<center><form id="j_id_jsp_5_99" method="post" action="{INSCRICAO_PATH}">
<input type="hidden" value="301" name="id"/><input type="submit" name="j_id_jsp_5_99:ver"
value="Ver mais detalhes deste projeto"/></form></center>""",
        "Portal do Discente > Inscrição para seleção de Projeto de Ensino",
    )


TELA_INSCRICAO = tela_inscricao()
BUSCA_COM_ERRO = pagina(
    ops("Você já está inscrito na seleção deste projeto.") + FORM_BUSCA, "Portal > Vagas"
)

LEGENDA = """<div class="infoAltRem"><img src="/sigaa/img/view.gif"/>: Visualizar Projeto
<img src="/sigaa/img/monitoria/user1_view.png"/>: Visualizar Monitoria<br/>
<img src="/sigaa/img/seta.gif"/>: Cadastrar Dados Bancários
<img src="/sigaa/img/monitoria/businessman_preferences.png"/>: Aceitar ou Recusar Monitoria</div>"""


def meus_projetos(situacao: str = "CONVOCADO", mensagem: str = "") -> str:
    def ic(chave: str, img: str, idp: str) -> str:
        return (
            f'<a href="#" onclick="{onclick("formProjetos", chave, idDiscenteMonitoria=idp)}">'
            f'<img src="{img}"/></a>'
        )

    return pagina(
        mensagem
        + LEGENDA
        + f"""<form id="formProjetos" name="formProjetos" method="post" action="{MEUS_PATH}">
<input type="hidden" name="formProjetos" value="formProjetos"/>
<table class="listagem"><caption>Projetos de Monitoria Encontrados (2)</caption><thead><tr>
<th>Título</th><th>Vínculo</th><th>Situação</th><th>Data de Convocação</th><th></th><th></th>
<th></th><th></th></tr></thead><tbody>
<tr class="linhaPar"><td>2027 - MONITORIA FICTÍCIA DE ALGORITMOS</td><td>BOLSISTA</td>
<td>{situacao}</td><td>01/03/2027</td>
<td>{ic("verProjeto", "/sigaa/img/view.gif", "11")}</td>
<td>{ic("verMonitoria", "/sigaa/img/monitoria/user1_view.png", "11")}</td>
<td>{ic("banco", "/sigaa/img/seta.gif", "11")}</td>
<td>{ic("aceitar", "/sigaa/img/monitoria/businessman_preferences.png", "11")}</td></tr>
<tr class="linhaImpar"><td>2026 - MONITORIA ANTIGA DE CÁLCULO</td><td>NÃO REMUNERADO</td>
<td>FINALIZADO</td><td>-</td><td>{ic("verProjeto", "/sigaa/img/view.gif", "12")}</td>
<td></td><td></td><td></td></tr></tbody></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id11"/></form>""",
        "Portal do Discente > Lista de Projetos do Discente",
    )


TELA_ACEITE = pagina(
    f"""<form id="{A}" name="{A}" method="post" action="{ACEITE_PATH}">
<input type="hidden" name="{A}" value="{A}"/><input type="hidden" name="{A}:j_id_jsp_8_3"
value=""/><table class="formulario"><caption class="listagem">Aceitar ou recusar participação em
projeto de monitoria</caption>
<tr><td class="subFormulario" colspan="2">Dados do projeto</td></tr>
<tr><th><b>Ano do Projeto:</b></th><td>2027</td></tr>
<tr><th><b>Título do Projeto:</b></th><td>MONITORIA FICTÍCIA DE ALGORITMOS</td></tr>
<tr><th><b>Título da Prova Seletiva:</b></th><td>Prova Fictícia 2027</td></tr>
<tr><th><b>Discente:</b></th><td>202700000 - PESSOA FICTÍCIA</td></tr>
<tr><th><b>Classificação:</b></th><td>1º</td></tr>
<tr><th><b>Nota da Final:</b></th><td>9.5</td></tr>
<tr><th><b>Vínculo:</b></th><td>BOLSISTA</td></tr>
<tr><th><b>Orientador(es):</b></th><td><table width="100%"><tr class="linhaPar"><td>1234567 -
DOCENTE FICTÍCIO</td></tr></table></td></tr>
<tr><td class="subFormulario" colspan="2">Aceitar ou Recusar Participação</td></tr>
<tr><th><b>Aceitar Monitoria:</b></th><td><select id="{A}:SelectOneMenuAceita"
name="{A}:SelectOneMenuAceita"><option value="TRUE" selected="selected">SIM</option>
<option value="FALSE">NÃO</option></select></td></tr>
<tr><th><div id="idJ2"><b>Justificativas:</b></div></th><td><textarea id="{A}:justificativa"
name="{A}:justificativa" rows="3"></textarea></td></tr>
<tfoot><tr><td colspan="2"><input type="submit" name="{A}:j_id_jsp_8_9" value="Confirmar"/>
<input type="submit" name="{A}:j_id_jsp_8_10" value="Cancelar"/></td></tr></tfoot></table>
<input type="hidden" name="javax.faces.ViewState" value="j_id12"/></form>""",
    "Portal do Discente > Aceitar ou recusar monitoria",
)

DADOS = {
    "email": "pessoa.ficticia@exemplo.com",
    "telefone": "9999-0000",
    "qualificacoes": "Aprovado em Algoritmos com nota 9.",
    "lattes": "http://lattes.cnpq.br/0000000000000000",
}


# ----------------------------------------------------------------------------- unitários


def test_parse_selecoes():
    linhas, msgs = M.parse_selecoes(RESULTADO)
    assert msgs == [] and len(linhas) == 3
    s = linhas[0].selecao
    assert (s.numero, s.projeto, s.id_selecao, s.id_projeto) == (
        1,
        "MONITORIA FICTÍCIA DE ALGORITMOS",
        "7001",
        "301",
    )
    assert (s.unidade, s.vagas_remuneradas, s.vagas_voluntarias, s.responsavel) == (
        "DEPARTAMENTO FICTÍCIO DE COMPUTAÇÃO",
        1,
        2,
        "DOCENTE FICTÍCIO",
    )
    assert s.aceita_inscricao and linhas[0].link_inscricao is not None
    assert linhas[2].selecao.unidade == "DEPARTAMENTO FICTÍCIO DE FÍSICA"
    assert linhas[2].selecao.aceita_inscricao is False
    assert M.parse_selecoes(BUSCA_VAZIA) == ([], ["Ops! Nenhum registro localizado."])


def test_parse_tela_inscricao_sem_dados_bancarios():
    t = M.parse_tela_inscricao(TELA_INSCRICAO)
    assert t is not None and t.botao["name"] == f"{T}:inscrever"
    assert t.dados["Projeto Ensino"] == "MONITORIA FICTÍCIA DE ALGORITMOS"
    assert t.dados["Data da Prova"] == "25/02/2027"
    assert not {"Banco", "Agência", "Conta"} & set(t.dados)
    assert t.requisitos == [
        {"Obrigatório": "SIM", "Componente Curricular": "TST0001 - ALGORITMOS FICTÍCIOS"}
    ]
    assert set(t.campos) == {"email", "telefone", "qualificacoes", "lattes"}
    assert t.desconhecidos == []
    assert M.parse_tela_inscricao(RESULTADO) is None


def test_parse_tela_aceite():
    t = M.parse_tela_aceite(TELA_ACEITE)
    assert t is not None and t.botao.get("value") == "Confirmar"
    assert t.dados["Classificação"] == "1º" and "Discente" not in t.dados
    assert t.desconhecidos == []


# ----------------------------------------------------------------------------- integração


class Rotas:
    def __init__(self, modo: str = "ok", tela: str = TELA_INSCRICAO, situacao: str = "CONVOCADO"):
        self.modo = modo  # ok | vazia | erro_tela | recusa | timeout
        self.tela = tela
        self.situacao = situacao
        self.buscas: list[dict] = []
        self.cliques: list[dict] = []
        self.envios: list[dict] = []
        self.aceites: list[dict] = []
        self.respondido = False

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, html=PORTAL)
        if req.method == "GET" and path == MEUS_PATH:
            sit = "ASSUMIU MONITORIA" if self.respondido else self.situacao
            return httpx.Response(200, html=meus_projetos(sit))
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_60" in dados:
            return httpx.Response(200, html=BUSCA)
        if path == PORTAL_PATH and "form:j_id_jsp_1_61" in dados:
            return httpx.Response(200, html=PORTAL)  # sem participação: volta ao portal
        if path == BUSCA_PATH and dados.get("busca:btaoBuscar") == "Buscar":
            self.buscas.append(dados)
            return httpx.Response(200, html=BUSCA_VAZIA if self.modo == "vazia" else RESULTADO)
        if path == BUSCA_PATH and "listagemResultado:j_id_jsp_6_1:inscreverseNoProj" in dados:
            self.cliques.append(dados)
            if self.modo == "erro_tela":
                return httpx.Response(200, html=BUSCA_COM_ERRO)
            return httpx.Response(200, html=self.tela)
        if path == INSCRICAO_PATH and f"{T}:inscrever" in dados:
            self.envios.append(dados)
            if self.modo == "timeout":
                return tempo_esgotado(req)
            if self.modo == "recusa":
                return httpx.Response(200, html=pagina(ops("Email: Campo obrigatório."), "X"))
            return httpx.Response(200, html=PORTAL_SUCESSO)
        if path == MEUS_PATH and "formProjetos:aceitar" in dados:
            self.cliques.append(dados)
            return httpx.Response(200, html=TELA_ACEITE)
        if path == ACEITE_PATH:
            self.aceites.append(dados)
            if self.modo == "timeout":
                return tempo_esgotado(req)
            self.respondido = True
            msg = '<div class="alert alert-info">Operação realizada com sucesso.</div>'
            return httpx.Response(200, html=meus_projetos("ASSUMIU MONITORIA", msg))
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


async def test_selecoes_monitoria_abertas(ambiente):
    rotas, _ = ambiente()
    res = await M.selecoes_monitoria_abertas()
    assert res["total"] == 3 and res["selecoes"][1]["id_selecao"] == "7002"
    assert rotas.buscas[0]["busca:tipo"] == "1"
    assert "busca:btaoCancel" not in rotas.buscas[0]
    res = await M.selecoes_monitoria_abertas(termo="física")
    assert [s["projeto"] for s in res["selecoes"]] == ["MONITORIA ENCERRADA DE FÍSICA"]
    assert len(rotas.buscas) == 1  # cache


async def test_sem_selecoes_abertas(ambiente):
    rotas, _ = ambiente(modo="vazia")
    res = await M.selecoes_monitoria_abertas()
    assert res["total"] == 0 and res["mensagens"] == ["Ops! Nenhum registro localizado."]
    res = await M.inscrever_selecao_monitoria("algoritmos", **DADOS)
    assert "Nenhuma seleção" in res["erro"] and rotas.cliques == []


async def test_previa_nao_inscreve(ambiente):
    rotas, _ = ambiente()
    res = await M.inscrever_selecao_monitoria("algoritmos", **DADOS)
    assert res["inscrito"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["projeto"] == "MONITORIA FICTÍCIA DE ALGORITMOS" and p["id_selecao"] == "7001"
    assert p["telefone"] == "99990000" and p["dados_da_prova"]["Situação da Prova"]
    assert "Banco" not in str(p["dados_da_prova"]) and "98765" not in str(p)
    assert len(rotas.cliques) == 1 and rotas.cliques[0]["id"] == "7001"
    assert rotas.envios == []


async def test_problemas_de_validacao(ambiente):
    rotas, _ = ambiente()
    res = await M.inscrever_selecao_monitoria(
        "1", email="sem-arroba", telefone="69999990000", lattes="lattes.cnpq.br"
    )
    probs = " | ".join(res["problemas"])
    assert "qualificacoes" in probs and "E-mail inválido" in probs
    assert "no máximo 8 dígitos" in probs and "http" in probs
    assert res["token_confirmacao"] is None
    res = await M.inscrever_selecao_monitoria("1", componente="Cálculo Avançado", **DADOS)
    assert any("não está nos requisitos" in p for p in res["problemas"])
    res = await confirmar(M.inscrever_selecao_monitoria, "1", email="x")
    assert res["inscrito"] is False and rotas.envios == []


async def test_sem_inscricao_e_erro_do_sigaa(ambiente):
    rotas, _ = ambiente(modo="erro_tela")
    res = await M.inscrever_selecao_monitoria("ENCERRADA", **DADOS)
    assert any("não mostra 'Inscrever-se" in p for p in res["problemas"])
    res = await M.inscrever_selecao_monitoria("algoritmos", **DADOS)
    assert res["problemas"] == ["Ops! Você já está inscrito na seleção deste projeto."]
    assert res["token_confirmacao"] is None and rotas.envios == []


async def test_campo_desconhecido(ambiente):
    extra = f'<tr><th>CPF:</th><td><input type="text" name="{T}:cpf"/></td></tr>'
    rotas, _ = ambiente(tela=tela_inscricao(extra=extra))
    res = await confirmar(M.inscrever_selecao_monitoria, "algoritmos", **DADOS)
    assert res["inscrito"] is False and "CPF" in res["erro"] and rotas.envios == []


async def test_confirmar_sem_token(ambiente):
    rotas, _ = ambiente()
    res = await M.inscrever_selecao_monitoria("algoritmos", confirmar=True, **DADOS)
    assert res["erro"].startswith("NADA foi feito") and rotas.envios == []


async def test_inscricao_confirmada(ambiente):
    rotas, _ = ambiente(tela=tela_inscricao(maxlength=11))
    dados = DADOS | {"telefone": "(69) 99999-0000"}
    res = await confirmar(M.inscrever_selecao_monitoria, "7001", **dados)
    assert res["inscrito"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == [
        "Operação realizada com sucesso. E-mail de confirmação enviado para: [e-mail omitido]"
    ]
    (env,) = rotas.envios
    assert env[f"{T}:email_dados_aluno"] == "pessoa.ficticia@exemplo.com"
    assert env[f"{T}:telefone_dados_aluno"] == "69999990000"
    assert env[f"{T}:qualificacoes_dados_aluno"] == "Aprovado em Algoritmos com nota 9."
    assert env[f"{T}:inscrever"] == "Inscrever-se na Seleção" and env["id"] == "7001"
    assert f"{T}:cancelar" not in env and f"{T}:voltar" not in env
    assert env["javax.faces.ViewState"] == "j_id9"
    assert res["verificacao"]["aparece_nas_selecoes"] is None  # o fake não tem a lista


async def test_recusa_e_timeout(ambiente):
    ambiente(modo="recusa", tela=tela_inscricao(maxlength=11))
    res = await confirmar(M.inscrever_selecao_monitoria, "algoritmos", **DADOS)
    assert res["inscrito"] is False and "Campo obrigatório" in res["erro"]
    _rotas, _ = ambiente(modo="timeout", tela=tela_inscricao(maxlength=11))
    res = await confirmar(M.inscrever_selecao_monitoria, "algoritmos", **DADOS)
    assert res["inscrito"] is None and res["resultado_incerto"] is True
    assert "resultado_selecao_monitoria" in res["erro"]


# ----------------------------------------------------------------------------- aceite


async def test_previa_aceite(ambiente):
    rotas, _ = ambiente()
    res = await M.responder_convocacao_monitoria("algoritmos", aceitar=True)
    assert res["respondido"] is False and res["problemas"] == [] and res["token_confirmacao"]
    p = res["previa"]
    assert p["resposta"] == "ACEITAR a monitoria" and "NÃO pode ser desfeita" in p["compromisso"]
    assert p["dados_da_convocacao"]["Classificação"] == "1º"
    assert "202700000" not in str(sem_token(res))
    assert len(rotas.cliques) == 1 and rotas.aceites == []


async def test_recusar_exige_justificativa_e_sem_icone(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(M.responder_convocacao_monitoria, "algoritmos", aceitar=False)
    assert res["respondido"] is False and "justificativa" in res["erro"]
    res = await M.responder_convocacao_monitoria("CÁLCULO", aceitar=True)
    assert any("só aparece para quem foi convocado" in p for p in res["problemas"])
    assert rotas.aceites == []


async def test_recusa_confirmada(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(
        M.responder_convocacao_monitoria, "1", aceitar=False, justificativa="Conflito de horário."
    )
    assert res["respondido"] is True and res["confirmado_pelo_sigaa"] is True
    (env,) = rotas.aceites
    assert env[f"{A}:SelectOneMenuAceita"] == "FALSE"
    assert env[f"{A}:justificativa"] == "Conflito de horário."
    assert env[f"{A}:j_id_jsp_8_9"] == "Confirmar" and f"{A}:j_id_jsp_8_10" not in env
    assert res["verificacao"] == {"situacao": "ASSUMIU MONITORIA"}


async def test_aceite_confirmado_e_timeout(ambiente):
    rotas, _ = ambiente()
    res = await confirmar(M.responder_convocacao_monitoria, "algoritmos", aceitar=True)
    assert res["respondido"] is True and rotas.aceites[0][f"{A}:SelectOneMenuAceita"] == "TRUE"
    rotas, _ = ambiente(modo="timeout")
    res = await confirmar(M.responder_convocacao_monitoria, "algoritmos", aceitar=True)
    assert res["respondido"] is None and res["resultado_incerto"] is True
