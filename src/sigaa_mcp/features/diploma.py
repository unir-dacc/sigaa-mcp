"""Conclusão de curso: diploma digital, lista de aptos a colar grau, procedimentos após a
defesa do TCC e produções acadêmicas do estudante (somente consulta).

Origem: menu *Ensino* do portal do discente (mapeamento em ``docs/features/diploma.md``):
"Impressão de Diploma Digital", "Alunos Aptos a Colar Grau", "Acompanhar Procedimentos após
Defesa de TCC" e "Produções Acadêmicas > Termo de Autorização".

Somente leitura: só os itens de consulta do menu e o ícone "Visualizar Diploma". Nunca
assina termo de autorização nem solicita validação de documentos. Da lista de concluintes
só sai se o próprio estudante está nela e quantos estão (nomes e matrículas de terceiros
nunca são devolvidos).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_anexo,
    eh_html,
    extensao_de,
    mime_de,
    nome_content_disposition,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.features import _consultas_portal as cp
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, soup_of

LINK_DIPLOMA = "Impressão de Diploma Digital"
LINK_APTOS = "Alunos Aptos a Colar Grau"
LINK_TCC = "Acompanhar Procedimentos após Defesa de TCC"
SECAO_PRODUCOES = "Produções Acadêmicas"
LINK_PRODUCOES = "Termo de Autorização"

#: Ícones/links de ação que este módulo nunca clica.
_ACOES_PROIBIDAS = re.compile(r"assinar|alterar|solicitar|cadastrar|excluir|remover", re.IGNORECASE)
_VERIFICACAO_RE = re.compile(r"verifica|autentic|valida", re.IGNORECASE)

# --------------------------------------------------------------------------- modelos


@dataclass
class Diploma:
    """Uma linha de "Diploma Digital Válido". ``campos`` tem todas as colunas do SIGAA."""

    campos: dict[str, str] = field(default_factory=dict)
    pode_visualizar: bool = False


@dataclass
class DiplomaDigital:
    disponivel: bool
    diplomas: list[Diploma] = field(default_factory=list)
    links_verificacao: list[dict[str, str]] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ProducaoAcademica:
    campos: dict[str, str] = field(default_factory=dict)
    acoes_disponiveis: list[str] = field(default_factory=list)  # só informativo


@dataclass
class ProducoesAcademicas:
    total: int | None
    producoes: list[ProducaoAcademica] = field(default_factory=list)
    repositorio: str | None = None
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers


def _tabela_por_legenda(soup: BeautifulSoup, padrao: str) -> Tag | None:
    rx = re.compile(padrao, re.IGNORECASE)
    for t in soup.select("table.listagem"):
        cap = t.find("caption")
        if cap is not None and rx.search(clean(cap.get_text(" "))):
            return t
    return None


def _link_visualizar(tr: Tag) -> Tag | None:
    for a in tr.find_all("a"):
        rotulo = jsf.titulo_link(a) or clean(a.get_text(" "))
        img = a.find("img")
        if re.search(r"visualizar", rotulo, re.IGNORECASE) or (
            img is not None and (img.get("src") or "").endswith("view.gif")
        ):
            return a
    return None


def _linhas_com_links(tabela: Tag) -> list[tuple[dict[str, str], Tag]]:
    """Linhas de dados (``campos``, ``<tr>``), na mesma ordem de ``cp.linhas_tabela``."""
    cab = cp.cabecalho(tabela)
    out = []
    for tr in cp.linhas_corpo(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2:
            continue
        campos = {
            r: v
            for r, td in zip(cab, tds, strict=False)
            if r and (v := cp.valor(td.get_text(" "))) and not cp.COLUNAS_PESSOAIS.match(cp.norm(r))
        }
        if campos:
            out.append((campos, tr))
    return out


def parse_diploma_digital(html: str) -> tuple[DiplomaDigital, list[Tag]]:
    """Página "Registros de Diplomas Digitais Emitidos pela Instituição": tabela
    ``table#listagem`` ("Diploma Digital Válido"). Devolve o resumo e, por diploma, o link
    "Visualizar Diploma" (ou ``None``). Vazia: "Nenhum diploma digital encontrado."."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    tabela = soup.select_one("table#listagem") or _tabela_por_legenda(soup, r"diploma")
    if tabela is None:
        if msgs or cp.eh_portal(soup):
            return DiplomaDigital(disponivel=False, mensagens=msgs), []
        raise SigaaError("Página do diploma digital não reconhecida (o layout do SIGAA mudou?).")
    _, vazias = cp.linhas_tabela(tabela)
    diplomas: list[Diploma] = []
    links: list[Tag] = []
    for campos, tr in _linhas_com_links(tabela):
        link = _link_visualizar(tr)
        diplomas.append(Diploma(campos=campos, pode_visualizar=link is not None))
        links.append(link)
    for celula in tabela.find_all("td", style=re.compile("italic")):
        t = clean(celula.get_text(" "))
        if t and t not in vazias:
            vazias.append(t)
    verificacao = []
    for a in soup.find_all("a", href=True):
        href, texto = a["href"], clean(a.get_text(" "))
        if href.startswith("http") and (
            _VERIFICACAO_RE.search(href) or _VERIFICACAO_RE.search(texto)
        ):
            verificacao.append({"titulo": texto or href, "url": href})
    return (
        DiplomaDigital(
            disponivel=bool(diplomas),
            diplomas=diplomas,
            links_verificacao=verificacao,
            mensagens=msgs + [v for v in vazias if v not in msgs],
        ),
        links,
    )


def nome_estudante(html: str | BeautifulSoup) -> str | None:
    """Nome do estudante no cabeçalho do portal (``.painel-usuario-identificacao``:
    "Olá, <span>NOME</span>"). Usado só para comparar, nunca devolvido."""
    soup = soup_of(html) if isinstance(html, str) else html
    ident = soup.select_one(".painel-usuario-identificacao")
    span = ident.find("span") if ident is not None else None
    if span is None or (span.find_parent(class_="matricula") is not None):
        return None
    return cp.valor(span.get_text(" "))


def _linhas_concluintes(soup: BeautifulSoup) -> list[Tag]:
    """Linhas de dados das tabelas de concluintes (``table.listagem``)."""
    out = []
    for tabela in soup.select("table.listagem"):
        for tr in cp.linhas_corpo(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) >= 2 and any(clean(td.get_text()) for td in tds):
                out.append(tr)
    return out


def parse_aptos(html: str, nome: str | None) -> dict[str, Any]:
    """Lista de concluintes aptos a colar grau, reduzida a: está divulgada? o estudante está
    nela? quantos estão? Nomes e matrículas nunca saem desta função."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    if cp.eh_portal(soup):
        return {"divulgada": False, "na_lista": None, "total_na_lista": None, "mensagens": msgs}
    linhas = _linhas_concluintes(soup)
    if not linhas:
        _, vazias = (
            cp.linhas_tabela(soup.select_one("table.listagem"))
            if soup.select_one("table.listagem")
            else ([], [])
        )
        return {
            "divulgada": True,
            "na_lista": False if (msgs or vazias) else None,
            "total_na_lista": 0,
            "mensagens": msgs + vazias,
        }
    alvo = cp.norm(nome) if nome else None
    # célula igual ao nome ou contendo o nome inteiro (ex.: "NOME (MATRÍCULA)")
    rx = re.compile(rf"(?<!\w){re.escape(alvo)}(?!\w)") if alvo else None
    na_lista = (
        any(rx.search(cp.norm(td.get_text(" "))) for tr in linhas for td in tr.find_all("td"))
        if rx
        else None
    )
    return {
        "divulgada": True,
        "na_lista": na_lista,
        "total_na_lista": len(linhas),
        "mensagens": msgs,
    }


def parse_pagina_generica(html: str) -> dict[str, Any]:
    """Página de consulta sem layout conhecido: título, pares ``table.visualizacao`` e
    linhas das ``table.listagem`` (sem colunas pessoais)."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    if cp.eh_portal(soup):
        return {"disponivel": False, "mensagens": msgs}
    tabelas = []
    for t in soup.select("table.listagem"):
        linhas, vazias = cp.linhas_tabela(t)
        cap = t.find("caption")
        tabelas.append({"titulo": cp.valor(cap.get_text(" ")) if cap else None, "linhas": linhas})
        msgs += [v for v in vazias if v not in msgs]
    dados = cp.pares_visualizacao(soup)
    if not tabelas and not dados and not msgs:
        raise SigaaError("Página não reconhecida (o layout do SIGAA mudou?).")
    return {
        "disponivel": True,
        "titulo": cp.titulo_pagina(soup),
        "dados": dados,
        "tabelas": tabelas,
        "mensagens": msgs,
    }


_TOTAL_RE = re.compile(r"\(\s*(\d+)\s*\)")


def parse_producoes(html: str) -> ProducoesAcademicas:
    """ "Emissão de Termos de Autorização de Produções Acadêmicas": tabela "Produções
    Acadêmicas ( N )" em ``form#formListaTermosAutorizacaoPublicacoes``. As ações (ícones
    Visualizar/Assinar/Alterar Termo) só são listadas, nunca clicadas."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    form = soup.find("form", id=re.compile(r"TermosAutorizacao", re.IGNORECASE))
    tabela = _tabela_por_legenda(soup, r"produ")
    if tabela is None:
        if msgs or cp.eh_portal(soup):
            return ProducoesAcademicas(total=None, mensagens=msgs)
        raise SigaaError("Página de produções acadêmicas não reconhecida (o SIGAA mudou?).")
    cap = clean(tabela.find("caption").get_text(" "))
    m = _TOTAL_RE.search(cap)
    _, vazias = cp.linhas_tabela(tabela)
    producoes = []
    for campos, tr in _linhas_com_links(tabela):
        acoes = sorted({r for a in tr.find_all("a") if (r := jsf.titulo_link(a))})
        producoes.append(ProducaoAcademica(campos=campos, acoes_disponiveis=acoes))
    repo = None
    raiz = form.find_previous("div", class_="descricaoOperacao") if form else None
    for a in (raiz or soup).find_all("a", href=re.compile(r"^https?://")):
        if "ri." in a["href"] or "reposit" in a["href"].casefold():
            repo = a["href"]
            break
    return ProducoesAcademicas(
        total=int(m.group(1)) if m else len(producoes),
        producoes=producoes,
        repositorio=repo,
        mensagens=msgs + [v for v in vazias if v not in msgs],
    )


# --------------------------------------------------------------------------- navegação


async def _abrir(nav: Navegador, texto: str, secao: str | None = None) -> httpx.Response:
    return await cp.abrir_menu(nav, texto, secao)


async def buscar_diploma(client: SigaaClient) -> DiplomaDigital:
    async with client.navegar() as nav:
        return parse_diploma_digital((await _abrir(nav, LINK_DIPLOMA)).text)[0]


@dataclass
class DiplomaBaixado:
    caminho: str
    tamanho: int
    mime: str
    diploma: dict[str, str] = field(default_factory=dict)


async def baixar_diploma(client: SigaaClient, indice: int, pasta: str | None) -> DiplomaBaixado:
    async with client.navegar() as nav:
        pagina = await _abrir(nav, LINK_DIPLOMA)
        resumo, links = parse_diploma_digital(pagina.text)
        if not resumo.diplomas:
            raise SigaaError(
                "Nenhum diploma digital disponível para baixar"
                + (": " + " | ".join(resumo.mensagens) if resumo.mensagens else ".")
            )
        if not 1 <= indice <= len(resumo.diplomas):
            raise SigaaError(f"Índice inválido: use de 1 a {len(resumo.diplomas)}.")
        link = links[indice - 1]
        if link is None:
            raise SigaaError("Este diploma não tem o ícone 'Visualizar Diploma' no SIGAA.")
        if _ACOES_PROIBIDAS.search(jsf.titulo_link(link) or clean(link.get_text(" "))):
            raise SigaaError("Link de ação recusado: este módulo só consulta.")
        if "jsfcljs" in (link.get("onclick") or ""):
            r = await nav.clicar_link(pagina, link, timeout=90)
        elif (href := link.get("href")) and href != "#":
            r = await nav.get(href, timeout=90)
        else:
            raise SigaaError("Link 'Visualizar Diploma' em formato não suportado.")
    if eh_html(r) and not eh_anexo(r):
        msgs = cp.mensagens(r.text)
        if msgs or cp.eh_portal(r.text):
            raise SigaaError(
                "O SIGAA não abriu o diploma: " + (" | ".join(msgs) or "sem detalhes.")
            )
    mime = mime_de(r)
    nome_cd = nome_content_disposition(r.headers.get("content-disposition"))
    nome = nome_cd or f"diploma_digital_{date.today():%Y-%m-%d}{extensao_de(r, mime)}"
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "diploma"), nome, r.content)
    return DiplomaBaixado(
        caminho=str(caminho),
        tamanho=len(r.content),
        mime=mime,
        diploma=resumo.diplomas[indice - 1].campos,
    )


async def buscar_aptos(client: SigaaClient, curso: str | None = None) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        nome = nome_estudante(portal.text)
        pagina = await cp.abrir_menu(nav, LINK_APTOS, portal=portal)
        soup = soup_of(pagina.text)
        # Se a página pedir o curso (select), escolhe e consulta (formulário de busca).
        select = None if cp.eh_portal(soup) else soup.find("select")
        if select is not None and not _linhas_concluintes(soup):
            form = select.find_parent("form")
            opcoes = cp.opcoes(select)
            if curso:
                escolhida = cp.opcao(select, curso, "cursos")
            elif len(opcoes) == 1:
                escolhida = opcoes[0]
            else:
                return {
                    "divulgada": True,
                    "na_lista": None,
                    "total_na_lista": None,
                    "precisa_curso": True,
                    "cursos": [t for _, t in opcoes][:50],
                    "mensagens": cp.mensagens(soup),
                }
            data = cp.campos_form(form)
            data[select["name"]] = escolhida[0]
            botao = next(
                (
                    b
                    for b in form.find_all("input", attrs={"type": "submit"})
                    if not re.search(r"cancelar|voltar", b.get("value") or "", re.IGNORECASE)
                    and b.get("name")
                ),
                None,
            )
            if botao is not None:
                data[botao["name"]] = botao.get("value", "")
            pagina = await nav.enviar(cp.submissao(pagina, form, data), timeout=90)
            resultado = parse_aptos(pagina.text, nome)
            resultado["curso"] = escolhida[1]
            return resultado
        return parse_aptos(pagina.text, nome)


async def buscar_pos_tcc(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        return parse_pagina_generica((await _abrir(nav, LINK_TCC)).text)


async def buscar_producoes(client: SigaaClient) -> ProducoesAcademicas:
    async with client.navegar() as nav:
        portal = await nav.portal()
        link = cp.link_na_secao(portal.text, SECAO_PRODUCOES, LINK_PRODUCOES) or jsf.find_link(
            soup_of(portal.text), LINK_PRODUCOES
        )
        if link is None:
            raise SigaaError(f"Link '{SECAO_PRODUCOES} > {LINK_PRODUCOES}' não encontrado.")
        return parse_producoes((await nav.clicar_link(portal, link)).text)


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def diploma_digital(atualizar: bool = False) -> Any:
    """Diploma digital do estudante (Ensino > Impressão de Diploma Digital).

    Retorna ``disponivel`` (há diploma digital válido emitido?), ``diplomas`` (todas as
    colunas do SIGAA em ``campos`` e se há o ícone "Visualizar Diploma"),
    ``links_verificacao`` (se a página trouxer link de verificação/autenticidade) e as
    ``mensagens`` do SIGAA (ex.: "Nenhum diploma digital encontrado."). Para salvar o
    arquivo, use baixar_diploma_digital.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await buscar_diploma(get_client()))

    return await cached("diploma:digital", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_diploma_digital(pasta: str | None = None, indice: int = 1) -> Any:
    """Baixa o diploma digital (ícone "Visualizar Diploma" de Ensino > Impressão de Diploma
    Digital) e salva no computador, sem sobrescrever arquivos (acrescenta (1), (2)...).

    Retorna caminho, tamanho (bytes), mime e os dados do diploma. Se não houver diploma
    emitido, devolve erro com a mensagem do SIGAA.

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/diploma``.
        indice: qual diploma baixar (1 = o primeiro da lista), se houver mais de um.
    """
    return to_dict(await baixar_diploma(get_client(), indice, pasta))


@ferramenta(SOMENTE_LEITURA)
async def aptos_colar_grau(curso: str | None = None, atualizar: bool = False) -> Any:
    """Situação do estudante na lista de Alunos Aptos a Colar Grau (Ensino > Alunos Aptos a
    Colar Grau).

    Retorna só: ``divulgada`` (a lista está publicada?), ``na_lista`` (o próprio estudante
    está nela? true/false; null se não der para conferir), ``total_na_lista`` (quantos
    concluintes) e as ``mensagens`` do SIGAA (fora do período: "Não está no período de
    divulgação da lista de concluintes..."). Por privacidade, nomes e matrículas de outros
    estudantes nunca são devolvidos. Se o SIGAA pedir o curso, devolve ``precisa_curso`` e
    os ``cursos`` possíveis.

    Args:
        curso: nome (ou parte) do curso, quando o SIGAA pedir para escolher.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_aptos(get_client(), curso)

    return await cached(f"diploma:aptos:{cp.norm(curso)}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def procedimentos_pos_tcc(atualizar: bool = False) -> Any:
    """Acompanhamento dos procedimentos após a defesa do TCC (Ensino > Acompanhar
    Procedimentos após Defesa de TCC).

    Retorna ``disponivel`` e, quando há fluxo, o ``titulo`` da página, ``dados`` (pares
    rótulo/valor) e ``tabelas`` (linhas com as colunas do SIGAA); sempre com as
    ``mensagens`` do SIGAA (fora do período: "Não está no Período Oficial de Implantação do
    Fluxo..."). Dados pessoais (nome, matrícula...) não são devolvidos.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_pos_tcc(get_client())

    return await cached("diploma:pos_tcc", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def producoes_academicas(atualizar: bool = False) -> Any:
    """Produções acadêmicas do estudante cadastradas no SIGAA (Ensino > Produções
    Acadêmicas > Termo de Autorização), como TCCs para o repositório institucional.

    Retorna ``total``, ``producoes`` (colunas do SIGAA em ``campos`` e as ações que o SIGAA
    oferece, ex.: "Assinar Termo de Autorização", só como informação), ``repositorio``
    (endereço onde as produções ficam disponíveis) e ``mensagens`` (ex.: "Não existem
    Publicações Acadêmicas"). Não assina nem altera termos de autorização.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await buscar_producoes(get_client()))

    return await cached("diploma:producoes", f, atualizar)
