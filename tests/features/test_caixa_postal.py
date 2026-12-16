"""Caixa Postal: parsers (HTML sintético) e navegação (FakeSigaa)."""

import httpx
import pytest

from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import caixa_postal as cp

from ..fake_sigaa import FakeSigaa, make_client

# --------------------------------------------------------------------------- HTML sintético
# Mesma estrutura de /cxpostal/caixa_postal.jsf e /cxpostal/ver_mensagem.jsf (SIGAA v4.19);
# conteúdo fictício. Ids j_id_jsp_* são inventados.

AVISO = """
<div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às 22:00 para fins
de atualização de funcionalidades.</li></ul></div>
"""


def _cabecalho_pagina(conteudo: str, action: str) -> str:
    return (
        '<html><body><div id="container"><div id="cabecalho">'
        '<a href="/cxpostal/sairCaixaPostal.jsf"> SAIR </a></div>'
        f'<div id="conteudo">{AVISO}</div>'
        f'<form id="form" name="form" method="post" action="{action}" '
        'enctype="application/x-www-form-urlencoded">'
        '<input type="hidden" name="form" value="form" />'
        f"{conteudo}"
        '<input type="hidden" name="javax.faces.ViewState" id="javax.faces.ViewState" '
        'value="j_id9" /></form></div></body></html>'
    )


def _link(i: int, nome: str, id_msg: str, conteudo: str, estilo: str = "") -> str:
    chave = f"form:itens:{i}:{nome}"
    return (
        f'<a href="#" id="{chave}" style="{estilo}" onclick="if(typeof jsfcljs == \'function\')'
        f"{{jsfcljs(document.getElementById('form'),{{'{chave}':'{chave}',"
        f"'idMensagem':'{id_msg}'}},'');}}return false\">{conteudo}</a>"
    )


def _linha(i: int, msg: dict, pessoa_col: str) -> str:
    lida = msg["lida"]
    peso = "normal" if lida else "bold"
    img = (
        f'<img id="form:itens:{i}:envelopeAberto" src="/cxpostal/img/email_open.gif" '
        'alt="Lida" title="Mensagem lida" />'
        if lida
        else f'<img id="form:itens:{i}:envelopeFechado" src="/cxpostal/img/email2.png" '
        'alt="Não Lida" title="Mensagem não lida" />'
    )
    nome_assunto = "tituloResumido" if lida else "msgResumido"
    anexo = '<img src="/shared/img/anexo.png" title="Mensagem com arquivo anexado"/>'
    pessoa = (
        f'<span id="form:itens:{i}:panel{pessoa_col}"><span style="">{msg["login"]}</span> / '
        f'<span style="">{msg["unidade"]}</span></span>'
    )
    return f"""
<tr class="rich-table-row {"linhaPar" if i % 2 == 0 else "linhaImpar"}">
  <td class="rich-table-cell" id="form:itens:{i}:j_id_jsp_9_39"><div></div><center>
    <input id="form:itens:{i}:checkSelecionada" name="form:itens:{i}:checkSelecionada"
      type="checkbox"/></center></td>
  <td class="rich-table-cell" id="form:itens:{i}:j_id_jsp_9_42">
    {_link(i, "verMsg", msg["id"], img)}
    {_link(i, nome_assunto, msg["id"], msg["assunto"], f"font-weight: {peso}; color: black;")}
  </td>
  <td class="rich-table-cell" id="form:itens:{i}:coluna{pessoa_col}">
    {_link(i, "verMsg" + pessoa_col, msg["id"], pessoa)}</td>
  <td class="rich-table-cell" id="form:itens:{i}:j_id_jsp_9_70"><center>
    {_link(i, "msgLerMsg", msg["id"], anexo if msg.get("anexo") else "")}</center></td>
  <td class="rich-table-cell" id="form:itens:{i}:j_id_jsp_9_75"><center>
    {_link(i, "datacadastrostr", msg["id"], msg["data"])}</center></td>
</tr>"""


def caixa_html(
    msgs: list[dict], pasta: str = "entrada", paginas: int = 1, atual: int = 0, total=None
) -> str:
    caption = cp.PASTAS[pasta]
    col = "Remetente" if pasta == "entrada" else "Destinatario"
    th_col = "Remetente" if pasta == "entrada" else "Destinatário"
    linhas = "".join(_linha(i, m, col) for i, m in enumerate(msgs))
    opcoes = "".join(
        f'<option value="{p}"{" selected" if p == atual else ""}>Pag. {p + 1}</option>'
        for p in range(paginas)
    )
    conteudo = f"""
<h2 class="title">Caixa Postal</h2>
<div id="mailbox" class="mailbox">
 <div id="pastas" class="pastas"><ul>
  <li class="inbox"><a id="form:cxEntrada" href="#" title="Caixa de Entrada" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:cxEntrada':'form:cxEntrada'}},'');}}return false"><img src="/shared/img/caixa_postal/bt_inbox.png" /></a></li>
  <li class="sent"><a id="form:cxSaida" href="#" title="Caixa de Sa&iacute;da" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:cxSaida':'form:cxSaida'}},'');}}return false"><img src="/shared/img/caixa_postal/bt_sent.png" /></a></li>
  <li class="enviar"><a id="form:cmdMsg" href="#" title="Enviar Mensagem" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:cmdMsg':'form:cmdMsg'}},'');}}return false"><img src="/shared/img/caixa_postal/bt_enviar.png" /></a></li>
  <li class="marcarMsg"><select id="form:selectOpMarcarMsg" name="form:selectOpMarcarMsg" size="1">
    <option value="8" selected="selected">-- Marcar Mensagem --</option>
    <option value="9">Marcar como lida</option></select></li>
 </ul></div>
 <div id="mensagens" class="mensagens">
  <table width="100%" cellspacing="0"><caption>{caption}</caption><tr><td colspan="5">
   <span id="form:listaMensagens"><table class="rich-table " id="form:itens">
    <thead class="rich-table-thead"><tr class="rich-table-subheader ">
     <th class="rich-table-subheadercell"><div><a href="#" id="form:itens:cmdlnkTodos">Todos</a></div></th>
     <th class="rich-table-subheadercell"><div><div class="esquerda">Assunto</div></div></th>
     <th class="rich-table-subheadercell"><div><div class="esquerda">{th_col}</div></div></th>
     <th class="rich-table-subheadercell"><div>Anexo</div></th>
     <th class="rich-table-subheadercell"><div>Data</div></th>
    </tr></thead>
    <tbody id="form:itens:tb">{linhas}</tbody>
   </table></span></td></tr></table>
 </div>
 <div><center><br/><span id="form:panelPaginacao">
  <select id="form:SelectOneMenuPaginacao" name="form:SelectOneMenuPaginacao" size="1"
    onchange="submit()">{opcoes}</select><br/><br/>
  <em><span id="form:contador">{len(msgs) if total is None else total}</span>
   Registro(s) Encontrado(s)</em></span></center></div>
</div>"""
    return _cabecalho_pagina(conteudo, "/cxpostal/caixa_postal.jsf")


def mensagem_html(msg: dict) -> str:
    anexo = (
        '<tr><td align="right"><strong>Anexo:</strong></td><td align="left">'
        '<a href="/cxpostal/verArquivo?id=1">edital.pdf</a></td></tr>'
        if msg.get("anexo")
        else ""
    )
    conteudo = f"""
<h2 class="title">Caixa Postal</h2>
<div id="pastas" class="pastas"><ul>
 <li class="inbox"><a href="#" id="form:entrada" title="Caixa de Entrada" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:entrada':'form:entrada'}},'');}}return false"><img src="/shared/img/caixa_postal/bt_inbox.png"/></a></li>
</ul></div>
<div class="corpo"><table border="0" class="lerMsg"><caption>Mensagem</caption>
 <thead>
  <tr><td align="right" width="12%"><strong>Assunto:</strong></td>
      <td align="left">{msg["assunto_completo"]}</td></tr>
  <tr valign="top"><td align="right"><strong>Remetente:</strong></td>
      <td align="left">1234 - FULANO DE TAL</td></tr>
  <tr><td align="right"><strong>Unidade:</strong></td>
      <td align="left">PRÓ-REITORIA FICTÍCIA (99.99)</td></tr>
  <tr valign="top"><td align="right"><strong>Destinatário:</strong></td>
      <td align="left">56789 - ALUNO EXEMPLO</td></tr>
  <tr><td align="right"><strong>Data/Hora:</strong></td>
      <td align="left">{msg["data"]}</td></tr>
  {anexo}
  <tr><td colspan="2"><table class="opcoesMensagem"><tbody><tr><td><ul>
   <li class="responder"><a href="#" id="form:resp" title="Responder" onclick="if(typeof jsfcljs == 'function'){{jsfcljs(document.getElementById('form'),{{'form:resp':'form:resp'}},'');}}return false">Responder</a></li>
  </ul></td></tr></tbody></table></td></tr>
 </thead>
 <tbody>
  <tr><td colspan="2"><b>Mensagem automática do sistema. Por favor, não responda.</b></td></tr>
  <tr><td colspan="2" valign="top"><br/><div id="mensagem" style="width: 100%">
   <span style="white-space: pre-wrap;">{msg["texto"]}</span></div></td></tr>
 </tbody>
</table></div>"""
    return _cabecalho_pagina(conteudo, "/cxpostal/ver_mensagem.jsf")


ASSUNTO_LONGO = "Inscrições abertas para o programa de monitoria do semestre..."


def _msg(id_, assunto, lida=True, anexo=False, data="10/11/2026 19:40", **kw):
    return {
        "id": id_,
        "assunto": assunto,
        "assunto_completo": kw.get("assunto_completo", assunto),
        "lida": lida,
        "anexo": anexo,
        "data": data,
        "login": "00000000000",
        "unidade": kw.get("unidade", "SETOR (11.01)"),
        "texto": kw.get("texto", "Olá,\n\n\n\nTexto   da mensagem.\nAtenciosamente."),
    }


ENTRADA = [
    _msg(
        "301",
        ASSUNTO_LONGO,
        lida=False,
        anexo=True,
        data="01/12/2026 08:15",
        assunto_completo=ASSUNTO_LONGO[:-3] + " 2027.1",
    ),
    _msg("302", "Matrícula: prazo final", data="20/11/2026 10:00"),
    _msg("303", "Matrícula: confirmação", lida=False, data="05/11/2026 07:30"),
    _msg("304", "Boas-vindas", data="01/02/2026 09:00", unidade="PROGRAD (11.02)"),
]
SAIDA = [_msg("401", "Dúvida sobre o estágio", unidade="COORD (22.01)")]


class Rotas:
    """Rotas do FakeSigaa para a Caixa Postal (``por_pagina`` mensagens por página).

    Como no SIGAA real, a pasta e a página vistas por último ficam na sessão: o GET
    seguinte devolve a mesma pasta/página.
    """

    def __init__(self, entrada=ENTRADA, saida=SAIDA, por_pagina: int = 20):
        self.pastas = {"entrada": [dict(m) for m in entrada], "saida": [dict(m) for m in saida]}
        self.por_pagina = por_pagina
        self.pasta = "entrada"
        self.pagina = 0
        self.abertas: list[str] = []
        self.paginas_pedidas: list[str] = []
        self.gets = 0

    def _pagina(self, pagina: int) -> httpx.Response:
        self.pagina = pagina
        msgs = self.pastas[self.pasta]
        n = max(1, -(-len(msgs) // self.por_pagina))
        fatia = msgs[pagina * self.por_pagina : (pagina + 1) * self.por_pagina]
        html = caixa_html(fatia, self.pasta, paginas=n, atual=pagina, total=len(msgs))
        return httpx.Response(200, text=html)

    def __call__(self, req: httpx.Request, dados: dict):
        path = req.url.path
        if req.method == "GET" and path == "/sigaa/abrirCaixaPostal.jsf":
            self.gets += 1
            return self._pagina(self.pagina)
        if req.method != "POST" or path != "/cxpostal/caixa_postal.jsf":
            return None
        assert dados["javax.faces.ViewState"] == "j_id9"
        assert dados.get("form:selectOpMarcarMsg") == "8"  # nunca marca nada
        for pasta, chave in (("entrada", "form:cxEntrada"), ("saida", "form:cxSaida")):
            if chave in dados:
                self.pasta = pasta
                return self._pagina(0)
        if "idMensagem" in dados:
            id_ = dados["idMensagem"]
            self.abertas.append(id_)
            for m in self.pastas[self.pasta]:
                if m["id"] == id_:
                    m["lida"] = True
                    return httpx.Response(200, text=mensagem_html(m))
        if "form:SelectOneMenuPaginacao" in dados:
            self.paginas_pedidas.append(dados["form:SelectOneMenuPaginacao"])
            return self._pagina(int(dados["form:SelectOneMenuPaginacao"]))
        return None


# --------------------------------------------------------------------------- unitários


def test_parse_caixa_entrada():
    p = cp.parse_caixa(caixa_html(ENTRADA))
    assert p.pasta == "entrada"
    assert p.total == 4
    assert p.paginas == ["0"] and p.pagina_atual == "0"
    assert p.avisos == []  # aviso global de reinício descartado
    primeira = p.itens[0]
    assert primeira.id == "301"
    assert primeira.assunto == ASSUNTO_LONGO[:-3]
    assert primeira.assunto_completo is False
    assert primeira.lida is False
    assert primeira.anexo is True
    assert primeira.data == "2026-12-01T08:15"
    assert primeira.data_original == "01/12/2026 08:15"
    assert primeira.remetente == "SETOR (11.01)"  # login numérico omitido
    assert primeira.destinatario is None
    assert [(i.id, i.lida, i.anexo) for i in p.itens[1:]] == [
        ("302", True, False),
        ("303", False, False),
        ("304", True, False),
    ]
    assert p.itens[1].assunto_completo is True


def test_parse_caixa_saida():
    p = cp.parse_caixa(caixa_html(SAIDA, "saida"))
    assert p.pasta == "saida"
    assert p.itens[0].destinatario == "COORD (22.01)"
    assert p.itens[0].remetente is None


def test_parse_caixa_vazia():
    p = cp.parse_caixa(caixa_html([]))
    assert p.itens == [] and p.total == 0


def test_parse_caixa_layout_desconhecido():
    with pytest.raises(SigaaError, match="não reconhecida"):
        cp.parse_caixa("<html><body><form id='x'></form></body></html>")


def test_parse_mensagem():
    m = cp.parse_mensagem(mensagem_html(ENTRADA[0] | {"anexo": True}), "301")
    assert m.id == "301"
    assert m.assunto == ASSUNTO_LONGO[:-3] + " 2027.1"
    assert m.remetente == "FULANO DE TAL"
    assert m.destinatario == "ALUNO EXEMPLO"
    assert m.unidade == "PRÓ-REITORIA FICTÍCIA (99.99)"
    assert m.data == "2026-12-01T08:15"
    assert m.data_original == "01/12/2026 08:15"
    assert m.texto == "Olá,\n\nTexto da mensagem.\nAtenciosamente."
    assert m.aviso.startswith("Mensagem automática")
    assert m.anexos == ["edital.pdf"]


def test_parse_mensagem_outra_pagina():
    assert cp.parse_mensagem(caixa_html(ENTRADA)) is None


def test_data_iso():
    assert cp.data_iso("03/10/2026 14:51") == "2026-10-03T14:51"
    assert cp.data_iso("03/10/2026") == "2026-10-03"
    assert cp.data_iso("") is None


def test_corresponde():
    itens = cp.parse_caixa(caixa_html(ENTRADA)).itens
    assert [i.id for i in itens if cp.corresponde(i, "matricula")] == ["302", "303"]
    assert [i.id for i in itens if cp.corresponde(i, "303")] == ["303"]
    # assunto cortado com "...": o assunto completo também corresponde
    assert [i.id for i in itens if cp.corresponde(i, ENTRADA[0]["assunto_completo"])] == ["301"]
    assert not any(cp.corresponde(i, "  ") for i in itens)


# --------------------------------------------------------------------------- integração


async def test_listar_entrada_sem_abrir_mensagens():
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    r = await cp.listar(c)
    assert r["pasta"] == "entrada"
    assert r["total"] == 4 and r["exibidas"] == 4
    assert r["nao_lidas_exibidas"] == 2
    assert [m["id"] for m in r["mensagens"]] == ["301", "302", "303", "304"]
    assert "link" not in r["mensagens"][0]
    assert r["mensagens"][0]["data"] == "2026-12-01T08:15"
    assert r["avisos"] == []
    assert rotas.abertas == []  # listar nunca abre (não marca como lida)
    await c.aclose()


async def test_listar_nao_lidas():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.listar(c, nao_lidas=True)
    assert [m["id"] for m in r["mensagens"]] == ["301", "303"]
    assert all(m["lida"] is False for m in r["mensagens"])
    await c.aclose()


async def test_listar_saida():
    c = make_client(FakeSigaa(rotas=[Rotas()]))
    r = await cp.listar(c, pasta="enviadas")
    assert r["pasta"] == "saida"
    assert r["mensagens"][0]["destinatario"] == "COORD (22.01)"
    await c.aclose()


async def test_listar_pasta_invalida():
    c = make_client(FakeSigaa(rotas=[Rotas()]))
    with pytest.raises(SigaaError, match="inválida"):
        await cp.listar(c, pasta="lixeira")
    await c.aclose()


async def test_listar_vazia():
    c = make_client(FakeSigaa(rotas=[Rotas(entrada=[])]))
    r = await cp.listar(c)
    assert r["mensagens"] == [] and r["total"] == 0
    assert r["avisos"] == ["Nenhuma mensagem nesta pasta."]
    r = await cp.listar(c, nao_lidas=True)
    assert r["avisos"] == ["Nenhuma mensagem não lida."]
    await c.aclose()


async def test_listar_paginacao(monkeypatch):
    msgs = [_msg(str(500 + i), f"Assunto {i}", lida=i % 3 != 0) for i in range(7)]
    rotas = Rotas(entrada=msgs, por_pagina=3)
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.listar(c)
    assert [m["id"] for m in r["mensagens"]] == [m["id"] for m in msgs]
    assert rotas.paginas_pedidas == ["1", "2"]
    assert r["total"] == 7 and r["avisos"] == []
    # limite de mensagens: para de paginar e avisa
    monkeypatch.setattr(cp, "LIMITE_MENSAGENS", 4)
    rotas.paginas_pedidas.clear()
    r = await cp.listar(c)
    assert r["exibidas"] == 4
    assert rotas.paginas_pedidas == ["0", "1"]  # volta à 1ª página (sessão estava na 3ª)
    assert "mais antigas não foram listadas" in r["avisos"][0]
    # limite de páginas
    monkeypatch.setattr(cp, "LIMITE_MENSAGENS", 50)
    monkeypatch.setattr(cp, "LIMITE_PAGINAS", 2)
    rotas.paginas_pedidas.clear()
    r = await cp.listar(c, nao_lidas=True)
    assert [m["id"] for m in r["mensagens"]] == ["500", "503"]
    assert rotas.paginas_pedidas == ["0", "1"]
    assert "2 página(s) de 3" in r["avisos"][0]
    await c.aclose()


async def test_ler_por_id_marca_como_lida():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.ler(c, "301")
    assert rotas.abertas == ["301"]
    assert r["id"] == "301"
    assert r["pasta"] == "entrada"
    assert r["assunto"].endswith("2027.1")
    assert r["texto"] == "Olá,\n\nTexto da mensagem.\nAtenciosamente."
    assert r["remetente"] == "FULANO DE TAL"
    assert r["estava_nao_lida"] is True
    r = await cp.ler(c, "301")
    assert r["estava_nao_lida"] is False
    await c.aclose()


async def test_ler_por_trecho_do_assunto():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.ler(c, "boas vindas")
    assert r["id"] == "304" and r["estava_nao_lida"] is False
    assert rotas.abertas == ["304"]
    await c.aclose()


async def test_ler_ambiguo_nao_abre_nada():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.ler(c, "Matrícula")
    assert "erro" in r and "2 mensagens" in r["erro"]
    assert [m["id"] for m in r["candidatas"]] == ["302", "303"]
    assert rotas.abertas == []
    await c.aclose()


async def test_ler_inexistente():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    with pytest.raises(SigaaError, match="Nenhuma mensagem"):
        await cp.ler(c, "xyz")
    assert rotas.abertas == []
    await c.aclose()


async def test_ler_em_outra_pagina():
    msgs = [_msg(str(600 + i), f"Assunto {i}") for i in range(5)]
    rotas = Rotas(entrada=msgs, por_pagina=2)
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.ler(c, "604")
    assert r["id"] == "604"
    assert rotas.paginas_pedidas == ["1", "2"]
    assert rotas.abertas == ["604"]
    await c.aclose()


async def test_ler_saida():
    rotas = Rotas()
    c = make_client(FakeSigaa(rotas=[rotas]))
    r = await cp.ler(c, "estágio", pasta="saida")
    assert r["id"] == "401" and r["pasta"] == "saida"
    await c.aclose()


async def test_sessao_lembra_pasta_e_pagina():
    msgs = [_msg(str(700 + i), f"Assunto {i}") for i in range(5)]
    rotas = Rotas(entrada=msgs, por_pagina=2)
    c = make_client(FakeSigaa(rotas=[rotas]))
    await cp.listar(c, pasta="saida")
    # o GET volta na Caixa de Saída: precisa clicar em "Caixa de Entrada"
    r = await cp.listar(c)
    assert r["pasta"] == "entrada" and len(r["mensagens"]) == 5
    # a sessão ficou na última página: o próximo GET volta nela e a 1ª é pedida de novo
    rotas.paginas_pedidas.clear()
    r = await cp.listar(c)
    assert [m["id"] for m in r["mensagens"]] == [m["id"] for m in msgs]
    assert rotas.paginas_pedidas == ["0", "1", "2"]
    await c.aclose()


async def test_sessao_reaproveitada_sem_passar_pelo_portal():
    rotas = Rotas()
    fake = FakeSigaa(rotas=[rotas])
    c = make_client(fake)
    await cp.listar(c)  # 1ª vez: GET falha sem login -> portal -> GET
    assert rotas.gets == 1
    logins = sum(1 for p, _ in fake.posts if p.startswith("/sigaa/logar.do"))
    await cp.listar(c)  # 2ª vez: GET direto
    assert rotas.gets == 2
    assert sum(1 for p, _ in fake.posts if p.startswith("/sigaa/logar.do")) == logins == 1
    await c.aclose()


async def test_ferramentas_registradas_e_cache(monkeypatch):
    from sigaa_mcp import app

    rotas = Rotas()
    monkeypatch.setattr(app, "_client", make_client(FakeSigaa(rotas=[rotas])))
    app.invalidar_cache("caixa_postal")
    r = await cp.listar_mensagens(nao_lidas=True)
    assert [m["id"] for m in r["mensagens"]] == ["301", "303"]
    r = await cp.ler_mensagem("303")
    assert r["estava_nao_lida"] is True
    # ler invalida o cache: a lista reflete o novo estado
    r = await cp.listar_mensagens(nao_lidas=True)
    assert [m["id"] for m in r["mensagens"]] == ["301"]
    r = await cp.ler_mensagem("nada disso")
    assert "erro" in r and "listar_mensagens" in r["erro"]
    r = await cp.listar_mensagens(pasta="lixeira")
    assert "erro" in r
    tools = {t.name: t for t in await app.mcp.list_tools()}
    assert tools["listar_mensagens"].annotations.read_only_hint is True
    ler = tools["ler_mensagem"].annotations
    assert ler.read_only_hint is False and ler.idempotent_hint is True
    assert ler.destructive_hint is False
    assert "LIDA" in tools["ler_mensagem"].description
    app.invalidar_cache("caixa_postal")
