"""Parsers de HTML do SIGAA (UNIR, v4.19).

Cada função recebe HTML e devolve modelos. Não fazem requisições, o que permite testá-las
com fixtures. Os seletores foram mapeados no SIGAA da UNIR em 12/2026; veja
``docs/mapeamento-sigaa.md``.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from .models import (
    Bloco,
    Frequencia,
    Link,
    NotaDisciplina,
    PeriodoNotas,
    RegistroFrequencia,
    Topico,
    Turma,
    TurmaVirtual,
)

_PERIODO_RE = re.compile(r"^\d{4}\.\d$")
_WS_RE = re.compile(r"[ \t\r\f\v]+")


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def clean_multiline(node: Tag) -> str:
    text = node.get_text("\n")
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


# --------------------------------------------------------------------------- estado da sessão


def is_login_page(html: str) -> bool:
    soup = soup_of(html)
    return soup.find("form", attrs={"name": "loginForm"}) is not None


def is_logged_in(html: str) -> bool:
    return "logar.do?dispatch=logOff" in html


def extract_messages(html: str | BeautifulSoup) -> list[str]:
    """Mensagens de aviso/erro exibidas pelo SIGAA (ex.: 'Ainda não foram lançadas notas.')."""
    soup = soup_of(html) if isinstance(html, str) else html
    msgs: list[str] = []
    for sel in ("#painel-erros li", "ul.erros li", "ul.info li", "ul.warning li", ".mensagens li"):
        for li in soup.select(sel):
            t = clean(li.get_text(" "))
            if t and t not in msgs and "fechar mensagens" not in t:
                msgs.append(t)
    return msgs


def login_error(html: str) -> str | None:
    soup = soup_of(html)
    for sel in ("#painel-erros", ".erro", "center b", "p.erro"):
        node = soup.select_one(sel)
        if node:
            t = clean(node.get_text(" "))
            if t and ("inválid" in t.lower() or "senha" in t.lower()):
                return t
    if "Usuário e/ou senha inválidos" in html:
        return "Usuário e/ou senha inválidos"
    return None


# --------------------------------------------------------------------------- portal do discente


def parse_turmas_portal(html: str) -> list[Turma]:
    """Turmas do semestre na tabela 'Minhas turmas' do portal do discente (beta)."""
    soup = soup_of(html)
    turmas: list[Turma] = []
    vistos: set[tuple[str, str]] = set()
    for a in soup.find_all("a", onclick=re.compile(r"frontEndIdTurma")):
        tr = a.find_parent("tr")
        if tr is None:
            continue
        nome = clean(a.get_text(" "))
        if not nome:
            continue
        tds = tr.find_all("td", recursive=False)
        textos = [clean(td.get_text(" ")) for td in tds]
        codigo = textos[0] if textos else ""
        local = textos[2] if len(textos) > 2 else None
        horario = textos[3] if len(textos) > 3 else None
        periodo = _periodo_anterior(tr)
        chave = (codigo, nome)
        if chave in vistos:
            continue
        vistos.add(chave)
        turmas.append(
            Turma(
                codigo=codigo,
                nome=nome,
                periodo=periodo,
                local=local or None,
                horario=horario or None,
            )
        )
    return turmas


def _periodo_anterior(tr: Tag) -> str | None:
    for prev in tr.find_previous_siblings("tr"):
        t = clean(prev.get_text(" "))
        if _PERIODO_RE.match(t):
            return t
    return None


def find_turma_link(html: str, turma: str) -> Tag | None:
    """Acha o link de acesso a uma turma pelo código (ex.: DIN00059) ou parte do nome."""
    soup = soup_of(html)
    alvo = turma.strip().casefold()
    candidatos = []
    for a in soup.find_all("a", onclick=re.compile(r"frontEndIdTurma")):
        tr = a.find_parent("tr")
        primeira = clean(tr.find("td").get_text(" ")) if tr and tr.find("td") else ""
        nome = clean(a.get_text(" "))
        if primeira.casefold() == alvo or nome.casefold() == alvo:
            return a
        if alvo in nome.casefold():
            candidatos.append(a)
    return candidatos[0] if len(candidatos) == 1 else None


# --------------------------------------------------------------------------- relatório de notas


_COLUNAS_FIXAS = {"código", "disciplina", "resultado", "faltas", "situação"}


def parse_relatorio_notas(html: str) -> list[PeriodoNotas]:
    """'Ensino > Consultar Minhas Notas': uma ``table.tabelaRelatorio`` por período."""
    soup = soup_of(html)
    periodos: list[PeriodoNotas] = []
    for tabela in soup.select("table.tabelaRelatorio"):
        caption = tabela.find("caption")
        periodo = PeriodoNotas(periodo=clean(caption.get_text()) if caption else "?")
        cabecalho = [clean(th.get_text(" ")) for th in tabela.select("thead th")]
        for tr in tabela.select("tbody tr"):
            celulas = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            if len(celulas) < 2:
                continue
            linha = dict(zip(cabecalho, celulas, strict=False))
            nd = NotaDisciplina(
                codigo=linha.get("Código", celulas[0]),
                disciplina=linha.get("Disciplina", celulas[1]),
                resultado=_vazio(linha.get("Resultado")),
                faltas=_vazio(linha.get("Faltas")),
                situacao=_vazio(linha.get("Situação")),
                notas={k: v for k, v in linha.items() if k.casefold() not in _COLUNAS_FIXAS},
            )
            periodo.disciplinas.append(nd)
        periodos.append(periodo)
    return periodos


def _vazio(v: str | None) -> str | None:
    if v is None or v in {"", "--", "-"}:
        return None
    return v


# --------------------------------------------------------------------------- turma virtual


_RESUMO_RE = re.compile(r"^(?P<k>[^:]{5,120}):\s*(?P<v>\d+%?)\s*$")


def parse_frequencia(html: str) -> Frequencia:
    soup = soup_of(html)
    conteudo = soup.select_one("#conteudo") or soup
    freq = Frequencia(mensagens=extract_messages(soup))
    tabela = conteudo.select_one("table.listing")
    if tabela:
        for tr in tabela.select("tbody tr"):
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td")]
            if len(tds) >= 2:
                freq.registros.append(RegistroFrequencia(data=tds[0], situacao=tds[1]))
    # Totais: <div class="botoes-show"><b>Presenças Registradas:</b> 74<br/>...
    for b in conteudo.find_all("b"):
        rotulo = clean(b.get_text())
        if not rotulo.endswith(":"):
            continue
        valor = ""
        for sib in b.next_siblings:
            if getattr(sib, "name", None) in {"b", "br"}:
                break
            valor += sib.get_text() if hasattr(sib, "get_text") else str(sib)
        valor = clean(valor)
        if valor and re.fullmatch(r"\d+(?:[.,]\d+)?%?", valor):
            freq.resumo[rotulo.rstrip(":").strip()] = valor
    if not freq.resumo:  # formato alternativo: "Rótulo: valor" em texto corrido
        for linha in clean_multiline(conteudo).splitlines():
            m = _RESUMO_RE.match(linha)
            if m:
                freq.resumo[m.group("k").strip()] = m.group("v")
    return freq


def parse_turma_virtual(html: str, turma: str = "") -> TurmaVirtual:
    soup = soup_of(html)
    tv = TurmaVirtual(turma=turma)
    for topico in soup.select(".topico-aula"):
        titulo = topico.select_one(".titulo")
        corpo = topico.select_one(".conteudotopico")
        links = []
        if corpo:
            for a in corpo.find_all("a"):
                texto = clean(a.get_text(" "))
                if not texto:
                    continue
                href = a.get("href")
                links.append(Link(texto=texto, url=href if href and href != "#" else None))
        tv.topicos.append(
            Topico(
                titulo=clean(titulo.get_text(" ")) if titulo else "",
                conteudo=clean_multiline(corpo) if corpo else "",
                links=links,
            )
        )
    for bloco in soup.select(".blocoDireita"):
        header = bloco.select_one(".headerBloco")
        titulo = clean(header.get_text(" ")) if header else ""
        itens_li = bloco.select("ul.menu-direita > li")
        if itens_li:
            # <li><span class="data">11/12 14:00</span> <span class="descricao">2ª Avaliação</span>
            linhas = []
            for li in itens_li:
                data, desc = li.select_one(".data"), li.select_one(".descricao")
                if data and desc:
                    linhas.append(f"{clean(data.get_text())} - {clean(desc.get_text(' '))}")
                elif t := clean(li.get_text(" ")):
                    linhas.append(t)
        else:
            corpo = bloco.select_one(".rich-stglpanel-body") or bloco
            linhas = clean_multiline(corpo).splitlines()
            if linhas and titulo and linhas[0] == titulo:
                linhas = linhas[1:]
        tv.blocos.append(Bloco(titulo=titulo, itens=linhas))
    return tv
