"""Extensão: ações, planos de trabalho, relatórios, resultados e certificados (consulta).

Origem: menu *Extensão* do portal do discente (links ``jsfcljs`` localizados pelo texto
dentro da seção "Extensão", porque "Meus Planos de Trabalho" e "Meus Relatórios" se repetem
em outras seções). Mapeamento em ``docs/features/extensao.md``.

* Consultar Ações → ``form#formBuscaAtividade`` (busca, somente leitura) → ``table#listagem``;
* Minhas Ações como Membro da Equipe, Meus Planos de Trabalho, Meus Relatórios →
  ``table.listagem`` simples;
* Visualizar Resultados das Inscrições → sem dados, volta ao portal com "Ops! ...";
* Certificados e Declarações → três ``table.listagem`` (membro da equipe, público-alvo,
  discente) em que cada participação tem um ``td.subFormulario`` com o título da ação.

A lista de certificados não mostra a carga horária: para membro da equipe ela está em
"Visualizar" (campo "CH Total"); para público-alvo, só no PDF do certificado. A tela
"Visualizar" do público-alvo traz CPF, endereço, telefone e e-mail do estudante e **nunca**
é aberta aqui. Do PDF só a carga horária é extraída.

Somente leitura: nunca clica em inscrição on-line nem em cadastrar/enviar/editar relatórios.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import eh_html, eh_pdf, pasta_destino, salvar_sem_sobrescrever
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

# --------------------------------------------------------------------------- modelos


@dataclass
class AcaoExtensao:
    """Linha do resultado de "Consultar Ações"."""

    codigo: str | None
    titulo: str
    coordenador: str | None = None
    unidade: str | None = None
    situacao: str | None = None
    dimensao: str | None = None


@dataclass
class MinhaAcao:
    """Ação em que o estudante é membro da equipe. ``funcao``, ``categoria``, ``inicio`` e
    ``fim`` vêm da lista de certificados (a página "Minhas Ações" só tem código, título e
    data de cadastro); ``documento_disponivel`` diz se já há certificado (participação
    finalizada) ou só declaração (participação ativa)."""

    codigo: str | None
    titulo: str
    data_cadastro: str | None = None
    funcao: str | None = None
    categoria: str | None = None
    inicio: str | None = None
    fim: str | None = None
    documento_disponivel: str | None = None


@dataclass
class PlanoTrabalho:
    acao: str
    vinculo: str | None = None
    inicio: str | None = None
    fim: str | None = None
    situacao: str | None = None


@dataclass
class RelatorioExtensao:
    acao: str
    data_envio: str | None = None
    parecer: str | None = None


@dataclass
class Certificado:
    """Participação listada em "Certificados e Declarações".

    ``tipo_participacao``: ``membro_equipe``, ``publico_alvo`` ou ``discente``.
    ``funcao``: função na equipe, tipo de participação (ex.: OUVINTE) ou vínculo.
    ``documentos``: ``certificado`` e/ou ``declaracao`` disponíveis para emissão.
    """

    numero: int
    tipo_participacao: str
    acao: str
    codigo: str | None = None
    ano: str | None = None
    subatividade: str | None = None
    categoria: str | None = None
    funcao: str | None = None
    inicio: str | None = None
    fim: str | None = None
    data_cadastro: str | None = None
    frequencia: str | None = None
    situacao: str | None = None
    documentos: list[str] = field(default_factory=list)
    carga_horaria: int | float | None = None
    carga_horaria_origem: str | None = None
    observacao: str | None = None


@dataclass
class CertificadoBaixado:
    numero: int
    acao: str
    codigo: str | None
    tipo_participacao: str
    documento: str
    caminho: str
    tamanho: int
    mime: str
    carga_horaria: int | float | None = None


# --------------------------------------------------------------------------- utilitários

#: Links que nunca são clicados por este módulo (inscrição, relatórios, cadastros).
_PROIBIDO = re.compile(
    r"inscri[çc][ãa]o\s+on-?line|inscrever|enviar|cadastrar|submeter|cancelar|remover|"
    r"excluir|editar|alterar",
    re.IGNORECASE,
)
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
#: Colunas com dados pessoais do próprio estudante (nome, CPF...): nunca devolvidas.
_COLUNA_PESSOAL = re.compile(
    r"^(membro projeto|membro|participante|nome|discente|cpf|e-?mail|telefone|celular|"
    r"endereco|rua|bairro|cep|matricula)\b"
)
_CODIGO_RE = re.compile(r"^[A-Z]{2}[\dx]{3}-\d{4}$")

MENU_CERTIFICADOS = "Certificados e Declarações"


def _norm(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def _vazio(v: str | None) -> str | None:
    v = clean(v)
    return None if v in {"", "-", "--"} else v


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA: as de ``extract_messages`` e também os itens dos alertas do
    portal beta ("Ops!" com ``ul`` sem classe, que o núcleo ainda não lê) e o aviso em
    vermelho de tabela vazia ("Usuário atual não participa...")."""
    soup = soup_of(html) if isinstance(html, str) else html
    out = list(extract_messages(soup))

    def add(t: str) -> None:
        if t and not _GLOBAL_RE.search(t) and not any(t in m for m in out):
            out.append(t)

    for div in soup.select("#painel-mensagens div.alert"):
        if "alert-warning" in (div.get("class") or []):
            continue
        for li in div.find_all("li"):
            add(clean(li.get_text(" ")))
    for tabela in soup.select("table.listagem"):
        for tr in tabela.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if (
                len(tds) == 1
                and int(tds[0].get("colspan") or 1) > 1
                and "subFormulario" not in (tds[0].get("class") or [])
                and tds[0].find("a") is None
            ):
                add(clean(tds[0].get_text(" ")))
    return out


def link_menu_extensao(html: str | BeautifulSoup, texto: str) -> Tag | None:
    """Link ``jsfcljs`` ``texto`` dentro da seção "Extensão" do menu do portal."""
    soup = soup_of(html) if isinstance(html, str) else html
    alvo = _norm(texto)
    for li in soup.find_all("li"):
        rotulo = li.find("a", recursive=False) or li.find("span", recursive=False)
        if rotulo is None or _norm(rotulo.get_text(" ")) != "extensao":
            continue
        for a in li.find_all("a"):
            if _norm(a.get_text(" ")) == alvo and "jsfcljs" in (a.get("onclick") or ""):
                return a
    return None


def eh_portal(html: str | BeautifulSoup) -> bool:
    """O SIGAA voltou para o portal (acontece quando não há dados)?"""
    return link_menu_extensao(html, "Consultar Ações") is not None


def _cabecalho(tabela: Tag) -> list[str]:
    tr = tabela.select_one("thead tr")
    if tr is None:
        tr = next((t for t in tabela.find_all("tr") if t.find("th", recursive=False)), None)
    cab: list[str] = []
    for c in tr.find_all(["th", "td"], recursive=False) if tr is not None else []:
        cab += [clean(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


def linhas_listagem(tabela: Tag) -> list[tuple[dict[str, str], list[Tag]]]:
    """Linhas de uma ``table.listagem`` simples: ``({rótulo: texto}, células)``.

    Colunas sem rótulo (ícones) e colunas pessoais ficam de fora do dicionário; linhas com
    uma única célula (aviso de lista vazia) são ignoradas (``mensagens`` as lê).
    """
    cab = _cabecalho(tabela)
    out: list[tuple[dict[str, str], list[Tag]]] = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is not tabela or tr.find_parent("thead") is not None:
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2:
            continue
        campos: dict[str, str] = {}
        for rotulo, td in zip(cab, tds, strict=False):
            if rotulo and not _COLUNA_PESSOAL.match(_norm(rotulo)):
                campos.setdefault(rotulo, clean(td.get_text(" ")))
        if any(campos.values()):  # linha vazia (só ícones) não é item
            out.append((campos, tds))
    return out


def _campo(campos: dict[str, str], *prefixos: str) -> str | None:
    for rotulo, valor in campos.items():
        if _norm(rotulo).startswith(prefixos):
            return _vazio(valor)
    return None


def _tabelas(soup: BeautifulSoup) -> list[Tag]:
    return [t for t in soup.select("table.listagem") if t.find_parent("table") is None]


def _sem_lista(soup: BeautifulSoup, pagina: str) -> list[str]:
    """Página sem a tabela esperada: devolve as mensagens do SIGAA ou acusa mudança de
    layout."""
    if msgs := mensagens(soup):
        return msgs
    raise SigaaError(f"Página '{pagina}' sem lista nem mensagem reconhecível (o SIGAA mudou?).")


# --------------------------------------------------------------------------- parsers


def parse_busca_acoes(html: str) -> tuple[list[AcaoExtensao], list[str]]:
    """Resultado de Consultar Ações (``table#listagem``: Código, Título + Coordenador(a),
    Unidade, Situação, Dimensão Acadêmica)."""
    soup = soup_of(html)
    tabela = soup.select_one("table#listagem") or next(
        (t for t in _tabelas(soup) if "titulo" in {_norm(c) for c in _cabecalho(t)}), None
    )
    if tabela is None:
        if soup.select_one("form#formBuscaAtividade") is not None or eh_portal(soup):
            return [], mensagens(soup)
        return [], _sem_lista(soup, "Consultar Ações")
    cab = [_norm(c) for c in _cabecalho(tabela)]
    acoes: list[AcaoExtensao] = []
    for campos, tds in linhas_listagem(tabela):
        coord = None
        titulo = _campo(campos, "titulo") or ""
        if "titulo" in cab and cab.index("titulo") < len(tds):
            td = tds[cab.index("titulo")]
            if (i := td.find("i")) is not None:
                coord = re.sub(
                    r"^coordenador\(a\)\s*:\s*", "", clean(i.get_text(" ")), flags=re.IGNORECASE
                )
                i.extract()
                titulo = clean(td.get_text(" "))
        acoes.append(
            AcaoExtensao(
                codigo=_campo(campos, "codigo"),
                titulo=titulo,
                coordenador=_vazio(coord),
                unidade=_campo(campos, "unidade"),
                situacao=_campo(campos, "situacao"),
                dimensao=_campo(campos, "dimensao"),
            )
        )
    return acoes, mensagens(soup)


def parse_minhas_acoes(html: str) -> tuple[list[MinhaAcao], list[str]]:
    """Minhas Ações como Membro da Equipe (Código, Título, Data Cadastro)."""
    soup = soup_of(html)
    tabelas = _tabelas(soup)
    if not tabelas:
        return [], _sem_lista(soup, "Minhas Ações como Membro da Equipe")
    out = [
        MinhaAcao(
            codigo=_campo(campos, "codigo"),
            titulo=_campo(campos, "titulo") or "",
            data_cadastro=_campo(campos, "data"),
        )
        for t in tabelas
        for campos, _ in linhas_listagem(t)
    ]
    return out, mensagens(soup)


def parse_planos(html: str) -> tuple[list[PlanoTrabalho], list[str]]:
    """Meus Planos de Trabalho (Ação de Extensão, Vínculo, Início, Fim, Situação)."""
    soup = soup_of(html)
    tabelas = _tabelas(soup)
    if not tabelas:
        return [], _sem_lista(soup, "Meus Planos de Trabalho")
    out = [
        PlanoTrabalho(
            acao=_campo(campos, "acao") or "",
            vinculo=_campo(campos, "vinculo"),
            inicio=_campo(campos, "inicio"),
            fim=_campo(campos, "fim"),
            situacao=_campo(campos, "situacao"),
        )
        for t in tabelas
        for campos, _ in linhas_listagem(t)
    ]
    return out, mensagens(soup)


def parse_relatorios(html: str) -> tuple[list[RelatorioExtensao], list[str]]:
    """Meus Relatórios (Ação de Extensão, Data Envio, Parecer); ícones de ação ignorados."""
    soup = soup_of(html)
    tabelas = _tabelas(soup)
    if not tabelas:
        return [], _sem_lista(soup, "Meus Relatórios")
    out = [
        RelatorioExtensao(
            acao=_campo(campos, "acao") or "",
            data_envio=_campo(campos, "data"),
            parecer=_campo(campos, "parecer"),
        )
        for t in tabelas
        for campos, _ in linhas_listagem(t)
    ]
    return out, mensagens(soup)


def parse_resultados(html: str) -> tuple[list[dict[str, str]], list[str]]:
    """Visualizar Resultados das Inscrições. Sem dados o SIGAA volta ao portal com "Ops!";
    com dados, devolve todas as colunas de cada ``table.listagem`` (layout não observado)."""
    soup = soup_of(html)
    if eh_portal(soup):
        return [], mensagens(soup)
    tabelas = _tabelas(soup)
    if not tabelas:
        return [], _sem_lista(soup, "Visualizar Resultados das Inscrições")
    linhas = [
        {k: v for k, v in campos.items() if _vazio(v)}
        for t in tabelas
        for campos, _ in linhas_listagem(t)
    ]
    return [linha for linha in linhas if linha], mensagens(soup)


_TITULO_RE = re.compile(
    r"^(?:(?P<sub>mini atividade|sub-?atividade|atividade)\s*-\s*)?"
    r"(?:(?P<codigo>[A-Z]{2}[\dx]{3}-\d{4})|(?P<ano>\d{4}))\s*-\s*(?P<acao>.+)$",
    re.IGNORECASE,
)


def _titulo_acao(texto: str) -> dict[str, str | None]:
    """ "2026 - TÍTULO", "PJ001-2024 - TÍTULO", "Mini Atividade - EV001-2025 - TÍTULO"."""
    t = clean(texto)
    m = _TITULO_RE.match(t)
    if not m:
        return {"acao": t, "codigo": None, "ano": None, "subatividade": None}
    codigo = m.group("codigo")
    return {
        "acao": clean(m.group("acao")),
        "codigo": codigo.upper() if codigo else None,
        "ano": m.group("ano") or (codigo[-4:] if codigo else None),
        "subatividade": clean(m.group("sub")).title() if m.group("sub") else None,
    }


def _aplicar_titulo(cert: Certificado, texto: str) -> None:
    t = _titulo_acao(texto)
    cert.acao = t["acao"] or ""
    cert.codigo, cert.ano, cert.subatividade = t["codigo"], t["ano"], t["subatividade"]


def _tipo_secao(caption: str) -> str:
    c = _norm(caption)
    if "equipe" in c:
        return "membro_equipe"
    if "publico" in c:
        return "publico_alvo"
    if "discente" in c:
        return "discente"
    return "outro"


#: Links por ícone em cada linha (title do ``<a>``/``<img>``).
_ICONES = {
    "visualizar": re.compile(r"^(visualizar|ver)\b", re.IGNORECASE),
    "certificado": re.compile(r"emitir certificado", re.IGNORECASE),
    "declaracao": re.compile(r"emitir declara", re.IGNORECASE),
}


def _preencher(cert: Certificado, cab: list[str], tds: list[Tag]) -> dict[str, Tag]:
    """Preenche ``cert`` com as células (lendo o cabeçalho) e devolve os links-ícone."""
    for rotulo, td in zip(cab, tds, strict=False):
        r, v = _norm(rotulo), _vazio(td.get_text(" "))
        if not r or v is None or _COLUNA_PESSOAL.match(r):
            continue
        if r.startswith("categoria"):
            cert.categoria = v
        elif r.startswith(("funcao", "participacao", "vinculo")):
            cert.funcao = v
        elif r.startswith("inicio"):
            cert.inicio = v
        elif r.startswith("fim"):
            cert.fim = v
        elif r.startswith("data"):
            cert.data_cadastro = v
        elif r.startswith("frequencia"):
            cert.frequencia = v
        elif r.startswith("situacao"):
            cert.situacao = v
        elif r.startswith("acao") and not cert.acao:
            _aplicar_titulo(cert, v)
    links: dict[str, Tag] = {}
    for td in tds:
        for a in td.find_all("a"):
            if "jsfcljs" not in (a.get("onclick") or ""):
                continue
            rotulo = jsf.titulo_link(a)
            for nome, rx in _ICONES.items():
                if nome not in links and rx.search(rotulo):
                    links[nome] = a
    cert.documentos = [d for d in ("certificado", "declaracao") if d in links]
    return links


def _grupos(tabela: Tag) -> list[tuple[str | None, list[str], list[Tag]]]:
    """``(título da ação, cabeçalhos, células)`` da tabela, lida em ordem de documento."""
    grupos: list[tuple[str | None, list[str], list[Tag]]] = []
    titulo: str | None = None
    cab: list[str] = []
    celulas: list[Tag] = []
    ultimo = ""  # nó anterior: "th", "td" ou "titulo"
    for no in tabela.find_all(["td", "th"]):
        if no.find_parent("table") is not tabela:
            continue
        if no.name == "th":
            if ultimo == "td":  # novo cabeçalho sem título de ação
                grupos.append((titulo, cab, celulas))
                titulo, cab, celulas = None, [], []
            cab.append(clean(no.get_text(" ")))
            ultimo = "th"
        elif "subFormulario" in (no.get("class") or []):
            grupos.append((titulo, cab, celulas))
            titulo, cab, celulas, ultimo = clean(no.get_text(" ")), [], [], "titulo"
        elif int(no.get("colspan") or 1) > 1 and no.find("a") is None:
            continue  # "Usuário atual não participa..." (lido por ``mensagens``)
        else:
            celulas.append(no)
            ultimo = "td"
    grupos.append((titulo, cab, celulas))
    return [(t, c, cel) for t, c, cel in grupos if c and cel]


def certificados_com_links(html: str) -> tuple[list[tuple[Certificado, dict[str, Tag]]], list[str]]:
    """Itens da página "Certificados e Declarações" com os links de cada linha.

    O HTML do SIGAA aninha um ``thead`` (título da ação em ``td.subFormulario`` + ``th``)
    dentro de cada ``tr`` de dados; por isso a tabela é lida em ordem de documento:
    título → cabeçalhos → células, sem depender de como o parser reorganiza as tags.
    """
    soup = soup_of(html)
    tabelas = _tabelas(soup)
    if not tabelas:
        return [], _sem_lista(soup, MENU_CERTIFICADOS)
    itens: list[tuple[Certificado, dict[str, Tag]]] = []
    for tabela in tabelas:
        tipo = _tipo_secao(tabela.caption.get_text(" ") if tabela.caption else "")
        for titulo, cab, celulas in _grupos(tabela):
            for i in range(0, len(celulas), len(cab)):
                cert = Certificado(numero=0, tipo_participacao=tipo, acao="")
                if titulo:
                    _aplicar_titulo(cert, titulo)
                links = _preencher(cert, cab, celulas[i : i + len(cab)])
                if cert.acao or cert.documentos:
                    itens.append((cert, links))
    for n, (cert, _) in enumerate(itens, start=1):
        cert.numero = n
    return itens, mensagens(soup)


def parse_certificados(html: str) -> tuple[list[Certificado], list[str]]:
    itens, msgs = certificados_com_links(html)
    return [c for c, _ in itens], msgs


_NUM_CH = r"(\d+(?:[.,]\d+)?)"


def _numero_ch(texto: str) -> int | float | None:
    try:
        v = float(texto.replace(",", "."))
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def parse_ch_visualizar(html: str) -> int | float | None:
    """Campo "CH Total:" da tela "Visualizar Membro da Equipe" (``table.tabelaRelatorio``).
    Só esse campo é lido."""
    soup = soup_of(html)
    for th in soup.find_all("th"):
        if _norm(th.get_text(" ")).rstrip(":").strip() == "ch total":
            td = th.find_next_sibling("td")
            if td is not None and (m := re.search(_NUM_CH, td.get_text(" "))):
                return _numero_ch(m.group(1))
    return None


def texto_pdf(conteudo: bytes) -> str:
    """Texto do PDF (em memória), com espaços normalizados."""
    from pypdf import PdfReader  # tardio: só quem extrai a CH paga a importação

    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        return clean(" ".join(p.extract_text() or "" for p in leitor.pages))
    except Exception as e:  # pypdf lança vários tipos para PDFs malformados
        raise SigaaError(f"Não foi possível ler o PDF do certificado ({type(e).__name__}).") from e


_CH_PDF = (
    re.compile(
        r"carga\s*hor\s*[áa]\s*ria(?:\s+(?:total|prevista))?\s*(?:de|:|=)?\s*" + _NUM_CH + r"\s*h",
        re.IGNORECASE,
    ),
    re.compile(r"\bcom\s+" + _NUM_CH + r"\s*hora", re.IGNORECASE),
    re.compile(r"\bCH\s*(?:total)?\s*:?\s*" + _NUM_CH + r"\s*h", re.IGNORECASE),
)


#: Membro da equipe: "com 60 hora(s) de atividades desenvolvidas" ou "com carga horária
#: prevista de 40 hora(s) de atividades" (o texto pode citar antes a CH do evento).
_CH_EQUIPE = re.compile(
    r"\b(?:com|de)\s+" + _NUM_CH + r"\s*hora(?:\(s\)|s)?\s+de\s+atividades", re.IGNORECASE
)


def carga_horaria_pdf(texto: str, membro_equipe: bool = False) -> int | float | None:
    """CH no texto do certificado: "com carga horária de 20 hora(s)", "Carga horária: 20
    horas", "carga horária prevista de 40 hora(s)", "com 60 hora(s) de atividades"."""
    for rx in ((_CH_EQUIPE,) if membro_equipe else ()) + _CH_PDF:
        if m := rx.search(texto):
            return _numero_ch(m.group(1))
    return None


# --------------------------------------------------------------------------- navegação


async def abrir_menu(nav: Navegador, texto: str) -> httpx.Response:
    """Portal → Extensão > ``texto`` (recusa links de inscrição/cadastro/envio)."""
    if _PROIBIDO.search(texto):
        raise SigaaError(f"Link de ação recusado (este módulo só consulta): {texto}")
    portal = await nav.portal()
    a = link_menu_extensao(portal.text, texto)
    if a is None:
        raise SigaaError(f"Link 'Extensão > {texto}' não encontrado no portal do discente.")
    return await nav.clicar_link(portal, a)


async def html_menu(client: SigaaClient, texto: str) -> str:
    async with client.navegar() as nav:
        return (await abrir_menu(nav, texto)).text


def _dados_busca(form: Tag, termo: str | None, ano: int | None) -> dict[str, str]:
    """Campos de ``formBuscaAtividade`` como o navegador enviaria, com os filtros marcados.

    Sem termo nem ano, filtra pelo ano já preenchido pelo SIGAA (o atual)."""
    data = jsf.form_fields(form)
    for sel in form.find_all("select"):
        nome = sel.get("name")
        sem_opcao = sel.find("option") is None
        multiplo_vazio = sel.has_attr("multiple") and sel.find("option", selected=True) is None
        if nome and (sem_opcao or multiplo_vazio):
            data.pop(nome, None)  # o navegador não envia select vazio/múltiplo sem seleção
    p = "formBuscaAtividade:"
    termo = clean(termo)
    if termo and _CODIGO_RE.match(termo.upper()):
        data[p + "selectBuscaCodigo"] = "on"
        data[p + "buscaCodigo"] = termo.upper()
    elif termo:
        data[p + "selectBuscaTitulo"] = "on"
        data[p + "buscaTitulo"] = termo
    if ano is not None or not termo:
        data[p + "selectBuscaAno"] = "on"
        if ano is not None:
            data[p + "buscaAno"] = str(ano)
    data[p + "btBuscar"] = "Buscar"
    return data


async def html_busca_acoes(client: SigaaClient, termo: str | None, ano: int | None) -> str:
    """Consultar Ações → preenche a busca (título ou código e/ou ano) → "Buscar"."""
    async with client.navegar() as nav:
        pagina = await abrir_menu(nav, "Consultar Ações")
        soup = soup_of(pagina.text)
        form = soup.find("form", id="formBuscaAtividade")
        if form is None:
            if msgs := mensagens(soup):
                raise SigaaError("O SIGAA não abriu a consulta de ações: " + " | ".join(msgs))
            raise SigaaError("Formulário de busca de ações não encontrado (o SIGAA mudou?).")
        url = str(pagina.url.join(form.get("action") or str(pagina.url)))
        sub = jsf.FormSubmission(url=url, data=_dados_busca(form, termo, ano))
        return (await nav.enviar(sub)).text


async def buscar_minhas_acoes(client: SigaaClient) -> dict[str, Any]:
    """Minhas Ações + função/período da lista de certificados (casadas pelo título)."""
    async with client.navegar() as nav:
        acoes, msgs = parse_minhas_acoes(
            (await abrir_menu(nav, "Minhas Ações como Membro da Equipe")).text
        )
        aviso = None
        if acoes:
            try:
                certs, _ = parse_certificados((await abrir_menu(nav, MENU_CERTIFICADOS)).text)
            except SigaaError as e:
                certs, aviso = [], f"Função e período indisponíveis: {e}"
            por_titulo = {_norm(c.acao): c for c in certs if c.tipo_participacao == "membro_equipe"}
            for a in acoes:
                if (c := por_titulo.get(_norm(a.titulo))) is not None:
                    a.funcao, a.categoria, a.inicio, a.fim = c.funcao, c.categoria, c.inicio, c.fim
                    a.documento_disponivel = c.documentos[0] if c.documentos else None
    out: dict[str, Any] = {"total": len(acoes), "acoes": to_dict(acoes), "mensagens": msgs}
    if aviso:
        out["aviso"] = aviso
    return out


async def _carga_horaria(
    nav: Navegador, lista: httpx.Response, cert: Certificado, links: dict[str, Tag]
) -> None:
    """Preenche ``cert.carga_horaria``: "Visualizar" (CH Total) para membro da equipe; PDF
    do certificado (ou da declaração) nos demais casos. Nunca abre "Visualizar" de
    público-alvo (a tela traz CPF, endereço e contatos)."""
    if cert.tipo_participacao == "membro_equipe" and (a := links.get("visualizar")) is not None:
        r = await nav.clicar_link(lista, a)
        if eh_html(r) and (ch := parse_ch_visualizar(r.text)) is not None:
            cert.carga_horaria, cert.carga_horaria_origem = ch, "visualizar (CH Total)"
            return
    doc = "certificado" if "certificado" in links else "declaracao"
    if (a := links.get(doc)) is None:
        cert.observacao = "Sem certificado disponível no SIGAA; a carga horária não é exibida."
        return
    r = await nav.clicar_link(lista, a)
    if not eh_pdf(r.content):
        msgs = mensagens(r.text) if eh_html(r) else []
        cert.observacao = "O SIGAA não devolveu o PDF" + (": " + " | ".join(msgs) if msgs else ".")
        return
    ch = carga_horaria_pdf(texto_pdf(r.content), cert.tipo_participacao == "membro_equipe")
    if ch is None:
        cert.observacao = "Carga horária não encontrada no texto do PDF."
        return
    cert.carga_horaria, cert.carga_horaria_origem = ch, f"pdf ({doc})"


async def buscar_certificados(client: SigaaClient, incluir_carga_horaria: bool) -> dict[str, Any]:
    async with client.navegar() as nav:
        lista = await abrir_menu(nav, MENU_CERTIFICADOS)
        itens, msgs = certificados_com_links(lista.text)
        if incluir_carga_horaria:
            for i, (cert, links) in enumerate(itens):
                try:
                    await _carga_horaria(nav, lista, cert, links)
                except SigaaError as e:
                    cert.observacao = f"Carga horária indisponível: {e}"
                    # a sessão/ViewState pode ter caído: reabre a lista para os próximos
                    lista = await abrir_menu(nav, MENU_CERTIFICADOS)
                    novos, _ = certificados_com_links(lista.text)
                    if len(novos) == len(itens):
                        itens[i + 1 :] = [
                            (itens[j][0], novos[j][1]) for j in range(i + 1, len(itens))
                        ]
    certs = [c for c, _ in itens]
    out: dict[str, Any] = {
        "total": len(certs),
        "certificados": to_dict(certs),
        "mensagens": msgs,
    }
    if incluir_carga_horaria:
        out["carga_horaria_total"] = sum(c.carga_horaria or 0 for c in certs)
    return out


def escolher_item(
    itens: list[tuple[Certificado, dict[str, Tag]]], item: str
) -> tuple[Certificado, dict[str, Tag]]:
    """Item pelo número da lista (``"3"``) ou por parte do título/código da ação."""
    alvo = clean(str(item))
    if not alvo:
        raise SigaaError("Informe o item: número da lista ou parte do título/código da ação.")
    disponiveis = [(c, ln) for c, ln in itens if c.documentos]

    def resumo(lst: list[tuple[Certificado, dict[str, Tag]]]) -> str:
        return "; ".join(
            f"{c.numero}: {c.acao} ({c.tipo_participacao}, {'/'.join(c.documentos)})"
            for c, _ in lst
        )

    if alvo.isdigit():
        for c, ln in itens:
            if c.numero == int(alvo):
                if not c.documentos:
                    raise SigaaError(
                        f"O item {alvo} ({c.acao}) não tem certificado nem declaração "
                        "disponível para emissão."
                    )
                return c, ln
        raise SigaaError(f"Item {alvo} não existe. Disponíveis: {resumo(disponiveis) or 'nenhum'}.")
    n = _norm(alvo)
    achados = [(c, ln) for c, ln in disponiveis if n in _norm(f"{c.codigo or ''} {c.acao}")]
    exatos = [(c, ln) for c, ln in achados if _norm(c.acao) == n or _norm(c.codigo) == n]
    if len(exatos) == 1:
        return exatos[0]
    if len(achados) == 1:
        return achados[0]
    if not achados:
        raise SigaaError(
            f"Nenhum certificado/declaração corresponde a '{alvo}'. Disponíveis: "
            f"{resumo(disponiveis) or 'nenhum'}."
        )
    raise SigaaError(f"Mais de um item corresponde a '{alvo}'; use o número: {resumo(achados)}.")


async def baixar_certificado(
    client: SigaaClient, item: str, pasta: str | None = None, documento: str | None = None
) -> CertificadoBaixado:
    """Emite o certificado (ou a declaração) do item e salva o PDF em ``pasta`` (ou
    ``DOWNLOAD_DIR/extensao``), sem sobrescrever."""
    if documento is not None and documento not in {"certificado", "declaracao"}:
        raise SigaaError("documento deve ser 'certificado' ou 'declaracao'.")
    async with client.navegar() as nav:
        lista = await abrir_menu(nav, MENU_CERTIFICADOS)
        itens, _ = certificados_com_links(lista.text)
        cert, links = escolher_item(itens, item)
        doc = documento or cert.documentos[0]
        if doc not in links:
            raise SigaaError(
                f"O item {cert.numero} ({cert.acao}) não tem {doc} disponível; disponível: "
                f"{', '.join(cert.documentos)}."
            )
        r = await nav.clicar_link(lista, links[doc])
    if not eh_pdf(r.content):
        msgs = mensagens(r.text) if eh_html(r) else []
        raise SigaaError(
            f"O SIGAA não emitiu o {doc}"
            + (": " + " | ".join(msgs) if msgs else " (resposta inesperada).")
        )
    ident = cert.codigo or cert.ano or ""
    nome = f"{doc}_extensao_{ident}_{cert.acao}"[:120].rstrip(" _-") + ".pdf"
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "extensao"), nome, r.content)
    try:
        ch = carga_horaria_pdf(texto_pdf(r.content), cert.tipo_participacao == "membro_equipe")
    except SigaaError:
        ch = None
    return CertificadoBaixado(
        numero=cert.numero,
        acao=cert.acao,
        codigo=cert.codigo,
        tipo_participacao=cert.tipo_participacao,
        documento=doc,
        caminho=str(caminho),
        tamanho=len(r.content),
        mime="application/pdf",
        carga_horaria=ch,
    )


# --------------------------------------------------------------------------- ferramentas


def _resposta(chave: str, itens: list[Any], msgs: list[str]) -> dict[str, Any]:
    return {"total": len(itens), chave: to_dict(itens), "mensagens": msgs}


@ferramenta(SOMENTE_LEITURA)
async def acoes_extensao(
    termo: str | None = None, ano: int | None = None, atualizar: bool = False
) -> Any:
    """Busca ações de extensão da instituição (Extensão > Consultar Ações).

    Retorna ``total`` e ``acoes`` (código, título, coordenador, unidade, situação, dimensão
    acadêmica) e ``mensagens`` do SIGAA. Sem ``termo`` nem ``ano``, lista as ações do ano
    atual (pode ser longa; no máximo 100 itens são devolvidos).

    Args:
        termo: parte do título da ação, ou o código completo (ex.: "EV001-2025").
        ano: ano da ação (ex.: 2025).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        acoes, msgs = parse_busca_acoes(await html_busca_acoes(get_client(), termo, ano))
        out = _resposta("acoes", acoes[:100], msgs)
        out["total"] = len(acoes)
        if len(acoes) > 100:
            out["aviso"] = "Mais de 100 ações; refine a busca com termo e/ou ano."
        return out

    return await cached(f"extensao:acoes:{_norm(termo)}:{ano or ''}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def minhas_acoes_extensao(atualizar: bool = False) -> Any:
    """Ações de extensão em que o estudante é membro da equipe (Extensão > Minhas Ações
    como Membro da Equipe).

    Retorna ``acoes`` com código, título e data de cadastro; função, categoria, início e
    fim da participação vêm da lista de certificados (``documento_disponivel``:
    "certificado" = participação finalizada, "declaracao" = ativa). A situação da ação
    em si pode ser consultada com acoes_extensao(termo=<código>). 4 requisições.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_minhas_acoes(get_client())

    return await cached("extensao:minhas_acoes", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def planos_trabalho_extensao(atualizar: bool = False) -> Any:
    """Planos de trabalho do estudante como discente de extensão (bolsista/voluntário)
    (Extensão > Meus Planos de Trabalho): ação, vínculo, início, fim e situação.

    Lista vazia + ``mensagens`` quando o estudante não participa como discente de extensão.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        planos, msgs = parse_planos(await html_menu(get_client(), "Meus Planos de Trabalho"))
        return _resposta("planos", planos, msgs)

    return await cached("extensao:planos", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def relatorios_extensao(atualizar: bool = False) -> Any:
    """Relatórios do estudante como discente de extensão (Extensão > Meus Relatórios):
    ação, data de envio e parecer. Só consulta (não cadastra nem envia relatórios).

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        rels, msgs = parse_relatorios(await html_menu(get_client(), "Meus Relatórios"))
        return _resposta("relatorios", rels, msgs)

    return await cached("extensao:relatorios", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def resultados_inscricoes_extensao(atualizar: bool = False) -> Any:
    """Resultados dos processos seletivos de extensão em que o estudante se inscreveu
    (Extensão > Visualizar Resultados das Inscrições). Cada resultado traz todas as colunas
    exibidas pelo SIGAA; sem inscrições, lista vazia + mensagem do SIGAA.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await html_menu(get_client(), "Visualizar Resultados das Inscrições")
        res, msgs = parse_resultados(html)
        return _resposta("resultados", res, msgs)

    return await cached("extensao:resultados", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def certificados_extensao(
    incluir_carga_horaria: bool = False, atualizar: bool = False
) -> Any:
    """Certificados e declarações de extensão do estudante (Extensão > Certificados e
    Declarações), úteis como comprovante de AACC.

    Retorna ``certificados``: ``numero`` (use em baixar_certificado_extensao),
    ``tipo_participacao`` (membro_equipe, publico_alvo ou discente), ação, código, ano,
    categoria, ``funcao`` (função na equipe ou tipo de participação, ex.: OUVINTE), início,
    fim, data de cadastro, frequência e ``documentos`` disponíveis (certificado e/ou
    declaracao). A lista do SIGAA não mostra a carga horária.

    Args:
        incluir_carga_horaria: busca a carga horária de cada item (1 requisição por item;
            pode levar alguns segundos por item): membro da equipe pelo "CH Total" da tela
            Visualizar; público-alvo pelo texto do PDF do certificado (lido em memória, nada
            é salvo). Acrescenta ``carga_horaria_total``.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_certificados(get_client(), incluir_carga_horaria)

    return await cached(f"extensao:certificados:{int(incluir_carga_horaria)}", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_certificado_extensao(
    item: str, pasta: str | None = None, documento: str | None = None
) -> Any:
    """Emite o certificado (ou a declaração) de uma participação em extensão e salva o PDF.

    Retorna caminho, tamanho, ação, tipo de participação, documento emitido e a carga
    horária lida do PDF. O arquivo nunca sobrescreve outro (acrescenta (1), (2)...).

    Args:
        item: ``numero`` do item em certificados_extensao (ex.: "3") ou parte do título ou
            o código da ação.
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/extensao``.
        documento: "certificado" ou "declaracao". Padrão: certificado, se disponível.
    """
    return to_dict(await baixar_certificado(get_client(), item, pasta, documento))
