"""Comprovantes de solicitações de turma (menu Ensino do portal do discente), SOMENTE LEITURA.

Mapeamento em ``docs/features/comprovantes_solicitacoes.md``. Itens do menu usados:

* Solicitar Turmas Específicas > "Emitir Comprovante de Solicitações";
* Solicitações de Turma de Férias > "Emitir Comprovante de Solicitações" (mesmo texto: o
  link é escolhido dentro do submenu);
* Solicitar Matrícula em Turma de Pós-graduação > "Ver Comprovante de Solicitação de
  Matrícula".

Sem solicitações o SIGAA volta ao portal com um alerta ("Ops! O Discente não possui nenhuma
solicitação de Específica pendente.", "Você ainda não solicitou matrícula no semestre
AAAA.P"). Com dados, a página é um comprovante de impressão como o de matrícula
(``h3`` "Comprovante ...", ``table.visualizacao`` do discente, ``table.listagem`` com as
solicitações e rodapé de autenticação), lido de forma genérica (cabeçalho dinâmico).

Os itens "Solicitar ..." e "Realizar ..." dos mesmos submenus nunca são clicados: só links
cujo texto começa com "Emitir Comprovante"/"Ver Comprovante" (``conferir_link``). Nome e
matrícula do estudante exibidos no comprovante não são devolvidos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import (
    eh_anexo,
    eh_html,
    extensao_de,
    mime_de,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.features._consultas_portal import cabecalho, eh_portal, linhas_tabela, link_na_secao
from sigaa_mcp.features.documentos import _html_autonomo
from sigaa_mcp.features.matricula import Autenticacao, parse_comprovante, separar_componente
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, normalizar, soup_of


@dataclass(frozen=True)
class TipoComprovante:
    chave: str
    descricao: str
    secao: str  # submenu do menu Ensino
    link: str  # texto do item (visualização/emissão do comprovante)


TIPOS: dict[str, TipoComprovante] = {
    t.chave: t
    for t in (
        TipoComprovante(
            "especifica",
            "Solicitações de turma específica",
            "Solicitar Turmas Específicas",
            "Emitir Comprovante de Solicitações",
        ),
        TipoComprovante(
            "ferias",
            "Solicitações de turma de férias",
            "Solicitações de Turma de Férias",
            "Emitir Comprovante de Solicitações",
        ),
        TipoComprovante(
            "pos_graduacao",
            "Solicitação de matrícula em turma de pós-graduação",
            "Solicitar Matrícula em Turma de Pós-graduação",
            "Ver Comprovante de Solicitação de Matrícula",
        ),
    )
}
_SINONIMOS = {
    "especifica": "especifica",
    "turma especifica": "especifica",
    "turmas especificas": "especifica",
    "ensino individual": "especifica",
    "ferias": "ferias",
    "turma de ferias": "ferias",
    "turma ferias": "ferias",
    "pos": "pos_graduacao",
    "pos graduacao": "pos_graduacao",
    "turma de pos graduacao": "pos_graduacao",
}
#: Só itens de visualização/emissão de comprovante podem ser clicados.
_LINK_PERMITIDO = re.compile(r"^(emitir|ver)\s+comprovante\b")
_LINK_PROIBIDO = re.compile(r"\b(solicitar|realizar|cancelar|excluir|remover|confirmar)\b")


# --------------------------------------------------------------------------- modelos


@dataclass
class ItemSolicitacao:
    """Uma linha do comprovante. ``campos`` traz todas as colunas (rótulo do SIGAA -> texto,
    sem colunas pessoais); os demais campos são atalhos quando a coluna existe."""

    componente: str | None = None
    codigo: str | None = None
    carga_horaria: str | None = None
    turma: str | None = None
    situacao: str | None = None
    data: str | None = None
    horarios: list[str] = field(default_factory=list)  # ex.: ["Seg 08:00-09:40"]
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class ComprovanteSolicitacoes:
    tipo: str  # "especifica", "ferias" ou "pos_graduacao"
    descricao: str
    titulo: str | None = None
    numero: str | None = None
    periodo: str | None = None
    emitido_em: str | None = None
    discente: dict[str, str] = field(default_factory=dict)  # curso, status, tipo
    solicitacoes: list[ItemSolicitacao] = field(default_factory=list)
    autenticacao: Autenticacao | None = None
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ComprovanteSolicitacoesBaixado:
    tipo: str
    caminho: str
    tamanho: int
    mime: str
    numero: str | None = None
    periodo: str | None = None
    autenticacao: Autenticacao | None = None


# --------------------------------------------------------------------------- parsers


def normalizar_tipo(tipo: str | None) -> str | None:
    """'específica', 'Turma de Férias', 'pós-graduação'... -> chave de ``TIPOS``."""
    t = normalizar(re.sub(r"[_-]", " ", tipo or ""))
    return _SINONIMOS.get(t)


def conferir_link(texto: str) -> None:
    """Defesa extra: recusa qualquer item que não seja ver/emitir comprovante."""
    t = normalizar(texto)
    if not _LINK_PERMITIDO.match(t) or _LINK_PROIBIDO.search(t):
        raise SigaaError(f"'{clean(texto)}' não é visualização de comprovante e foi recusado.")


def _titulo(soup: BeautifulSoup) -> Tag | None:
    for h in soup.find_all(["h2", "h3", "h4"]):
        if "comprovante" in normalizar(h.get_text(" ")):
            return h
    return None


def _atalho(rotulos: list[str], *prefixos: str) -> str | None:
    for r in rotulos:
        if normalizar(r).startswith(prefixos):
            return r
    return None


def _item(linha: dict[str, str], horarios: dict[str, list[str]]) -> ItemSolicitacao:
    rotulos = list(linha)
    item = ItemSolicitacao(campos=linha)
    if r := _atalho(rotulos, "componente", "disciplina"):
        codigo, nome, ch = separar_componente(linha[r])
        item.codigo, item.componente, item.carga_horaria = codigo, nome or None, ch
    if r := _atalho(rotulos, "turma"):
        item.turma = re.sub(r"^turma\s+", "", linha[r], flags=re.IGNORECASE) or None
    if r := _atalho(rotulos, "situa", "status"):
        item.situacao = linha[r]
    if r := _atalho(rotulos, "data"):
        item.data = linha[r]
    item.horarios = horarios.get(item.codigo or "", [])
    return item


def parse_comprovante_solicitacoes(html: str, tipo: str) -> ComprovanteSolicitacoes:
    """Comprovante de solicitações (ou o portal com a mensagem do SIGAA quando não há).

    Página que não é o portal nem tem título/tabela de comprovante = layout desconhecido.
    """
    info = TIPOS[tipo]
    soup = soup_of(html)
    res = ComprovanteSolicitacoes(tipo=tipo, descricao=info.descricao)
    titulo = _titulo(soup)
    tabelas = [t for t in soup.select("table.listagem") if cabecalho(t)]
    msgs = extract_messages(soup)
    if eh_portal(soup) or (titulo is None and not tabelas):
        if not msgs:
            raise SigaaError(
                f"Comprovante ({info.descricao}) não reconhecido na resposta do SIGAA "
                "(o layout do SIGAA mudou?)."
            )
        res.mensagens = msgs
        return res
    res.titulo = clean(titulo.get_text(" ")) if titulo is not None else None
    try:  # cabeçalho, discente, rodapé e grade de horários: mesmo layout do de matrícula
        base = parse_comprovante(html, tipo)
    except SigaaError:
        base = None
    horarios: dict[str, list[str]] = {}
    if base is not None:
        res.numero, res.periodo, res.emitido_em = base.numero, base.periodo, base.emitido_em
        res.discente, res.autenticacao = base.discente, base.autenticacao
        horarios = {t.codigo: t.horarios for t in base.turmas if t.codigo and t.horarios}
    for tabela in tabelas:
        linhas, vazias = linhas_tabela(tabela)
        res.solicitacoes += [_item(linha, horarios) for linha in linhas]
        msgs += [m for m in vazias if m not in msgs]
    res.mensagens = msgs
    return res


# --------------------------------------------------------------------------- navegação


async def abrir_comprovante(nav: Navegador, tipo: str) -> httpx.Response:
    """Portal → submenu do tipo → item de comprovante (conferido pelo texto antes do clique)."""
    info = TIPOS[tipo]
    conferir_link(info.link)
    portal = await nav.portal()
    link = link_na_secao(portal.text, info.secao, info.link)
    if link is None:
        raise SigaaError(
            f"Link '{info.secao} > {info.link}' não encontrado no menu do portal (o SIGAA mudou?)."
        )
    conferir_link(link.get_text(" "))
    return await nav.clicar_link(portal, link)


async def html_comprovante(client: SigaaClient, tipo: str) -> str:
    async with client.navegar() as nav:
        return (await abrir_comprovante(nav, tipo)).text


def _tipo_valido(tipo: str | None, permitidos: tuple[str, ...]) -> str:
    chave = normalizar_tipo(tipo)
    if chave not in permitidos:
        raise SigaaError(f"Tipo inválido: '{tipo}'. Use {', '.join(permitidos)}.")
    return chave


async def baixar_comprovante_solicitacoes_de(
    client: SigaaClient, tipo: str, pasta: str | None = None
) -> ComprovanteSolicitacoesBaixado:
    """Abre o comprovante e salva (PDF, se o SIGAA mandar arquivo; senão o HTML imprimível,
    com ``<base href>`` e charset para abrir fora do SIGAA)."""
    async with client.navegar() as nav:
        r = await abrir_comprovante(nav, tipo)
    mime = mime_de(r)
    conteudo = r.content
    numero = periodo = None
    autenticacao = None
    if eh_html(r) and not eh_anexo(r):
        comp = parse_comprovante_solicitacoes(r.text, tipo)
        if comp.titulo is None and not comp.solicitacoes:
            msgs = " | ".join(comp.mensagens) or "resposta inesperada"
            raise SigaaError(f"O SIGAA não emitiu o comprovante ({TIPOS[tipo].descricao}): {msgs}")
        numero, periodo, autenticacao = comp.numero, comp.periodo, comp.autenticacao
        url = httpx.URL(str(r.url))
        conteudo = _html_autonomo(conteudo, f"{url.scheme}://{url.host}/", r.charset_encoding)
        mime = "text/html"
    nome = (
        f"comprovante_solicitacoes_{tipo}_{periodo or f'{date.today():%Y-%m-%d}'}"
        f"{extensao_de(r, mime)}"
    )
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "solicitacoes"), nome, conteudo)
    return ComprovanteSolicitacoesBaixado(
        tipo=tipo,
        caminho=str(caminho),
        tamanho=len(conteudo),
        mime=mime,
        numero=numero,
        periodo=periodo,
        autenticacao=autenticacao,
    )


# --------------------------------------------------------------------------- ferramentas


def _resumo(comp: ComprovanteSolicitacoes) -> dict[str, Any]:
    out = to_dict(comp)
    out["total"] = len(comp.solicitacoes)
    if not comp.solicitacoes:
        out["observacao"] = "Nenhuma solicitação no comprovante; veja as mensagens do SIGAA."
    return out


async def _consultar(tipo: str, atualizar: bool) -> dict[str, Any]:
    async def f():
        return _resumo(
            parse_comprovante_solicitacoes(await html_comprovante(get_client(), tipo), tipo)
        )

    return await cached(f"comprovantes_solicitacoes:{tipo}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def comprovante_solicitacoes_turmas(tipo: str = "especifica", atualizar: bool = False) -> Any:
    """Comprovante das solicitações de turma específica ou de turma de férias (Ensino >
    Solicitar Turmas Específicas / Solicitações de Turma de Férias > Emitir Comprovante de
    Solicitações). Somente consulta: não solicita nada.

    Retorna título, número, período, data de emissão, curso/status/tipo do vínculo,
    ``solicitacoes`` (componente, código, carga horária, turma, situação, data, horários e
    todas as colunas do SIGAA em ``campos``), ``total`` e o código de verificação. Sem
    solicitações, ``solicitacoes`` vem vazio com a mensagem do SIGAA em ``mensagens`` (ex.:
    "Ops! O Discente não possui nenhuma solicitação de Específica pendente.").

    Args:
        tipo: "especifica" (padrão; turma específica/ensino individual) ou "ferias".
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    return await _consultar(_tipo_valido(tipo, ("especifica", "ferias")), atualizar)


@ferramenta(SOMENTE_LEITURA)
async def comprovante_solicitacao_pos_graduacao(atualizar: bool = False) -> Any:
    """Comprovante da solicitação de matrícula em turma de pós-graduação (Ensino > Solicitar
    Matrícula em Turma de Pós-graduação > Ver Comprovante de Solicitação de Matrícula).
    Somente consulta: não solicita nada.

    Mesmo formato de ``comprovante_solicitacoes_turmas``. Sem solicitação no semestre,
    ``solicitacoes`` vem vazio com a mensagem do SIGAA (ex.: "Você ainda não solicitou
    matrícula no semestre 2026.2").

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    return await _consultar("pos_graduacao", atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_comprovante_solicitacoes(tipo: str, pasta: str | None = None) -> Any:
    """Salva localmente um comprovante de solicitações (turma específica, turma de férias ou
    matrícula em turma de pós-graduação). Não altera nada no SIGAA.

    O comprovante do SIGAA é uma página de impressão: é salvo como ``.html`` autônomo (abra no
    navegador e imprima/salve em PDF); se o SIGAA devolver um PDF, salva o PDF. Nome:
    ``comprovante_solicitacoes_<tipo>_<período>.html``, sem sobrescrever (acrescenta (1),
    (2)...). Retorna caminho, tamanho, mime, número, período e o código de verificação. Sem
    solicitações, devolve erro com a mensagem do SIGAA e nada é salvo.

    Args:
        tipo: "especifica", "ferias" ou "pos_graduacao".
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/solicitacoes``
            (``~/Downloads/sigaa/solicitacoes``).
    """
    chave = _tipo_valido(tipo, tuple(TIPOS))
    return to_dict(await baixar_comprovante_solicitacoes_de(get_client(), chave, pasta))
