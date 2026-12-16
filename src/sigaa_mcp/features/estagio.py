"""Estágio (somente leitura): mural de vagas e estágios do estudante.

Origem: menu *Estágio* do portal do discente (mapeamento em ``docs/features/estagio.md``):

* *Mural de Vagas* → ``/sigaa/estagio/oferta_estagio/lista.jsf``: tabelas "Ofertas de
  Estágio Encontradas" (do curso do estudante) e "Ofertas de Estágio de Outros Cursos"
  (Título da Oferta, Turno, Vagas Disponíveis, Valor da Bolsa, Fim das Inscrições) + ícone
  "Visualizar Oferta de Estágio" (dados da concedente, carga horária, cursos, descrição);
* *Gerenciar Estágios* → lista "Estagiários Encontrados" (Local de Estágio, Orientador(a),
  Tipo, Período, Data do Cadastro, Status), agrupada por "Instituição: <concedente>". Sem
  estágios, volta ao portal com "Ops! Você não possui Estágios Cadastrados.".

Nunca clica em "Inscrever-se em Processo Seletivo", pré-cadastro, assinaturas, aditivos,
relatórios ou rescisão (``monitoria.ACOES_PROIBIDAS``). O nome/matrícula do estudante
exibidos nas listas não são devolvidos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features.monitoria import (
    abrir_menu,
    breadcrumb,
    cabecalho,
    campos_da_linha,
    celulas,
    eh_linha_cabecalho,
    eh_portal,
    linhas_da_tabela,
    link_icone,
    mensagens,
    norm,
    preencher,
    rotulos_legenda,
    valor,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, datas_hora, formatar_data_hora, soup_of

CAMINHO_MURAL = ("Estágio", "Mural de Vagas")
CAMINHO_GERENCIAR = ("Estágio", "Gerenciar Estágios")
ATALHOS_MURAL = ("Vagas de estágio",)

#: Máximo de ofertas cujo detalhe ("Visualizar Oferta de Estágio") é aberto por consulta.
LIMITE_DETALHES = 8

# --------------------------------------------------------------------------- modelos


@dataclass
class OfertaEstagio:
    """Uma oferta do Mural de Vagas (linha da lista + detalhe da oferta)."""

    titulo: str | None = None
    grupo: str = "seu_curso"  # "seu_curso" | "outros_cursos"
    concedente: str | None = None
    area: str | None = None
    turno: str | None = None
    vagas: str | None = None
    valor_bolsa: str | None = None
    aux_transporte: str | None = None
    carga_horaria: str | None = None
    inicio_inscricoes: str | None = None
    fim_inscricoes: str | None = None
    tipo_convenio: str | None = None
    requisitos: str | None = None
    descricao: str | None = None
    cursos: list[str] = field(default_factory=list)
    contato: dict[str, str] = field(default_factory=dict)
    detalhes_carregados: bool = False
    campos: dict[str, str] = field(default_factory=dict)
    detalhes: dict[str, str] = field(default_factory=dict)


@dataclass
class Estagio:
    """Um estágio de *Gerenciar Estágios* (só consulta)."""

    concedente: str | None = None
    local: str | None = None
    orientador: str | None = None
    supervisor: str | None = None
    tipo: str | None = None
    periodo: str | None = None
    inicio: str | None = None
    fim: str | None = None
    data_cadastro: str | None = None
    situacao: str | None = None
    campos: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------- parsers

_REGRAS_OFERTA = [
    ("titulo", r"^titulo"),
    ("concedente", r"^(concedente|empresa|instituicao|nome da (empresa|instituicao|concedente))"),
    ("area", r"^area"),
    ("turno", r"turno"),
    ("vagas", r"vagas"),
    ("valor_bolsa", r"bolsa"),
    ("aux_transporte", r"transporte"),
    ("carga_horaria", r"carga horaria"),
    ("inicio_inscricoes", r"inicio d[aeo]s? (publicacao|inscri)"),
    ("fim_inscricoes", r"fim d[aeo]s? (inscri|publicacao)"),
    ("tipo_convenio", r"tipo d[eo] convenio"),
    ("requisitos", r"requisit"),
    ("descricao", r"^descri"),
]
_CONTATO = [("responsavel", r"responsavel|contato"), ("email", r"e-?mail"), ("telefone", r"fone")]
_GRUPO_RE = re.compile(r"ofertas? de estagio")


def _grupo(texto: str) -> str | None:
    t = norm(texto)
    if not _GRUPO_RE.search(t):
        return None
    return "outros_cursos" if "outros cursos" in t else "seu_curso"


def _pagina_mural(soup: BeautifulSoup) -> bool:
    h2 = breadcrumb(soup)
    if h2 is not None and "mural de vagas" in norm(h2.get_text(" ")):
        return True
    return any("oferta_estagio" in (f.get("action") or "") for f in soup.find_all("form"))


def parse_mural(html: str) -> tuple[list[tuple[OfertaEstagio, Tag | None]], list[str]]:
    """*Estágio > Mural de Vagas*: ofertas (com o link "Visualizar Oferta de Estágio") e
    mensagens. Vazio: só o texto explicativo (lista vazia, sem erro)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    if not _pagina_mural(soup):
        raise SigaaError(
            "Página 'Mural de Vagas' em formato inesperado (o layout do SIGAA mudou?)."
        )
    legenda = rotulos_legenda(soup)
    out: list[tuple[OfertaEstagio, Tag | None]] = []
    for tabela in soup.select("table.listagem"):
        cap = tabela.find("caption")
        grupo = (_grupo(cap.get_text(" ")) if cap else None) or "seu_curso"
        cab: list[str] = []
        for tr in linhas_da_tabela(tabela):
            cels = celulas(tr)
            if not cels or tr.find_parent("tfoot") is not None:
                continue
            if len(cels) == 1:
                t = clean(cels[0].get_text(" "))
                if g := _grupo(t):
                    grupo = g
                elif (v := valor(t)) and v not in msgs:
                    msgs.append(v)
                continue
            if eh_linha_cabecalho(tr):
                cab = cabecalho(cels)
                continue
            campos = campos_da_linha(cab, tr)
            if not campos:
                continue
            o = OfertaEstagio(grupo=grupo, campos=campos)
            preencher(o, campos, _REGRAS_OFERTA)
            out.append((o, link_icone(tr, r"visualizar", legenda)))
    return out, msgs


def parse_oferta(html: str) -> tuple[dict[str, str], list[str], dict[str, str]]:
    """Detalhe "Dados da Oferta de Estágio": pares rótulo → valor (o "Nome" da seção da
    instituição vira "Concedente"; a seção "Dados do Discente" é ignorada), cursos para os
    quais as vagas são ofertadas e textos de seção (descrição, requisitos)."""
    soup = soup_of(html)
    h2 = breadcrumb(soup)
    trs = h2.find_all_next("tr") if h2 is not None else soup.find_all("tr")
    pares: dict[str, str] = {}
    cursos: list[str] = []
    textos: dict[str, str] = {}
    secao = ""
    for tr in trs:
        if tr.find("tr") is not None or tr.find_parent("tfoot") is not None:
            continue
        cels = celulas(tr)
        if not cels:
            continue
        if len(cels) == 1:
            c = cels[0]
            t = clean(c.get_text(" "))
            if not t:
                continue
            if "subFormulario" in (c.get("class") or []) or (
                c.name == "th" and norm(t) != "cursos"
            ):
                secao = t
            elif c.name == "th":
                continue  # cabeçalho "Cursos" da subtabela
            elif "curso" in norm(secao):
                cursos.append(t)
            elif secao and "discente" not in norm(secao):
                chave = secao
                textos[chave] = (textos[chave] + "\n" + t) if chave in textos else t
            continue
        if "discente" in norm(secao):
            continue
        for i, c in enumerate(cels[:-1]):
            rotulo = clean(c.get_text(" "))
            if not rotulo.endswith(":"):
                continue
            rotulo = rotulo.rstrip(":").strip()
            v = valor(cels[i + 1].get_text(" "))
            if not rotulo or not v:
                continue
            if norm(rotulo) == "nome" and re.search(r"institui|concedente|empresa", norm(secao)):
                rotulo = "Concedente"
            elif norm(rotulo) in {"nome", "matricula", "cpf"}:
                continue
            pares.setdefault(rotulo, v)
    return pares, cursos, textos


def aplicar_oferta(o: OfertaEstagio, html: str) -> None:
    pares, cursos, textos = parse_oferta(html)
    o.detalhes = pares
    o.cursos = cursos
    preencher(o, pares, _REGRAS_OFERTA)
    for secao, texto in textos.items():
        s = norm(secao)
        if "requisit" in s and o.requisitos is None:
            o.requisitos = texto
        elif "descri" in s and o.descricao is None:
            o.descricao = texto
        else:
            o.detalhes.setdefault(secao, texto)
    contato: dict[str, str] = {}
    for rotulo, v in pares.items():
        r = norm(rotulo)
        for chave, rx in _CONTATO:
            if chave not in contato and re.search(rx, r):
                contato[chave] = v
                break
    o.contato = contato
    o.detalhes_carregados = True


_REGRAS_ESTAGIO = [
    ("concedente", r"^(concedente|instituicao|empresa)"),
    ("local", r"^local"),
    ("orientador", r"orientador"),
    ("supervisor", r"supervisor"),
    ("tipo", r"^tipo"),
    ("periodo", r"^periodo|vigencia"),
    ("data_cadastro", r"cadastro"),
    ("situacao", r"^(status|situa)"),
]
_INSTITUICAO_RE = re.compile(r"^\s*institui[çc][ãa]o\s*:\s*(?P<nome>.+)$", re.IGNORECASE)


def _datas(texto: str | None) -> tuple[str | None, str | None]:
    dts = datas_hora(texto)
    if not dts:
        return None, None
    fmt = [(formatar_data_hora(d) or "")[:10] for d in dts]
    return fmt[0], (fmt[1] if len(fmt) > 1 else None)


def parse_estagios(html: str) -> tuple[list[Estagio], list[str]]:
    """*Estágio > Gerenciar Estágios*: estágios agrupados por "Instituição: <concedente>".
    Sem estágios: volta ao portal com "Ops! Você não possui Estágios Cadastrados."."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    tabelas = soup.select("table.listagem")
    if not tabelas:
        if msgs:
            return [], msgs
        raise SigaaError(
            "Página 'Gerenciar Estágios' em formato inesperado (o layout do SIGAA mudou?)."
        )
    out: list[Estagio] = []
    for tabela in tabelas:
        cab: list[str] = []
        concedente: str | None = None
        for tr in linhas_da_tabela(tabela):
            cels = celulas(tr)
            if not cels or tr.find_parent("tfoot") is not None:
                continue
            if len(cels) == 1:
                t = clean(cels[0].get_text(" "))
                if m := _INSTITUICAO_RE.match(t):
                    concedente = clean(m.group("nome"))
                elif (v := valor(t)) and v not in msgs:
                    msgs.append(v)
                continue
            if eh_linha_cabecalho(tr):
                cab = cabecalho(cels)
                continue
            campos = campos_da_linha(cab, tr)
            if len(campos) < 2:
                continue  # linha de menu/ícones
            e = Estagio(campos=campos)
            preencher(e, campos, _REGRAS_ESTAGIO)
            e.concedente = e.concedente or concedente
            e.inicio, e.fim = _datas(e.periodo)
            out.append(e)
    return out, msgs


# --------------------------------------------------------------------------- navegação


def eh_detalhe_oferta(html: str) -> bool:
    """A página é o detalhe de uma oferta ("Dados da Oferta de Estágio")?"""
    soup = soup_of(html)
    if eh_portal(soup):
        return False
    pares, _, _ = parse_oferta(html)
    return "dados da oferta" in norm(soup.get_text(" ")) or any(
        norm(k).startswith("titulo") for k in pares
    )


async def _abrir_mural(nav: Navegador) -> httpx.Response:
    portal = await nav.portal()
    return await abrir_menu(nav, portal, CAMINHO_MURAL, ATALHOS_MURAL)


def modo_curso(curso: str | None) -> str:
    """ "seu" (padrão: só as ofertas do curso do estudante), "todos" ou "nome" (filtra pelos
    cursos atendidos)."""
    c = norm(curso)
    if c in {"", "seu", "meu", "seu curso", "meu curso"}:
        return "seu"
    if c in {"todos", "todas", "outros", "outros cursos"}:
        return "todos"
    return "nome"


def casa_termo(o: OfertaEstagio, termo: str) -> bool:
    alvo = norm(termo)
    textos = [o.titulo, o.concedente, o.area, o.descricao, o.requisitos]
    textos += [*o.campos.values(), *o.detalhes.values()]
    return any(alvo in norm(t) for t in textos)


def casa_curso(o: OfertaEstagio, curso: str) -> bool:
    alvo = norm(curso)
    return any(alvo in norm(c) for c in [*o.cursos, o.titulo])


async def _detalhar(
    nav: Navegador, lista: httpx.Response, candidatos: list[tuple[OfertaEstagio, Tag | None]]
) -> list[str]:
    """Abre "Visualizar Oferta de Estágio" das primeiras ``LIMITE_DETALHES`` ofertas, a
    partir da mesma lista. Se a lista perder o estado, reabre o mural uma vez."""
    observacoes: list[str] = []
    recarregou = False
    for i, (o, a) in enumerate(candidatos):
        if a is None:
            continue
        if i >= LIMITE_DETALHES:
            observacoes.append(
                f"Detalhes (concedente, cursos, descrição) abertos só para as "
                f"{LIMITE_DETALHES} primeiras ofertas; refine com 'termo'."
            )
            break
        det = await nav.clicar_link(lista, a)
        if not eh_detalhe_oferta(det.text) and not recarregou:
            recarregou = True
            lista = await _abrir_mural(nav)
            novos, _ = parse_mural(lista.text)
            a = next((lk for n, lk in novos if n.campos == o.campos and lk is not None), None)
            if a is not None:
                det = await nav.clicar_link(lista, a)
        if not eh_detalhe_oferta(det.text):
            observacoes.append("Não foi possível abrir o detalhe das ofertas.")
            break
        aplicar_oferta(o, det.text)
    return observacoes


async def buscar_vagas(
    client: SigaaClient, termo: str | None = None, curso: str | None = None
) -> dict[str, Any]:
    termo = clean(termo) or None
    modo = modo_curso(curso)
    async with client.navegar() as nav:
        lista = await _abrir_mural(nav)
        itens, msgs = parse_mural(lista.text)
        candidatos = [(o, a) for o, a in itens if modo != "seu" or o.grupo == "seu_curso"]
        # muitas ofertas: o termo é conferido antes nas colunas da lista (menos detalhes)
        if termo and len(candidatos) > LIMITE_DETALHES:
            candidatos = [(o, a) for o, a in candidatos if casa_termo(o, termo)]
        observacoes = await _detalhar(nav, lista, candidatos)
    ofertas = [o for o, _ in candidatos]
    if termo:
        ofertas = [o for o in ofertas if casa_termo(o, termo)]
    if modo == "nome" and curso:
        ofertas = [o for o in ofertas if casa_curso(o, curso)]
        if any(not o.detalhes_carregados for o, _ in candidatos):
            observacoes.append(
                "O filtro de curso confere os cursos atendidos só nas ofertas com detalhes "
                "carregados (nas demais, só o título)."
            )
    outros = sum(1 for o, _ in itens if o.grupo == "outros_cursos")
    out: dict[str, Any] = {
        "total": len(ofertas),
        "ofertas": to_dict(ofertas),
        "ofertas_do_seu_curso": len(itens) - outros,
        "ofertas_de_outros_cursos": outros,
        "mensagens": msgs,
    }
    if not itens:
        out["observacao"] = "Nenhuma oferta de estágio aberta no Mural de Vagas."
    elif modo == "seu" and outros:
        out["observacao"] = (
            "Mostrando só as ofertas do seu curso; use curso='todos' para incluir as de "
            "outros cursos."
        )
    if observacoes:
        out["observacoes"] = observacoes
    return out


async def buscar_estagios(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        r = await abrir_menu(nav, portal, CAMINHO_GERENCIAR)
    estagios, msgs = parse_estagios(r.text)
    return {"total": len(estagios), "estagios": to_dict(estagios), "mensagens": msgs}


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def vagas_estagio(
    termo: str | None = None, curso: str | None = None, atualizar: bool = False
) -> Any:
    """Ofertas de estágio abertas no Mural de Vagas do SIGAA (Estágio > Mural de Vagas).

    Retorna ``ofertas`` com título, concedente (empresa/instituição), área, turno, vagas,
    valor da bolsa, auxílio-transporte, carga horária, período de inscrição
    (``inicio_inscricoes``/``fim_inscricoes``), tipo de convênio, requisitos, descrição,
    cursos atendidos e contato institucional da concedente; ``ofertas_do_seu_curso``,
    ``ofertas_de_outros_cursos`` e ``mensagens``. Lista vazia = nenhuma oferta aberta. Não
    se inscreve em nenhuma oferta (a inscrição é feita pelo próprio estudante no SIGAA).

    Args:
        termo: filtra por texto no título, concedente, área ou descrição.
        curso: padrão (vazio) = só as ofertas do seu curso; "todos" = inclui as ofertas de
            outros cursos; outro texto (ex.: "computação") = ofertas cujos cursos atendidos
            contêm esse nome.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_vagas(get_client(), termo, curso)

    return await cached(f"estagio:vagas:{norm(termo)}:{norm(curso)}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def meus_estagios(atualizar: bool = False) -> Any:
    """Estágios do estudante cadastrados no SIGAA (Estágio > Gerenciar Estágios), só para
    consulta: concedente, local, orientador, supervisor (se exibido), tipo, período
    (``inicio``/``fim``), data do cadastro e situação (ex.: "APROVADO", "EM ANÁLISE...").

    Sem estágios, devolve lista vazia e a mensagem do SIGAA ("Você não possui Estágios
    Cadastrados."). Não assina termos, não cadastra relatórios nem altera nada.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_estagios(get_client())

    return await cached("estagio:meus", f, atualizar)
