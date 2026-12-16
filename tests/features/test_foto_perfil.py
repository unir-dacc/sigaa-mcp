"""Foto do perfil: parsers (HTML sintético com a estrutura real) e fluxo contra o FakeSigaa."""

import struct
import zlib
from email.parser import BytesParser
from email.policy import HTTP

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.features import foto_perfil as F

from ..escrita import confirmar
from ..fake_sigaa import FakeSigaa, make_client

PERFIL_PATH = "/sigaa/portais/discente/perfil.jsf"


def png(largura: int, altura: int) -> bytes:
    """PNG mínimo e válido (escala de cinza, 8 bits)."""

    def bloco(tipo: bytes, dados: bytes) -> bytes:
        crc = zlib.crc32(tipo + dados) & 0xFFFFFFFF
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, 0, 0, 0, 0)
    linhas = b"".join(b"\x00" + b"\x80" * largura for _ in range(altura))
    return (
        b"\x89PNG\r\n\x1a\n"
        + bloco(b"IHDR", ihdr)
        + bloco(b"IDAT", zlib.compress(linhas))
        + bloco(b"IEND", b"")
    )


def jpeg(largura: int, altura: int) -> bytes:
    """Cabeçalho JPEG (SOI + APP0 + SOF0 + EOI): suficiente para ler formato e dimensões."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, altura, largura, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


#: Linha extra de "Confirme Seus Dados" por variante (``inputHiddenOpcaoExibir``).
LINHA_CONFIRMACAO = {
    1: '<tr><th class="obrigatorio" id="Data">Data de Nascimento:</th><td><input id="Data" '
    'name="Data" type="text" maxlength="10" title="Data de Nascimento" /></td></tr>',
    2: "",
    3: '<tr><th class="obrigatorio">CPF:</th><td><input id="cpf" type="text" name="cpf" '
    'maxlength="14" onblur="formataCPF(this, event, null)" /></td></tr>',
    4: '<tr><th class="obrigatorio">Nome da Mãe:</th><td><input id="mae" type="text" '
    'name="mae" /></td></tr>',
}
CPF_FICTICIO = "529.982.247-25"  # dígitos verificadores válidos; exemplo de documentação


def perfil(
    foto: str = "/sigaa/img/no_picture.png",
    accept: str | None = None,
    dica: str = "(Atenção: Imagens menores que 70x70 poderão ficar desfocadas)",
    opcao: int | None = 1,
) -> str:
    """Página "Editar Perfil" sintética (mesma estrutura da real, dados fictícios).
    ``opcao``: variante de "Confirme Seus Dados" (``None`` = sem a caixa)."""
    acc = f' accept="{accept}"' if accept else ""
    conf = (
        f"""
        <tr><td colspan="2"><div class="confirmaSenha">
        <table class="subFormulario confirmacao"><caption>Confirme Seus Dados</caption><tbody>
          <input id="inputHiddenOpcaoExibir" type="hidden" name="inputHiddenOpcaoExibir" value="{opcao}" />
          <input type="hidden" id="apenasSenha" name="apenasSenha" value="" />
          {LINHA_CONFIRMACAO[opcao]}
          <tr><th class="obrigatorio">Senha: &nbsp;</th>
            <td><input id="senha" type="password" name="senha" value="" /></td></tr>
        </tbody></table></div></td></tr>
        """
        if opcao is not None
        else ""
    )
    return f"""
<html><body>
<a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-mensagens"><div class="alert alert-warning">O sistema será reiniciado às 22:00.</div></div>
<h2> Editar Perfil </h2>
<div class="descricaoOperacao">
  <p>Caro discente,</p><br/>
  <p>A foto adicionada ao seu perfil será utilizada no Portal da Turma como parte
     de sua identificação para os outros alunos e professores.</p>
  <p>Sugerimos discrição ao selecioná-la.</p>
</div>
<form id="j_id_jsp_5_1" name="j_id_jsp_5_1" method="post" action="/sigaa/portais/discente/perfil.jsf" enctype="multipart/form-data">
<input type="hidden" name="j_id_jsp_5_1" value="j_id_jsp_5_1" />
<table class="formulario"><caption> Dados do perfil </caption>
  <tr><td rowspan="2"><input id="idFoto" type="hidden" name="idFoto" />
    <img id="fotoPerfil" class="fotoPerfil" src="{foto}" width="100" height="125" /></td></tr>
  <tr><td><b>Alterar foto:</b><br/>
    <input type="radio" name="tipoenviofoto" id="tipoenviofotoarquivo" checked="checked" onclick="exibirFlash();" />
    <label for="tipoenviofotoarquivo">Enviando um arquivo do seu computador:</label>
    <div id="fotoArquivo"><input type="file" id="alterarFoto" name="alterarFoto" size="50"{acc} /><br/>{dica}</div>
    <input type="radio" name="tipoenviofoto" id="tipoenviofotowebcam" onclick="exibirFlash();" />
  </td></tr>
  <tr><td colspan="2"><b>Descrição Pessoal:</b>
    <textarea id="descricaoPessoal" name="descricaoPessoal">
Estudante fictício de teste.</textarea></td></tr>
  <tr><td colspan="2"><textarea name="areasInteresse" id="areasInteresse">Redes
Compiladores
</textarea></td></tr>
  <tr><td colspan="2"><input id="curriculoLattes" name="curriculoLattes" type="text" value="http://lattes.exemplo/0" maxlength="300" /></td></tr>
  <tr><td colspan="2"><textarea name="j_id_jsp_5_11">Assinatura fictícia</textarea></td></tr>
  {conf}
  <tfoot><tr><td colspan="2">
    <input type="submit" name="j_id_jsp_5_17" value="Gravar perfil" class="btn-primary" />
    <input type="submit" name="j_id_jsp_5_18" value="Cancelar" onclick="return confirm('Deseja cancelar?');" />
  </td></tr></tfoot>
</table>
<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" value="j_id2" />
</form></body></html>
"""


SUCESSO = """<html><body><a href="/sigaa/logar.do?dispatch=logOff">Sair</a>
<div id="painel-erros"><ul class="info"><li>Perfil atualizado com sucesso!</li></ul></div>
</body></html>"""

RECUSADO = perfil().replace(
    "<h2>",
    '<div id="painel-erros"><ul class="erros"><li>Data de Nascimento e/ou senha não conferem.'
    "</li></ul></div><h2>",
)


def campos_multipart(req: httpx.Request) -> dict[str, tuple[str | None, bytes]]:
    """{nome: (filename, conteúdo)} de um POST multipart."""
    cab = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
    msg = BytesParser(policy=HTTP).parsebytes(cab + req.content)
    return {
        p.get_param("name", header="content-disposition"): (
            p.get_filename(),
            p.get_payload(decode=True),
        )
        for p in msg.iter_parts()
    }


# ----------------------------------------------------------------------------- unitários


def test_parse_formulario_foto():
    f = F.parse_formulario_foto(perfil())
    assert f.form_id == "j_id_jsp_5_1" and f.action == PERFIL_PATH
    assert f.campo_arquivo == "alterarFoto"
    assert [(c.nome, c.tipo) for c in f.confirmacao] == [
        ("Data", "data_nascimento"),
        ("senha", "senha"),
    ]
    assert (f.campo("data_nascimento"), f.campo("senha"), f.campo("cpf")) == ("Data", "senha", None)
    assert f.botao_gravar == ("j_id_jsp_5_17", "Gravar perfil")
    assert f.radio_arquivo == ("tipoenviofoto", "on")
    assert f.tem_foto is False
    assert f.formatos_declarados is None and f.tamanho_maximo is None
    assert f.dimensao_minima_recomendada == (70, 70)
    assert f.dimensao_exibicao == (100, 125)
    assert f.confirmacao_exigida == ["Data de Nascimento", "Senha"]
    assert "outros alunos e professores" in f.visibilidade
    assert "Caro discente" not in f.visibilidade


def test_parse_formulario_com_foto_accept_e_limite():
    html = perfil(
        foto="/sigaa/verFoto?idFoto=1&key=abc",
        accept="image/png,.jpg",
        dica="Tamanho máximo de 2 MB.",
        opcao=None,
    )
    f = F.parse_formulario_foto(html)
    assert f.tem_foto is True
    assert f.formatos_declarados == ["png", "jpg"]
    assert f.tamanho_maximo == 2 * 1024 * 1024
    assert f.dimensao_minima_recomendada is None
    assert f.confirmacao == [] and f.confirmacao_exigida == []


def test_variantes_de_confirmacao():
    tipos = {
        op: [
            (c.rotulo, c.nome, c.tipo)
            for c in F.parse_formulario_foto(perfil(opcao=op)).confirmacao
        ]
        for op in (2, 3, 4)
    }
    assert tipos[2] == [("Senha", "senha", "senha")]
    assert tipos[3] == [("CPF", "cpf", "cpf"), ("Senha", "senha", "senha")]
    assert tipos[4][0] == ("Nome da Mãe", "mae", "outro")


def test_normalizar_cpf():
    assert F.normalizar_cpf("52998224725") == CPF_FICTICIO
    assert F.normalizar_cpf(CPF_FICTICIO) == CPF_FICTICIO
    assert F.normalizar_cpf("529.982.247-24") is None  # dígito verificador errado
    assert F.normalizar_cpf("111.111.111-11") is None
    assert F.normalizar_cpf("123") is None and F.normalizar_cpf(None) is None


def test_valores_confirmacao():
    f1 = F.parse_formulario_foto(perfil(opcao=1))
    vals, probs = F.valores_confirmacao(f1, {"data_nascimento": "2001-02-01"}, "segredo")
    assert vals == {"Data": "01/02/2001", "senha": "segredo"} and probs == []
    vals, probs = F.valores_confirmacao(f1, {}, "segredo")
    assert "Data de Nascimento" in probs[0] and "data_nascimento" in probs[0]
    _, probs = F.valores_confirmacao(f1, {"data_nascimento": "99/99/2001"}, "segredo")
    assert "inválido" in probs[0]
    _, probs = F.valores_confirmacao(f1, {"data_nascimento": "1/1/2000"}, "")
    assert "SIGAA_SENHA" in probs[0]

    f2 = F.parse_formulario_foto(perfil(opcao=2))
    assert F.valores_confirmacao(f2, {}, "segredo") == ({"senha": "segredo"}, [])
    f3 = F.parse_formulario_foto(perfil(opcao=3))
    vals, probs = F.valores_confirmacao(f3, {"cpf": "52998224725"}, "s")
    assert vals == {"cpf": CPF_FICTICIO, "senha": "s"} and probs == []
    _, probs = F.valores_confirmacao(f3, {"cpf": "123"}, "s")
    assert "cpf inválido" in probs[0]
    f4 = F.parse_formulario_foto(perfil(opcao=4))
    _, probs = F.valores_confirmacao(f4, {"cpf": CPF_FICTICIO}, "s")
    assert "não sabe preencher" in probs[0]

    assert F.satisfaz(f2, {}) and not F.satisfaz(f1, {}) and not F.satisfaz(f4, {"cpf": "x"})
    assert F.satisfaz(f1, {"data_nascimento": "1/1/2000"}) and F.satisfaz(f3, {"cpf": "1"})


def test_parse_formulario_ausente():
    with pytest.raises(F.SigaaError, match="Acesso negado"):
        F.parse_formulario_foto(
            "<html><body><ul class='erros'><li>Acesso negado</li></ul></body></html>"
        )
    with pytest.raises(F.SigaaError, match="layout"):
        F.parse_formulario_foto("<html><body><form></form></body></html>")


def test_info_imagem():
    assert F.info_imagem(png(80, 100)) == {"formato": "PNG", "largura": 80, "altura": 100}
    assert F.info_imagem(jpeg(300, 400)) == {"formato": "JPEG", "largura": 300, "altura": 400}
    assert F.info_imagem(b"GIF89a....")["formato"] is None
    assert F.info_imagem(b"") == {"formato": None, "largura": None, "altura": None}
    # JPEG truncado: formato conhecido, dimensões não
    assert F.info_imagem(b"\xff\xd8\xff\xe0\x00")["largura"] is None


def test_normalizar_data():
    assert F.normalizar_data("1/2/2001") == "01/02/2001"
    assert F.normalizar_data("2001-02-01") == "01/02/2001"
    assert F.normalizar_data("31/02/2001") is None
    assert F.normalizar_data("ontem") is None
    assert F.normalizar_data(None) is None


def test_problemas_foto():
    f = F.parse_formulario_foto(perfil())
    ok = png(100, 125)
    assert F.problemas_foto(f, "eu.png", ok, F.info_imagem(ok)) == ([], [])
    probs, _ = F.problemas_foto(f, "eu.gif", ok, F.info_imagem(ok))
    assert "Extensão '.gif' não aceita" in probs[0]
    probs, _ = F.problemas_foto(f, "eu.jpg", ok, F.info_imagem(ok))
    assert "conteúdo é PNG" in probs[0]
    probs, _ = F.problemas_foto(f, "eu.png", b"texto", F.info_imagem(b"texto"))
    assert "não é uma imagem" in probs[0]
    probs, _ = F.problemas_foto(f, "eu.png", b"", F.info_imagem(b""))
    assert probs == ["O arquivo está vazio."]
    pequena = png(40, 40)
    probs, avisos = F.problemas_foto(f, "p.png", pequena, F.info_imagem(pequena))
    assert probs == [] and "desfocadas" in avisos[0] and len(avisos) == 1
    larga = png(300, 100)
    _, avisos = F.problemas_foto(f, "l.png", larga, F.info_imagem(larga))
    assert "distorcidas" in avisos[0]


def test_problemas_limite_de_tamanho():
    f = F.parse_formulario_foto(perfil(dica="Tamanho máximo de 1 KB."))
    grande = png(100, 125) + b"\x00" * 2048
    probs, _ = F.problemas_foto(f, "g.png", grande, F.info_imagem(grande))
    assert "excede o limite do SIGAA (1.0 KB)" in probs[0]


def test_campos_envio_reenvia_perfil_sem_alterar():
    html = perfil()
    f = F.parse_formulario_foto(html)
    form = F.jsf.find_form(F.soup_of(html), f.form_id)
    d = F.campos_envio(form, f, {"Data": "01/02/2001", "senha": "segredo"})
    assert d["descricaoPessoal"] == "Estudante fictício de teste."  # sem a 1ª quebra de linha
    assert d["areasInteresse"] == "Redes\nCompiladores\n"
    assert d["curriculoLattes"] == "http://lattes.exemplo/0"
    assert d["j_id_jsp_5_11"] == "Assinatura fictícia"
    assert d["tipoenviofoto"] == "on"
    assert (d["Data"], d["senha"]) == ("01/02/2001", "segredo")
    assert d["j_id_jsp_5_17"] == "Gravar perfil" and "j_id_jsp_5_18" not in d
    assert d["javax.faces.ViewState"] == "j_id2"
    assert "alterarFoto" not in d


# ----------------------------------------------------------------------------- integração


class Rotas:
    """GET devolve as páginas em sequência (repete a última), como as variantes de
    "Confirme Seus Dados" que o SIGAA alterna a cada carga."""

    def __init__(self, pagina: str | list[str] | None = None, resultado: str = SUCESSO):
        paginas = pagina or perfil()
        self.paginas = [paginas] if isinstance(paginas, str) else list(paginas)
        self.resultado = resultado
        self.envios: list[httpx.Request] = []
        self.cargas = 0

    def __call__(self, req: httpx.Request, dados: dict):
        if req.url.path != PERFIL_PATH:
            return None
        if req.method == "GET":
            pagina = self.paginas[min(self.cargas, len(self.paginas) - 1)]
            self.cargas += 1
            return httpx.Response(200, html=pagina)
        self.envios.append(req)
        return httpx.Response(200, html=self.resultado)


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


@pytest.fixture
def imagem(tmp_path):
    p = tmp_path / "minha foto.png"
    p.write_bytes(png(120, 150))
    return p


async def test_foto_perfil(ambiente):
    rotas, fake = ambiente()
    res = await F.foto_perfil()
    assert res["tem_foto"] is False
    assert res["formatos_aceitos"] == ["jpeg", "jpg", "png"]
    assert res["tamanho_maximo"] is None and res["tamanho_maximo_local"] == "5.0 MB"
    assert res["dimensao_minima_recomendada"] == "70x70"
    assert res["confirmacao_exigida"] == ["Data de Nascimento", "Senha"]
    assert "professores" in res["visibilidade"]
    assert res["mensagens"] == []  # aviso global ignorado
    assert PERFIL_PATH in fake.gets and rotas.envios == []


async def test_previa_sem_confirmar_nao_envia(ambiente, imagem):
    rotas, fake = ambiente()
    res = await F.alterar_foto(str(imagem), data_nascimento="01/02/2001")
    assert res["alterado"] is False and res["problemas"] == []
    assert rotas.envios == [] and [p for p, _ in fake.posts if p == PERFIL_PATH] == []
    p = res["previa"]
    assert p["arquivo"] == "minha foto.png" and p["tamanho_bytes"] == imagem.stat().st_size
    assert (p["formato"], p["dimensoes"]) == ("PNG", "120x150")
    assert p["substitui_foto_atual"] is False
    assert p["confirmacao_pedida_pelo_sigaa"] == ["Data de Nascimento", "Senha"]
    assert p["dados_informados"] == ["data_nascimento"]
    assert "01/02/2001" not in str(res) and "certa" not in str(res)  # nada sensível ecoado
    assert "professores" in p["visibilidade"]
    assert "confirmar=true" in res["aviso"] and "visível" in res["aviso"]
    assert res["token_confirmacao"]


async def test_confirmar_sem_token_nao_envia(ambiente, imagem):
    rotas, _ = ambiente()
    res = await F.alterar_foto(str(imagem), "01/02/2001", confirmar=True)
    assert res["alterado"] is False and "token_confirmacao" in res["erro"]
    assert res["token_confirmacao"] and rotas.envios == []


async def test_token_amarrado_ao_conteudo_do_arquivo(ambiente, imagem):
    rotas, _ = ambiente()
    previa = await F.alterar_foto(str(imagem), "01/02/2001")
    imagem.write_bytes(png(130, 160))  # o arquivo mudou depois da prévia
    res = await F.alterar_foto(
        str(imagem), "01/02/2001", confirmar=True, token_confirmacao=previa["token_confirmacao"]
    )
    assert res["alterado"] is False and "parâmetros mudaram" in res["erro"]
    assert rotas.envios == []


async def test_arquivo_oculto_ou_de_credencial_recusado(ambiente, tmp_path):
    _, fake = ambiente()
    for nome in (".foto.png", "id_rsa.png"):
        p = tmp_path / nome
        p.write_bytes(png(100, 125))
        res = await F.alterar_foto(str(p), "01/02/2001")
        assert "Por segurança" in res["erro"]
    assert fake.posts == [] and fake.gets == []


async def test_previa_substitui_foto(ambiente, imagem):
    ambiente(pagina=perfil(foto="/sigaa/verFoto?idFoto=9&key=x"))
    res = await F.alterar_foto(str(imagem), "01/02/2001")
    assert res["previa"]["substitui_foto_atual"] is True
    assert "substituída" in res["aviso"]


async def test_alteracao_confirmada_multipart(ambiente, imagem):
    rotas, _ = ambiente()
    app._cache["foto_perfil:"] = (0.0, "velho")
    res = await confirmar(F.alterar_foto, str(imagem), "2001-02-01")
    assert res["alterado"] is True and res["confirmado_pelo_sigaa"] is True
    assert res["mensagens"] == ["Perfil atualizado com sucesso!"]
    assert len(rotas.envios) == 1
    req = rotas.envios[0]
    assert req.headers["content-type"].startswith("multipart/form-data")
    c = campos_multipart(req)
    assert c["alterarFoto"] == ("minha foto.png", imagem.read_bytes())
    assert c["Data"][1] == b"01/02/2001" and c["senha"][1] == b"certa"
    assert c["j_id_jsp_5_17"][1] == b"Gravar perfil" and "j_id_jsp_5_18" not in c
    assert c["javax.faces.ViewState"][1] == b"j_id2"
    assert c["tipoenviofoto"][1] == b"on"
    # perfil reenviado sem alteração, no charset do SIGAA
    assert c["descricaoPessoal"][1] == "Estudante fictício de teste.".encode("iso-8859-1")
    assert c["curriculoLattes"][1] == b"http://lattes.exemplo/0"
    assert "foto_perfil:" not in app._cache


async def test_alteracao_recusada(ambiente, imagem):
    rotas, _ = ambiente(resultado=RECUSADO)
    res = await confirmar(F.alterar_foto, str(imagem), "01/02/2001")
    assert res["alterado"] is False and "não conferem" in res["erro"]
    assert len(rotas.envios) == 1


async def test_recusa_local_sem_enviar(ambiente, tmp_path):
    rotas, _ = ambiente()
    gif = tmp_path / "foto.gif"
    gif.write_bytes(b"GIF89a" + b"\x00" * 20)
    res = await F.alterar_foto(str(gif), "01/02/2001", confirmar=True)
    assert res["alterado"] is False and "Extensão '.gif'" in res["erro"]
    ok = tmp_path / "ok.png"
    ok.write_bytes(png(100, 125))
    res = await F.alterar_foto(str(ok), confirmar=True)  # sem data de nascimento
    assert res["alterado"] is False and "Data de Nascimento" in res["erro"]
    assert rotas.envios == []


async def test_recarrega_ate_variante_preenchivel(ambiente, imagem):
    # prévia e confirmação: a 1ª carga pede data de nascimento (não informada) e a 2ª
    # pede só a senha; a variante não entra no token (ela muda a cada carga)
    paginas = [perfil(opcao=1), perfil(opcao=2)] * 2
    rotas, _ = ambiente(pagina=paginas)
    res = await confirmar(F.alterar_foto, str(imagem))
    assert res["alterado"] is True and rotas.cargas == 4
    c = campos_multipart(rotas.envios[0])
    assert c["senha"][1] == b"certa" and "Data" not in c and "cpf" not in c
    assert c["inputHiddenOpcaoExibir"][1] == b"2"


async def test_variante_cpf(ambiente, imagem):
    rotas, _ = ambiente(pagina=perfil(opcao=3))
    previa = await F.alterar_foto(str(imagem), cpf="52998224725")
    assert previa["problemas"] == [] and CPF_FICTICIO not in str(previa)
    assert "52998224725" not in str(previa)
    res = await confirmar(F.alterar_foto, str(imagem), cpf="52998224725")
    assert res["alterado"] is True
    c = campos_multipart(rotas.envios[0])
    assert c["cpf"][1] == CPF_FICTICIO.encode() and c["senha"][1] == b"certa"


async def test_desiste_apos_tentativas(ambiente, imagem):
    # o SIGAA só pede CPF e o usuário só informou a data: 3 cargas e recusa sem enviar
    rotas, _ = ambiente(pagina=perfil(opcao=3))
    res = await F.alterar_foto(str(imagem), data_nascimento="01/02/2001", confirmar=True)
    assert res["alterado"] is False and "'CPF'" in res["erro"] and "cpf" in res["erro"]
    assert rotas.cargas == F.TENTATIVAS and rotas.envios == []


async def test_arquivo_inexistente(ambiente, tmp_path):
    _, fake = ambiente()
    res = await F.alterar_foto(str(tmp_path / "nao.png"), "01/02/2001", confirmar=True)
    assert "Arquivo não encontrado" in res["erro"]
    assert fake.posts == [] and fake.gets == []  # nem acessou o SIGAA


async def test_ferramentas_registradas():
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["foto_perfil"].annotations.read_only_hint is True
    alt = tools["alterar_foto"]
    assert alt.annotations.read_only_hint is False
    assert "confirmar" in alt.input_schema["properties"]
    assert "token_confirmacao" in alt.input_schema["properties"]
    assert "confirmar=true" in alt.description
