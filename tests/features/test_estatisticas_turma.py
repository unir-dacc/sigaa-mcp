"""Estatísticas da turma (Situação dos Discentes e Linha do Tempo): PNG sintético desenhado
como o gráfico do JFreeChart, HTML sintético (estrutura do SIGAA v4.19) e FakeSigaa."""

import math
import struct
import zlib
from datetime import date

import httpx
import pytest

from sigaa_mcp import app
from sigaa_mcp.client import SigaaError
from sigaa_mcp.features import estatisticas_turma as et

from .. import fixtures as fx
from ..fake_sigaa import FakeSigaa, make_client

# --------------------------------------------------------------------------- PNG sintético

FUNDO_CHART = (211, 225, 241)
FUNDO_PLOT = (192, 192, 192)
CINZA = (128, 128, 128)
BRANCO = (255, 255, 255)
AMARELO_ROTULO = (255, 255, 192)
CORES = [cor for _, cor in et.SITUACOES]


def _filtrar(linha: bytes, anterior: bytes, filtro: int, bpp: int) -> bytes:
    out = bytearray(len(linha))
    for x, v in enumerate(linha):
        a = linha[x - bpp] if x >= bpp else 0
        b = anterior[x]
        c = anterior[x - bpp] if x >= bpp else 0
        pred = (0, a, b, (a + b) // 2, et._paeth(a, b, c))[filtro]
        out[x] = (v - pred) & 255
    return bytes([filtro]) + bytes(out)


def _chunk(tipo: bytes, corpo: bytes) -> bytes:
    crc = zlib.crc32(tipo + corpo) & 0xFFFFFFFF
    return struct.pack(">I", len(corpo)) + tipo + corpo + struct.pack(">I", crc)


def png(pixels: list[list[tuple[int, int, int]]], cor: int = 2) -> bytes:
    """Codifica (RGB, RGBA, cinza ou paleta), alternando os 5 filtros por linha."""
    h, w = len(pixels), len(pixels[0])
    plte = b""
    if cor == 3:
        paleta = sorted({p for ln in pixels for p in ln})
        indice = {p: i for i, p in enumerate(paleta)}
        plte = b"".join(bytes(p) for p in paleta)
        linhas = [bytes(indice[p] for p in ln) for ln in pixels]
    elif cor == 6:
        linhas = [b"".join(bytes((*p, 255)) for p in ln) for ln in pixels]
    elif cor == 0:
        linhas = [bytes(p[0] for p in ln) for ln in pixels]
    else:
        linhas = [b"".join(bytes(p) for p in ln) for ln in pixels]
    bpp = {0: 1, 2: 3, 3: 1, 6: 4}[cor]
    anterior = bytes(len(linhas[0]))
    bruto = b""
    for i, ln in enumerate(linhas):
        bruto += _filtrar(ln, anterior, i % 5, bpp)
        anterior = ln
    out = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, cor, 0, 0, 0))
    if plte:
        out += _chunk(b"PLTE", plte)
    return out + _chunk(b"IDAT", zlib.compress(bruto)) + _chunk(b"IEND", b"")


def grafico(fracoes: list[float] | None, w: int = 260, h: int = 200) -> list[list[tuple]]:
    """Pizza como a do JFreeChart: fundo do gráfico, área cinza com borda, sombra cinza
    deslocada (+3,+3), fatias a partir das 12h em sentido horário com contorno cinza,
    rótulo com sombra cinza à esquerda e legenda branca com amostras das cores."""
    img = [[FUNDO_CHART] * w for _ in range(h)]
    x0, y0, x1, y1 = 4, 3, w - 5, 150
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            borda = x in (x0, x1) or y in (y0, y1)
            img[y][x] = CINZA if borda else FUNDO_PLOT
    for y in range(158, h - 4):  # legenda
        for x in range(10, w - 10):
            img[y][x] = BRANCO
    for i, cor in enumerate(CORES):
        for y in range(162 + 12 * (i // 5), 168 + 12 * (i // 5)):
            for x in range(14 + 48 * (i % 5), 20 + 48 * (i % 5)):
                img[y][x] = cor
    for y in range(40, 60):  # rótulo com sombra (cinza) à esquerda da pizza
        for x in range(10, 60):
            img[y + 2][x + 2] = CINZA
        for x in range(10, 60):
            img[y][x] = AMARELO_ROTULO
    if fracoes is None:
        return img
    cx, cy, r = 150, 76, 60
    limites = []
    varias = sum(1 for f in fracoes if f > 0) > 1
    acum = 0.0
    for f in fracoes:
        acum += f
        limites.append(acum)
    for y in range(cy - r - 1, cy + r + 6):
        for x in range(cx - r - 1, cx + r + 6):
            if (x - cx - 3) ** 2 + (y - cy - 3) ** 2 <= r * r:
                img[y][x] = CINZA  # sombra
    for y in range(cy - r - 1, cy + r + 2):
        for x in range(cx - r - 1, cx + r + 2):
            dx, dy = x - cx, y - cy
            dist = math.hypot(dx, dy)
            if dist > r:
                continue
            ang = math.atan2(dx, -dy) % (2 * math.pi)  # 0 = 12h, sentido horário
            frac = ang / (2 * math.pi)
            idx = next((i for i, lim in enumerate(limites) if frac < lim), len(fracoes) - 1)
            cor = CORES[idx]
            # contorno: perto da borda ou de uma divisa entre fatias
            perto_divisa = any(
                abs(dist * math.sin(ang - 2 * math.pi * lim)) < 0.5
                and math.cos(ang - 2 * math.pi * lim) > 0
                for lim in [0.0, *limites]
                if varias
            )
            img[y][x] = CINZA if dist > r - 1 or perto_divisa else cor
    return img


def _pct(fracoes):
    return et.percentuais_pizza(et.decodificar_png(png(grafico(fracoes))))


# --------------------------------------------------------------------------- PNG e pizza


@pytest.mark.parametrize("cor", [0, 2, 3, 6])
def test_decodificar_png_tipos_e_filtros(cor):
    pixels = [
        [((x * 37 + y) % 256, (x * y) % 256, (y * 11) % 256) for x in range(9)] for y in range(7)
    ]
    if cor == 0:
        pixels = [[(p[0], p[0], p[0]) for p in ln] for ln in pixels]
    img = et.decodificar_png(png(pixels, cor))
    assert (img.largura, img.altura) == (9, 7)
    assert all(img.pixel(x, y) == pixels[y][x] for y in range(7) for x in range(9))


def test_decodificar_png_invalido():
    with pytest.raises(SigaaError, match="não veio como imagem PNG"):
        et.decodificar_png(b"<html>erro</html>")
    ihdr16 = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 16, 2, 0, 0, 0))
    with pytest.raises(SigaaError, match="não suportado"):
        et.decodificar_png(b"\x89PNG\r\n\x1a\n" + ihdr16)


@pytest.mark.parametrize(
    "fracoes",
    [
        [20 / 27, 0, 1 / 27, 3 / 27, 3 / 27, 0, 0, 0, 0],
        [38 / 43, 1 / 43, 0, 3 / 43, 0, 0, 0, 1 / 43, 0],
        [0.5, 0.1, 0.05, 0.05, 0, 0, 0, 0.3, 0],  # TRANCADO grande no alto/à esquerda
        [0, 0, 0, 0, 0, 0, 0, 0, 1],  # semestre em andamento: todos MATRICULADO
        [0, 0, 0, 0, 0, 0, 0, 1 / 16, 15 / 16],  # em andamento, com trancamento
    ],
)
def test_percentuais_pizza(fracoes):
    pct = _pct(fracoes)
    assert pct is not None
    for medido, real in zip(pct, fracoes, strict=True):
        assert abs(medido - 100 * real) <= 0.6, (pct, fracoes)


def test_pizza_sem_dados():
    assert et.percentuais_pizza(et.decodificar_png(png(grafico(None)))) is None
    assert et.situacoes_do_grafico(png(grafico(None))) is None
    sit = et.situacoes_do_grafico(png(grafico([0, 0, 0, 0, 0, 0, 0, 0, 1])))
    assert [s.situacao for s in sit][-1] == "MATRICULADO" and sit[-1].percentual == 100.0
    assert len(sit) == 9


def test_trechos_circulares():
    assert et._trechos([1, 1, 2, 2, 1]) == [(0, 2, 2), (2, 5, 1)]
    assert et._trechos([3, 3]) == [(0, 2, 3)]
    assert et._trechos([]) == []


# --------------------------------------------------------------------------- HTML sintético

AVISO_GLOBAL = (
    '<div id="painel-erros"><ul class="warning"><li>O sistema será reiniciado às 22:00 para '
    "fins de atualização de funcionalidades.</li></ul></div>"
)


def _pagina(corpo: str) -> str:
    topo = fx.turma_virtual().split('<div id="conteudo">')[0]
    return f"""{topo}
<div class="ui-layout-center" id="conteudo"><div id="scroll-wrapper">
{AVISO_GLOBAL}
{corpo}
</div></div></body></html>"""


SITUACAO = _pagina("""
<form action="/sigaa/ava/estatisticas.jsf" id="j_id_jsp_1_295" method="post" name="j_id_jsp_1_295">
<input name="j_id_jsp_1_295" type="hidden" value="j_id_jsp_1_295"/>
<fieldset><legend>Estatísticas da Turma</legend><br/>
<center><img alt="" border="0" height="400"
  src="/sigaa/cewolf;jsessionid=FAKE.SigBoss1?img=123&amp;width=650&amp;height=400&amp;iehack=.png"
  width="650"/></center>
</fieldset>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id7"/>
</form>""")


def _filtro(inicio: str = "15/12/2026", fim: str = "15/12/2026") -> str:
    return f"""
<fieldset><legend>Linha do Tempo da Turma Virtual</legend></fieldset>
<form action="/sigaa/ava/Relatorios/timeline.jsf" id="formAva" method="post" name="formAva">
<input name="formAva" type="hidden" value="formAva"/><br/>
<table class="formulario"><caption>Filtrar por Datas</caption>
<tr><th><span style="text-align:right;">Período:</span></th>
<td style="position:relative;display:block;">
<input id="formAva:Inicio" maxlength="10" name="formAva:Inicio" size="10" title="Início"
  type="text" value="{inicio}"/> a
<input id="formAva:Fim" maxlength="10" name="formAva:Fim" size="10" title="Fim" type="text"
  value="{fim}"/></td></tr>
<tfoot><tr><td colspan="2" style="text-align:center;">
<input name="formAva:j_id_jsp_2_298" type="submit" value=" Filtrar "/></td></tr></tfoot>
</table><br/>"""


def _caixa(lado: str, tipo: str, descricao: str, data: str, detalhes: str) -> str:
    seta, classe_data = (
        ("s1 arrow-right", "dataEsq") if lado == "left" else ("s2 arrow-left", "dataDir")
    )
    return f"""
<div class="box-conversation box-{lado}" style="height:auto;">
<div class="{seta}"></div>
<div class="internal"><div class="top">
<span class="img-student"><img height="75" src="/shared/verFoto?idFoto=1&amp;key=k" width="60"/></span>
<span class="description-student"><strong>
<a href="/sigaa/public/RedirectDocente?login=/00000000000" target="_blank"
   title="Acesse a página pública deste docente">DOCENTE FICTÍCIO</a></strong>
<div style="color:#3D538C;font-weight:bold;padding-top:14px;margin-bottom:1px;">
<p><span style="font-weight:600;">{tipo} </span>{descricao}</p>
<p>Data: <span class="{classe_data}">{data}</span></p>
</div></span></div>
<div class="content">{detalhes}</div>
</div></div>"""


LINHA_VAZIA = _pagina(
    _filtro()
    + """<span style="color:#C00;text-align:center;display:block;font-weight:bold;">Nenhum
registro encontrado.</span>
<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id8"/>
</form>"""
)

LINHA = _pagina(
    _filtro("01/01/2026", "15/12/2026")
    + '<div id="timeline"><div id="timeline_col1">'
    + _caixa(
        "left",
        "Tarefa corrigida:",
        "Trabalho final - FULANA DE TAL ...",
        "18/12/26 19:56",
        "<p>Nota e comentário individuais</p>",
    )
    + _caixa(
        "left",
        "Novo Tópico de Aula cadastrado:",
        "Unidade 2 - Grafos",
        "10/09/26 8:05",
        "<p>Leitura do capítulo 5.</p>",
    )
    + '</div><div id="timeline_col2">'
    + _caixa("right", "Nova Tarefa cadastrada:", "Trabalho final", "01/10/26 14:30", "")
    + "</div></div>"
    + """<input id="javax.faces.ViewState" name="javax.faces.ViewState" type="hidden" value="j_id9"/>
</form>"""
)


def test_url_grafico():
    assert et.url_grafico(SITUACAO).startswith("/sigaa/cewolf;jsessionid=FAKE")
    ops = '<div id="painel-mensagens"><div class="alert alert-danger">Ops! Sem acesso.</div></div>'
    assert et.url_grafico(ops) is None
    with pytest.raises(SigaaError, match="formato inesperado"):
        et.url_grafico("<html><body><p>outra coisa</p></body></html>")


def test_data_linha_do_tempo():
    assert et.data_linha_do_tempo("18/12/25 9:56") == "2025-12-18T09:56-04:00"
    assert et.data_linha_do_tempo("01/02/2026 10:00") == "2026-02-01T10:00-04:00"
    assert et.data_linha_do_tempo("31/02/26 10:00") is None
    assert et.data_linha_do_tempo(None) is None


def test_parse_linha_do_tempo_sem_dados_de_terceiros():
    lt = et.parse_linha_do_tempo(LINHA)
    assert lt.tem_filtro and lt.mensagens == []
    assert [(e.tipo, e.descricao, e.data) for e in lt.eventos] == [
        ("Tarefa corrigida", "Trabalho final", "2026-12-18T19:56-04:00"),
        ("Nova Tarefa cadastrada", "Trabalho final", "2026-10-01T14:30-04:00"),
        ("Novo Tópico de Aula cadastrado", "Unidade 2 - Grafos", "2026-09-10T08:05-04:00"),
    ]
    assert lt.eventos[0].detalhes is None  # correção: detalhes individuais omitidos
    assert lt.eventos[1].detalhes is None
    assert lt.eventos[2].detalhes == "Leitura do capítulo 5."
    texto = str(lt)
    for proibido in ("FULANA", "DOCENTE", "verFoto", "login=", "00000000000"):
        assert proibido not in texto


def test_parse_linha_do_tempo_vazia_e_layout():
    lt = et.parse_linha_do_tempo(LINHA_VAZIA)
    assert lt.eventos == [] and lt.mensagens == ["Nenhum registro encontrado."]
    erro = '<ul class="erros"><li>Período Inválido.</li></ul>'
    assert et.parse_linha_do_tempo(erro).mensagens == ["Período Inválido."]
    with pytest.raises(SigaaError, match="formato inesperado"):
        et.parse_linha_do_tempo("<html><body><p>outra coisa</p></body></html>")


def test_submissao_filtro():
    sub = et.submissao_filtro(
        LINHA_VAZIA, "https://sigaa.example/sigaa/ava/index.jsf", date(2026, 1, 1), date(2026, 3, 9)
    )
    assert sub.url == "https://sigaa.example/sigaa/ava/Relatorios/timeline.jsf"
    assert sub.data["formAva:Inicio"] == "01/01/2026"
    assert sub.data["formAva:Fim"] == "09/03/2026"
    assert sub.data["formAva:j_id_jsp_2_298"] == " Filtrar "
    assert sub.data["javax.faces.ViewState"] == "j_id8"
    with pytest.raises(SigaaError):
        et.submissao_filtro(SITUACAO, "https://x/", date(2026, 1, 1), date(2026, 1, 2))


def test_intervalo_padrao():
    hoje = date(2026, 12, 15)
    assert et.intervalo_padrao("2025.2", hoje) == (date(2025, 1, 1), hoje)
    assert et.intervalo_padrao(None, hoje) == (date(2026, 1, 1), hoje)
    assert et._data_br("2026-03-01") == et._data_br("01/03/2026") == date(2026, 3, 1)
    with pytest.raises(SigaaError, match="Data inválida"):
        et._data_br("março")


# --------------------------------------------------------------------------- integração

PNG_TURMA = png(grafico([20 / 27, 0, 1 / 27, 3 / 27, 3 / 27, 0, 0, 0, 0]))


class Rotas:
    def __init__(self, linha=LINHA, imagem=PNG_TURMA, ct="image/png"):
        self.linha, self.imagem, self.ct = linha, imagem, ct

    def __call__(self, req: httpx.Request, dados: dict) -> httpx.Response | None:
        path = req.url.path
        if req.method == "GET" and path.startswith("/sigaa/cewolf"):
            return httpx.Response(200, content=self.imagem, headers={"content-type": self.ct})
        if req.method != "POST":
            return None
        if f"formMenu:{fx.MENU_TURMA['Estatística']['Situação dos Discentes']}" in dados:
            return httpx.Response(200, html=SITUACAO)
        if f"formMenu:{fx.MENU_TURMA['Estatística']['Linha do Tempo']}" in dados:
            return httpx.Response(200, html=LINHA_VAZIA)
        if path == "/sigaa/ava/Relatorios/timeline.jsf" and "formAva:Inicio" in dados:
            return httpx.Response(200, html=self.linha)
        return None


async def test_fluxo_situacao():
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await et.obter_situacao(c, "TST00001")
    assert r["aproximado"] is True and r["mensagens"] == []
    pct = {s["situacao"]: s["percentual"] for s in r["situacoes"]}
    assert abs(pct["APROVADO"] - 74.1) <= 0.6 and pct["MATRICULADO"] == 0.0
    assert abs(sum(pct.values()) - 100) <= 0.5
    assert any(g.startswith("/sigaa/cewolf") for g in fake.gets)
    await c.aclose()


async def test_fluxo_situacao_sem_imagem():
    c = make_client(FakeSigaa(rotas=[Rotas(ct="text/html")]))
    with pytest.raises(SigaaError, match="imagem do gráfico"):
        await et.obter_situacao(c, "TST00001")
    await c.aclose()
    c = make_client(FakeSigaa(rotas=[Rotas(imagem=png(grafico(None)))]))
    r = await et.obter_situacao(c, "TST00001")
    assert r["situacoes"] == [] and "sem dados" in r["mensagens"][0].replace(
        "não tem dados", "sem dados"
    )
    await c.aclose()


async def test_fluxo_linha_do_tempo(monkeypatch):
    monkeypatch.setattr(et, "hoje_sigaa", lambda: date(2026, 12, 15))
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    r = await et.obter_linha_do_tempo(c, "TST00001")
    assert (r["inicio"], r["fim"]) == ("2026-01-01", "2026-12-15")  # período 2026.2 da turma
    assert r["total"] == 3 and len(r["eventos"]) == 3
    assert r["por_tipo"] == {
        "Tarefa corrigida": 1,
        "Nova Tarefa cadastrada": 1,
        "Novo Tópico de Aula cadastrado": 1,
    }
    path, dados = fake.posts[-1]
    assert path == "/sigaa/ava/Relatorios/timeline.jsf"
    assert (dados["formAva:Inicio"], dados["formAva:Fim"]) == ("01/01/2026", "15/12/2026")
    r = await et.obter_linha_do_tempo(
        c, "TST00001", inicio="2026-02-01", fim="10/03/2026", limite=1
    )
    assert len(r["eventos"]) == 1 and r["total"] == 3
    assert "1 eventos mais recentes de 3" in r["mensagens"][-1]
    assert fake.posts[-1][1]["formAva:Inicio"] == "01/02/2026"
    with pytest.raises(SigaaError, match="data inicial"):
        await et.obter_linha_do_tempo(c, "TST00001", inicio="10/03/2026", fim="01/03/2026")
    await c.aclose()


async def test_fluxo_linha_do_tempo_turma_anterior(monkeypatch):
    monkeypatch.setattr(et, "hoje_sigaa", lambda: date(2026, 12, 15))
    c = make_client(FakeSigaa(rotas=[Rotas(linha=LINHA_VAZIA)]))
    r = await et.obter_linha_do_tempo(c, "TST00010", "2024.1")
    assert r["inicio"] == "2024-01-01"
    assert r["eventos"] == [] and r["mensagens"] == ["Nenhum registro encontrado."]
    await c.aclose()


async def test_ferramentas_mcp(monkeypatch):
    monkeypatch.setattr(et, "hoje_sigaa", lambda: date(2026, 12, 15))
    fake = FakeSigaa(rotas=[Rotas()])
    c = make_client(fake)
    monkeypatch.setattr(et, "get_client", lambda: c)
    for p in ("situacao_discentes:", "linha_do_tempo:"):
        app.invalidar_cache(p)
    assert len((await et.situacao_discentes_turma("TST00001"))["situacoes"]) == 9
    assert (await et.linha_do_tempo_turma("TST00001"))["total"] == 3
    n = len(fake.posts)
    await et.linha_do_tempo_turma("tst00001")
    assert len(fake.posts) == n  # do cache
    assert "erro" in await et.linha_do_tempo_turma("TST00001", inicio="xx")
    for ferramenta in (et.situacao_discentes_turma, et.linha_do_tempo_turma):
        r = await ferramenta("XYZ99999", atualizar=True)
        assert "erro" in r and "não encontrada" in r["erro"]
    for p in ("situacao_discentes:", "linha_do_tempo:"):
        app.invalidar_cache(p)
    await c.aclose()
