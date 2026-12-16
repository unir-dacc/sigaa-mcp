"""Avaliação Institucional (portal do discente > Ensino > Avaliação Institucional).

- ``formulario_avaliacao_institucional``: avaliações disponíveis para preenchimento
  ("Preencher a Avaliação Institucional", ``/sigaa/avaliacao/calendario/lista.jsf``) e a
  estrutura do formulário (dimensões, grupos, perguntas, escalas/opções, perguntas por
  turma/docente, campos de comentário, respostas já salvas e progresso).
- ``rever_avaliacao_anterior``: avaliações já respondidas ("Rever a Avaliação Anterior",
  ``lista_anterior.jsf``) e, opcionalmente, as respostas dadas (``view_discente.jsf``).
- ``resultado_avaliacao_institucional`` e ``observacoes_turmas``: consultas simples.
- ``preencher_avaliacao_institucional``: ESCRITA (prévia + ``confirmar``); "Salvar"
  (parcial, editável até o fim do prazo) ou "Finalizar" (definitivo).

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR **fora do período de preenchimento**: a lista
de avaliações disponíveis estava vazia. A estrutura das perguntas vem da tela "Rever" (real,
somente leitura); o formulário editável (botões "Salvar"/"Finalizar" em ``table.botoes``,
tela intermediária "Preencher Avaliação", mensagens de sucesso/"já realizada") segue o SIGAA
de outras instituições (implementações públicas) e o manual do SIGAA. Veja
``docs/features/avaliacao_institucional.md``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError, codificar
from sigaa_mcp.parsers import clean, data_iso, extract_messages, hoje_sigaa, soup_of

MENU_PREENCHER = "Preencher a Avaliação Institucional"
ATALHO_PREENCHER = "Realizar Avaliação institucional"
MENU_REVER = "Rever a Avaliação Anterior"
MENU_RESULTADO = "Consultar o Resultado da Avaliação"
MENU_OBSERVACOES = "Observações sobre as minhas Turmas"
CACHE = "avaliacao_institucional:"

_CAMPO_P = re.compile(r"^p_(\d+)(?:_(\d+))?$")
_CAMPO_C = re.compile(r"^c_(\d+)$")
_CAMPO_OBS = re.compile(r"^obs_")
_CAMPO_DEST = re.compile(r"^opcao_tmd_")
_NUMERO = re.compile(r"^(\d+(?:\.\d+)+)\.?\s+(.*)$", re.DOTALL)
_PAINEL_TURMA = re.compile(r"PainelTurma\.show\((\d+)\)")
_PREFIXO_DOCENTE = re.compile(r"^\s*\d+\s*-\s*")
_LIMITE_JS = re.compile(r"length\s*>\s*(\d+)")
_BOTAO_SALVAR = re.compile(r"^\s*salvar\b", re.IGNORECASE)
_BOTAO_FINALIZAR = re.compile(r"^\s*(finalizar|concluir|enviar)\b", re.IGNORECASE)
_SEM_DADOS = (
    "Nenhuma Avaliação Institucional disponível para preenchimento agora (fora do período "
    "de resposta ou já finalizada)."
)


# --------------------------------------------------------------------------- modelos


@dataclass
class Avaliacao:
    """Linha das listas "Lista de Avaliações Institucionais" (disponíveis ou anteriores)."""

    ano_periodo: str | None
    formulario: str | None
    perfil: str | None = None
    ensino_a_distancia: bool | None = None
    periodo_resposta: str | None = None
    inicio: str | None = None  # ISO (aaaa-mm-dd)
    fim: str | None = None
    no_prazo: bool | None = None  # hoje está dentro do período de resposta?
    acao: str | None = None  # rótulo do ícone da linha ("Preencher...", "Rever...")


@dataclass
class Opcao:
    valor: str
    rotulo: str
    letra: str | None = None  # "a", "b"... nas perguntas de múltipla escolha
    aceita_texto: bool = False  # a opção tem campo de texto ("Outros?", "Sim, qual?")


@dataclass
class RespostaTurma:
    """Uma coluna de pergunta por turma/docente (um ``select`` por turma)."""

    turma: str | None
    docente: str | None
    resposta: str | None
    campo: str


@dataclass
class Pergunta:
    id: str
    numero: str | None
    texto: str
    tipo: str  # "nota_por_turma", "escala", "escolha", "texto"
    dimensao: str | None = None
    grupo: str | None = None
    opcoes: list[Opcao] = field(default_factory=list)
    multipla: bool = False  # checkboxes editáveis: o SIGAA aceitaria mais de uma opção
    resposta: str | None = None  # rótulo da opção marcada (perguntas que não são por turma)
    complemento: str | None = None  # texto do campo da opção "Outros?"/"Sim, qual?"
    limite_complemento: int | None = None
    turmas: list[RespostaTurma] = field(default_factory=list)
    campo: str | None = None  # nome do campo no formulário (perguntas que não são por turma)
    campo_complemento: str | None = None


@dataclass
class Comentario:
    campo: str
    rotulo: str
    turma: str | None = None
    texto: str | None = None
    limite: int | None = None
    destinatarios: list[str] = field(default_factory=list)  # turmas com mais de um docente
    destinatario: str | None = None
    campo_destinatario: str | None = None
    opcoes_destinatario: list[Opcao] = field(default_factory=list)


@dataclass
class Botao:
    rotulo: str
    params: dict[str, str]


@dataclass
class Formulario:
    titulo: str | None
    descricao: str | None
    somente_leitura: bool
    form_id: str
    action: str
    dimensoes: list[str] = field(default_factory=list)
    perguntas: list[Pergunta] = field(default_factory=list)
    comentarios: list[Comentario] = field(default_factory=list)
    botoes: list[Botao] = field(default_factory=list)


# --------------------------------------------------------------------------- utilitários


def _norm(s: Any) -> str:
    """Sem acento, sem caixa e com espaços colapsados (para casar textos do usuário)."""
    t = unicodedata.normalize("NFKD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()


def _texto_sem(node: Tag, *ignorar: str) -> str:
    """Texto do nó sem o conteúdo das tags ``ignorar`` (ex.: textarea, select)."""
    partes = []
    for s in node.find_all(string=True):
        if any(p.name in ignorar for p in s.parents if isinstance(p, Tag)):
            continue
        partes.append(str(s))
    return clean(" ".join(partes))


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """``extract_messages`` + alertas do portal beta com lista interna e ``ul.sucesso``.

    No portal beta real o "Ops!" vem como ``div.alert-danger > div.conteudo > p > b "Ops!"``
    + ``ul > li`` (sem classe); o núcleo ignora o ``div`` (tem ``li``) e não casa o ``li``
    (o ``ul`` não tem classe), então a mensagem se perdia.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    out = list(extract_messages(soup))
    sel = (
        "#painel-mensagens div.alert-danger li, #painel-mensagens div.alert-success li, "
        "#painel-mensagens div.alert-info li, ul.sucesso li"
    )
    for li in soup.select(sel):
        t = clean(li.get_text(" "))
        if t and t not in out:
            out.append(t)
    for td in soup.select("td.erro"):
        t = clean(td.get_text(" "))
        if re.search(r"acesso negado", t, re.IGNORECASE) and t not in out:
            out.append(t)
    return out


def _erros(soup: BeautifulSoup) -> list[str]:
    out = []
    for li in soup.select(
        "ul.erros li, #painel-erros ul.erros li, #painel-mensagens div.alert-danger li"
    ):
        t = clean(li.get_text(" "))
        if t and t not in out:
            out.append(t)
    return out


def resultado_envio(html: str) -> dict[str, Any]:
    """Resposta do Salvar/Finalizar: ``confirmado`` True ("...com sucesso"), False (erros)
    ou None (o SIGAA não disse nada)."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    erros = _erros(soup)
    if erros:
        return {"confirmado": False, "mensagens": erros}
    if any("sucesso" in m.casefold() for m in msgs):
        return {"confirmado": True, "mensagens": msgs}
    return {"confirmado": None, "mensagens": msgs}


def _iso_periodo(texto: str | None) -> tuple[str | None, str | None]:
    datas = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", texto or "")
    ini = data_iso(datas[0]) if datas else None
    fim = data_iso(datas[-1]) if len(datas) > 1 else None
    return ini, fim


def _no_prazo(ini: str | None, fim: str | None) -> bool | None:
    if not ini or not fim:
        return None
    hoje = hoje_sigaa().isoformat()
    return ini <= hoje <= fim


# --------------------------------------------------------------------------- listas


def eh_lista(html: str | BeautifulSoup) -> bool:
    soup = soup_of(html) if isinstance(html, str) else html
    return _tabela_lista(soup) is not None


def _tabela_lista(soup: BeautifulSoup) -> Tag | None:
    for tab in soup.select("table.formulario, table.listagem"):
        cap = tab.find("caption")
        if cap and "avaliações institucionais" in clean(cap.get_text()).casefold():
            return tab
    return None


def parse_lista(html: str | BeautifulSoup) -> list[tuple[Avaliacao, Tag | None]]:
    """Linhas da "Lista de Avaliações Institucionais" com o link de ação (``jsfcljs``).

    Colunas lidas pelo cabeçalho: Ano-Período, Formulário, Perfil Entrevistado (só na lista
    de preenchimento), Ensino à Distância, Período de Resposta e o ícone de ação. Lista sem
    linhas = nenhuma avaliação (estado válido). Sem a tabela => ``SigaaError``.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    tab = _tabela_lista(soup)
    if tab is None:
        raise SigaaError(
            "Lista de Avaliações Institucionais não encontrada (o layout do SIGAA mudou?)."
        )
    cab_tr = tab.select_one("thead tr") or tab.find("tr")
    cab = [_norm(c.get_text(" ")) for c in cab_tr.find_all(["td", "th"], recursive=False)]

    def col(*prefixos: str) -> int | None:
        for i, c in enumerate(cab):
            if any(c.startswith(p) for p in prefixos):
                return i
        return None

    i_ano, i_form = col("ano"), col("formulario")
    i_perfil, i_ead, i_per = col("perfil"), col("ensino"), col("periodo")
    corpo = tab.find("tbody") or tab
    out: list[tuple[Avaliacao, Tag | None]] = []
    for tr in corpo.find_all("tr", recursive=False):
        if tr is cab_tr:
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2:
            continue
        txt = [clean(td.get_text(" ")) for td in tds]

        def v(i: int | None, txt: list[str] = txt) -> str | None:
            return (txt[i] or None) if i is not None and i < len(txt) else None

        link = next((a for a in tr.find_all("a") if "jsfcljs" in (a.get("onclick") or "")), None)
        ead = v(i_ead)
        ini, fim = _iso_periodo(v(i_per))
        out.append(
            (
                Avaliacao(
                    ano_periodo=v(i_ano),
                    formulario=v(i_form),
                    perfil=v(i_perfil),
                    ensino_a_distancia=None if ead is None else _norm(ead).startswith("s"),
                    periodo_resposta=v(i_per),
                    inicio=ini,
                    fim=fim,
                    no_prazo=_no_prazo(ini, fim),
                    acao=(jsf.titulo_link(link) or clean(link.get_text(" ")) or None)
                    if link is not None
                    else None,
                ),
                link,
            )
        )
    return out


def escolher_avaliacao(
    itens: list[tuple[Avaliacao, Tag | None]], alvo: str | None
) -> tuple[Avaliacao, Tag | None]:
    """Avaliação pelo número na lista (1, 2...), ano-período e/ou trecho do formulário
    (ex.: "2026.1", "professor", "2025.2 institucional"). Sem ``alvo``: a única da lista."""
    if not itens:
        raise SigaaError(_SEM_DADOS)
    if not alvo or not str(alvo).strip():
        if len(itens) == 1:
            return itens[0]
        raise SigaaError(
            "Há mais de uma avaliação; escolha uma pelo número ou ano-período/formulário: "
            + _descrever(itens)
        )
    a = _norm(alvo)
    if a.isdigit() and len(a) <= 2 and 1 <= int(a) <= len(itens):
        return itens[int(a) - 1]  # número na lista
    tokens = a.split()
    cand = [
        i
        for i in itens
        if all(t in _norm(f"{i[0].ano_periodo} {i[0].formulario} {i[0].perfil}") for t in tokens)
    ]
    if len(cand) == 1:
        return cand[0]
    if not cand:
        raise SigaaError(f"Avaliação '{alvo}' não encontrada. Avaliações: {_descrever(itens)}")
    raise SigaaError(f"Avaliação '{alvo}' é ambígua; especifique: {_descrever(cand)}")


def _descrever(itens: list[tuple[Avaliacao, Tag | None]]) -> str:
    return "; ".join(f"{n}. {a.ano_periodo} - {a.formulario}" for n, (a, _) in enumerate(itens, 1))


# --------------------------------------------------------------------------- formulário


def _form_avaliacao(soup: BeautifulSoup) -> Tag | None:
    for form in soup.find_all("form"):
        if form.find(attrs={"name": _CAMPO_P}):
            return form
    return None


def _opcoes_select(sel: Tag) -> list[Opcao]:
    out = []
    for o in sel.find_all("option"):
        valor = o.get("value", clean(o.get_text()))
        if valor == "":
            continue
        out.append(Opcao(valor=valor, rotulo=clean(o.get_text(" ")) or valor))
    return out


def _selecionada(sel: Tag) -> str | None:
    o = sel.find("option", selected=True)
    if o is None:
        return None
    v = o.get("value", clean(o.get_text()))
    return v or None


def _rotulo(opcoes: list[Opcao], valor: str | None) -> str | None:
    if valor is None:
        return None
    return next((o.rotulo for o in opcoes if o.valor == valor), valor)


def _numero_texto(texto: str) -> tuple[str | None, str]:
    m = _NUMERO.match(texto)
    return (m.group(1), clean(m.group(2))) if m else (None, texto)


def _contexto(no: Tag) -> tuple[str | None, str | None]:
    """(dimensão, grupo) de um campo: ``h3`` do ``div.aba`` e a faixa de grupo anterior
    (``tr`` com fundo amarelo: "1.1 Caracterização do respondente.")."""
    aba = no.find_parent("div", class_="aba")
    h3 = aba.find("h3") if aba else None
    dim = clean(h3.get_text(" ")) if h3 else None
    grupo = None
    tr = no.find_previous("tr", style=re.compile(r"background-color:\s*#FFFFE4", re.IGNORECASE))
    if tr is not None and (aba is None or aba in tr.parents):
        tds = tr.find_all("td", recursive=False)
        grupo = clean(" ".join(td.get_text(" ") for td in tds))[:300] or None
    return dim, grupo


def _colunas_turma(tr: Tag) -> dict[int, tuple[str | None, str | None]]:
    """Cabeçalho de turmas (``a[onclick^=PainelTurma.show]``): índice da célula ->
    (turma, docente). Turmas com mais de um docente: link da turma na 1ª célula e um
    ``acronym[title]`` por docente nas seguintes."""
    tds = tr.find_all("td", recursive=False)
    links = [td.find("a", onclick=_PAINEL_TURMA) for td in tds]
    acronyms = [td.find("acronym", title=True) for td in tds]
    cols: dict[int, tuple[str | None, str | None]] = {}
    if links and links[0] is not None and any(acronyms[1:]):
        turma = clean(links[0].get_text(" ")) or None
        for i, ac in enumerate(acronyms):
            if i and ac is not None:
                doc = _PREFIXO_DOCENTE.sub("", ac.get("title", "")).strip() or clean(ac.get_text())
                cols[i] = (turma, doc or None)
        return cols
    for i, a in enumerate(links):
        if a is not None:
            doc = _PREFIXO_DOCENTE.sub("", a.get("title", "")).strip()
            cols[i] = (clean(a.get_text(" ")) or None, doc or None)
    return cols


def _limite(campo: Tag) -> int | None:
    if campo.get("maxlength", "").isdigit():
        return int(campo["maxlength"])
    m = _LIMITE_JS.search(campo.get("onkeyup") or campo.get("onkeydown") or "")
    return int(m.group(1)) if m else None


def parse_formulario(html: str | BeautifulSoup) -> Formulario | None:
    """Formulário da avaliação (preenchimento ou "Rever"); ``None`` se a página não tem.

    Estrutura real (UNIR, tela "Rever"): ``div.aba`` por dimensão (``h3``); faixa de grupo
    ``tr[style*=#FFFFE4]``; perguntas por turma = ``table.turma`` (cabeçalho com
    ``PainelTurma.show``) + ``tr.pergunta`` com um ``select name=p_<pergunta>_<turma>`` por
    coluna (escala 10..0 e N/A); múltipla escolha = tabela cujo 1º ``tr`` é o enunciado e
    cada ``tr.pergunta`` tem ``input name=p_<pergunta>`` (checkbox na tela "Rever"; radio ou
    checkbox no preenchimento), a letra e o rótulo, às vezes com ``input c_<pergunta>``
    (texto livre). Comentários: ``textarea obs_<id>`` por turma e um ``textarea`` geral.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    form = _form_avaliacao(soup)
    if form is None:
        return None
    h2 = form.find("h2") or soup.find("h2")
    titulo = clean(h2.get_text(" ")).split(">")[-1].strip() if h2 else None
    desc = form.select_one(".descricaoOperacao")
    perguntas: dict[str, Pergunta] = {}
    colunas: dict[int, tuple[str | None, str | None]] = {}
    editavel = False

    def pergunta(pid: str, texto: str, tipo: str, no: Tag) -> Pergunta:
        if pid not in perguntas:
            numero, enunciado = _numero_texto(texto)
            dim, grupo = _contexto(no)
            perguntas[pid] = Pergunta(
                id=pid, numero=numero, texto=enunciado, tipo=tipo, dimensao=dim, grupo=grupo
            )
        return perguntas[pid]

    for tr in form.find_all("tr"):
        if tr.find("tr") is not None:
            continue
        if tr.find("a", onclick=_PAINEL_TURMA) is not None and not tr.find("select"):
            colunas = _colunas_turma(tr)
            continue
        tds = tr.find_all("td", recursive=False)
        # selects (escala por turma ou escala simples)
        selects = [s for s in tr.find_all("select") if _CAMPO_P.match(s.get("name", ""))]
        if selects and tds:
            texto = _texto_sem(tds[0], "select")
            for i, td in enumerate(tds):
                for s in td.find_all("select"):
                    m = _CAMPO_P.match(s.get("name", ""))
                    if not m:
                        continue
                    editavel |= not s.has_attr("disabled")
                    opcoes = _opcoes_select(s)
                    if m.group(2):
                        p = pergunta(m.group(1), texto, "nota_por_turma", tr)
                        p.opcoes = p.opcoes or opcoes
                        turma, docente = colunas.get(i, (None, None))
                        p.turmas.append(
                            RespostaTurma(
                                turma=turma,
                                docente=docente,
                                resposta=_rotulo(opcoes, _selecionada(s)),
                                campo=s["name"],
                            )
                        )
                    else:
                        p = pergunta(m.group(1), texto, "escala", tr)
                        p.opcoes, p.campo = opcoes, s["name"]
                        p.resposta = _rotulo(opcoes, _selecionada(s))
            continue
        # múltipla escolha (radio/checkbox)
        marcas = [
            i
            for i in tr.find_all(
                "input", attrs={"type": re.compile("radio|checkbox", re.IGNORECASE)}
            )
            if _CAMPO_P.match(i.get("name", ""))
        ]
        if marcas:
            tab = tr.find_parent("table")
            cab = next(
                (t for t in tab.find_all("tr") if "pergunta" not in (t.get("class") or [])),
                None,
            )
            texto = clean(cab.get_text(" ")) if cab is not None else ""
            for inp in marcas:
                pid = _CAMPO_P.match(inp["name"]).group(1)
                p = pergunta(pid, texto, "escolha", tr)
                p.campo = inp["name"]
                livre = tr.find("input", attrs={"name": f"c_{pid}"})
                letra = next(
                    (
                        clean(td.get_text()).rstrip(")")
                        for td in tds
                        if re.fullmatch(r"[a-z]\)", clean(td.get_text()))
                    ),
                    None,
                )
                rot_td = tds[-1] if tds else tr
                rotulo = _texto_sem(rot_td, "input") or inp.get("value", "")
                op = Opcao(
                    valor=inp.get("value", ""), rotulo=rotulo, letra=letra, aceita_texto=bool(livre)
                )
                p.opcoes.append(op)
                desabilitado = inp.has_attr("disabled")
                editavel |= not desabilitado
                if inp.get("type", "").casefold() == "checkbox" and not desabilitado:
                    p.multipla = True
                if inp.has_attr("checked"):
                    p.resposta = rotulo if p.resposta is None else f"{p.resposta}; {rotulo}"
                if livre is not None:
                    p.campo_complemento = livre["name"]
                    p.complemento = livre.get("value") or None
                    p.limite_complemento = _limite(livre)
            continue
    # perguntas de texto livre (p_<id> como text/textarea)
    for campo in form.find_all(["textarea", "input"], attrs={"name": _CAMPO_P}):
        tipo = (campo.get("type") or "text").casefold() if campo.name == "input" else "textarea"
        if tipo not in {"text", "textarea"}:
            continue
        pid = _CAMPO_P.match(campo["name"]).group(1)
        tr = campo.find_parent("tr")
        base = tr.find("td") if tr is not None else campo.parent
        p = pergunta(pid, _texto_sem(base, "textarea", "input"), "texto", campo)
        p.campo = campo["name"]
        p.resposta = (campo.get_text() if campo.name == "textarea" else campo.get("value")) or None
        p.limite_complemento = _limite(campo)
        editavel |= not campo.has_attr("disabled")
    # outras escolhas fora do padrão p_<id> (ex.: "Realizou trancamento...?" como radio)
    for p in _outras_escolhas(form):
        perguntas.setdefault(p.id, p)

    comentarios = _parse_comentarios(form)
    dims = []
    for aba in form.select("div.aba"):
        h3 = aba.find("h3")
        if h3 is not None and (t := clean(h3.get_text(" "))) and t not in dims:
            dims.append(t)
    return Formulario(
        titulo=titulo or None,
        descricao=clean(desc.get_text(" ")) if desc else None,
        somente_leitura=not editavel,
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        dimensoes=dims,
        perguntas=list(perguntas.values()),
        comentarios=comentarios,
        botoes=_parse_botoes(form),
    )


def _texto_antes(no: Tag) -> str:
    """Primeiro texto visível antes de ``no`` (enunciado de um grupo de radios)."""
    for el in no.previous_elements:
        if isinstance(el, NavigableString) and not isinstance(el, Comment):
            pai = el.parent
            if pai is not None and pai.name in {"script", "style", "label", "option"}:
                continue
            if t := clean(str(el)):
                return t
    return ""


def _outras_escolhas(form: Tag) -> list[Pergunta]:
    tipo = {"type": re.compile("radio", re.IGNORECASE)}
    nomes: list[str] = []
    for r in form.find_all("input", attrs=tipo):
        n = r.get("name") or ""
        if n and not _CAMPO_P.match(n) and n not in nomes:
            nomes.append(n)
    out = []
    for n in nomes:
        radios = form.find_all("input", attrs={**tipo, "name": n})
        dim, grupo = _contexto(radios[0])
        p = Pergunta(
            id=n,
            numero=None,
            texto=_texto_antes(radios[0]),
            tipo="escolha",
            campo=n,
            dimensao=dim,
            grupo=grupo,
        )
        for r in radios:
            label = form.find("label", attrs={"for": r["id"]}) if r.get("id") else None
            if label is not None:
                rot = clean(label.get_text(" "))
            else:
                prox = r.next_sibling
                rot = clean(str(prox)) if isinstance(prox, str) else ""
            rot = rot or r.get("value", "")
            p.opcoes.append(Opcao(valor=r.get("value", ""), rotulo=rot))
            if r.has_attr("checked"):
                p.resposta = rot
        out.append(p)
    return out


def _parse_comentarios(form: Tag) -> list[Comentario]:
    out = []
    for ta in form.find_all("textarea"):
        nome = ta.get("name") or ""
        if not nome or _CAMPO_P.match(nome):
            continue
        texto = ta.get_text() or None
        if _CAMPO_OBS.match(nome):
            td = ta.find_parent("td")
            rotulo = _texto_sem(td, "textarea", "select") if td is not None else nome
            m = re.match(r"^(\S+)\s+-\s+(.*)$", rotulo)
            c = Comentario(
                campo=nome,
                rotulo=rotulo,
                turma=m.group(1) if m else None,
                texto=texto,
                limite=_limite(ta),
            )
            dest = td.find("select", attrs={"name": _CAMPO_DEST}) if td is not None else None
            if dest is not None:
                c.campo_destinatario = dest["name"]
                c.opcoes_destinatario = [
                    Opcao(valor=o.get("value", ""), rotulo=clean(o.get_text(" ")))
                    for o in dest.find_all("option")
                ]
                c.destinatarios = [o.rotulo for o in c.opcoes_destinatario]
                sel = dest.find("option", selected=True) or dest.find("option")
                c.destinatario = clean(sel.get_text(" ")) if sel else None
            out.append(c)
        else:
            h5 = ta.find_previous("h5")
            rotulo = clean(h5.get_text(" ")) if h5 else "Comentários gerais"
            out.append(Comentario(campo=nome, rotulo=rotulo, texto=texto, limite=_limite(ta)))
    return out


def _parse_botoes(form: Tag) -> list[Botao]:
    out = []
    for inp in form.find_all("input", attrs={"type": re.compile("submit|button", re.IGNORECASE)}):
        valor = inp.get("value") or ""
        if inp.get("name") and (_BOTAO_SALVAR.search(valor) or _BOTAO_FINALIZAR.search(valor)):
            out.append(Botao(rotulo=clean(valor), params={inp["name"]: valor}))
    for a in form.find_all("a"):
        rot = clean(a.get_text(" ")) or jsf.titulo_link(a)
        if not (_BOTAO_SALVAR.search(rot) or _BOTAO_FINALIZAR.search(rot)):
            continue
        acao = jsf.parse_jsfcljs(a.get("onclick") or "")
        if acao is not None:
            out.append(Botao(rotulo=rot, params=acao.params))
    return out


def _botao(form: Formulario, finalizar: bool) -> Botao | None:
    rx = _BOTAO_FINALIZAR if finalizar else _BOTAO_SALVAR
    return next((b for b in form.botoes if rx.search(b.rotulo)), None)


# --------------------------------------------------------------------------- exportação


def _campos_resposta(p: Pergunta) -> list[tuple[str, str | None, str | None]]:
    """(campo, turma, resposta atual) de cada lugar onde a pergunta é respondida."""
    if p.turmas:
        return [(t.campo, t.turma, t.resposta) for t in p.turmas]
    return [(p.campo or p.id, None, p.resposta)]


def progresso(form: Formulario) -> dict[str, int]:
    total = respondidas = 0
    for p in form.perguntas:
        for _, _, r in _campos_resposta(p):
            total += 1
            respondidas += r is not None
    return {"respondidas": respondidas, "total": total}


def exportar(form: Formulario) -> dict[str, Any]:
    """JSON simples do formulário (sem nomes internos de botões)."""
    perguntas = []
    for p in form.perguntas:
        d: dict[str, Any] = {
            "id": p.id,
            "numero": p.numero,
            "texto": p.texto,
            "tipo": p.tipo,
            "dimensao": p.dimensao,
            "grupo": p.grupo,
            "opcoes": [
                {k: v for k, v in asdict(o).items() if v not in (None, False)} for o in p.opcoes
            ],
        }
        if p.multipla:
            d["multipla"] = True
        if p.turmas:
            d["turmas"] = [
                {"turma": t.turma, "docente": t.docente, "resposta": t.resposta} for t in p.turmas
            ]
        else:
            d["resposta"] = p.resposta
        if p.campo_complemento:
            d["complemento"] = p.complemento
            d["limite_complemento"] = p.limite_complemento
        perguntas.append(d)
    turmas: list[dict[str, str | None]] = []
    for p in form.perguntas:
        for t in p.turmas:
            item = {"turma": t.turma, "docente": t.docente}
            if item not in turmas:
                turmas.append(item)
    return {
        "titulo": form.titulo,
        "descricao": form.descricao,
        "somente_leitura": form.somente_leitura,
        "acoes_disponiveis": [b.rotulo for b in form.botoes],
        "dimensoes": form.dimensoes,
        "turmas_avaliadas": turmas,
        "progresso": progresso(form),
        "perguntas": perguntas,
        "comentarios": [
            {
                "rotulo": c.rotulo,
                "turma": c.turma,
                "texto": c.texto,
                "limite": c.limite,
                **(
                    {"destinatarios": c.destinatarios, "destinatario": c.destinatario}
                    if c.campo_destinatario
                    else {}
                ),
            }
            for c in form.comentarios
        ],
    }


# --------------------------------------------------------------------------- respostas


def _buscar_pergunta(form: Formulario, chave: str) -> Pergunta:
    k = _norm(chave).rstrip(".")
    if not k:
        raise SigaaError("Pergunta vazia em 'respostas'.")
    for p in form.perguntas:
        if k in {_norm(p.numero or "").rstrip("."), p.id, _norm(p.campo or "")}:
            return p
    exatas = [p for p in form.perguntas if _norm(p.texto) == k]
    cand = exatas or [p for p in form.perguntas if k in _norm(f"{p.numero or ''} {p.texto}")]
    if len(cand) == 1:
        return cand[0]
    if not cand:
        raise SigaaError(
            f"Pergunta '{chave}' não encontrada; use o número (ex.: 1.1.1), o id ou um trecho "
            "do texto (veja formulario_avaliacao_institucional)."
        )
    lista = "; ".join(f"{p.numero or p.id} {p.texto[:50]}" for p in cand[:8])
    raise SigaaError(f"Pergunta '{chave}' é ambígua ({len(cand)} perguntas): {lista}")


def _escolher(p: Pergunta, valor: Any) -> Opcao:
    v = _norm(valor)
    if not v:
        raise SigaaError(f"Resposta vazia para a pergunta {p.numero or p.id}.")
    for teste in (
        lambda o: _norm(o.valor) == v,
        lambda o: _norm(o.rotulo) == v,
        lambda o: o.letra is not None and v.rstrip(")") == o.letra,
    ):
        achadas = [o for o in p.opcoes if teste(o)]
        if len(achadas) == 1:
            return achadas[0]
    parciais = [o for o in p.opcoes if v in _norm(o.rotulo)]
    if len(parciais) == 1:
        return parciais[0]
    ops = "; ".join((f"{o.letra}) " if o.letra else "") + o.rotulo for o in p.opcoes)
    tipo = "ambígua" if parciais else "inválida"
    raise SigaaError(f"Opção '{valor}' {tipo} para a pergunta {p.numero or p.id}. Opções: {ops}")


def _turmas_alvo(p: Pergunta, alvo: str) -> list[RespostaTurma]:
    a = _norm(alvo)
    exatas = [t for t in p.turmas if _norm(t.turma or "") == a]
    achadas = exatas or [t for t in p.turmas if a in _norm(f"{t.turma or ''} {t.docente or ''}")]
    if not achadas:
        disp = ", ".join(sorted({t.turma or "?" for t in p.turmas}))
        raise SigaaError(
            f"Turma/docente '{alvo}' não aparece na pergunta {p.numero or p.id}. Turmas: {disp}"
        )
    return achadas


@dataclass
class Plano:
    """O que será enviado: valores por campo + descrição legível."""

    valores: dict[str, str] = field(default_factory=dict)
    alteracoes: list[dict[str, Any]] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)


def _marcar(
    plano: Plano, p: Pergunta, campo: str, turma: str | None, atual: str | None, op: Opcao
) -> None:
    plano.valores[campo] = op.valor
    if atual != op.rotulo:
        plano.alteracoes.append(
            {
                "pergunta": p.numero or p.id,
                "texto": p.texto[:120],
                "turma": turma,
                "de": atual,
                "para": op.rotulo,
            }
        )


def planejar(
    form: Formulario, respostas: dict[str, Any] | None, comentarios: dict[str, str] | None
) -> Plano:
    """Casa ``respostas``/``comentarios`` com o formulário; nada é enviado aqui.

    ``respostas``: chave = número ("1.1.1"), id ("2883") ou trecho do texto da pergunta,
    opcionalmente com a turma/docente depois de "|" ("1.1.1|DIN00056"); valor = opção (valor
    da escala, rótulo, letra "a"/"b" ou trecho único). Em pergunta por turma, um valor único
    vale para todas as turmas e um objeto ``{"DIN00056": 9, "outro docente": "N/A"}`` escolhe
    por turma. Opção com texto livre: ``{"opcao": "Outros?", "texto": "..."}``.
    ``comentarios``: ``{"geral": "...", "DIN00056": "..."}`` (turma ou trecho do rótulo).
    """
    plano = Plano()
    for chave, valor in (respostas or {}).items():
        try:
            k, _, alvo = str(chave).partition("|")
            p = _buscar_pergunta(form, k)
            if p.turmas:
                pares: list[tuple[list[RespostaTurma], Any]]
                if alvo.strip():
                    pares = [(_turmas_alvo(p, alvo), valor)]
                elif isinstance(valor, dict):
                    pares = [(_turmas_alvo(p, str(t)), v) for t, v in valor.items()]
                else:
                    pares = [(p.turmas, valor)]
                for turmas, v in pares:
                    op = _escolher(p, v)
                    for t in turmas:
                        _marcar(plano, p, t.campo, t.turma, t.resposta, op)
                continue
            texto_livre = None
            if isinstance(valor, dict):
                texto_livre = valor.get("texto") or valor.get("complemento")
                valor = valor.get("opcao", valor.get("resposta", ""))
            if isinstance(valor, list):
                if len(valor) != 1:
                    raise SigaaError(
                        f"A pergunta {p.numero or p.id} recebe uma opção por envio (escolha "
                        "só uma)."
                    )
                valor = valor[0]
            if p.tipo == "texto":
                txt = str(valor)
                if p.limite_complemento and len(txt) > p.limite_complemento:
                    raise SigaaError(
                        f"Resposta da pergunta {p.numero or p.id} passa do limite de "
                        f"{p.limite_complemento} caracteres."
                    )
                plano.valores[p.campo or p.id] = txt
                plano.alteracoes.append(
                    {"pergunta": p.numero or p.id, "texto": p.texto[:120], "para": txt}
                )
                continue
            op = _escolher(p, valor)
            _marcar(plano, p, p.campo or f"p_{p.id}", None, p.resposta, op)
            if texto_livre is not None:
                if not op.aceita_texto or not p.campo_complemento:
                    raise SigaaError(
                        f"A opção '{op.rotulo}' da pergunta {p.numero or p.id} não tem campo "
                        "de texto."
                    )
                txt = str(texto_livre)
                if p.limite_complemento and len(txt) > p.limite_complemento:
                    raise SigaaError(
                        f"Texto da pergunta {p.numero or p.id} passa do limite de "
                        f"{p.limite_complemento} caracteres ({len(txt)})."
                    )
                plano.valores[p.campo_complemento] = txt
                plano.alteracoes[-1]["texto_livre"] = txt
        except SigaaError as e:
            plano.problemas.append(str(e))
    for chave, texto in (comentarios or {}).items():
        try:
            _planejar_comentario(form, plano, str(chave), str(texto))
        except SigaaError as e:
            plano.problemas.append(str(e))
    return plano


def _planejar_comentario(form: Formulario, plano: Plano, chave: str, texto: str) -> None:
    k = _norm(chave)
    gerais = [c for c in form.comentarios if not _CAMPO_OBS.match(c.campo)]
    por_turma = [c for c in form.comentarios if _CAMPO_OBS.match(c.campo)]
    if k in {"geral", "gerais", "comentario geral", "comentarios gerais"} and gerais:
        c = gerais[0]
    else:
        exatas = [c for c in por_turma if _norm(c.turma or "") == k]
        cand = exatas or [c for c in form.comentarios if k in _norm(c.rotulo)]
        if len(cand) != 1:
            disp = "; ".join(c.rotulo for c in form.comentarios) or "nenhum"
            tipo = "ambíguo" if cand else "não encontrado"
            raise SigaaError(f"Campo de comentário '{chave}' {tipo}. Campos: {disp}")
        c = cand[0]
    # o SIGAA conta caracteres no charset da página; fora dele viram "&#NNNN;" (mais longos)
    tamanho = len(codificar(texto))
    if c.limite and tamanho > c.limite:
        raise SigaaError(
            f"Comentário '{c.rotulo}' passa do limite de {c.limite} caracteres ({tamanho}; "
            "emojis e símbolos especiais ocupam mais espaço)."
        )
    plano.valores[c.campo] = texto
    item: dict[str, Any] = {"comentario": c.rotulo, "de": c.texto, "para": texto}
    if c.campo_destinatario and c.opcoes_destinatario:
        dest = next(
            (
                o
                for o in c.opcoes_destinatario
                if _norm(o.rotulo) not in {"", "nenhum"} and _norm(o.rotulo) in k
            ),
            None,
        )
        atual = _norm(c.destinatario or "")
        if dest is None and atual in {"", "nenhum"}:
            dest = next((o for o in c.opcoes_destinatario if _norm(o.rotulo) == "todos"), None)
        if dest is not None:
            plano.valores[c.campo_destinatario] = dest.valor
            item["destinatario"] = dest.rotulo
    plano.alteracoes.append(item)


def sem_resposta(form: Formulario, plano: Plano) -> list[str]:
    """Campos que continuariam sem resposta depois do envio ("1.1.1 (DIN00056)")."""
    out = []
    for p in form.perguntas:
        if p.tipo == "texto":
            continue
        campos = _campos_resposta(p)
        if p.turmas:
            for campo, turma, atual in campos:
                if atual is None and campo not in plano.valores:
                    out.append(f"{p.numero or p.id} ({turma})" if turma else (p.numero or p.id))
        elif p.resposta is None and (p.campo or f"p_{p.id}") not in plano.valores:
            out.append(f"{p.numero or p.id} {p.texto[:60]}")
    return out


def montar_envio(
    pagina_url: str, html: str, form: Formulario, plano: Plano, botao: Botao
) -> jsf.FormSubmission:
    """POST do Salvar/Finalizar: campos do formulário (inclui respostas já salvas) +
    respostas novas + parâmetros do botão."""
    tag = jsf.find_form(soup_of(html), form.form_id)
    data = jsf.form_fields(tag)
    data.update(plano.valores)
    data.update(botao.params)
    return jsf.FormSubmission(url=urljoin(pagina_url, form.action), data=data)


# --------------------------------------------------------------------------- navegação


@dataclass
class Estado:
    disponiveis: list[Avaliacao] = field(default_factory=list)
    escolhida: Avaliacao | None = None
    pagina: httpx.Response | None = None
    form: Formulario | None = None
    mensagens: list[str] = field(default_factory=list)


async def _clicar_menu(nav: Navegador, *textos: str) -> httpx.Response:
    portal = await nav.portal()
    soup = soup_of(portal.text)
    for t in textos:
        if (a := jsf.find_link(soup, t)) is not None:
            return await nav.clicar_link(portal, a)
    raise SigaaError(f"Item de menu '{textos[0]}' não encontrado no portal do discente.")


async def abrir_preenchimento(nav: Navegador, avaliacao: str | None = None) -> Estado:
    """Portal > "Preencher a Avaliação Institucional" > linha da lista > ("Preencher
    Avaliação", se houver tela intermediária) > formulário. Só cliques de leitura."""
    r = await _clicar_menu(nav, MENU_PREENCHER, ATALHO_PREENCHER)
    est = Estado(pagina=r)
    if (form := parse_formulario(r.text)) is not None:
        est.form = form
        return est
    if not eh_lista(r.text):
        est.mensagens = mensagens(r.text) or [_SEM_DADOS]
        return est
    itens = parse_lista(r.text)
    est.disponiveis = [a for a, _ in itens]
    est.mensagens = mensagens(r.text)
    if not itens:
        est.mensagens = est.mensagens or [_SEM_DADOS]
        return est
    if avaliacao is None and len(itens) > 1:
        est.mensagens.append(
            "Há mais de uma avaliação disponível; informe 'avaliacao' (número, ano-período "
            "ou trecho do formulário) para abrir uma."
        )
        return est
    est.escolhida, link = escolher_avaliacao(itens, avaliacao)
    if link is None:
        est.mensagens.append("O SIGAA não oferece o link de preenchimento desta avaliação.")
        return est
    r = await nav.clicar_link(r, link)
    if parse_formulario(r.text) is None:
        intro = jsf.find_link(soup_of(r.text), "Preencher Avaliação")
        if intro is not None:
            r = await nav.clicar_link(r, intro)
    est.pagina = r
    est.form = parse_formulario(r.text)
    if est.form is None:
        est.mensagens = mensagens(r.text) or ["O SIGAA não abriu o formulário da avaliação."]
    return est


def _avaliacoes_dict(est: Estado) -> dict[str, Any]:
    form = est.form
    aberta = form is not None and not form.somente_leitura
    return {
        "aberta": aberta,
        "avaliacoes_disponiveis": [asdict(a) for a in est.disponiveis],
        "avaliacao": asdict(est.escolhida) if est.escolhida else None,
        "formulario": exportar(form) if form else None,
        "mensagens": est.mensagens,
    }


def _tabelas(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Tabelas de uma página de consulta (cabeçalho lido dinamicamente)."""
    out = []
    for tab in soup.select(
        "#conteudo table.listagem, #conteudo table.formulario, "
        "#conteudo table.visualizacao, form table.listagem"
    ):
        cap = tab.find("caption")
        cab_tr = tab.select_one("thead tr")
        cab = (
            [clean(c.get_text(" ")) for c in cab_tr.find_all(["th", "td"], recursive=False)]
            if cab_tr
            else []
        )
        linhas = []
        for tr in jsf.linhas_internas(tab):
            if tr is cab_tr or tr.find_parent("thead") or tr.find_parent("tfoot"):
                continue
            cels = tr.find_all(["td", "th"], recursive=False)
            txt = [clean(c.get_text(" ")) for c in cels]
            if not any(txt):
                continue
            acoes = [t for a in tr.find_all("a") if (t := jsf.titulo_link(a))]
            linha: dict[str, Any] = (
                dict(zip(cab, txt, strict=False))
                if cab and len(cab) == len(txt)
                else {"valores": txt}
            )
            if acoes:
                linha["acoes"] = acoes
            linhas.append(linha)
        out.append(
            {"titulo": clean(cap.get_text(" ")) if cap else None, "colunas": cab, "linhas": linhas}
        )
    return out


def _consulta(html: str) -> dict[str, Any]:
    """Página de consulta genérica: título, descrição, tabelas e mensagens. Se o SIGAA
    voltou ao portal (alerta "Ops!") ou negou acesso, ``disponivel`` é False."""
    soup = soup_of(html)
    msgs = mensagens(soup)
    negado = any(re.search(r"acesso negado", m, re.IGNORECASE) for m in msgs)
    # o portal beta volta para si com um alerta "Ops!" quando não há dados
    voltou_ao_portal = soup.select_one("#painel-mensagens div.alert-danger") is not None
    disponivel = not negado and not voltou_ao_portal
    h2 = soup.select_one("#conteudo h2") or soup.find("h2")
    desc = soup.select_one(".descricaoOperacao")
    tabelas = _tabelas(soup) if disponivel else []
    return {
        "disponivel": disponivel,
        "titulo": clean(h2.get_text(" ")).split(">")[-1].strip() if h2 and disponivel else None,
        "descricao": clean(desc.get_text(" ")) if desc and disponivel else None,
        "tabelas": tabelas if disponivel else [],
        "mensagens": msgs,
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def formulario_avaliacao_institucional(
    avaliacao: str | None = None, atualizar: bool = False
) -> Any:
    """Avaliação Institucional disponível para preenchimento (portal do discente > Ensino >
    Avaliação Institucional > Preencher) e a estrutura do formulário.

    Retorna: "aberta" (há formulário editável agora), "avaliacoes_disponiveis" (ano-período,
    formulário, perfil, EAD, período de resposta em ISO, se hoje está no prazo),
    "formulario" com dimensões, turmas/docentes avaliados, progresso (respondidas/total),
    perguntas (número, id, texto, tipo: nota_por_turma/escala/escolha/texto, opções da
    escala ou alternativas, resposta já salva por turma ou geral) e campos de comentário
    (por turma e geral, com limite de caracteres), além das ações disponíveis ("Salvar",
    "Finalizar"). Fora do período: "aberta"=false e a mensagem do SIGAA. Só abre o
    formulário para leitura; nada é salvo. Para responder use
    preencher_avaliacao_institucional.

    Args:
        avaliacao: qual avaliação abrir quando houver mais de uma (número na lista,
            ano-período e/ou trecho do formulário, ex.: "2026.2 docente").
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            return _avaliacoes_dict(await abrir_preenchimento(nav, avaliacao))

    return await cached(f"{CACHE}form:{_norm(avaliacao or '')}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def rever_avaliacao_anterior(avaliacao: str | None = None, atualizar: bool = False) -> Any:
    """Avaliações Institucionais já respondidas (Ensino > Avaliação Institucional > Rever a
    Avaliação Anterior).

    Sem "avaliacao": lista (ano-período, formulário, EAD, período de resposta). Com
    "avaliacao": abre a escolhida (somente leitura) e devolve as perguntas com as respostas
    dadas por turma/docente e os comentários, no mesmo formato de
    formulario_avaliacao_institucional.

    Args:
        avaliacao: número na lista (1 = a mais recente), ano-período e/ou trecho do
            formulário (ex.: "2025.2 institucional").
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            lista = await _clicar_menu(nav, MENU_REVER)
            if not eh_lista(lista.text):
                return {"avaliacoes": [], "mensagens": mensagens(lista.text)}
            itens = parse_lista(lista.text)
            out: dict[str, Any] = {
                "avaliacoes": [asdict(a) for a, _ in itens],
                "mensagens": mensagens(lista.text),
            }
            if avaliacao is None:
                return out
            escolhida, link = escolher_avaliacao(itens, avaliacao)
            if link is None:
                raise SigaaError("Esta avaliação não tem o link 'Rever' no SIGAA.")
            pagina = await nav.clicar_link(lista, link)
        form = parse_formulario(pagina.text)
        out["avaliacao"] = asdict(escolhida)
        out["formulario"] = exportar(form) if form else None
        if form is None:
            out["mensagens"] = mensagens(pagina.text) or ["O SIGAA não exibiu a avaliação."]
        return out

    return await cached(f"{CACHE}rever:{_norm(avaliacao or '')}", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def resultado_avaliacao_institucional(atualizar: bool = False) -> Any:
    """Resultado da Avaliação Institucional liberado ao estudante (Ensino > Avaliação
    Institucional > Consultar o Resultado da Avaliação): tabelas exibidas pelo SIGAA
    (título, colunas e linhas). Sem resultado liberado: "disponivel"=false e a mensagem do
    SIGAA (ex.: "Não há resultados liberados para consulta.").

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            r = await _clicar_menu(nav, MENU_RESULTADO)
        return _consulta(r.text)

    return await cached(f"{CACHE}resultado", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def observacoes_turmas(atualizar: bool = False) -> Any:
    """Observações sobre as turmas na Avaliação Institucional (Ensino > Avaliação
    Institucional > Observações sobre as minhas Turmas), só consulta. Em geral é uma
    função de docentes: para estudantes o SIGAA costuma responder "Acesso Negado"
    ("disponivel"=false com a mensagem).

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            r = await _clicar_menu(nav, MENU_OBSERVACOES)
        return _consulta(r.text)

    return await cached(f"{CACHE}observacoes", f, atualizar)


@ferramenta(ESCRITA)
async def preencher_avaliacao_institucional(
    respostas: dict[str, Any],
    comentarios: dict[str, str] | None = None,
    finalizar: bool = False,
    avaliacao: str | None = None,
    confirmar: bool = False,
) -> Any:
    """Preenche a Avaliação Institucional (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: abre o formulário e devolve uma prévia (avaliação,
    ação "salvar" ou "finalizar", cada resposta que será marcada com o valor anterior,
    comentários, perguntas que continuarão sem resposta e problemas). Mostre a prévia ao
    usuário e só chame de novo com confirmar=true depois que ele confirmar explicitamente;
    nunca confirme por conta própria. finalizar=false usa "Salvar" (as respostas podem ser
    alteradas até o fim do prazo); finalizar=true usa "Finalizar" (definitivo: em geral
    não dá para alterar depois) e exige todas as perguntas respondidas. Respostas já salvas
    no SIGAA são mantidas. Se alguma pergunta, turma ou opção não casar, nada é enviado.

    Args:
        respostas: objeto pergunta -> opção. Pergunta = número ("1.1.1"), id ou trecho do
            texto (veja formulario_avaliacao_institucional); para uma turma específica use
            "1.1.1|DIN00056". Opção = valor da escala ("10", "N/A"), rótulo, letra ("a") ou
            trecho único. Em pergunta por turma, um valor vale para todas as turmas, ou use
            {"DIN00056": 9, "trecho do docente": 10}. Opção com texto livre:
            {"opcao": "Outros?", "texto": "..."}.
        comentarios: opcional, {"geral": "...", "DIN00056": "..."} (comentário geral ou por
            turma/docente).
        finalizar: true para "Finalizar" (definitivo); false (padrão) para "Salvar".
        avaliacao: qual avaliação, se houver mais de uma disponível (número, ano-período ou
            trecho do formulário).
        confirmar: true somente após confirmação explícita do usuário.
    """
    if not isinstance(respostas, dict):
        raise SigaaError("'respostas' deve ser um objeto pergunta -> opção.")
    async with get_client().navegar() as nav:
        est = await abrir_preenchimento(nav, avaliacao)
        form, pagina = est.form, est.pagina
        previa: dict[str, Any] = {
            "avaliacao": asdict(est.escolhida) if est.escolhida else None,
            "acao": "finalizar" if finalizar else "salvar",
        }
        problemas: list[str] = []
        plano = Plano()
        botao = None
        if form is None:
            problemas.append(
                "Não há formulário de Avaliação Institucional aberto para preenchimento"
                + (f": {'; '.join(est.mensagens)}" if est.mensagens else ".")
            )
            if est.disponiveis:
                previa["avaliacoes_disponiveis"] = [asdict(a) for a in est.disponiveis]
        else:
            previa["formulario"] = form.titulo
            if form.somente_leitura:
                problemas.append("O formulário está somente leitura (avaliação já finalizada?).")
            plano = planejar(form, respostas, comentarios)
            problemas += plano.problemas
            faltam = sem_resposta(form, plano)
            prog = progresso(form)
            previa.update(
                {
                    "respostas_marcadas": plano.alteracoes,
                    "total_alteracoes": len(plano.alteracoes),
                    "progresso_atual": prog,
                    "sem_resposta": faltam,
                }
            )
            botao = _botao(form, finalizar)
            if botao is None:
                problemas.append(
                    f"O SIGAA não oferece o botão '{'Finalizar' if finalizar else 'Salvar'}' "
                    f"neste formulário (ações: {', '.join(b.rotulo for b in form.botoes) or '-'})."
                )
            if not plano.valores and not problemas:
                problemas.append("Nenhuma resposta nova para enviar.")
            if finalizar and faltam:
                problemas.append(
                    f"{len(faltam)} campo(s) ficariam sem resposta; responda todos antes de "
                    "finalizar (ou use finalizar=false para salvar parcialmente)."
                )
        aviso = (
            "NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação explícita; "
            "só então chame preencher_avaliacao_institucional de novo com confirmar=true."
        )
        if finalizar:
            aviso += " FINALIZAR é definitivo: em geral a avaliação não pode ser alterada depois."
        else:
            aviso += " Salvar guarda as respostas; elas podem ser alteradas até o fim do prazo."

        async def executar() -> dict[str, Any]:
            assert form is not None and pagina is not None and botao is not None
            sub = montar_envio(str(pagina.url), pagina.text, form, plano, botao)
            return resultado_envio((await nav.enviar(sub)).text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            executar=executar,
            aviso=aviso,
            cache_prefixo=CACHE,
            chave="enviado",
            recusa="O SIGAA recusou a avaliação",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; confira com "
                "formulario_avaliacao_institucional(atualizar=true) se as respostas foram "
                "registradas."
            ),
        )
