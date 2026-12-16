"""Plano de matrículas: adicionar e remover turmas (AÇÃO DE ESCRITA).

Mapeamento em ``docs/features/plano_matriculas_escrita.md``. "Meu Plano de Matrículas"
(``plano_matricula/plano.jsf``, lido por ``matricula.plano_matriculas``) é só um RELATÓRIO:
o único botão da página, "Cancelar" (``planoMatriculaBean.cancelar``), encerra a operação e
volta ao portal, sem alterar nada. Os itens do plano são as solicitações de matrícula, que o
SIGAA só deixa mudar pela matrícula on-line, durante o período de matrícula:

1. portal > Ensino > Matrícula On-Line > "Realizar Matrícula" (link ``jsfcljs``): fora do
   período o SIGAA volta ao portal com "Ops! Não está no período oficial de matrículas
   on-line..."; no período abre as instruções (``instrucoes_regular.jsp``, ``form#form`` com o
   botão "Iniciar seleção de turmas" e, às vezes, o checkbox de ciência do regulamento);
2. "Iniciar seleção de turmas" → "Turmas selecionadas" (``turmas_selecionadas.jsp``: link
   ``title="Remover turma"`` por linha, "Turmas já Matriculadas" com ``title="Remover Turma
   Matriculada"``, links "Ver as turmas da estr. curricular", "Ver equivalentes a estr.
   curricular" e "Confirmar matrículas") ou direto a lista de turmas do currículo
   (``table#lista-turmas-curriculo``: ``tr.disciplina`` + linhas com ``input[name=
   selecaoTurmas]`` = id da turma e o link "Adicionar turmas selecionadas");
3. adicionar/remover mudam só a seleção da SESSÃO; nada é gravado até "Confirmar
   matrículas" → resumo com "Confirme Seus Dados" (senha e, às vezes, data de nascimento ou
   CPF) → botão "Confirmar Matrículas" (``confirmarSubmissaoSolicitacao``), que grava as
   solicitações e mostra ``div.alert-success`` "Confirmação da solicitação de matrícula" com
   o número da solicitação.

A prévia só LÊ: o plano (``matricula.parse_plano``) e o clique em "Realizar Matrícula" (para
saber se o período está aberto). Tudo o que muda a seleção acontece dentro de ``executar``.
O SIGAA de graduação não tem prioridade/ordem entre os itens do plano: não há ferramenta para
isso. A senha vem da configuração do servidor (``SIGAA_SENHA``) e nunca é exibida.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, acao_escrita, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import matricula
from sigaa_mcp.features.foto_perfil import normalizar_cpf, normalizar_data
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    mensagens_por_tipo,
    normalizar,
    normalizar_periodo,
    resultado_operacao,
    soup_of,
    valor_ou_none,
)

#: Item do submenu "Matrícula On-Line" que abre a matrícula (instruções ou "fora do período").
ITEM_REALIZAR = "Realizar Matrícula"
#: Quantas vezes o resumo é reaberto se "Confirme Seus Dados" pedir um dado não informado.
TENTATIVAS = 3
#: Links do cabeçalho da matrícula on-line com listas de turmas para adicionar (em ordem).
LINKS_OFERTA = ("Ver as turmas da estr. curricular", "Ver equivalentes a estr. curricular")
LINK_SELECIONADAS = "Ver as turmas selecionadas"
#: Seções do plano que a matrícula on-line não altera.
SECOES_FIXAS = ("ensino individual", "ferias")
#: Situações em que o item já não vale (nada a remover; pode ser solicitado de novo).
_INATIVAS_RE = re.compile(r"^(indeferid|negad|cancelad|excluid|removid|trancad|desist)")
_MATRICULADA_RE = re.compile(r"^matriculad|em espera", re.IGNORECASE)
_CODIGO_RE = re.compile(r"\b([A-Z]{2,8}\d{2,6}[A-Z]?)\b")
_TURMA_RE = re.compile(r"\bturma\s*:?\s*([A-Z0-9]{1,4})\b", re.IGNORECASE)
_TURMA_FIM_RE = re.compile(r"[-/,]\s*([0-9]{1,3}[A-Z]?)\s*$", re.IGNORECASE)
_INDICE_RE = re.compile(r"^(?:#|item\s*)?(\d{1,3})$", re.IGNORECASE)
_DATA_RE = re.compile(r"\d{2}/\d{2}/\d{4}")
_NUMERO_RE = re.compile(r"N\s*[°ºo.]\s*([\d./-]+)", re.IGNORECASE)
_ON_LINE_RE = re.compile(r"matr[ií]cula on-?line\s+(\d{4}\s*[./]\s*\d)", re.IGNORECASE)

AVISO_PREVIA = (
    "NADA foi feito. Mostre esta prévia (item, plano atual e como ficará, avisos) ao usuário "
    "e peça confirmação explícita; só então chame {nome} de novo com confirmar=true."
)
CONSULTA = "plano_matriculas(atualizar=true)"


# --------------------------------------------------------------------------- modelos


@dataclass
class PeriodoMatricula:
    """Resposta de "Realizar Matrícula": período aberto (instruções) ou mensagem do SIGAA."""

    aberto: bool
    periodo: str | None = None  # ex.: "2027.1"
    inicio: str | None = None  # "dd/mm/aaaa"
    fim: str | None = None
    exige_ciencia_regulamento: bool = False
    mensagens: list[str] = field(default_factory=list)


@dataclass
class TurmaOfertada:
    """Linha de turma das listas "Turmas da Estr. Curricular"/"Equivalentes"."""

    id: str  # value do checkbox selecaoTurmas (interno; nunca exibido como identificador)
    codigo: str | None
    componente: str
    turma: str | None = None
    docentes: str | None = None
    horario: str | None = None
    local: str | None = None


@dataclass
class TurmaSelecionada:
    """Linha de "Turmas selecionadas" (ou "Turmas já Matriculadas") com o link Remover."""

    codigo: str | None
    componente: str | None
    turma: str | None
    matriculada: bool = False  # "Turmas já Matriculadas": remover = desistência


@dataclass
class Alvo:
    """O que o usuário digitou para identificar a turma/item."""

    texto: str
    indice: int | None = None
    codigo: str | None = None
    turma: str | None = None
    nome: str | None = None


@dataclass
class CampoConfirmacao:
    rotulo: str
    nome: str
    tipo: str  # "senha", "data_nascimento", "cpf" ou "outro"


# --------------------------------------------------------------------------- parsers (puros)


def interpretar_alvo(texto: str, aceitar_indice: bool = True) -> Alvo:
    """'3' / '#3' (índice no plano), 'DIN00001', 'DIN00001 turma 02', 'DIN00001-02' ou trecho
    do nome do componente."""
    t = clean(texto)
    if not t:
        raise SigaaError("Informe o código do componente (ex.: DIN00001), a turma ou o índice.")
    if aceitar_indice and (m := _INDICE_RE.match(t)):
        return Alvo(texto=t, indice=int(m.group(1)))
    alto = t.upper()
    if m := _CODIGO_RE.search(alto):
        codigo = m.group(1)
        resto = (alto[: m.start()] + " " + alto[m.end() :]).strip()
        turma = None
        if (mt := _TURMA_RE.search(resto)) or (mt := _TURMA_FIM_RE.search(alto[m.end() :])):
            turma = mt.group(1)
        elif re.fullmatch(r"\d{1,3}[A-Z]?", resto):
            turma = resto
        return Alvo(texto=t, codigo=codigo, turma=turma)
    turma = None
    if mt := _TURMA_RE.search(t):
        turma = mt.group(1).upper()
        t_nome = clean(t[: mt.start()] + " " + t[mt.end() :]).strip(" -/,")
    else:
        t_nome = t
    return Alvo(texto=t, nome=t_nome or None, turma=turma)


def _mesma_turma(a: str | None, b: str | None) -> bool:
    """'1' == '01' == 'Turma 01'."""
    if a is None or b is None:
        return False
    na = re.sub(r"^turma\s*", "", a.strip(), flags=re.IGNORECASE).lstrip("0").upper()
    nb = re.sub(r"^turma\s*", "", b.strip(), flags=re.IGNORECASE).lstrip("0").upper()
    return na == nb


def _casa(alvo: Alvo, codigo: str | None, componente: str | None, turma: str | None) -> bool:
    if alvo.codigo:
        if (codigo or "").upper() != alvo.codigo:
            return False
    elif alvo.nome and normalizar(alvo.nome) not in normalizar(componente or ""):
        return False
    return alvo.turma is None or _mesma_turma(alvo.turma, turma)


def resumo_item(i: int, it: matricula.ItemPlano) -> dict[str, Any]:
    """Item do plano em JSON simples, com o índice (1, 2, ...) usado para identificá-lo."""
    return {
        "indice": i,
        "secao": it.secao,
        "codigo": it.codigo,
        "componente": it.componente,
        "turma": it.turma,
        "situacao_solicitacao": it.situacao_solicitacao,
        "situacao": it.situacao,
    }


def _descrever_item(i: int, it: matricula.ItemPlano) -> str:
    sit = "/".join(s for s in (it.situacao_solicitacao, it.situacao) if s)
    turma = f" turma {it.turma}" if it.turma else ""
    return f"{i}: {it.codigo or ''}{turma} - {it.componente}" + (f" ({sit})" if sit else "")


def escolher_item_plano(
    itens: list[matricula.ItemPlano], texto: str
) -> tuple[int, matricula.ItemPlano] | None:
    """Item do plano pelo índice (1..n), código (+turma) ou trecho do nome.

    Plano vazio, índice inválido, nome sem correspondência ou mais de um candidato →
    ``SigaaError`` com as opções. Código sem correspondência → ``None`` (o plano mostra só o
    período do calendário; a turma ainda pode estar na seleção da matrícula on-line)."""
    alvo = interpretar_alvo(texto)
    opcoes = "; ".join(_descrever_item(i, it) for i, it in enumerate(itens, 1))
    if not itens:
        raise SigaaError(
            "O plano de matrículas está vazio: não há item para remover. Confira com "
            "plano_matriculas(atualizar=true)."
        )
    if alvo.indice is not None:
        if 1 <= alvo.indice <= len(itens):
            return alvo.indice, itens[alvo.indice - 1]
        raise SigaaError(f"Índice {alvo.indice} inexistente. Itens do plano: {opcoes}.")
    cands = [
        (i, it) for i, it in enumerate(itens, 1) if _casa(alvo, it.codigo, it.componente, it.turma)
    ]
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        lista = "; ".join(_descrever_item(i, it) for i, it in cands)
        raise SigaaError(
            f"'{texto}' corresponde a mais de um item do plano: {lista}. Informe o índice ou "
            "o código com a turma (ex.: DIN00001 turma 01)."
        )
    if alvo.codigo:
        return None
    raise SigaaError(f"'{texto}' não está no plano de matrículas. Itens do plano: {opcoes}.")


def parse_periodo_matricula(html: str) -> PeriodoMatricula:
    """Resposta do clique em "Realizar Matrícula".

    Instruções (botão "Iniciar seleção de turmas") = período aberto; o portal com "Ops! Não
    está no período oficial de matrículas on-line..." = fechado (mensagens do SIGAA). Outra
    página (ex.: atualização obrigatória de dados pessoais) = fechado, sem mensagem."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    form = _form_iniciar(soup)
    if form is None:
        return PeriodoMatricula(aberto=False, mensagens=msgs)
    res = PeriodoMatricula(aberto=True, mensagens=msgs)
    if (h2 := soup.find("h2")) and (m := _ON_LINE_RE.search(clean(h2.get_text(" ")))):
        res.periodo = normalizar_periodo(m.group(1))
    span = soup.select_one("span.periodo")
    datas = _DATA_RE.findall(span.get_text(" ")) if span is not None else []
    if len(datas) >= 2:
        res.inicio, res.fim = datas[0], datas[1]
    chk = form.find(
        "input", attrs={"type": "checkbox", "id": re.compile("concordancia", re.IGNORECASE)}
    )
    res.exige_ciencia_regulamento = chk is not None and not chk.has_attr("checked")
    return res


def _form_iniciar(soup: BeautifulSoup) -> Tag | None:
    for form in soup.find_all("form"):
        if jsf.botao_por_valor(form, r"^Iniciar sele"):
            return form
    return None


def _tabela_oferta(soup: BeautifulSoup) -> Tag | None:
    tabela = soup.find("table", id="lista-turmas-curriculo")
    if tabela is not None:
        return tabela
    inp = soup.find("input", attrs={"name": "selecaoTurmas"})
    return inp.find_parent("table") if inp is not None else None


def parse_turmas_ofertadas(html: str) -> list[TurmaOfertada]:
    """Turmas que podem ser marcadas (``input[name=selecaoTurmas]``) nas listas da matrícula
    on-line; o componente vem da linha ``tr.disciplina`` anterior ("* CÓDIGO - Nome")."""
    soup = soup_of(html)
    tabela = _tabela_oferta(soup)
    if tabela is None:
        return []
    out: list[TurmaOfertada] = []
    codigo, nome = None, ""
    for tr in jsf.linhas_internas(tabela):
        classes = tr.get("class") or []
        if "disciplina" in classes:
            a = tr.find("a", title=re.compile("componente", re.IGNORECASE)) or tr
            texto = clean(a.get_text(" ")).lstrip("* ").strip()
            codigo, nome, _ = matricula.separar_componente(texto)
            continue
        chk = tr.find("input", attrs={"name": "selecaoTurmas"})
        if chk is None or not chk.get("value"):
            continue
        tds = tr.find_all("td", recursive=False)
        textos = [valor_ou_none(td.get_text(" ")) for td in tds]
        i_turma = next(
            (i for i, t in enumerate(textos) if t and re.match(r"turma\b", t, re.IGNORECASE)), None
        )
        turma = docentes = horario = local = None
        if i_turma is not None:
            turma = re.sub(r"^turma\s*", "", textos[i_turma] or "", flags=re.IGNORECASE) or None
            resto = textos[i_turma + 1 :] + [None, None, None]
            docentes, horario, local = resto[0], resto[1], resto[2]
        out.append(
            TurmaOfertada(
                id=chk["value"],
                codigo=codigo,
                componente=nome,
                turma=turma,
                docentes=docentes,
                horario=horario,
                local=local,
            )
        )
    return out


_REMOVER_RE = re.compile(r"^remover turma( matriculada)?$", re.IGNORECASE)


def linhas_selecionadas(soup: BeautifulSoup) -> list[tuple[TurmaSelecionada, Tag]]:
    """Linhas de "Turmas selecionadas"/"Turmas já Matriculadas" com o link de remoção."""
    out = []
    for a in soup.find_all("a"):
        if "jsfcljs" not in (a.get("onclick") or "") or not _REMOVER_RE.match(jsf.titulo_link(a)):
            continue
        tr = a.find_parent("tr")
        if tr is None:
            continue
        link_turma = tr.find("a", title=re.compile("detalhes (d)?(essa|a) turma", re.IGNORECASE))
        link_comp = tr.find("a", title=re.compile("componente curricular", re.IGNORECASE))
        texto = clean(tr.get_text(" "))
        codigo = valor_ou_none(link_comp.get_text(" ")) if link_comp else None
        if codigo is None and (m := _CODIGO_RE.search(texto)):
            codigo = m.group(1)
        turma = valor_ou_none(link_turma.get_text(" ")) if link_turma else None
        if turma:
            turma = re.sub(r"^turma\s*", "", turma, flags=re.IGNORECASE)
        b = tr.find("b")
        nome = valor_ou_none(b.get_text(" ")) if b else None
        if nome is None and codigo and (m := re.search(re.escape(codigo) + r"\s*-\s*(.+)", texto)):
            nome = re.sub(r"\s*\(\s*\d+\s*h\s*\)\s*$", "", m.group(1)).strip() or None
        matriculada = "matriculada" in jsf.titulo_link(a).casefold()
        out.append((TurmaSelecionada(codigo, nome, turma, matriculada), a))
    return out


def parse_turmas_selecionadas(html: str) -> list[TurmaSelecionada]:
    return [t for t, _ in linhas_selecionadas(soup_of(html))]


def _tipo_confirmacao(rotulo: str, inp: Tag) -> str:
    r = normalizar(f"{rotulo} {inp.get('name')} {inp.get('id')}")
    if (inp.get("type") or "").lower() == "password":
        return "senha"
    if "nascimento" in r:
        return "data_nascimento"
    if "cpf" in r:
        return "cpf"
    return "outro"


def campos_confirmacao(form: Tag) -> list[CampoConfirmacao]:
    """Campos de "Confirme Seus Dados" (``table.confirmacao``): senha, data de nascimento,
    CPF (variam a cada carga da página)."""
    senha = form.find("input", attrs={"type": "password"})
    caixa = form.select_one("table.confirmacao") or (
        senha.find_parent("table") if senha is not None else None
    )
    if caixa is None:
        return []
    out = []
    for tr in caixa.find_all("tr"):
        th = tr.find("th")
        inp = next(
            (
                i
                for i in tr.find_all("input")
                if (i.get("type") or "text").lower() not in ("hidden", "submit", "button")
            ),
            None,
        )
        if th is None or inp is None or not inp.get("name"):
            continue
        rotulo = clean(th.get_text(" ")).rstrip(": ").strip()
        out.append(CampoConfirmacao(rotulo, inp["name"], _tipo_confirmacao(rotulo, inp)))
    return out


def form_confirmacao(soup: BeautifulSoup) -> tuple[Tag, Tag] | None:
    """(form, botão "Confirmar Matrículas") do resumo; ``None`` se não for o resumo."""
    for form in soup.find_all("form"):
        if botao := jsf.botao_por_valor(form, r"^Confirmar matr[ií]culas$"):
            return form, botao
    return None


def numero_solicitacao(html: str) -> str | None:
    """Número de "Solicitação de Matrícula N° ..." no aviso de sucesso."""
    soup = soup_of(html)
    for alerta in soup.select("div.alert-success"):
        if m := _NUMERO_RE.search(clean(alerta.get_text(" "))):
            return m.group(1).rstrip(".")
    return None


def diferenca_planos(
    antes: list[matricula.ItemPlano], depois: list[matricula.ItemPlano]
) -> dict[str, list[dict[str, Any]]]:
    """Itens adicionados, removidos e com situação alterada (chave: código + turma)."""

    def chave(it: matricula.ItemPlano) -> tuple[str, str]:
        return ((it.codigo or it.componente).upper(), (it.turma or "").lstrip("0"))

    a = {chave(it): it for it in antes}
    d = {chave(it): it for it in depois}
    alterados = [
        {
            "codigo": d[k].codigo,
            "turma": d[k].turma,
            "antes": "/".join(s for s in (a[k].situacao_solicitacao, a[k].situacao) if s),
            "depois": "/".join(s for s in (d[k].situacao_solicitacao, d[k].situacao) if s),
        }
        for k in a.keys() & d.keys()
        if (a[k].situacao_solicitacao, a[k].situacao) != (d[k].situacao_solicitacao, d[k].situacao)
    ]
    return {
        "adicionados": [to_dict(d[k]) for k in d if k not in a],
        "removidos": [to_dict(a[k]) for k in a if k not in d],
        "alterados": alterados,
    }


# --------------------------------------------------------------------------- navegação


def _nada_gravado(acao: str) -> str:
    return f"NADA foi gravado no SIGAA: {acao}"


async def _ler_plano(nav: Navegador) -> matricula.PlanoMatriculas:
    portal = await nav.portal()
    return matricula.parse_plano((await nav.clicar(portal, matricula.ITENS["plano"])).text)


async def _abrir_matricula(nav: Navegador) -> tuple[httpx.Response, PeriodoMatricula]:
    """Clica em "Realizar Matrícula" (só abre as instruções; nada é gravado)."""
    portal = await nav.portal()
    pagina = await nav.clicar(portal, ITEM_REALIZAR)
    return pagina, parse_periodo_matricula(pagina.text)


def _submissao(pagina: httpx.Response, form: Tag, extra: dict[str, Any]) -> jsf.FormSubmission:
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data={**jsf.form_fields(form), **extra})


async def _iniciar_selecao(nav: Navegador, instrucoes: httpx.Response) -> httpx.Response:
    """Botão "Iniciar seleção de turmas" (só a seleção da sessão; nada é gravado)."""
    soup = soup_of(instrucoes.text)
    form = _form_iniciar(soup)
    if form is None:
        raise SigaaError(_nada_gravado("a página de instruções da matrícula mudou."))
    botao = jsf.botao_por_valor(form, r"^Iniciar sele")
    pagina = await nav.enviar(_submissao(instrucoes, form, {botao["name"]: botao.get("value")}))
    if erros := mensagens_por_tipo(pagina.text)["erros"]:
        raise SigaaError(
            _nada_gravado("o SIGAA não abriu a seleção de turmas: " + "; ".join(erros))
        )
    return pagina


async def _clicar_se_houver(
    nav: Navegador, pagina: httpx.Response, texto: str
) -> httpx.Response | None:
    link = jsf.find_link(soup_of(pagina.text), texto)
    return None if link is None else await nav.clicar_link(pagina, link)


def _eh_tela_selecionadas(html: str) -> bool:
    soup = soup_of(html)
    return jsf.find_link(soup, "Confirmar matrículas") is not None


async def _tela_selecionadas(nav: Navegador, pagina: httpx.Response) -> httpx.Response:
    if _eh_tela_selecionadas(pagina.text):
        return pagina
    nova = await _clicar_se_houver(nav, pagina, LINK_SELECIONADAS)
    if nova is None or not _eh_tela_selecionadas(nova.text):
        msgs = extract_messages((nova or pagina).text)
        raise SigaaError(
            _nada_gravado("a tela 'Turmas selecionadas' da matrícula on-line não abriu.")
            + (" Mensagens do SIGAA: " + "; ".join(msgs) if msgs else "")
        )
    return nova


def _descrever_oferta(t: TurmaOfertada) -> str:
    extras = ", ".join(x for x in (t.horario, t.docentes, t.local) if x)
    return f"{t.codigo} turma {t.turma}" + (f" ({extras})" if extras else "")


async def _achar_oferta(
    nav: Navegador, pagina: httpx.Response, alvo: Alvo
) -> tuple[httpx.Response, TurmaOfertada] | dict[str, Any]:
    """Procura a turma na página atual e nas listas da estrutura curricular/equivalentes.

    Devolve (página com o checkbox, turma) ou ``{"erro": ...}`` (nada gravado)."""
    vistas: list[TurmaOfertada] = []
    tentados: set[str] = set()
    atual = pagina
    while True:
        ofertas = parse_turmas_ofertadas(atual.text)
        vistas += ofertas
        cands = [t for t in ofertas if _casa(alvo, t.codigo, t.componente, t.turma)]
        if len(cands) > 1:
            return {
                "erro": _nada_gravado(
                    f"'{alvo.texto}' tem mais de uma turma ofertada: "
                    + "; ".join(_descrever_oferta(t) for t in cands)
                    + ". Faça uma nova prévia informando a turma (ex.: "
                    f"{cands[0].codigo} turma {cands[0].turma})."
                )
            }
        if cands:
            return atual, cands[0]
        soup = soup_of(atual.text)
        prox = next(
            (t for t in LINKS_OFERTA if t not in tentados and jsf.find_link(soup, t) is not None),
            None,
        )
        if prox is None:
            break
        tentados.add(prox)
        atual = await nav.clicar_link(atual, jsf.find_link(soup, prox))
    codigos = sorted({t.codigo for t in vistas if t.codigo})
    disponiveis = (
        "Componentes com turmas disponíveis: " + ", ".join(codigos) + "."
        if codigos
        else "Nenhuma turma disponível foi listada."
    )
    return {
        "erro": _nada_gravado(
            f"'{alvo.texto}' não está entre as turmas que o SIGAA oferece para você marcar "
            "(estrutura curricular e equivalentes; componentes sem permissão de matrícula não "
            f"aparecem). {disponiveis}"
        )
    }


def _submissao_adicionar(pagina: httpx.Response, turma: TurmaOfertada) -> jsf.FormSubmission:
    soup = soup_of(pagina.text)
    chk = soup.find("input", attrs={"name": "selecaoTurmas", "value": turma.id})
    form = chk.find_parent("form") if chk is not None else None
    link = None
    if form is not None:
        link = next(
            (
                a
                for a in form.find_all("a")
                if "jsfcljs" in (a.get("onclick") or "")
                and re.search(r"adicionar", clean(a.get_text(" ")), re.IGNORECASE)
            ),
            None,
        )
    acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link is not None else None
    if form is None or acao is None:
        raise SigaaError(_nada_gravado("o botão 'Adicionar turmas selecionadas' mudou."))
    sub = _submissao(pagina, form, acao.params)
    sub.data["selecaoTurmas"] = turma.id
    return sub


def _valores_confirmacao(
    campos: list[CampoConfirmacao], senha: str, dados: dict[str, str | None]
) -> tuple[dict[str, str], list[str]]:
    valores: dict[str, str] = {}
    faltam: list[str] = []
    normalizadores = {"data_nascimento": normalizar_data, "cpf": normalizar_cpf}
    for c in campos:
        if c.tipo == "senha":
            valores[c.nome] = senha
            continue
        norm = normalizadores.get(c.tipo)
        if norm is not None and (v := norm(dados.get(c.tipo))):
            valores[c.nome] = v
        else:
            faltam.append(c.rotulo)
    return valores, faltam


async def _confirmar_solicitacoes(
    nav: Navegador, pagina: httpx.Response, senha: str, dados: dict[str, str | None]
) -> dict[str, Any]:
    """ "Confirmar matrículas" → "Confirme Seus Dados" → "Confirmar Matrículas" (grava).

    Só o último POST grava; antes dele, falhas viram ``SigaaError``/``erro`` (nada gravado)."""
    faltam: list[str] = []
    for _ in range(TENTATIVAS):
        link = jsf.find_link(soup_of(pagina.text), "Confirmar matrículas")
        if link is None:
            raise SigaaError(_nada_gravado("o botão 'Confirmar matrículas' não foi encontrado."))
        try:
            resumo = await nav.clicar_link(pagina, link)
        except httpx.HTTPError as e:
            raise SigaaError(_nada_gravado(f"falha ao abrir o resumo ({type(e).__name__}).")) from e
        soup = soup_of(resumo.text)
        achado = form_confirmacao(soup)
        if achado is None:
            msgs = mensagens_por_tipo(soup)
            return {
                "confirmado": False,
                "mensagens": msgs["erros"]
                or msgs["avisos"]
                or extract_messages(soup)
                or [_nada_gravado("o SIGAA não abriu a confirmação das matrículas.")],
            }
        form, botao = achado
        valores, faltam = _valores_confirmacao(campos_confirmacao(form), senha, dados)
        if not faltam:
            sub = _submissao(resumo, form, {**valores, botao["name"]: botao.get("value")})
            resp = await nav.enviar(sub)  # grava: erros aqui = resultado incerto
            res = resultado_operacao(resp.text)
            return {**res, "numero_solicitacao": numero_solicitacao(resp.text)}
        cancelar = jsf.botao_por_valor(form, r"^Cancelar$")
        if cancelar is None:
            break
        try:  # "Cancelar" do resumo só volta à tela de seleção
            pagina = await nav.enviar(
                _submissao(resumo, form, {cancelar["name"]: cancelar.get("value")})
            )
        except httpx.HTTPError as e:
            raise SigaaError(
                _nada_gravado(f"falha ao voltar à seleção ({type(e).__name__}).")
            ) from e
    return {
        "erro": _nada_gravado(
            f"para confirmar, o SIGAA pediu {', '.join(faltam)}. Faça uma nova prévia informando "
            "data_nascimento (dd/mm/aaaa) e/ou cpf."
        )
    }


async def _plano_depois(nav: Navegador, antes: list[matricula.ItemPlano]) -> dict[str, Any]:
    """Reconsulta o plano depois de gravar; falhas viram aviso (nunca exceção)."""
    try:
        depois = await _ler_plano(nav)
    except (SigaaError, httpx.HTTPError) as e:
        return {
            "aviso_plano": f"Não foi possível reler o plano ({type(e).__name__}); confira com "
            f"{CONSULTA}."
        }
    return {
        "plano_depois": [resumo_item(i, it) for i, it in enumerate(depois.itens, 1)],
        "diferenca": diferenca_planos(antes, depois.itens),
    }


# --------------------------------------------------------------------------- prévia comum


def _senha(client: Any) -> str:
    return getattr(client, "_senha", "") or ""


def _problemas_periodo(per: PeriodoMatricula) -> list[str]:
    if not per.aberto:
        msgs = "; ".join(per.mensagens) or (
            "o SIGAA não abriu as instruções da matrícula on-line (pode haver uma etapa "
            "pendente, como a atualização de dados pessoais)."
        )
        return [
            f"Fora do período de matrícula on-line: o plano não pode ser alterado agora. {msgs}"
        ]
    if per.exige_ciencia_regulamento:
        return [
            (
                "O SIGAA exige declarar ciência do regulamento dos cursos de graduação antes da "
                "matrícula on-line; faça isso no próprio SIGAA (Realizar Matrícula) e depois tente."
            )
        ]
    return []


def _problemas_dados(client: Any, data_nascimento: str | None, cpf: str | None) -> list[str]:
    probs = []
    if not _senha(client):
        probs.append("A senha do SIGAA não está disponível no servidor (SIGAA_SENHA).")
    if data_nascimento and not normalizar_data(data_nascimento):
        probs.append("data_nascimento inválida: use dd/mm/aaaa.")
    if cpf and not normalizar_cpf(cpf):
        probs.append("cpf inválido.")
    return probs


def _info_periodo(per: PeriodoMatricula) -> dict[str, Any]:
    return {
        "aberto": per.aberto,
        "periodo": per.periodo,
        "inicio": per.inicio,
        "fim": per.fim,
        "mensagens": per.mensagens,
    }


AVISOS_GERAIS = [
    (
        "O plano de matrículas é o conjunto das suas solicitações de matrícula: a mudança é feita "
        "pela matrícula on-line e só vale depois de 'Confirmar matrículas' com a sua senha (o "
        "servidor faz isso apenas com confirmar=true)."
    ),
    (
        "As solicitações SUBMETIDAS passam pelo processamento de matrícula depois do fim do "
        "período on-line: a vaga não é garantida e a turma pode ser indeferida."
    ),
    "O SIGAA de graduação não tem prioridade/ordem entre os itens do plano.",
    (
        "Para confirmar, o SIGAA pode pedir data de nascimento ou CPF além da senha; se pedir e "
        "não tiverem sido informados (data_nascimento, cpf), nada é gravado."
    ),
]


# --------------------------------------------------------------------------- ferramentas


@ferramenta(ESCRITA)
async def adicionar_ao_plano(
    turma_ou_componente: str,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Adiciona uma turma ao plano de matrículas (solicitação de matrícula pela matrícula
    on-line do SIGAA: Ensino > Matrícula On-Line > Realizar Matrícula) (AÇÃO DE ESCRITA).
    Só funciona durante o período de matrícula on-line; fora dele a prévia traz a mensagem do
    SIGAA em "problemas".

    Sem confirmar=true NADA é feito: devolve uma prévia (turma pedida, período, plano atual e
    como ficará, avisos sobre o processamento da matrícula) e um token_confirmacao. Mostre a
    prévia ao usuário e só chame de novo com confirmar=true e o token_confirmacao da prévia
    após confirmação explícita. Se o componente tiver várias turmas e nenhuma for informada,
    nada é gravado e a resposta lista as turmas. Depois de gravar, devolve o plano relido e a
    diferença. Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    plano_matriculas(atualizar=true).

    Args:
        turma_ou_componente: código do componente com ou sem a turma (ex.: "DIN00001",
            "DIN00001 turma 02", "DIN00001-02") ou trecho do nome do componente.
        data_nascimento: data de nascimento (dd/mm/aaaa), se o SIGAA pedir na confirmação.
        cpf: CPF, se o SIGAA pedir na confirmação.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    alvo = interpretar_alvo(turma_ou_componente, aceitar_indice=False)
    client = get_client()
    async with client.navegar() as nav:
        plano = await _ler_plano(nav)
        instrucoes, per = await _abrir_matricula(nav)
        itens = plano.itens
        problemas = _problemas_periodo(per) + _problemas_dados(client, data_nascimento, cpf)
        no_plano = [
            (i, it)
            for i, it in enumerate(itens, 1)
            if _casa(
                Alvo(alvo.texto, codigo=alvo.codigo, nome=alvo.nome), it.codigo, it.componente, None
            )
            and not _INATIVAS_RE.match(normalizar(it.situacao or ""))
        ]
        for i, it in no_plano:
            problemas.append(
                f"{it.codigo or it.componente} já está no plano (item {i}, turma {it.turma}). "
                "Para trocar de turma, remova esse item antes com remover_do_plano."
            )
        novo = {
            "indice": None,
            "secao": "Solicitações de Matrícula",
            "codigo": alvo.codigo,
            "componente": alvo.nome if not alvo.codigo else None,
            "turma": alvo.turma,
            "situacao_solicitacao": "SUBMETIDA (nova)",
            "situacao": None,
        }
        atual = [resumo_item(i, it) for i, it in enumerate(itens, 1)]
        previa = {
            "acao": "adicionar turma ao plano de matrículas",
            "turma_pedida": {
                "codigo": alvo.codigo,
                "nome": alvo.nome,
                "turma": alvo.turma
                or "a única turma ofertada (se houver mais de uma, nada é "
                "gravado e as turmas são listadas)",
            },
            "periodo_matricula": _info_periodo(per),
            "periodo_do_plano": plano.periodo,
            "plano_atual": atual,
            "plano_depois": atual + [novo],
            "mensagens_plano": plano.mensagens,
            "data_nascimento": "informada" if data_nascimento else None,
            "cpf": "informado" if cpf else None,
        }
        avisos = AVISOS_GERAIS + [
            (
                "O SIGAA confere pré-requisitos, co-requisitos, choque de horário e limite de "
                "carga horária ao adicionar; se recusar, nada é gravado e as mensagens dele voltam "
                "na resposta."
            ),
        ]
        dados = {"data_nascimento": data_nascimento, "cpf": cpf}

        async def executar() -> dict[str, Any]:
            try:
                pagina = await _iniciar_selecao(nav, instrucoes)
                achado = await _achar_oferta(nav, pagina, alvo)
                if isinstance(achado, dict):
                    return achado
                pag_oferta, turma = achado
                selecionadas = await nav.enviar(_submissao_adicionar(pag_oferta, turma))
            except httpx.HTTPError as e:
                raise SigaaError(
                    _nada_gravado(f"falha ao montar a seleção ({type(e).__name__}).")
                ) from e
            if erros := mensagens_por_tipo(selecionadas.text)["erros"]:
                return {"confirmado": False, "mensagens": erros}
            sel = parse_turmas_selecionadas(selecionadas.text)
            if not any(
                (s.codigo or "").upper() == (turma.codigo or "").upper()
                and _mesma_turma(s.turma, turma.turma)
                for s in sel
            ):
                return {
                    "erro": _nada_gravado(
                        "a turma não apareceu entre as selecionadas depois de adicionada. "
                        + "; ".join(extract_messages(selecionadas.text))
                    )
                }
            res = await _confirmar_solicitacoes(nav, selecionadas, _senha(client), dados)
            if "erro" in res or res.get("confirmado") is False:
                return res
            return {
                **res,
                "turma_adicionada": {k: v for k, v in to_dict(turma).items() if k != "id"},
                **await _plano_depois(nav, itens),
            }

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "codigo": alvo.codigo,
                "nome": normalizar(alvo.nome) if alvo.nome else None,
                "turma": alvo.turma.lstrip("0") if alvo.turma else None,
                "data_nascimento": normalizar_data(data_nascimento),
                "cpf": normalizar_cpf(cpf),
            },
            executar=executar,
            aviso=AVISO_PREVIA.format(nome="adicionar_ao_plano"),
            consulta=CONSULTA,
            cache_prefixo="matricula:",
            chave="adicionado",
            recusa="O SIGAA recusou a turma (nada foi gravado)",
            extras={"avisos": avisos},
        )


@ferramenta(ESCRITA)
async def remover_do_plano(
    item: str,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Remove um item do plano de matrículas (exclui a solicitação de matrícula pela matrícula
    on-line do SIGAA: Ensino > Matrícula On-Line > Realizar Matrícula > Remover turma) (AÇÃO
    DE ESCRITA). Só funciona durante o período de matrícula on-line; fora dele a prévia traz a
    mensagem do SIGAA em "problemas". O botão "Cancelar" da página "Meu Plano de Matrículas"
    NÃO remove itens (só sai da página).

    Sem confirmar=true NADA é feito: devolve uma prévia (o item, o plano atual e como ficará,
    avisos sobre o processamento da matrícula) e um token_confirmacao. Mostre a prévia ao
    usuário e só chame de novo com confirmar=true e o token_confirmacao da prévia após
    confirmação explícita. Item ambíguo → erro com as opções. Se o SIGAA fosse remover outras
    turmas junto (co-requisito ou bloco), nada é gravado e a resposta diz quais. Depois de
    gravar, devolve o plano relido e a diferença. Se a resposta trouxer resultado_incerto, NÃO
    repita: confira com plano_matriculas(atualizar=true).

    Args:
        item: índice do item no plano (1, 2, ... como em plano_matriculas e na prévia),
            código do componente com ou sem a turma (ex.: "DIN00001 turma 01") ou trecho do
            nome do componente.
        data_nascimento: data de nascimento (dd/mm/aaaa), se o SIGAA pedir na confirmação.
        cpf: CPF, se o SIGAA pedir na confirmação.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    client = get_client()
    async with client.navegar() as nav:
        plano = await _ler_plano(nav)
        itens = plano.itens
        escolhido = escolher_item_plano(itens, item)
        instrucoes, per = await _abrir_matricula(nav)
        problemas = _problemas_periodo(per) + _problemas_dados(client, data_nascimento, cpf)
        avisos = AVISOS_GERAIS + [
            (
                "Até o fim do período de matrícula on-line a turma pode ser solicitada de novo "
                "(se ainda for ofertada e houver vaga); depois dele, não."
            ),
            (
                "Se a turma for co-requisito de outra selecionada ou subunidade de um bloco, o "
                "SIGAA removeria as outras também: nesse caso nada é gravado e a resposta diz "
                "quais."
            ),
        ]
        if escolhido is None:
            alvo = interpretar_alvo(item)
            codigo, turma, indice = alvo.codigo, alvo.turma, None
            item_previa: dict[str, Any] = {"codigo": codigo, "turma": turma}
            depois = [resumo_item(i, it) for i, it in enumerate(itens, 1)]
            avisos.append(
                f"{codigo} não aparece no plano exibido (período {plano.periodo}); será "
                "procurado entre as turmas selecionadas na matrícula on-line."
            )
        else:
            indice, it = escolhido
            codigo, turma = it.codigo, it.turma
            item_previa = resumo_item(indice, it)
            depois = [resumo_item(i, x) for i, x in enumerate(itens, 1) if i != indice]
            secao = normalizar(it.secao or "")
            if any(s in secao for s in SECOES_FIXAS):
                problemas.append(
                    f"O item {indice} ({it.secao}) não é alterado pela matrícula on-line; "
                    "procure a coordenação do curso."
                )
            if _INATIVAS_RE.match(normalizar(it.situacao or "")):
                problemas.append(
                    f"O item {indice} já está {it.situacao}: não há solicitação ativa a remover."
                )
            if not codigo:
                problemas.append(f"O item {indice} não tem código de componente legível.")
            if _MATRICULADA_RE.match(it.situacao or ""):
                avisos.append(
                    "Este item já é matrícula efetivada: removê-lo é DESISTÊNCIA da matrícula "
                    "na turma."
                )
        previa = {
            "acao": "remover item do plano de matrículas",
            "item": item_previa,
            "periodo_matricula": _info_periodo(per),
            "periodo_do_plano": plano.periodo,
            "plano_atual": [resumo_item(i, it) for i, it in enumerate(itens, 1)],
            "plano_depois": depois,
            "mensagens_plano": plano.mensagens,
            "data_nascimento": "informada" if data_nascimento else None,
            "cpf": "informado" if cpf else None,
        }
        dados = {"data_nascimento": data_nascimento, "cpf": cpf}
        alvo_sel = Alvo(texto=item, codigo=(codigo or "").upper() or None, turma=turma)

        async def executar() -> dict[str, Any]:
            try:
                pagina = await _tela_selecionadas(nav, await _iniciar_selecao(nav, instrucoes))
                linhas = linhas_selecionadas(soup_of(pagina.text))
                cands = [
                    (t, a) for t, a in linhas if _casa(alvo_sel, t.codigo, t.componente, t.turma)
                ]
                if not cands:
                    sel = "; ".join(f"{t.codigo} turma {t.turma}" for t, _ in linhas) or "nenhuma"
                    return {
                        "erro": _nada_gravado(
                            f"{codigo} turma {turma or '?'} não está entre as turmas selecionadas "
                            f"na matrícula on-line (selecionadas: {sel})."
                        )
                    }
                if len(cands) > 1:
                    lista = "; ".join(f"{t.codigo} turma {t.turma}" for t, _ in cands)
                    return {
                        "erro": _nada_gravado(
                            f"mais de uma turma selecionada corresponde: {lista}. Faça uma nova "
                            "prévia informando a turma."
                        )
                    }
                alvo_t, link = cands[0]
                antes = {(t.codigo, t.turma) for t, _ in linhas}
                nova = await nav.clicar_link(pagina, link)  # só tira da seleção da sessão
            except httpx.HTTPError as e:
                raise SigaaError(
                    _nada_gravado(f"falha ao montar a seleção ({type(e).__name__}).")
                ) from e
            if erros := mensagens_por_tipo(nova.text)["erros"]:
                return {"confirmado": False, "mensagens": erros}
            restantes = {(t.codigo, t.turma) for t in parse_turmas_selecionadas(nova.text)}
            if (alvo_t.codigo, alvo_t.turma) in restantes:
                return {"erro": _nada_gravado("o SIGAA não tirou a turma da seleção.")}
            extras = sorted(
                f"{c} turma {t}" for c, t in antes - restantes - {(alvo_t.codigo, alvo_t.turma)}
            )
            if extras:
                return {
                    "erro": _nada_gravado(
                        "o SIGAA removeria também " + ", ".join(extras) + " (co-requisito ou "
                        "bloco). Remova antes esses itens, ou faça a alteração no próprio SIGAA."
                    )
                }
            res = await _confirmar_solicitacoes(nav, nova, _senha(client), dados)
            if "erro" in res or res.get("confirmado") is False:
                return res
            return {
                **res,
                "turma_removida": to_dict(alvo_t),
                **await _plano_depois(nav, itens),
            }

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "codigo": (codigo or "").upper() or None,
                "turma": turma.lstrip("0") if turma else None,
                "indice": indice,
                "data_nascimento": normalizar_data(data_nascimento),
                "cpf": normalizar_cpf(cpf),
            },
            executar=executar,
            aviso=AVISO_PREVIA.format(nome="remover_do_plano"),
            consulta=CONSULTA,
            cache_prefixo="matricula:",
            chave="removido",
            recusa="O SIGAA recusou a remoção (nada foi gravado)",
            extras={"avisos": avisos},
        )
