"""AACC: parsers (HTML sintético com a estrutura real) e fluxos contra o FakeSigaa."""

from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import aacc as A

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

BASE = "/sigaa/graduacao/registro_atividade_autonoma"
PORTAL_PATH = "/sigaa/portais/discente/beta/discente.jsf"

# ----------------------------------------------------------------------------- fixtures

PORTAL = """
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="form" name="form" method="post" action="/sigaa/portais/discente/beta/discente.jsf">
<input type="hidden" name="form" value="form" />
<ul><li><a href="#" onclick="if(typeof jsfcljs == 'function'){jsfcljs(document.getElementById('form'),{'form:j_id_jsp_1_70':'form:j_id_jsp_1_70'},'');}return false"> Registro de Atividades Curriculares Complementares </a></li></ul>
<input type="hidden" name="javax.faces.ViewState" value="j_id1" />
</form>
</body></html>
"""

GRUPO = "ATIVIDADES ACADÊMICO CIENTÍFICO-CULTURAIS - AACC"


def _linha(classe, data, tipo, obs, ch, status, n, alterar=False):
    sufixo = "" if n == 1 else f"j_id_{n - 1}"
    alt = (
        f"""<a href="#" title="Alterar Registro" onclick="if(typeof jsfcljs == 'function'){{"""
        f"""jsfcljs(document.getElementById('form'),{{'form:alterar{sufixo}':"""
        f"""'form:alterar{sufixo}','id':'{900 + n}'}},'');}}return false">"""
        """<img src="/sigaa/img/alterar.gif" /></a>"""
        if alterar
        else ""
    )
    return f"""
    <tr class="{classe}">
      <th style="text-align: center;">{data}</th>
      <th style="text-align: left;">{tipo}</th>
      <th style="text-align: left;">{obs}</th>
      <th style="text-align: right;">{ch}</th>
      <th style="text-align: left;">{status}</th>
      <td width="2%">
        <a id="form:detalhar{sufixo}" href="#" style="border: 0;" title="Detalhar Anota&ccedil;&atilde;o" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:detalhar{sufixo}':'form:detalhar{sufixo}','id':'{900 + n}'}},'');}}return false"><img src="/sigaa/img/view.gif" /></a>
      </td>
      <td width="2%">{alt}</td>
    </tr>"""


LINHAS = [
    ("05/09/2023", "ACADÊMICA - PARTICIPAÇÃO EM CURSOS OU MINICURSOS,", "Curso de teste", "10.0h",
     "SUBMETIDO PARA ANÁLISE"),
    ("15/03/2024", "ACADÊMICA - PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO", "Maratona regional",
     "20.0h", "APROVADO"),
    ("21/10/2024", "CIENTÍFICA - PARTICIPAÇÃO COMO OUVINTE EM EVENTOS", "Semana acadêmica",
     "10.0h", "RETORNADO PARA ADEQUAÇÃO"),
]  # fmt: skip


def _lista(linhas, aprovado="20h", mensagem=""):
    corpo = "".join(
        _linha(
            "linhaPar" if i % 2 else "linhaImpar", *lin, n=i + 1, alterar=lin[4].startswith("RET")
        )
        for i, lin in enumerate(linhas)
    )
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
{mensagem}
<div id="conteudo">
<h2>Registro da Atividade Curricular Complementar</h2>
<p>Abaixo estão listadas as suas solicitações de registro de atividades curriculares
complementares.</p>
<form id="form" name="form" method="post" action="{BASE}/lista.jsf"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" />
<div class="infoAltRem">
  <a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:j_id_jsp_8_3':'form:j_id_jsp_8_3'}},'');}}return false">Cadastrar Novo Registro</a>
</div>
<table class="listagem">
  <caption>Registros de Atividades Curriculares Complementares do Discente ({len(linhas)})</caption>
  <thead><tr>
    <th style="text-align: center;">Data</th><th style="text-align: left;">Tipo</th>
    <th style="text-align: left;">Observação / Descrição</th>
    <th style="text-align: right;">CH</th><th style="text-align: left;">Status</th>
    <th width="2%"></th><th width="2%"></th>
  </tr></thead>
  <tbody>
    <tr><td colspan="7" class="subFormulario">{GRUPO}</td></tr>
    {corpo}
    <tr class="caixaCinza">
      <th colspan="3" style="text-align: right"><b>Carga Horária Total Aprovada:</b></th>
      <th><b>{aprovado}</b></th><th colspan="3"></th>
    </tr>
  </tbody>
  <tfoot><tr><td colspan="7" style="text-align: center">
    <input id="form:btnCancelar" type="submit" name="form:btnCancelar" value="Cancelar" />
  </td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id3" />
</form>
</div>
</body></html>
"""


LISTA = _lista(LINHAS)

LISTA_VAZIA = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<h2>Registro da Atividade Curricular Complementar</h2>
<form id="form" name="form" method="post" action="{BASE}/lista.jsf">
<a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:j_id_jsp_8_3':'form:j_id_jsp_8_3'}},'');}}return false">Cadastrar Novo Registro</a>
<input type="hidden" name="javax.faces.ViewState" value="j_id3" />
</form></body></html>
"""

DETALHE = f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="form" name="form" method="post" action="{BASE}/view.jsf"
      enctype="application/x-www-form-urlencoded">
<input type="hidden" name="form" value="form" />
<table class="visualizacao" style="width: 90%">
<caption> Detalhes do Registro da Atividade </caption>
<tbody>
<tr><th>Matrícula:</th><td>000000000</td></tr>
<tr><th>Nome:</th><td>ALUNO FICTICIO</td></tr>
<tr><th>Tipo da Atividade Curricular Complementar:</th><td>
  {GRUPO}/ACADÊMICA - PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO (20.0h)</td></tr>
<tr><th>Comprovante da Atividade:</th><td>
  <a href="#" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:j_id_jsp_5_6':'form:j_id_jsp_5_6'}},'_blank');}}return false" title="Baixar arquivo">
    certificado_maratona.pdf <img src="/sigaa/img/view.gif" /></a></td></tr>
<tr><th>Carga Horária Desenvolvida:</th><td> 20,00 h </td></tr>
<tr><th>Observações:</th><td> Maratona regional </td></tr>
<tr><th>Status:</th><td> APROVADO </td></tr>
</tbody>
<tfoot><tr><td colspan="2">
  <input id="form:listar" name="form:listar" type="submit" value="&lt;&lt; Voltar"/>
  <input id="form:btnCancelar" name="form:btnCancelar" type="submit" value="Cancelar"/>
</td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id4" />
</form></body></html>
"""

OPCOES = [
    ("2201", "ACADÊMICA - ATIVIDADES DE MONITORIA EM DISCIPLINA DO CURSO", "50.0"),
    ("2352", "ACADÊMICA - PARTICIPAÇÃO EM CURSOS OU MINICURSOS,", "10.0"),
    ("2358", "ACADÊMICA - PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO", "20.0"),
    ("2345", "CIENTÍFICA - PARTICIPAÇÃO COMO OUVINTE EM EVENTOS", "10.0"),
    ("2361", "CULTURAL -PARTICIPAÇÃO EM EVENTOS CULTURAIS", "5.0"),
    ("2350", "EXTENSÃO - PARTICIPAÇÃO COMO OUVINTE EM CURSOS DE EXTENSÃO", "10.0"),
]


def _formulario(erro=""):
    opts = "".join(f'<option value="{v}">{GRUPO}/{t} ({ch}h)</option>' for v, t, ch in OPCOES)
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
{erro}
<div class="descricaoOperacao"><p>Caro discente,</p>
<p>Utilize este formulário para solicitar validação de atividades autônomas.</p></div>
<form id="form" name="form" method="post" action="{BASE}/form.jsf"
      enctype="multipart/form-data">
<input type="hidden" name="form" value="form" />
<table class="formulario" style="width: 880px;">
<caption> Informe os Detalhes do Registro da Atividade </caption>
<tbody>
<tr><td colspan="2" class="subFormulario">Dados do Discente</td></tr>
<tr><th class="rotulo">Matrícula:</th><td>000000000</td></tr>
<tr><td colspan="2" class="subFormulario">Dados da Atividade Curricular Complementar</td></tr>
<tr><th class="required">Comprovante da Atividade:</th>
  <td><input type="file" id="form:arquivo" name="form:arquivo" /></td></tr>
<tr><th class="required">Tipo da Atividade Curricular Complementar:</th>
  <td><select id="form:tipoAtividadeAutonoma" name="form:tipoAtividadeAutonoma" size="1">
    <option value="0">-- SELECIONE --</option>{opts}</select></td></tr>
<tr><th class="required">Observação / Descrição:</th>
  <td><input id="form:observacoes" type="text" name="form:observacoes" value=""
             maxlength="80" size="80" /></td></tr>
</tbody>
<tfoot><tr><td colspan="2">
  <input id="form:btnCancelar" type="submit" name="form:btnCancelar" value="Cancelar" />
  <input id="form:submeter" type="submit" name="form:submeter" value="Próximo Passo &gt;&gt;" />
</td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id5" />
</form></body></html>
"""


FORMULARIO = _formulario()
RECUSADO = _formulario(
    '<div id="painel-erros"><ul class="erros"><li>Comprovante da Atividade: Campo obrigatório '
    "não informado.</li></ul></div>"
)


def _confirmacao(enctype="application/x-www-form-urlencoded", extra=""):
    return f"""
<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<form id="form" name="form" method="post" action="{BASE}/confirma.jsf" enctype="{enctype}">
<input type="hidden" name="form" value="form" />
<table class="visualizacao">
<caption>Confirme os dados do registro</caption>
<tr><th>Matrícula:</th><td>000000000</td></tr>
<tr><th>Tipo da Atividade Curricular Complementar:</th>
  <td>{GRUPO}/CULTURAL -PARTICIPAÇÃO EM EVENTOS CULTURAIS (5.0h)</td></tr>
<tr><th>Comprovante da Atividade:</th><td>comprovante.txt</td></tr>
<tr><th>Observação / Descrição:</th><td>Cinema com debate</td></tr>
{extra}
<tfoot><tr><td colspan="2">
  <input id="form:voltar" type="submit" name="form:voltar" value="&lt;&lt; Voltar" />
  <input id="form:btnCancelar" type="submit" name="form:btnCancelar" value="Cancelar" />
  <input id="form:confirmar" type="submit" name="form:confirmar" value="Confirmar" />
</td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" value="j_id6" />
</form></body></html>
"""


CONFIRMACAO = _confirmacao()
CONFIRMACAO_SENHA = _confirmacao(
    extra='<tr><th>Senha:</th><td><input type="password" name="form:senha" /></td></tr>'
)
OUTRO_PASSO = FORMULARIO.replace('<input type="file" id="form:arquivo" name="form:arquivo" />', "")

NOVA = ("15/12/2026", "CULTURAL -PARTICIPAÇÃO EM EVENTOS CULTURAIS", "Cinema com debate", "5.0h",
        "SUBMETIDO PARA ANÁLISE")  # fmt: skip
LISTA_DEPOIS = _lista(
    [*LINHAS, NOVA],
    mensagem='<div id="painel-erros"><ul class="info"><li>Operação realizada com sucesso!'
    "</li></ul></div>",
)


# ----------------------------------------------------------------------------- unitários


def test_dividir_tipo():
    assert A.dividir_tipo(f"{GRUPO}/ACADÊMICA - MONITORIA - 50 HORAS (50.0h)") == (
        GRUPO,
        "ACADÊMICA",
        "MONITORIA - 50 HORAS",
        50.0,
    )
    assert A.dividir_tipo("CULTURAL -CINEMA E TEATRO") == (
        None,
        "CULTURAL",
        "CINEMA E TEATRO",
        None,
    )
    assert A.dividir_tipo("ACADÊMICA - CURSOS,") == (None, "ACADÊMICA", "CURSOS", None)


def test_parse_lista():
    lista = A.parse_lista(LISTA)
    assert lista.total_registros == 3
    r1, _r2, r3 = lista.registros
    assert (r1.indice, r1.data, r1.data_original) == (1, "2023-09-05", "05/09/2023")
    assert r1.grupo == GRUPO and r1.categoria == "ACADÊMICA"
    assert r1.descricao == "PARTICIPAÇÃO EM CURSOS OU MINICURSOS"
    assert r1.observacao == "Curso de teste" and r1.carga_horaria == 10.0
    assert r1.status == "SUBMETIDO PARA ANÁLISE" and r1.pode_alterar is False
    assert r3.categoria == "CIENTÍFICA" and r3.pode_alterar is True
    assert lista.carga_horaria_total_aprovada == 20.0
    assert lista.por_status["APROVADO"] == {"registros": 1, "carga_horaria": 20.0}
    assert lista.por_categoria["ACADÊMICA"] == {"registros": 2, "carga_horaria": 30.0}
    assert lista.por_categoria["CIENTÍFICA"] == {"registros": 1, "carga_horaria": 10.0}


def test_parse_lista_vazia_e_layout_desconhecido():
    vazia = A.parse_lista(LISTA_VAZIA)
    assert vazia.registros == [] and vazia.carga_horaria_total_aprovada is None
    with pytest.raises(SigaaError, match="layout"):
        A.parse_lista("<html><body><p>outra coisa</p></body></html>")


def test_parse_detalhe_sem_dados_pessoais():
    d = A.parse_detalhe(DETALHE)
    assert d.grupo == GRUPO and d.categoria == "ACADÊMICA"
    assert d.descricao == "PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO"
    assert d.carga_horaria_maxima_tipo == 20.0 and d.carga_horaria == 20.0
    assert d.comprovante == "certificado_maratona.pdf"
    assert d.observacao == "Maratona regional" and d.status == "APROVADO"
    texto = str(A.to_dict(d))
    assert "000000000" not in texto and "FICTICIO" not in texto
    assert A.link_comprovante(DETALHE) is not None
    with pytest.raises(SigaaError):
        A.parse_detalhe(LISTA)


def test_parse_formulario():
    f = A.parse_formulario(FORMULARIO)
    assert (f.form_id, f.action) == ("form", f"{BASE}/form.jsf")
    assert (f.campo_arquivo, f.campo_tipo, f.campo_observacao) == (
        "form:arquivo",
        "form:tipoAtividadeAutonoma",
        "form:observacoes",
    )
    assert f.max_observacao == 80
    assert f.botao_proximo == ("form:submeter", "Próximo Passo >>")
    assert [t.id for t in f.tipos] == [v for v, _, _ in OPCOES]  # sem o "-- SELECIONE --"
    cult = f.tipos[4]
    assert (cult.grupo, cult.categoria, cult.descricao, cult.carga_horaria) == (
        GRUPO,
        "CULTURAL",
        "PARTICIPAÇÃO EM EVENTOS CULTURAIS",
        5.0,
    )
    with pytest.raises(SigaaError, match="Formulário"):
        A.parse_formulario(LISTA)


def test_escolher_tipo():
    tipos = A.parse_formulario(FORMULARIO).tipos
    assert A.escolher_tipo(tipos, "maratona").id == "2358"
    assert A.escolher_tipo(tipos, "2201").id == "2201"
    assert A.escolher_tipo(tipos, "participacao em eventos culturais").id == "2361"  # sem acento
    with pytest.raises(SigaaError, match="ambíguo.*2345.*2350"):
        A.escolher_tipo(tipos, "como ouvinte")
    with pytest.raises(SigaaError, match="não encontrado.*Tipos disponíveis"):
        A.escolher_tipo(tipos, "estágio")


def test_escolher_registro():
    itens = A._iter_registros(A.soup_of(LISTA))
    assert A.escolher_registro(itens, 2)[0].observacao == "Maratona regional"
    assert A.escolher_registro(itens, "semana")[0].indice == 3
    assert A.escolher_registro(itens, "2023-09-05")[0].indice == 1
    with pytest.raises(SigaaError, match="ambíguo"):
        A.escolher_registro(itens, "ACADÊMICA")
    with pytest.raises(SigaaError, match="inválido"):
        A.escolher_registro(itens, "7")


def test_interpretar_etapa2():
    ok = A.interpretar_etapa2(CONFIRMACAO)
    assert ok["situacao"] == "confirmacao"
    assert ok["botao"][:2] == ("form:confirmar", "Confirmar")
    assert "Matrícula" not in ok["rotulos"]
    assert A.interpretar_etapa2(RECUSADO)["situacao"] == "erro"
    assert A.interpretar_etapa2(LISTA_DEPOIS)["situacao"] == "sucesso"
    senha = A.interpretar_etapa2(CONFIRMACAO_SENHA)
    assert senha["situacao"] == "inesperada" and senha["campos_extras"] == ["form:senha"]
    outro = A.interpretar_etapa2(OUTRO_PASSO)
    assert outro["situacao"] == "inesperada"
    assert "Próximo Passo >>" in outro["botoes"]
    # tela só com Voltar/Cancelar: nunca é confirmação
    assert A.interpretar_etapa2(DETALHE)["situacao"] == "inesperada"


# ----------------------------------------------------------------------------- integração


class Rotas:
    """Rotas do FakeSigaa para o módulo de AACC; registra os POSTs de escrita."""

    def __init__(self, etapa2: str = CONFIRMACAO, lista: str = LISTA):
        self.etapa2 = etapa2
        self.lista = lista
        self.registrado = False
        self.etapa1: list[httpx.Request] = []
        self.confirmacoes: list[httpx.Request] = []
        self.formularios_abertos = 0

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == PORTAL_PATH:
            return httpx.Response(200, text=PORTAL)
        if req.method != "POST":
            return None
        if path == PORTAL_PATH and "form:j_id_jsp_1_70" in dados:
            return httpx.Response(200, text=LISTA_DEPOIS if self.registrado else self.lista)
        if path == f"{BASE}/lista.jsf":
            assert dados["javax.faces.ViewState"] == "j_id3"
            assert "form:btnCancelar" not in dados
            if any(k.startswith("form:detalhar") for k in dados):
                assert dados["id"] == "902"
                return httpx.Response(200, text=DETALHE)
            if "form:j_id_jsp_8_3" in dados:
                self.formularios_abertos += 1
                return httpx.Response(200, text=FORMULARIO)
        if path == f"{BASE}/view.jsf" and "form:j_id_jsp_5_6" in dados:
            assert dados["javax.faces.ViewState"] == "j_id4"
            return httpx.Response(
                200,
                content=b"%PDF-1.4 certificado",
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="certificado_maratona.pdf"',
                },
            )
        if path == f"{BASE}/form.jsf":
            self.etapa1.append(req)
            if self.etapa2 is LISTA_DEPOIS:  # cadastro direto, sem tela de confirmação
                self.registrado = True
            return httpx.Response(200, text=self.etapa2)
        if path == f"{BASE}/confirma.jsf":
            self.confirmacoes.append(req)
            self.registrado = True
            return httpx.Response(200, text=LISTA_DEPOIS)
        return None


@pytest.fixture
def ambiente(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "DOWNLOAD_DIR", str(tmp_path / "downloads"))

    def criar(**kw):
        rotas = Rotas(**kw)
        fake = FakeSigaa(rotas=[rotas])
        monkeypatch.setattr(app, "_client", make_client(fake))
        app.invalidar_cache()
        return rotas, fake

    yield criar
    app.invalidar_cache()


@pytest.fixture
def arquivo(tmp_path):
    p = tmp_path / "comprovante.txt"
    p.write_text("certificado de participação\n", encoding="utf-8")
    return p


def _posts_escrita(fake: FakeSigaa) -> list[str]:
    return [p for p, _ in fake.posts if p.endswith(("/form.jsf", "/confirma.jsf"))]


async def test_listar_aacc(ambiente):
    ambiente()
    res = await A.listar_aacc()
    assert res["total_registros"] == 3
    assert res["registros"][1]["data"] == "2024-03-15"
    assert res["registros"][1]["carga_horaria"] == 20.0
    assert res["carga_horaria_total_aprovada"] == 20.0
    assert res["por_status"]["SUBMETIDO PARA ANÁLISE"]["registros"] == 1


async def test_detalhar_aacc(ambiente):
    ambiente()
    res = await A.detalhar_aacc("maratona")
    assert res["indice"] == 2 and res["comprovante"] == "certificado_maratona.pdf"
    assert res["carga_horaria"] == 20.0 and res["status"] == "APROVADO"
    assert "000000000" not in str(res)


async def test_baixar_comprovante_aacc(ambiente, tmp_path):
    ambiente()
    res = await A.baixar_comprovante_aacc("2")
    assert res["arquivo"] == "certificado_maratona.pdf" and res["mime"] == "application/pdf"
    assert res["caminho"].startswith(str(tmp_path / "downloads" / "aacc"))
    assert Path(res["caminho"]).read_bytes() == b"%PDF-1.4 certificado"
    de_novo = await A.baixar_comprovante_aacc("2")  # não sobrescreve
    assert de_novo["arquivo"] == "certificado_maratona (1).pdf"
    outra = await A.baixar_comprovante_aacc("2", pasta=str(tmp_path / "outra"))
    assert outra["caminho"].startswith(str(tmp_path / "outra"))


async def test_tipos_aacc_sem_enviar(ambiente):
    rotas, fake = ambiente()
    res = await A.tipos_aacc()
    assert res["total"] == len(OPCOES) and res["max_observacao"] == 80
    assert res["tipos"][2] == {
        "id": "2358",
        "grupo": GRUPO,
        "categoria": "ACADÊMICA",
        "descricao": "PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO",
        "carga_horaria": 20.0,
        "rotulo": f"{GRUPO}/ACADÊMICA - PARTICIPAÇÃO NA MARATONA DE PROGRAMAÇÃO (20.0h)",
    }
    assert rotas.formularios_abertos == 1 and _posts_escrita(fake) == []


async def test_previa_sem_confirmar_nao_envia(ambiente, arquivo):
    rotas, fake = ambiente()
    res = await A.registrar_aacc("eventos culturais", str(arquivo), "Cinema com debate")
    assert res["enviado"] is False
    assert rotas.etapa1 == [] and _posts_escrita(fake) == []
    p = res["previa"]
    assert p["tipo"]["id"] == "2361" and p["tipo"]["carga_horaria"] == 5.0
    assert p["arquivo"] == "comprovante.txt" and p["tamanho_bytes"] == arquivo.stat().st_size
    assert p["observacao"] == "Cinema com debate" and p["registros_atuais"] == 3
    assert res["problemas"] == [] and p["teto_horas_tipo"] == 5.0
    (teto,) = res["avisos"]
    assert "Teto de horas deste tipo: 5 h" in teto and "coordenação pode reduzir" in teto
    assert "confirmar=true" in res["aviso"] and "coordenação" in res["aviso"]
    assert res["token_confirmacao"] and "comprovantes_verificados" not in p


async def test_previa_avisa_possivel_duplicado(ambiente, arquivo):
    ambiente()
    res = await A.registrar_aacc("maratona", str(arquivo), "Maratona regional")
    assert "duplicado" in res["avisos"][0]


async def test_envio_confirmado(ambiente, arquivo):
    rotas, _fake = ambiente()
    app._cache["aacc:lista"] = (0.0, "velho")
    res = await confirmar(A.registrar_aacc, "eventos culturais", str(arquivo), "Cinema com debate")
    assert res["enviado"] is True and res["verificado_na_lista"] is True
    assert res["registro"]["observacao"] == "Cinema com debate"
    assert res["registro"]["status"] == "SUBMETIDO PARA ANÁLISE"
    assert "Operação realizada com sucesso!" in res["mensagens"]
    # etapa 1: multipart com arquivo, tipo, observação, ViewState e o botão "Próximo Passo"
    assert len(rotas.etapa1) == 1
    req = rotas.etapa1[0]
    assert req.headers["content-type"].startswith("multipart/form-data")
    corpo = req.content
    assert b'name="form:arquivo"; filename="comprovante.txt"' in corpo
    assert "certificado de participação".encode() in corpo
    assert b'name="form:tipoAtividadeAutonoma"\r\n\r\n2361' in corpo
    assert b"Cinema com debate" in corpo
    assert b'name="javax.faces.ViewState"\r\n\r\nj_id5' in corpo
    assert 'name="form:submeter"\r\n\r\nPróximo Passo >>'.encode("iso-8859-1") in corpo
    assert b"form:btnCancelar" not in corpo
    # etapa 2: só o botão Confirmar (nunca Voltar/Cancelar)
    assert len(rotas.confirmacoes) == 1
    dados = dict(
        parse_qsl(
            rotas.confirmacoes[0].content.decode("ascii"),
            keep_blank_values=True,
            encoding="iso-8859-1",
        )
    )
    assert dados["form:confirmar"] == "Confirmar" and dados["javax.faces.ViewState"] == "j_id6"
    assert "form:voltar" not in dados and "form:btnCancelar" not in dados
    assert "aacc:lista" not in app._cache


async def test_envio_confirmacao_multipart(ambiente, arquivo):
    rotas, _ = ambiente(etapa2=_confirmacao(enctype="multipart/form-data"))
    res = await confirmar(A.registrar_aacc, "2361", str(arquivo), "Cinema com debate")
    assert res["enviado"] is True and res["verificado_na_lista"] is True
    req = rotas.confirmacoes[0]
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b'name="form:confirmar"\r\n\r\nConfirmar' in req.content
    assert b"form:voltar" not in req.content


async def test_envio_sem_etapa_de_confirmacao(ambiente, arquivo):
    """Se o SIGAA cadastrar direto na 1ª etapa, não há segundo POST."""
    rotas, _ = ambiente(etapa2=LISTA_DEPOIS)
    res = await confirmar(A.registrar_aacc, "2361", str(arquivo), "Cinema com debate")
    assert res["enviado"] is True and res["verificado_na_lista"] is True
    assert rotas.confirmacoes == []


async def test_erro_de_validacao(ambiente, arquivo):
    rotas, _ = ambiente(etapa2=RECUSADO)
    res = await confirmar(A.registrar_aacc, "maratona", str(arquivo), "Maratona estadual")
    assert res["enviado"] is False and "Campo obrigatório" in res["erro"]
    assert len(rotas.etapa1) == 1 and rotas.confirmacoes == []


@pytest.mark.parametrize("etapa2", [CONFIRMACAO_SENHA, OUTRO_PASSO, DETALHE])
async def test_etapa2_inesperada_nao_prossegue(ambiente, arquivo, etapa2):
    rotas, _ = ambiente(etapa2=etapa2)
    res = await confirmar(A.registrar_aacc, "maratona", str(arquivo), "Maratona estadual")
    assert res["enviado"] is False and "NÃO foi confirmado" in res["erro"]
    assert "botoes_sigaa" in res and rotas.confirmacoes == []
    assert "000000000" not in str(res)


async def test_observacao_longa(ambiente, arquivo):
    rotas, fake = ambiente()
    longa = "x" * 81
    previa = await A.registrar_aacc("maratona", str(arquivo), longa)
    assert "81 caracteres" in previa["problemas"][0]
    res = await A.registrar_aacc("maratona", str(arquivo), longa, confirmar=True)
    assert res["enviado"] is False and "no máximo 80" in res["erro"]
    assert rotas.etapa1 == [] and _posts_escrita(fake) == []


async def test_observacao_vazia(ambiente, arquivo):
    rotas, _ = ambiente()
    res = await A.registrar_aacc("maratona", str(arquivo), "  ", confirmar=True)
    assert "obrigatória" in res["erro"] and rotas.etapa1 == []


async def test_arquivo_inexistente(ambiente, tmp_path):
    _rotas, fake = ambiente()
    res = await A.registrar_aacc("maratona", str(tmp_path / "nao.pdf"), "obs", confirmar=True)
    assert "Arquivo não encontrado" in res["erro"]
    assert fake.posts == []  # nem acessou o SIGAA


async def test_tipo_ambiguo(ambiente, arquivo):
    rotas, fake = ambiente()
    res = await A.registrar_aacc("ouvinte", str(arquivo), "obs", confirmar=True)
    assert "ambíguo" in res["erro"] and "2345" in res["erro"] and "2350" in res["erro"]
    assert rotas.etapa1 == [] and _posts_escrita(fake) == []


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    for nome in ("listar_aacc", "detalhar_aacc", "tipos_aacc"):
        assert tools[nome].annotations.read_only_hint is True
    assert tools["baixar_comprovante_aacc"].annotations.idempotent_hint is True
    reg = tools["registrar_aacc"]
    assert reg.annotations.read_only_hint is False and reg.annotations.idempotent_hint is False
    assert "confirmar" in reg.input_schema["properties"]
    assert "token_confirmacao" in reg.input_schema["properties"]
    assert "confirmar=true" in reg.description


async def test_previa_compara_comprovantes_do_mesmo_tipo(ambiente, tmp_path):
    rotas, fake = ambiente()
    igual = tmp_path / "certificado.pdf"
    igual.write_bytes(b"%PDF-1.4 certificado")  # o mesmo arquivo do registro 2 (maratona)
    res = await A.registrar_aacc(
        "maratona", str(igual), "Maratona estadual", verificar_comprovantes_duplicados=True
    )
    assert res["previa"]["comprovantes_verificados"] is True
    assert any("MESMO arquivo" in a and "2" in a for a in res["avisos"])
    assert rotas.etapa1 == [] and _posts_escrita(fake) == []
    diferente = tmp_path / "outro.pdf"
    diferente.write_bytes(b"%PDF-1.4 outro")
    res = await A.registrar_aacc(
        "maratona", str(diferente), "Maratona estadual", verificar_comprovantes_duplicados=True
    )
    assert not any("MESMO arquivo" in a for a in res["avisos"])


async def test_confirmar_sem_token_nao_envia(ambiente, arquivo):
    rotas, fake = ambiente()
    res = await A.registrar_aacc("2361", str(arquivo), "Cinema com debate", confirmar=True)
    assert res["enviado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.etapa1 == [] and _posts_escrita(fake) == []


async def test_timeout_na_etapa1_e_resultado_incerto(ambiente, arquivo):
    _rotas, fake = ambiente()

    def lento(req, dados):
        if req.url.path.endswith("/form.jsf"):
            raise httpx.ReadTimeout("lento", request=req)

    fake.rotas.insert(0, lento)
    res = await confirmar(A.registrar_aacc, "2361", str(arquivo), "Cinema com debate")
    assert res["enviado"] is None and res["resultado_incerto"] is True
    assert "listar_aacc(atualizar=true)" in res["erro"] and "NÃO repita" in res["erro"]


async def test_upload_de_segredo_recusado(ambiente, tmp_path, monkeypatch):
    _rotas, fake = ambiente()
    monkeypatch.setenv("HOME", str(tmp_path))
    env = tmp_path / ".env"
    env.write_text("SIGAA_SENHA=x")
    res = await A.registrar_aacc("maratona", str(env), "obs")
    assert "Por segurança" in res["erro"] and fake.posts == []


def test_tipo_cortado_em_e_barra():
    """Rótulo cortado pelo SIGAA no meio de "E/OU" continua com categoria e descrição, e o
    registro da lista (cortado em outro ponto) é reconhecido como do mesmo tipo."""
    desc = "PARTICIPAÇÃO EM EVENTOS ACADÊMICOS DE COMPUTAÇÃO, " * 3
    rotulo = f"{GRUPO}/ACADÊMICA - {desc}E/"
    g, cat, d, ch = A.dividir_tipo(rotulo)
    assert (g, cat, ch) == (GRUPO, "ACADÊMICA", None) and d == f"{desc.strip()} E/"
    tipo = A.TipoAcc("1", g, cat, d, ch, rotulo)
    _, cat2, d2, _ = A.dividir_tipo(f"ACADÊMICA - {desc}E/OU PALESTRAS")
    reg = A.RegistroAcc(1, None, None, None, cat2, d2, "obs", 10.0, "SUBMETIDO")
    assert A._mesmo_tipo(reg, tipo)
    reg_corte = A.RegistroAcc(1, None, None, None, "ACADÊMICA", desc[:60].strip(), "o", 1.0, "S")
    assert A._mesmo_tipo(reg_corte, tipo)
    # "E/OU X -" na descrição não vira grupo
    g, cat, d, _ = A.dividir_tipo("ACADÊMICA - OFICINAS E/OU CURSOS - NÍVEL BÁSICO")
    assert (g, cat, d) == (None, "ACADÊMICA", "OFICINAS E/OU CURSOS - NÍVEL BÁSICO")
    # prefixo curto não confunde tipos diferentes; categoria diferente também não
    curto = A.RegistroAcc(1, None, None, None, "ACADÊMICA", "PARTICIPAÇÃO", "o", 1.0, "S")
    assert not A._mesmo_tipo(curto, tipo)
    outra = A.RegistroAcc(1, None, None, None, "CULTURAL", d2, "o", 1.0, "S")
    assert not A._mesmo_tipo(outra, tipo)


def test_dividir_tipo_com_barra_na_descricao():
    """Regressão (SIGAA real): "E/OU" na descrição não é separador de grupo/categoria."""
    g, cat, desc, ch = A.dividir_tipo(
        "ACADÊMICA - PARTICIPAÇÃO EM OFICINAS E/OU PALESTRAS DO CURSO"
    )
    assert (g, cat, ch) == (None, "ACADÊMICA", None)
    assert desc == "PARTICIPAÇÃO EM OFICINAS E/OU PALESTRAS DO CURSO"
    g, cat, desc, ch = A.dividir_tipo("GRUPO X - AACC/CULTURAL -EVENTOS E/OU SHOWS (5h)")
    assert (g, cat, desc, ch) == ("GRUPO X - AACC", "CULTURAL", "EVENTOS E/OU SHOWS", 5.0)
