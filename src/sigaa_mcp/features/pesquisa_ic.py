"""Pesquisa e Iniciação Científica (IC) do estudante: somente consulta e download.

Origem: menu *Pesquisa* do portal do discente (mapeamento em ``docs/features/pesquisa_ic.md``).
Os itens de Pesquisa misturam GET direto (``/sigaa/pesquisa/...do?dispatch=...``) e links
``jsfcljs``; textos repetidos em outras seções do menu ("Meus Planos de Trabalho",
"Consultar Projetos", "Certificados e Declarações") são escolhidos pela seção.

* Plano de Trabalho > Meus Planos de Trabalho (GET ``wizard.do?dispatch=listarPorDiscente``)
  e o detalhe de cada plano (GET ``wizard.do?dispatch=view``): título, cota e vigência;
* Projeto de Pesquisa > Projetos que Participo (``jsfcljs``) e Consultar Projetos (GET do
  formulário + busca por título/ano, ``dispatch=list``);
* Relatórios de Iniciação Científica > Relatórios Parciais/Finais > Consultar (GET);
* Congresso de Iniciação Científica > Meus Trabalhos (GET) e Certificados (``jsfcljs``);
* Certificados e Declarações > Iniciação Científica (``jsfcljs``).

Nunca clica em "Enviar" relatório, "Submeter Trabalho", "Editar Trabalho" nem "Justificar
Ausência". Emitir certificado/declaração só gera o documento (como no navegador).
A identificação do próprio estudante (coluna "Discente", matrícula) não é devolvida.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlencode, urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_pagina,
    extensao_de,
    mime_de,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, hoje_sigaa, soup_of

URL_MEUS_PLANOS = "/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente"
URL_CONSULTAR_PROJETOS = (
    "/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta&popular=true"
)
URL_RELATORIOS = {
    "parcial": "/sigaa/pesquisa/relatorioBolsaParcial.do?dispatch=listarRelatorios",
    "final": "/sigaa/pesquisa/relatorioBolsaFinal.do?dispatch=listarRelatorios",
}
URL_TRABALHOS_CIC = "/sigaa/pesquisa/resumoCongresso.do?dispatch=listarResumosAutor"

#: (seção do menu, texto do link) dos itens ``jsfcljs`` usados aqui.
MENU_PROJETOS_QUE_PARTICIPO = ("Projeto de Pesquisa", "Projetos que Participo")
MENU_CERTIFICADOS_IC = ("Certificados e Declarações", "Iniciação Científica")
MENU_CERTIFICADOS_CIC = ("Congresso de Iniciação Científica", "Certificados")

#: Códigos do filtro "filtros" do formulário de busca de projetos (checkboxes do SIGAA).
FILTRO_TITULO = "20"
FILTRO_ANO = "10"
#: Máximo de planos detalhados (um GET por plano) e de projetos devolvidos numa busca.
MAX_DETALHES = 10
MAX_RESULTADOS = 100

# --------------------------------------------------------------------------- modelos


@dataclass
class PlanoIC:
    """Plano de trabalho de IC (Pesquisa > Plano de Trabalho > Meus Planos de Trabalho)."""

    projeto: str | None = None  # código do projeto (ex.: "PVN0000-2026")
    orientador: str | None = None
    modalidade: str | None = None  # modalidade da bolsa (ex.: "VOLUNTÁRIO (IT)")
    situacao: str | None = None  # status do plano (ex.: "EM ANDAMENTO", "FINALIZADO")
    titulo: str | None = None  # título do plano (detalhe)
    projeto_titulo: str | None = None  # título do projeto de pesquisa (detalhe)
    edital: str | None = None
    cota: str | None = None  # ex.: "PIBIC2026/2027 (01/09/2026 a 31/08/2027)"
    vigencia_inicio: str | None = None  # dd/mm/aaaa (da cota)
    vigencia_fim: str | None = None
    erro_detalhe: str | None = None


@dataclass
class ProjetoPesquisa:
    """Projeto de pesquisa: "Projetos que Participo" ou resultado de "Consultar Projetos"."""

    titulo: str
    codigo: str | None = None
    coordenador: str | None = None
    centro: str | None = None
    tipo: str | None = None  # INT (interno) / EXT (externo)
    situacao: str | None = None
    data_cadastro: str | None = None
    ano: str | None = None
    categoria: str | None = None  # Projetos que Participo
    funcao: str | None = None
    carga_horaria: str | None = None
    inicio: str | None = None
    fim: str | None = None


@dataclass
class RelatorioIC:
    tipo: str  # "parcial" ou "final"
    cota: str | None = None
    orientador: str | None = None
    ultima_modificacao: str | None = None
    submetido: bool | None = None
    parecer_emitido: bool | None = None
    campos: dict[str, str] = field(default_factory=dict)  # todas as colunas (rótulo -> texto)


@dataclass
class TrabalhoCIC:
    """Trabalho (resumo) enviado ao Congresso de Iniciação Científica (CIC)."""

    codigo: str | None
    titulo: str
    edicao: str | None = None  # ex.: "34º CIC (2025)"
    participacao: str | None = None  # AUTOR / CO_AUTOR
    data_envio: str | None = None
    status: str | None = None
    painel: str | None = None


@dataclass
class CertificadoIC:
    """Documento que pode ser emitido (baixar_certificado_ic com ``item``)."""

    item: str  # "ic1", "ic2"... (IC) ou "cic1"... (Congresso de IC)
    origem: str  # "iniciacao_cientifica" ou "congresso_ic"
    documento: str  # "certificado", "declaracao" ou o rótulo do SIGAA
    titulo: str
    codigo: str | None = None
    orientador: str | None = None
    bolsa: str | None = None
    periodo: str | None = None
    edicao: str | None = None
    participacao: str | None = None
    status: str | None = None


@dataclass
class TrabalhoSemCertificado:
    codigo: str | None
    titulo: str
    edicao: str | None = None
    status: str | None = None
    mensagem: str | None = None


@dataclass
class ListaCertificadosIC:
    certificados: list[CertificadoIC] = field(default_factory=list)
    trabalhos_cic_sem_certificado: list[TrabalhoSemCertificado] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ArquivoBaixado:
    item: str
    documento: str
    titulo: str
    caminho: str
    tamanho: int
    mime: str


# --------------------------------------------------------------------------- helpers

_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
_SIM_NAO = {"sim": True, "não": False, "nao": False}


def norm(texto: str | None) -> str:
    """Texto sem acentos, espaços normalizados e em minúsculas (para comparar rótulos)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def _soup(html: str | BeautifulSoup) -> BeautifulSoup:
    return soup_of(html) if isinstance(html, str) else html


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive o "Ops!" do portal beta (``#painel-mensagens
    div.alert-* ul > li``, que ``parsers.extract_messages`` ainda não captura) e as linhas
    de "lista vazia" em vermelho (``<td colspan><font color="red">``)."""
    soup = _soup(html)
    out = list(extract_messages(soup))
    for li in soup.select("#painel-mensagens div.alert li"):
        alerta = li.find_parent("div", class_="alert")
        if alerta is not None and "alert-warning" in (alerta.get("class") or []):
            continue
        t = clean(li.get_text(" "))
        if t and t not in out and not _GLOBAL_RE.search(t):
            out.append(t)
    for font in soup.select("td[colspan] font[color]"):
        t = clean(font.get_text(" "))
        if t and t not in out:
            out.append(t)
    return out


def link_menu(soup: BeautifulSoup | Tag, secao: str, texto: str) -> Tag | None:
    """Link ``jsfcljs`` do menu do portal pelo texto **e** pela seção (o item ``li`` acima
    dele). Necessário porque o mesmo texto aparece em seções diferentes. ``texto`` casa
    pelo início (sem acentos), para tolerar grafias como "Declaracões"."""
    alvo_secao, alvo = norm(secao), norm(texto)
    for a in soup.find_all("a"):
        if "jsfcljs" not in (a.get("onclick") or "") or not norm(a.get_text(" ")).startswith(alvo):
            continue
        for li in a.find_parents("li"):
            cab = li.find(["a", "span"], recursive=False)
            if cab is None or cab is a:
                continue
            if norm(cab.get_text(" ")) == alvo_secao:
                return a
            break
    return None


async def abrir_menu(nav: Navegador, secao: str, texto: str) -> httpx.Response:
    """Portal do discente → clique no item ``texto`` da seção ``secao`` do menu."""
    portal = await nav.portal()
    a = link_menu(soup_of(portal.text), secao, texto)
    if a is None:
        raise SigaaError(f"Item '{secao} > {texto}' não encontrado no menu do portal do discente.")
    return await nav.clicar_link(portal, a)


def cabecalhos(tabela: Tag) -> list[str]:
    """Rótulos das colunas (``thead th``), sem acentos/minúsculas; colunas de ícones = ''."""
    ths = tabela.select("thead th") or (
        tabela.find("tr").find_all("th") if tabela.find("tr") else []
    )
    return [norm(th.get_text(" ")) for th in ths]


def rotulos(tabela: Tag) -> list[str]:
    """Rótulos das colunas como o SIGAA mostra (para ``campos``)."""
    return [clean(th.get_text(" ")) for th in tabela.select("thead th")]


def celulas(tr: Tag) -> list[Tag]:
    return tr.find_all("td", recursive=False)


def eh_grupo(tr: Tag) -> str | None:
    """Linha de agrupamento (edição do CIC, ano, orientador): uma célula com ``colspan``,
    sem links nem listas (não é a linha oculta de opções nem uma mensagem em vermelho)."""
    if (tr.get("id") or "").startswith("trOpcoes"):
        return None
    tds = celulas(tr)
    if (
        len(tds) == 1
        and tds[0].has_attr("colspan")
        and tds[0].find(["font", "a", "ul", "table"]) is None
    ):
        t = clean(tds[0].get_text(" "))
        return t or None
    return None


def linhas_dados(tabela: Tag) -> list[tuple[str | None, Tag]]:
    """Linhas de dados da tabela com o grupo corrente (linha de agrupamento anterior).
    Ignora linhas ocultas de opções (``trOpcoes``), vazias e de mensagem."""
    corpo = tabela.find("tbody") or tabela
    grupo: str | None = None
    out: list[tuple[str | None, Tag]] = []
    for tr in corpo.find_all("tr", recursive=False):
        if (g := eh_grupo(tr)) is not None:
            grupo = g
            continue
        tds = celulas(tr)
        if len(tds) < 2 or (tr.get("id") or "").startswith("trOpcoes"):
            continue
        out.append((grupo, tr))
    return out


def valor(linha: dict[str, str], *chaves: str) -> str | None:
    """Primeiro valor não vazio entre as colunas ``chaves`` (prefixos, sem acentos)."""
    for chave in chaves:
        for k, v in linha.items():
            if k.startswith(chave) and v:
                return v
    return None


def dict_linha(cab: list[str], tr: Tag) -> dict[str, str]:
    textos = [clean(td.get_text(" ")) for td in celulas(tr)]
    return {k: v for k, v in zip(cab, textos, strict=False) if k}


def sim_nao(texto: str | None) -> bool | None:
    return _SIM_NAO.get(norm(texto)) if texto else None


def tabela_por_legenda(soup: BeautifulSoup, *padroes: str) -> Tag | None:
    """``table`` cujo ``caption`` (próprio, não de tabela interna) contém algum dos padrões
    (sem acentos)."""
    for t in soup.find_all("table"):
        cap = t.find("caption", recursive=False)
        if cap is not None and any(norm(p) in norm(cap.get_text(" ")) for p in padroes):
            return t
    return None


def vazio_ou_erro(soup: BeautifulSoup, oque: str) -> list[str]:
    """Sem a tabela esperada: as mensagens do SIGAA ("Ops! ...") são um estado válido; sem
    nenhuma mensagem, o layout mudou."""
    if msgs := mensagens(soup):
        return msgs
    raise SigaaError(f"Página de {oque} em formato inesperado (o layout do SIGAA mudou?).")


def tipo_documento(a: Tag) -> str:
    """'certificado', 'declaracao' ou o rótulo do link (title/alt/texto/ícone)."""
    rotulo = jsf.titulo_link(a) or clean(a.get_text(" "))
    img = a.find("img")
    src = (img.get("src") or "") if img is not None else ""
    base = norm(rotulo) + " " + src.casefold()
    if "declara" in base or "comprovante" in base:
        return "declaracao"
    if "certifica" in base or "certificate" in base:
        return "certificado"
    return rotulo or "documento"


async def salvar_documento(
    r: httpx.Response, pasta: str | None, subpasta: str, nome: str, rotulo: str
) -> tuple[str, int, str]:
    """Salva a resposta de "Emitir" (PDF/arquivo) sem sobrescrever. Se o SIGAA devolver uma
    página (em geral com "Ops! ..."), lança ``SigaaError`` com a mensagem."""
    if eh_pagina(r):
        msgs = mensagens(r.text)
        detalhe = " | ".join(msgs) if msgs else "o SIGAA devolveu uma página em vez do arquivo"
        raise SigaaError(f"Não foi possível emitir {rotulo}: {detalhe}.")
    mime = mime_de(r)
    caminho = salvar_sem_sobrescrever(
        pasta_destino(pasta, subpasta),
        f"{nome}_{date.today():%Y-%m-%d}{extensao_de(r, mime)}",
        r.content,
    )
    return str(caminho), len(r.content), mime


def escolher_item(itens: list[Any], item: str | int, rotulo: str) -> Any:
    """Item pelo identificador ("ic1", "cic2"...) ou por parte do código/título (único)."""
    chave = norm(str(item))
    for x in itens:
        if norm(x.item) == chave:
            return x
    achados = [
        x
        for x in itens
        if chave and (chave == norm(getattr(x, "codigo", "")) or chave in norm(x.titulo))
    ]
    if len(achados) == 1:
        return achados[0]
    disponiveis = ", ".join(f"{x.item} ({x.documento}: {x.titulo[:60]})" for x in itens)
    if len(achados) > 1:
        raise SigaaError(
            f"'{item}' corresponde a mais de um {rotulo}; use o identificador (item): "
            f"{disponiveis}."
        )
    raise SigaaError(
        f"{rotulo.capitalize()} '{item}' não encontrado. Disponíveis: {disponiveis or 'nenhum'}."
    )


# --------------------------------------------------------------------------- parsers


def parse_meus_planos(html: str) -> tuple[list[PlanoIC], list[str], list[str]]:
    """Meus Planos de Trabalho (IC): planos, URLs de detalhe (mesma ordem) e mensagens.
    As linhas vêm agrupadas por orientador (``tr.orientador``)."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "Planos de Trabalho")
    if tabela is None:
        return [], [], vazio_ou_erro(soup, "planos de trabalho")
    cab = cabecalhos(tabela)
    planos: list[PlanoIC] = []
    urls: list[str] = []
    for grupo, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        orientador = re.sub(r"^orientador\s*:\s*", "", grupo or "", flags=re.IGNORECASE) or None
        planos.append(
            PlanoIC(
                projeto=valor(linha, "projeto"),
                orientador=orientador,
                modalidade=valor(linha, "modalidade", "tipo de bolsa"),
                situacao=valor(linha, "status", "situacao"),
            )
        )
        a = tr.find("a", href=re.compile(r"planoTrabalho/wizard\.do\?.*dispatch=view"))
        urls.append(a["href"] if a is not None else "")
    return planos, urls, mensagens(soup) if not planos else []


_COTA_RE = re.compile(r"(\d{2}/\d{2}/\d{4})\s*a\s*(\d{2}/\d{2}/\d{4})")


def parse_detalhe_plano(html: str, plano: PlanoIC) -> PlanoIC:
    """Completa o plano com o detalhe (Visualizar Plano de Trabalho): título, projeto,
    edital, cota e vigência. Ignora a linha "Discente" (matrícula e nome)."""
    soup = soup_of(html)
    tabela = soup.select_one("table.formulario")
    if tabela is None:
        msgs = mensagens(soup)
        plano.erro_detalhe = " | ".join(msgs) or "Detalhe do plano em formato inesperado."
        return plano
    pares: dict[str, str] = {}
    titulo_secoes: dict[str, str] = {}
    trs = jsf.linhas_internas(tabela)
    for i, tr in enumerate(trs):
        th = tr.find("th", recursive=False)
        if th is None:
            continue
        rot = norm(th.get_text(" ")).rstrip(":").strip()
        td = tr.find("td", recursive=False)
        if td is not None:
            pares[rot] = clean(td.get_text(" "))
        elif th.get("colspan") and i + 1 < len(trs):  # seção "Título" na linha seguinte
            prox = trs[i + 1].find("td", recursive=False)
            if prox is not None:
                titulo_secoes[rot] = clean(prox.get_text(" "))
    if proj := pares.get("projeto de pesquisa"):
        cod, _, tit = proj.partition(" - ")
        plano.projeto = plano.projeto or clean(cod) or None
        plano.projeto_titulo = clean(tit) or None
    plano.orientador = plano.orientador or pares.get("orientador") or None
    plano.modalidade = plano.modalidade or pares.get("tipo de bolsa") or None
    plano.situacao = plano.situacao or pares.get("status do plano") or None
    plano.edital = pares.get("edital") or None
    plano.cota = pares.get("cota") or None
    if plano.cota and (m := _COTA_RE.search(plano.cota)):
        plano.vigencia_inicio, plano.vigencia_fim = m.group(1), m.group(2)
    plano.titulo = titulo_secoes.get("titulo") or None
    return plano


def parse_projetos_que_participo(html: str) -> tuple[list[ProjetoPesquisa], list[str]]:
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "projetos que o usu")
    if tabela is None:
        return [], vazio_ou_erro(soup, "projetos que participa")
    cab = cabecalhos(tabela)
    projetos = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        if not (titulo := valor(linha, "projeto")):
            continue
        projetos.append(
            ProjetoPesquisa(
                titulo=titulo,
                categoria=valor(linha, "categoria"),
                funcao=valor(linha, "funcao"),
                carga_horaria=valor(linha, "ch"),
                inicio=valor(linha, "inicio"),
                fim=valor(linha, "fim"),
                situacao=valor(linha, "situacao"),
            )
        )
    return projetos, mensagens(soup) if not projetos else []


def parse_busca_projetos(html: str) -> tuple[list[ProjetoPesquisa], list[str]]:
    """Resultado de Consultar Projetos ("Projetos de Pesquisa encontrados ( n )"), agrupado
    por ano (``tr.ano``); "Título/Coordenador" traz o coordenador em ``<i>``."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "Projetos de Pesquisa encontrados")
    if tabela is None:
        if not soup.find("form", attrs={"name": "projetoPesquisaForm"}) and not mensagens(soup):
            raise SigaaError("Resultado da busca de projetos em formato inesperado.")
        return [], mensagens(soup) or ["Nenhum projeto encontrado com esses critérios."]
    cab = cabecalhos(tabela)
    projetos = []
    for ano, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        tds = celulas(tr)
        idx = next((i for i, k in enumerate(cab) if k.startswith("titulo")), None)
        coordenador = None
        titulo = valor(linha, "titulo") or ""
        if idx is not None and idx < len(tds) and (i_tag := tds[idx].find("i")) is not None:
            coordenador = clean(i_tag.get_text(" ")) or None
            i_tag.extract()
            titulo = clean(tds[idx].get_text(" "))
        if not titulo:
            continue
        projetos.append(
            ProjetoPesquisa(
                titulo=titulo,
                codigo=valor(linha, "codigo"),
                coordenador=coordenador,
                centro=valor(linha, "centro"),
                tipo=valor(linha, "tipo"),
                situacao=valor(linha, "situacao"),
                data_cadastro=valor(linha, "data de cadastro"),
                ano=ano,
            )
        )
    return projetos, []


def parse_relatorios(html: str, tipo: str) -> tuple[list[RelatorioIC], list[str]]:
    """Relatórios Parciais/Finais > Consultar. Sem relatórios, o SIGAA volta ao portal com
    "Ops! Não foram encontrados relatórios ..."."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "Meus Relatórios", "Relatórios Parciais", "Relatórios Finais")
    if tabela is None:
        return [], vazio_ou_erro(soup, f"relatórios {tipo}s")
    cab = cabecalhos(tabela)
    nomes = rotulos(tabela)
    out = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        textos = [clean(td.get_text(" ")) for td in celulas(tr)]
        campos = {n: t for n, t in zip(nomes, textos, strict=False) if n and t}
        out.append(
            RelatorioIC(
                tipo=tipo,
                cota=valor(linha, "cota"),
                orientador=valor(linha, "orientador"),
                ultima_modificacao=valor(linha, "ultima modificacao", "data"),
                submetido=sim_nao(valor(linha, "submetido", "enviado")),
                parecer_emitido=sim_nao(valor(linha, "parecer")),
                campos=campos,
            )
        )
    return out, mensagens(soup) if not out else []


def parse_trabalhos_cic(html: str) -> tuple[list[TrabalhoCIC], list[str]]:
    """Congresso de IC > Meus Trabalhos (agrupado por edição do CIC)."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "Congressos de Iniciação Científica")
    if tabela is None:
        return [], vazio_ou_erro(soup, "trabalhos do CIC")
    cab = cabecalhos(tabela)
    out = []
    for edicao, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        if not (titulo := valor(linha, "titulo")):
            continue
        out.append(
            TrabalhoCIC(
                codigo=valor(linha, "codigo"),
                titulo=titulo,
                edicao=edicao,
                participacao=valor(linha, "minha participacao", "participacao"),
                data_envio=valor(linha, "data de envio"),
                status=valor(linha, "status"),
                painel=valor(linha, "painel"),
            )
        )
    return out, mensagens(soup) if not out else []


def certificados_ic_html(html: str) -> tuple[list[tuple[CertificadoIC, Tag]], list[str]]:
    """Certificados e Declarações > Iniciação Científica ("Lista dos meus Planos de
    trabalho"): um item por link "Emitir Certificado"/"Emitir Declaração"."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "meus Planos de trabalho")
    if tabela is None:
        return [], vazio_ou_erro(soup, "certificados de IC")
    cab = cabecalhos(tabela)
    out: list[tuple[CertificadoIC, Tag]] = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        for a in tr.find_all("a"):
            if "jsfcljs" not in (a.get("onclick") or ""):
                continue
            out.append(
                (
                    CertificadoIC(
                        item=f"ic{len(out) + 1}",
                        origem="iniciacao_cientifica",
                        documento=tipo_documento(a),
                        titulo=valor(linha, "plano de trabalho") or valor(linha, "codigo") or "",
                        codigo=valor(linha, "codigo"),
                        orientador=valor(linha, "orientador"),
                        bolsa=valor(linha, "tipo de bolsa"),
                        periodo=valor(linha, "periodo"),
                    ),
                    a,
                )
            )
    return out, mensagens(soup) if not out else []


def certificados_cic_html(
    html: str,
) -> tuple[list[tuple[CertificadoIC, Tag]], list[TrabalhoSemCertificado], list[str]]:
    """Congresso de IC > Certificados: cada trabalho tem uma linha oculta (``trOpcoes<id>``)
    com os certificados disponíveis (``ul.listaOpcoes a``) ou o aviso "Não há certificados
    disponíveis para o trabalho selecionado."."""
    soup = soup_of(html)
    tabela = soup.select_one("table#lista-solicitacoes") or tabela_por_legenda(
        soup, "Trabalhos de Congressos"
    )
    if tabela is None:
        return [], [], vazio_ou_erro(soup, "certificados do CIC")
    cab = cabecalhos(tabela)
    corpo = tabela.find("tbody") or tabela
    edicao: str | None = None
    out: list[tuple[CertificadoIC, Tag]] = []
    sem: list[TrabalhoSemCertificado] = []
    for tr in corpo.find_all("tr", recursive=False):
        if (g := eh_grupo(tr)) is not None:
            edicao = g
            continue
        if (tr.get("id") or "").startswith("trOpcoes") or len(celulas(tr)) < 2:
            continue
        linha = dict_linha(cab, tr)
        titulo = valor(linha, "titulo") or ""
        opcoes = tr.find_next_sibling("tr")
        if opcoes is None or not (opcoes.get("id") or "").startswith("trOpcoes"):
            opcoes = None
        links = [
            a
            for a in (opcoes.find_all("a") if opcoes else [])
            if "jsfcljs" in (a.get("onclick") or "")
        ]
        if not links:
            aviso = clean(opcoes.get_text(" ")) if opcoes is not None else ""
            sem.append(
                TrabalhoSemCertificado(
                    codigo=valor(linha, "codigo"),
                    titulo=titulo,
                    edicao=edicao,
                    status=valor(linha, "status"),
                    mensagem=aviso or None,
                )
            )
            continue
        for a in links:
            out.append(
                (
                    CertificadoIC(
                        item=f"cic{len(out) + 1}",
                        origem="congresso_ic",
                        documento=clean(a.get_text(" ")) or jsf.titulo_link(a) or "certificado",
                        titulo=titulo,
                        codigo=valor(linha, "codigo"),
                        edicao=edicao,
                        participacao=valor(linha, "minha participacao", "participacao"),
                        status=valor(linha, "status"),
                    ),
                    a,
                )
            )
    msgs = mensagens(soup) if not out and not sem else []
    return out, sem, msgs


# --------------------------------------------------------------------------- navegação


async def buscar_planos(client: SigaaClient, detalhar: bool = True) -> dict[str, Any]:
    async with client.navegar() as nav:
        r = await nav.get(URL_MEUS_PLANOS)
        planos, urls, msgs = parse_meus_planos(r.text)
        if detalhar:
            for plano, url in list(zip(planos, urls, strict=False))[:MAX_DETALHES]:
                if not url:
                    continue
                det = await nav.get(urljoin(str(r.url), url))
                parse_detalhe_plano(det.text, plano)
    return {"planos": to_dict(planos), "total": len(planos), "mensagens": msgs}


async def buscar_projetos_que_participo(
    client: SigaaClient,
) -> tuple[list[ProjetoPesquisa], list[str]]:
    async with client.navegar() as nav:
        r = await abrir_menu(nav, *MENU_PROJETOS_QUE_PARTICIPO)
    return parse_projetos_que_participo(r.text)


def submissao_busca_projetos(
    html: str, base_url: str, termo: str | None, ano: int | None
) -> jsf.FormSubmission:
    """Monta a busca (``dispatch=list``) do formulário ``projetoPesquisaForm``.

    ``filtros`` é um checkbox repetido (um valor por critério). Como ``FormSubmission``
    guarda um valor por campo, os filtros extras vão na query string da URL (o servidor
    junta os parâmetros da URL e do corpo)."""
    form = soup_of(html).find("form", attrs={"name": "projetoPesquisaForm"})
    if form is None:
        raise SigaaError("Formulário de busca de projetos não encontrado (o SIGAA mudou?).")
    dados = jsf.form_fields(form)
    dados["dispatch"] = "list"
    filtros: list[str] = []
    if termo:
        filtros.append(FILTRO_TITULO)
        dados["titulo"] = termo
    if ano is not None:
        filtros.append(FILTRO_ANO)
        dados["obj.codigo.ano"] = str(ano)
    if not filtros:
        raise SigaaError("Informe um termo (título) ou um ano para buscar projetos.")
    dados["filtros"] = filtros[0]
    url = urljoin(base_url, form.get("action") or base_url)
    if len(filtros) > 1:
        url += ("&" if "?" in url else "?") + urlencode([("filtros", f) for f in filtros[1:]])
    return jsf.FormSubmission(url=url, data=dados)


async def buscar_projetos(
    client: SigaaClient, termo: str | None, ano: int | None
) -> tuple[list[ProjetoPesquisa], list[str]]:
    async with client.navegar() as nav:
        r = await nav.get(URL_CONSULTAR_PROJETOS)
        resp = await nav.enviar(submissao_busca_projetos(r.text, str(r.url), termo, ano))
    return parse_busca_projetos(resp.text)


async def buscar_relatorios(client: SigaaClient) -> dict[str, Any]:
    out: dict[str, Any] = {}
    async with client.navegar() as nav:
        for tipo, url in URL_RELATORIOS.items():
            r = await nav.get(url)
            rels, msgs = parse_relatorios(r.text, tipo)
            out[tipo] = {"relatorios": to_dict(rels), "mensagens": msgs}
    return out


async def buscar_trabalhos_cic(client: SigaaClient) -> tuple[list[TrabalhoCIC], list[str]]:
    async with client.navegar() as nav:
        r = await nav.get(URL_TRABALHOS_CIC)
    return parse_trabalhos_cic(r.text)


async def listar_certificados(client: SigaaClient) -> ListaCertificadosIC:
    res = ListaCertificadosIC()
    async with client.navegar() as nav:
        r = await abrir_menu(nav, *MENU_CERTIFICADOS_IC)
        ic, msgs = certificados_ic_html(r.text)
        res.certificados += [c for c, _ in ic]
        res.mensagens += msgs
        r = await abrir_menu(nav, *MENU_CERTIFICADOS_CIC)
        cic, sem, msgs = certificados_cic_html(r.text)
        res.certificados += [c for c, _ in cic]
        res.trabalhos_cic_sem_certificado = sem
        res.mensagens += [m for m in msgs if m not in res.mensagens]
    return res


async def baixar_certificado(
    client: SigaaClient, item: str | int, pasta: str | None = None
) -> ArquivoBaixado:
    """Emite o certificado/declaração ``item`` ("ic1", "cic2"... ou parte do título/código).
    Abre só a página da origem do item ("ic" ou "cic") e clica no link de emissão."""
    chave = norm(str(item))
    async with client.navegar() as nav:
        if chave.startswith("cic"):
            pagina = await abrir_menu(nav, *MENU_CERTIFICADOS_CIC)
            pares = certificados_cic_html(pagina.text)[0]
        elif chave.startswith("ic"):
            pagina = await abrir_menu(nav, *MENU_CERTIFICADOS_IC)
            pares = certificados_ic_html(pagina.text)[0]
        else:  # por título/código: procura nas duas listas
            pagina = await abrir_menu(nav, *MENU_CERTIFICADOS_IC)
            pares = certificados_ic_html(pagina.text)[0]
            try:
                escolher_item([c for c, _ in pares], item, "certificado")
            except SigaaError:
                pagina = await abrir_menu(nav, *MENU_CERTIFICADOS_CIC)
                pares = certificados_cic_html(pagina.text)[0]
        cert = escolher_item([c for c, _ in pares], item, "certificado")
        link = next(a for c, a in pares if c is cert)
        r = await nav.clicar_link(pagina, link, timeout=90)
    prefixo = "certificado_cic" if cert.origem == "congresso_ic" else f"{cert.documento}_ic"
    nome = f"{prefixo}_{cert.codigo or cert.item}"
    caminho, tamanho, mime = await salvar_documento(r, pasta, "pesquisa", nome, "o documento")
    return ArquivoBaixado(
        item=cert.item,
        documento=cert.documento,
        titulo=cert.titulo,
        caminho=caminho,
        tamanho=tamanho,
        mime=mime,
    )


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def meus_planos_ic(detalhar: bool = True, atualizar: bool = False) -> Any:
    """Planos de trabalho de Iniciação Científica do estudante (Pesquisa > Plano de Trabalho
    > Meus Planos de Trabalho).

    Para cada plano: código do projeto, orientador, modalidade da bolsa (ex.: "VOLUNTÁRIO
    (IT)", "PIBIC") e situação. Com ``detalhar`` (padrão), abre o detalhe de cada plano
    (até 10) e acrescenta título do plano, título do projeto, edital, cota e vigência
    (``vigencia_inicio``/``vigencia_fim``, dd/mm/aaaa). Sem planos, ``planos`` vem vazio e
    ``mensagens`` traz o aviso do SIGAA.

    Args:
        detalhar: abre o detalhe de cada plano (uma requisição por plano).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_planos(get_client(), detalhar)

    return await cached(f"pesquisa_ic:planos:{int(detalhar)}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def projetos_pesquisa(
    meus: bool = True, termo: str | None = None, ano: int | None = None, atualizar: bool = False
) -> Any:
    """Projetos de pesquisa (menu Pesquisa > Projeto de Pesquisa).

    ``meus=True`` (padrão): "Projetos que Participo" (projeto, categoria, função, carga
    horária, início, fim, situação); ``termo`` filtra pelo título. ``meus=False``: "Consultar
    Projetos" (busca pública da instituição) por ``termo`` no título e/ou ``ano``; sem
    nenhum dos dois, usa o ano atual. Cada resultado traz código, título, coordenador,
    centro, tipo (INT/EXT), situação e data de cadastro (até 100; veja ``total``).

    Args:
        meus: True = projetos de que o estudante participa; False = busca geral.
        termo: parte do título do projeto.
        ano: ano do projeto (só na busca geral).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    termo = clean(termo) or None
    if meus:

        async def f():
            projetos, msgs = await buscar_projetos_que_participo(get_client())
            return {"projetos": to_dict(projetos), "mensagens": msgs}

        res = await cached("pesquisa_ic:participo", f, atualizar)
        if termo and res.get("projetos"):
            achados = [p for p in res["projetos"] if norm(termo) in norm(p["titulo"])]
            return {
                "projetos": achados,
                "mensagens": [] if achados else [f"Nenhum projeto com '{termo}' no título."],
            }
        return res

    if ano is None and not termo:
        ano = hoje_sigaa().year

    async def g():
        projetos, msgs = await buscar_projetos(get_client(), termo, ano)
        return {
            "criterios": {"termo": termo, "ano": ano},
            "total": len(projetos),
            "truncado": len(projetos) > MAX_RESULTADOS,
            "projetos": to_dict(projetos[:MAX_RESULTADOS]),
            "mensagens": msgs,
        }

    return await cached(f"pesquisa_ic:busca:{norm(termo)}:{ano}", g, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def relatorios_ic(atualizar: bool = False) -> Any:
    """Relatórios de Iniciação Científica do estudante (Pesquisa > Relatórios de Iniciação
    Científica > Relatórios Parciais/Finais > Consultar).

    Retorna ``{"parcial": {...}, "final": {...}}``, cada um com ``relatorios`` (cota,
    orientador, última modificação, ``submetido`` e ``parecer_emitido`` como true/false e
    ``campos`` com todas as colunas) e ``mensagens`` (ex.: "Não foram encontrados relatórios
    parciais..."). Somente consulta: não envia relatório.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_relatorios(get_client())

    return await cached("pesquisa_ic:relatorios", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def trabalhos_cic(atualizar: bool = False) -> Any:
    """Trabalhos do estudante no Congresso de Iniciação Científica (Pesquisa > Congresso de
    Iniciação Científica > Meus Trabalhos): edição do CIC, código, título, participação
    (AUTOR/CO_AUTOR), data de envio, status e número do painel. Somente consulta.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        trabalhos, msgs = await buscar_trabalhos_cic(get_client())
        return {"trabalhos": to_dict(trabalhos), "mensagens": msgs}

    return await cached("pesquisa_ic:cic", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def certificados_ic(atualizar: bool = False) -> Any:
    """Certificados e declarações de Iniciação Científica disponíveis para emissão.

    Junta Pesquisa > Certificados e Declarações > Iniciação Científica (por plano de
    trabalho: código, título, orientador, bolsa, período) e Congresso de Iniciação
    Científica > Certificados (por trabalho: edição, código, título, participação, status).
    Cada documento tem um ``item`` ("ic1", "cic1"...) para ``baixar_certificado_ic``.
    ``trabalhos_cic_sem_certificado`` lista os trabalhos do CIC ainda sem certificado.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await listar_certificados(get_client()))

    return await cached("pesquisa_ic:certificados", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_certificado_ic(item: str, pasta: str | None = None) -> Any:
    """Emite um certificado/declaração de IC ou do CIC (veja ``certificados_ic``) e salva o
    arquivo (PDF) localmente, sem sobrescrever (acrescenta (1), (2)...).

    Retorna item, documento, título, caminho, tamanho (bytes) e mime.

    Args:
        item: identificador de ``certificados_ic`` ("ic1", "cic2"...) ou parte do título ou
            o código, desde que identifique um único documento.
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/pesquisa``.
    """
    return to_dict(await baixar_certificado(get_client(), item, pasta))
