"""Monitoria (somente leitura): projetos, meus projetos, relatórios, resultado da seleção e
certificados.

Origem: menu *Monitoria* do portal do discente (mapeamento em ``docs/features/monitoria.md``):

* *Consultar Projetos* → ``form#formBusca`` (``/sigaa/monitoria/ProjetoMonitoria/
  consultar_projeto.jsf``); a ferramenta só envia esse **formulário de busca**;
* *Meus Projetos de Monitoria* → GET ``/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf``
  (+ ícone "Visualizar Monitoria" de cada projeto);
* *Meus Relatórios* → ``/sigaa/monitoria/RelatorioMonitor/lista.jsf`` (só a lista);
* *Visualizar Resultado da Seleção* (sem dados: volta ao portal com "Ops!");
* *Meus Certificados* > *Certificados de Projetos* / *Certificados do SID* → listas com os
  ícones "Emitir Declaração"/"Emitir Certificado" (emitir é leitura, como o histórico).

Nunca clica em inscrição, aceitar/recusar monitoria, dados bancários, frequência nem
cadastro/envio de relatórios (``ACOES_PROIBIDAS``). Itens de menu com texto repetido
("Consultar Projetos", "Meus Relatórios") são escolhidos pela seção (``link_no_menu``).

Os helpers genéricos daqui (``mensagens``, ``eh_portal``, ``link_no_menu``, ``abrir_menu``,
``rotulos_legenda``, ``link_icone``...) também são usados por ``features/estagio.py``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_html,
    extensao_de,
    mime_de,
    pasta_destino,
    salvar_sem_sobrescrever,
    sanitizar_nome,
)
from sigaa_mcp.features.documentos import (
    Autenticacao,
    _html_autonomo,
    _resolver_documento,
    parse_autenticacao,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

# --------------------------------------------------------------------------- utilitários

#: Ações que este módulo (e ``estagio``) nunca clica: escrita ou fora do escopo.
ACOES_PROIBIDAS = re.compile(
    r"inscrever|inscri[çc][ãa]o|aceitar|recusar|banc[áa]ri|cadastrar|alterar|enviar|remover|"
    r"excluir|cancelar|assinar|frequ[êe]ncia|desligamento|pr[ée]-?cadastro|renovar|rescindir",
    re.IGNORECASE,
)
#: Avisos do sistema que aparecem em toda página (mesmo critério de ``parsers``).
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
#: Rótulos com dados pessoais do próprio estudante (nunca devolvidos).
_PESSOAIS_RE = re.compile(
    r"^(matricula|cpf|rg|identidade|e-?mail|telefone|celular|endereco|cep|banco|agencia|"
    r"conta|operacao|discente|aluno|monitor|nome|data de nascimento|sexo|curriculo)\b"
)


def norm(texto: str | None) -> str:
    """Minúsculas, sem acentos e com espaços simples (para comparar rótulos)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def valor(texto: str | None) -> str | None:
    """Texto limpo; vazio, "-" ou "--" viram ``None``."""
    t = clean(texto)
    return None if t in {"", "-", "--", "---"} else t


def _soup(html: str | BeautifulSoup) -> BeautifulSoup:
    return soup_of(html) if isinstance(html, str) else html


def breadcrumb(html: str | BeautifulSoup) -> Tag | None:
    """``<h2>Portal do Discente > ...</h2>`` das páginas internas (o portal não tem). Algumas
    instalações escrevem "Portal Discente"."""
    for h2 in _soup(html).find_all("h2"):
        if re.search(r"portal (do )?discente", norm(h2.get_text(" "))):
            return h2
    return None


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal do discente? (Sem dados, o SIGAA volta para ele com
    "Ops! ...".)"""
    soup = _soup(html)
    if breadcrumb(soup) is not None:
        return False
    form = soup.find("form", id="form")
    return form is not None and "portais/discente" in (form.get("action") or "")


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive os itens sem classe do alerta "Ops!" do portal beta e o
    aviso em itálico centralizado das páginas internas ("Você não participa de projetos de
    monitoria."). Avisos globais ("O sistema será reiniciado...") ficam de fora."""
    soup = _soup(html)
    out = list(extract_messages(soup))

    def add(texto: str) -> None:
        t = clean(texto)
        # ``in m``: se o núcleo já trouxer "Ops! <texto>", o item não é repetido
        if t and not any(t in m for m in out) and not _GLOBAL_RE.search(t):
            out.append(t)

    for li in soup.select("#painel-mensagens li"):
        add(li.get_text(" "))
    if not eh_portal(soup):
        for i in soup.select("center > i"):
            add(i.get_text(" "))
    return out


def link_no_menu(html: str | BeautifulSoup, caminho: tuple[str, ...]) -> Tag | None:
    """Link do menu do portal pelo caminho de seções, ex.:
    ``("Monitoria", "Meus Certificados", "Certificados de Projetos")``.

    Desambigua textos repetidos em seções diferentes ("Consultar Projetos" de Pesquisa e de
    Monitoria). Aceita links ``jsfcljs`` e links GET (``href`` real).
    """
    soup = _soup(html)
    *secoes, texto = caminho
    alvo = norm(texto)

    def raizes(raiz: Tag, resto: list[str]) -> list[Tag]:
        if not resto:
            return [raiz]
        out: list[Tag] = []
        rotulo_alvo = norm(resto[0])
        for li in raiz.find_all("li"):
            rotulo = li.find(["span", "a"], recursive=False)
            if rotulo is not None and norm(rotulo.get_text(" ")) == rotulo_alvo:
                out += raizes(li, resto[1:])
        return out

    for raiz in raizes(soup, list(secoes)):
        for a in raiz.find_all("a"):
            if norm(a.get_text(" ")) != alvo:
                continue
            href = a.get("href") or ""
            if "jsfcljs" in (a.get("onclick") or "") or href not in {"", "#"}:
                return a
    return None


async def abrir_menu(
    nav: Navegador,
    portal: httpx.Response,
    caminho: tuple[str, ...],
    atalhos: tuple[str, ...] = (),
    timeout: float | None = None,
) -> httpx.Response:
    """Abre um item do menu do portal (POST JSF ou GET, conforme o link)."""
    if ACOES_PROIBIDAS.search(caminho[-1]):  # defesa extra: só consultas
        raise SigaaError(f"Link de ação recusado: {caminho[-1]}")
    a = link_no_menu(portal.text, caminho)
    if a is None:
        soup = soup_of(portal.text)
        for texto in atalhos:
            if (a := jsf.find_link(soup, texto)) is not None:
                break
    if a is None:
        raise SigaaError(f"Link '{' > '.join(caminho)}' não encontrado no portal do discente.")
    if "jsfcljs" in (a.get("onclick") or ""):
        return await nav.clicar_link(portal, a, timeout=timeout)
    return await nav.get(urljoin(str(portal.url), a["href"]), timeout=timeout)


def _src(src: str | None) -> str:
    return urlsplit(src or "").path


def rotulos_legenda(html: str | BeautifulSoup) -> dict[str, str]:
    """Legenda de ícones (``div.infoAltRem``: ``<img src=X/>: Visualizar ...``) como
    ``{caminho da imagem: rótulo}``. Serve para identificar ícones sem ``title``/``alt``."""
    out: dict[str, str] = {}
    for div in _soup(html).select("div.infoAltRem"):
        for img in div.find_all("img"):
            partes: list[str] = []
            for irmao in img.next_siblings:
                if getattr(irmao, "name", None) in {"img", "br"}:
                    break
                partes.append(irmao.get_text(" ") if isinstance(irmao, Tag) else str(irmao))
            rotulo = clean(" ".join(partes)).lstrip(":").strip()
            if img.get("src") and rotulo:
                out.setdefault(_src(img["src"]), rotulo)
    return out


def rotulo_icone(a: Tag, legenda: dict[str, str]) -> str:
    """Rótulo de um link-ícone: ``title``/``alt`` ou, sem eles, o texto da legenda."""
    if rotulo := jsf.titulo_link(a):
        return rotulo
    img = a.find("img")
    return legenda.get(_src(img.get("src")), "") if img is not None else ""


def link_icone(tr: Tag, padrao: str, legenda: dict[str, str]) -> Tag | None:
    """Link-ícone da linha cujo rótulo casa com ``padrao`` (regex, sem diferenciar
    maiúsculas). Nunca devolve links de ação proibida."""
    rx = re.compile(padrao, re.IGNORECASE)
    for a in tr.find_all("a"):
        rotulo = rotulo_icone(a, legenda)
        if rotulo and rx.search(rotulo) and not ACOES_PROIBIDAS.search(rotulo):
            return a
    return None


def acoes_da_linha(tr: Tag, legenda: dict[str, str]) -> list[str]:
    """Rótulos dos ícones de uma linha (informativo: o que o SIGAA oferece ali)."""
    out: list[str] = []
    for a in tr.find_all("a"):
        rotulo = rotulo_icone(a, legenda)
        if rotulo and rotulo not in out:
            out.append(rotulo)
    return out


def celulas(tr: Tag) -> list[Tag]:
    return tr.find_all(["th", "td"], recursive=False)


def cabecalho(cels: list[Tag]) -> list[str]:
    """Rótulos das colunas, expandindo ``colspan``."""
    cab: list[str] = []
    for c in cels:
        cab += [clean(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


def linhas_da_tabela(tabela: Tag) -> list[Tag]:
    """``tr`` da própria tabela (sem as de tabelas aninhadas nem as que contêm tabelas)."""
    return [tr for tr in jsf.linhas_internas(tabela) if tr.find_parent("table") is tabela]


def eh_linha_cabecalho(tr: Tag) -> bool:
    cels = celulas(tr)
    return bool(cels) and (
        tr.find_parent("thead") is not None or (len(cels) > 1 and all(c.name == "th" for c in cels))
    )


def campos_da_linha(cab: list[str], tr: Tag) -> dict[str, str]:
    """Coluna -> texto (sem colunas vazias, de ícones ou com dados pessoais)."""
    campos: dict[str, str] = {}
    for rotulo, td in zip(cab, celulas(tr), strict=False):
        v = valor(td.get_text(" "))
        if rotulo and v and not _PESSOAIS_RE.match(norm(rotulo)):
            campos.setdefault(rotulo, v)
    return campos


def ler_tabela(tabela: Tag) -> tuple[list[tuple[Tag, dict[str, str]]], list[str]]:
    """Linhas de dados (``tr``, campos) de uma ``table.listagem`` e as mensagens de linha
    única ("Usuário atual não possui certificados pendentes de impressão.")."""
    cab: list[str] = []
    linhas: list[tuple[Tag, dict[str, str]]] = []
    msgs: list[str] = []
    for tr in linhas_da_tabela(tabela):
        cels = celulas(tr)
        if not cels:
            continue
        if eh_linha_cabecalho(tr):
            cab = cabecalho(cels)
            continue
        if len(cels) == 1:
            if (t := valor(cels[0].get_text(" "))) and t not in msgs:
                msgs.append(t)
            continue
        if campos := campos_da_linha(cab, tr):
            linhas.append((tr, campos))
    return linhas, msgs


def tabela_com(soup: BeautifulSoup, padrao: str) -> Tag | None:
    """Primeira ``table.listagem`` cujo cabeçalho ou legenda casa com ``padrao``."""
    rx = re.compile(padrao)
    for tabela in soup.select("table.listagem"):
        cap = tabela.find("caption")
        textos = [norm(cap.get_text(" ")) if cap else ""]
        textos += [norm(th.get_text(" ")) for th in tabela.find_all("th")]
        if any(rx.search(t) for t in textos):
            return tabela
    return None


def preencher(obj: Any, campos: dict[str, str], regras: list[tuple[str, str]]) -> None:
    """Copia ``campos`` para atributos de ``obj`` pelo rótulo normalizado (regex)."""
    for rotulo, v in campos.items():
        r = norm(rotulo)
        for attr, rx in regras:
            if getattr(obj, attr, None) is None and re.search(rx, r):
                setattr(obj, attr, v)
                break


def pares_rotulo_valor(html: str | BeautifulSoup) -> dict[str, str]:
    """Pares "Rótulo:" → valor das tabelas de visualização (depois do breadcrumb), sem dados
    pessoais do estudante."""
    soup = _soup(html)
    h2 = breadcrumb(soup)
    trs = h2.find_all_next("tr") if h2 is not None else soup.find_all("tr")
    out: dict[str, str] = {}
    for tr in trs:
        if tr.find("tr") is not None:
            continue
        cels = celulas(tr)
        for i, c in enumerate(cels[:-1]):
            rotulo = clean(c.get_text(" "))
            if not rotulo.endswith(":"):
                continue
            rotulo = rotulo.rstrip(":").strip()
            v = valor(cels[i + 1].get_text(" "))
            if rotulo and v and not _PESSOAIS_RE.match(norm(rotulo)):
                out.setdefault(rotulo, v)
    return out


def tipo_vinculo(vinculo: str | None) -> str | None:
    """ "BOLSISTA" -> "bolsista"; "NÃO REMUNERADO"/"VOLUNTÁRIO" -> "voluntário"."""
    v = norm(vinculo)
    if "bolsist" in v or v == "remunerado":
        return "bolsista"
    if "nao remunerad" in v or "volunt" in v:
        return "voluntário"
    return None


def _erro_layout(pagina: str, msgs: list[str]) -> SigaaError:
    if msgs:
        return SigaaError(f"{pagina}: " + " | ".join(msgs))
    return SigaaError(f"Página '{pagina}' em formato inesperado (o layout do SIGAA mudou?).")


# --------------------------------------------------------------------------- modelos


@dataclass
class ProjetoMonitoria:
    """Uma linha do resultado de *Consultar Projetos*."""

    titulo: str | None = None
    ano: str | None = None
    tipo: str | None = None
    situacao: str | None = None
    coordenador: str | None = None
    unidade: str | None = None
    edital: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class MeuProjetoMonitoria:
    """Projeto em que o estudante é (ou foi convocado para ser) monitor."""

    projeto: str | None = None
    vinculo: str | None = None  # como o SIGAA mostra (ex.: "BOLSISTA", "NÃO REMUNERADO")
    tipo: str | None = None  # "bolsista" | "voluntário"
    situacao: str | None = None
    data_convocacao: str | None = None
    componente: str | None = None
    orientador: str | None = None
    periodo: str | None = None
    acoes_no_sigaa: list[str] = field(default_factory=list)
    campos: dict[str, str] = field(default_factory=dict)
    detalhes: dict[str, str] = field(default_factory=dict)


@dataclass
class RelatorioMonitoria:
    tipo: str | None = None
    data_cadastro: str | None = None
    data_envio: str | None = None
    situacao: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class ProjetoComRelatorios:
    projeto: str | None = None
    situacao: str | None = None
    relatorios: list[RelatorioMonitoria] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ResultadoSelecao:
    """Uma seleção de monitoria de que o estudante participou."""

    projeto: str | None = None
    titulo_prova: str | None = None
    data_prova: str | None = None
    unidade: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class DocumentoMonitoria:
    """Declaração ou certificado que pode ser emitido (``baixar_certificado_monitoria``)."""

    item: int
    origem: str  # "projeto" (Certificados de Projetos) | "sid" (Certificados do SID/EIPE)
    documento: str  # "declaracao" | "certificado"
    projeto: str | None = None
    tipo_projeto: str | None = None
    vinculo: str | None = None
    situacao: str | None = None
    inicio: str | None = None
    fim: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class CertificadoBaixado:
    item: int
    documento: str
    origem: str
    projeto: str | None
    caminho: str
    tamanho: int
    mime: str
    autenticacao: Autenticacao | None = None


# --------------------------------------------------------------------------- parsers

_REGRAS_PROJETO = [
    ("titulo", r"^(titulo|projeto)"),
    ("ano", r"^ano"),
    ("tipo", r"^tipo"),
    ("situacao", r"^situa"),
    ("coordenador", r"coordena|orientador|servidor|docente"),
    ("unidade", r"unidade|centro|departamento"),
    ("edital", r"edital"),
]


def parse_projetos(html: str) -> tuple[list[ProjetoMonitoria], list[str]]:
    """Resultado de *Monitoria > Consultar Projetos* (``consultar_projeto.jsf``).

    Sem resultado, o SIGAA mostra "Ops! Não foram encontrados resultados..." e "Nenhum
    Projeto localizado": lista vazia + mensagens.
    """
    soup = soup_of(html)
    msgs = mensagens(soup)
    tabela = tabela_com(soup, r"^(titulo|projeto)|projetos? encontrad")
    if tabela is None:
        if soup.find("form", id="formBusca") is not None or msgs:
            return [], msgs
        raise _erro_layout("Consultar Projetos", msgs)
    linhas, extras = ler_tabela(tabela)
    out: list[ProjetoMonitoria] = []
    for _, campos in linhas:
        p = ProjetoMonitoria(campos=campos)
        preencher(p, campos, _REGRAS_PROJETO)
        out.append(p)
    return out, msgs + [m for m in extras if m not in msgs]


_REGRAS_MEU_PROJETO = [
    ("projeto", r"^(titulo|projeto)"),
    ("vinculo", r"vinculo"),
    ("situacao", r"^situa"),
    ("data_convocacao", r"convoca"),
    ("componente", r"componente|disciplina"),
    ("orientador", r"orientador|coordenador"),
    ("periodo", r"periodo|vigencia"),
]


def parse_meus_projetos(html: str) -> tuple[list[tuple[MeuProjetoMonitoria, Tag]], list[str]]:
    """*Monitoria > Meus Projetos de Monitoria* (``meus_projetos.jsf``): tabela "Projetos de
    Monitoria Encontrados" (Título, Vínculo, Situação, Data de Convocação + ícones). Vazio:
    "Você não participa de projetos de monitoria." Devolve cada projeto com a sua ``tr``."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    tabela = tabela_com(soup, r"^(titulo|projeto)|projetos de monitoria")
    if tabela is None:
        if msgs:
            return [], msgs
        raise _erro_layout("Meus Projetos de Monitoria", msgs)
    legenda = rotulos_legenda(soup)
    linhas, extras = ler_tabela(tabela)
    out = []
    for tr, campos in linhas:
        p = MeuProjetoMonitoria(campos=campos, acoes_no_sigaa=acoes_da_linha(tr, legenda))
        preencher(p, campos, _REGRAS_MEU_PROJETO)
        p.tipo = tipo_vinculo(p.vinculo)
        out.append((p, tr))
    return out, msgs + [m for m in extras if m not in msgs]


def _rotulo(pares: dict[str, str], padrao: str) -> str | None:
    return next((v for k, v in pares.items() if re.search(padrao, norm(k))), None)


def aplicar_detalhes(p: MeuProjetoMonitoria, html: str) -> None:
    """Completa o projeto com a página "Visualizar Monitoria" (orientador, componente,
    período...), sem dados pessoais do estudante."""
    p.detalhes = pares_rotulo_valor(html)
    preencher(p, p.detalhes, _REGRAS_MEU_PROJETO)
    if p.periodo is None:
        ini = _rotulo(p.detalhes, r"inicio")
        fim = _rotulo(p.detalhes, r"\bfim\b|termino")
        if ini or fim:
            p.periodo = f"{ini or '?'} a {fim or '?'}"
    if p.tipo is None:
        p.tipo = tipo_vinculo(p.vinculo)


_REGRAS_RELATORIO = [
    ("tipo", r"^tipo"),
    ("data_cadastro", r"cadastro"),
    ("data_envio", r"envio"),
    ("situacao", r"^situa"),
]


def parse_relatorios(html: str) -> tuple[list[ProjetoComRelatorios], list[str]]:
    """*Monitoria > Meus Relatórios* (``RelatorioMonitor/lista.jsf``): tabela "Lista de
    Projetos do Monitor" com uma linha por projeto (título, situação, ícones de cadastro),
    seguida do subcabeçalho "Tipo de Relatório | Data do Cadastro | Data do Envio |
    Situação" e dos relatórios (ou "Não há relatórios cadastrados para este projeto").
    Vazio: "O usuário atual não é Monitor Projetos Ativos."."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    tabela = tabela_com(soup, r"projetos do monitor|tipo de relatorio")
    if tabela is None:
        if msgs:
            return [], msgs
        raise _erro_layout("Meus Relatórios (Monitoria)", msgs)
    linhas = [tr for tr in linhas_da_tabela(tabela) if celulas(tr)]
    eh_cab = ["tipo de relatorio" in norm(tr.get_text(" ")) for tr in linhas]
    out: list[ProjetoComRelatorios] = []
    atual: ProjetoComRelatorios | None = None
    cab: list[str] = []
    for i, tr in enumerate(linhas):
        cels = celulas(tr)
        if eh_cab[i]:
            cab = cabecalho(cels)
            continue
        if i + 1 < len(linhas) and eh_cab[i + 1]:
            textos = [v for c in cels if (v := valor(c.get_text(" ")))]
            atual = ProjetoComRelatorios(
                projeto=textos[0] if textos else None,
                situacao=textos[1] if len(textos) > 1 else None,
            )
            out.append(atual)
            continue
        if len(cels) == 1 or not cab or atual is None:
            if t := valor(tr.get_text(" ")):
                destino = atual.mensagens if atual is not None else msgs
                if t not in destino:
                    destino.append(t)
            continue
        if campos := campos_da_linha(cab, tr):
            r = RelatorioMonitoria(campos=campos)
            preencher(r, campos, _REGRAS_RELATORIO)
            atual.relatorios.append(r)
    return out, msgs


_REGRAS_RESULTADO = [
    ("data_prova", r"^data"),
    ("titulo_prova", r"^titulo|prova"),
    ("projeto", r"^projeto"),
    ("unidade", r"unidade|centro|departamento"),
]


def parse_resultado_selecao(html: str) -> tuple[list[ResultadoSelecao], list[str]]:
    """*Monitoria > Visualizar Resultado da Seleção*: tabela "Projetos de Monitoria
    Encontrados" (Data da Prova, Título da prova, Projeto, Unidade + ícones). Sem
    participação: volta ao portal com "Ops! Você não participou de nenhum processo de
    seleção de monitoria..."."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    tabela = tabela_com(soup, r"prova|projetos de monitoria")
    if tabela is None:
        if msgs:
            return [], msgs
        raise _erro_layout("Visualizar Resultado da Seleção", msgs)
    linhas, extras = ler_tabela(tabela)
    out = []
    for _, campos in linhas:
        r = ResultadoSelecao(campos=campos)
        preencher(r, campos, _REGRAS_RESULTADO)
        out.append(r)
    return out, msgs + [m for m in extras if m not in msgs]


_REGRAS_CERTIFICADO = [
    ("projeto", r"^projeto"),
    ("tipo_projeto", r"^tipo"),
    ("vinculo", r"vinculo"),
    ("situacao", r"^situa"),
    ("inicio", r"^inicio"),
    ("fim", r"^fim"),
]
#: documento -> rótulo do ícone que o emite.
_ICONES_DOCUMENTO = (("declaracao", r"emitir declara"), ("certificado", r"emitir certificado"))


def parse_certificados(
    html: str, origem: str, primeiro_item: int = 1
) -> tuple[list[tuple[DocumentoMonitoria, Tag]], list[str], int]:
    """Listas de *Meus Certificados* (Certificados de Projetos: Projeto de Monitoria, Tipo
    de Projeto, Vínculo, Situação, Início, Fim; Certificados do SID: Participou, Apresentou,
    Curso). Cada ícone "Emitir Declaração"/"Emitir Certificado" vira um documento numerado
    (``item``). Devolve (documentos com o link, mensagens, participações sem documento)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs, 0
    tabela = tabela_com(soup, r"projeto de monitoria|participou|participa[cç]")
    if tabela is None:
        if msgs:
            return [], msgs, 0
        raise _erro_layout("Meus Certificados (Monitoria)", msgs)
    legenda = rotulos_legenda(soup)
    linhas, extras = ler_tabela(tabela)
    out: list[tuple[DocumentoMonitoria, Tag]] = []
    sem_documento = 0
    item = primeiro_item
    for tr, campos in linhas:
        achou = False
        for documento, rx in _ICONES_DOCUMENTO:
            a = link_icone(tr, rx, legenda)
            if a is None:
                continue
            d = DocumentoMonitoria(item=item, origem=origem, documento=documento, campos=campos)
            preencher(d, campos, _REGRAS_CERTIFICADO)
            out.append((d, a))
            item += 1
            achou = True
        sem_documento += 0 if achou else 1
    return out, msgs + [m for m in extras if m not in msgs], sem_documento


# --------------------------------------------------------------------------- navegação

URL_MEUS_PROJETOS = "/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf"
CAMINHO_CONSULTAR = ("Monitoria", "Consultar Projetos")
CAMINHO_MEUS_PROJETOS = ("Monitoria", "Meus Projetos de Monitoria")
CAMINHO_RELATORIOS = ("Monitoria", "Meus Relatórios")
CAMINHO_RESULTADO = ("Monitoria", "Visualizar Resultado da Seleção")
CAMINHO_CERT_PROJETOS = ("Monitoria", "Meus Certificados", "Certificados de Projetos")
CAMINHO_CERT_SID = ("Monitoria", "Meus Certificados", "Certificados do SID")

#: Código de componente curricular (ex.: DIN00059): a busca usa o campo "Código".
CODIGO_RE = re.compile(r"^[A-Za-z]{2,6}\d{2,6}[A-Za-z]?$")
#: Máximo de projetos devolvidos pela busca e de detalhes abertos em "Meus Projetos".
LIMITE_PROJETOS = 50
LIMITE_DETALHES = 5
TIMEOUT_BUSCA = 90


def _campo_texto_da_linha(form: Tag, checkbox: str) -> str:
    """Nome do ``input`` de texto na mesma linha do checkbox que o habilita (os nomes têm
    ids ``j_id_jsp_*``, que mudam por versão)."""
    cb = form.find("input", attrs={"name": checkbox})
    tr = cb.find_parent("tr") if cb is not None else None
    campo = tr.find("input", attrs={"type": "text", "name": True}) if tr is not None else None
    if campo is None:
        raise SigaaError(f"Campo '{checkbox}' do formulário de busca não encontrado.")
    return campo["name"]


def submissao_busca(
    pagina: httpx.Response, termo: str | None, ano: int | None
) -> jsf.FormSubmission:
    """Monta a busca de *Consultar Projetos*: ``termo`` no título (ou no código do
    componente, se parecer um código) e ``ano``; sem nenhum dos dois, o ano atual (valor
    padrão do formulário)."""
    soup = soup_of(pagina.text)
    try:
        form = jsf.find_form(soup, "formBusca")
    except jsf.JsfError as e:
        raise _erro_layout("Consultar Projetos", mensagens(soup)) from e
    data = jsf.form_fields(form)
    termo = clean(termo) or None
    if termo and CODIGO_RE.match(termo) and form.find("input", attrs={"name": "formBusca:codigo"}):
        data["formBusca:selectBuscaComponente"] = "on"
        data["formBusca:codigo"] = termo.upper()
    elif termo:
        data["formBusca:selectBuscaTitulo"] = "on"
        data[_campo_texto_da_linha(form, "formBusca:selectBuscaTitulo")] = termo
    if ano is not None or not termo:
        nome = _campo_texto_da_linha(form, "formBusca:selectBuscaAno")
        data["formBusca:selectBuscaAno"] = "on"
        data[nome] = str(ano) if ano is not None else (data.get(nome) or str(date.today().year))
    botao = next(
        (
            b
            for b in form.find_all("input", attrs={"type": "submit"})
            if norm(b.get("value")) == "buscar" and b.get("name")
        ),
        None,
    )
    if botao is None:
        raise SigaaError("Botão 'Buscar' do formulário de projetos não encontrado.")
    data[botao["name"]] = botao.get("value", "Buscar")
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=data)


async def buscar_projetos(
    client: SigaaClient, termo: str | None = None, ano: int | None = None
) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await abrir_menu(nav, portal, CAMINHO_CONSULTAR)
        if eh_portal(pagina.text):
            raise _erro_layout("Consultar Projetos", mensagens(pagina.text))
        r = await nav.enviar(submissao_busca(pagina, termo, ano), timeout=TIMEOUT_BUSCA)
    projetos, msgs = parse_projetos(r.text)
    total = len(projetos)
    return {
        "total": total,
        "projetos": to_dict(projetos[:LIMITE_PROJETOS]),
        "truncado": total > LIMITE_PROJETOS,
        "mensagens": msgs,
    }


async def html_meus_projetos(nav: Navegador) -> httpx.Response:
    """GET direto (o item do menu é um link GET); se o SIGAA mudar, usa o menu."""
    r = await nav.get(URL_MEUS_PROJETOS)
    if breadcrumb(r.text) is None and not eh_portal(r.text):
        portal = await nav.portal()
        r = await abrir_menu(nav, portal, CAMINHO_MEUS_PROJETOS)
    return r


async def buscar_meus_projetos(client: SigaaClient, detalhar: bool = True) -> dict[str, Any]:
    observacoes: list[str] = []
    async with client.navegar() as nav:
        lista = await html_meus_projetos(nav)
        itens, msgs = parse_meus_projetos(lista.text)
        legenda = rotulos_legenda(lista.text)
        if detalhar:
            for i, (p, tr) in enumerate(itens):
                a = link_icone(tr, r"visualizar monitoria", legenda)
                if a is None:
                    continue
                if i >= LIMITE_DETALHES:
                    observacoes.append(
                        f"Detalhes abertos só para os {LIMITE_DETALHES} primeiros projetos."
                    )
                    break
                try:
                    det = await nav.clicar_link(lista, a)
                except SigaaError as e:
                    observacoes.append(f"Detalhes de '{p.projeto}' indisponíveis: {e}")
                    break
                if breadcrumb(det.text) is None:
                    observacoes.append(f"Detalhes de '{p.projeto}' indisponíveis.")
                    break
                aplicar_detalhes(p, det.text)
    projetos = [p for p, _ in itens]
    out: dict[str, Any] = {
        "total": len(projetos),
        "projetos": to_dict(projetos),
        "mensagens": msgs,
    }
    if observacoes:
        out["observacoes"] = observacoes
    return out


async def _abrir_pelo_portal(nav: Navegador, caminho: tuple[str, ...]) -> httpx.Response:
    portal = await nav.portal()
    return await abrir_menu(nav, portal, caminho)


async def buscar_relatorios(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        r = await _abrir_pelo_portal(nav, CAMINHO_RELATORIOS)
    projetos, msgs = parse_relatorios(r.text)
    return {"total": len(projetos), "projetos": to_dict(projetos), "mensagens": msgs}


async def buscar_resultado_selecao(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        r = await _abrir_pelo_portal(nav, CAMINHO_RESULTADO)
    selecoes, msgs = parse_resultado_selecao(r.text)
    return {"total": len(selecoes), "selecoes": to_dict(selecoes), "mensagens": msgs}


@dataclass
class _ListaCertificados:
    origem: str
    pagina: httpx.Response
    itens: list[tuple[DocumentoMonitoria, Tag]]
    mensagens: list[str]
    sem_documento: int


async def _listas_certificados(
    nav: Navegador, ate_item: int | None = None
) -> list[_ListaCertificados]:
    """Abre Certificados de Projetos e, se preciso, Certificados do SID (numeração contínua).
    Com ``ate_item``, para assim que a lista que contém o item for aberta."""
    listas: list[_ListaCertificados] = []
    proximo = 1
    for origem, caminho in (("projeto", CAMINHO_CERT_PROJETOS), ("sid", CAMINHO_CERT_SID)):
        pagina = await _abrir_pelo_portal(nav, caminho)
        itens, msgs, sem = parse_certificados(pagina.text, origem, proximo)
        listas.append(_ListaCertificados(origem, pagina, itens, msgs, sem))
        proximo += len(itens)
        if ate_item is not None and ate_item < proximo:
            break
    return listas


async def buscar_certificados(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        listas = await _listas_certificados(nav)
    docs = [d for lista in listas for d, _ in lista.itens]
    return {
        "total": len(docs),
        "documentos": to_dict(docs),
        "participacoes_sem_documento": sum(lista.sem_documento for lista in listas),
        "mensagens": {lista.origem: lista.mensagens for lista in listas},
        "observacao": (
            "Use baixar_certificado_monitoria(item) para salvar um destes documentos."
            if docs
            else "Nenhuma declaração ou certificado de monitoria disponível para emissão."
        ),
    }


def _pagina_com_erro(r: httpx.Response) -> bool:
    """O SIGAA voltou ao portal ou a uma página interna com mensagem, em vez do documento?"""
    if not eh_html(r) or not (eh_portal(r.text) or breadcrumb(r.text) is not None):
        return False
    return bool(mensagens(r.text)) and soup_of(r.text).select_one("#autenticacao") is None


async def baixar_certificado(
    client: SigaaClient, item: int, pasta: str | None = None
) -> CertificadoBaixado:
    """Emite o documento ``item`` de ``certificados_monitoria`` e salva em ``pasta`` (ou
    ``SIGAA_DOWNLOAD_DIR/monitoria``), sem sobrescrever."""
    if item < 1:
        raise SigaaError("Item inválido: use o número mostrado por certificados_monitoria.")
    async with client.navegar() as nav:
        listas = await _listas_certificados(nav, ate_item=item)
        alvo = next(
            ((lista, d, a) for lista in listas for d, a in lista.itens if d.item == item), None
        )
        if alvo is None:
            total = sum(len(lista.itens) for lista in listas)
            raise SigaaError(
                f"Documento {item} não encontrado ({total} disponível(is)). Use "
                "certificados_monitoria para ver os itens."
            )
        lista, doc, link = alvo
        rotulo = "a declaração" if doc.documento == "declaracao" else "o certificado"
        r = await nav.clicar_link(lista.pagina, link)
        if _pagina_com_erro(r):
            raise SigaaError(f"O SIGAA não emitiu {rotulo}: " + " | ".join(mensagens(r.text)))
        r = await _resolver_documento(nav, r, rotulo)
    mime = mime_de(r)
    ext = extensao_de(r, mime)
    conteudo = r.content
    autenticacao = None
    if mime == "text/html":
        autenticacao = parse_autenticacao(r.text)
        url = httpx.URL(str(r.url))
        conteudo = _html_autonomo(conteudo, f"{url.scheme}://{url.host}/", r.charset_encoding)
    base = sanitizar_nome((doc.projeto or doc.origem)[:60], doc.origem)
    nome = f"{doc.documento}_monitoria_{base}_{date.today():%Y-%m-%d}{ext}"
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "monitoria"), nome, conteudo)
    return CertificadoBaixado(
        item=item,
        documento=doc.documento,
        origem=doc.origem,
        projeto=doc.projeto,
        caminho=str(caminho),
        tamanho=len(conteudo),
        mime=mime,
        autenticacao=autenticacao,
    )


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def projetos_monitoria(
    termo: str | None = None, ano: int | None = None, atualizar: bool = False
) -> Any:
    """Busca projetos de monitoria/ensino da instituição (Monitoria > Consultar Projetos).

    Retorna ``total``, ``projetos`` (título, ano, tipo, situação, coordenador, unidade,
    edital e todas as colunas em ``campos``; no máximo 50) e ``mensagens`` do SIGAA (ex.:
    "Não foram encontrados resultados para a busca com estes parâmetros."). Só envia o
    formulário de busca; não inscreve em nada.

    Args:
        termo: parte do título do projeto ou código de componente curricular (ex.:
            DIN00059). Sem termo, busca os projetos do ano (padrão: ano atual).
        ano: ano do projeto (ex.: 2025). Padrão: sem filtro de ano quando há termo.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_projetos(get_client(), termo, ano)

    chave = f"monitoria:projetos:{norm(termo)}:{ano or ''}"
    return await cached(chave, f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def meus_projetos_monitoria(atualizar: bool = False) -> Any:
    """Projetos de monitoria em que o estudante é monitor (Monitoria > Meus Projetos de
    Monitoria), com os detalhes de "Visualizar Monitoria".

    Retorna ``projetos`` com projeto, vínculo (como o SIGAA mostra), ``tipo`` ("bolsista" ou
    "voluntário"), situação (ex.: "ASSUMIU MONITORIA"), data de convocação, componente,
    orientador, período, ``acoes_no_sigaa`` (ícones disponíveis, ex.: "Aceitar ou Recusar
    Monitoria": essas ações só podem ser feitas pelo próprio estudante no SIGAA) e
    ``detalhes``. Lista vazia + ``mensagens`` (ex.: "Você não participa de projetos de
    monitoria.") quando não há projetos. Não aceita, recusa nem altera nada.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_meus_projetos(get_client())

    return await cached("monitoria:meus", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def relatorios_monitoria(atualizar: bool = False) -> Any:
    """Relatórios de monitoria do estudante (Monitoria > Meus Relatórios), só para consulta.

    Retorna ``projetos`` (projeto, situação) com os ``relatorios`` de cada um (tipo, data do
    cadastro, data do envio, situação) e ``mensagens`` (ex.: "O usuário atual não é Monitor
    Projetos Ativos."). Não cadastra, altera nem envia relatórios.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_relatorios(get_client())

    return await cached("monitoria:relatorios", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def resultado_selecao_monitoria(atualizar: bool = False) -> Any:
    """Seleções de monitoria de que o estudante participou (Monitoria > Visualizar Resultado
    da Seleção): projeto, título e data da prova, unidade.

    Sem participação, devolve lista vazia e a mensagem do SIGAA ("Você não participou de
    nenhum processo de seleção de monitoria..."). O resultado detalhado (classificação de
    todos os candidatos) não é devolvido: confira no SIGAA.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_resultado_selecao(get_client())

    return await cached("monitoria:resultado", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def certificados_monitoria(atualizar: bool = False) -> Any:
    """Declarações e certificados de monitoria disponíveis para emissão (Monitoria > Meus
    Certificados > Certificados de Projetos e Certificados do SID/EIPE).

    Retorna ``documentos`` numerados (``item``) com origem ("projeto" ou "sid"), documento
    ("declaracao" ou "certificado"), projeto, tipo de projeto, vínculo, situação, início e
    fim; ``mensagens`` de cada lista (ex.: "Usuário atual não possui certificados pendentes
    de impressão."). Para salvar um deles: ``baixar_certificado_monitoria(item)``.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_certificados(get_client())

    return await cached("monitoria:certificados", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_certificado_monitoria(item: int, pasta: str | None = None) -> Any:
    """Emite uma declaração/certificado de monitoria e salva localmente (PDF ou HTML
    imprimível, conforme o SIGAA entregar).

    Retorna caminho, tamanho (bytes), mime e, se houver, os dados de autenticação (código de
    verificação). Nunca sobrescreve arquivos (acrescenta (1), (2)...).

    Args:
        item: número do documento em ``certificados_monitoria``.
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/monitoria``
            (``~/Downloads/sigaa/monitoria``).
    """
    return to_dict(await baixar_certificado(get_client(), item, pasta))
