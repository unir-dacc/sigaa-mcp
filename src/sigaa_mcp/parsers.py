"""Parsers de HTML do SIGAA (UNIR, v4.19).

Cada função recebe HTML e devolve modelos. Não fazem requisições, o que permite testá-las
com fixtures. Os seletores foram mapeados no SIGAA da UNIR em 12/2026; veja
``docs/mapeamento-sigaa.md``.
"""

from __future__ import annotations

import re
import unicodedata
import warnings
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from .erros import SigaaError, TurmaNaoEncontrada
from .models import (
    Bloco,
    Frequencia,
    Link,
    NotaDisciplina,
    PeriodoNotas,
    RegistroFrequencia,
    Topico,
    Turma,
    TurmaAnterior,
    TurmaVirtual,
)

_PERIODO_RE = re.compile(r"^\d{4}\.\d$")
_WS_RE = re.compile(r"[ \t\r\f\v]+")


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def soup_ajax(texto: str) -> BeautifulSoup:
    """Resposta A4J/RichFaces (XHTML servido como ``text/xml``) lida pelo parser HTML, que
    não depende do XML ser válido, sem o ``XMLParsedAsHTMLWarning`` do bs4."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


def linhas_sugestao(xml: str | BeautifulSoup, id_tabela: str = r"suggest$") -> list[list[str]]:
    """Textos das células (``td``) de cada ``tr.richfaces_suggestionEntry`` da tabela de
    sugestões de um autocomplete (``rich:suggestionbox``), cujo ``id`` casa com ``id_tabela``
    (regex; ex.: ``form:suggestion:suggest``). Sem a tabela: ``[]``.

    Cada feature decide qual célula usar (em geral a 1ª, oculta, tem o valor completo)."""
    soup = soup_ajax(xml) if isinstance(xml, str) else xml
    tabela = soup.find("table", id=re.compile(id_tabela))
    if tabela is None:
        return []
    out: list[list[str]] = []
    for tr in tabela.select("tr.richfaces_suggestionEntry"):
        if tds := tr.find_all("td"):
            out.append([clean(td.get_text(" ")) for td in tds])
    return out


def clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def sem_acento(texto: str | None) -> str:
    """'Avaliação' -> 'Avaliacao' (remove diacríticos)."""
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c))


def normalizar(texto: str | None) -> str:
    """Forma para comparar textos digitados com os do SIGAA: sem acentos, sem caixa e com
    espaços simples ('  Fórum  Geral ' -> 'forum geral')."""
    return clean(sem_acento(texto)).casefold()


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


# Onde o SIGAA mostra mensagens. Páginas internas: ``#painel-erros`` com ``ul.erros``,
# ``ul.info``, ``ul.warning`` ou ``ul.sucesso``; portal beta: ``#painel-mensagens`` com
# ``div.alert-*`` (texto direto ou ``div.conteudo > p <b>Ops!</b> + ul > li`` sem classe;
# no ``div.alert-warning`` os itens "sem dados" dividem a lista com o aviso global);
# "Acesso Negado": ``td.erro``; listas vazias: ``p.empty-listing`` ("Nenhum item foi
# encontrado"), ``p.vazio`` e a linha em vermelho de tabela vazia (``td[colspan] font
# color=red``, ex.: "Usuário atual não participa..."). A página de erro interno
# ("Comportamento Inesperado!", ``#painel-erro``) vira uma mensagem de erro (``erro_interno``).
_SELETOR_MENSAGENS = (
    "#painel-erros li, ul.erros li, ul.info li, ul.warning li, ul.sucesso li, .mensagens li, "
    "#painel-mensagens div.alert, div.alert-danger, div.alert-warning, div.alert-success, "
    "div.alert-info, div.alert-danger li, div.alert-success li, div.alert-info li, "
    "div.alert-warning li, td.erro, p.empty-listing, p.vazio, "
    'td[colspan] font[color="red" i]'
)
_ALERTAS = {"alert-danger", "alert-success", "alert-info", "alert-warning"}
#: Avisos do sistema que aparecem em toda página (não dizem nada sobre a consulta).
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
_RUIDO_RE = re.compile(
    r"^(?:[×x]\s+)?(?:fechar\s+(?=\S))?|\s*\(?fechar mensagens\)?\s*$", re.IGNORECASE
)


def _tipo_mensagem(node: Tag) -> str:
    """'erros', 'sucesso', 'avisos' ou 'info', pela classe do ``ul``/``div``/``td`` que
    contém a mensagem."""
    classes: set[str] = set(node.get("class") or [])
    for pai in node.parents:
        if pai.name in {"ul", "div"}:
            classes |= set(pai.get("class") or [])
        if pai.get("id") in {"painel-erros", "painel-mensagens"}:
            break
    if classes & {"erros", "erro", "alert-danger", "error"}:
        return "erros"
    if classes & {"sucesso", "success", "alert-success"}:
        return "sucesso"
    if classes & {"warning", "alert-warning"}:
        return "avisos"
    return "info"


def _alerta(node: Tag) -> Tag | None:
    """``div.alert-*`` do portal beta que contém ``node`` (ou o próprio ``node``)."""
    for n in [node, *node.parents]:
        if n.name == "div" and set(n.get("class") or []) & _ALERTAS:
            return n
        if n.get("id") == "painel-mensagens":
            break
    return None


def _prefixo_ops(li: Tag) -> str:
    """'Ops! ' para itens (``li``) de um alerta de erro cujo título (``p``) diz "Ops!"."""
    alerta = _alerta(li)
    if alerta is None or "alert-danger" not in (alerta.get("class") or []):
        return ""
    return "Ops! " if any("ops!" in p.get_text().casefold() for p in alerta.find_all("p")) else ""


def _texto_sem_botoes(node: Tag) -> str:
    """Texto do aviso sem o botão de fechar dos alertas do portal beta ("Fechar", "×")."""
    partes = [
        str(t)
        for t in node.find_all(string=True)
        if not any(
            p.name == "button" or "close" in (p.get("class") or [])
            for p in t.parents
            if p is not node and isinstance(p, Tag)
        )
    ]
    return clean(" ".join(partes))


def _eh_global(node: Tag, texto: str) -> bool:
    """Aviso global: texto de reinício/manutenção ou ``div.alert-warning`` com texto direto.
    Itens (``li``) de um ``div.alert-warning`` só são globais se o texto disser isso: o
    portal beta põe ali também avisos da consulta ("Não foram encontradas bolsas...")."""
    if _GLOBAL_RE.search(texto):
        return True
    alerta = _alerta(node)
    return (
        node.name != "li" and alerta is not None and "alert-warning" in (alerta.get("class") or [])
    )


def _sopa(html: str | BeautifulSoup) -> BeautifulSoup:
    return soup_of(html) if isinstance(html, str) else html


def breadcrumb(html: str | BeautifulSoup) -> Tag | None:
    """``<h2>Portal do Discente > ...</h2>`` das páginas internas (o portal não tem). Algumas
    instalações escrevem "Portal Discente"."""
    for h2 in _sopa(html).find_all("h2"):
        if re.search(r"portal (do )?discente", normalizar(h2.get_text(" "))):
            return h2
    return None


def eh_portal(html: str | BeautifulSoup, marcas: Iterable[str] = ()) -> bool:
    """A resposta é o próprio portal do discente? Sem dados, muitas consultas do menu voltam
    para ele (em geral com um alerta "Ops! ...").

    Página com breadcrumb (``breadcrumb``) é interna; senão é o portal se tiver o menu do
    portal beta (``#main-menu``), o ``form#form`` do portal (``action`` em
    ``portais/discente``) ou algum link ``jsfcljs`` com o texto de uma das ``marcas`` (itens
    que só existem no menu do portal)."""
    soup = _sopa(html)
    if breadcrumb(soup) is not None:
        return False
    if soup.select_one("#main-menu") is not None:
        return True
    form = soup.find("form", id="form")
    if form is not None and "portais/discente" in (form.get("action") or ""):
        return True
    alvos = {normalizar(m) for m in marcas}
    return bool(alvos) and any(
        "jsfcljs" in (a.get("onclick") or "") and normalizar(a.get_text(" ")) in alvos
        for a in soup.find_all("a")
    )


def erro_interno(html: str | BeautifulSoup) -> str | None:
    """Mensagem para a página de erro interno do SIGAA (``#painel-erro``/``#mensagem-erro``,
    "Comportamento Inesperado!"); ``None`` se a página não for essa."""
    soup = soup_of(html) if isinstance(html, str) else html
    painel = soup.select_one("#painel-erro, #mensagem-erro")
    if painel is None:
        return None
    titulo = painel.find(["h3", "h2", "h1"])
    t = clean(titulo.get_text(" ")) if titulo else "Comportamento Inesperado!"
    return (
        f"O SIGAA apresentou um erro interno ({t}) ao abrir esta página; o problema é do "
        "próprio SIGAA. Tente mais tarde ou avise a DTI/UNIR."
    )


def _mensagens(html: str | BeautifulSoup, incluir_globais: bool) -> list[tuple[str, str]]:
    """``(tipo, texto)`` de cada mensagem; tipo: 'erros', 'sucesso', 'avisos' ou 'info'."""
    soup = soup_of(html) if isinstance(html, str) else html
    vistas: set[str] = set()
    out: list[tuple[str, str]] = []
    for node in soup.select(_SELETOR_MENSAGENS):
        if node.name in {"div", "li", "td"} and node.find("li"):
            continue  # a lista interna já é lida item a item
        t = _RUIDO_RE.sub("", _texto_sem_botoes(node)).strip()
        if t and node.name == "li" and not t.casefold().startswith("ops!"):
            t = _prefixo_ops(node) + t
        if not t or t in vistas or "fechar mensagens" in t.casefold():
            continue
        if not incluir_globais and _eh_global(node, t):
            continue
        vistas.add(t)
        out.append((_tipo_mensagem(node), t))
    if (interno := erro_interno(soup)) and interno not in vistas:
        out.append(("erros", interno))
    return out


def extract_messages(html: str | BeautifulSoup, incluir_globais: bool = False) -> list[str]:
    """Mensagens exibidas pelo SIGAA (erros, informações, avisos e "lista vazia"), na ordem
    da página. Ex.: 'Ainda não foram lançadas notas.', 'Nenhum item foi encontrado'.

    Avisos globais (``div.alert-warning``, "O sistema será reiniciado às 22:00...") aparecem
    em toda página e ficam de fora, a menos que ``incluir_globais=True``.
    """
    return [t for _, t in _mensagens(html, incluir_globais)]


def mensagens_por_tipo(
    html: str | BeautifulSoup, incluir_globais: bool = False
) -> dict[str, list[str]]:
    """Mensagens separadas em ``{"erros": [...], "info": [...], "avisos": [...]}``.

    ``erros``: ``ul.erros``/``div.alert-danger`` ("Ops! ..."); ``avisos``: ``ul.warning``;
    ``info``: ``ul.info``, ``p.empty-listing`` e o resto.
    """
    res: dict[str, list[str]] = {"erros": [], "info": [], "avisos": []}
    for tipo, t in _mensagens(html, incluir_globais):
        res["info" if tipo == "sucesso" else tipo].append(t)
    return res


def resultado_operacao(html: str | BeautifulSoup) -> dict[str, Any]:
    """Resultado de um POST de escrita: ``{"confirmado": True|False|None, "mensagens"}``.

    ``True`` se alguma mensagem disser "sucesso" ("Operação realizada com sucesso!") ou vier
    de um bloco de sucesso (``ul.sucesso``, ``div.alert-success``); ``False`` se houver erros
    (``ul.erros``, "Ops! ...", ``td.erro``); ``None`` se o SIGAA não disser nada ou se
    devolver a página de erro interno ("Comportamento Inesperado!": a operação pode ter sido
    gravada antes do erro, então não dá para dizer que foi recusada).
    """
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = _mensagens(soup, False)
    todas = [t for _, t in msgs]
    erros = [t for tipo, t in msgs if tipo == "erros"]
    if any(tipo == "sucesso" or "sucesso" in t.casefold() for tipo, t in msgs):
        return {"confirmado": True, "mensagens": todas}
    if erros and erro_interno(soup) is None:
        return {"confirmado": False, "mensagens": erros}
    return {"confirmado": None, "mensagens": todas}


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


# --------------------------------------------------------------------------- tabelas e privacidade

#: Rótulos (normalizados: sem acento, minúsculos) de colunas/campos com dados pessoais do
#: estudante ou de terceiros, que nunca são devolvidos. "Nome" só sozinho ou "Nome do
#: discente/aluno/usuário/interessado" (não "Nome do Projeto"). Features com outra política
#: passam o próprio padrão em ``excluir=``.
COLUNAS_PESSOAIS = re.compile(
    r"^(?:(?:discente|aluno|estudante|interessado|manifestante|requerente|matricula|cpf|rg|"
    r"identidade|e-?mail|telefone|celular|fone|endereco|cep|data de nascimento|criad[oa] por|"
    r"criador|autor|siape)\b|nome(?: completo| do (?:discente|aluno|usuario|interessado))?\s*$)"
)
#: Textos de célula que significam "sem valor".
VAZIOS = frozenset({"", "-", "--", "---"})


def valor_ou_none(texto: str | None) -> str | None:
    """Texto limpo (``clean``); vazio, "-", "--" ou "---" viram ``None`` (retornos com
    campos vazios como ``None``, nunca "--")."""
    t = clean(texto)
    return None if t in VAZIOS else t


_MATRICULA_RE = re.compile(r"\s*\bMatr[íi]cula\s*:?\s*\d{6,}\.?", re.IGNORECASE)
_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@([\w-]+\.)+[\w-]+\b")
_TELEFONE_RE = re.compile(r"(?<!\d)(?:\(?\d{2}\)?\s?)?9?\d{4}[-\s]\d{4}(?!\d)")


def anonimizar(texto: str) -> str:
    """Remove de um texto livre a "Matrícula: 2023..." (que o SIGAA põe em algumas mensagens
    "Ops!"), CPF, telefones e e-mails não institucionais (``...unir.br`` ficam)."""
    texto = _MATRICULA_RE.sub("", texto)
    texto = _CPF_RE.sub("[CPF omitido]", texto)
    texto = _EMAIL_RE.sub(
        lambda m: m.group(0) if m.group(0).casefold().endswith("unir.br") else "[e-mail omitido]",
        texto,
    )
    return _TELEFONE_RE.sub("[telefone omitido]", texto).strip()


@dataclass
class LinhaTabela:
    """Linha de dados de uma tabela: ``campos`` (rótulo da coluna -> texto; só colunas com
    rótulo e valor, sem as pessoais), o ``tr`` e as ``celulas`` originais (para achar
    ícones/links) e o ``grupo`` (linha de agrupamento anterior, com ``grupos=True``)."""

    campos: dict[str, str]
    tr: Tag
    celulas: list[Tag]
    grupo: str | None = None


def _celulas(tr: Tag) -> list[Tag]:
    return tr.find_all(["td", "th"], recursive=False)


def _rotulos(tr: Tag) -> list[str]:
    cab: list[str] = []
    for c in _celulas(tr):
        cab += [clean(c.get_text(" ")).rstrip("*").strip()] * int(c.get("colspan") or 1)
    return cab


def linhas_proprias(tabela: Tag) -> list[Tag]:
    """``<tr>`` da própria tabela: sem os de tabelas aninhadas, do ``thead`` e do ``tfoot``."""
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("table") is tabela and tr.find_parent(["thead", "tfoot"]) is None
    ]


def cabecalho_tabela(tabela: Tag) -> list[str]:
    """Rótulos das colunas (texto original, sem "*" de obrigatório), expandindo ``colspan``:
    última linha do ``thead`` ou, sem ele, a 1ª linha da tabela com ``th``."""
    linhas = [tr for tr in tabela.select("thead tr") if tr.find_parent("table") is tabela]
    tr = (
        linhas[-1]
        if linhas
        else next((t for t in linhas_proprias(tabela) if t.find("th", recursive=False)), None)
    )
    return _rotulos(tr) if tr is not None else []


def indice_coluna(cabecalho: list[str], *prefixos: str, padrao: int | None = None) -> int | None:
    """Índice da 1ª coluna cujo rótulo começa com um dos ``prefixos`` (sem acento/maiúsculas),
    tentados em ordem de prioridade; ``padrao`` se nenhum casar. Ex.:
    ``indice_coluna(cab, "situação", "status")``."""
    cab = [normalizar(c) for c in cabecalho]
    for p in prefixos:
        alvo = normalizar(p)
        for i, c in enumerate(cab):
            if c.startswith(alvo):
                return i
    return padrao


def _eh_grupo(tr: Tag, celula: Tag) -> bool:
    """Linha de agrupamento (``td.subFormulario`` ou texto em negrito), não mensagem."""
    if "vazio" in (tr.get("class") or []):
        return False
    return (
        "subFormulario" in (celula.get("class") or [])
        or "bold" in (celula.get("style") or "")
        or celula.find(["b", "strong"]) is not None
    )


def ler_tabela(
    tabela: Tag,
    *,
    excluir: re.Pattern[str] | None = COLUNAS_PESSOAIS,
    grupos: bool = False,
    anonimizar_textos: bool = False,
) -> tuple[list[LinhaTabela], list[str]]:
    """Linhas de dados de uma tabela de listagem (``table.listagem``...) com o cabeçalho lido
    dinamicamente (``cabecalho_tabela``) e as mensagens de "lista vazia".

    * linha só de ``th`` com 2+ colunas no meio da tabela = novo cabeçalho (tabelas em seções);
    * linha de uma célula (``colspan``, ``tr.vazio`` ou tabela de várias colunas) = mensagem
      ("Nenhum item foi encontrado") ou, com ``grupos=True``, agrupamento (``td.subFormulario``
      ou negrito: vale para as linhas seguintes);
    * colunas sem rótulo (ícones), valores vazios (``VAZIOS``: "", "-", "--") e rótulos que
      casam com ``excluir`` (aplicado ao rótulo normalizado; padrão ``COLUNAS_PESSOAIS``)
      ficam de fora; linha sem nenhum campo não entra;
    * ``anonimizar_textos=True`` passa valores e mensagens por ``anonimizar``.
    """
    cab = cabecalho_tabela(tabela)
    linhas: list[LinhaTabela] = []
    msgs: list[str] = []
    grupo: str | None = None
    for tr in linhas_proprias(tabela):
        cels = _celulas(tr)
        if not cels:
            continue
        so_th = tr.find("td", recursive=False) is None
        if so_th and len(cels) > 1:  # cabeçalho (de novo, em tabelas divididas em seções)
            cab = _rotulos(tr)
            continue
        if len(cels) == 1:
            c = cels[0]
            t = clean(c.get_text(" "))
            if grupos and not so_th and _eh_grupo(tr, c):
                grupo = t or grupo
                continue
            colspan = int(c.get("colspan") or 1) > 1
            if so_th or colspan or "vazio" in (tr.get("class") or []) or len(cab) != 1:
                t = anonimizar(t) if anonimizar_textos else t
                if (colspan or not so_th) and t not in VAZIOS and t not in msgs and t not in cab:
                    msgs.append(t)
                continue
        campos: dict[str, str] = {}
        for rotulo, c in zip(cab, cels, strict=False):
            v = clean(c.get_text(" "))
            if not rotulo or v in VAZIOS or (excluir and excluir.match(normalizar(rotulo))):
                continue
            campos.setdefault(rotulo, anonimizar(v) if anonimizar_textos else v)
        if campos:
            linhas.append(LinhaTabela(campos=campos, tr=tr, celulas=cels, grupo=grupo))
    return linhas, msgs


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
        periodo = periodo_da_linha(tr)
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


def periodo_da_linha(tr: Tag) -> str | None:
    """Período ("2026.2") da linha de título mais próxima acima de ``tr`` em "Minhas turmas"."""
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


# --------------------------------------------------------------------------- datas e períodos

#: Horário de Rondônia (Porto Velho, UTC-4, sem horário de verão), usado pelo SIGAA da UNIR.
#: Fixo para não depender de ``tzdata``.
FUSO_SIGAA = timezone(timedelta(hours=-4))

_DATA_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
# "05/08/2026", "05/08/2026 14:30", "05/08/2026 às 23h59", "05/08/2026 às 0h 0"
_DATA_HORA_RE = re.compile(
    r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"
    r"(?:\s*(?:às|as|a|-|,)?\s*(\d{1,2})\s*(?:h|:)\s*(\d{1,2}(?![\d/]))?)?",
    re.IGNORECASE,
)
_PERIODO_LETIVO_RE = re.compile(r"(\d{4})\s*[./-]\s*(\d)\b")


def _datetime(d: str, m: str, a: str, h: str | None, mi: str | None) -> datetime | None:
    try:
        return datetime(int(a), int(m), int(d), int(h or 0), int(mi or 0), tzinfo=FUSO_SIGAA)
    except ValueError:
        return None


def datas_hora(texto: str | None) -> list[datetime]:
    """Todas as datas (com hora, se houver) do texto, no fuso do SIGAA (``FUSO_SIGAA``).

    Aceita "dd/mm/aaaa", "dd/mm/aaaa hh:mm", "dd/mm/aaaa às HHhMM" e "dd/mm/aaaa às 0h 0"
    (formatos de tarefas, notícias e tópicos de aula). Sem hora = 00:00.
    """
    out = []
    for m in _DATA_HORA_RE.finditer(texto or ""):
        if (dt := _datetime(*m.groups())) is not None:
            out.append(dt)
    return out


def data_hora(texto: str | None) -> datetime | None:
    """Primeira data/hora do texto (veja ``datas_hora``)."""
    datas = datas_hora(texto)
    return datas[0] if datas else None


def intervalo_data_hora(texto: str | None) -> tuple[datetime | None, datetime | None]:
    """Início e fim de textos como "de 01/12/2026 às 0h0 a 10/12/2026 às 23h59" ou
    "Inicia em 01/12/2026 às 0h 0 e finaliza em 10/12/2026 às 23h 59"."""
    datas = datas_hora(texto)
    return (datas[0] if datas else None), (datas[1] if len(datas) > 1 else None)


def formatar_data_hora(dt: datetime | None) -> str | None:
    """datetime -> "dd/mm/aaaa hh:mm" (formato usado nos retornos das ferramentas)."""
    return dt.strftime("%d/%m/%Y %H:%M") if dt else None


def data_ordenavel(texto: str | None) -> datetime:
    """Chave de ordenação para "dd/mm/aaaa[ hh:mm]"; datas ausentes/inválidas viram
    ``datetime.min`` (ficam no fim de uma ordenação decrescente)."""
    return data_hora(texto) or datetime.min.replace(tzinfo=FUSO_SIGAA)


def data_iso(texto: str | None) -> str | None:
    """'05/08/2026' -> '2026-08-05'. ``None`` se não houver data válida."""
    m = _DATA_RE.search(texto or "")
    if not m:
        return None
    dia, mes, ano = (int(g) for g in m.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


_DATA_HORA_SIMPLES_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?")


def data_hora_iso(texto: str | None) -> str | None:
    """'21/11/2023 23:59' -> '2023-11-21T23:59'; '21/11/2023' -> '2023-11-21' (sem fuso; o
    horário é o de Rondônia). ``None`` se não houver data válida."""
    m = _DATA_HORA_SIMPLES_RE.search(texto or "")
    if not m:
        return None
    d, mes, a, h, mi = m.groups()
    try:
        dt = datetime(int(a), int(mes), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M") if h else dt.strftime("%Y-%m-%d")


def intervalo_iso(texto: str | None) -> tuple[str | None, str | None]:
    """'De 05/08/2026 até 16/12/2026' -> ('2026-08-05', '2026-12-16').

    Uma única data vira início = fim (evento de um dia); "a partir de" deixa o fim em aberto.
    """
    datas = [d for d in (data_iso(m.group(0)) for m in _DATA_RE.finditer(texto or "")) if d]
    if not datas:
        return None, None
    if len(datas) == 1:
        aberto = "a partir" in (texto or "").casefold()
        return datas[0], None if aberto else datas[0]
    return datas[0], datas[-1]


def hoje_sigaa() -> date:
    """Data de hoje no fuso do SIGAA (Porto Velho)."""
    return datetime.now(FUSO_SIGAA).date()


def normalizar_periodo(texto: str | None) -> str | None:
    """'2026/2', '2026-2', 'Calendário 2026.2' -> '2026.2'."""
    m = _PERIODO_LETIVO_RE.search(texto or "")
    return f"{m.group(1)}.{m.group(2)}" if m else None


def semestre_atual(html: str | BeautifulSoup) -> str | None:
    """'Semestre atual: 2026.2' do cabeçalho do SIGAA (``.painel-usuario-identificacao``)."""
    soup = soup_of(html) if isinstance(html, str) else html
    node = soup.select_one(".painel-usuario-identificacao .matricula") or soup.find(
        string=re.compile(r"Semestre atual", re.IGNORECASE)
    )
    if node is None:
        return None
    texto = node.get_text(" ") if isinstance(node, Tag) else str(node.parent.get_text(" "))
    return normalizar_periodo(texto)


_TITULO_DATA_RE = re.compile(
    r"^(?P<titulo>.*?)\s*\((?P<ini>\d{2}/\d{2}/\d{4})(?:\s*-\s*(?P<fim>\d{2}/\d{2}/\d{4}))?\)\s*$"
)


def separar_titulo_data(titulo: str) -> tuple[str, str | None]:
    """Título de tópico de aula: 'Assunto (07/08/2026 - 07/08/2026)' -> ('Assunto',
    '07/08/2026'); datas diferentes viram 'ini - fim'; sem data -> (título, None)."""
    titulo = clean(titulo)
    m = _TITULO_DATA_RE.match(titulo)
    if not m:
        return titulo, None
    ini, fim = m.group("ini"), m.group("fim")
    data = ini if not fim or fim == ini else f"{ini} - {fim}"
    return m.group("titulo").strip(), data


# --------------------------------------------------------------------------- cabeçalho da turma

_CODIGO_TURMA_RE = re.compile(r"\b([A-Z]{2,6}\d{3,6})\b")
# " - T01 (2024.1 - 5T1234)" no cabeçalho da turma virtual
_CABECALHO_PERIODO_RE = re.compile(r"\((?P<periodo>\d{4}\.\d)\b")


def cabecalho_turma_virtual(html: str | BeautifulSoup) -> dict[str, str | None]:
    """Código, nome e período do cabeçalho da turma virtual aberta.

    ``#linkCodigoTurma`` ("DIN00059 - "), ``#linkNomeTurma`` e ``#linkPeriodoTurma``
    (" - T01 (2026.2 - 6T1234)"). Campos ausentes viram ``None``.
    """
    soup = soup_of(html) if isinstance(html, str) else html

    def texto(sel: str) -> str:
        n = soup.select_one(sel)
        return clean(n.get_text(" ")) if n else ""

    bruto = texto("#linkCodigoTurma")
    m_cod = _CODIGO_TURMA_RE.search(bruto)
    codigo = m_cod.group(1) if m_cod else bruto.rstrip(" -").strip()
    m = _CABECALHO_PERIODO_RE.search(texto("#linkPeriodoTurma"))
    return {
        "codigo": codigo or None,
        "nome": texto("#linkNomeTurma") or None,
        "periodo": m.group("periodo") if m else None,
    }


# --------------------------------------------------------------------------- turmas anteriores

# "DIN00000 - Nome da Disciplina"
_DISCIPLINA_RE = re.compile(r"^(?P<codigo>\S+)\s+-\s+(?P<nome>.+)$")


def _turma_rotulo(v: str | None) -> str | None:
    v = _vazio(clean(v))
    if v and v.isdigit():
        return f"T{v}"
    return v


def linhas_turmas_anteriores(
    html: str | BeautifulSoup,
) -> list[tuple[TurmaAnterior, Tag | None]]:
    """Turmas de "Ver turmas anteriores" (``table.listagem``) com o ``<a>`` (jsfcljs) de
    acesso de cada uma.

    Linhas de período: ``tr.destaque > td.periodo`` ("2026.2"); as linhas seguintes
    (``tr.linhaPar|linhaImpar``) pertencem a esse período. O cabeçalho é lido dinamicamente.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    tabela = soup.select_one("table.listagem")
    if tabela is None:
        return []
    cabecalho = [clean(th.get_text(" ")).casefold() for th in tabela.select("thead th")]

    def coluna(nome: str, padrao: int) -> int:
        for i, c in enumerate(cabecalho):
            if c.startswith(nome):
                return i
        return padrao

    i_disc = coluna("disciplina", 0)
    i_turma = coluna("turma", 1)
    i_ch = coluna("ch", 2)
    i_hor = coluna("horário", 3)

    linhas: list[tuple[TurmaAnterior, Tag | None]] = []
    periodo: str | None = None
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead") or tr.find_parent("tfoot"):
            continue
        td_periodo = tr.find("td", class_="periodo")
        if td_periodo is not None:
            texto = clean(td_periodo.get_text(" "))
            periodo = texto if _PERIODO_RE.match(texto) else None
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) <= i_disc:
            continue
        m = _DISCIPLINA_RE.match(clean(tds[i_disc].get_text(" ")))
        if m is None:
            continue
        if periodo is None:
            raise SigaaError("Turma anterior sem período na lista (o layout do SIGAA mudou?).")
        celula = [clean(td.get_text(" ")) for td in tds]

        def valor(i: int, celula: list[str] = celula) -> str | None:
            return celula[i] if i < len(celula) else None

        link = tr.find("a", onclick=re.compile(r"jsfcljs"))
        linhas.append(
            (
                TurmaAnterior(
                    periodo=periodo,
                    codigo=m.group("codigo"),
                    nome=m.group("nome"),
                    turma=_turma_rotulo(valor(i_turma)),
                    carga_horaria=_vazio(valor(i_ch)),
                    horario=_vazio(valor(i_hor)),
                ),
                link,
            )
        )
    return linhas


def parse_turmas_anteriores(html: str) -> list[TurmaAnterior]:
    """Todas as turmas (atuais e anteriores) da página 'Ver turmas anteriores'.

    Sem a tabela, só aceita como "sem dados" se o SIGAA disser que não há turmas; caso
    contrário é mudança de layout e lança ``SigaaError``.
    """
    soup = soup_of(html)
    if soup.select_one("table.listagem") is None:
        if "nenhuma turma" in clean(soup.get_text(" ")).casefold():
            return []
        msgs = " ".join(extract_messages(soup))
        raise SigaaError(
            "Lista de turmas anteriores não encontrada (o layout do SIGAA mudou?)."
            + (f" Mensagens do SIGAA: {msgs}" if msgs else "")
        )
    return [t for t, _ in linhas_turmas_anteriores(soup)]


def escolher_turma_anterior(
    linhas: list[tuple[TurmaAnterior, Tag | None]], turma: str, periodo: str | None = None
) -> tuple[TurmaAnterior, Tag | None]:
    """Escolhe uma turma da lista pelo código (ou nome) e, se preciso, pelo período.

    Código igual vence nome; nome exato vence trecho do nome. Se sobrar mais de uma turma
    (ex.: disciplina cursada em dois períodos), exige ``periodo``.
    """
    alvo = clean(turma).casefold()
    if not alvo:
        raise SigaaError("Informe o código ou o nome da turma.")
    per = normalizar_periodo(periodo) or clean(periodo) if periodo else None
    candidatas = [(t, a) for t, a in linhas if per is None or t.periodo == per]

    def com(pred: Callable[[TurmaAnterior], bool]) -> list[tuple[TurmaAnterior, Tag | None]]:
        return [(t, a) for t, a in candidatas if pred(t)]

    achadas = (
        com(lambda t: t.codigo.casefold() == alvo)
        or com(lambda t: t.nome.casefold() == alvo)
        or com(lambda t: alvo in t.nome.casefold())
    )
    if not achadas:
        onde = f" no período {per}" if per else ""
        raise TurmaNaoEncontrada(
            f"Turma '{turma}' não encontrada{onde} nas turmas anteriores. "
            "Use listar_turmas_anteriores para ver códigos e períodos."
        )
    if len(achadas) > 1:
        opcoes = "; ".join(f"{t.periodo} {t.codigo} {t.nome} {t.turma or ''}" for t, _ in achadas)
        periodos = {t.periodo for t, _ in achadas}
        dica = "informe o período" if len(periodos) > 1 else "use o código exato"
        raise SigaaError(f"Turma '{turma}' é ambígua ({dica}). Opções: {opcoes}")
    return achadas[0]
