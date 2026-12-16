"""Questionários e enquetes da turma virtual (menu Atividades).

- Questionários (``/sigaa/ava/QuestionarioTurma/listarDiscente.jsf``): a **listagem**
  (``listar_questionarios`` nunca abre um questionário) e ``responder_questionario``, ação de
  **escrita**: a prévia abre só a tela de instruções (ícone "Responder", que não inicia
  tentativa); só com ``confirmar`` clica em "Acessar Questionário" (INICIA a tentativa),
  lê as questões, confere as respostas e envia.
- Enquetes (``/sigaa/ava/Enquete/listar.jsf``): listagem, resultado (quando o SIGAA
  oferece o link) e ``votar_enquete``, ação de **escrita** com prévia + ``confirmar``.

Na conta usada no mapeamento nenhuma turma (atual ou anterior) tinha questionário ou
enquete: só o estado vazio foi validado no SIGAA real. Os parsers leem cabeçalhos e
títulos de ícones dinamicamente; veja ``docs/features/questionarios.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    chave_turma,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    FUSO_SIGAA,
    clean,
    clean_multiline,
    extract_messages,
    mensagens_por_tipo,
    normalizar,
    resultado_operacao,
    soup_of,
)

_DATA_RE = re.compile(
    r"(\d{2}/\d{2}/\d{4})(?:\s*(?:às|as|-|,)?\s*(\d{1,2})\s*[h:]\s*(\d{2}))?", re.IGNORECASE
)
_ACAO_RESPONDER = re.compile(r"respond|iniciar|realizar|participar|enviar|continuar", re.IGNORECASE)
_ACAO_VER = re.compile(r"visualizar|resultado|ver |respostas|gabarito|corre[çc]", re.IGNORECASE)
_ACAO_VOTAR = re.compile(r"\bvotar\b|\bvoto\b", re.IGNORECASE)
_ACAO_RESULTADO = re.compile(r"resultado|parcial|visualizar", re.IGNORECASE)
_RESPONDIDO_SIM = re.compile(r"respondid|finalizad|enviad|conclu[íi]d|submetid", re.IGNORECASE)
_RESPONDIDO_NAO = re.compile(
    r"n[ãa]o\s+respondid|pendente|n[ãa]o\s+enviad|n[ãa]o\s+iniciad", re.IGNORECASE
)
_SEMPRE_PRESENTE = re.compile(r"resposta submetida", re.IGNORECASE)
_VOTOU_SIM = re.compile(r"^(sim|votou|j[áa] votou|votad[oa])\b", re.IGNORECASE)
_VOTOU_NAO = re.compile(r"^(n[ãa]o|n[ãa]o votou|pendente)\b", re.IGNORECASE)


# --------------------------------------------------------------------------- modelos


@dataclass
class Questionario:
    titulo: str
    inicio: str | None = None  # ISO 8601 com fuso de Rondônia (-04:00)
    fim: str | None = None
    periodo_original: str | None = None  # texto como o SIGAA mostra
    aberto: bool | None = None  # pelo período exibido
    respondido: bool | None = None  # None = o SIGAA não deixa claro na listagem
    nota: str | None = None  # só se a listagem mostrar (nunca abrimos o questionário)
    situacao: str | None = None
    descricao: str | None = None
    acoes: list[str] = field(default_factory=list)  # ícones/links da linha (não clicados)
    outros: dict[str, str] = field(default_factory=dict)  # colunas não reconhecidas


@dataclass
class OpcaoResultado:
    opcao: str
    votos: int | None = None
    percentual: float | None = None


@dataclass
class Enquete:
    pergunta: str
    inicio: str | None = None
    fim: str | None = None
    periodo_original: str | None = None
    aberta: bool | None = None
    ja_votou: bool | None = None
    pode_votar: bool = False  # há link "Votar" na listagem
    resultado: list[OpcaoResultado] | None = None  # se o SIGAA mostrar
    acoes: list[str] = field(default_factory=list)
    outros: dict[str, str] = field(default_factory=dict)


@dataclass
class FormularioVoto:
    form_id: str
    action: str
    pergunta: str | None
    campo: str  # name dos radios
    opcoes: list[tuple[str, str]]  # (value, rótulo)
    botao: tuple[str, str] | None = None  # (name, value) de input submit
    link_acao: dict[str, str] | None = None  # parâmetros jsfcljs, se o botão for um link


# --------------------------------------------------------------------------- utilitários


def _datas(texto: str) -> list[datetime]:
    out = []
    for i, (d, h, m) in enumerate(_DATA_RE.findall(texto or "")):
        try:
            dia = datetime.strptime(d, "%d/%m/%Y").replace(tzinfo=FUSO_SIGAA)
        except ValueError:
            continue
        if h:
            dia = dia.replace(hour=int(h), minute=int(m))
        elif i > 0:  # data final sem hora: vale o dia inteiro
            dia = dia.replace(hour=23, minute=59)
        out.append(dia)
    return out


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="minutes") if dt else None


_norm = normalizar


def _rotulo_link(a: Tag) -> str:
    img = a.find("img")
    partes = [a.get("title"), clean(a.get_text(" ")), img.get("title") if img else None]
    partes.append(img.get("alt") if img else None)
    return next((clean(p) for p in partes if p and clean(p)), "")


def _links_jsf(tr: Tag) -> list[tuple[str, Tag]]:
    return [(_rotulo_link(a), a) for a in tr.find_all("a") if "jsfcljs" in (a.get("onclick") or "")]


def _tabela_da_secao(soup: BeautifulSoup, palavra: str) -> tuple[Tag | None, Tag | None]:
    """(tabela, fieldset) da seção cuja legenda (``fieldset > legend``) contém ``palavra``."""
    for fs in soup.find_all("fieldset"):
        legenda = clean(fs.legend.get_text(" ")) if fs.legend else ""
        if palavra in legenda.casefold():
            return fs.find("table"), fs
    return None, None


def _cabecalho(tabela: Tag) -> list[str]:
    tr = tabela.select_one("thead tr") or tabela.find("tr")
    if tr is None or not tr.find("th"):
        return []
    out = []
    for th in tr.find_all(["th", "td"], recursive=False):
        out.extend([clean(th.get_text(" "))] * int(th.get("colspan") or 1))
    return out


def _linhas_dados(tabela: Tag) -> list[Tag]:
    corpo = tabela.find("tbody") or tabela
    return [tr for tr in corpo.find_all("tr", recursive=False) if tr.find("td")]


def _coluna(cab: list[str], *prefixos: str) -> int | None:
    for i, c in enumerate(cab):
        cf = c.casefold()
        if any(cf.startswith(p) or p in cf.split() for p in prefixos):
            return i
    return None


def _periodo(
    celulas: list[str], i_ini: int | None, i_fim: int | None, i_per: int | None, linha: str
) -> tuple[datetime | None, datetime | None, str | None]:
    def cel(i: int | None) -> str:
        return celulas[i] if i is not None and i < len(celulas) else ""

    # uma só coluna de data com as duas pontas (ex.: "Prazo": "01/06/2026 a 30/06/2026")
    unica = i_fim if i_ini is None else (i_ini if i_fim is None else None)
    if unica is not None and len(_datas(cel(unica))) > 1:
        i_ini = i_fim = None
        i_per = unica
    if i_ini is not None or i_fim is not None:
        ini, fim = _datas(cel(i_ini)), _datas(cel(i_fim))
        texto = " a ".join(t for t in (cel(i_ini), cel(i_fim)) if t) or None
        fim_dt = fim[0] if fim else None
        if fim_dt and not re.search(r"\d\s*[h:]\s*\d", cel(i_fim)):
            fim_dt = fim_dt.replace(hour=23, minute=59)
        return (ini[0] if ini else None), fim_dt, texto
    texto = cel(i_per) or linha
    ds = _datas(texto)
    return (
        ds[0] if ds else None,
        ds[1] if len(ds) > 1 else None,
        (cel(i_per) or None) if i_per is not None else (texto if ds else None),
    )


def _aberto(ini: datetime | None, fim: datetime | None, agora: datetime) -> bool | None:
    if ini and fim:
        return ini <= agora <= fim
    if fim:
        return agora <= fim
    return None


def _sem_dados_ou_erro(soup: BeautifulSoup, secao: Tag | None, nome: str) -> None:
    """Aceita a seção sem tabela só com "Nenhum item foi encontrado"; senão, layout mudou."""
    if secao is not None and (
        secao.select_one(".empty-listing") or "nenhum" in secao.get_text(" ").casefold()
    ):
        return
    msgs = extract_messages(soup)
    raise SigaaError(
        f"Página de {nome} não reconhecida (o layout do SIGAA mudou?)."
        + (f" Mensagens do SIGAA: {' '.join(msgs)}" if msgs else "")
    )


# --------------------------------------------------------------------------- questionários


def _iter_questionarios(soup: BeautifulSoup, agora: datetime) -> list[tuple[Questionario, Tag]]:
    tabela, achou = _tabela_da_secao(soup, "question")
    if tabela is None:
        _sem_dados_ou_erro(soup, achou, "questionários")
        return []
    cab = _cabecalho(tabela)
    i_tit = _coluna(cab, "título", "titulo", "questionário", "questionario", "nome", "descrição")
    i_ini = _coluna(cab, "início", "inicio", "abertura", "disponível")
    i_fim = _coluna(cab, "fim", "término", "termino", "encerramento", "final")
    i_per = _coluna(cab, "período", "periodo", "prazo", "data")
    i_nota = _coluna(cab, "nota", "resultado", "pontuação", "pontuacao")
    i_sit = _coluna(cab, "situação", "situacao", "status")
    usados = {i for i in (i_tit, i_ini, i_fim, i_per, i_nota, i_sit) if i is not None}
    itens: list[tuple[Questionario, Tag]] = []
    for tr in _linhas_dados(tabela):
        tds = tr.find_all("td", recursive=False)
        celulas = [clean(td.get_text(" ")) for td in tds]
        if len(tds) == 1 and itens:  # linha de descrição logo abaixo da principal
            itens[-1][0].descricao = clean_multiline(tds[0]) or None
            continue
        if i_tit is not None and i_tit < len(celulas) and celulas[i_tit]:
            titulo = celulas[i_tit]
        else:
            primeira = tr.select_one("td.first") or next((td for td in tds if clean(td.text)), None)
            titulo = clean(primeira.get_text(" ")) if primeira else ""
        if not titulo:
            continue
        ini, fim, texto = _periodo(celulas, i_ini, i_fim, i_per, " ".join(celulas))
        links = _links_jsf(tr)
        rotulos = [r for r, _ in links if r]
        situacao = celulas[i_sit] if i_sit is not None and i_sit < len(celulas) else ""
        if situacao and _RESPONDIDO_NAO.search(situacao):
            respondido: bool | None = False
        elif (
            situacao
            and _RESPONDIDO_SIM.search(situacao)
            # "Visualizar resposta submetida" aparece em toda linha (listarDiscente.jsp),
            # mesmo sem resposta: não é indício de que o questionário foi respondido
            or any(_ACAO_VER.search(r) and not _SEMPRE_PRESENTE.search(r) for r in rotulos)
        ):
            respondido = True
        elif any(_ACAO_RESPONDER.search(r) for r in rotulos):
            respondido = False
        else:
            respondido = None
        nota = celulas[i_nota] if i_nota is not None and i_nota < len(celulas) else ""
        q = Questionario(
            titulo=titulo,
            inicio=_iso(ini),
            fim=_iso(fim),
            periodo_original=texto,
            aberto=_aberto(ini, fim, agora),
            respondido=respondido,
            nota=nota if nota not in {"", "-", "--"} else None,
            situacao=situacao or None,
            acoes=rotulos,
            outros={
                cab[i]: v
                for i, v in enumerate(celulas)
                if i not in usados and i < len(cab) and cab[i] and v
            },
        )
        itens.append((q, tr))
    return itens


def parse_questionarios(html: str, agora: datetime | None = None) -> list[Questionario]:
    """Listagem de Atividades > Questionários (sem abrir nenhum questionário)."""
    soup = soup_of(html)
    return [q for q, _ in _iter_questionarios(soup, agora or datetime.now(FUSO_SIGAA))]


# --------------------------------------------------------------------------- enquetes


def _iter_enquetes(soup: BeautifulSoup, agora: datetime) -> list[tuple[Enquete, Tag]]:
    tabela, achou = _tabela_da_secao(soup, "enquete")
    if tabela is None:
        _sem_dados_ou_erro(soup, achou, "enquetes")
        return []
    cab = _cabecalho(tabela)
    i_perg = _coluna(cab, "pergunta", "enquete", "título", "titulo", "descrição", "questão")
    i_ini = _coluna(cab, "início", "inicio", "abertura", "publicação", "cadastr")
    i_fim = _coluna(cab, "fim", "término", "termino", "encerramento", "final", "prazo")
    i_per = _coluna(cab, "período", "periodo", "data", "validade")
    i_votou = _coluna(cab, "votou", "voto", "situação", "situacao", "status")
    usados = {i for i in (i_perg, i_ini, i_fim, i_per, i_votou) if i is not None}
    itens: list[tuple[Enquete, Tag]] = []
    for tr in _linhas_dados(tabela):
        tds = tr.find_all("td", recursive=False)
        celulas = [clean(td.get_text(" ")) for td in tds]
        if i_perg is not None and i_perg < len(celulas) and celulas[i_perg]:
            pergunta = celulas[i_perg]
        else:
            primeira = tr.select_one("td.first") or next((td for td in tds if clean(td.text)), None)
            pergunta = clean(primeira.get_text(" ")) if primeira else ""
        if not pergunta:
            continue
        ini, fim, texto = _periodo(celulas, i_ini, i_fim, i_per, " ".join(celulas))
        links = _links_jsf(tr)
        rotulos = [r for r, _ in links if r]
        pode_votar = any(_ACAO_VOTAR.search(r) for r in rotulos)
        aberta = _aberto(ini, fim, agora)
        votou_txt = celulas[i_votou] if i_votou is not None and i_votou < len(celulas) else ""
        if votou_txt and _VOTOU_NAO.search(votou_txt):
            ja_votou: bool | None = False
        elif votou_txt and _VOTOU_SIM.search(votou_txt):
            ja_votou = True
        elif aberta and not pode_votar and any(_ACAO_RESULTADO.search(r) for r in rotulos):
            ja_votou = True  # aberta, sem "Votar" e com resultado: voto já registrado
        else:
            ja_votou = None
        e = Enquete(
            pergunta=pergunta,
            inicio=_iso(ini),
            fim=_iso(fim),
            periodo_original=texto,
            aberta=aberta,
            ja_votou=ja_votou,
            pode_votar=pode_votar,
            acoes=rotulos,
            outros={
                cab[i]: v
                for i, v in enumerate(celulas)
                if i not in usados and i < len(cab) and cab[i] and v
            },
        )
        itens.append((e, tr))
    return itens


def parse_enquetes(html: str, agora: datetime | None = None) -> list[Enquete]:
    """Listagem de Atividades > Enquetes."""
    soup = soup_of(html)
    return [e for e, _ in _iter_enquetes(soup, agora or datetime.now(FUSO_SIGAA))]


_PCT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def parse_resultado_enquete(html: str) -> list[OpcaoResultado] | None:
    """Tabela de resultado de uma enquete: opção, votos e percentual (o que houver)."""
    soup = soup_of(html)
    raiz = soup.select_one("#conteudo") or soup
    out: list[OpcaoResultado] = []
    for tabela in raiz.find_all("table"):
        if tabela.find("table"):  # tabela de layout
            continue
        for tr in tabela.find_all("tr"):
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            tds = [t for t in tds if t]
            if len(tds) < 2:
                continue
            votos = next((int(t) for t in tds[1:] if t.isdigit()), None)
            pct = next((m.group(1) for t in tds[1:] if (m := _PCT_RE.search(t))), None)
            if votos is None and pct is None:
                continue
            out.append(
                OpcaoResultado(
                    opcao=tds[0],
                    votos=votos,
                    percentual=float(pct.replace(",", ".")) if pct else None,
                )
            )
        if out:
            return out
    return None


def parse_formulario_voto(html: str) -> FormularioVoto | None:
    """Formulário de votação (radios + botão "Votar"); ``None`` se o SIGAA não o exibiu."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        radios = [r for r in form.find_all("input", attrs={"type": "radio"}) if r.get("name")]
        if not radios:
            continue
        campo = radios[0]["name"]
        opcoes = []
        for r in (r for r in radios if r["name"] == campo):
            label = form.find("label", attrs={"for": r.get("id")}) if r.get("id") else None
            texto = clean(label.get_text(" ")) if label else ""
            if not texto:
                texto = clean(r.parent.get_text(" ")) if r.parent else ""
            opcoes.append((r.get("value", ""), texto or r.get("value", "")))
        botao = None
        for inp in form.find_all(
            "input", attrs={"type": re.compile("submit|button", re.IGNORECASE)}
        ):
            if inp.get("name") and _ACAO_VOTAR.search(inp.get("value") or ""):
                botao = (inp["name"], inp.get("value", ""))
                break
        link_acao = None
        if botao is None:
            for rotulo, a in _links_jsf(form):
                if _ACAO_VOTAR.search(rotulo) and (acao := jsf.parse_jsfcljs(a["onclick"])):
                    link_acao = acao.params
                    break
        if botao is None and link_acao is None:
            continue
        pergunta = None
        for lb in form.find_all("label"):
            if clean(lb.get_text()).casefold().startswith("pergunta"):
                alvo = lb.find_next(class_="campo") or lb.find_next(["span", "div", "p", "td"])
                pergunta = clean(alvo.get_text(" ")) if alvo else None
                break
        if pergunta is None:
            caption = form.find(["caption", "h3", "h4"]) or form.find("legend")
            pergunta = clean(caption.get_text(" ")) if caption else None
        return FormularioVoto(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            pergunta=pergunta or None,
            campo=campo,
            opcoes=opcoes,
            botao=botao,
            link_acao=link_acao,
        )
    return None


def escolher_opcao(form: FormularioVoto, opcao: str) -> tuple[str, str]:
    """Opção pelo texto (exato, depois trecho único) ou pelo número (1, 2, ...)."""
    alvo = _norm(opcao)
    if not alvo:
        raise SigaaError("Informe a opção de voto (texto ou número).")
    exatas = [o for o in form.opcoes if _norm(o[1]) == alvo]
    if len(exatas) == 1:
        return exatas[0]
    if alvo.isdigit() and 1 <= int(alvo) <= len(form.opcoes):
        return form.opcoes[int(alvo) - 1]
    parciais = [o for o in form.opcoes if alvo in _norm(o[1])]
    if len(parciais) == 1:
        return parciais[0]
    disponiveis = "; ".join(f"{i}. {o[1]}" for i, o in enumerate(form.opcoes, 1))
    tipo = "ambígua" if parciais or len(exatas) > 1 else "não encontrada"
    raise SigaaError(f"Opção '{opcao}' {tipo}. Opções: {disponiveis}")


def escolher_enquete(itens: list[tuple[Enquete, Tag]], alvo: str) -> tuple[Enquete, Tag]:
    """Enquete pela pergunta: exata (sem caixa/espaços) ou trecho único."""
    a = _norm(alvo)
    if not a:
        raise SigaaError("Informe a pergunta (ou parte dela) da enquete.")
    exatos = [i for i in itens if _norm(i[0].pergunta) == a]
    candidatos = exatos or [i for i in itens if a in _norm(i[0].pergunta)]
    if len(candidatos) == 1:
        return candidatos[0]
    opcoes = "; ".join(f"'{e.pergunta}'" for e, _ in (candidatos or itens))
    if not candidatos:
        raise SigaaError(f"Enquete '{alvo}' não encontrada. Enquetes: {opcoes or '(nenhuma)'}")
    raise SigaaError(f"Enquete '{alvo}' é ambígua; especifique uma destas: {opcoes}")


def interpretar_resultado_voto(html: str) -> dict[str, Any]:
    """Resposta do POST de voto: ``confirmado`` True (sucesso), False (erro) ou None."""
    soup = soup_of(html)
    erros = [t for li in soup.select("ul.erros li") if (t := clean(li.get_text(" ")))]
    msgs = extract_messages(soup)
    if any(re.search(r"sucesso|registrad|computad", m, re.IGNORECASE) for m in msgs) and not erros:
        return {"confirmado": True, "mensagens": msgs}
    if erros:
        return {"confirmado": False, "mensagens": erros}
    return {"confirmado": None, "mensagens": msgs}


# --------------------------------------------------------------------------- navegação


async def _abrir(
    nav: Navegador, turma: str, item_menu: str, periodo: str | None = None
) -> httpx.Response:
    pagina = await nav.abrir_turma(turma, periodo)
    return await nav.clicar(pagina, item_menu)


async def dados_questionarios(
    client: Any, turma: str, periodo: str | None = None
) -> dict[str, Any]:
    """Só a listagem: nenhum link de questionário é clicado."""
    async with client.navegar() as nav:
        lista = await _abrir(nav, turma, "Questionários", periodo)
    soup = soup_of(lista.text)
    itens = _iter_questionarios(soup, datetime.now(FUSO_SIGAA))
    return {
        "turma": turma,
        "questionarios": to_dict([q for q, _ in itens]),
        "mensagens": extract_messages(soup),
    }


async def dados_enquetes(client: Any, turma: str, periodo: str | None = None) -> dict[str, Any]:
    """Listagem; abre a tela de resultado (só leitura) das enquetes que têm esse link."""
    async with client.navegar() as nav:
        lista = await _abrir(nav, turma, "Enquetes", periodo)
        soup = soup_of(lista.text)
        itens = _iter_enquetes(soup, datetime.now(FUSO_SIGAA))
        for e, tr in itens:
            link = next(
                (
                    a
                    for r, a in _links_jsf(tr)
                    if _ACAO_RESULTADO.search(r) and not _ACAO_VOTAR.search(r)
                ),
                None,
            )
            if link is not None:
                e.resultado = parse_resultado_enquete((await nav.clicar_link(lista, link)).text)
    return {
        "turma": turma,
        "enquetes": to_dict([e for e, _ in itens]),
        "mensagens": extract_messages(soup),
    }


def _montar_voto(pagina: httpx.Response, form: FormularioVoto, valor: str) -> jsf.FormSubmission:
    tag = jsf.find_form(soup_of(pagina.text), form.form_id)
    data = jsf.form_fields(tag)
    data[form.campo] = valor
    if form.botao:
        data[form.botao[0]] = form.botao[1]
    if form.link_acao:
        data.update(form.link_acao)
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def listar_questionarios(
    turma: str, periodo: str | None = None, atualizar: bool = False
) -> Any:
    """Questionários da turma virtual (menu Atividades > Questionários), só a listagem.

    Para cada questionário: título, período (inicio/fim em ISO 8601 com fuso de Rondônia
    e o texto original), se está aberto agora, se já foi respondido (quando a listagem
    permite saber), nota/situação se exibidas, ações disponíveis na linha (ex.: botão de
    responder) e demais colunas em "outros" (ex.: tentativas, tempo limite). Nenhum
    questionário é aberto ou iniciado (iniciar pode consumir uma tentativa).

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f():
        return await dados_questionarios(get_client(), turma, periodo)

    return await cached(chave_turma("questionarios", turma, periodo), f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def listar_enquetes(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Enquetes da turma virtual (menu Atividades > Enquetes).

    Para cada enquete: pergunta, período (ISO 8601 + texto original), se está aberta, se o
    estudante já votou (quando dá para saber), se pode votar e o resultado (opção, votos,
    percentual) quando o SIGAA o exibe. Não vota: para votar use votar_enquete.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f():
        return await dados_enquetes(get_client(), turma, periodo)

    return await cached(chave_turma("enquetes", turma, periodo), f, atualizar)


@ferramenta(ESCRITA)
async def votar_enquete(
    turma: str,
    enquete: str,
    opcao: str,
    periodo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Vota numa enquete da turma virtual (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: abre a tela de votação e devolve uma prévia
    (enquete, opções disponíveis, opção escolhida e problemas) e um token_confirmacao.
    Mostre a prévia ao usuário e só chame de novo com confirmar=true e o token_confirmacao
    da prévia depois que ele confirmar explicitamente; nunca confirme por conta própria. Em
    geral o voto NÃO pode ser alterado depois. Com confirmar=true, seleciona a opção, envia e
    devolve a mensagem do SIGAA. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com listar_enquetes(atualizar=true).

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        enquete: pergunta da enquete (exata ou trecho único; veja listar_enquetes).
        opcao: texto da opção (exato ou trecho único) ou o número dela (1, 2, ...).
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        lista = await _abrir(nav, turma, "Enquetes", periodo)
        itens = _iter_enquetes(soup_of(lista.text), datetime.now(FUSO_SIGAA))
        e, tr = escolher_enquete(itens, enquete)
        link = next((a for r, a in _links_jsf(tr) if _ACAO_VOTAR.search(r)), None)
        previa: dict[str, Any] = {
            "turma": turma,
            "enquete": e.pergunta,
            "inicio": e.inicio,
            "fim": e.fim,
            "aberta": e.aberta,
            "ja_votou": e.ja_votou,
            "opcao_pedida": opcao,
        }
        problemas: list[str] = []
        form = None
        pagina = None
        if link is None:
            problemas.append(
                "O SIGAA não oferece a opção de votar nesta enquete (encerrada ou já votada)."
            )
        else:
            pagina = await nav.clicar_link(lista, link)
            form = parse_formulario_voto(pagina.text)
            if form is None:
                msgs = extract_messages(pagina.text)
                previa["mensagens_sigaa"] = msgs
                problemas.append(
                    "A votação não está disponível no SIGAA"
                    + (f": {'; '.join(msgs)}" if msgs else ".")
                )
        escolhida = None
        if form is not None:
            previa["pergunta"] = form.pergunta or e.pergunta
            previa["opcoes"] = [o[1] for o in form.opcoes]
            try:
                escolhida = escolher_opcao(form, opcao)
                previa["opcao_escolhida"] = escolhida[1]
            except SigaaError as ex:
                problemas.append(str(ex))

        async def executar() -> dict[str, Any]:
            assert form is not None and pagina is not None and escolhida is not None
            resp = await nav.enviar(_montar_voto(pagina, form, escolhida[0]))
            return interpretar_resultado_voto(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turma": turma,
                "periodo": periodo,
                "enquete": e.pergunta,
                "opcao": escolhida[0] if escolhida else None,
            },
            executar=executar,
            aviso=(
                "NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
                "explícita; só então chame votar_enquete de novo com confirmar=true. "
                "Em geral o voto não pode ser alterado depois."
            ),
            consulta="listar_enquetes(atualizar=true)",
            cache_prefixo="enquetes:",
            chave="votado",
            recusa="O SIGAA recusou o voto",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; confira com "
                "listar_enquetes(atualizar=true) se o voto foi registrado."
            ),
        )


# --------------------------------------------------------------------------- responder questionário
#
# Modelado a partir dos JSPs do AVA do SIGAA (``ava/QuestionarioTurma/listarDiscente.jsp``,
# ``visualizarQuestionario.jsp`` e ``formResponderQuestionario.jsp``) e do bean
# ``QuestionarioTurmaMBean``; nunca visto no SIGAA da UNIR (a conta não tinha questionários).
#
# 1. Listagem: ícone "Responder" (só dentro do período) -> ``iniciarResponderQuestionario``,
#    que só LÊ (tentativas, resposta em andamento) e mostra a tela de instruções
#    (``visualizarQuestionario.jsp``): "Inicia em ... e finaliza em ...", "Este questionário
#    permite N tentativa(s) e você ainda tem M tentativa(s) restante(s).", botões
#    "Acessar Questionário", "<< Voltar aos Questionários" e "Visualizar Resultado".
# 2. "Acessar Questionário" (``responderQuestionario``) CONTA A TENTATIVA e abre o formulário
#    (``form#form``, ``table#form:dataTableQuestionario``; por questão ``span.pergunta``
#    "N. título" + ``span.descricaoPergunta`` e um campo ``form:dataTableQuestionario:<i>:``
#    ``unicaEscolha`` (radios), ``multiplaEscolha`` (checkboxes), ``respostaVf`` (radios
#    true/false), ``respostaDissertativaLimiteCaracteres`` (textarea) ou ``respostaNumerica``;
#    cronômetro em ``var tempoRestante = <segundos>``). Questões e alternativas podem vir
#    embaralhadas. No modo "uma questão por vez" há "Próxima Questão >>" até a última.
# 3. "Enviar" (``submeterRespostas``) exige todas as questões respondidas e devolve
#    "Suas respostas foram enviadas com sucesso!".

#: Máximo de páginas percorridas no modo "uma questão por vez".
LIMITE_QUESTOES = 100

_TIPOS_CAMPO = (
    ("unicaEscolha", "unica_escolha"),
    ("multiplaEscolha", "multipla_escolha"),
    ("respostaVf", "verdadeiro_falso"),
    ("respostaDissertativa", "dissertativa"),
    ("respostaNumerica", "numerica"),
)
_VERDADEIRO = {"v", "verdadeiro", "verdadeira", "true", "sim"}
_FALSO = {"f", "falso", "falsa", "false", "nao"}
_LETRA_RE = re.compile(r"^\(?([a-z])\s*[).]?$")
_CHAVE_NUMERO_RE = re.compile(r"^(?:questao\s*|q\s*)?(\d+)\s*[.)]?$")
_NUMERICA_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")
_PERGUNTA_RE = re.compile(r"^(\d+)\s*\.\s*(.*)$", re.DOTALL)
_LETRAS = "abcdefghijklmnopqrstuvwxyz"
#: ícone da listagem que abre a tela de instruções (``title="Responder"``)
_ICONE_RESPONDER = re.compile(r"^responder", re.IGNORECASE)


@dataclass
class IntroQuestionario:
    """Tela de instruções (antes de "Acessar Questionário"); nada foi iniciado ainda."""

    periodo_texto: str | None = None
    tentativas_permitidas: int | None = None
    tentativas_restantes: int | None = None
    tentativa_em_andamento: bool = False
    pode_responder: bool = True
    regra_nota: str | None = None
    descricao: str | None = None
    mensagens: list[str] = field(default_factory=list)
    form_id: str | None = field(default=None, repr=False)
    action: str | None = field(default=None, repr=False)
    botao_acessar: tuple[str, str] | None = field(default=None, repr=False)


@dataclass
class Questao:
    numero: int
    titulo: str
    enunciado: str | None
    tipo: str  # unica_escolha | multipla_escolha | verdadeiro_falso | dissertativa | numerica
    alternativas: list[str] = field(default_factory=list)
    limite: str | None = None  # ex.: "500 caracteres", "100 palavras"
    campo: str = field(default="", repr=False)
    valores: list[str] = field(default_factory=list, repr=False)  # values das alternativas


@dataclass
class FormularioQuestionario:
    form_id: str
    action: str
    questoes: list[Questao]
    botoes: dict[str, tuple[str, str]]  # enviar|proxima|anterior|ultima|sair -> (name, value)
    tempo_restante: int | None = None  # segundos

    @property
    def uma_por_vez(self) -> bool:
        return any(b in self.botoes for b in ("proxima", "anterior", "ultima"))


class RespostasNaoCasam(SigaaError):
    """As respostas não correspondem às questões: nada foi enviado (tentativa iniciada)."""

    def __init__(self, problemas: list[str], questoes: list[Questao], tempo: int | None):
        super().__init__("As respostas não correspondem às questões; NADA foi enviado.")
        self.problemas = problemas
        self.questoes = questoes
        self.tempo_restante = tempo


def _botao_por_valor(form: Tag, padrao: str) -> tuple[str, str] | None:
    rx = re.compile(padrao, re.IGNORECASE)
    for b in form.find_all("input", attrs={"type": re.compile("submit", re.IGNORECASE)}):
        if b.get("name") and rx.search(clean(b.get("value"))):
            return b["name"], b.get("value", "")
    return None


def parse_intro_questionario(html: str) -> IntroQuestionario:
    """Tela "Questionário" com as instruções e o botão "Acessar Questionário"."""
    soup = soup_of(html)
    raiz = soup.select_one("#conteudo") or soup
    texto = clean(raiz.get_text(" "))
    intro = IntroQuestionario(mensagens=extract_messages(soup))
    if m := re.search(r"Inicia em .+? e finaliza em .+?\d+\s*h\s*\d+", texto):
        intro.periodo_texto = m.group(0)
    m = re.search(
        r"permite\s+(\d+)\s+tentativa\(s\)\s+e\s+voc[êe]\s+ainda\s+tem\s+(-?\d+)\s+tentativa",
        texto,
        re.IGNORECASE,
    )
    if m:
        intro.tentativas_permitidas, intro.tentativas_restantes = int(m[1]), int(m[2])
    intro.tentativa_em_andamento = bool(
        re.search(r"iniciou uma resposta mas n[ãa]o a finalizou", texto, re.IGNORECASE)
    )
    if re.search(r"n[ãa]o pode responder este question[áa]rio", texto, re.IGNORECASE):
        intro.pode_responder = False
    for regra, rx in (
        ("nota da última tentativa", r"[úu]ltima tentativa"),
        ("nota da melhor tentativa", r"melhor tentativa"),
        ("média das tentativas", r"m[ée]dia de suas tentativas"),
    ):
        if re.search(r"configurado para que a nota.*?" + rx, texto, re.IGNORECASE):
            intro.regra_nota = regra
            break
    for form in soup.find_all("form"):
        if botao := _botao_por_valor(form, r"^acessar question"):
            intro.botao_acessar = botao
            intro.form_id = form.get("id") or form.get("name")
            intro.action = form.get("action") or ""
            caixa = form.find("div", style=re.compile(r"border:\s*1px solid #CCC", re.IGNORECASE))
            if caixa is not None:
                intro.descricao = clean_multiline(caixa) or None
            break
    return intro


def _rotulo_opcao(form: Tag, inp: Tag) -> str:
    label = form.find("label", attrs={"for": inp.get("id")}) if inp.get("id") else None
    texto = clean(label.get_text(" ")) if label is not None else ""
    if not texto and inp.parent is not None:
        texto = clean(inp.parent.get_text(" "))
    return texto or inp.get("value", "")


def _tipo_do_campo(nome: str, tag: Tag) -> str:
    sufixo = nome.rsplit(":", 1)[-1]
    for chave, tipo in _TIPOS_CAMPO:
        if sufixo.startswith(chave):
            return tipo
    if tag.name == "textarea":
        return "dissertativa"
    typ = (tag.get("type") or "text").casefold()
    return {"radio": "unica_escolha", "checkbox": "multipla_escolha", "text": "numerica"}.get(
        typ, "desconhecido"
    )


def _limite(celula: Tag) -> str | None:
    alvo = celula.find(id=re.compile(r"limiteCampoCaracteres$"))
    if alvo is None or not clean(alvo.get_text()).isdigit():
        return None
    pai = alvo.find_parent(["p", "span", "div", "td"]) or celula
    unidade = "palavras" if "palavra" in pai.get_text(" ").casefold() else "caracteres"
    return f"{clean(alvo.get_text())} {unidade}"


def parse_formulario_questionario(html: str) -> FormularioQuestionario | None:
    """Formulário de respostas (``table[id$=dataTableQuestionario]``); ``None`` se ausente."""
    soup = soup_of(html)
    tabela = soup.find("table", id=re.compile(r"dataTableQuestionario$"))
    form = tabela.find_parent("form") if tabela is not None else None
    if tabela is None or form is None:
        return None
    questoes: list[Questao] = []
    for i, span in enumerate(tabela.select("span.pergunta")):
        celula = span.find_parent("td") or span.parent
        m = _PERGUNTA_RE.match(clean(span.get_text(" ")))
        numero, titulo = (int(m[1]), clean(m[2])) if m else (i + 1, clean(span.get_text(" ")))
        desc = celula.select_one(".descricaoPergunta")
        campos = [
            t
            for t in celula.find_all(["input", "textarea"])
            if "dataTableQuestionario" in (t.get("name") or "") and not t.has_attr("disabled")
        ]
        if not campos:
            continue
        nome = campos[0]["name"]
        tipo = _tipo_do_campo(nome, campos[0])
        opcoes = [
            t for t in campos if t.get("name") == nome and t.get("type") in {"radio", "checkbox"}
        ]
        questoes.append(
            Questao(
                numero=numero,
                titulo=titulo,
                enunciado=(clean_multiline(desc) or None) if desc is not None else None,
                tipo=tipo,
                alternativas=[_rotulo_opcao(form, o) for o in opcoes],
                limite=_limite(celula) if tipo == "dissertativa" else None,
                campo=nome,
                valores=[o.get("value", "") for o in opcoes],
            )
        )
    botoes = {}
    for chave, rx in (
        ("enviar", r"^enviar$"),
        ("proxima", r"^pr[óo]xima"),
        ("anterior", r"anterior"),
        ("ultima", r"^[úu]ltima quest"),
        ("sair", r"^sair"),
    ):
        if b := _botao_por_valor(form, rx):
            botoes[chave] = b
    tempo = re.search(r"var\s+tempoRestante\s*=\s*(-?\d+)", html)
    return FormularioQuestionario(
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        questoes=questoes,
        botoes=botoes,
        tempo_restante=int(tempo[1]) if tempo else None,
    )


#: Normaliza para comparar questões e alternativas: sem acento, sem caixa, espaços simples.
_n = normalizar


def _texto_questao(q: Questao) -> str:
    return _n(f"{q.titulo} {q.enunciado or ''}")


def _refere(q: Questao, chave: str) -> str | None:
    """Como ``chave`` se refere a ``q``: "numero", "exata", "trecho" ou ``None``."""
    k = _n(chave)
    if m := _CHAVE_NUMERO_RE.match(k):
        return "numero" if int(m[1]) == q.numero else None
    if k in {_n(q.titulo), _n(q.enunciado), _texto_questao(q)}:
        return "exata"
    return "trecho" if k and k in _texto_questao(q) else None


def _questao_da_chave(questoes: list[Questao], chave: str) -> tuple[int | None, str | None]:
    refs = [(i, _refere(q, chave)) for i, q in enumerate(questoes)]
    for tipo in ("numero", "exata", "trecho"):
        achadas = [i for i, r in refs if r == tipo]
        if len(achadas) == 1:
            return achadas[0], None
        if len(achadas) > 1:
            nums = ", ".join(str(questoes[i].numero) for i in achadas)
            return None, f"'{chave}' corresponde a mais de uma questão ({nums}); seja específico."
    return None, f"'{chave}' não corresponde a nenhuma questão."


def _alternativa(q: Questao, resposta: str) -> tuple[str | None, str | None]:
    alvo = _n(resposta)
    exatas = [i for i, a in enumerate(q.alternativas) if _n(a) == alvo]
    if len(exatas) == 1:
        return q.valores[exatas[0]], None
    if m := _LETRA_RE.match(alvo):
        i = ord(m[1]) - ord("a")
        if 0 <= i < len(q.valores):
            return q.valores[i], None
    parciais = [i for i, a in enumerate(q.alternativas) if alvo and alvo in _n(a)]
    if len(parciais) == 1:
        return q.valores[parciais[0]], None
    tipo = "ambígua" if parciais or exatas else "não encontrada"
    return None, f"Questão {q.numero}: alternativa '{resposta}' {tipo}."


def _lista(valor: str | list[str]) -> list[str]:
    if isinstance(valor, list):
        return [str(v) for v in valor if str(v).strip()]
    partes = [p for p in re.split(r"\s*;\s*", str(valor)) if p.strip()]
    if len(partes) == 1 and re.fullmatch(r"[a-zA-Z](\s*,\s*[a-zA-Z])+", partes[0].strip()):
        partes = re.split(r"\s*,\s*", partes[0].strip())
    return partes


def valores_da_resposta(q: Questao, valor: str | list[str]) -> tuple[list[str], list[str]]:
    """Valores a enviar no campo da questão e problemas (resposta incompatível com o tipo)."""
    if q.tipo == "multipla_escolha":
        escolhidas: list[str] = []
        problemas: list[str] = []
        for parte in _lista(valor):
            v, p = _alternativa(q, parte)
            if p:
                problemas.append(p)
            elif v is not None and v not in escolhidas:
                escolhidas.append(v)
        if not escolhidas and not problemas:
            problemas.append(f"Questão {q.numero}: escolha ao menos uma alternativa.")
        return escolhidas, problemas
    if isinstance(valor, list):
        if len(valor) != 1:
            return [], [f"Questão {q.numero}: informe uma única resposta."]
        valor = valor[0]
    texto = str(valor).strip()
    if q.tipo == "unica_escolha":
        v, p = _alternativa(q, texto)
        return ([v] if v is not None else []), ([p] if p else [])
    if q.tipo == "verdadeiro_falso":
        k = _n(texto)
        if k in _VERDADEIRO:
            return ["true"], []
        if k in _FALSO:
            return ["false"], []
        return [], [f"Questão {q.numero}: responda Verdadeiro ou Falso (V/F)."]
    if q.tipo == "numerica":
        if _NUMERICA_RE.match(texto):
            return [texto], []
        return [], [f"Questão {q.numero}: a resposta deve ser um número."]
    if q.tipo == "dissertativa":
        if not texto:
            return [], [f"Questão {q.numero}: a resposta dissertativa está vazia."]
        if q.limite:
            n, unidade = q.limite.split(" ", 1)
            tamanho = len(texto.split()) if unidade == "palavras" else len(texto)
            if tamanho > int(n):
                return [], [f"Questão {q.numero}: passa do limite de {q.limite} ({tamanho})."]
        return [texto], []
    return [], [f"Questão {q.numero}: tipo de questão não suportado."]


def casar_respostas(
    questoes: list[Questao], respostas: dict[str, str | list[str]]
) -> tuple[dict[int, list[str]], list[str]]:
    """Casa cada chave (número ou enunciado) com uma questão e cada valor com o campo dela.

    Devolve ``{índice da questão: valores}`` e a lista de problemas. Qualquer problema
    (chave sem questão ou ambígua, duas chaves para a mesma questão, alternativa
    inexistente, questão sem resposta) impede o envio.
    """
    preenchimento: dict[int, list[str]] = {}
    chaves: dict[int, str] = {}
    problemas: list[str] = []
    for chave, valor in respostas.items():
        i, p = _questao_da_chave(questoes, chave)
        if i is None:
            problemas.append(str(p))
            continue
        if i in chaves:
            problemas.append(
                f"Questão {questoes[i].numero} recebeu duas respostas ('{chaves[i]}' e '{chave}')."
            )
            continue
        chaves[i] = chave
        valores, probs = valores_da_resposta(questoes[i], valor)
        problemas.extend(probs)
        if not probs:
            preenchimento[i] = valores
    faltando = [str(q.numero) for i, q in enumerate(questoes) if i not in chaves]
    if faltando:
        problemas.append(
            "Sem resposta para a(s) questão(ões) "
            + ", ".join(faltando)
            + " (o SIGAA exige todas respondidas)."
        )
    return preenchimento, problemas


def validar_respostas(respostas: Any) -> list[str]:
    """Formato das respostas, conferido antes de qualquer acesso ao questionário."""
    if not isinstance(respostas, dict) or not respostas:
        return ["Informe as respostas: {número ou enunciado da questão: resposta}."]
    problemas = []
    for chave, valor in respostas.items():
        if not str(chave).strip():
            problemas.append("Há uma resposta sem a identificação da questão.")
        vazio = (
            not [v for v in valor if str(v).strip()]
            if isinstance(valor, list)
            else not str(valor).strip()
        )
        if vazio:
            problemas.append(f"A resposta da questão '{chave}' está vazia.")
    return problemas


class CamposRepetidos(dict):
    """Campos do POST com nomes repetidos (checkboxes marcados na múltipla escolha).

    ``FormSubmission.data`` é um ``dict`` e o cliente monta o corpo com ``data.items()``;
    os pares de ``extras`` entram no corpo sem mudar o núcleo (sugestão: o núcleo aceitar
    listas de valores).
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.extras: list[tuple[str, str]] = []

    def items(self):  # type: ignore[override]
        return list(super().items()) + list(self.extras)


def montar_respostas(
    pagina: httpx.Response,
    form: FormularioQuestionario,
    preenchimento: dict[int, list[str]],
    botao: str,
) -> jsf.FormSubmission:
    """POST do formulário com as respostas de ``preenchimento`` e o botão ``botao``."""
    tag = jsf.find_form(soup_of(pagina.text), form.form_id)
    data = CamposRepetidos(jsf.form_fields(tag))
    for q in form.questoes:  # descarta o que veio marcado/preenchido na página
        data.pop(q.campo, None)
    for i, valores in preenchimento.items():
        q = form.questoes[i]
        if valores:
            data[q.campo] = valores[0]
            data.extras.extend((q.campo, v) for v in valores[1:])
    name, value = form.botoes[botao]
    data[name] = value
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)


def questao_para_usuario(q: Questao) -> dict[str, Any]:
    return {
        "numero": q.numero,
        "titulo": q.titulo,
        "enunciado": q.enunciado,
        "tipo": q.tipo,
        "alternativas": [
            f"{_LETRAS[i]}) {a}" if i < len(_LETRAS) else a for i, a in enumerate(q.alternativas)
        ],
        "limite": q.limite,
    }


def _preenchimento_da_pagina(
    form: FormularioQuestionario, respostas: dict[str, str | list[str]]
) -> dict[int, list[str]]:
    """Modo "uma questão por vez": preenche a(s) questão(ões) da página com a chave que se
    refere só a ela (a conferência completa é feita no fim, antes de "Enviar")."""
    out: dict[int, list[str]] = {}
    for i, q in enumerate(form.questoes):
        chaves = [k for k in respostas if _refere(q, k)]
        if len(chaves) == 1:
            valores, probs = valores_da_resposta(q, respostas[chaves[0]])
            if not probs:
                out[i] = valores
    return out


async def _enviar_respostas(
    nav: Navegador,
    pagina_intro: httpx.Response,
    intro: IntroQuestionario,
    respostas: dict[str, str | list[str]],
) -> dict[str, Any]:
    """INICIA a tentativa ("Acessar Questionário"), confere as respostas e envia."""
    assert intro.botao_acessar is not None and intro.form_id
    tag = jsf.find_form(soup_of(pagina_intro.text), intro.form_id)
    dados = jsf.form_fields(tag)
    dados[intro.botao_acessar[0]] = intro.botao_acessar[1]
    pagina = await nav.enviar(
        jsf.FormSubmission(url=urljoin(str(pagina_intro.url), intro.action or ""), data=dados)
    )
    form = parse_formulario_questionario(pagina.text)
    if form is None or not form.questoes:
        tipos = mensagens_por_tipo(pagina.text)
        msgs = tipos["erros"] + tipos["avisos"]
        return {"confirmado": False, "mensagens": msgs or ["O SIGAA não abriu o questionário."]}
    if form.tempo_restante is not None and form.tempo_restante <= 0:
        raise RespostasNaoCasam(
            ["O tempo desta tentativa acabou; o SIGAA não aceitaria o envio."],
            form.questoes,
            form.tempo_restante,
        )
    if not form.uma_por_vez:
        preenchimento, problemas = casar_respostas(form.questoes, respostas)
        if problemas or "enviar" not in form.botoes:
            raise RespostasNaoCasam(
                problemas or ["Botão 'Enviar' não encontrado."], form.questoes, form.tempo_restante
            )
        final = await nav.enviar(montar_respostas(pagina, form, preenchimento, "enviar"))
        return resultado_operacao(final.text)
    # uma questão por vez: avança preenchendo; só envia se tudo casar no fim
    vistas: list[Questao] = []
    usadas: dict[int, list[str]] = {}
    preench: dict[int, list[str]] = {}
    for _ in range(LIMITE_QUESTOES):
        preench = _preenchimento_da_pagina(form, respostas)
        usadas.update({len(vistas) + i: v for i, v in preench.items()})
        vistas.extend(form.questoes)
        if "proxima" not in form.botoes:
            break
        pagina = await nav.enviar(montar_respostas(pagina, form, preench, "proxima"))
        proximo = parse_formulario_questionario(pagina.text)
        if proximo is None or not proximo.questoes:
            raise SigaaError("O SIGAA não mostrou a próxima questão; nada foi enviado.")
        form = proximo
    else:
        raise SigaaError("Questionário com questões demais; nada foi enviado.")
    esperado, problemas = casar_respostas(vistas, respostas)
    if not problemas and esperado != usadas:
        problemas.append("Alguma resposta corresponde a mais de uma questão; seja específico.")
    if problemas or "enviar" not in form.botoes:
        raise RespostasNaoCasam(
            problemas or ["Botão 'Enviar' não encontrado."], vistas, form.tempo_restante
        )
    final = await nav.enviar(montar_respostas(pagina, form, preench, "enviar"))
    return resultado_operacao(final.text)


def escolher_questionario(
    itens: list[tuple[Questionario, Tag]], alvo: str
) -> tuple[Questionario, Tag]:
    """Questionário pelo título: exato (sem caixa/espaços) ou trecho único."""
    a = _norm(alvo)
    if not a:
        raise SigaaError("Informe o título (ou parte dele) do questionário.")
    exatos = [i for i in itens if _norm(i[0].titulo) == a]
    candidatos = exatos or [i for i in itens if a in _norm(i[0].titulo)]
    if len(candidatos) == 1:
        return candidatos[0]
    nomes = "; ".join(f"'{q.titulo}'" for q, _ in (candidatos or itens))
    if not candidatos:
        raise SigaaError(
            f"Questionário '{alvo}' não encontrado. Questionários: {nomes or '(nenhum)'}"
        )
    raise SigaaError(f"Questionário '{alvo}' é ambíguo; especifique um destes: {nomes}")


AVISO_RESPONDER = (
    "NADA foi enviado e NENHUMA tentativa foi iniciada. ATENÇÃO: confirmar vai INICIAR uma "
    "tentativa (ela passa a contar e o cronômetro do questionário, se houver, começa), ler "
    "as questões, conferir se cada resposta casa com uma questão e, se tudo casar, ENVIAR e "
    "FINALIZAR a tentativa. Se algo não casar, nada é enviado, mas a tentativa fica "
    "iniciada: o retorno traz as questões para refazer as respostas, e chamar de novo "
    "(nova prévia e nova confirmação) enquanto houver tempo continua a mesma tentativa. O "
    "SIGAA pode embaralhar questões e alternativas: identifique questões pelo enunciado e "
    "alternativas pelo texto (número/letra valem para a ordem exibida no momento do envio). "
    "Mostre esta prévia ao usuário e só confirme após confirmação explícita dele."
)
AVISO_NAO_CASAM = (
    "A tentativa foi INICIADA, mas nada foi enviado. Refaça as respostas com base nas "
    "questões acima e chame de novo (nova prévia e confirmação explícita do usuário) "
    "enquanto houver tempo; a mesma tentativa é retomada."
)


@ferramenta(ESCRITA)
async def responder_questionario(
    turma: str,
    questionario: str,
    respostas: dict[str, str | list[str]],
    periodo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Responde e envia um questionário da turma virtual (AÇÃO DE ESCRITA, consome tentativa).

    Sem confirmar=true NADA é enviado nem iniciado: devolve uma prévia com o que o SIGAA
    mostra antes de começar (período, tentativas permitidas/restantes, se há tentativa em
    andamento, regra da nota), as respostas que serão enviadas e um token_confirmacao. As
    questões só ficam visíveis depois de iniciar a tentativa. Com confirmar=true e o
    token_confirmacao da prévia: INICIA a tentativa, lê as questões, confere as respostas e,
    se TODAS casarem, envia e finaliza; se não casarem, não envia e devolve as questões (a
    tentativa fica iniciada). Mostre a prévia ao usuário e só confirme após confirmação
    explícita; nunca confirme por conta própria. Se a resposta trouxer resultado_incerto,
    NÃO repita: confira com listar_questionarios(atualizar=true).

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        questionario: título do questionário (exato ou trecho único; veja listar_questionarios).
        respostas: questão -> resposta. A chave é o enunciado/título da questão (ou trecho
            único dele) ou o número ("1", "Questão 2"). A resposta: texto ou letra ("a",
            "b"...) da alternativa; lista de alternativas (ou "a; c") na múltipla escolha;
            "V"/"F" (Verdadeiro/Falso); texto livre na dissertativa; número na numérica.
            Todas as questões precisam de resposta.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    problemas = validar_respostas(respostas)
    async with get_client().navegar() as nav:
        lista = await _abrir(nav, turma, "Questionários", periodo)
        q, tr = escolher_questionario(
            _iter_questionarios(soup_of(lista.text), datetime.now(FUSO_SIGAA)), questionario
        )
        previa: dict[str, Any] = {
            "turma": turma,
            "questionario": q.titulo,
            "inicio": q.inicio,
            "fim": q.fim,
            "aberto": q.aberto,
            "respostas_a_enviar": [{"questao": k, "resposta": v} for k, v in respostas.items()]
            if isinstance(respostas, dict)
            else [],
            "tempo_limite": "só é exibido depois de iniciar a tentativa (cronômetro)",
        }
        link = next((a for r, a in _links_jsf(tr) if _ICONE_RESPONDER.match(r)), None)
        intro: IntroQuestionario | None = None
        pagina_intro: httpx.Response | None = None
        if link is None:
            problemas.append(
                "O SIGAA não oferece 'Responder' para este questionário (fora do período)."
            )
        else:
            # tela de instruções: só leitura (a tentativa só conta em "Acessar Questionário")
            pagina_intro = await nav.clicar_link(lista, link)
            intro = parse_intro_questionario(pagina_intro.text)
            dados_intro = to_dict(intro)
            for interno in ("form_id", "action", "botao_acessar"):
                dados_intro.pop(interno, None)
            previa.update(dados_intro)
            msgs = "; ".join(intro.mensagens)
            if intro.botao_acessar is None:
                problemas.append(
                    "O SIGAA não oferece 'Acessar Questionário'" + (f": {msgs}" if msgs else ".")
                )
            elif not intro.pode_responder or intro.tentativas_restantes == 0:
                problemas.append(
                    "O SIGAA informa que você não pode responder este questionário"
                    + (f": {msgs}" if msgs else " (sem tentativas restantes ou fora do prazo).")
                )

        async def executar() -> dict[str, Any]:
            assert pagina_intro is not None and intro is not None
            try:
                return await _enviar_respostas(nav, pagina_intro, intro, respostas)
            except RespostasNaoCasam as e:  # tentativa iniciada, nada enviado
                return {
                    "erro": str(e),
                    "tentativa_iniciada": True,
                    "problemas": e.problemas,
                    "questoes": [questao_para_usuario(x) for x in e.questoes],
                    "tempo_restante_segundos": e.tempo_restante,
                    "aviso": AVISO_NAO_CASAM,
                }

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turma": turma,
                "periodo": periodo,
                "questionario": q.titulo,
                "respostas": respostas if isinstance(respostas, dict) else None,
            },
            executar=executar,
            aviso=AVISO_RESPONDER,
            consulta=f"listar_questionarios(turma='{turma}', atualizar=true)",
            cache_prefixo="questionarios:",
            chave="enviado",
            recusa="O SIGAA recusou as respostas",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; confira no SIGAA (ícone "
                "'Visualizar resposta submetida') ou com listar_questionarios(atualizar=true) "
                "se as respostas foram registradas antes de tentar de novo."
            ),
        )
