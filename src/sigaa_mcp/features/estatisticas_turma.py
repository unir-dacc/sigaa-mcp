"""Estatísticas da turma virtual: Situação dos Discentes e Linha do Tempo.

Páginas (mapeamento em ``docs/features/estatisticas_turma.md``), abertas pelo menu lateral
*Estatística* (``formMenu``):

* Situação dos Discentes (``/sigaa/ava/estatisticas.jsf``): ``fieldset`` "Estatísticas da
  Turma" com **só uma imagem** (gráfico de pizza do Cewolf/JFreeChart,
  ``img[src*=cewolf]``, 650x400). Os números não existem em texto: o gráfico mostra o
  percentual de matrículas em 9 situações, sempre na mesma ordem e com as cores padrão do
  JFreeChart (fonte do SIGAA, ``EstatisticasTurma.produceDataset``). Medimos os ângulos das
  fatias na imagem (PNG decodificado aqui, sem dependências), então os percentuais são
  aproximados (alguns décimos). Nenhum dado individual é lido nem devolvido;
* Linha do Tempo (``/sigaa/ava/Relatorios/timeline.jsf``): ``form#formAva`` com os campos
  de data ``*:Inicio``/``*:Fim`` (dd/mm/aaaa, padrão = hoje) e o botão "Filtrar". O
  resultado são caixas ``div.box-conversation`` em ``#timeline_col1``/``#timeline_col2``
  (alternadas, da mais recente para a mais antiga): nome/foto do docente (não devolvidos),
  ``span[style*=font-weight:600]`` com o tipo ("Novo Tópico de Aula cadastrado:"), a
  descrição (até 35 caracteres), "Data: dd/mm/aa H:mm" (``.dataEsq``/``.dataDir``) e
  ``div.content`` com detalhes. Sem registros: "Nenhum registro encontrado.".
"""

from __future__ import annotations

import math
import re
import struct
import zlib
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, chave_turma, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.jsf import FormSubmission, form_fields
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    FUSO_SIGAA,
    cabecalho_turma_virtual,
    clean,
    clean_multiline,
    extract_messages,
    hoje_sigaa,
    soup_of,
)

MENU_SITUACAO = "Situação dos Discentes"
MENU_LINHA_DO_TEMPO = "Linha do Tempo"

#: Situações do gráfico, na ordem do dataset do SIGAA, com a cor padrão do JFreeChart
#: (``DefaultDrawingSupplier``) que cada fatia recebe por essa ordem.
SITUACOES: list[tuple[str, tuple[int, int, int]]] = [
    ("APROVADO", (255, 85, 85)),
    ("REPROVADO", (85, 85, 255)),
    ("REPROVADO POR FALTAS", (85, 255, 85)),
    ("REPROVADO POR MÉDIA E POR FALTAS", (255, 255, 85)),
    ("APROVADO POR NOTA", (255, 85, 255)),
    ("REPROVADO POR NOTA", (85, 255, 255)),
    ("REPROVADO POR NOTA E FALTAS", (255, 175, 175)),
    ("TRANCADO", (128, 128, 128)),
    ("MATRICULADO", (192, 0, 0)),
]
_COR_SITUACAO = {cor: i for i, (_, cor) in enumerate(SITUACOES)}
#: Cinza do TRANCADO = cor do contorno das fatias (``Color.gray``): trechos finos são contorno.
_CINZA = (128, 128, 128)
#: Fundo da área do gráfico (a legenda fica abaixo, em fundo branco).
_FUNDO_PLOT = (192, 192, 192)

LIMITE_EVENTOS = 50
LIMITE_DETALHE = 300


# --------------------------------------------------------------------------- modelos


@dataclass
class SituacaoPercentual:
    situacao: str
    percentual: float  # aproximado, 1 casa decimal


@dataclass
class EventoLinhaDoTempo:
    data: str | None  # ISO 8601 com fuso do SIGAA (ex.: 2025-12-18T19:56-04:00)
    tipo: str  # ex.: "Novo Tópico de Aula cadastrado"
    descricao: str | None = None  # título do item (o SIGAA corta em 35 caracteres)
    detalhes: str | None = None


# --------------------------------------------------------------------------- PNG


@dataclass
class Imagem:
    largura: int
    altura: int
    linhas: list[bytes]  # RGB, 3 bytes por pixel

    def pixel(self, x: int, y: int) -> tuple[int, int, int]:
        ln = self.linhas[y]
        return ln[3 * x], ln[3 * x + 1], ln[3 * x + 2]


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decodificar_png(dados: bytes) -> Imagem:
    """PNG não entrelaçado de 8 bits (RGB, RGBA, cinza ou paleta) -> pixels RGB."""
    if dados[:8] != b"\x89PNG\r\n\x1a\n":
        raise SigaaError("O gráfico do SIGAA não veio como imagem PNG.")
    pos, idat, ihdr, plte = 8, bytearray(), None, b""
    while pos + 8 <= len(dados):
        (n,) = struct.unpack(">I", dados[pos : pos + 4])
        tipo, corpo = dados[pos + 4 : pos + 8], dados[pos + 8 : pos + 8 + n]
        pos += 12 + n
        if tipo == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", corpo)
        elif tipo == b"PLTE":
            plte = corpo
        elif tipo == b"IDAT":
            idat += corpo
        elif tipo == b"IEND":
            break
    if ihdr is None:
        raise SigaaError("Imagem PNG do gráfico inválida (sem cabeçalho).")
    w, h, prof, cor, _, _, entrelacado = ihdr
    canais = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(cor)
    if prof != 8 or canais is None or entrelacado:
        raise SigaaError("Formato de PNG do gráfico não suportado.")
    bruto = zlib.decompress(bytes(idat))
    passo = w * canais
    anterior = bytearray(passo)
    linhas: list[bytes] = []
    i = 0
    for _ in range(h):
        filtro, atual = bruto[i], bytearray(bruto[i + 1 : i + 1 + passo])
        i += 1 + passo
        if filtro == 2:
            atual = bytearray((x + y) & 255 for x, y in zip(atual, anterior, strict=True))
        elif filtro in (1, 3, 4):
            for x in range(passo):
                a = atual[x - canais] if x >= canais else 0
                b = anterior[x]
                if filtro == 1:
                    atual[x] = (atual[x] + a) & 255
                elif filtro == 3:
                    atual[x] = (atual[x] + (a + b) // 2) & 255
                else:
                    c = anterior[x - canais] if x >= canais else 0
                    atual[x] = (atual[x] + _paeth(a, b, c)) & 255
        anterior = atual
        linhas.append(_rgb(bytes(atual), cor, plte))
    return Imagem(largura=w, altura=h, linhas=linhas)


def _rgb(linha: bytes, cor: int, plte: bytes) -> bytes:
    if cor == 2:
        return linha
    if cor == 6:
        return b"".join(linha[i : i + 3] for i in range(0, len(linha), 4))
    if cor == 3:
        return b"".join(plte[3 * p : 3 * p + 3] for p in linha)
    passo = 1 if cor == 0 else 2  # cinza (com ou sem alfa)
    return b"".join(bytes((v, v, v)) for v in linha[::passo])


# --------------------------------------------------------------------------- gráfico de pizza


def _area_do_grafico(img: Imagem) -> tuple[int, int, int, int] | None:
    """Retângulo interno da área do gráfico (pixels do fundo cinza), sem a borda (que é do
    mesmo cinza do TRANCADO) e sem a legenda (fundo branco, abaixo)."""
    x0 = y0 = None
    x1 = y1 = -1
    for y in range(img.altura):
        for x in range(img.largura):
            if img.pixel(x, y) == _FUNDO_PLOT:
                x0 = x if x0 is None or x < x0 else x0
                y0 = y if y0 is None else y0
                x1, y1 = max(x1, x), y
    if x0 is None or y0 is None or x1 - x0 < 20 or y1 - y0 < 20:
        return None
    return x0 + 2, y0 + 2, x1 - 2, y1 - 2


def _ajustar_circulo(pontos: list[tuple[float, float]]) -> tuple[float, float, float] | None:
    """Círculo de mínimos quadrados (método de Kåsa): x² + y² + D·x + E·y + F = 0."""
    n = len(pontos)
    if n < 3:
        return None
    sx = sum(x for x, _ in pontos)
    sy = sum(y for _, y in pontos)
    sxx = sum(x * x for x, _ in pontos)
    syy = sum(y * y for _, y in pontos)
    sxy = sum(x * y for x, y in pontos)
    sz = [x * x + y * y for x, y in pontos]
    szx = sum(z * x for z, (x, _) in zip(sz, pontos, strict=True))
    szy = sum(z * y for z, (_, y) in zip(sz, pontos, strict=True))
    szs = sum(sz)
    # [sxx sxy sx; sxy syy sy; sx sy n] · [D E F] = -[szx szy szs]
    m = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]]
    b = [-szx, -szy, -szs]

    def det(a: list[list[float]]) -> float:
        return (
            a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
            - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
            + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0])
        )

    d = det(m)
    if abs(d) < 1e-9:
        return None
    sol = []
    for col in range(3):
        mc = [[b[i] if j == col else m[i][j] for j in range(3)] for i in range(3)]
        sol.append(det(mc) / d)
    cx, cy = -sol[0] / 2, -sol[1] / 2
    r2 = cx * cx + cy * cy - sol[2]
    return (cx, cy, math.sqrt(r2)) if r2 > 0 else None


def _geometria_pizza(img: Imagem) -> tuple[float, float, float] | None:
    """Centro e raio da pizza: círculo ajustado às bordas esquerda/direita (por linha) das
    cores das fatias dentro da área do gráfico, **sem o cinza** (o cinza do TRANCADO é
    também o da sombra, do contorno das fatias e da sombra dos rótulos). Pontos fora do
    círculo (ex.: a borda reta de uma fatia cinza) são descartados.
    Só cinza na pizza: usa a caixa envolvente do cinza."""
    area = _area_do_grafico(img)
    if area is None:
        return None
    ax0, ay0, ax1, ay1 = area
    cinza = _COR_SITUACAO[_CINZA]
    esquerda: list[tuple[float, float]] = []
    direita: list[tuple[float, float]] = []
    caixa_cinza: list[int] | None = None
    for y in range(ay0, ay1 + 1):
        xs = []
        for x in range(ax0, ax1 + 1):
            idx = _COR_SITUACAO.get(img.pixel(x, y))
            if idx is None:
                continue
            if idx != cinza:
                xs.append(x)
            elif caixa_cinza is None:
                caixa_cinza = [x, y, x, y]
            else:
                c = caixa_cinza
                c[0], c[1], c[2], c[3] = min(c[0], x), min(c[1], y), max(c[2], x), max(c[3], y)
        if xs:
            esquerda.append((xs[0] - 0.5, y))
            direita.append((xs[-1] + 0.5, y))
    pontos = esquerda + direita
    if len(pontos) < 10:
        if caixa_cinza is None:
            return None
        x0, y0, x1, y1 = caixa_cinza
        r = min(x1 - x0, y1 - y0) / 2
        return (x0 + r, y0 + r, r) if r >= 10 else None

    def internos(g: tuple[float, float, float]) -> list[tuple[float, float]]:
        cx, cy, r = g
        return [p for p in pontos if abs(math.hypot(p[0] - cx, p[1] - cy) - r) <= 1.5]

    # candidatos: todos os pontos, só a borda direita, só a esquerda (uma fatia cinza
    # deixa pontos sobre a borda reta dela num dos lados); vence o de mais pontos no círculo
    candidatos = [g for c in (pontos, direita, esquerda) if (g := _ajustar_circulo(c))]
    if not candidatos:
        return None
    geo: tuple[float, float, float] | None = max(candidatos, key=lambda g: len(internos(g)))
    for _ in range(2):
        if geo is None or len(perto := internos(geo)) < 10:
            break
        geo = _ajustar_circulo(perto)
    return geo if geo is not None and geo[2] >= 10 else None


def percentuais_pizza(img: Imagem, amostras: int = 2880) -> list[float] | None:
    """Percentual (0-100) de cada situação de ``SITUACOES``, medido pelos ângulos das fatias.

    Percorre círculos concêntricos (50%, 65% e 80% do raio) e conta a cor de cada ponto.
    Trechos sem cor de fatia (bordas serrilhadas) e trechos cinzas com menos de ~2 px (o
    contorno entre fatias, no mesmo cinza do TRANCADO) são divididos entre as duas fatias
    vizinhas. ``None`` se não houver pizza (ex.: turma sem matrículas).
    """
    geo = _geometria_pizza(img)
    if geo is None:
        return None
    cx, cy, r = geo
    contagem = [0.0] * len(SITUACOES)
    total = 0.0
    for frac in (0.5, 0.65, 0.8):
        raio = r * frac
        minimo_cinza = max(2, round(2.0 / (2 * math.pi * raio) * amostras))
        rotulos: list[int | None] = []
        for k in range(amostras):
            ang = 2 * math.pi * k / amostras
            x, y = round(cx + raio * math.cos(ang)), round(cy - raio * math.sin(ang))
            if 0 <= x < img.largura and 0 <= y < img.altura:
                rotulos.append(_COR_SITUACAO.get(img.pixel(x, y)))
            else:
                rotulos.append(None)
        cinza = _COR_SITUACAO[_CINZA]
        trechos = [
            (fim - ini, None if rot == cinza and fim - ini < minimo_cinza else rot)
            for ini, fim, rot in _trechos(rotulos)
        ]
        if all(rot is None for _, rot in trechos):
            continue
        for i, (n, rot) in enumerate(trechos):
            if rot is not None:
                contagem[rot] += n
            else:  # borda serrilhada/contorno entre duas fatias: metade para cada vizinha
                contagem[_vizinho(trechos, i, -1)] += n / 2
                contagem[_vizinho(trechos, i, +1)] += n / 2
        total += sum(n for n, _ in trechos)
    if total == 0:
        return None
    return [round(100 * c / total, 1) for c in contagem]


def _vizinho(trechos: list[tuple[int, int | None]], i: int, passo: int) -> int:
    """Rótulo do trecho conhecido mais próximo de ``i`` (circular) na direção ``passo``."""
    n = len(trechos)
    for k in range(1, n + 1):
        if (rot := trechos[(i + passo * k) % n][1]) is not None:
            return rot
    raise ValueError("sem trechos conhecidos")


def _trechos(rotulos: list[int | None]) -> list[tuple[int, int, int | None]]:
    """Trechos consecutivos com o mesmo rótulo (circular: junta o último com o primeiro)."""
    n = len(rotulos)
    if n == 0:
        return []
    inicio = next((i for i in range(n) if rotulos[i] != rotulos[i - 1]), 0)
    trechos: list[tuple[int, int, int | None]] = []
    i = 0
    while i < n:
        j = i
        atual = rotulos[(inicio + i) % n]
        while j < n and rotulos[(inicio + j) % n] == atual:
            j += 1
        trechos.append((i, j, atual))
        i = j
    return trechos


def situacoes_do_grafico(png: bytes) -> list[SituacaoPercentual] | None:
    """Percentuais por situação a partir do PNG do gráfico (``None`` se não houver pizza)."""
    pct = percentuais_pizza(decodificar_png(png))
    if pct is None:
        return None
    return [SituacaoPercentual(nome, p) for (nome, _), p in zip(SITUACOES, pct, strict=True)]


def url_grafico(html: str) -> str | None:
    """``src`` da imagem do Cewolf na página "Estatísticas da Turma" (``None`` se não houver).

    Página sem o ``fieldset`` "Estatísticas da Turma" e sem mensagens: ``SigaaError``.
    """
    soup = soup_of(html)
    fs = _fieldset(soup, "Estatísticas da Turma")
    if fs is None:
        if extract_messages(soup):
            return None
        raise SigaaError("Página de Situação dos Discentes em formato inesperado (o SIGAA mudou?).")
    img = fs.select_one("img[src*=cewolf]") or fs.find("img")
    return img.get("src") if img is not None and img.get("src") else None


def _fieldset(soup: BeautifulSoup, legenda: str) -> Tag | None:
    alvo = legenda.casefold()
    for leg in soup.find_all("legend"):
        if clean(leg.get_text(" ")).casefold().startswith(alvo):
            return leg.find_parent("fieldset")
    return None


# --------------------------------------------------------------------------- linha do tempo

_DATA_TL_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})\s+(\d{1,2}):(\d{2})")
#: Tipos cuja descrição traz o nome de quem enviou (ex.: "Tarefa X - FULANO ...").
_TIPO_COM_PESSOA_RE = re.compile(r"corrigid|resposta", re.IGNORECASE)


def data_linha_do_tempo(texto: str | None) -> str | None:
    """'18/12/25 9:56' -> '2025-12-18T09:56-04:00' (formato da Linha do Tempo)."""
    m = _DATA_TL_RE.search(texto or "")
    if not m:
        return None
    d, mes, a, h, mi = (int(g) for g in m.groups())
    if a < 100:
        a += 2000
    try:
        dt = datetime(a, mes, d, h, mi, tzinfo=FUSO_SIGAA)
    except ValueError:
        return None
    return dt.isoformat(timespec="minutes")


def _sem_pessoa(tipo: str, descricao: str | None) -> str | None:
    """Remove o nome do discente que o SIGAA anexa à descrição de correções/respostas
    ("Trabalho - FULANO ..." -> "Trabalho")."""
    if not descricao or not _TIPO_COM_PESSOA_RE.search(tipo):
        return descricao
    if " - " in descricao:
        return descricao.rsplit(" - ", 1)[0].strip() or None
    return descricao


def _evento(caixa: Tag) -> EventoLinhaDoTempo | None:
    desc_node = caixa.select_one(".description-student")
    if desc_node is None:
        return None
    rotulo = desc_node.select_one("span[style*='font-weight:600'], span[style*='font-weight: 600']")
    p = rotulo.find_parent("p") if rotulo is not None else None
    tipo = clean(rotulo.get_text(" ")).rstrip(":").strip() if rotulo is not None else ""
    descricao = None
    if p is not None:
        texto_p, texto_rotulo = clean(p.get_text(" ")), clean(rotulo.get_text(" "))
        texto_p = texto_p.removeprefix(texto_rotulo)
        descricao = texto_p.strip() or None
    data_node = desc_node.select_one(".dataEsq, .dataDir")
    data = data_linha_do_tempo(data_node.get_text(" ") if data_node else None)
    detalhes = None
    if not _TIPO_COM_PESSOA_RE.search(tipo) and (cont := caixa.select_one("div.content")):
        texto = clean_multiline(cont)
        if texto:
            detalhes = texto if len(texto) <= LIMITE_DETALHE else texto[:LIMITE_DETALHE] + "..."
    return EventoLinhaDoTempo(
        data=data,
        tipo=tipo or "Registro",
        descricao=_sem_pessoa(tipo, descricao),
        detalhes=detalhes,
    )


@dataclass
class LinhaDoTempo:
    eventos: list[EventoLinhaDoTempo]
    mensagens: list[str]
    tem_filtro: bool


def parse_linha_do_tempo(html: str) -> LinhaDoTempo:
    """Eventos da Linha do Tempo, do mais recente ao mais antigo (intercala as duas colunas,
    como o SIGAA distribui os registros). Nome, foto e link do docente são ignorados."""
    soup = soup_of(html)
    form = soup.find("form", id="formAva")
    mensagens = extract_messages(soup)
    tem_filtro = form is not None and form.find("input", id=re.compile(r":Inicio$")) is not None
    if not tem_filtro and not soup.select("div.box-conversation"):
        if mensagens:
            return LinhaDoTempo(eventos=[], mensagens=mensagens, tem_filtro=False)
        raise SigaaError("Página da Linha do Tempo em formato inesperado (o SIGAA mudou?).")
    colunas = [
        [c for c in col.select("div.box-conversation")]
        for col in (soup.select_one("#timeline_col1"), soup.select_one("#timeline_col2"))
        if col is not None
    ]
    if not colunas:
        colunas = [soup.select("div.box-conversation")]
    caixas: list[Tag] = []
    for i in range(max((len(c) for c in colunas), default=0)):
        caixas.extend(col[i] for col in colunas if i < len(col))
    eventos = [e for c in caixas if (e := _evento(c)) is not None]
    for span in (form or soup).find_all("span"):
        t = clean(span.get_text(" "))
        if t.startswith("Nenhum registro") and t not in mensagens:
            mensagens.append(t)
    return LinhaDoTempo(eventos=eventos, mensagens=mensagens, tem_filtro=tem_filtro)


def _data_br(texto: str | date | None) -> date | None:
    if isinstance(texto, date):
        return texto
    t = (texto or "").strip()
    if not t:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise SigaaError(f"Data inválida: '{texto}'. Use dd/mm/aaaa ou aaaa-mm-dd.")


def intervalo_padrao(periodo: str | None, hoje: date) -> tuple[date, date]:
    """Sem datas: de 1º de janeiro do ano do período da turma (ou do ano atual) até hoje."""
    ano = int(periodo[:4]) if periodo and re.match(r"^\d{4}", periodo) else hoje.year
    return date(min(ano, hoje.year), 1, 1), hoje


def submissao_filtro(html: str, url: str, inicio: date, fim: date) -> FormSubmission:
    """POST do botão "Filtrar" do ``form#formAva`` com o intervalo pedido (consulta)."""
    soup = soup_of(html)
    form = soup.find("form", id="formAva")
    if form is None:
        raise SigaaError("Formulário de filtro da Linha do Tempo não encontrado.")
    dados = form_fields(form)
    campo_ini = form.find("input", id=re.compile(r":Inicio$"))
    campo_fim = form.find("input", id=re.compile(r":Fim$"))
    botao = next(
        (
            b
            for b in form.find_all("input", attrs={"type": "submit"})
            if "filtrar" in (b.get("value") or "").casefold()
        ),
        None,
    )
    if campo_ini is None or campo_fim is None or botao is None or not botao.get("name"):
        raise SigaaError("Filtro de datas da Linha do Tempo em formato inesperado.")
    dados[campo_ini["name"]] = inicio.strftime("%d/%m/%Y")
    dados[campo_fim["name"]] = fim.strftime("%d/%m/%Y")
    dados[botao["name"]] = botao.get("value", "")
    return FormSubmission(url=urljoin(url, form.get("action") or url), data=dados)


# --------------------------------------------------------------------------- navegação


async def obter_situacao(
    client: SigaaClient, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        resp = await nav.clicar(pagina, MENU_SITUACAO)
        src = url_grafico(resp.text)
        png = None
        if src:
            img = await nav.get(urljoin(str(resp.url), src))
            if "image" not in img.headers.get("content-type", "image/png"):
                raise SigaaError("O SIGAA não devolveu a imagem do gráfico; tente novamente.")
            png = img.content
    mensagens = extract_messages(resp.text)
    situacoes = situacoes_do_grafico(png) if png else None
    if situacoes is None:
        mensagens.append("O gráfico da turma não tem dados para mostrar.")
    return {
        "turma": turma,
        "situacoes": to_dict(situacoes or []),
        "aproximado": True,
        "observacao": (
            "Percentuais de matrículas por situação, medidos no gráfico de pizza do SIGAA (a "
            "página não traz os números em texto); podem diferir alguns décimos dos rótulos."
        ),
        "mensagens": mensagens,
    }


async def obter_linha_do_tempo(
    client: SigaaClient,
    turma: str,
    periodo: str | None = None,
    inicio: str | None = None,
    fim: str | None = None,
    limite: int = LIMITE_EVENTOS,
) -> dict[str, Any]:
    hoje = hoje_sigaa()
    ini, fi = _data_br(inicio), _data_br(fim)
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        if ini is None or fi is None:
            per = periodo or cabecalho_turma_virtual(pagina.text)["periodo"]
            p_ini, p_fim = intervalo_padrao(per, hoje)
            ini, fi = ini or p_ini, fi or p_fim
        if ini > fi:
            raise SigaaError("A data inicial deve ser anterior (ou igual) à data final.")
        resp = await nav.clicar(pagina, MENU_LINHA_DO_TEMPO)
        lt = parse_linha_do_tempo(resp.text)
        if lt.tem_filtro:
            resp = await nav.enviar(submissao_filtro(resp.text, str(resp.url), ini, fi))
            lt = parse_linha_do_tempo(resp.text)
    limite = max(1, min(limite, 200))
    eventos = lt.eventos[:limite]
    por_tipo: dict[str, int] = {}
    for e in lt.eventos:
        por_tipo[e.tipo] = por_tipo.get(e.tipo, 0) + 1
    mensagens = list(lt.mensagens)
    if len(lt.eventos) > limite:
        mensagens.append(f"Mostrando os {limite} eventos mais recentes de {len(lt.eventos)}.")
    return {
        "turma": turma,
        "inicio": ini.isoformat(),
        "fim": fi.isoformat(),
        "total": len(lt.eventos),
        "por_tipo": por_tipo,
        "eventos": to_dict(eventos),
        "mensagens": mensagens,
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def situacao_discentes_turma(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> dict[str, Any]:
    """Situação dos discentes da turma em números agregados (menu Estatística > Situação dos
    Discentes): percentual de matrículas APROVADO, REPROVADO, REPROVADO POR FALTAS, ...,
    TRANCADO e MATRICULADO.

    O SIGAA só mostra um gráfico de pizza; os percentuais são medidos na imagem
    (``aproximado: true``, erro de alguns décimos). Nenhum nome ou matrícula é consultado.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("situacao_discentes", turma, periodo),
        lambda: obter_situacao(get_client(), turma, periodo),
        atualizar,
    )


@ferramenta(SOMENTE_LEITURA)
async def linha_do_tempo_turma(
    turma: str,
    periodo: str | None = None,
    inicio: str | None = None,
    fim: str | None = None,
    limite: int = LIMITE_EVENTOS,
    atualizar: bool = False,
) -> dict[str, Any]:
    """Linha do Tempo da turma virtual (menu Estatística > Linha do Tempo): ações do docente
    na turma (tópicos de aula, aulas extras, tarefas, questionários... cadastrados,
    alterados, removidos ou corrigidos), do mais recente ao mais antigo.

    Cada evento tem data/hora ISO, tipo, descrição (o SIGAA corta em 35 caracteres) e
    detalhes. Nomes e fotos de pessoas não são devolvidos. ``por_tipo`` conta os eventos
    do intervalo.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma; veja listar_turmas.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        inicio: data inicial (dd/mm/aaaa ou aaaa-mm-dd). Padrão: 1º de janeiro do ano do
            período da turma.
        fim: data final (dd/mm/aaaa ou aaaa-mm-dd). Padrão: hoje.
        limite: máximo de eventos devolvidos (1 a 200; padrão 50, os mais recentes).
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    chave = chave_turma("linha_do_tempo", turma, periodo) + f":{inicio or ''}:{fim or ''}:{limite}"
    return await cached(
        chave,
        lambda: obter_linha_do_tempo(get_client(), turma, periodo, inicio, fim, limite),
        atualizar,
    )
