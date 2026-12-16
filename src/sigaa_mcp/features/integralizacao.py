"""Integralização do curso: progresso em carga horária e componentes obrigatórios pendentes.

Origem (mapeamento em ``docs/features/integralizacao.md``):

* Resumo: quadro "Dados Institucionais" / "Integralizações" da página clássica do portal do
  discente (GET ``/sigaa/portais/discente/discente.jsf``), que traz curso, nível, status,
  entrada, CH obrigatória/optativa/complementar pendente, CH total do currículo e o percentual
  integralizado com casas decimais. Se essa página não vier, usa o cabeçalho do portal beta
  (CH obrigatória/optativa pendente, CH total e % arredondado).
* Componentes pendentes: *Ensino > Consultas Gerais > Consultar Estrutura Curricular* (busca
  pelo curso do estudante → "Relatório da Estrutura Curricular") cruzado com o relatório de
  notas (*Consultar Minhas Notas*) e conferido com a CH obrigatória pendente informada pelo
  SIGAA.

Somente leitura. Nome, matrícula, CPF e e-mail exibidos nessas páginas nunca são devolvidos.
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
from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, get_client, mcp
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.models import PeriodoNotas, to_dict
from sigaa_mcp.parsers import clean, extract_messages, parse_relatorio_notas, soup_of

#: Portal do discente no layout antigo (GET): tem o quadro "Dados Institucionais".
PORTAL_CLASSICO = "/sigaa/portais/discente/discente.jsf"
LINK_ESTRUTURA = "Consultar Estrutura Curricular"
#: Máximo de relatórios abertos para desempatar currículos ativos do mesmo curso.
MAX_CANDIDATOS = 3

# --------------------------------------------------------------------------- modelos


@dataclass
class Integralizacao:
    """Progresso no curso (cargas horárias em horas)."""

    curso: str | None = None
    nivel: str | None = None
    status: str | None = None
    entrada: str | None = None
    semestre_atual: str | None = None
    ch_obrigatoria_pendente: int | None = None
    ch_optativa_pendente: int | None = None
    ch_complementar_pendente: int | None = None
    ch_total_curriculo: int | None = None
    percentual_integralizado: float | None = None
    # rótulo do SIGAA -> texto original (ex.: {"CH. Obrigatória Pendente": "120"})
    textos_originais: dict[str, str] = field(default_factory=dict)
    fonte: str | None = None  # "portal_classico" | "portal_beta"


@dataclass
class ComponenteCurricular:
    codigo: str
    nome: str
    ch: int | None
    ch_detalhada: str | None = None
    tipo: str | None = None
    natureza: str | None = None  # OBRIGATORIO | OPTATIVO | COMPLEMENTAR
    nivel: str | None = None  # seção do relatório (ex.: "3º Nível")


@dataclass
class EstruturaCurricular:
    codigo: str | None = None
    matriz: str | None = None
    periodo_vigor: str | None = None
    ch_minima: int | None = None
    ch_obrigatoria: int | None = None
    ch_optativa_minima: int | None = None
    ch_complementar_minima: int | None = None
    prazo_semestres: dict[str, int] = field(default_factory=dict)
    componentes: list[ComponenteCurricular] = field(default_factory=list)


@dataclass
class LinhaEstrutura:
    """Uma linha da lista de estruturas curriculares encontradas na busca."""

    codigo: str
    ano_periodo: str | None
    matriz: str | None
    situacao: str | None


@dataclass
class ComponentePendente:
    codigo: str
    nome: str
    ch: int | None
    nivel: str | None
    tipo: str | None
    # em_andamento (matriculado no semestre atual) | nao_cursado | sem_aprovacao
    situacao: str
    ultima_situacao_sigaa: str | None = None
    ultimo_periodo: str | None = None


@dataclass
class ComponentesPendentes:
    curriculo: dict[str, Any]
    ch_obrigatoria_pendente_sigaa: int | None
    ch_pendentes_listados: int
    conferido: bool
    pendentes: list[ComponentePendente] = field(default_factory=list)
    possivelmente_pendentes: list[ComponentePendente] = field(default_factory=list)
    integralizados_sem_registro_de_nota: list[str] = field(default_factory=list)
    total_obrigatorios: int = 0
    observacao: str = ""


# --------------------------------------------------------------------------- utilitários


def _norm(texto: str | None) -> str:
    """Minúsculas, sem acentos e com espaços simples (para comparar rótulos e cursos)."""
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def _inteiro(texto: str | None) -> int | None:
    """' 120 ', ' 4000h ', '1.200' -> int; vazio/'--' -> None."""
    m = re.search(r"\d[\d.]*", clean(texto))
    return int(m.group(0).replace(".", "")) if m else None


def _ch_por_rotulo(rotulo: str) -> str | None:
    r = _norm(rotulo).rstrip(":").replace(" do ", " ")
    if not r.startswith("ch"):
        return None
    if "obrigatoria" in r and "pendente" in r:
        return "ch_obrigatoria_pendente"
    if "optativa" in r and "pendente" in r:
        return "ch_optativa_pendente"
    if "complementar" in r and "pendente" in r:
        return "ch_complementar_pendente"
    if "total" in r and "curriculo" in r:
        return "ch_total_curriculo"
    return None


#: Campos de "Dados Institucionais" devolvidos (matrícula e e-mail ficam de fora).
_DADOS_INSTITUCIONAIS = {
    "curso": "curso",
    "nivel": "nivel",
    "status": "status",
    "entrada": "entrada",
}

# --------------------------------------------------------------------------- parsers


def _dados_institucionais(soup: BeautifulSoup, res: Integralizacao) -> bool:
    titulo = next(
        (h for h in soup.find_all("h4") if _norm(h.get_text()) == "dados institucionais"), None
    )
    if titulo is None or titulo.parent is None:
        return False
    for tr in titulo.parent.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) != 2:
            continue
        rotulo = clean(tds[0].get_text(" "))
        chave = _DADOS_INSTITUCIONAIS.get(_norm(rotulo).rstrip(":").strip())
        if chave and getattr(res, chave) is None:
            valor = clean(tds[1].get_text(" ")) or None
            setattr(res, chave, valor)
            if valor:
                res.textos_originais[rotulo.rstrip(":").strip()] = valor
    # Barra de progresso clássica: <div style="width: 90.82568807339449%; ...">
    for div in titulo.parent.find_all("div", style=True):
        if m := re.search(r"width:\s*([\d.]+)%", div["style"]):
            res.percentual_integralizado = round(float(m.group(1)), 2)
            break
    for td in titulo.parent.find_all("td"):
        t = clean(td.get_text(" "))
        if re.fullmatch(r"\d+(?:[.,]\d+)?%\s*Integralizado", t, re.IGNORECASE):
            res.textos_originais["Integralizado"] = t
            if res.percentual_integralizado is None:
                res.percentual_integralizado = float(t.split("%")[0].replace(",", "."))
            break
    return True


def _cabecalho_beta(soup: BeautifulSoup, res: Integralizacao) -> None:
    ident = soup.select_one(".painel-usuario-identificacao")
    if ident is not None:
        if (sem := ident.select_one(".matricula")) and (
            m := re.search(r"\d{4}\.\d", sem.get_text(" "))
        ):
            res.semestre_atual = m.group(0)
        if res.curso is None:
            for div in ident.find_all("div", recursive=False):
                t = clean(div.get_text(" "))
                # 1ª div: "Olá, <nome>" (dado pessoal, ignorada); a com classe é o semestre.
                if t and not div.get("class") and not _norm(t).startswith("ola"):
                    res.curso = t
                    break
    if res.percentual_integralizado is None and (barra := soup.select_one(".progress-bar")):
        t = clean(barra.get_text(" "))
        if m := re.search(r"(\d+(?:[.,]\d+)?)\s*%", t):
            res.percentual_integralizado = float(m.group(1).replace(",", "."))
            res.textos_originais.setdefault("Integralizado", t)


def parse_integralizacao(html: str) -> Integralizacao:
    """Resumo de integralização do portal do discente (layout clássico ou beta)."""
    soup = soup_of(html)
    res = Integralizacao()
    classico = _dados_institucionais(soup, res)
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) != 2:
            continue
        rotulo = clean(tds[0].get_text(" "))
        chave = _ch_por_rotulo(rotulo)
        if chave and getattr(res, chave) is None:
            texto = clean(tds[1].get_text(" "))
            setattr(res, chave, _inteiro(texto))
            res.textos_originais[rotulo] = texto
    _cabecalho_beta(soup, res)
    if res.ch_obrigatoria_pendente is None and res.ch_total_curriculo is None:
        raise SigaaError(
            "Resumo de integralização não encontrado no portal do discente "
            "(o layout do SIGAA mudou?)."
        )
    res.fonte = "portal_classico" if classico else "portal_beta"
    return res


def parse_lista_estruturas(html: str) -> list[LinhaEstrutura]:
    """Resultado da busca em 'Consultar Estrutura Curricular' (``table.listagem``)."""
    soup = soup_of(html)
    linhas: list[LinhaEstrutura] = []
    for tabela in soup.select("table.listagem"):
        cab = [_norm(c.get_text(" ")) for c in tabela.select("thead tr")[0].find_all(["td", "th"])]
        if not cab or not cab[0].startswith("cod"):
            continue
        for tr in tabela.find_all("tr"):
            if tr.find_parent("thead") is not None:
                continue
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            if len(tds) < 2 or not tds[0]:
                continue
            d = dict(zip(cab, tds, strict=False))
            linhas.append(
                LinhaEstrutura(
                    codigo=tds[0],
                    ano_periodo=d.get("ano-periodo") or None,
                    matriz=d.get("matriz curricular") or None,
                    situacao=d.get("situacao") or None,
                )
            )
    return linhas


def _link_relatorio(html: str, codigo: str) -> Tag | None:
    soup = soup_of(html)
    for tabela in soup.select("table.listagem"):
        for tr in tabela.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if not tds or clean(tds[0].get_text(" ")) != codigo:
                continue
            for a in tr.find_all("a"):
                if "relat" in _norm(a.get("title")) and "jsfcljs" in (a.get("onclick") or ""):
                    return a
    return None


def _celulas_expandidas(tr: Tag) -> list[str]:
    cab: list[str] = []
    for td in tr.find_all(["td", "th"], recursive=False):
        cab += [_norm(td.get_text(" "))] * int(td.get("colspan") or 1)
    return cab


def parse_estrutura_curricular(html: str) -> EstruturaCurricular:
    """'Relatório da Estrutura Curricular' (``/sigaa/graduacao/curriculo/lista.jsf``)."""
    soup = soup_of(html)
    est = EstruturaCurricular()
    rotulos: dict[str, str] = {}
    for th in soup.select("table.formulario th"):
        td = th.find_next_sibling("td")
        if td is not None:
            rotulos.setdefault(_norm(th.get_text(" ")).rstrip(":").strip(), clean(td.get_text(" ")))
    est.codigo = rotulos.get("codigo") or None
    est.matriz = rotulos.get("matriz curricular") or None
    if vigor := rotulos.get("periodo letivo de entrada em vigor"):
        est.periodo_vigor = re.sub(r"\s*\.\s*", ".", vigor)
    est.ch_minima = _inteiro(rotulos.get("carga horaria minima"))
    est.ch_obrigatoria = _inteiro(rotulos.get("total"))
    est.ch_optativa_minima = _inteiro(rotulos.get("carga horaria optativa minima"))
    est.ch_complementar_minima = _inteiro(rotulos.get("carga horaria complementar minima"))
    for rot, chave in (("minimo", "minimo"), ("medio", "medio"), ("maximo", "maximo")):
        if (v := _inteiro(rotulos.get(rot))) is not None:
            est.prazo_semestres[chave] = v

    secao: str | None = None
    cab: list[str] = []
    for tr in soup.find_all("tr"):
        classes = tr.get("class") or []
        if "tituloRelatorio" in classes:
            secao = clean(tr.get_text(" ")) or None
        elif "header" in classes:
            cab = _celulas_expandidas(tr)
        elif "componentes" in classes:
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            if len(tds) < 2:
                continue
            d = dict(zip(cab[2:], tds[2:], strict=False)) if cab else {}
            nome, ch = tds[1], None
            if m := re.match(r"(?P<nome>.*?)\s*-\s*(?P<ch>\d+)\s*h$", tds[1]):
                nome, ch = m.group("nome"), int(m.group("ch"))
            detalhada = d.get("ch detalhada") or (tds[2] if len(tds) > 2 else None)
            if ch is None and detalhada:
                ch = sum(int(x) for x in re.findall(r"(\d+)\s*h", detalhada)) or None
            est.componentes.append(
                ComponenteCurricular(
                    codigo=tds[0],
                    nome=nome,
                    ch=ch,
                    ch_detalhada=detalhada or None,
                    tipo=d.get("tipo") or (tds[3] if len(tds) > 3 else None) or None,
                    natureza=d.get("natureza") or (tds[4] if len(tds) > 4 else None) or None,
                    nivel=secao,
                )
            )
    if not est.componentes and est.codigo is None:
        msgs = extract_messages(soup)
        raise SigaaError(
            "Relatório da estrutura curricular não reconhecido"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        )
    return est


# --------------------------------------------------------------------------- cruzamento

_APROVADO_RE = re.compile(r"^(APROVAD|APROVEITAD|DISPENSAD|CUMPRI|INCORPORAD|TRANSFERID|CONCLU)")
_EM_CURSO_RE = re.compile(r"^(MATRICULAD|EM ESPERA|CURSANDO|EM ANDAMENTO)")


def _eh_obrigatorio(c: ComponenteCurricular) -> bool:
    return _norm(c.natureza).startswith("obrigat")


def calcular_pendentes(
    estrutura: EstruturaCurricular,
    notas: list[PeriodoNotas],
    ch_pendente_sigaa: int | None,
    semestre_atual: str | None = None,
) -> ComponentesPendentes:
    """Obrigatórios do currículo sem aprovação no relatório de notas, conferidos com a CH
    obrigatória pendente do SIGAA.

    O relatório de notas não mostra componentes integralizados por aproveitamento ou
    equivalência; por isso a soma é conferida: se só os componentes em andamento explicam a
    CH pendente, os demais "sem nota" já estão integralizados.
    """
    periodos = [p.periodo for p in notas if re.fullmatch(r"\d{4}\.\d", p.periodo)]
    atual = semestre_atual or (max(periodos) if periodos else None)
    historico: dict[str, list[tuple[str, str | None]]] = {}
    for p in notas:
        for d in p.disciplinas:
            historico.setdefault(d.codigo.strip().upper(), []).append((p.periodo, d.situacao))

    obrigatorios = [c for c in estrutura.componentes if _eh_obrigatorio(c)]
    candidatos: list[ComponentePendente] = []
    for c in obrigatorios:
        regs = sorted(historico.get(c.codigo.strip().upper(), []), key=lambda r: r[0])
        if any(s and _APROVADO_RE.match(s.upper()) for _, s in regs):
            continue
        ultimo_periodo, ultima = regs[-1] if regs else (None, None)
        if regs and ultimo_periodo == atual and (ultima is None or _EM_CURSO_RE.match(ultima)):
            situacao = "em_andamento"
        elif regs:
            situacao = "sem_aprovacao"
        else:
            situacao = "nao_cursado"
        candidatos.append(
            ComponentePendente(
                codigo=c.codigo,
                nome=c.nome,
                ch=c.ch,
                nivel=c.nivel,
                tipo=c.tipo,
                situacao=situacao,
                ultima_situacao_sigaa=ultima,
                ultimo_periodo=ultimo_periodo,
            )
        )

    def soma(xs: list[ComponentePendente]) -> int:
        return sum(x.ch or 0 for x in xs)

    curriculo = {
        k: v for k, v in to_dict(estrutura).items() if k != "componentes" and v not in ({}, None)
    }
    res = ComponentesPendentes(
        curriculo=curriculo,
        ch_obrigatoria_pendente_sigaa=ch_pendente_sigaa,
        ch_pendentes_listados=0,
        conferido=False,
        total_obrigatorios=len(obrigatorios),
    )
    andamento = [c for c in candidatos if c.situacao == "em_andamento"]
    sem_nota = [c for c in candidatos if c.situacao == "nao_cursado"]
    if ch_pendente_sigaa is None:
        res.pendentes = candidatos
        res.observacao = (
            "O SIGAA não informou a CH obrigatória pendente; a lista não pôde ser conferida e "
            "pode incluir componentes integralizados por aproveitamento ou equivalência."
        )
    elif soma(candidatos) == ch_pendente_sigaa:
        res.pendentes, res.conferido = candidatos, True
        res.observacao = "A soma das cargas horárias confere com a CH obrigatória pendente."
    elif soma(andamento) == ch_pendente_sigaa:
        res.pendentes, res.conferido = andamento, True
        outros = [c for c in candidatos if c.situacao != "em_andamento"]
        res.integralizados_sem_registro_de_nota = [c.codigo for c in outros]
        res.observacao = (
            "A CH obrigatória pendente corresponde exatamente aos componentes em andamento. "
            f"{len(outros)} componente(s) obrigatório(s) sem aprovação no relatório de notas já "
            "contam como integralizados (aproveitamento, equivalência ou dispensa)."
        )
    else:
        res.pendentes = andamento
        res.possivelmente_pendentes = [c for c in candidatos if c.situacao != "em_andamento"]
        res.observacao = (
            f"A soma não confere com a CH obrigatória pendente do SIGAA ({ch_pendente_sigaa} h). "
            "Os componentes em 'possivelmente_pendentes' não têm aprovação no relatório de "
            "notas, mas alguns podem ter sido integralizados por aproveitamento ou equivalência"
            f" ({len(sem_nota)} sem nenhum registro de nota). Confira no histórico "
            "(ferramenta baixar_historico)."
        )
    res.ch_pendentes_listados = soma(res.pendentes)
    return res


# --------------------------------------------------------------------------- navegação


async def _resumo(nav, portal: httpx.Response) -> Integralizacao:
    """Resumo pela página clássica (mais completa); cai para o cabeçalho do portal beta."""
    try:
        classico = await nav.get(PORTAL_CLASSICO)
        return parse_integralizacao(classico.text)
    except (SigaaError, httpx.HTTPStatusError):
        return parse_integralizacao(portal.text)


async def buscar_integralizacao(client: SigaaClient) -> Integralizacao:
    async with client.navegar() as nav:
        portal = await nav.portal()
        return await _resumo(nav, portal)


def _opcao_curso(form: Tag, curso: str) -> tuple[str, str] | None:
    """Opção do select de cursos cujo texto é o início do curso do estudante (a mais longa).

    Ex.: curso "CURSO X/UNIDADE - CIDADE - BACHARELADO - MT" casa com a opção
    "CURSO X/UNIDADE - CIDADE - BACHARELADO" (o resto, "MT", é o turno).
    """
    alvo = _norm(curso)
    melhor: tuple[str, str] | None = None
    for opt in form.select("select option"):
        valor = opt.get("value") or ""
        texto = _norm(opt.get_text(" "))
        if not valor or valor == "0" or not texto or not alvo.startswith(texto):
            continue
        if melhor is None or len(texto) > len(melhor[1]):
            melhor = (valor, texto)
    return melhor


def _montar_busca(
    pagina: httpx.Response, curso: str | None, curriculo: str | None
) -> tuple[jsf.FormSubmission, str]:
    soup = soup_of(pagina.text)
    try:
        form = jsf.find_form(soup, "busca")
    except jsf.JsfError as e:
        msgs = extract_messages(soup)
        raise SigaaError(
            "Formulário de busca de estrutura curricular não encontrado"
            + (": " + " | ".join(msgs) if msgs else " (o layout do SIGAA mudou?).")
        ) from e
    data = jsf.form_fields(form)
    # Como o navegador: checkbox marcado sem atributo value é enviado como "on"
    # (jsf.form_fields manda ""; sugestão para o núcleo).
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name") in data and not cb.has_attr("value"):
            data[cb["name"]] = "on"

    def nome(sufixo: str) -> str:
        el = form.find(attrs={"name": re.compile(rf":{sufixo}$")})
        if el is None:
            raise SigaaError(f"Campo '{sufixo}' da busca de estrutura curricular não encontrado.")
        return el["name"]

    turno = ""
    if curriculo:
        data[nome("checkCodigo")] = "on"
        data[nome("codigo")] = curriculo
        data.pop(nome("somenteAtivas"), None)  # o currículo do estudante pode estar inativo
    else:
        if not curso:
            raise SigaaError(
                "Curso do estudante não identificado; informe o código do currículo "
                "(parâmetro curriculo)."
            )
        opcao = _opcao_curso(form, curso)
        if opcao is None:
            raise SigaaError(
                f"Curso '{curso}' não encontrado na consulta de estrutura curricular; informe "
                "o código do currículo (parâmetro curriculo)."
            )
        data[nome("checkCurso")] = "on"
        data[nome("curso")] = opcao[0]
        turno = _norm(curso)[len(opcao[1]) :].strip(" -")
    botao = next(
        (
            i
            for i in form.find_all("input", attrs={"type": "submit"})
            if _norm(i.get("value")) == "buscar"
        ),
        None,
    )
    if botao is None:
        raise SigaaError("Botão 'Buscar' da consulta de estrutura curricular não encontrado.")
    data[botao["name"]] = botao.get("value", "Buscar")
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=data), turno


def _filtrar_turno(linhas: list[LinhaEstrutura], turno: str) -> list[LinhaEstrutura]:
    if not turno or len(linhas) <= 1:
        return linhas
    mesmas = [ln for ln in linhas if _norm(ln.matriz).endswith(f"- {turno}")]
    return mesmas or linhas


def _descrever(linhas: list[LinhaEstrutura]) -> str:
    return "; ".join(
        f"{ln.codigo} ({ln.ano_periodo or '?'}, {ln.matriz or '?'}, {ln.situacao or '?'})"
        for ln in linhas
    )


async def buscar_estrutura(
    client: SigaaClient, curriculo: str | None = None
) -> tuple[Integralizacao, EstruturaCurricular]:
    """Resumo + relatório da estrutura curricular do estudante (ou do ``curriculo`` dado)."""
    async with client.navegar() as nav:
        portal = await nav.portal()
        resumo = await _resumo(nav, portal)
        pagina = await nav.clicar(portal, LINK_ESTRUTURA)
        sub, turno = _montar_busca(pagina, resumo.curso, curriculo)
        lista = await nav.enviar(sub)
        linhas = parse_lista_estruturas(lista.text)
        if curriculo:
            linhas = [ln for ln in linhas if ln.codigo == curriculo.strip()]
        linhas = _filtrar_turno(linhas, turno)
        if not linhas:
            msgs = extract_messages(lista.text)
            raise SigaaError(
                "Nenhuma estrutura curricular encontrada"
                + (f" para o currículo '{curriculo}'" if curriculo else " para o curso")
                + (": " + " | ".join(msgs) if msgs else ".")
            )
        if len(linhas) > MAX_CANDIDATOS:
            raise SigaaError(
                "Há várias estruturas curriculares ativas para o curso; informe o código do "
                f"currículo (parâmetro curriculo). Opções: {_descrever(linhas)}"
            )
        estruturas: list[EstruturaCurricular] = []
        for ln in linhas:
            a = _link_relatorio(lista.text, ln.codigo)
            if a is None:
                raise SigaaError("Link 'Relatório da Estrutura Curricular' não encontrado.")
            estruturas.append(parse_estrutura_curricular((await nav.clicar_link(lista, a)).text))
    if len(estruturas) > 1:
        iguais = [e for e in estruturas if e.ch_minima == resumo.ch_total_curriculo]
        if len(iguais) != 1:
            raise SigaaError(
                "Não foi possível identificar o currículo do estudante entre as estruturas "
                "ativas do curso; informe o código (parâmetro curriculo). Opções: "
                + _descrever(linhas)
            )
        estruturas = iguais
    return resumo, estruturas[0]


async def buscar_pendentes(
    client: SigaaClient, curriculo: str | None = None
) -> ComponentesPendentes:
    resumo, estrutura = await buscar_estrutura(client, curriculo)
    notas = parse_relatorio_notas(await client.html_relatorio_notas())
    return calcular_pendentes(
        estrutura, notas, resumo.ch_obrigatoria_pendente, resumo.semestre_atual
    )


# --------------------------------------------------------------------------- ferramentas


def _erro_http(e: httpx.HTTPError) -> dict[str, str]:
    if isinstance(e, httpx.TimeoutException):
        return {"erro": "O SIGAA demorou demais para responder; tente novamente mais tarde."}
    return {"erro": f"Falha de comunicação com o SIGAA ({type(e).__name__})."}


@mcp.tool(annotations=SOMENTE_LEITURA)
async def integralizacao(atualizar: bool = False) -> Any:
    """Progresso do estudante no curso (integralização curricular), do portal do discente.

    Retorna curso, nível, status, período de entrada, semestre atual, cargas horárias em
    horas (``ch_obrigatoria_pendente``, ``ch_optativa_pendente``,
    ``ch_complementar_pendente``, ``ch_total_curriculo``) e ``percentual_integralizado``
    (0 a 100), além dos textos originais exibidos pelo SIGAA. Para a lista de disciplinas
    obrigatórias que faltam, use ``componentes_pendentes``.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            return to_dict(await buscar_integralizacao(get_client()))

        return await cached("integralizacao:resumo", f, atualizar)
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def componentes_pendentes(curriculo: str | None = None, atualizar: bool = False) -> Any:
    """Componentes curriculares obrigatórios que faltam para concluir o curso.

    Cruza a estrutura curricular do curso (Ensino > Consultas Gerais > Consultar Estrutura
    Curricular) com o relatório de notas e confere a soma com a CH obrigatória pendente
    informada pelo SIGAA. Retorna o currículo (código, matriz, cargas horárias mínimas,
    prazos), ``pendentes`` (código, nome, CH, nível/semestre, ``situacao``: em_andamento,
    nao_cursado ou sem_aprovacao), ``conferido`` (true quando a soma confere com o SIGAA),
    ``possivelmente_pendentes`` (quando não confere) e uma ``observacao`` explicando o
    resultado. Faz cerca de 7 requisições ao SIGAA.

    Args:
        curriculo: código da estrutura curricular (ex.: "12345"). Opcional: por padrão é
            identificado pelo curso do estudante.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    try:

        async def f():
            return to_dict(await buscar_pendentes(get_client(), curriculo))

        chave = f"integralizacao:pendentes:{(curriculo or '').strip()}"
        return await cached(chave, f, atualizar)
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)
