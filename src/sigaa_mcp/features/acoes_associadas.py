"""Ações Associadas (ações acadêmicas integradas): somente consulta e download.

Origem: menu *Ações Associadas* do portal do discente, três links ``jsfcljs`` escolhidos pela
seção (o texto "Meus Planos de Trabalho" também existe em Pesquisa e Extensão). Mapeamento
em ``docs/features/acoes_associadas.md``:

* Consultar Ações Associadas → ``/sigaa/projetos/ProjetoBase/lista.jsf`` (``form#form``;
  busca por título e/ou ano com o botão ``form:btBuscar``; resultado em ``table#listagem``);
* Meus Planos de Trabalho → ``/sigaa/projetos/PlanoTrabalho/planos_discente.jsf``;
* Certificados e Declaracões (grafia do SIGAA) →
  ``/sigaa/projetos/DeclaracaoCertificado/certificados_declaracoes_discente.jsf`` (duas
  ``table.subFormulario``: membro do projeto e planos de trabalho; ícones ``comprovante``
  = Emitir Declaração e ``certificate`` = Emitir Certificado).

A busca envia só o formulário de consulta (leitura). Emitir certificado/declaração só gera
o documento, como no navegador.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.features.pesquisa_ic import (
    ArquivoBaixado,
    abrir_menu,
    cabecalhos,
    dict_linha,
    escolher_item,
    linhas_dados,
    mensagens,
    norm,
    salvar_documento,
    tabela_por_legenda,
    tipo_documento,
    valor,
    vazio_ou_erro,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, hoje_sigaa, soup_of

SECAO = "Ações Associadas"
MENU_CONSULTAR = (SECAO, "Consultar Ações Associadas")
MENU_PLANOS = (SECAO, "Meus Planos de Trabalho")
MENU_CERTIFICADOS = (SECAO, "Certificados e Declara")  # o SIGAA escreve "Declaracões"
MAX_RESULTADOS = 100
SEM_DOCUMENTOS = "Nenhum certificado ou declaração disponível."

# --------------------------------------------------------------------------- modelos


@dataclass
class AcaoAssociada:
    titulo: str
    numero: str | None = None  # "Nº Inst." (ex.: "0001/2026")
    unidade: str | None = None
    situacao: str | None = None


@dataclass
class PlanoAcaoAssociada:
    acao: str
    vinculo: str | None = None
    inicio: str | None = None
    fim: str | None = None
    situacao: str | None = None


@dataclass
class DocumentoAcaoAssociada:
    """Certificado/declaração disponível (baixar_certificado_acao_associada com ``item``)."""

    item: str  # "membro1"... (membro do projeto) ou "plano1"... (plano de trabalho)
    origem: str  # "membro_projeto" ou "plano_trabalho"
    documento: str  # "certificado" ou "declaracao"
    titulo: str  # projeto/ação
    funcao: str | None = None
    vinculo: str | None = None
    inicio: str | None = None
    fim: str | None = None
    situacao: str | None = None


@dataclass
class CertificadosAcoesAssociadas:
    certificados: list[DocumentoAcaoAssociada] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers


def parse_busca(html: str) -> tuple[list[AcaoAssociada], list[str]]:
    """Resultado de Consultar Ações Associadas ("Ações acadêmicas localizadas (n)")."""
    soup = soup_of(html)
    tabela = soup.select_one("table#listagem") or tabela_por_legenda(soup, "localizadas")
    if tabela is None:
        if soup.find("form", id="form") is None and not mensagens(soup):
            raise SigaaError("Resultado da busca de ações associadas em formato inesperado.")
        return [], mensagens(soup) or ["Nenhuma ação associada encontrada com esses critérios."]
    cab = cabecalhos(tabela)
    out = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        if not (titulo := valor(linha, "titulo")):
            continue
        out.append(
            AcaoAssociada(
                titulo=titulo,
                numero=valor(linha, "no inst", "n"),
                unidade=valor(linha, "unidade"),
                situacao=valor(linha, "situacao"),
            )
        )
    return out, []


def parse_planos(html: str) -> tuple[list[PlanoAcaoAssociada], list[str]]:
    """Meus Planos de Trabalho (Ações Associadas). Vazio: linha em vermelho "Usuário atual
    não participa ou participou como discente de Ações Associadas."."""
    soup = soup_of(html)
    tabela = tabela_por_legenda(soup, "participações como discente", "Planos de Trabalho")
    if tabela is None:
        return [], vazio_ou_erro(soup, "planos de trabalho de ações associadas")
    cab = cabecalhos(tabela)
    out = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        if not (acao := valor(linha, "acao")):
            continue
        out.append(
            PlanoAcaoAssociada(
                acao=acao,
                vinculo=valor(linha, "vinculo"),
                inicio=valor(linha, "inicio"),
                fim=valor(linha, "fim"),
                situacao=valor(linha, "situacao"),
            )
        )
    return out, mensagens(soup) if not out else []


def _documentos_da_tabela(
    tabela: Tag, origem: str, prefixo: str
) -> list[tuple[DocumentoAcaoAssociada, Tag]]:
    cab = cabecalhos(tabela)
    out: list[tuple[DocumentoAcaoAssociada, Tag]] = []
    for _, tr in linhas_dados(tabela):
        linha = dict_linha(cab, tr)
        titulo = valor(linha, "projeto", "acao") or ""
        for a in tr.find_all("a"):
            if "jsfcljs" not in (a.get("onclick") or ""):
                continue
            doc = tipo_documento(a)
            if doc not in {"certificado", "declaracao"}:
                continue  # "Visualizar" (projeto/discente/ação): não é documento
            out.append(
                (
                    DocumentoAcaoAssociada(
                        item=f"{prefixo}{len(out) + 1}",
                        origem=origem,
                        documento=doc,
                        titulo=titulo,
                        funcao=valor(linha, "funcao"),
                        vinculo=valor(linha, "vinculo"),
                        inicio=valor(linha, "inicio"),
                        fim=valor(linha, "fim"),
                        situacao=valor(linha, "situacao"),
                    ),
                    a,
                )
            )
    return out


def certificados_html(
    html: str | BeautifulSoup,
) -> tuple[list[tuple[DocumentoAcaoAssociada, Tag]], list[str]]:
    """Certificados e Declarações: "Membro do Projeto" (Projeto, Função) e "Planos de
    Trabalho" (Ação, Vínculo, Início, Fim, Situação); um item por link de emissão."""
    soup = soup_of(html) if isinstance(html, str) else html
    membro = tabela_por_legenda(soup, "Membro do Projeto")
    planos = tabela_por_legenda(soup, "dos Planos de Trabalho")
    if membro is None and planos is None:
        return [], vazio_ou_erro(soup, "certificados de ações associadas")
    out: list[tuple[DocumentoAcaoAssociada, Tag]] = []
    if membro is not None:
        out += _documentos_da_tabela(membro, "membro_projeto", "membro")
    if planos is not None:
        out += _documentos_da_tabela(planos, "plano_trabalho", "plano")
    msgs = mensagens(soup)
    if not out and not msgs:
        msgs = [SEM_DOCUMENTOS]
    return out, msgs if not out else []


# --------------------------------------------------------------------------- navegação


def submissao_busca(
    html: str, base_url: str, termo: str | None, ano: int | None
) -> jsf.FormSubmission:
    """Busca do ``form#form`` (Consultar Ações Associadas): critérios marcados pelos
    checkboxes ``form:selectBusca*`` e envio pelo botão ``form:btBuscar``."""
    form = soup_of(html).find("form", id="form")
    if form is None or form.find("input", attrs={"name": "form:btBuscar"}) is None:
        raise SigaaError("Formulário de busca de ações associadas não encontrado.")
    if not termo and ano is None:
        raise SigaaError("Informe um termo (título) ou um ano para buscar ações associadas.")
    dados = jsf.form_fields(form)
    for k in [k for k in dados if k.startswith("form:selectBusca")]:
        del dados[k]  # nenhum critério além dos pedidos
    if termo:
        dados["form:selectBuscaTitulo"] = "on"
        dados["form:buscaTitulo"] = termo
    if ano is not None:
        dados["form:selectBuscaAno"] = "on"
        dados["form:buscaAno"] = str(ano)
    dados["form:btBuscar"] = "Buscar"
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=dados)


async def buscar_acoes(
    client: SigaaClient, termo: str | None, ano: int | None
) -> tuple[list[AcaoAssociada], list[str]]:
    async with client.navegar() as nav:
        pagina = await abrir_menu(nav, *MENU_CONSULTAR)
        soup = soup_of(pagina.text)
        if soup.find("input", attrs={"name": "form:btBuscar"}) is None:
            return [], vazio_ou_erro(soup, "consulta de ações associadas")
        resp = await nav.enviar(submissao_busca(pagina.text, str(pagina.url), termo, ano))
    return parse_busca(resp.text)


async def buscar_planos(client: SigaaClient) -> tuple[list[PlanoAcaoAssociada], list[str]]:
    async with client.navegar() as nav:
        r = await abrir_menu(nav, *MENU_PLANOS)
    return parse_planos(r.text)


async def listar_certificados(client: SigaaClient) -> CertificadosAcoesAssociadas:
    async with client.navegar() as nav:
        r = await abrir_menu(nav, *MENU_CERTIFICADOS)
    docs, msgs = certificados_html(r.text)
    return CertificadosAcoesAssociadas(certificados=[d for d, _ in docs], mensagens=msgs)


async def baixar_certificado(
    client: SigaaClient, item: str | int, pasta: str | None = None
) -> ArquivoBaixado:
    async with client.navegar() as nav:
        pagina = await abrir_menu(nav, *MENU_CERTIFICADOS)
        pares, _ = certificados_html(pagina.text)
        doc = escolher_item([d for d, _ in pares], item, "certificado/declaração")
        link = next(a for d, a in pares if d is doc)
        r = await nav.clicar_link(pagina, link, timeout=90)
    nome = f"{doc.documento}_acao_associada_{doc.item}"
    caminho, tamanho, mime = await salvar_documento(
        r, pasta, "acoes_associadas", nome, f"o(a) {doc.documento}"
    )
    return ArquivoBaixado(
        item=doc.item,
        documento=doc.documento,
        titulo=doc.titulo,
        caminho=caminho,
        tamanho=tamanho,
        mime=mime,
    )


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def acoes_associadas(
    termo: str | None = None, ano: int | None = None, atualizar: bool = False
) -> Any:
    """Consulta ações associadas (ações acadêmicas integradas de ensino, pesquisa e extensão)
    da instituição (Ações Associadas > Consultar Ações Associadas).

    Busca por ``termo`` no título e/ou ``ano``; sem nenhum dos dois, usa o ano atual. Cada
    resultado traz número institucional, título, unidade e situação (até 100; veja
    ``total``). Sem resultados, ``mensagens`` traz o aviso do SIGAA.

    Args:
        termo: parte do título da ação.
        ano: ano da ação (ex.: 2026).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    termo = clean(termo) or None
    if ano is None and not termo:
        ano = hoje_sigaa().year

    async def f():
        acoes, msgs = await buscar_acoes(get_client(), termo, ano)
        return {
            "criterios": {"termo": termo, "ano": ano},
            "total": len(acoes),
            "truncado": len(acoes) > MAX_RESULTADOS,
            "acoes": to_dict(acoes[:MAX_RESULTADOS]),
            "mensagens": msgs,
        }

    return await cached(f"acoes_associadas:busca:{norm(termo)}:{ano}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def planos_acoes_associadas(atualizar: bool = False) -> Any:
    """Planos de trabalho do estudante como discente de Ações Associadas (Ações Associadas
    > Meus Planos de Trabalho): ação, vínculo, início, fim e situação. Sem participação,
    ``planos`` vem vazio e ``mensagens`` traz o aviso do SIGAA.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        planos, msgs = await buscar_planos(get_client())
        return {"planos": to_dict(planos), "mensagens": msgs}

    return await cached("acoes_associadas:planos", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def certificados_acoes_associadas(atualizar: bool = False) -> Any:
    """Certificados e declarações de Ações Associadas disponíveis para emissão (Ações
    Associadas > Certificados e Declarações): como membro do projeto (projeto, função) e
    pelos planos de trabalho (ação, vínculo, início, fim, situação). Cada documento tem um
    ``item`` ("membro1", "plano1"...) para ``baixar_certificado_acao_associada``.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(await listar_certificados(get_client()))

    return await cached("acoes_associadas:certificados", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_certificado_acao_associada(item: str, pasta: str | None = None) -> Any:
    """Emite um certificado/declaração de Ações Associadas (veja
    ``certificados_acoes_associadas``) e salva o arquivo localmente, sem sobrescrever
    (acrescenta (1), (2)...). Retorna item, documento, título, caminho, tamanho e mime.

    Args:
        item: identificador ("membro1", "plano2"...) ou parte do título, desde que
            identifique um único documento.
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/acoes_associadas``.
    """
    return to_dict(await baixar_certificado(get_client(), item, pasta))
