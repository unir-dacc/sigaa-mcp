"""Buscas institucionais públicas: defesas de pós-graduação, acervo dos docentes e
relatório de carga horária docente (somente consulta).

Origem: menu *Outros* do portal do discente (mapeamento em
``docs/features/buscas_institucionais.md``):

* "Produções Intelectuais > Consultar Defesas de Pós-graduação"
  (``/sigaa/stricto/banca_pos/consulta_defesas.jsf``, form ``formulario``);
* "Produções Intelectuais > Acervo dos Docentes" (em 15/12/2026 a página dava erro interno
  do SIGAA, "Comportamento Inesperado!");
* "Relatório de Carga Horária Docente" (``/sigaa/extrator/lista_publica.jsf``, form ``form``
  com autocomplete RichFaces do docente).

Só os **formulários de busca** dessas páginas são enviados. Dados de terceiros ficam de
fora: das defesas não saem nome nem matrícula do discente; do relatório docente só saem as
aulas (componente, período, CH) e totais por item, nunca as descrições de orientações,
projetos ou cargos (que trazem nomes e matrículas de estudantes).
"""

from __future__ import annotations

import re
import unicodedata
import warnings
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from sigaa_mcp import jsf
from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.features import _consultas_portal as cp
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, data_iso, hoje_sigaa, soup_of

SECAO_PRODUCOES = "Produções Intelectuais"
LINK_DEFESAS = "Consultar Defesas de Pós-graduação"
LINK_ACERVO = "Acervo dos Docentes"
LINK_CH = "Relatório de Carga Horária Docente"

#: Máximo de itens devolvidos nas listas (evita respostas gigantes).
LIMITE_MAXIMO = 100
#: Janela padrão (dias a partir de hoje) quando nenhuma busca de defesas é informada.
DIAS_PADRAO = 30
TIMEOUT_BUSCA = 90
_DATA_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_TOTAL_RE = re.compile(r"\(\s*(\d+)\s*\)")

# --------------------------------------------------------------------------- modelos


@dataclass
class Defesa:
    """Banca de qualificação ou defesa (sem nome/matrícula do discente)."""

    titulo: str | None
    tipo: str | None = None  # QUALIFICAÇÃO / DEFESA
    data: str | None = None
    nivel: str | None = None  # MESTRADO / DOUTORADO
    programa: str | None = None


@dataclass
class ResultadoDefesas:
    total: int
    defesas: list[Defesa] = field(default_factory=list)
    filtros: dict[str, str] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)
    truncado: bool = False


@dataclass
class ItemCH:
    """Linha de "Aulas" do relatório (componente/turma, período, CH)."""

    descricao: str | None
    periodo: str | None = None
    ch_semanal: str | None = None
    ch_total: int | None = None


@dataclass
class SubgrupoCH:
    titulo: str
    quantidade: int = 0
    ch_total: int | None = None
    itens: list[ItemCH] = field(default_factory=list)


@dataclass
class GrupoCH:
    titulo: str
    ch_total: int | None = None
    subgrupos: list[SubgrupoCH] = field(default_factory=list)


@dataclass
class RelatorioCH:
    docente: str | None
    periodo: str
    grupos: list[GrupoCH] = field(default_factory=list)
    ch_total: int | None = None
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- utilitários


def data_br(texto: str | None, rotulo: str) -> str | None:
    """'2026-12-01' ou '1/12/2026' -> '01/12/2026'; inválida -> ``SigaaError``."""
    t = clean(texto)
    if not t:
        return None
    if m := _ISO_RE.match(t):
        a, mes, d = (int(g) for g in m.groups())
    elif m := _DATA_RE.match(t):
        d, mes, a = (int(g) for g in m.groups())
    else:
        raise SigaaError(f"{rotulo} inválida: '{texto}'. Use dd/mm/aaaa.")
    try:
        return date(a, mes, d).strftime("%d/%m/%Y")
    except ValueError as e:
        raise SigaaError(f"{rotulo} inválida: '{texto}'.") from e


def _horas(texto: str | None) -> int | None:
    """'60h' / '60' / '4.0h' -> 60 / 60 / 4."""
    m = re.search(r"\d+(?:[.,]\d+)?", clean(texto))
    return int(float(m.group(0).replace(",", "."))) if m else None


def _soup_ajax(texto: str) -> BeautifulSoup:
    """Resposta A4J é XHTML; o parser HTML lê bem."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


def texto_consulta(texto: str) -> str:
    """Consulta do autocomplete: sem acento, minúsculas e espaços simples (preserva %)."""
    sem = unicodedata.normalize("NFKD", texto)
    sem = "".join(c for c in sem if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem).strip().casefold()


# --------------------------------------------------------------------------- defesas


_DIA_RE = re.compile(r"bancas do dia\s+(\d{2}/\d{2}/\d{4})", re.IGNORECASE)
_DATA_CELULA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_NIVEL_RE = re.compile(r"\(([^()]+)\)\s*$")


def parse_defesas(html: str) -> tuple[list[Defesa], int | None, list[str]]:
    """ "Resultado da Busca (N)": ``table.listagem`` agrupada por programa
    (``td.subFormulario``) e, se ordenada por data, também por "Bancas do dia dd/mm/aaaa".
    Cada banca ocupa duas linhas: a do discente (matrícula e "NOME (NÍVEL)" em negrito; só o
    nível é lido) e a do trabalho (Tipo, Título e, na ordenação por discente, Data)."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if t.find("caption")
            and re.search(r"resultado", t.find("caption").get_text(), re.IGNORECASE)
        ),
        None,
    )
    if tabela is None:
        if soup.find("form", id="formulario") is not None or msgs:
            return [], 0 if msgs else None, msgs
        raise SigaaError("Página de defesas não reconhecida (o layout do SIGAA mudou?).")
    m = _TOTAL_RE.search(tabela.find("caption").get_text())
    total = int(m.group(1)) if m else None
    cab = cp.cabecalho(tabela)  # última linha do thead: "", Tipo, Título do Trabalho[, Data]
    idx_tipo = next((i for i, r in enumerate(cab) if cp.norm(r).startswith("tipo")), 1)
    idx_titulo = next((i for i, r in enumerate(cab) if cp.norm(r).startswith("titulo")), 2)
    defesas: list[Defesa] = []
    programa: str | None = None
    dia: str | None = None
    nivel: str | None = None
    for tr in cp.linhas_corpo(tabela):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        if "subFormulario" in (tds[0].get("class") or []):
            texto = cp.valor(tds[0].get_text(" "))
            if texto and (d := _DIA_RE.search(texto)):
                dia = d.group(1)
            else:
                programa = texto  # o SIGAA só repete "Bancas do dia" quando a data muda
            continue
        if any("bold" in (td.get("style") or "") for td in tds):  # linha do discente
            nome_nivel = clean(tds[1].get_text(" ")) if len(tds) > 1 else ""
            n = _NIVEL_RE.search(nome_nivel)
            extras = [cp.valor(td.get_text(" ")) for td in tds[2:]]
            nivel = n.group(1).strip() if n else next((t for t in extras if t), None)
            continue
        textos = [cp.valor(td.get_text(" ")) for td in tds]
        if len(textos) <= max(idx_tipo, idx_titulo) or not textos[idx_titulo]:
            continue
        data = next((t for t in textos[idx_titulo + 1 :] if t and _DATA_CELULA_RE.match(t)), None)
        defesas.append(
            Defesa(
                titulo=textos[idx_titulo],
                tipo=textos[idx_tipo],
                data=data or dia,
                nivel=nivel,
                programa=programa,
            )
        )
    return defesas, total if total is not None else len(defesas), msgs


def _radio(form: Tag, nome: str, texto: str, descricao: str) -> tuple[str, str]:
    """Valor do radio ``nome`` cujo rótulo (``label``) começa com ``texto``."""
    alvo = cp.norm(texto)
    achados = []
    for inp in form.find_all("input", attrs={"type": "radio", "name": nome}):
        lab = form.find("label", attrs={"for": inp.get("id")})
        rotulo = clean(lab.get_text(" ")) if lab else inp.get("value", "")
        if cp.norm(rotulo).startswith(alvo):
            achados.append((inp.get("value", ""), rotulo))
    if len(achados) != 1:
        rotulos = [
            clean(lab.get_text(" "))
            for inp in form.find_all("input", attrs={"type": "radio", "name": nome})
            if (lab := form.find("label", attrs={"for": inp.get("id")}))
        ]
        raise SigaaError(f"{descricao} '{texto}' inválido. Use: {', '.join(rotulos)}.")
    return achados[0]


def montar_busca_defesas(
    form: Tag,
    termo: str | None,
    tipo: str | None,
    nivel: str | None,
    programa: str | None,
    docente: str | None,
    data_inicio: str | None,
    data_fim: str | None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Campos do POST de busca e os filtros aplicados (para o retorno)."""
    data = cp.campos_form(form)
    for k in [k for k in data if k.startswith("formulario:check") or "checData" in k]:
        del data[k]
    data.pop("formulario:cancelar", None)
    filtros: dict[str, str] = {}
    ini, fim = data_br(data_inicio, "Data inicial"), data_br(data_fim, "Data final")
    if not any([termo, tipo, nivel, programa, docente, ini, fim]):
        hoje = hoje_sigaa()
        ini = hoje.strftime("%d/%m/%Y")
        fim = (hoje + timedelta(days=DIAS_PADRAO)).strftime("%d/%m/%Y")
    if ini:
        data.update({"formulario:checDataInicio": "on", "formulario:dtInicio": ini})
        filtros["data_inicio"] = ini
    if fim:
        data.update({"formulario:checDataFim": "on", "formulario:dtFim": fim})
        data["formulario:checDataInicio"] = "on"  # o SIGAA liga este checkbox nas duas datas
        filtros["data_fim"] = fim
    if termo:
        t = clean(termo)[:60]
        data.update({"formulario:checkTituloTrabalho": "on", "formulario:tituloTrabalho": t})
        filtros["termo"] = t
    if docente:
        d = clean(docente)[:60]
        data.update({"formulario:checkDocente": "on", "formulario:docente": d})
        filtros["docente"] = d
    if tipo:
        valor, rotulo = _radio(form, "formulario:tipoBanca", tipo, "Tipo de banca")
        data.update({"formulario:checkTipoBanca": "on", "formulario:tipoBanca": valor})
        filtros["tipo"] = rotulo
    if nivel:
        valor, rotulo = _radio(form, "formulario:nivelEnsino", nivel, "Nível")
        data.update({"formulario:checkNivelEnsino": "on", "formulario:nivelEnsino": valor})
        filtros["nivel"] = rotulo
    if programa:
        sel = form.find("select", attrs={"name": "formulario:programa"})
        if sel is None:
            raise SigaaError("Filtro 'Programa' não encontrado (o SIGAA mudou?).")
        valor, rotulo = cp.opcao(sel, programa, "programas")
        data.update({"formulario:checkPrograma": "on", "formulario:programa": valor})
        filtros["programa"] = rotulo
    # ordena por data da banca, se a opção existir
    for inp in form.find_all("input", attrs={"type": "radio", "name": "formulario:ordenacao"}):
        lab = form.find("label", attrs={"for": inp.get("id")})
        if lab is not None and cp.norm(lab.get_text(" ")).startswith("data"):
            data["formulario:ordenacao"] = inp.get("value", "")
    nome, rotulo = cp.botao(form, "Buscar")
    data[nome] = rotulo
    return data, filtros


async def buscar_defesas(
    client: SigaaClient,
    termo: str | None = None,
    tipo: str | None = None,
    nivel: str | None = None,
    programa: str | None = None,
    docente: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    limite: int = 30,
) -> ResultadoDefesas:
    limite = max(1, min(int(limite), LIMITE_MAXIMO))
    async with client.navegar() as nav:
        pagina = await cp.abrir_menu(nav, LINK_DEFESAS, SECAO_PRODUCOES)
        form = cp.form_da_pagina(pagina, "formulario", "busca de defesas")
        data, filtros = montar_busca_defesas(
            form, termo, tipo, nivel, programa, docente, data_inicio, data_fim
        )
        resp = await nav.enviar(cp.submissao(pagina, form, data), timeout=TIMEOUT_BUSCA)
    defesas, total, msgs = parse_defesas(resp.text)
    # o SIGAA agrupa por programa; a lista sai em ordem cronológica (estável)
    defesas.sort(key=lambda d: data_iso(d.data) or "9999")
    return ResultadoDefesas(
        total=total if total is not None else len(defesas),
        defesas=defesas[:limite],
        filtros=filtros,
        mensagens=msgs,
        truncado=len(defesas) > limite,
    )


# --------------------------------------------------------------------------- acervo


def parse_acervo(html: str, termo: str | None = None) -> dict[str, Any]:
    """Acervo dos Docentes: erro interno do SIGAA vira ``SigaaError``; senão, as linhas das
    ``table.listagem`` (filtradas por ``termo``, sem acento/maiúsculas)."""
    soup = soup_of(html)
    if erro := cp.erro_interno(soup):
        raise SigaaError(erro)
    msgs = cp.mensagens(soup)
    itens: list[dict[str, str]] = []
    for tabela in soup.select("table.listagem"):
        linhas, vazias = cp.linhas_tabela(tabela)
        itens += linhas
        msgs += [v for v in vazias if v not in msgs]
    if termo:
        alvo = cp.norm(termo)
        itens = [i for i in itens if any(alvo in cp.norm(v) for v in i.values())]
    if not itens and not msgs and soup.find("form") is None:
        raise SigaaError("Página do Acervo dos Docentes não reconhecida (o SIGAA mudou?).")
    return {"titulo": cp.titulo_pagina(soup), "itens": itens, "mensagens": msgs}


_BOTOES_BUSCA = re.compile(r"^(buscar|pesquisar|consultar|filtrar)$", re.IGNORECASE)


async def buscar_acervo(client: SigaaClient, termo: str | None, limite: int) -> dict[str, Any]:
    limite = max(1, min(int(limite), LIMITE_MAXIMO))
    async with client.navegar() as nav:
        pagina = await cp.abrir_menu(nav, LINK_ACERVO, SECAO_PRODUCOES)
        if erro := cp.erro_interno(pagina.text):
            raise SigaaError(erro)
        soup = soup_of(pagina.text)
        # Se houver formulário de busca com um campo de texto, a busca é feita no SIGAA.
        for form in soup.find_all("form") if termo else []:
            texto = form.find("input", attrs={"type": "text", "name": True})
            botao = next(
                (
                    b
                    for b in form.find_all("input", attrs={"type": "submit", "name": True})
                    if _BOTOES_BUSCA.match(clean(b.get("value")))
                ),
                None,
            )
            if texto is not None and botao is not None:
                data = cp.campos_form(form)
                data[texto["name"]] = clean(termo)
                data[botao["name"]] = botao.get("value", "")
                pagina = await nav.enviar(cp.submissao(pagina, form, data), timeout=TIMEOUT_BUSCA)
                break
    r = parse_acervo(pagina.text, termo)
    r["total"] = len(r["itens"])
    r["truncado"] = len(r["itens"]) > limite
    r["itens"] = r["itens"][:limite]
    return r


# --------------------------------------------------------------------------- carga horária


@dataclass
class _FormCH:
    url: str
    campos: dict[str, str]
    campo_nome: str
    campo_selecao: str
    container: str
    param_sugestao: dict[str, str]
    param_selecao: str | None
    botao: tuple[str, str]


def parse_form_ch(pagina: httpx.Response) -> _FormCH:
    """Formulário do relatório: campo do docente (autocomplete), ids do suggestionbox
    (lidos do script ``Suggestion(...)``, nunca fixos) e o botão "Emitir Relatório"."""
    soup = soup_of(pagina.text)
    entrada = soup.find("input", id=re.compile(r"nomeDocente$"))
    form = entrada.find_parent("form") if entrada else None
    if form is None:
        msgs = cp.mensagens(soup)
        raise SigaaError(
            "Formulário do Relatório de Carga Horária Docente não encontrado"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        )
    script = next(
        (s.string for s in soup.find_all("script") if s.string and "Suggestion(" in s.string), ""
    )
    sb = re.search(r"Suggestion\(\s*'[^']*'\s*,\s*'[^']*'\s*,\s*'([^']+)'", script)
    sb_id = sb.group(1) if sb else "form:sbDocente"
    containers = re.findall(r"'containerId'\s*:\s*'([^']+)'", script)
    selecao = re.search(r"'onselect'.*?'parameters'\s*:\s*\{\s*'([^']+)'", script, re.DOTALL)
    blocos = re.findall(r"'parameters'\s*:\s*\{([^}]*)\}", script)
    params = dict(re.findall(r"'([^']+)'\s*:\s*'([^']*)'", blocos[-1])) if blocos else {}
    params = params or {"ajaxSingle": sb_id, sb_id: sb_id}
    campos = cp.campos_form(form)
    campos.pop("form:btnCancelar", None)
    for b in form.find_all("input", attrs={"type": "submit", "name": True}):
        campos.pop(b["name"], None)
    selecao_input = form.find("input", id=re.compile(r"_selection$"))
    return _FormCH(
        url=cp.submissao(pagina, form, {}).url,
        campos=campos,
        campo_nome=entrada["name"],
        campo_selecao=selecao_input["name"] if selecao_input else f"{sb_id}_selection",
        container=containers[-1] if containers else "_viewRoot",
        param_sugestao=params,
        param_selecao=selecao.group(1) if selecao else None,
        botao=cp.botao(form, "Emitir Relatório"),
    )


def parse_sugestoes_docente(xml: str) -> list[str]:
    """Nomes sugeridos (``tr.richfaces_suggestionEntry``: nome oculto, SIAPE, nome). O
    SIAPE não é devolvido."""
    tabela = _soup_ajax(xml).find("table", id=re.compile(r"suggest$"))
    if tabela is None:
        return []
    nomes = []
    for tr in tabela.select("tr.richfaces_suggestionEntry"):
        tds = tr.find_all("td")
        if tds and (nome := cp.valor(tds[0].get_text(" ")) or cp.valor(tds[-1].get_text(" "))):
            nomes.append(nome)
    return nomes


def docente_do_relatorio(html: str) -> str | None:
    """Docente do relatório emitido: o SIGAA devolve o formulário com ``nomeDocente``
    preenchido com o nome selecionado."""
    entrada = soup_of(html).find("input", id=re.compile(r"nomeDocente$"))
    return cp.valor(entrada.get("value")) if entrada is not None else None


def parse_relatorio_ch(html: str) -> tuple[list[GrupoCH], list[str]]:
    """Relatório: ``div#grupos`` > ``div.aba`` (``h3`` = grupo) > ``div.tab`` (``label`` =
    subgrupo, ``table.listagem``). Só as linhas de **aulas** são detalhadas; nos demais
    grupos (orientações com nomes de estudantes, projetos, cargos) só quantidade e CH."""
    soup = soup_of(html)
    msgs = cp.mensagens(soup)
    raiz = soup.find(id="grupos")
    if raiz is None:
        if msgs:
            return [], msgs
        raise SigaaError("Relatório de carga horária não encontrado (o layout do SIGAA mudou?).")
    grupos: list[GrupoCH] = []
    for aba in raiz.select("div.aba"):
        h3 = aba.find("h3")
        titulo = clean(h3.get_text(" ")) if h3 else ""
        detalhar = "aula" in cp.norm(titulo) and "auxiliar" not in cp.norm(titulo)
        grupo = GrupoCH(titulo=titulo)
        for tab in aba.select("div.tab"):
            lab = tab.find("label")
            sub = SubgrupoCH(titulo=clean(lab.get_text(" ")) if lab else "")
            tabela = tab.find("table")
            linhas = cp.linhas_tabela(tabela)[0] if tabela is not None else []
            total = 0
            for linha in linhas:
                ch = next((v for k, v in linha.items() if cp.norm(k).startswith("ch total")), None)
                horas = _horas(ch)
                total += horas or 0
                if detalhar:
                    sub.itens.append(
                        ItemCH(
                            descricao=next(
                                (v for k, v in linha.items() if cp.norm(k).startswith("descri")),
                                None,
                            ),
                            periodo=next(
                                (v for k, v in linha.items() if cp.norm(k).startswith("per")),
                                None,
                            ),
                            ch_semanal=next(
                                (v for k, v in linha.items() if "semanal" in cp.norm(k)), None
                            ),
                            ch_total=horas,
                        )
                    )
            sub.quantidade = len(linhas)
            sub.ch_total = total if linhas else None
            grupo.subgrupos.append(sub)
        totais = [s.ch_total for s in grupo.subgrupos if s.ch_total is not None]
        grupo.ch_total = sum(totais) if totais else 0
        grupos.append(grupo)
    return grupos, msgs


async def _ajax(nav: Navegador, f: _FormCH, extra: dict[str, str]) -> httpx.Response:
    dados = dict(f.campos)
    dados.update({"AJAXREQUEST": f.container, "AJAX:EVENTS_COUNT": "1"})
    dados.update(extra)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return await nav.enviar(jsf.FormSubmission(url=f.url, data=dados))


async def _sugerir(nav: Navegador, f: _FormCH, consulta: str) -> list[str]:
    extra = {f.campo_nome: consulta, "inputvalue": consulta, **f.param_sugestao}
    return parse_sugestoes_docente((await _ajax(nav, f, extra)).text)


def _escolher(nomes: list[str], docente: str) -> int | None:
    """Índice do docente: nome igual (sem acento/maiúsculas) ou sugestão única."""
    alvo = cp.norm(docente)
    iguais = [i for i, n in enumerate(nomes) if cp.norm(n) == alvo]
    if len(iguais) == 1:
        return iguais[0]
    if len(nomes) == 1:
        return 0
    return None


def _periodo(ano: int | None, mes_inicio: int | None, mes_fim: int | None) -> tuple[int, int, int]:
    hoje = hoje_sigaa()
    a = int(ano) if ano else hoje.year
    if not 1990 <= a <= hoje.year + 1:
        raise SigaaError(f"Ano inválido: {ano}.")
    mi = int(mes_inicio) if mes_inicio else 1
    mf = int(mes_fim) if mes_fim else (hoje.month if a == hoje.year else 12)
    if not (1 <= mi <= 12 and 1 <= mf <= 12) or mi > mf:
        raise SigaaError("Meses inválidos: use 1 a 12, com mes_inicio <= mes_fim.")
    return a, mi, mf


async def relatorio_ch(
    client: SigaaClient,
    docente: str,
    ano: int | None = None,
    mes_inicio: int | None = None,
    mes_fim: int | None = None,
) -> dict[str, Any]:
    nome = clean(docente)
    if len(re.sub(r"[^0-9a-z]", "", texto_consulta(nome))) < 3:
        raise SigaaError("Informe ao menos 3 letras do nome do docente.")
    a, mi, mf = _periodo(ano, mes_inicio, mes_fim)
    async with client.navegar() as nav:
        pagina = await cp.abrir_menu(nav, LINK_CH)
        f = parse_form_ch(pagina)
        consulta = texto_consulta(nome)
        nomes = await _sugerir(nav, f, consulta)
        if not nomes and " " in consulta and "%" not in consulta:
            consulta = "%" + "%".join(consulta.split())
            nomes = await _sugerir(nav, f, consulta)
        indice = _escolher(nomes, nome)
        if indice is None:
            return {
                "docente_encontrado": False,
                "candidatos": nomes[:20],
                "mensagem": (
                    "Nenhum docente encontrado com esse nome."
                    if not nomes
                    else "Vários docentes correspondem; chame de novo com o nome completo de "
                    "um dos candidatos."
                ),
            }
        escolhido = nomes[indice]
        selecao = {f.campo_nome: escolhido, f.campo_selecao: str(indice)}
        if f.param_selecao:
            await _ajax(nav, f, selecao | {f.param_selecao: f.param_selecao})
        dados = dict(f.campos)
        dados.update(
            {
                f.campo_nome: escolhido,
                f.campo_selecao: "",
                "form:selectMesInicio": str(mi),
                "form:inputAnoInicio": str(a),
                "form:selectMesFinal": str(mf),
                "form:inputAnoFinal": str(a),
                f.botao[0]: f.botao[1],
            }
        )
        resp = await nav.enviar(jsf.FormSubmission(url=f.url, data=dados), timeout=TIMEOUT_BUSCA)
    emitido = docente_do_relatorio(resp.text)
    if emitido and cp.norm(emitido) != cp.norm(escolhido):
        raise SigaaError("O SIGAA emitiu o relatório de outro docente; tente de novo.")
    grupos, msgs = parse_relatorio_ch(resp.text)
    totais = [g.ch_total for g in grupos if g.ch_total is not None]
    rel = RelatorioCH(
        docente=escolhido,
        periodo=f"{mi:02d}/{a} a {mf:02d}/{a}",
        grupos=grupos,
        ch_total=sum(totais) if totais else None,
        mensagens=msgs,
    )
    return {"docente_encontrado": True, **to_dict(rel)}


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def defesas_pos_graduacao(
    termo: str | None = None,
    tipo: str | None = None,
    nivel: str | None = None,
    programa: str | None = None,
    docente: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    limite: int = 30,
    atualizar: bool = False,
) -> Any:
    """Bancas de qualificação e defesa de mestrado/doutorado da UNIR (Outros > Produções
    Intelectuais > Consultar Defesas de Pós-graduação), em ordem cronológica.

    Sem nenhum filtro, busca as bancas dos próximos 30 dias. Retorna ``total`` (do SIGAA),
    ``defesas`` (título, tipo, data, nível e programa; nome e matrícula do discente não são
    devolvidos), ``filtros`` usados, ``truncado`` e ``mensagens``.

    Args:
        termo: trecho do título do trabalho.
        tipo: "defesa" ou "qualificação".
        nivel: "mestrado" ou "doutorado".
        programa: nome (ou parte) do programa de pós-graduação.
        docente: nome de docente da banca.
        data_inicio: data inicial (dd/mm/aaaa).
        data_fim: data final (dd/mm/aaaa).
        limite: máximo de bancas devolvidas (1 a 100; padrão 30).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(
            await buscar_defesas(
                get_client(), termo, tipo, nivel, programa, docente, data_inicio, data_fim, limite
            )
        )

    partes = [termo, tipo, nivel, programa, docente, data_inicio, data_fim, str(limite)]
    if not any(partes[:-1]):
        partes.append(hoje_sigaa().isoformat())
    return await cached("buscas:defesas:" + "|".join(cp.norm(p) for p in partes), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def acervo_docentes(
    termo: str | None = None, limite: int = 30, atualizar: bool = False
) -> Any:
    """Acervo de produções intelectuais dos docentes (Outros > Produções Intelectuais >
    Acervo dos Docentes).

    Retorna ``itens`` (colunas do SIGAA), ``total``, ``truncado`` e ``mensagens``. Em
    15/12/2026 esta página do SIGAA da UNIR dava erro interno ("Comportamento
    Inesperado!"); nesse caso a ferramenta devolve ``erro`` explicando que a falha é do
    próprio SIGAA.

    Args:
        termo: palavra para buscar/filtrar (título, autor...).
        limite: máximo de itens devolvidos (1 a 100; padrão 30).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar_acervo(get_client(), termo, limite)

    return await cached(f"buscas:acervo:{cp.norm(termo)}:{limite}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def carga_horaria_docente(
    docente: str,
    ano: int | None = None,
    mes_inicio: int | None = None,
    mes_fim: int | None = None,
    atualizar: bool = False,
) -> Any:
    """Relatório público de carga horária de um docente (Outros > Relatório de Carga Horária
    Docente).

    Retorna ``docente`` (nome como no SIGAA), ``periodo``, ``ch_total`` e ``grupos`` (Aulas,
    Auxiliar ao Ensino, Orientações, Projetos, Administrativo), cada um com subgrupos
    (quantidade e CH total). Só as aulas são detalhadas (componente/turma, período, CH
    semanal e total); orientações, projetos e cargos vêm só como quantidade e CH, sem nomes
    de estudantes. Se o nome casar com vários docentes, devolve ``docente_encontrado``
    false e os ``candidatos`` para escolher.

    Args:
        docente: nome do docente (ao menos 3 letras; o nome completo evita ambiguidade).
        ano: ano do relatório. Padrão: ano atual.
        mes_inicio: mês inicial (1 a 12). Padrão: 1.
        mes_fim: mês final (1 a 12). Padrão: mês atual (ou 12 para anos anteriores).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await relatorio_ch(get_client(), docente, ano, mes_inicio, mes_fim)

    chave = f"buscas:ch:{cp.norm(docente)}:{ano or ''}:{mes_inicio or ''}:{mes_fim or ''}"
    return await cached(chave, f, atualizar)
