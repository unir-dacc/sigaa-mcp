"""Feature extensao: ações, planos, relatórios, resultados e certificados (consulta).

HTML e PDF SINTÉTICOS com a mesma estrutura das páginas reais (veja
docs/features/extensao.md). Nenhum dado real: nomes, códigos e ids são fictícios.
"""

import json
from pathlib import Path

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import extensao as ex

from ..fake_sigaa import FakeSigaa, make_client

PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"
LISTA_CERT = "/sigaa/extensao/DocumentosAutenticados/lista.jsf"
BUSCA = "/sigaa/extensao/Atividade/lista.jsf"

# dados pessoais FICTÍCIOS que existem nas páginas/PDF e nunca podem sair nas respostas
CPF = "123.456.789-09"
EMAIL = "aluno.ficticio@example.com"
TELEFONE = "(69) 99999-0000"
ENDERECO = "Rua das Flores Ficticias"
NOME = "ALUNO FICTICIO DA SILVA"
PESSOAIS = (CPF, EMAIL, TELEFONE, ENDERECO, NOME, "12345678909", "99999-0000")


def _menu(jid: str, texto: str) -> str:
    return (
        f'<li><a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'}},'');}}return false\">"
        f" {texto} </a></li>"
    )


MENU_EXT = {
    "Consultar Ações": "j_id_jsp_800_1",
    "Meus Planos de Trabalho": "j_id_jsp_800_2",
    "Minhas Ações como Membro da Equipe": "j_id_jsp_800_3",
    "Meus Relatórios": "j_id_jsp_800_4",
    "Certificados e Declarações": "j_id_jsp_800_5",
    "Inscrição On-line em Ações de Extensão": "j_id_jsp_800_6",
    "Visualizar Resultados das Inscrições": "j_id_jsp_800_7",
}


def portal(mensagem: str = "") -> str:
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens">{mensagem}
<div class="alert alert-warning alert-dismissible" role="alert">
<button class="close" type="button"><span>×</span><span class="sr-only">Fechar</span></button>
<div class="conteudo"><ul><li>O sistema será reiniciado às 22:00.</li></ul></div></div>
</div>
<form id="form" name="form" method="post" action="{PORTAL_PATH}">
<input type="hidden" name="form" value="form">
<input type="hidden" name="javax.faces.ViewState" value="j_id1">
<ul>
 <li><a href="#">Pesquisa</a><ul>
   {_menu("j_id_jsp_700_1", "Meus Planos de Trabalho")}
 </ul></li>
 <li><a href="#">Extensão</a><ul>
   {"".join(_menu(j, t) for t, j in MENU_EXT.items())}
 </ul></li>
 <li><a href="#">Monitoria</a><ul>
   {_menu("j_id_jsp_700_2", "Meus Relatórios")}
 </ul></li>
</ul>
</form>
</body></html>
"""


OPS = """
<div class="alert alert-danger alert-dismissible" role="alert">
<button class="close" type="button"><span>×</span><span class="sr-only">Fechar</span></button>
<div class="icone"><span class="glyphicon glyphicon-remove-sign"></span></div>
<div class="conteudo"><p><b>Ops!</b></p>
<ul><li>Você não participou de nenhum processo de seletivo de extensão.</li></ul></div></div>
"""


def _pagina(titulo: str, corpo: str, form_id: str, action: str) -> str:
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; {titulo}</h2>
<form id="{form_id}" name="{form_id}" method="post" action="{action}">
<input type="hidden" name="{form_id}" value="{form_id}">
<input type="hidden" name="javax.faces.ViewState" value="j_id2">
{corpo}
</form></body></html>
"""


def _jsf(form: str, jid: str, extra: str = "", titulo: str = "Visualizar") -> str:
    return (
        f'<a href="#" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('{form}'),{{'{form}:{jid}':'{form}:{jid}'{extra}}},'');}}"
        f'return false" title="{titulo}"><img src="/sigaa/img/view.gif"/></a>'
    )


MINHAS_ACOES = _pagina(
    "Minhas Ações como Membro da Equipe",
    f"""
<table class="listagem"><caption class="listagem">Lista de Ações como Membro da Equipe</caption>
<thead><tr><th>Código</th><th>Título</th><th>Data Cadastro</th><th></th></tr></thead>
<tbody>
<tr class="linhaPar"><td width="10%">EV001-2025</td><td>Semana Ficticia de Testes</td>
<td width="20%">   10/03/2025</td><td>{_jsf("j_id_jsp_1_2", "j_id_jsp_1_3", ",'id':'11'", "Visualizar Ação")}</td></tr>
<tr class="linhaImpar"><td width="10%">PJ002-2024</td><td>PROJETO FICTICIO CONTINUO</td>
<td width="20%">   01/02/2024</td><td>{_jsf("j_id_jsp_1_2", "j_id_jsp_1_4", ",'id':'12'", "Visualizar Ação")}</td></tr>
</tbody></table>
""",
    "j_id_jsp_1_2",
    "/sigaa/extensao/DiscenteExtensao/atividades_discente.jsf",
)

PLANOS_VAZIO = _pagina(
    "Meus Planos de Trabalho",
    """
<table class="listagem"><caption class="listagem">Lista de participações como discente das
Ações de Extensão (Planos de Trabalho)</caption>
<thead><tr><th width="50%">Ação de Extensão</th><th>Vínculo</th><th>Início</th><th>Fim</th>
<th>Situação</th><th></th><th></th><th></th></tr></thead>
<tr><td align="center" colspan="7"><font color="red">Usuário atual não participa ou participou
como discente de ações de extensão.</font></td></tr>
</table>""",
    "j_id_jsp_3_1",
    "/sigaa/extensao/PlanoTrabalho/planos_discente.jsf",
)

PLANOS = _pagina(
    "Meus Planos de Trabalho",
    """
<table class="listagem"><caption class="listagem">Planos</caption>
<thead><tr><th>Ação de Extensão</th><th>Vínculo</th><th>Início</th><th>Fim</th>
<th>Situação</th><th></th></tr></thead>
<tr class="linhaPar"><td>PROJETO FICTICIO</td><td>BOLSISTA</td><td>01/03/2026</td>
<td>30/11/2026</td><td>ATIVO</td><td></td></tr>
</table>""",
    "j_id_jsp_3_1",
    "/sigaa/extensao/PlanoTrabalho/planos_discente.jsf",
)

RELATORIOS = _pagina(
    "Relatório de Discente de Extensão",
    f"""
<table class="listagem"><caption class="listagem">Lista de Relatórios</caption>
<thead><tr><th>Ação de Extensão</th><th>Data Envio</th><th>Parecer</th><th></th><th></th>
<th></th></tr></thead>
<tr class="linhaPar"><td>PROJETO FICTICIO</td><td>05/12/2026</td><td>APROVADO</td>
<td>{_jsf("j_id_jsp_4_1", "j_id_jsp_4_2", "", "Enviar Relatório")}</td><td></td><td></td></tr>
</table>""",
    "j_id_jsp_4_1",
    "/sigaa/extensao/RelatorioBolsistaExtensao/lista.jsf",
)

RELATORIOS_VAZIO = _pagina(
    "Relatório de Discente de Extensão",
    """
<table class="listagem"><caption class="listagem">Lista de Relatórios</caption>
<thead><tr><th>Ação de Extensão</th><th>Data Envio</th><th>Parecer</th><th></th><th></th>
<th></th></tr></thead>
<tr><td align="center" colspan="6"><font color="red">Não há ações de extensão ativas
onde o usuário atual é bolsista ativo.</font></td></tr>
</table>""",
    "j_id_jsp_4_1",
    "/sigaa/extensao/RelatorioBolsistaExtensao/lista.jsf",
)

FORM_BUSCA = f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2><a href="/sigaa/verPortalDiscente.do">Portal do Discente</a> &gt; Consultar Ações</h2>
<form id="formBuscaAtividade" name="formBuscaAtividade" method="post" action="{BUSCA}">
<input type="hidden" name="formBuscaAtividade" value="formBuscaAtividade">
<table class="formulario"><caption>Busca por Ações de Extensão</caption>
<tr><td><input type="checkbox" name="formBuscaAtividade:selectBuscaTitulo"></td>
<td>Título da Ação:</td><td><input type="text" name="formBuscaAtividade:buscaTitulo"></td></tr>
<tr><td><input type="checkbox" name="formBuscaAtividade:selectBuscaAno"></td><td>Ano:</td>
<td><input type="text" name="formBuscaAtividade:buscaAno" value="2026"></td></tr>
<tr><td><input type="checkbox" name="formBuscaAtividade:selectBuscaCodigo"></td><td>Código:</td>
<td><input type="text" name="formBuscaAtividade:buscaCodigo"></td></tr>
<tr><td></td><td>Edital:</td><td><select name="formBuscaAtividade:buscaEdital" onchange="submit();">
<option value="0" selected="selected">-- SELECIONE --</option></select></td></tr>
<tr><td></td><td>Tipo:</td><td><select name="formBuscaAtividade:buscaTipoAcao" multiple="multiple">
<option value="1">PROGRAMA</option><option value="2">PROJETO</option></select></td></tr>
<tr><td></td><td>Programa:</td><td><select name="formBuscaAtividade:programaEstrategico">
</select></td></tr>
<tr><td colspan="3"><input type="submit" name="formBuscaAtividade:btBuscar" value="Buscar">
<input type="submit" name="formBuscaAtividade:btCancelar" value="Cancelar"></td></tr>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id3">
</form>
"""

RESULTADO_BUSCA = (
    FORM_BUSCA
    + f"""
<form id="form" name="form" method="post" action="{BUSCA}">
<input type="hidden" name="form" value="form">
<table class="listagem" id="listagem"><caption>Ações de extensão localizadas (2)</caption>
<thead><tr><th>Código</th><th width="50%">Título</th><th>Unidade</th><th>Situação</th>
<th>Dimensão Acadêmica</th><th> </th><th> </th></tr></thead>
<tbody>
<tr class="linhaPar"><td>EV001-2025</td><td>
 Semana Ficticia de Testes<br/><i>Coordenador(a): PROFESSOR FICTICIO</i></td>
<td>DEPTO</td><td>CONCLUÍDA</td><td>EXTENSÃO</td>
<td>{_jsf("form", "j_id_jsp_5_1:0:visualizar", ",'id':'1','print':'false'", "Visualizar Ação")}</td>
<td></td></tr>
<tr class="linhaImpar"><td>PJ002-2024</td><td>PROJETO FICTICIO CONTINUO<br/>
<i>Coordenador(a): OUTRA PROFESSORA</i></td>
<td>DEPTO</td><td>EM EXECUÇÃO</td><td>EXTENSÃO</td><td></td><td></td></tr>
</tbody></table></form></body></html>
"""
)

FORM_BUSCA_HTML = FORM_BUSCA + "</body></html>"


def _linha_cert(
    classe: str, titulo: str, colunas: list[str], valores: list[str], links: list[str]
) -> str:
    ths = "".join(f"<th>{c}</th>" for c in colunas) + "<th></th><th></th><th></th>"
    tds = "".join(f"<td>{v}</td>" for v in valores)
    icones = "".join(f'<td width="2%">{a}</td>' for a in links)
    return (
        f'<tr class="{classe}"><thead><tr><td class="subFormulario" colspan="8"> {titulo}</td>'
        f"</tr><tr>{ths}</tr></thead>{tds}{icones}</tr>"
    )


def _icone(jid: str, titulo: str, extra: str = "") -> str:
    return (
        f'<a href="#" id="form:{jid}" onclick="if(typeof jsfcljs == \'function\'){{jsfcljs('
        f"document.getElementById('form'),{{'form:{jid}':'form:{jid}'{extra}}},'');}}"
        f'return false" title="{titulo}"><img alt="{titulo}" src="/sigaa/img/x.png"/></a>'
    )


EQUIPE = ["Membro Projeto", "Categoria", "Função", "Início", "Fim"]
PUBLICO = ["Participante", "Categoria", "Participação", "Data do Cadastro", "Frequência"]

CERTIFICADOS = _pagina(
    "Documentos autenticados de Extensão",
    '<div class="infoAltRem">: Visualizar : Emitir Declaração : Emitir Certificado</div>'
    + '<table class="listagem"><caption class="listagem">Lista de participações como membro de '
    "equipe organizadora das Ações de Extensão</caption><thead></thead>"
    + _linha_cert(
        "linhaPar",
        "2025 - Semana Ficticia de Testes",
        EQUIPE,
        [
            NOME,
            "DISCENTE",
            '<font color="black">DISCENTE MEMBRO DA EQUIPE</font>',
            "10/03/2025",
            "20/03/2025",
        ],
        [
            _icone("view_membro_equipe_", "Visualizar", ",'idMembro':'901'"),
            "",
            _icone("emitir_certificado_membro_equipe_", "Emitir Certificado"),
        ],
    )
    + _linha_cert(
        "linhaImpar",
        "2024 - PROJETO FICTICIO CONTINUO",
        EQUIPE,
        [NOME, "DISCENTE", "MEMBRO DA EQUIPE EXECUTORA", "01/02/2024", "01/12/2027"],
        [
            _icone("view_membro_equipe_j_id_1", "Visualizar", ",'idMembro':'902'"),
            _icone("emitir_declaracao_membro_equipe_j_id_1", "Emitir Declaração"),
            "",
        ],
    )
    + "</table>"
    + '<table class="listagem"><caption class="listagem">Lista de participações como público '
    "alvo das Ações de Extensão</caption><thead></thead>"
    + _linha_cert(
        "linhaPar",
        "PJ003-2022 - Núcleo Ficticio de Tecnologia",
        PUBLICO,
        [NOME, "DISCENTE (UNIR)", "ALUNO(A)", "08/07/2025", "100%"],
        [_icone("view_participante_", "Visualizar", ",'idCadastroParticipante':'77'"), "", ""],
    )
    + _linha_cert(
        "linhaImpar",
        "Mini Atividade - EV004-2023 - Oficina Ficticia de Jogos",
        PUBLICO,
        [NOME, "DISCENTE (UNIR)", "OUVINTE", "20/06/2023", "100%"],
        [
            _icone("view_participante_j_id_1", "Visualizar", ",'idCadastroParticipante':'77'"),
            "",
            _icone("emitir_certificado_participante_j_id_1", "Emitir Certificado"),
        ],
    )
    + "</table>"
    + '<table class="listagem"><caption class="listagem">Lista de participações como discente '
    'das Ações de Extensão</caption><thead></thead><tr><td align="center" colspan="8">'
    '<font color="red">Usuário atual não participa ou participou como discente de ações de '
    "extensão.</font></td></tr></table>",
    "form",
    LISTA_CERT,
)

VIEW_MEMBRO = f"""
<html><body><div id="relatorio-container">
<h2>Visualizar Membro da Equipe</h2>
<h3 class="tituloTabelaRelatorio">Dados do Membro da Equipe</h3>
<table class="tabelaRelatorio" width="100%">
<tr><th>Título da Ação:</th><td> Semana Ficticia de Testes </td></tr>
<tr><th>Ano da Ação:</th><td> 2025 </td></tr>
<tr><th> Coordenador(a): </th><td> PROFESSOR FICTICIO</td></tr>
<tr><th> Membro da Equipe: </th><td> {NOME}</td></tr>
<tr><th>Categoria:</th><td>DISCENTE</td></tr>
<tr><th>Função:</th><td>DISCENTE MEMBRO DA EQUIPE</td></tr>
<div id="j_id_jsp_9_1">
<tr><th>CH Total:</th><td>60 hora(s)</td></tr>
<tr><th>CH Semanal:</th><td>7 hora(s)</td></tr>
</div>
<tr><th>Data Início:</th><td>10/03/2025</td></tr>
<tr><th>Data Fim:</th><td>20/03/2025</td></tr>
</table></div></body></html>
"""

VIEW_PARTICIPANTE = f"""
<html><body><h2>Visualizar Dados do Participante</h2>
<table class="tabelaRelatorio"><caption>Informações do Cadastro do Participante</caption>
<tr><th>CPF:</th><td>{CPF}</td></tr><tr><th>Nome Completo:</th><td>{NOME}</td></tr>
<tr><th>Rua/Av.:</th><td>{ENDERECO}</td></tr><tr><th>E-mail:</th><td>{EMAIL}</td></tr>
<tr><th>Celular:</th><td>{TELEFONE}</td></tr></table></body></html>
"""


def pdf_sintetico(*linhas: str) -> bytes:
    """PDF mínimo e válido (Helvetica, WinAnsi) com as linhas de texto dadas."""
    texto = "BT /F1 12 Tf 50 750 Td 14 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '"
        for ln in linhas
    )
    stream = texto.encode("cp1252") + b" ET"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


PDF_PUBLICO = pdf_sintetico(
    "CERTIFICADO",
    f"Certificamos que {NOME}, CPF {CPF}, participou da atividade",
    "OFICINA FICTICIA DE JOGOS, Carga horária: 20 horas, coordenada por PROFESSOR FICTICIO.",
)
PDF_DECLARACAO = pdf_sintetico(
    "DECLARAÇÃO",
    f"Declaramos que {NOME}, CPF {CPF}, participa da ação PROJETO FICTICIO CONTINUO,",
    "do evento com carga horária de 4 hora(s), na função de MEMBRO DA EQUIPE EXECUTORA,",
    "com carga horária prevista de 40 hora(s) de atividades desenvolvidas.",
)


def _pdf(conteudo: bytes) -> httpx.Response:
    return httpx.Response(
        200,
        content=conteudo,
        headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="certificado.pdf"',
        },
    )


def _html(texto: str) -> httpx.Response:
    return httpx.Response(200, html=texto)


class Estado:
    def __init__(self) -> None:
        self.cliques: list[str] = []
        self.planos = PLANOS_VAZIO
        self.relatorios = RELATORIOS_VAZIO
        self.busca: dict | None = None


def rotas(estado: Estado):
    paginas_portal = {
        "Consultar Ações": FORM_BUSCA_HTML,
        "Meus Planos de Trabalho": None,
        "Minhas Ações como Membro da Equipe": MINHAS_ACOES,
        "Meus Relatórios": None,
        "Certificados e Declarações": CERTIFICADOS,
        "Visualizar Resultados das Inscrições": portal(OPS),
    }

    def rota(req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return _html(portal())
        if req.method != "POST":
            return None
        if path == PORTAL_PATH:
            for texto, jid in MENU_EXT.items():
                if f"form:{jid}" in dados:
                    estado.cliques.append(texto)
                    if texto == "Meus Planos de Trabalho":
                        return _html(estado.planos)
                    if texto == "Meus Relatórios":
                        return _html(estado.relatorios)
                    if texto.startswith("Inscrição"):
                        raise AssertionError("inscrição nunca pode ser clicada")
                    return _html(paginas_portal[texto])
            if any(k.startswith("form:j_id_jsp_700") for k in dados):
                raise AssertionError("clicou no item de outra seção do menu")
            return None
        if path == BUSCA:
            estado.busca = dados
            return _html(RESULTADO_BUSCA)
        if path == LISTA_CERT:
            chave = next((k for k in dados if k.startswith("form:")), "")
            estado.cliques.append(chave)
            if chave.startswith("form:view_participante"):
                return _html(VIEW_PARTICIPANTE)  # nunca deveria ser pedido
            if chave.startswith("form:view_membro_equipe"):
                assert dados.get("idMembro") in {"901", "902"}
                return _html(VIEW_MEMBRO.replace("60 hora", "8 hora"))
            if chave == "form:emitir_certificado_participante_j_id_1":
                return _pdf(PDF_PUBLICO)
            if chave.startswith("form:emitir_"):
                return _pdf(PDF_DECLARACAO)
        return None

    return [rota]


# --------------------------------------------------------------------------- unitários


def test_link_menu_extensao_escolhe_a_secao():
    a = ex.link_menu_extensao(portal(), "Meus Planos de Trabalho")
    assert a is not None and "j_id_jsp_800_2" in a["onclick"]
    a = ex.link_menu_extensao(portal(), "Meus Relatórios")
    assert "j_id_jsp_800_4" in a["onclick"]
    assert ex.link_menu_extensao(portal(), "Inexistente") is None
    assert ex.eh_portal(portal())


def test_mensagens_ops_e_aviso_em_tabela():
    msgs = ex.mensagens(portal(OPS))
    assert any("não participou de nenhum processo" in m for m in msgs)
    assert not any("reiniciado" in m for m in msgs)
    assert ex.mensagens(PLANOS_VAZIO) == [
        "Usuário atual não participa ou participou como discente de ações de extensão."
    ]


def test_parse_minhas_acoes():
    acoes, msgs = ex.parse_minhas_acoes(MINHAS_ACOES)
    assert [(a.codigo, a.titulo, a.data_cadastro) for a in acoes] == [
        ("EV001-2025", "Semana Ficticia de Testes", "10/03/2025"),
        ("PJ002-2024", "PROJETO FICTICIO CONTINUO", "01/02/2024"),
    ]
    assert msgs == []


def test_parse_planos_e_relatorios():
    assert ex.parse_planos(PLANOS_VAZIO)[0] == []
    p, _ = ex.parse_planos(PLANOS)
    assert p == [
        ex.PlanoTrabalho("PROJETO FICTICIO", "BOLSISTA", "01/03/2026", "30/11/2026", "ATIVO")
    ]
    r, _ = ex.parse_relatorios(RELATORIOS)
    assert r == [ex.RelatorioExtensao("PROJETO FICTICIO", "05/12/2026", "APROVADO")]
    vazio, msgs = ex.parse_relatorios(RELATORIOS_VAZIO)
    assert vazio == [] and "bolsista ativo" in msgs[0]


def test_parse_resultados_sem_inscricoes_volta_ao_portal():
    res, msgs = ex.parse_resultados(portal(OPS))
    assert res == [] and "processo de seletivo" in msgs[0]


def test_parse_resultados_com_tabela():
    html = _pagina(
        "Resultados",
        '<table class="listagem"><thead><tr><th>Ação</th><th>Situação</th><th></th></tr></thead>'
        "<tr><td>CURSO FICTICIO</td><td>APROVADO</td><td></td></tr></table>",
        "f",
        "/x.jsf",
    )
    assert ex.parse_resultados(html)[0] == [{"Ação": "CURSO FICTICIO", "Situação": "APROVADO"}]


def test_layout_desconhecido_vira_erro():
    with pytest.raises(SigaaError, match="layout|mudou"):
        ex.parse_planos("<html><body><p>nada</p></body></html>")


def test_parse_busca_acoes():
    acoes, _ = ex.parse_busca_acoes(RESULTADO_BUSCA)
    assert acoes[0] == ex.AcaoExtensao(
        "EV001-2025",
        "Semana Ficticia de Testes",
        "PROFESSOR FICTICIO",
        "DEPTO",
        "CONCLUÍDA",
        "EXTENSÃO",
    )
    assert acoes[1].coordenador == "OUTRA PROFESSORA" and acoes[1].situacao == "EM EXECUÇÃO"
    assert ex.parse_busca_acoes(FORM_BUSCA_HTML) == ([], [])


def test_dados_busca():
    form = ex.soup_of(FORM_BUSCA).find("form")
    d = ex._dados_busca(form, "semana", None)
    p = "formBuscaAtividade:"
    assert d[p + "selectBuscaTitulo"] == "on" and d[p + "buscaTitulo"] == "semana"
    assert p + "selectBuscaAno" not in d and d[p + "btBuscar"] == "Buscar"
    assert p + "btCancelar" not in d
    assert p + "buscaTipoAcao" not in d and p + "programaEstrategico" not in d
    d = ex._dados_busca(form, "ev001-2025", 2025)
    assert d[p + "selectBuscaCodigo"] == "on" and d[p + "buscaCodigo"] == "EV001-2025"
    assert d[p + "selectBuscaAno"] == "on" and d[p + "buscaAno"] == "2025"
    d = ex._dados_busca(form, None, None)
    assert d[p + "selectBuscaAno"] == "on" and d[p + "buscaAno"] == "2026"
    assert p + "selectBuscaTitulo" not in d


def test_parse_certificados():
    certs, msgs = ex.parse_certificados(CERTIFICADOS)
    assert [c.numero for c in certs] == [1, 2, 3, 4]
    c1, c2, c3, c4 = certs
    assert (c1.tipo_participacao, c1.acao, c1.ano, c1.codigo) == (
        "membro_equipe",
        "Semana Ficticia de Testes",
        "2025",
        None,
    )
    assert (c1.categoria, c1.funcao, c1.inicio, c1.fim) == (
        "DISCENTE",
        "DISCENTE MEMBRO DA EQUIPE",
        "10/03/2025",
        "20/03/2025",
    )
    assert c1.documentos == ["certificado"] and c2.documentos == ["declaracao"]
    assert (c3.tipo_participacao, c3.codigo, c3.ano, c3.documentos) == (
        "publico_alvo",
        "PJ003-2022",
        "2022",
        [],
    )
    assert (c4.subatividade, c4.codigo, c4.acao) == (
        "Mini Atividade",
        "EV004-2023",
        "Oficina Ficticia de Jogos",
    )
    assert (c4.funcao, c4.data_cadastro, c4.frequencia) == ("OUVINTE", "20/06/2023", "100%")
    assert any("não participa ou participou como discente" in m for m in msgs)
    texto = json.dumps(ex.to_dict(certs), ensure_ascii=False)
    assert NOME not in texto


def test_titulo_acao():
    assert ex._titulo_acao("EV001-2025 - Evento Ficticio") == {
        "acao": "Evento Ficticio",
        "codigo": "EV001-2025",
        "ano": "2025",
        "subatividade": None,
    }
    assert ex._titulo_acao("Sem padrão")["acao"] == "Sem padrão"


def test_parse_ch_visualizar():
    assert ex.parse_ch_visualizar(VIEW_MEMBRO) == 60
    assert ex.parse_ch_visualizar(VIEW_PARTICIPANTE) is None


def test_carga_horaria_pdf():
    assert ex.carga_horaria_pdf(ex.texto_pdf(PDF_PUBLICO)) == 20
    # membro da equipe: a CH dele, não a do evento citado antes
    assert ex.carga_horaria_pdf(ex.texto_pdf(PDF_DECLARACAO), membro_equipe=True) == 40
    assert ex.carga_horaria_pdf("com carga horária de 4,5 hora(s)") == 4.5
    assert ex.carga_horaria_pdf("com 60 hora(s) de atividades") == 60
    assert ex.carga_horaria_pdf("sem número") is None
    with pytest.raises(SigaaError, match="PDF"):
        ex.texto_pdf(b"%PDF-1.4 lixo")


def test_escolher_item():
    itens, _ = ex.certificados_com_links(CERTIFICADOS)
    assert ex.escolher_item(itens, "4")[0].codigo == "EV004-2023"
    assert ex.escolher_item(itens, "oficina ficticia")[0].numero == 4
    assert ex.escolher_item(itens, "EV004-2023")[0].numero == 4
    with pytest.raises(SigaaError, match="não tem certificado"):
        ex.escolher_item(itens, "3")
    with pytest.raises(SigaaError, match="não existe"):
        ex.escolher_item(itens, "99")
    with pytest.raises(SigaaError, match="Mais de um"):
        ex.escolher_item(itens, "ficticia")
    with pytest.raises(SigaaError, match="Nenhum"):
        ex.escolher_item(itens, "inexistente")


# --------------------------------------------------------------------------- integração


@pytest.fixture
def estado(monkeypatch, tmp_path: Path):
    e = Estado()
    fake = FakeSigaa(rotas=rotas(e))
    monkeypatch.setattr(app, "_client", make_client(fake))
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path))
    app.invalidar_cache("extensao:")
    yield e
    app.invalidar_cache("extensao:")


def _sem_dados_pessoais(resposta) -> None:
    texto = json.dumps(resposta, ensure_ascii=False)
    for dado in PESSOAIS:
        assert dado not in texto, dado


async def test_certificados_sem_carga_horaria(estado):
    r = await ex.certificados_extensao()
    assert r["total"] == 4 and "carga_horaria_total" not in r
    assert all(c["carga_horaria"] is None for c in r["certificados"])
    assert estado.cliques == ["Certificados e Declarações"]  # só a lista
    _sem_dados_pessoais(r)


async def test_certificados_com_carga_horaria(estado):
    r = await ex.certificados_extensao(incluir_carga_horaria=True)
    c = {x["numero"]: x for x in r["certificados"]}
    assert (c[1]["carga_horaria"], c[1]["carga_horaria_origem"]) == (8, "visualizar (CH Total)")
    assert c[2]["carga_horaria"] == 8
    assert c[3]["carga_horaria"] is None and "Sem certificado" in c[3]["observacao"]
    assert (c[4]["carga_horaria"], c[4]["carga_horaria_origem"]) == (20, "pdf (certificado)")
    assert r["carga_horaria_total"] == 36
    # "Visualizar" do público-alvo (CPF, endereço...) nunca é aberto
    assert not any(k.startswith("form:view_participante") for k in estado.cliques)
    assert estado.cliques.count("form:view_membro_equipe_") == 1
    _sem_dados_pessoais(r)


async def test_carga_horaria_fallback_pdf_membro(estado, monkeypatch):
    monkeypatch.setattr(ex, "parse_ch_visualizar", lambda html: None)
    r = await ex.certificados_extensao(incluir_carga_horaria=True, atualizar=True)
    c = {x["numero"]: x for x in r["certificados"]}
    assert (c[2]["carga_horaria"], c[2]["carga_horaria_origem"]) == (40, "pdf (declaracao)")
    _sem_dados_pessoais(r)


async def test_baixar_certificado(estado, tmp_path: Path):
    r = await ex.baixar_certificado_extensao("oficina")
    caminho = Path(r["caminho"])
    assert caminho.parent == tmp_path / "extensao"
    assert caminho.read_bytes()[:4] == b"%PDF"
    assert caminho.name.startswith("certificado_extensao_EV004-2023_")
    assert (r["documento"], r["carga_horaria"], r["numero"]) == ("certificado", 20, 4)
    _sem_dados_pessoais(r)
    # de novo: não sobrescreve
    r2 = await ex.baixar_certificado_extensao("4", pasta=str(tmp_path / "outra"))
    r3 = await ex.baixar_certificado_extensao("4", pasta=str(tmp_path / "outra"))
    assert r2["caminho"] != r3["caminho"] and "(1)" in r3["caminho"]


async def test_baixar_declaracao_e_erros(estado):
    r = await ex.baixar_certificado_extensao("2")
    assert r["documento"] == "declaracao" and r["carga_horaria"] == 40
    r = await ex.baixar_certificado_extensao("2", documento="certificado")
    assert "erro" in r and "não tem certificado" in r["erro"]
    r = await ex.baixar_certificado_extensao("3")
    assert "erro" in r
    r = await ex.baixar_certificado_extensao("1", documento="outro")
    assert "erro" in r


async def test_minhas_acoes_com_funcao_e_periodo(estado):
    r = await ex.minhas_acoes_extensao()
    a = {x["codigo"]: x for x in r["acoes"]}
    assert r["total"] == 2
    assert (a["EV001-2025"]["funcao"], a["EV001-2025"]["inicio"]) == (
        "DISCENTE MEMBRO DA EQUIPE",
        "10/03/2025",
    )
    assert a["EV001-2025"]["documento_disponivel"] == "certificado"
    assert a["PJ002-2024"]["documento_disponivel"] == "declaracao"
    assert estado.cliques == ["Minhas Ações como Membro da Equipe", "Certificados e Declarações"]
    _sem_dados_pessoais(r)


async def test_planos_relatorios_resultados(estado):
    r = await ex.planos_trabalho_extensao()
    assert r["total"] == 0 and "não participa" in r["mensagens"][0]
    estado.planos = PLANOS
    r = await ex.planos_trabalho_extensao(atualizar=True)
    assert r["planos"][0]["situacao"] == "ATIVO"
    r = await ex.relatorios_extensao()
    assert r["total"] == 0 and r["mensagens"]
    estado.relatorios = RELATORIOS
    r = await ex.relatorios_extensao(atualizar=True)
    assert r["relatorios"] == [
        {"acao": "PROJETO FICTICIO", "data_envio": "05/12/2026", "parecer": "APROVADO"}
    ]
    r = await ex.resultados_inscricoes_extensao()
    assert r["total"] == 0 and "processo de seletivo" in r["mensagens"][0]
    assert "Inscrição On-line em Ações de Extensão" not in estado.cliques


async def test_acoes_extensao_busca(estado):
    r = await ex.acoes_extensao("Semana")
    assert r["total"] == 2 and r["acoes"][0]["codigo"] == "EV001-2025"
    assert estado.busca["formBuscaAtividade:buscaTitulo"] == "Semana"
    assert estado.busca["formBuscaAtividade:btBuscar"] == "Buscar"
    assert estado.busca["javax.faces.ViewState"] == "j_id3"


async def test_link_proibido_recusado(estado):
    c = app.get_client()
    with pytest.raises(SigaaError, match="recusado"):
        await ex.html_menu(c, "Inscrição On-line em Ações de Extensão")
    assert estado.cliques == []


async def test_menu_ausente_vira_erro(monkeypatch):
    def sem_extensao(req, dados):
        if req.method == "GET" and req.url.path == PORTAL_PATH:
            return _html(portal().replace(">Extensão<", ">Outra<"))

    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=[sem_extensao])))
    app.invalidar_cache("extensao:")
    r = await ex.planos_trabalho_extensao()
    assert "erro" in r and "Extensão > Meus Planos de Trabalho" in r["erro"]
    app.invalidar_cache("extensao:")
