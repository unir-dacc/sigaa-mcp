"""Ouvidoria (acompanhar manifestações) e processos protocolados do estudante (consulta).

Origem: portal do discente > Outros (mapeamento em ``docs/features/ouvidoria.md``):

* Ouvidoria > "Acompanhar Manifestações" (``/sigaa/ouvidoria/Manifestacao/discente/
  acompanhar.jsf``): ``table.listagem`` "Manifestações Encontradas(n)" com uma
  ``table.listagem`` aninhada por grupo ("Minhas Manifestações", "Manifestações Copiadas Para
  Mim"), linhas de dados feitas de ``th``, o botão-imagem "Visualizar Detalhes da
  Manifestação" (lido por ``ler_manifestacao``) e o ícone "Responder Pedido de
  Esclarecimento" (nunca acionado aqui; veja ``comunicacao_escrita``);
* "Consultar Processos do Aluno": sem processos, o SIGAA volta ao portal com "Ops! Não existe
  nenhum processo cujo identificador é sua matricula. Matricula: ..." (a matrícula é
  removida da mensagem).

Somente leitura. Abrir uma manifestação ("Entrar em Contato") e responder pedidos de
esclarecimento ficam em ``features/comunicacao_escrita.py`` (ações de escrita com prévia e
confirmação). Dados pessoais (manifestante, CPF, e-mail, telefone) não são devolvidos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, soup_of

from . import _outros

MENU_MANIFESTACOES = "Acompanhar Manifestações"
MENU_PROCESSOS = "Consultar Processos do Aluno"


@dataclass
class Manifestacao:
    """Uma manifestação. ``campos`` traz todas as colunas da lista (rótulo -> texto)."""

    protocolo: str | None = None
    assunto: str | None = None
    data: str | None = None
    situacao: str | None = None
    #: grupo da lista: "Minhas Manifestações" ou "Manifestações Copiadas Para Mim".
    grupo: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class Processo:
    """Um processo protocolado. ``campos`` traz todas as colunas (rótulo -> texto)."""

    numero: str | None = None
    assunto: str | None = None
    data: str | None = None
    situacao: str | None = None
    unidade_atual: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


@dataclass
class DetalheManifestacao:
    protocolo: str | None = None
    assunto: str | None = None
    situacao: str | None = None
    manifestacao: str | None = None
    resposta: str | None = None
    campos: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


_PROTOCOLO = (r"protocolo", r"^n(umero|o\b|º|°)", r"^codigo", r"^identifica")
_ASSUNTO = (r"^assunto", r"^titulo", r"^categoria")
_DATA = (r"^data", r"cadastr", r"autuac", r"^abert")
_SITUACAO = (r"^situa", r"^status", r"^estado")


def _total_caption(soup) -> int | None:
    cap = soup.select_one("table.listagem caption")
    m = re.search(r"\((\d+)\)", clean(cap.get_text(" "))) if cap is not None else None
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------- parsers


def _linhas_manifestacoes(html: str) -> tuple[list[tuple[Manifestacao, Any]], list[str]]:
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        return [], msgs
    if soup.select_one("table.listagem") is None:
        if msgs:
            return [], msgs
        raise SigaaError("Página de manifestações sem lista (o layout do SIGAA mudou?).")
    # tabelas aninhadas com linhas de ``th`` (acompanhar.jsp): com ``linhas_listagem`` a
    # tabela interna inteira virava uma "mensagem" e a lista saía vazia.
    linhas, vazias = _outros.linhas_listagem_aninhada(soup)
    out = []
    for ln in linhas:
        c = ln.campos
        m = Manifestacao(
            protocolo=_outros.atalho(c, *_PROTOCOLO),
            assunto=_outros.atalho(c, *_ASSUNTO),
            data=_outros.atalho(c, *_DATA),
            situacao=_outros.atalho(c, *_SITUACAO),
            grupo=ln.grupo,
            campos=c,
        )
        out.append((m, ln.tr))
    return out, msgs + [v for v in vazias if v not in msgs]


def parse_manifestacoes(html: str) -> tuple[list[Manifestacao], list[str]]:
    """Manifestações da lista "Manifestações Encontradas(n)" (tabelas aninhadas por grupo,
    células ``th``) e mensagens do SIGAA."""
    linhas, msgs = _linhas_manifestacoes(html)
    return [m for m, _ in linhas], msgs


def parse_processos(html: str) -> tuple[list[Processo], list[str]]:
    """Processos do aluno (``table.listagem``, cabeçalho dinâmico) e mensagens. Sem
    processos, o SIGAA devolve o portal com "Ops!" (só mensagens)."""
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        return [], msgs
    if soup.select_one("table.listagem") is None:
        if msgs:
            return [], msgs
        raise SigaaError("Página de processos sem lista (o layout do SIGAA mudou?).")
    linhas, vazias = _outros.linhas_listagem(soup)
    out = []
    for ln in linhas:
        c = ln.campos
        out.append(
            Processo(
                numero=_outros.atalho(c, r"^processo", *_PROTOCOLO),
                assunto=_outros.atalho(c, *_ASSUNTO),
                data=_outros.atalho(c, *_DATA),
                situacao=_outros.atalho(c, *_SITUACAO),
                unidade_atual=_outros.atalho(
                    c, r"unidade atual", r"^localiza", r"^unidade de destino", r"^unidade"
                ),
                campos=c,
            )
        )
    return out, msgs + [v for v in vazias if v not in msgs]


def parse_detalhe_manifestacao(html: str) -> DetalheManifestacao:
    """Página "Visualizar Detalhes da Manifestação": pares rótulo/valor (sem dados do
    manifestante), texto da manifestação e resposta."""
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        raise SigaaError(
            "O SIGAA não abriu a manifestação" + (f": {' '.join(msgs)}" if msgs else ".")
        )
    campos = _outros.pares_rotulo_valor(soup.select_one("#conteudo") or soup)
    if not campos:
        raise SigaaError("Página de detalhes da manifestação sem dados (o layout mudou?).")
    return DetalheManifestacao(
        protocolo=_outros.atalho(campos, *_PROTOCOLO),
        assunto=_outros.atalho(campos, *_ASSUNTO),
        situacao=_outros.atalho(campos, *_SITUACAO),
        manifestacao=_outros.atalho(campos, r"^manifestacao$", r"^mensagem", r"^texto", r"^descri"),
        resposta=_outros.atalho(campos, r"^resposta$", r"^resposta", r"^parecer", r"^despacho"),
        campos=campos,
        mensagens=msgs,
    )


# --------------------------------------------------------------------------- navegação


async def listar_manifestacoes(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_MANIFESTACOES)
    mans, msgs = parse_manifestacoes(pagina.text)
    total = _total_caption(soup_of(pagina.text))
    return {
        "total": len(mans) if total is None else total,
        "manifestacoes": to_dict(mans),
        "mensagens": msgs,
        "observacao": (
            "Nenhuma manifestação cadastrada; veja as mensagens do SIGAA."
            if not mans
            else "Use ler_manifestacao com o protocolo para ver detalhes e resposta."
        ),
    }


async def ler(client: SigaaClient, protocolo: str) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_MANIFESTACOES)
        linhas, msgs = _linhas_manifestacoes(pagina.text)
        if not linhas:
            raise SigaaError(
                "Não há manifestações para abrir" + (f": {' '.join(msgs)}" if msgs else ".")
            )

        man, tr = _outros.escolher(
            linhas,
            protocolo,
            lambda it: it[0].protocolo or it[0].assunto or " ".join(it[0].campos.values()),
            "manifestação",
            lambda it: list(it[0].campos.values()),
        )
        resp = await _outros.abrir_visualizar(nav, pagina, tr)
    det = parse_detalhe_manifestacao(resp.text)
    det.protocolo = det.protocolo or man.protocolo
    det.assunto = det.assunto or man.assunto
    det.situacao = det.situacao or man.situacao
    return to_dict(det)


async def listar_processos(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_PROCESSOS)
    procs, msgs = parse_processos(pagina.text)
    return {
        "total": len(procs),
        "processos": to_dict(procs),
        "mensagens": msgs,
        "observacao": (
            "Nenhum processo encontrado; veja as mensagens do SIGAA."
            if not procs
            else "'campos' traz todas as colunas exibidas pelo SIGAA."
        ),
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def manifestacoes_ouvidoria(atualizar: bool = False) -> Any:
    """Manifestações do estudante à Ouvidoria (Outros > Ouvidoria > Acompanhar
    Manifestações): protocolo (Número/Ano), título (em 'assunto'), data de cadastro,
    situação e grupo ("Minhas Manifestações" ou "Manifestações Copiadas Para Mim") de cada
    uma, com todas as colunas em 'campos'. Lista vazia + mensagens = nenhuma manifestação.
    Só consulta: para ver detalhes e resposta use ler_manifestacao; para abrir manifestação
    ou responder pedido de esclarecimento, abrir_manifestacao_ouvidoria e
    responder_esclarecimento_ouvidoria.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await listar_manifestacoes(get_client())

    return await cached("ouvidoria:manifestacoes", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def ler_manifestacao(protocolo: str, atualizar: bool = False) -> Any:
    """Detalhes e resposta de uma manifestação à Ouvidoria (ícone "Visualizar Detalhes da
    Manifestação"): protocolo, assunto, situação, texto da manifestação, resposta e os demais
    campos exibidos (sem dados pessoais). Só consulta; para responder pedido de
    esclarecimento use responder_esclarecimento_ouvidoria.

    Args:
        protocolo: protocolo/número como aparece em manifestacoes_ouvidoria, um trecho único
            (ex.: assunto) ou a posição na lista ("1" = primeira).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await ler(get_client(), protocolo)

    return await cached(f"ouvidoria:manifestacao:{_outros.norm(protocolo)}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def processos_aluno(atualizar: bool = False) -> Any:
    """Processos protocolados em nome do estudante (Outros > Consultar Processos do Aluno):
    número, assunto, data, situação e unidade atual, com todas as colunas em 'campos'.
    Lista vazia + mensagens = nenhum processo (ex.: "Não existe nenhum processo cujo
    identificador é sua matricula.").

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await listar_processos(get_client())

    return await cached("ouvidoria:processos", f, atualizar)
