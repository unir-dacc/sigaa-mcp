"""Notas detalhadas de uma turma (turma virtual > Alunos > "Ver Notas").

Diferente de ``consultar_notas`` (só a nota de cada unidade, todas as disciplinas), esta
página mostra as **avaliações** de cada unidade (abreviação, nome, nota máxima, peso), o
método de cálculo da unidade, reposição, resultado, faltas e situação. É uma página de
relatório ("Emitido em ...") com ``table.tabelaRelatorio``; sem notas, o SIGAA volta à
página principal da turma com "Ainda não foram lançadas notas.". Somente leitura; só a
linha do próprio estudante é lida e matrícula/nome não são devolvidos. Mapeamento em
``docs/features/notas_turma.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.app import SOMENTE_LEITURA, cached, erro, get_client, mcp
from sigaa_mcp.client import SigaaClient, SigaaError
from sigaa_mcp.features import turmas_anteriores as ta
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, is_login_page, soup_of

#: Método de cálculo da unidade (``input#tipoUnidN``), como no tooltip do próprio SIGAA.
METODOS = {"P": "Média Ponderada", "A": "Média Aritmética", "S": "Soma das Notas"}

#: Siglas usuais da coluna "Sit." do SIGAA.
SITUACOES = {
    "APR": "Aprovado",
    "APRN": "Aprovado por nota",
    "REP": "Reprovado",
    "REPF": "Reprovado por falta",
    "REPN": "Reprovado por nota",
    "REMF": "Reprovado por média e falta",
    "REPMF": "Reprovado por média e falta",
    "MAT": "Matriculado",
    "MATR": "Matriculado",
    "TRANC": "Trancado",
    "CANC": "Cancelado",
    "DISP": "Dispensado",
    "INDEF": "Indeferido",
}

_UNID_RE = re.compile(r"^Unid\.?\s*(\d+)", re.IGNORECASE)
# "DIN00000 - Nome da Disciplina (80h) - Turma: 01 (2026.1)"
_CABECALHO_RE = re.compile(
    r"^(?P<codigo>\S+)\s+-\s+(?P<nome>.+?)\s+\((?P<ch>[\d.,]+\s*h)\)\s+-\s+Turma:\s*"
    r"(?P<turma>\S+)\s+\((?P<periodo>\d{4}\.\d)\)$"
)
SEM_NOTAS = "Ainda não foram lançadas notas"


@dataclass
class Avaliacao:
    abreviacao: str
    nome: str | None = None
    nota: float | None = None
    nota_maxima: float | None = None
    peso: float | None = None  # só faz sentido em "Média Ponderada"


@dataclass
class Unidade:
    numero: int
    nota: float | None = None
    metodo: str | None = None  # "Média Ponderada", "Média Aritmética", "Soma das Notas"
    avaliacoes: list[Avaliacao] = field(default_factory=list)


@dataclass
class NotasTurma:
    notas_lancadas: bool
    disciplina: dict[str, str | None] | None = None
    unidades: list[Unidade] = field(default_factory=list)
    reposicao: float | None = None
    resultado: float | None = None
    faltas: int | None = None
    situacao: str | None = None
    situacao_descricao: str | None = None
    media_parcial: float | None = None
    observacao: str | None = None
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers (puros)


def _numero(v: str | None) -> float | None:
    v = clean(v).replace(",", ".")
    if not v or v in {"-", "--"}:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _inteiro(v: str | None) -> int | None:
    n = _numero(v)
    return int(n) if n is not None else None


def _expandir(tr: Tag) -> list[Tag]:
    """Células de uma linha de cabeçalho repetidas conforme o ``colspan``."""
    out: list[Tag] = []
    for th in tr.find_all(["th", "td"], recursive=False):
        try:
            n = int(th.get("colspan") or 1)
        except ValueError:
            n = 1
        out.extend([th] * max(n, 1))
    return out


def _valor_input(soup: BeautifulSoup, id_: str) -> str | None:
    inp = soup.find("input", id=id_)
    return clean(inp.get("value")) if inp is not None else None


def cabecalho_disciplina(texto: str) -> dict[str, str | None]:
    """Código, nome, carga horária, turma e período do ``h3`` do relatório."""
    texto = clean(texto)
    m = _CABECALHO_RE.match(texto)
    if m is None:
        return {"descricao": texto or None, "codigo": None, "periodo": None}
    d = m.groupdict()
    return {
        "descricao": texto,
        "codigo": d["codigo"],
        "nome": d["nome"],
        "carga_horaria": d["ch"].replace(" ", ""),
        "turma": d["turma"],
        "periodo": d["periodo"],
    }


def _linha_do_aluno(tabela: Tag) -> Tag:
    linhas = [tr for tr in tabela.select("tbody tr") if tr.find("td")]
    if len(linhas) == 1:
        return linhas[0]
    selecionadas = [tr for tr in linhas if "alunoSelecionado" in (tr.get("class") or [])]
    if len(selecionadas) == 1:
        return selecionadas[0]
    raise SigaaError(
        "O relatório de notas da turma não trouxe exatamente uma linha (a do estudante); "
        "por segurança os dados não foram lidos."
    )


def parse_notas_turma(html: str) -> NotasTurma:
    """Relatório "Ver Notas" (``#relatorio table.tabelaRelatorio``) da turma virtual.

    Cabeçalho em duas linhas: a 1ª agrupa as colunas por unidade (``Unid. N`` com
    ``colspan``) e as finais (Reposição, Resultado, Faltas, Sit.); a 2ª (``tr#trAval``, só
    quando há avaliações cadastradas) tem uma coluna por avaliação (``th#aval_<id>`` com
    ``input#abrevAval_/denAval_/notaAval_/pesoAval_<id>``) e a nota da unidade
    (``th#unid`` "Nota"). Sem a 2ª linha, cada unidade tem só a coluna da nota.
    """
    soup = soup_of(html)
    mensagens = extract_messages(soup)
    tabela = soup.select_one("table.tabelaRelatorio")
    if tabela is None:
        if any(SEM_NOTAS.casefold() in m.casefold() for m in mensagens):
            return NotasTurma(notas_lancadas=False, mensagens=mensagens)
        raise SigaaError(
            "Página 'Ver Notas' não reconhecida (o layout do SIGAA mudou?)."
            + (f" Mensagens do SIGAA: {' '.join(mensagens)}" if mensagens else "")
        )

    cab = tabela.select("thead tr") or tabela.find_all("tr", limit=1)
    grupos = [clean(th.get_text(" ")) for th in _expandir(cab[0])]
    detalhes = _expandir(cab[1]) if len(cab) > 1 else None
    if detalhes is not None and len(detalhes) != len(grupos):
        raise SigaaError("Cabeçalho do relatório de notas inesperado (o layout do SIGAA mudou?).")
    tds = _linha_do_aluno(tabela).find_all("td", recursive=False)
    if len(tds) != len(grupos):
        raise SigaaError("Linha do relatório de notas não bate com o cabeçalho (layout mudou?).")

    h3 = soup.select_one("#relatorio h3") or soup.find("h3")
    notas = NotasTurma(
        notas_lancadas=True,
        disciplina=cabecalho_disciplina(h3.get_text(" ")) if h3 else None,
        mensagens=mensagens,
    )
    unidades: dict[int, Unidade] = {}
    for i, (grupo, td) in enumerate(zip(grupos, tds, strict=True)):
        valor = clean(td.get_text(" "))
        if m := _UNID_RE.match(grupo):
            n = int(m.group(1))
            if n not in unidades:
                metodo = _valor_input(soup, f"tipoUnid{n}")
                unidades[n] = Unidade(numero=n, metodo=METODOS.get(metodo or "", metodo or None))
            th = detalhes[i] if detalhes is not None else None
            id_th = (th.get("id") or "") if th is not None else ""
            if id_th.startswith("aval_"):
                ida = id_th.removeprefix("aval_")
                metodo_p = unidades[n].metodo == METODOS["P"]
                unidades[n].avaliacoes.append(
                    Avaliacao(
                        abreviacao=_valor_input(soup, f"abrevAval_{ida}") or clean(th.get_text()),
                        nome=_valor_input(soup, f"denAval_{ida}") or None,
                        nota=_numero(valor),
                        nota_maxima=_numero(_valor_input(soup, f"notaAval_{ida}")),
                        peso=_numero(_valor_input(soup, f"pesoAval_{ida}")) if metodo_p else None,
                    )
                )
            else:
                unidades[n].nota = _numero(valor)
            continue
        g = grupo.casefold()
        if g.startswith("reposi"):
            notas.reposicao = _numero(valor)
        elif g.startswith(("resultado", "média final")):
            notas.resultado = _numero(valor)
        elif g.startswith("faltas"):
            notas.faltas = _inteiro(valor)
        elif g.startswith("sit"):
            notas.situacao = valor or None
            notas.situacao_descricao = SITUACOES.get(valor.upper()) if valor else None
        # Matrícula e Nome são ignorados de propósito (dados pessoais desnecessários).
    notas.unidades = [unidades[n] for n in sorted(unidades)]
    lancadas = [u.nota for u in notas.unidades if u.nota is not None]
    if lancadas:
        notas.media_parcial = round(sum(lancadas) / len(lancadas), 2)
        notas.observacao = (
            "media_parcial = média aritmética das notas de unidade já lançadas, calculada "
            "pelo sigaa-mcp (o SIGAA não a exibe). O valor oficial é 'resultado'; regras de "
            "cálculo e reposição estão no Plano de Curso."
        )
    return notas


# --------------------------------------------------------------------------- navegação


def _checar_sessao(html: str) -> None:
    if is_login_page(html):
        raise SigaaError("Sessão do SIGAA expirou durante a navegação; tente novamente.")


async def html_notas_turma(client: SigaaClient, turma: str, periodo: str | None = None) -> str:
    """Turma virtual -> "Ver Notas". Com ``periodo``, abre a turma pela lista de turmas
    anteriores (GET ``/sigaa/portais/discente/turmas.jsf``) em vez de "Minhas turmas"."""

    async with client.navegar() as nav:
        if periodo is None:
            pagina = await nav.abrir_turma(turma)
        else:
            await nav.portal()
            lista = await nav.get(ta.URL_TURMAS_ANTERIORES)
            _checar_sessao(lista.text)
            soup = soup_of(lista.text)
            if soup.select_one("table.listagem") is None:
                ta.parse_turmas_anteriores(lista.text)  # lança erro de layout
            alvo, link = ta.escolher_turma(ta._linhas(soup), turma, periodo)
            if link is None:
                raise SigaaError(f"A turma {alvo.codigo} ({alvo.periodo}) não tem turma virtual.")
            pagina = await nav.clicar_link(lista, link)
            _checar_sessao(pagina.text)
        r = await nav.clicar(pagina, "Ver Notas")
        _checar_sessao(r.text)
        return r.text


def _conferir_turma(notas: NotasTurma, turma: str, periodo: str | None) -> None:
    """Garante que o relatório é da turma pedida (o JSF às vezes abre outra)."""
    d = notas.disciplina or {}
    alvo = clean(turma).casefold()
    codigo = d.get("codigo")
    if codigo and re.fullmatch(r"[a-z]{2,}\d+", alvo) and codigo.casefold() != alvo:
        raise SigaaError(f"O SIGAA abriu as notas de {d['codigo']} em vez de {turma}.")
    if periodo and d.get("periodo") and d["periodo"] != clean(periodo):
        raise SigaaError(f"O SIGAA abriu as notas de {d['periodo']} em vez de {periodo}.")


# --------------------------------------------------------------------------- ferramenta MCP


@mcp.tool(annotations=SOMENTE_LEITURA)
async def notas_da_turma(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Notas detalhadas do estudante numa turma (turma virtual > Alunos > "Ver Notas").

    Para cada unidade: nota da unidade, método de cálculo (média ponderada, aritmética ou
    soma) e as avaliações (abreviação, nome, nota, nota máxima e peso, quando o SIGAA
    informa). Também: reposição, resultado (média final oficial), faltas, situação (sigla +
    descrição) e media_parcial (média das unidades já lançadas, calculada aqui). Se o
    professor ainda não lançou notas: notas_lancadas=false, unidades=[] e a mensagem do
    SIGAA. Só os dados do próprio estudante.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo (ex.: "2025.2") para turmas já cursadas; vazio = turma do
            semestre atual (veja listar_turmas_anteriores).
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:

        async def f():
            html = await html_notas_turma(get_client(), turma, periodo)
            notas = parse_notas_turma(html)
            _conferir_turma(notas, turma, periodo)
            return {"turma": turma, "periodo": periodo, **to_dict(notas)}

        chave = f"notas_turma:{turma.strip().casefold()}:{(periodo or '').strip()}"
        return await cached(chave, f, atualizar)
    except SigaaError as e:
        return erro(e)
