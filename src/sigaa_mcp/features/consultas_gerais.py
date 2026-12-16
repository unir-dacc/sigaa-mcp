"""Consultas gerais do ensino: componentes curriculares, estrutura curricular, optativas,
turmas ofertadas, cursos e unidades acadêmicas.

Origem: menu *Ensino > Consultas Gerais* do portal do discente (mapeamento em
``docs/features/consultas_gerais.md``). Somente leitura: as ferramentas só enviam os
**formulários de busca** dessas páginas (nada é solicitado nem alterado no SIGAA).

A estrutura curricular reaproveita a navegação de ``features/integralizacao.py``
("Consultar Estrutura Curricular" + identificação do currículo do estudante).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features import integralizacao as ig
from sigaa_mcp.features.plano_curso import parse_programa
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    normalizar_periodo,
    parse_relatorio_notas,
    soup_of,
)

LINK_COMPONENTE = "Consultar Componente Curricular"
LINK_TURMA = "Consultar Turma"
LINK_CURSO = "Consultar Curso"
LINK_UNIDADES = "Consultar Unidades Acadêmicas"

#: Código de componente curricular (ex.: DIN00059, ABC1234).
CODIGO_RE = re.compile(r"^[A-Za-z]{2,6}\d{2,6}[A-Za-z]?$")
#: Máximo de linhas devolvidas em listas de resultados (evita respostas gigantes).
LIMITE_LISTA = 50
#: Tempo máximo (s) das buscas, que podem ser lentas no SIGAA.
TIMEOUT_BUSCA = 90

# --------------------------------------------------------------------------- utilitários


def _norm(texto: str | None) -> str:
    """Minúsculas, sem acentos e com espaços simples (para comparar rótulos e nomes)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def _valor(texto: str | None) -> str | None:
    """Texto limpo; vazio, "-" ou "--" viram ``None``."""
    t = clean(texto)
    return None if t in {"", "-", "--", "---"} else t


#: Avisos do sistema que aparecem em toda página (mesmo critério de ``parsers``).
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive as listas sem classe dentro dos alertas do portal beta.

    ``parsers.extract_messages`` ignora o ``<ul>`` sem classe de
    ``#painel-mensagens div.alert`` (ex.: "Ops! Você não realizou nenhuma solicitação..." e
    "Nenhuma turma encontrada..."); aqui esses itens entram, sem os avisos globais.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    out = list(extract_messages(soup))
    for li in soup.select("#painel-mensagens li"):
        t = clean(li.get_text(" "))
        if t and t not in out and not _GLOBAL_RE.search(t):
            out.append(t)
    return out


def _campos(form: Tag) -> dict[str, str]:
    """Campos que o navegador enviaria (checkbox marcado sem ``value`` vai como "on")."""
    data = jsf.form_fields(form)
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name") in data and not cb.has_attr("value"):
            data[cb["name"]] = "on"
    return data


def _form(pagina: httpx.Response, form_id: str, descricao: str) -> Tag:
    soup = soup_of(pagina.text)
    try:
        return jsf.find_form(soup, form_id)
    except jsf.JsfError as e:
        msgs = mensagens(soup)
        raise SigaaError(
            f"Formulário de {descricao} não encontrado"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        ) from e


def _campo_da_linha(form: Tag, checkbox: str, tipo: str = "text") -> str:
    """Nome do campo (``input`` de ``tipo`` ou ``select``) na mesma linha do checkbox que o
    habilita. Os nomes desses campos têm ids ``j_id_jsp_*``, que mudam por versão."""
    cb = form.find("input", attrs={"name": checkbox})
    tr = cb.find_parent("tr") if cb is not None else None
    el = None
    if tr is not None:
        el = (
            tr.find("select")
            if tipo == "select"
            else tr.find("input", attrs={"type": tipo, "name": True})
        )
    if el is None:
        raise SigaaError(f"Campo '{checkbox}' do formulário de busca não encontrado.")
    return el["name"]


def _botao(form: Tag, texto: str = "Buscar") -> tuple[str, str]:
    for b in form.find_all("input", attrs={"type": "submit"}):
        if _norm(b.get("value")) == _norm(texto) and b.get("name"):
            return b["name"], b.get("value", texto)
    raise SigaaError(f"Botão '{texto}' do formulário de busca não encontrado.")


def _submissao(pagina: httpx.Response, form: Tag, data: dict[str, str]) -> jsf.FormSubmission:
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=data)


def _opcao(select: Tag, texto: str, descricao: str) -> str:
    """Valor da opção do ``select`` cujo texto casa com ``texto`` (sem acento/maiúsculas):
    igual > começa com > contém. Ambíguo ou inexistente -> ``SigaaError`` com opções."""
    alvo = _norm(texto)
    opcoes = [
        (o.get("value") or "", _norm(o.get_text(" ")), clean(o.get_text(" ")))
        for o in select.find_all("option")
    ]
    # "-- SELECIONE --" e "TODAS" (valor 0) não são filtros
    opcoes = [o for o in opcoes if o[0] not in {"", "0"} and not o[2].startswith("-")]
    for criterio in (
        lambda t: t == alvo,
        lambda t: t.startswith(alvo),
        lambda t: alvo in t,
    ):
        achadas = [o for o in opcoes if criterio(o[1])]
        if len(achadas) == 1:
            return achadas[0][0]
        if len(achadas) > 1:
            nomes = "; ".join(o[2] for o in achadas[:10])
            mais = f" (e mais {len(achadas) - 10})" if len(achadas) > 10 else ""
            raise SigaaError(f"'{texto}' corresponde a vários {descricao}: {nomes}{mais}.")
    raise SigaaError(f"{descricao.capitalize()} '{texto}' não encontrado nas opções do SIGAA.")


def _cabecalho(tabela: Tag) -> list[str]:
    """Rótulos (normalizados) das colunas, expandindo ``colspan``."""
    tr = tabela.select_one("thead tr") or tabela.find("tr")
    cab: list[str] = []
    if tr is None:
        return cab
    for c in tr.find_all(["th", "td"], recursive=False):
        cab += [_norm(c.get_text(" "))] * int(c.get("colspan") or 1)
    return cab


def _linhas_corpo(tabela: Tag) -> list[Tag]:
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("thead") is None and tr.find_parent("table") is tabela
    ]


def _par_codigo_nome(texto: str) -> tuple[str, str]:
    codigo, _, nome = clean(texto).partition(" - ")
    return clean(codigo), clean(nome)


# --------------------------------------------------------------------------- modelos


@dataclass
class ComponenteEncontrado:
    """Uma linha de "Componentes Curriculares Encontrados"."""

    codigo: str
    nome: str
    ch_total: str | None = None
    tipo: str | None = None
    modalidade: str | None = None
    ativo: bool | None = None


@dataclass
class ComponenteRef:
    codigo: str
    nome: str | None = None


@dataclass
class Requisito:
    """Expressão de pré/co-requisito ou equivalência, como o SIGAA mostra
    (ex.: "( ( ABC0001 ) OU ( ABC0002 ) )"), e os componentes citados."""

    expressao: str
    componentes: list[ComponenteRef] = field(default_factory=list)


@dataclass
class CurriculoDoComponente:
    """Currículo em que o componente aparece (tabela "Currículos" do detalhe)."""

    codigo: str
    ano_periodo: str | None = None
    matriz: str | None = None
    obrigatoria: bool | None = None
    periodo_sugerido: int | None = None  # 0 = sem período (em geral, optativa)
    ativo: bool | None = None


@dataclass
class DetalheComponente:
    codigo: str | None = None
    nome: str | None = None
    tipo: str | None = None
    modalidade: str | None = None
    unidade: str | None = None
    ch_total: int | None = None
    cargas_horarias: dict[str, int] = field(default_factory=dict)  # só as não nulas
    ementa: str | None = None
    quantidade_avaliacoes: int | None = None
    pre_requisitos: Requisito | None = None
    co_requisitos: Requisito | None = None
    equivalencias: Requisito | None = None
    equivalente_de: list[ComponenteRef] = field(default_factory=list)
    curriculos: list[CurriculoDoComponente] = field(default_factory=list)
    outros: dict[str, str] = field(default_factory=dict)


@dataclass
class TurmaOfertada:
    componente_codigo: str | None
    componente_nome: str | None
    periodo: str | None = None
    turma: str | None = None
    docentes: list[str] = field(default_factory=list)
    tipo: str | None = None
    modalidade: str | None = None
    situacao: str | None = None
    horario: str | None = None
    datas: str | None = None  # "dd/mm/aaaa - dd/mm/aaaa" do horário
    local: str | None = None
    matriculados: int | None = None
    capacidade: int | None = None
    vagas: int | None = None
    nivel: str | None = None


@dataclass
class Curso:
    nome: str
    nivel: str | None = None
    coordenador: str | None = None


@dataclass
class UnidadeAcademica:
    codigo: str | None
    nome: str
    sigla: str | None = None
    tipo: str | None = None
    ativa: bool | None = None


# --------------------------------------------------------------------------- parsers


def _sim_nao(texto: str | None) -> bool | None:
    t = _norm(texto)
    if not t:
        return None
    if t.startswith("s"):
        return True
    if t.startswith("n"):
        return False
    return None


def parse_lista_componentes(html: str) -> tuple[list[ComponenteEncontrado], dict[str, Tag]]:
    """Resultado da busca de componentes (``table.listagem`` "Componentes Curriculares
    Encontrados (n)"). Devolve as linhas e, por código, a ``<tr>`` com os links-ícone."""
    soup = soup_of(html)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if _cabecalho(t)[:1] and _cabecalho(t)[0].startswith("cod")
        ),
        None,
    )
    if tabela is None:
        return [], {}
    cab = _cabecalho(tabela)
    componentes: list[ComponenteEncontrado] = []
    linhas: dict[str, Tag] = {}
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead") is not None:
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2 or not clean(tds[0].get_text()):
            continue
        d = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}
        codigo = clean(tds[0].get_text(" "))
        componentes.append(
            ComponenteEncontrado(
                codigo=codigo,
                nome=d.get("nome") or clean(tds[1].get_text(" ")),
                ch_total=_valor(d.get("ch total")),
                tipo=_valor(d.get("tipo")),
                modalidade=_valor(next((v for k, v in d.items() if k.startswith("mod")), None)),
                ativo=_sim_nao(d.get("ativo")),
            )
        )
        linhas.setdefault(codigo.upper(), tr)
    return componentes, linhas


def _requisito(td: Tag) -> Requisito | None:
    expressao = _valor(td.get_text(" "))
    if expressao is None:
        return None
    refs: list[ComponenteRef] = []
    for ac in td.find_all(["acronym", "abbr"]):
        codigo, nome = _par_codigo_nome(ac.get("title") or ac.get_text())
        codigo = codigo or clean(ac.get_text())
        if codigo and all(r.codigo != codigo for r in refs):
            refs.append(ComponenteRef(codigo=codigo, nome=nome or None))
    return Requisito(expressao=expressao, componentes=refs)


def _inteiro(texto: str | None) -> int | None:
    m = re.search(r"\d+", clean(texto))
    return int(m.group(0)) if m else None


#: Rótulos do detalhe do componente. O SIGAA da UNIR serve essa página com os acentos
#: perdidos ("Cdigo:", "Pr-Requisitos:"), por isso as regexes toleram letras faltando.
_ROTULOS_DETALHE = (
    (re.compile(r"^tipo"), "tipo"),
    (re.compile(r"^modalidade"), "modalidade"),
    (re.compile(r"^unidade"), "unidade"),
    (re.compile(r"^c\w?digo"), "codigo"),
    (re.compile(r"^nome"), "nome"),
    (re.compile(r"^pr\w?\W*requisito"), "pre_requisitos"),
    (re.compile(r"^co\W*requisito"), "co_requisitos"),
    (re.compile(r"^equival"), "equivalencias"),
    (re.compile(r"^ementa"), "ementa"),
    (re.compile(r"^quantidade de avalia"), "quantidade_avaliacoes"),
)


#: Rótulos de "outros" com os acentos restaurados (a página vem sem eles).
_ROTULOS_OUTROS = (
    (re.compile(r"^excluir da avalia"), "Excluir da Avaliação Institucional"),
    (re.compile(r"^matricul\w*vel"), "Matriculável On-Line"),
    (re.compile(r"^hor\w*rio flex\w*vel da turma"), "Horário Flexível da Turma"),
    (re.compile(r"^hor\w*rio flex\w*vel do docente"), "Horário Flexível do Docente"),
    (re.compile(r"^pode criar turma"), "Pode Criar Turma Sem Solicitação"),
    (re.compile(r"^exige hor"), "Exige Horário"),
)


def _rotulo_outros(rotulo: str) -> str:
    n = _norm(rotulo)
    return next((bom for rx, bom in _ROTULOS_OUTROS if rx.search(n)), rotulo)


def _cargas_horarias(tabela: Tag, det: DetalheComponente) -> None:
    for tr in tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) != 2:
            continue
        for extra in tds[0].select("div.popUp, span, img"):
            extra.decompose()
        rotulo = clean(tds[0].get_text(" "))
        ch = _inteiro(tds[1].get_text(" "))
        if not rotulo or ch is None:
            continue
        if _norm(rotulo).startswith("total de carga horaria do componente"):
            det.ch_total = ch
        elif ch and not _norm(rotulo).startswith(("subtotal", "total")):
            det.cargas_horarias[rotulo] = ch


def _curriculos(tabela: Tag) -> list[CurriculoDoComponente]:
    out: list[CurriculoDoComponente] = []
    for tr in _linhas_corpo(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2:
            continue

        def col(classe: str, i: int, tds: list[Tag] = tds) -> str | None:
            td = next((t for t in tds if classe in (t.get("class") or [])), None)
            if td is None and i < len(tds):
                td = tds[i]
            return _valor(td.get_text(" ")) if td is not None else None

        codigo = _valor(tds[0].get_text(" "))
        if not codigo:
            continue
        out.append(
            CurriculoDoComponente(
                codigo=codigo,
                ano_periodo=_valor(tds[1].get_text(" ")) if len(tds) > 1 else None,
                matriz=col("colMatriz", 2),
                obrigatoria=_sim_nao(col("colObg", 3)),
                periodo_sugerido=_inteiro(col("colPeriodo", 4)),
                ativo=_sim_nao(col("colAtivo", 5)),
            )
        )
    return out


def parse_detalhe_componente(html: str) -> DetalheComponente:
    """Página "Resumo do Componente Curricular" (ícone "Detalhar Componente Curricular")."""
    soup = soup_of(html)
    tabela = soup.select_one("table.visualizacao")
    if tabela is None:
        msgs = mensagens(soup)
        raise SigaaError(
            "Detalhes do componente curricular não reconhecidos"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        )
    det = DetalheComponente()
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is not tabela:
            continue
        th = tr.find("th", recursive=False)
        td = tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = clean(th.get_text(" ")).rstrip(":").strip()
        chave = next((c for rx, c in _ROTULOS_DETALHE if rx.search(_norm(rotulo))), None)
        if chave in {"pre_requisitos", "co_requisitos", "equivalencias"}:
            setattr(det, chave, _requisito(td))
        elif chave == "quantidade_avaliacoes":
            det.quantidade_avaliacoes = _inteiro(td.get_text(" "))
        elif chave is not None:
            if getattr(det, chave) is None:
                setattr(det, chave, _valor(td.get_text(" ")))
        elif (v := _valor(td.get_text(" "))) is not None:
            det.outros[_rotulo_outros(rotulo)] = v
    for sub in tabela.select("table.subFormulario"):
        cap = _norm(sub.caption.get_text(" ")) if sub.caption else ""
        if cap.startswith("cargas hor"):
            _cargas_horarias(sub, det)
        elif cap.startswith("outros componentes"):
            for td in sub.find_all("td"):
                codigo, nome = _par_codigo_nome(td.get_text(" "))
                if codigo:
                    det.equivalente_de.append(ComponenteRef(codigo=codigo, nome=nome or None))
        elif sub.get("id") == "listaCurriculosComponente" or cap.startswith("curr"):
            det.curriculos = _curriculos(sub)
    if det.codigo is None and det.nome is None:
        raise SigaaError("Detalhes do componente curricular sem código/nome (layout mudou?).")
    return det


def _programa(html: str) -> dict[str, Any]:
    """Programa atual (página "Programa Atual do Componente"), via ``plano_curso``."""
    p = to_dict(parse_programa(html))
    campos = (
        "ano_periodo",
        "objetivos",
        "conteudo",
        "competencias",
        "referencias_basicas",
        "referencias_complementares",
        "mensagens",
    )
    return {k: p.get(k) for k in campos if p.get(k) not in (None, [], {})}


_MATCAP_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
_DATAS_RE = re.compile(r"\(([^()]*\d{2}/\d{2}/\d{4}[^()]*)\)")


def parse_turmas(html: str) -> list[TurmaOfertada]:
    """Resultado de "Consultar Turma" (``table#lista-turmas``): uma linha ``tr.destaque``
    por componente ("CÓDIGO - Nome (NÍVEL)") seguida das turmas dele."""
    soup = soup_of(html)
    tabela = soup.select_one("table#lista-turmas") or next(
        (t for t in soup.select("table.listagem") if "docente" in " ".join(_cabecalho(t))),
        None,
    )
    if tabela is None:
        return []
    cab = _cabecalho(tabela)
    turmas: list[TurmaOfertada] = []
    codigo = nome = nivel = None
    for tr in _linhas_corpo(tabela):
        classes = tr.get("class") or []
        if "destaque" in classes:
            small = tr.find("small")
            nivel = None
            if small is not None:
                nivel = clean(small.get_text(" ")).strip("()") or None
                small.extract()
            codigo, nome = _par_codigo_nome(tr.get_text(" "))
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 4 or tr.get("id", "").startswith("trOpcoes"):
            continue
        d: dict[str, Tag] = {}
        for c, td in zip(cab, tds, strict=False):
            d.setdefault(c, td)
        t = TurmaOfertada(componente_codigo=codigo or None, componente_nome=nome or None)
        t.nivel = nivel
        t.periodo = _valor(tds[0].get_text(" "))
        if len(tds) > 1:
            t.turma = _valor(tds[1].get_text(" "))
        if (td := d.get("docente(s)") or d.get("docente")) is not None:
            t.docentes = [x for x in (clean(s) for s in td.get_text("\n").split("\n")) if x]
        for chave, atributo in (
            ("tipo", "tipo"),
            ("modalidade", "modalidade"),
            ("situacao", "situacao"),
            ("local", "local"),
        ):
            if (td := d.get(chave)) is not None:
                setattr(t, atributo, _valor(td.get_text(" ")))
        if (td := d.get("horario")) is not None:
            texto = clean(td.get_text(" "))
            if m := _DATAS_RE.search(texto):
                t.datas = clean(m.group(1))
                texto = clean(texto[: m.start()] + texto[m.end() :])
            t.horario = _valor(texto)
        if (td := d.get("mat./cap.")) is not None and (m := _MATCAP_RE.search(td.get_text(" "))):
            t.matriculados, t.capacidade = int(m.group(1)), int(m.group(2))
            t.vagas = max(t.capacidade - t.matriculados, 0)
        turmas.append(t)
    return turmas


def parse_cursos(html: str) -> list[Curso]:
    """Resultado de "Consultar Curso" (``table.listagem`` "Lista de cursos encontrados")."""
    soup = soup_of(html)
    cursos: list[Curso] = []
    for tabela in soup.select("table.listagem"):
        cab = _cabecalho(tabela)
        if not cab or cab[0] != "curso":
            continue
        for tr in _linhas_corpo(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 2 or not clean(tds[0].get_text()):
                continue
            d = {c: td for c, td in zip(cab, tds, strict=False) if c}
            coord = d.get("coordenador")
            cursos.append(
                Curso(
                    nome=clean(tds[0].get_text(" ")),
                    nivel=_valor(d["nivel"].get_text(" ")) if "nivel" in d else None,
                    coordenador=_valor(coord.get_text(" ")) if coord is not None else None,
                )
            )
    return cursos


def parse_unidades(html: str) -> list[UnidadeAcademica]:
    """Resultado de "Consultar Unidades Acadêmicas" (``table.listagem``)."""
    soup = soup_of(html)
    unidades: list[UnidadeAcademica] = []
    for tabela in soup.select("table.listagem"):
        cab = _cabecalho(tabela)
        if "unidade" not in cab:
            continue
        for tr in _linhas_corpo(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 2:
                continue
            d = {c: _valor(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}
            if not d.get("unidade"):
                continue
            unidades.append(
                UnidadeAcademica(
                    codigo=d.get("codigo"),
                    nome=d["unidade"],
                    sigla=d.get("sigla"),
                    tipo=d.get("tipo"),
                    ativa=_sim_nao(d.get("ativa")),
                )
            )
    return unidades


# --------------------------------------------------------------------------- componente


def montar_busca_componente(pagina: httpx.Response, termo: str) -> jsf.FormSubmission:
    """Formulário ``formBusca`` de "Consultar Componente Curricular" (nível já marcado:
    graduação). Código (ex.: ABC0001) busca pelo código; o resto, pelo nome."""
    form = _form(pagina, "formBusca", "busca de componentes")
    data = _campos(form)
    termo = clean(termo)
    if CODIGO_RE.match(termo):
        data["formBusca:checkCodigo"] = "on"
        data[_campo_da_linha(form, "formBusca:checkCodigo")] = termo.upper()
    else:
        data["formBusca:checkNome"] = "on"
        data[_campo_da_linha(form, "formBusca:checkNome")] = termo
    data.pop("formBusca:checkRel", None)  # resultado em lista (não relatório)
    nome, valor = _botao(form)
    data[nome] = valor
    return _submissao(pagina, form, data)


def escolher_componente(
    termo: str, encontrados: list[ComponenteEncontrado]
) -> ComponenteEncontrado | None:
    """O componente pedido: código exato; senão nome exato único; senão o único resultado."""
    alvo = clean(termo)
    if CODIGO_RE.match(alvo):
        return next((c for c in encontrados if c.codigo.upper() == alvo.upper()), None)
    iguais = [c for c in encontrados if _norm(c.nome) == _norm(alvo)]
    ativos = [c for c in iguais if c.ativo is not False]
    if len(iguais) == 1:
        return iguais[0]
    if len(ativos) == 1:
        return ativos[0]
    return encontrados[0] if len(encontrados) == 1 else None


async def buscar_componente(
    client: SigaaClient, termo: str, incluir_programa: bool = True
) -> dict[str, Any]:
    if not clean(termo):
        raise SigaaError("Informe o código (ex.: ABC0001) ou parte do nome do componente.")
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, LINK_COMPONENTE)
        lista = await nav.enviar(montar_busca_componente(pagina, termo), timeout=TIMEOUT_BUSCA)
        encontrados, linhas = parse_lista_componentes(lista.text)
        msgs = mensagens(lista.text)
        if not encontrados:
            return {"encontrados": 0, "componentes": [], "mensagens": msgs}
        escolhido = escolher_componente(termo, encontrados)
        if escolhido is None:
            return {
                "encontrados": len(encontrados),
                "componentes": to_dict(encontrados[:LIMITE_LISTA]),
                "aviso": "Vários componentes encontrados: chame de novo com o código exato "
                "para ver ementa, requisitos, equivalências e programa.",
                "mensagens": msgs,
            }
        tr = linhas[escolhido.codigo.upper()]
        detalhar = jsf.find_link_por_titulo(tr, r"^Detalhar", somente_jsf=True)
        if detalhar is None:
            raise SigaaError("Link 'Detalhar Componente Curricular' não encontrado.")
        detalhe = parse_detalhe_componente((await nav.clicar_link(lista, detalhar)).text)
        programa: dict[str, Any] | None = None
        aviso_programa = None
        if incluir_programa:
            link_prog = jsf.find_link_por_titulo(tr, r"^Programa", somente_jsf=True)
            if link_prog is None:
                aviso_programa = "O SIGAA não oferece o programa atual deste componente."
            else:
                resp = await nav.clicar_link(lista, link_prog)
                if "html" not in resp.headers.get("content-type", "html"):
                    aviso_programa = "O programa veio como arquivo; consulte-o no SIGAA."
                else:
                    try:
                        programa = _programa(resp.text)
                    except SigaaError as e:
                        aviso_programa = str(e)
    out: dict[str, Any] = {
        "encontrados": len(encontrados),
        "componente": {**to_dict(escolhido), **to_dict(detalhe)},
        "programa": programa,
        "mensagens": msgs,
    }
    if len(encontrados) > 1:
        out["outros_encontrados"] = [
            c.codigo + " - " + c.nome for c in encontrados[:LIMITE_LISTA] if c is not escolhido
        ]
    if aviso_programa:
        out["aviso_programa"] = aviso_programa
    return out


# --------------------------------------------------------------------------- estrutura


def _numero_periodo(secao: str | None) -> int | None:
    m = re.match(r"\s*(\d+)", secao or "")
    return int(m.group(1)) if m else None


def _componente_resumido(c: ig.ComponenteCurricular) -> dict[str, Any]:
    return {
        "codigo": c.codigo,
        "nome": c.nome,
        "ch": c.ch,
        "ch_detalhada": c.ch_detalhada,
        "tipo": c.tipo,
    }


def organizar_estrutura(
    estrutura: ig.EstruturaCurricular, resumo: ig.Integralizacao | None = None
) -> dict[str, Any]:
    """Estrutura curricular por período sugerido (seções "Nº Nível" do relatório),
    com optativos e complementares à parte."""
    periodos: dict[str, dict[str, Any]] = {}
    optativos: list[dict[str, Any]] = []
    complementares: list[dict[str, Any]] = []
    for c in estrutura.componentes:
        natureza = _norm(c.natureza)
        if natureza.startswith("optativ"):
            optativos.append(_componente_resumido(c))
        elif natureza.startswith("complementar"):
            complementares.append(_componente_resumido(c))
        else:
            secao = c.nivel or "Sem período"
            p = periodos.setdefault(
                secao,
                {
                    "periodo": _numero_periodo(secao),
                    "secao": secao,
                    "ch_total": 0,
                    "componentes": [],
                },
            )
            p["componentes"].append(_componente_resumido(c))
            p["ch_total"] += c.ch or 0
    curriculo = {
        k: v for k, v in to_dict(estrutura).items() if k != "componentes" and v not in ({}, None)
    }
    lista_periodos = sorted(
        periodos.values(), key=lambda p: (p["periodo"] is None, p["periodo"] or 0)
    )
    out: dict[str, Any] = {
        "curriculo": curriculo,
        "periodos": lista_periodos,
        "optativos": optativos,
        "complementares": complementares,
        "totais": {
            "obrigatorios": sum(len(p["componentes"]) for p in lista_periodos),
            "ch_obrigatorios": sum(p["ch_total"] for p in lista_periodos),
            "optativos": len(optativos),
            "complementares": len(complementares),
        },
    }
    if resumo is not None:
        out["integralizacao_do_estudante"] = {
            "ch_obrigatoria_pendente": resumo.ch_obrigatoria_pendente,
            "ch_optativa_pendente": resumo.ch_optativa_pendente,
            "ch_complementar_pendente": resumo.ch_complementar_pendente,
        }
    return out


_APROVADO_RE = re.compile(r"^(APROVAD|APROVEITAD|DISPENSAD|CUMPRI|INCORPORAD|TRANSFERID|CONCLU)")
_EM_CURSO_RE = re.compile(r"^(MATRICULAD|EM ESPERA|CURSANDO|EM ANDAMENTO|--$)")


def situacao_nas_notas(codigo: str, notas: list[Any]) -> str:
    """'aprovado', 'em_andamento' (período mais recente sem resultado), 'sem_aprovacao' ou
    'nao_cursado', pelo relatório de notas."""
    periodos = sorted(
        (p for p in notas if re.fullmatch(r"\d{4}\.\d", p.periodo)), key=lambda p: p.periodo
    )
    regs = [
        (p.periodo, (d.situacao or "").upper())
        for p in periodos
        for d in p.disciplinas
        if d.codigo.strip().upper() == codigo.strip().upper()
    ]
    if any(_APROVADO_RE.match(s) for _, s in regs):
        return "aprovado"
    if (
        regs
        and regs[-1][0] == periodos[-1].periodo
        and (not regs[-1][1] or _EM_CURSO_RE.match(regs[-1][1]))
    ):
        return "em_andamento"
    return "sem_aprovacao" if regs else "nao_cursado"


#: Máximo de componentes procurados em Consultar Turma por ``optativas_disponiveis``.
MAX_OFERTA = 20


async def turmas_por_codigo(
    nav: Navegador, codigos: list[str], periodo: str | None
) -> tuple[str | None, dict[str, list[TurmaOfertada]]]:
    """Turmas do período para cada código (uma busca por código).

    O filtro "Ofertadas ao curso" não traz turmas na UNIR e o código não aceita prefixo,
    por isso a busca é por código. A página de resultado repete o formulário de busca,
    então cada código custa um único POST.
    """
    portal = await nav.portal()
    pagina = await nav.clicar(portal, LINK_TURMA)
    per: str | None = None
    out: dict[str, list[TurmaOfertada]] = {}
    for codigo in codigos[:MAX_OFERTA]:
        sub, per = montar_busca_turmas(pagina, componente=codigo, periodo=periodo)
        resp = await nav.enviar(sub, timeout=TIMEOUT_BUSCA)
        out[codigo.upper()] = [
            t for t in parse_turmas(resp.text) if (t.componente_codigo or "").upper() == codigo
        ]
        if soup_of(resp.text).find("form", id="form") is not None:
            pagina = resp
    return per, out


async def buscar_optativas(
    client: SigaaClient,
    curriculo: str | None = None,
    verificar_oferta: bool = False,
    periodo: str | None = None,
) -> dict[str, Any]:
    resumo, estrutura = await ig.buscar_estrutura(client, curriculo)
    notas = parse_relatorio_notas(await client.html_relatorio_notas())
    optativas = [c for c in estrutura.componentes if _norm(c.natureza).startswith("optativ")]
    itens: list[dict[str, Any]] = []
    for c in optativas:
        item = _componente_resumido(c)
        item["situacao"] = situacao_nas_notas(c.codigo, notas)
        itens.append(item)
    ch_aprovada = sum(i["ch"] or 0 for i in itens if i["situacao"] == "aprovado")
    out: dict[str, Any] = {
        "curriculo": {
            "codigo": estrutura.codigo,
            "matriz": estrutura.matriz,
            "ch_optativa_minima": estrutura.ch_optativa_minima,
        },
        "ch_optativa_pendente": resumo.ch_optativa_pendente,
        "ch_aprovada_nas_optativas_listadas": ch_aprovada,
        "total": len(itens),
        "disponiveis": [i for i in itens if i["situacao"] in {"nao_cursado", "sem_aprovacao"}],
        "em_andamento": [i for i in itens if i["situacao"] == "em_andamento"],
        "aprovadas": [i for i in itens if i["situacao"] == "aprovado"],
        "observacao": (
            "ch_optativa_pendente é o valor oficial do SIGAA. Optativas cursadas fora desta "
            "lista (outros currículos, equivalências ou aproveitamentos) também contam, por "
            "isso a soma das aprovadas pode não bater com o currículo."
        ),
    }
    if verificar_oferta:
        codigos = [i["codigo"].upper() for i in out["disponiveis"]]
        async with client.navegar() as nav:
            per, por_codigo = await turmas_por_codigo(nav, codigos, periodo)
        omitidas = 0
        for i in out["disponiveis"]:
            turmas = por_codigo.get(i["codigo"].upper())
            if turmas is None:
                omitidas += 1
                i["turmas_ofertadas"] = None
                continue
            i["turmas_ofertadas"] = [
                {
                    k: v
                    for k, v in to_dict(t).items()
                    if k not in {"componente_codigo", "componente_nome", "nivel", "periodo"}
                }
                for t in turmas
            ]
        out["oferta"] = {
            "periodo": per,
            "componentes_com_turma": sum(1 for t in por_codigo.values() if t),
            "componentes_verificados": len(por_codigo),
            "observacao": "turmas_ofertadas lista as turmas de cada optativa disponível no "
            "período (Consultar Turma); null = não verificada (limite de "
            f"{MAX_OFERTA} buscas por chamada).",
        }
        if omitidas:
            out["oferta"]["nao_verificadas"] = omitidas
    return out


# --------------------------------------------------------------------------- turmas


def _ano_periodo(periodo: str | None) -> tuple[str, str] | None:
    if periodo is None or not clean(periodo):
        return None
    per = normalizar_periodo(periodo)
    if per is None:
        raise SigaaError(f"Período inválido: '{periodo}'. Use o formato AAAA.P (ex.: 2026.1).")
    ano, _, p = per.partition(".")
    return ano, p


def montar_busca_turmas(
    pagina: httpx.Response,
    *,
    componente: str | None = None,
    periodo: str | None = None,
    docente: str | None = None,
    curso: str | None = None,
    horario: str | None = None,
    local: str | None = None,
    situacao: str | None = None,
    tipo: str | None = None,
) -> tuple[jsf.FormSubmission, str | None]:
    """Formulário ``form`` de "Consultar Turma". Devolve a submissão e o período buscado
    (o formulário já vem com o período atual)."""
    form = _form(pagina, "form", "busca de turmas")
    data = _campos(form)
    for rel in ("form:checkRel", "form:checkRelDep", "form:checkOrdenacao"):
        data.pop(rel, None)  # resultado em lista (não relatório)
    if (ap := _ano_periodo(periodo)) is not None:
        data["form:checkAnoPeriodo"] = "on"
        data["form:inputAno"], data["form:inputPeriodo"] = ap
    ano, per = data.get("form:inputAno"), data.get("form:inputPeriodo")
    periodo_busca = f"{ano}.{per}" if "form:checkAnoPeriodo" in data and ano and per else None

    def texto(check: str, campo: str, valor: str | None) -> None:
        if valor and clean(valor):
            data[check] = "on"
            data[campo] = clean(valor)

    if componente and clean(componente):
        if CODIGO_RE.match(clean(componente)):
            texto("form:checkCodigo", "form:inputCodDisciplina", clean(componente).upper())
        else:
            texto("form:checkDisciplina", "form:inputNomeDisciplina", componente)
    texto("form:checkDocente", "form:inputNomeDocente", docente)
    texto("form:checkHorario", "form:inputHorario", horario)
    texto("form:checkLocal", "form:inputLocal", local)

    def opcao(check: str, select: str, valor: str | None, descricao: str) -> None:
        if valor and clean(valor):
            sel = form.find("select", attrs={"name": select})
            if sel is None:
                raise SigaaError(f"Filtro '{descricao}' não encontrado no formulário.")
            data[check] = "on"
            data[select] = _opcao(sel, valor, descricao)

    opcao("form:checkCurso", "form:selectCurso", curso, "cursos")
    opcao("form:checkSituacao", "form:selectSituacaoTurma", situacao, "situações")
    opcao("form:checkTipo", "form:selectTipoTurma", tipo, "tipos de turma")
    nome, valor = _botao(form)
    data[nome] = valor
    return _submissao(pagina, form, data), periodo_busca


async def buscar_turmas(client: SigaaClient, **filtros: str | None) -> dict[str, Any]:
    principais = ("componente", "docente", "curso", "horario", "local")
    if not any(filtros.get(k) and clean(filtros[k]) for k in principais):
        raise SigaaError(
            "Informe ao menos um filtro: componente (código ou nome), docente, curso, "
            "horario ou local (sem filtro a busca traria todas as turmas da instituição)."
        )
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, LINK_TURMA)
        sub, periodo = montar_busca_turmas(pagina, **filtros)
        resp = await nav.enviar(sub, timeout=TIMEOUT_BUSCA)
    turmas = parse_turmas(resp.text)
    return {
        "periodo": periodo,
        "filtros": {k: v for k, v in filtros.items() if v},
        "total": len(turmas),
        "turmas": to_dict(turmas),
        "mensagens": mensagens(resp.text),
    }


# --------------------------------------------------------------------------- cursos/unidades


async def buscar_cursos(client: SigaaClient, nome: str | None = None) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, LINK_CURSO)
        form = _form(pagina, "busca", "busca de cursos")
        data = _campos(form)
        if nome and clean(nome):
            data["paramBusca"] = "nome"
            radio = form.find("input", attrs={"type": "radio", "value": "nome"})
            linha = radio.find_parent("tr") if radio is not None else None
            campo = linha.find("input", attrs={"type": "text"}) if linha is not None else None
            if campo is None:
                raise SigaaError("Campo 'Nome do curso' não encontrado.")
            data[campo["name"]] = clean(nome)
        else:
            data["paramBusca"] = "todos"
        botao, valor = _botao(form)
        data[botao] = valor
        resp = await nav.enviar(_submissao(pagina, form, data), timeout=TIMEOUT_BUSCA)
    cursos = parse_cursos(resp.text)
    return {"total": len(cursos), "cursos": to_dict(cursos), "mensagens": mensagens(resp.text)}


async def buscar_unidades(
    client: SigaaClient,
    nome: str | None = None,
    tipo: str | None = None,
    somente_ativas: bool = True,
) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await nav.clicar(portal, LINK_UNIDADES)
        form = _form(pagina, "formBuscaUnidade", "busca de unidades")
        data = _campos(form)
        if nome and clean(nome):
            data["paramBusca"] = "nome"
            data["paramNome"] = clean(nome)
        elif tipo and clean(tipo):
            sel = form.find("select", attrs={"name": "tipo"})
            if sel is None:
                raise SigaaError("Filtro 'Tipo' não encontrado no formulário de unidades.")
            data["paramBusca"] = "tipo"
            data["tipo"] = _opcao(sel, tipo, "tipos de unidade")
        if somente_ativas:
            data["checkAtivo"] = "on"
            radio = _campo_da_linha(form, "checkAtivo", "radio")
            data[radio] = "true"
        else:
            data.pop("checkAtivo", None)
        data.pop("paramRelatorio", None)
        botao, valor = _botao(form)
        data[botao] = valor
        resp = await nav.enviar(_submissao(pagina, form, data), timeout=TIMEOUT_BUSCA)
    unidades = parse_unidades(resp.text)
    return {
        "total": len(unidades),
        "unidades": to_dict(unidades),
        "mensagens": mensagens(resp.text),
    }


# --------------------------------------------------------------------------- ferramentas


def _chave(prefixo: str, *partes: Any) -> str:
    return "consultas:" + prefixo + ":" + ":".join(_norm(str(p or "")) for p in partes)


@ferramenta(SOMENTE_LEITURA)
async def consultar_componente(
    codigo_ou_nome: str, incluir_programa: bool = True, atualizar: bool = False
) -> Any:
    """Dados oficiais de um componente curricular (disciplina) de qualquer curso.

    Fonte: Ensino > Consultas Gerais > Consultar Componente Curricular (nível graduação).
    Com um código (ex.: "ABC0001") ou um nome que identifique um só componente, retorna
    ``componente`` (código, nome, tipo, modalidade, unidade responsável, CH total e por
    tipo, ementa, ``pre_requisitos``/``co_requisitos``/``equivalencias`` com a expressão
    do SIGAA e os componentes citados, componentes que o têm como equivalente e
    ``curriculos`` em que aparece, com obrigatoriedade e período sugerido) e ``programa``
    vigente (ano-período, objetivos, conteúdo, referências). Se o nome for ambíguo,
    retorna só a lista ``componentes`` encontrados (código, nome, CH, tipo, ativo) para
    escolher o código. Faz de 4 a 6 requisições ao SIGAA.

    Args:
        codigo_ou_nome: código do componente (ex.: "ABC0001") ou parte do nome.
        incluir_programa: também abre o programa atual (objetivos, conteúdo, referências).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_componente(get_client(), codigo_ou_nome, incluir_programa)

    return await cached(_chave("componente", codigo_ou_nome, incluir_programa), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def estrutura_curricular(curriculo: str | None = None, atualizar: bool = False) -> Any:
    """Matriz curricular do curso do estudante (ou do currículo informado).

    Fonte: Ensino > Consultas Gerais > Consultar Estrutura Curricular (relatório da
    estrutura). Retorna ``curriculo`` (código, matriz, período de entrada em vigor, CH
    mínima total, obrigatória, optativa mínima e complementar mínima, prazos em semestres),
    ``periodos`` (componentes obrigatórios por período/semestre sugerido, com código, nome,
    CH e tipo, e a CH do período), ``optativos``, ``complementares``, ``totais`` e
    ``integralizacao_do_estudante`` (CH pendentes segundo o SIGAA). Cerca de 5 requisições.

    Args:
        curriculo: código da estrutura curricular (ex.: "12345"). Opcional: por padrão é
            identificado pelo curso do estudante.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        resumo, estrutura = await ig.buscar_estrutura(get_client(), curriculo)
        return organizar_estrutura(estrutura, resumo)

    return await cached(_chave("estrutura", curriculo), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def optativas_disponiveis(
    curriculo: str | None = None,
    verificar_oferta: bool = False,
    periodo: str | None = None,
    atualizar: bool = False,
) -> Any:
    """Componentes optativos do currículo do estudante e quais ele ainda pode cursar.

    Cruza a estrutura curricular (Consultar Estrutura Curricular) com o relatório de notas.
    Retorna a CH optativa mínima do currículo, ``ch_optativa_pendente`` (valor oficial do
    SIGAA), e as optativas separadas em ``disponiveis`` (não cursadas ou sem aprovação),
    ``em_andamento`` e ``aprovadas`` (código, nome, CH, tipo, situação). Com
    ``verificar_oferta=true`` procura em Consultar Turma as turmas do período de cada
    optativa disponível e acrescenta ``turmas_ofertadas`` (turma, docentes, horário,
    local, vagas); custa 2 requisições + 1 por optativa disponível (até 20). Sem isso,
    cerca de 7 requisições.

    Args:
        curriculo: código da estrutura curricular (opcional; padrão: a do estudante).
        verificar_oferta: também procura as turmas ofertadas de cada optativa disponível.
        periodo: período da oferta (ex.: "2026.2"); padrão: o período atual do SIGAA.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_optativas(get_client(), curriculo, verificar_oferta, periodo)

    chave = _chave("optativas", curriculo, verificar_oferta, periodo)
    return await cached(chave, f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def consultar_turmas_ofertadas(
    componente: str | None = None,
    periodo: str | None = None,
    docente: str | None = None,
    curso: str | None = None,
    horario: str | None = None,
    local: str | None = None,
    situacao: str | None = None,
    tipo: str | None = None,
    atualizar: bool = False,
) -> Any:
    """Turmas ofertadas (de qualquer curso) em um período, com docente, horário, local e
    vagas.

    Fonte: Ensino > Consultas Gerais > Consultar Turma (nível graduação). Informe ao menos
    um entre componente, docente, curso, horario e local. Retorna ``periodo``, ``total`` e
    ``turmas`` (código e nome do componente, turma, docentes com CH, tipo, modalidade,
    situação, horário no formato do SIGAA, ex.: "24M12", e as datas, local,
    ``matriculados``, ``capacidade`` e ``vagas``). Sem resultados, ``turmas`` vem vazia e
    ``mensagens`` traz o aviso do SIGAA. 3 requisições.

    Args:
        componente: código (ex.: "ABC0001") ou parte do nome do componente.
        periodo: ano-período (ex.: "2026.1"); padrão: o período atual do SIGAA.
        docente: parte do nome do docente.
        curso: nome do curso para o filtro "Ofertadas ao curso" (ex.: "Ciência da
            Computação/DNT - Porto Velho").
        horario: código de horário do SIGAA (ex.: "24M12").
        local: parte do nome do local (sala/laboratório).
        situacao: ABERTA, CONSOLIDADA, A DEFINIR DOCENTE ou AGUARDANDO HOMOLOGAÇÃO.
        tipo: REGULAR, FÉRIAS ou ENSINO INDIVIDUAL.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    filtros = {
        "componente": componente,
        "periodo": periodo,
        "docente": docente,
        "curso": curso,
        "horario": horario,
        "local": local,
        "situacao": situacao,
        "tipo": tipo,
    }

    async def f():
        return await buscar_turmas(get_client(), **filtros)

    return await cached(_chave("turmas", *filtros.values()), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def consultar_curso(nome: str | None = None, atualizar: bool = False) -> Any:
    """Cursos de graduação da instituição (nome, nível e coordenador).

    Fonte: Ensino > Consultas Gerais > Consultar Curso. Sem ``nome``, lista todos os cursos
    de graduação. 3 requisições.

    Args:
        nome: parte do nome do curso (ex.: "computação").
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_cursos(get_client(), nome)

    return await cached(_chave("cursos", nome), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def unidades_academicas(
    nome: str | None = None,
    tipo: str | None = None,
    somente_ativas: bool = True,
    atualizar: bool = False,
) -> Any:
    """Unidades acadêmicas (departamentos, coordenações de curso, campi...): código, nome,
    sigla, tipo e se está ativa.

    Fonte: Ensino > Consultas Gerais > Consultar Unidades Acadêmicas. 3 requisições.

    Args:
        nome: parte do nome da unidade (ex.: "computação").
        tipo: tipo da unidade (ex.: "Departamento", "Coordenação de Curso"); usado se
            ``nome`` não for informado.
        somente_ativas: só unidades ativas.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_unidades(get_client(), nome, tipo, somente_ativas)

    return await cached(_chave("unidades", nome, tipo, somente_ativas), f, atualizar)
