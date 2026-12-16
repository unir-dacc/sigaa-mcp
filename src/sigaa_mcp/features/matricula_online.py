"""Matrícula on-line (portal do discente > Ensino > Matrícula On-Line > Realizar ...): ESCRITA.

Mapeamento em ``docs/features/matricula_online.md`` (fontes públicas do SIGAA, JSPs de
``graduacao/matricula/`` e ``MatriculaGraduacaoMBean``; a tela com turmas NÃO foi vista no
SIGAA real da UNIR, que estava fora do período). Fluxos:

* **solicitação** (regular e período suplementar): item do menu → instruções (botão
  "Iniciar seleção de turmas") → "Turmas abertas para os componentes do seu currículo"
  (``checkbox name=selecaoTurmas`` + link "Adicionar turmas selecionadas") ou, se já há
  turmas escolhidas, "Turmas selecionadas" (links "Remover turma", "Confirmar matrículas") →
  resumo com "Confirme Seus Dados" (senha) e o botão "Confirmar Matrículas". Abrir as telas,
  adicionar e remover turmas mexem só na seleção guardada na SESSÃO (``matriculaGraduacao``);
  só o botão final "Confirmar Matrículas" (``confirmarSubmissaoSolicitacao``) grava.
* **extraordinária** (regular, férias e suplementar): busca de turmas com vagas remanescentes
  → "Selecionar turma" (só abre a confirmação) → senha + "Confirmar Matrícula" (matrícula
  IMEDIATA, sem processamento).
* **férias** e **flexibilização de pré-requisito**: só leitura aqui (a de férias exige aceitar
  o "Termo de Matrícula em Turmas de Férias" e o link "Remover Matrícula" da lista grava na
  hora; nenhum dos dois é clicado).

Nada que grave acontece fora do ``executar`` de ``acao_escrita``. Na prévia e na consulta, os
únicos formulários enviados são os botões de navegação "Iniciar seleção de turmas" e
"Buscar" (``eh_envio_de_navegacao``); a caixa de ciência do regulamento nunca é marcada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import matricula as mat
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    anonimizar,
    cabecalho_tabela,
    clean,
    clean_multiline,
    eh_portal,
    extract_messages,
    indice_coluna,
    linhas_proprias,
    mensagens_por_tipo,
    normalizar,
    normalizar_periodo,
    resultado_operacao,
    soup_of,
    valor_ou_none,
)

# --------------------------------------------------------------------------- tipos


@dataclass(frozen=True)
class TipoMatricula:
    menu: str  # texto exato do item do submenu "Matrícula On-Line"
    fluxo: str  # "solicitacao", "extraordinaria", "ferias" ou "flexibilizacao"
    comprovante: str  # chave de ``matricula.TIPOS_COMPROVANTE`` para a conferência


TIPOS: dict[str, TipoMatricula] = {
    "regular": TipoMatricula("Realizar Matrícula", "solicitacao", "regular"),
    "ferias": TipoMatricula("Realizar Matrícula em Turma de Férias", "ferias", "ferias"),
    "suplementar": TipoMatricula(
        "Realizar Matrícula em Período Suplementar", "solicitacao", "suplementar"
    ),
    "extraordinaria": TipoMatricula(
        "Realizar Matrícula Extraordinária", "extraordinaria", "regular"
    ),
    "extraordinaria_ferias": TipoMatricula(
        "Realizar Matrícula Extraordinária em Turma de Férias", "extraordinaria", "ferias"
    ),
    "extraordinaria_suplementar": TipoMatricula(
        "Realizar Matrícula Extraordinária em Turma Suplementar", "extraordinaria", "suplementar"
    ),
    "flexibilizacao": TipoMatricula(
        "Realizar Matrícula com Flexibilização de Pré-requisito", "flexibilizacao", "regular"
    ),
}
#: Fluxos em que ``realizar_matricula`` sabe concluir a matrícula.
FLUXOS_COM_ESCRITA = {"solicitacao", "extraordinaria"}
_APELIDOS = {"flex": "flexibilizacao", "flexibilizacao_pre_requisito": "flexibilizacao"}


def normalizar_tipo(tipo: str | None) -> str:
    """'Férias' -> 'ferias', 'extraordinária férias' -> 'extraordinaria_ferias'..."""
    t = re.sub(r"[\s-]+", "_", normalizar(tipo or "regular"))
    t = _APELIDOS.get(t, t)
    if t not in TIPOS:
        raise SigaaError(f"Tipo de matrícula inválido: '{tipo}'. Use um de: {', '.join(TIPOS)}.")
    return t


# --------------------------------------------------------------------------- modelos


@dataclass
class TurmaOferecida:
    """Turma exibida na tela de seleção (currículo, busca extraordinária, férias, flex)."""

    id: str | None  # id interno da turma no SIGAA (use em realizar_matricula)
    codigo: str | None  # código do componente, ex.: "DIN00047"
    componente: str
    turma: str | None = None  # ex.: "01"
    docente: str | None = None
    horario: str | None = None  # ex.: "35T12"
    local: str | None = None
    tipo: str | None = None
    capacidade: str | None = None
    vagas: str | None = None
    situacao: str | None = None
    nivel: str | None = None  # semestre/nível do currículo em que o componente aparece
    obrigatoriedade: str | None = None  # ex.: "OBRIGATÓRIA"
    selecionavel: bool = False  # a tela oferece como selecionar a turma
    impedimentos: list[str] = field(default_factory=list)  # motivos exibidos pela tela
    reserva_para_o_curso: bool = False
    observacao: str | None = None
    pre_requisitos_flexibilizados: str | None = None
    ja_selecionada: bool = False
    choque_de_horario_com: list[str] = field(default_factory=list)


@dataclass
class TurmaEscolhida:
    """Turma já na seleção (ou já matriculada) do estudante."""

    id: str | None
    codigo: str | None
    componente: str
    turma: str | None = None
    docente: str | None = None
    carga_horaria: int | None = None
    horario: str | None = None
    local: str | None = None
    observacao: str | None = None
    removivel: bool = False


@dataclass
class TelaMatricula:
    tipo: str
    tela: str  # portal, instrucoes, selecao, selecionadas, busca, confirmacao, ferias...
    periodo: str | None = None
    ofertadas: list[TurmaOferecida] = field(default_factory=list)
    selecionadas: list[TurmaEscolhida] = field(default_factory=list)
    ja_matriculadas: list[TurmaEscolhida] = field(default_factory=list)
    indeferidas: list[str] = field(default_factory=list)
    ch_total_selecionada: int | None = None
    regras: list[str] = field(default_factory=list)
    pendencias: list[str] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)
    #: horários das turmas escolhidas lidos do "Quadro de horários": código -> slots
    quadro: dict[str, list[str]] = field(default_factory=dict)


# --------------------------------------------------------------------------- texto/horário

_CODIGO = r"[A-Z]{2,8}\d{2,6}[A-Z]?"
_COMPONENTE_RE = re.compile(rf"(?P<codigo>{_CODIGO})\s+-\s+(?P<nome>.+)$")
_TURMA_TXT_RE = re.compile(r"\bTurma\s*:?\s*(?P<t>[A-Za-z0-9]{1,6})\b", re.IGNORECASE)
_CH_RE = re.compile(r"\((\d+)\s*h\s*\)", re.IGNORECASE)
_HORARIO_RE = re.compile(r"\b([2-7]+)([MTN])([1-9]+)\b")
_DIAS = {"2": "Seg", "3": "Ter", "4": "Qua", "5": "Qui", "6": "Sex", "7": "Sáb"}


def separar_componente(texto: str | None) -> tuple[str | None, str]:
    """'* DIN00047 - Cálculo I (OBRIGATÓRIA)' -> ('DIN00047', 'Cálculo I (OBRIGATÓRIA)')."""
    t = clean(texto).lstrip("* ").strip()
    m = _COMPONENTE_RE.search(t)
    if not m:
        return None, t
    nome = re.sub(r"\s*-\s*\d+\s*h$", "", m.group("nome")).strip()
    return m.group("codigo"), _CH_RE.sub("", nome).strip()


def codigo_turma(texto: str | None) -> str | None:
    """'Turma 01' / '01' / 'T01' -> '01'."""
    t = valor_ou_none(texto)
    if not t:
        return None
    m = _TURMA_TXT_RE.search(t)
    if m:
        return m.group("t")
    t = re.sub(r"^T(?=\d)", "", t.strip(), flags=re.IGNORECASE)
    return t if re.fullmatch(r"[A-Za-z0-9]{1,6}", t) else None


def _mesma_turma(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.upper().lstrip("0") == b.upper().lstrip("0")


def slots_horario(horario: str | None) -> set[tuple[str, str, str]]:
    """'35T12 (05/08/2026 - ...)' -> {('3','T','1'), ('3','T','2'), ('5','T','1'), ...}."""
    out: set[tuple[str, str, str]] = set()
    for dias, turno, aulas in _HORARIO_RE.findall(horario or ""):
        out |= {(d, turno, a) for d in dias for a in aulas}
    return out


def descrever_slots(slots: set[tuple[str, str, str]]) -> list[str]:
    """{('2','M','1'), ('2','M','2')} -> ['Seg M12']."""
    por: dict[tuple[str, str], list[str]] = {}
    for d, t, a in slots:
        por.setdefault((d, t), []).append(a)
    return [f"{_DIAS.get(d, d)} {t}{''.join(sorted(a))}" for (d, t), a in sorted(por.items())]


def rotulo_turma(codigo: str | None, turma: str | None) -> str:
    return f"{codigo or '?'}-T{turma}" if turma else (codigo or "?")


# --------------------------------------------------------------------------- parsers (puros)

_ID_PAINEL_RE = re.compile(r"PainelTurma\.show\(\s*(\d+)")
_ID_PARAM_RE = re.compile(r"'idTurma'\s*:\s*'(\d+)'")
_ID_TR_RE = re.compile(r"^turma_(\d+)TR$")
#: Ícones/links de seleção de turma (nunca os de remoção).
_SELECIONAR_RE = re.compile(r"^\s*(selecionar turma|solicitar matr)", re.IGNORECASE)


def _id_turma(tr: Tag) -> str | None:
    """Id interno da turma numa linha: checkbox ``selecaoTurmas``, parâmetro ``idTurma`` do
    ``jsfcljs``, ``PainelTurma.show(N)``, radio de bloco ou ``tr#turma_NTR``."""
    chk = tr.find("input", attrs={"name": "selecaoTurmas"})
    if chk is not None and chk.get("value"):
        return chk["value"]
    for a in tr.find_all("a"):
        if m := _ID_PARAM_RE.search(a.get("onclick") or ""):
            return m.group(1)
    for a in tr.find_all("a"):
        if m := _ID_PAINEL_RE.search(a.get("onclick") or ""):
            return m.group(1)
    if m := _ID_TR_RE.match(tr.get("id") or ""):
        return m.group(1)
    return None


def _acao_selecionar(tr: Tag) -> Tag | None:
    """Checkbox ``selecaoTurmas``, radio de bloco ou link/botão "Selecionar turma"/"Solicitar
    Matrícula" da linha (``None`` = a tela não deixa selecionar a turma)."""
    chk = tr.find("input", attrs={"name": "selecaoTurmas"})
    if chk is not None:
        return chk
    for el in tr.find_all(["a", "input"]):
        if el.name == "input" and (el.get("type") or "").lower() == "radio":
            return el
        rotulo = jsf.titulo_link(el) if el.name == "a" else (el.get("title") or "")
        if _SELECIONAR_RE.search(rotulo):
            return el
    return None


def _textos_ajuda(td: Tag) -> list[str]:
    """Itens (``li``) dos balões de ajuda (``ufrn:help``) de uma célula."""
    return [t for li in td.find_all("li") if (t := clean(li.get_text(" ")))]


def _tabelas_turmas(soup: BeautifulSoup) -> list[Tag]:
    """Tabelas de turmas para seleção: cabeçalho com "Turma" e "Docente"/"Horário" (sem
    coluna "Componente": essas são o resumo/confirmação das turmas escolhidas)."""
    out = []
    for t in soup.find_all("table"):
        if t.find("table") is not None or t.find_parent("tfoot") is not None:
            continue
        cab = cabecalho_tabela(t)
        if indice_coluna(cab, "comp") is not None:
            continue
        if indice_coluna(cab, "turma") is not None and (
            indice_coluna(cab, "docente") is not None or indice_coluna(cab, "horario") is not None
        ):
            out.append(t)
    return out


def _celula(tds: list[Tag], i: int | None) -> str | None:
    return valor_ou_none(tds[i].get_text(" ")) if i is not None and i < len(tds) else None


def parse_turmas_oferecidas(soup: BeautifulSoup) -> list[TurmaOferecida]:
    """Turmas das tabelas de seleção. Linhas de componente ("CÓDIGO - Nome", com ícone de
    "Não é permitida a matrícula" e os motivos) e de nível/unidade agrupam as de turma, que
    têm uma célula por coluna do cabeçalho."""
    turmas: list[TurmaOferecida] = []
    for tabela in _tabelas_turmas(soup):
        cab = cabecalho_tabela(tabela)
        i_turma = indice_coluna(cab, "turma")
        i_doc = indice_coluna(cab, "docente")
        i_hor, i_local = indice_coluna(cab, "horario"), indice_coluna(cab, "local")
        i_tipo, i_cap = indice_coluna(cab, "tipo"), indice_coluna(cab, "capacidade")
        i_vagas, i_sit = indice_coluna(cab, "vagas"), indice_coluna(cab, "situacao")
        i_flex = indice_coluna(cab, "pre-requisito", "pre requisito")
        comp: dict[str, Any] = {}
        nivel = None
        for tr in linhas_proprias(tabela):
            tds = tr.find_all("td", recursive=False)
            if not tds:
                continue
            tid = _id_turma(tr)
            cel_turma = _celula(tds, i_turma) if len(tds) >= len(cab) else None
            eh_turma = cel_turma is not None and (
                tid is not None or _TURMA_TXT_RE.search(cel_turma) is not None
            )
            if not eh_turma:
                codigo, nome = separar_componente(tr.get_text(" "))
                if codigo:
                    negada = any(
                        "negada" in (img.get("src") or "")
                        or "não é permitida" in (img.get("title") or img.get("alt") or "").lower()
                        for img in tr.find_all("img")
                    )
                    em = tr.find("em")
                    nome = re.sub(r"\[\s*\+\s*\]|\[\s*equivalentes.*$", "", nome).strip()
                    obrig = valor_ou_none(em.get_text(" ").strip("() ")) if em else None
                    if obrig:
                        nome = nome.replace(f"({obrig})", "").strip()
                    comp = {
                        "codigo": codigo,
                        "componente": nome,
                        "negada": negada,
                        "impedimentos": _textos_ajuda(tds[0]) if negada else [],
                        "obrigatoriedade": obrig,
                    }
                elif len(tds) == 1 or "periodo" in (tr.get("class") or []):
                    nivel = valor_ou_none(tr.get_text(" "))
                continue
            codigo, nome = comp.get("codigo"), comp.get("componente") or ""
            if _COMPONENTE_RE.search(cel_turma or ""):  # férias: "CÓDIGO - Nome - Turma 01"
                codigo, nome = separar_componente(_TURMA_TXT_RE.split(cel_turma)[0].rstrip(" -"))
            acao = _acao_selecionar(tr)
            obs_txt = None
            if i_doc is not None and i_doc < len(tds):
                forte = tds[i_doc].find("strong")
                obs_txt = valor_ou_none(forte.get_text(" ")) if forte else None
            docente = _celula(tds, i_doc)
            if docente and obs_txt:
                docente = valor_ou_none(docente.replace(obs_txt, "", 1).lstrip(" -"))
            texto_linha = clean(tr.get_text(" "))
            turmas.append(
                TurmaOferecida(
                    id=tid,
                    codigo=codigo,
                    componente=nome or (codigo or ""),
                    turma=codigo_turma(cel_turma),
                    docente=docente,
                    horario=_celula(tds, i_hor),
                    local=_celula(tds, i_local),
                    tipo=_celula(tds, i_tipo),
                    capacidade=_celula(tds, i_cap),
                    vagas=_celula(tds, i_vagas),
                    situacao=_celula(tds, i_sit),
                    nivel=nivel,
                    obrigatoriedade=comp.get("obrigatoriedade"),
                    selecionavel=acao is not None and not comp.get("negada"),
                    impedimentos=list(comp.get("impedimentos") or []),
                    reserva_para_o_curso="reserva" in " ".join(_textos_ajuda(tds[0])).lower(),
                    observacao=obs_txt,
                    pre_requisitos_flexibilizados=_celula(tds, i_flex),
                    ja_selecionada="matrícula solicitada" in texto_linha.lower(),
                )
            )
    return turmas


def _box_secao(soup: BeautifulSoup, titulo: str) -> Tag | None:
    alvo = normalizar(titulo)
    for h in soup.find_all(["h3", "h4"]):
        if normalizar(h.get_text(" ")) == alvo:
            return h.find_parent("div", class_="box-secao") or h.parent
    return None


def _link_remover(tr: Tag) -> Tag | None:
    return jsf.find_link_por_titulo(tr, r"^Remover Turma", somente_jsf=True)


def _linha_resumida(texto: str) -> tuple[str | None, str | None, str, int | None]:
    """'Turma 01 - DIN00047 - Cálculo I (60h )' -> ('01', 'DIN00047', 'Cálculo I', 60)."""
    t = clean(texto)
    ch = _CH_RE.search(t)
    turma = codigo_turma(t)
    resto = _TURMA_TXT_RE.sub("", t, count=1).strip(" -")
    codigo, nome = separar_componente(resto)
    return turma, codigo, nome, int(ch.group(1)) if ch else None


def parse_selecionadas(soup: BeautifulSoup) -> dict[str, Any]:
    """Seção "Turmas selecionadas" (``include/turmas_escolhidas.jsp``): selecionadas (Turma |
    Comp. Curricular | CH | Ações, total em horas no rodapé), indeferidas e já matriculadas."""
    res: dict[str, Any] = {"selecionadas": [], "ja_matriculadas": [], "indeferidas": []}
    secao = _box_secao(soup, "Turmas selecionadas")
    if secao is None:
        return res
    for tabela in secao.find_all("table"):
        cab = cabecalho_tabela(tabela)
        rotulos = normalizar(" ".join(cab))
        if indice_coluna(cab, "comp") is not None and indice_coluna(cab, "ch") is not None:
            i_turma, i_comp = indice_coluna(cab, "turma"), indice_coluna(cab, "comp")
            i_ch = indice_coluna(cab, "ch")
            for tr in linhas_proprias(tabela):
                tds = tr.find_all("td", recursive=False)
                if len(tds) < len(cab):
                    continue
                nome_td = tds[i_comp + 1] if i_comp is not None else None
                nome_b = nome_td.find("b") if nome_td is not None else None
                textos = (
                    [clean(d.get_text(" ")) for d in nome_td.find_all("div")] if nome_td else []
                )
                doc = next((t for t in textos if t.lower().startswith("docente")), None)
                obs = next((t for t in textos if t.lower().startswith("observa")), None)
                ch = _celula(tds, i_ch)
                res["selecionadas"].append(
                    TurmaEscolhida(
                        id=_id_turma(tr),
                        codigo=_celula(tds, i_comp),
                        componente=clean(nome_b.get_text(" ")) if nome_b else "",
                        turma=codigo_turma(_celula(tds, i_turma)),
                        docente=valor_ou_none(
                            re.sub(r"^docente\(s\)\s*:", "", doc or "", flags=re.IGNORECASE)
                        ),
                        carga_horaria=int(ch) if ch and ch.isdigit() else None,
                        observacao=valor_ou_none(
                            re.sub(r"^observa\w*\s*:", "", obs or "", flags=re.IGNORECASE)
                        ),
                        removivel=_link_remover(tr) is not None,
                    )
                )
            if (pe := tabela.find("tfoot")) is not None and (
                m := re.search(r"(\d+)\s*horas", pe.get_text(" "))
            ):
                res["ch_total"] = int(m.group(1))
        elif "indeferidas" in rotulos or "negadas" in rotulos:
            res["indeferidas"] += [
                clean(td.get_text(" ")) for td in tabela.select("td") if clean(td.get_text(" "))
            ]
        elif "matriculadas" in rotulos:
            for tr in linhas_proprias(tabela):
                td = tr.find("td")
                if td is None or not _TURMA_TXT_RE.search(td.get_text(" ")):
                    continue
                turma, codigo, nome, ch = _linha_resumida(td.get_text(" "))
                res["ja_matriculadas"].append(
                    TurmaEscolhida(
                        id=_id_turma(tr),
                        codigo=codigo,
                        componente=nome,
                        turma=turma,
                        carga_horaria=ch,
                        removivel=_link_remover(tr) is not None,
                    )
                )
    return res


_QUADRO_RE = re.compile(
    r"getElementById\(\s*'(?P<id>\d+_\d+)'\s*\)\s*;?\s*if\s*\(\s*elem\s*\)\s*\{\s*"
    r"elem\.innerHTML\s*=\s*'(?P<valor>(?:[^'\\]|\\.)*)'",
)


def parse_quadro_horarios(soup: BeautifulSoup) -> dict[str, list[str]]:
    """ "Quadro de horários" da seleção: linhas "M1".."N4", ``span#<dia>_<idHorário>`` com
    "---" preenchidos por JavaScript (``elem.innerHTML = '<span ...>CÓDIGO</span>'``).
    Devolve {código: ["2M1", "2M2", ...]} (dia + turno + aula, como no código de horário)."""
    secao = _box_secao(soup, "Quadro de horários")
    if secao is None:
        return {}
    slot_por_span: dict[str, str] = {}
    for tr in secao.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if not tds or not (m := re.fullmatch(r"([MTN])(\d)", clean(tds[0].get_text(" ")))):
            continue
        for span in tr.find_all("span", id=True):
            dia = span["id"].split("_")[0]
            slot_por_span[span["id"]] = f"{dia}{m.group(1)}{m.group(2)}"
    out: dict[str, set[str]] = {}
    for m in _QUADRO_RE.finditer(str(soup)):
        codigo = clean(BeautifulSoup(m.group("valor"), "lxml").get_text(" "))
        if (slot := slot_por_span.get(m.group("id"))) and codigo:
            out.setdefault(codigo, set()).add(slot)
    return {c: sorted(v) for c, v in out.items()}


def _slots_de_codigos(codigos: list[str]) -> set[tuple[str, str, str]]:
    return {(s[0], s[1], s[2]) for s in codigos if len(s) == 3}


def _regras(soup: BeautifulSoup) -> list[str]:
    """Textos de orientação da tela (``div.descricaoOperacao``), sem dados pessoais."""
    out = []
    for d in soup.select("div.descricaoOperacao"):
        texto = anonimizar(clean_multiline(d))
        if texto and texto not in out:
            out.append(texto)
    return out


_CONCORDANCIA_RE = re.compile(r"concordancia", re.IGNORECASE)


def _pendencias(soup: BeautifulSoup) -> list[str]:
    out = []
    if soup.find("input", id=_CONCORDANCIA_RE) or soup.find(
        "input", attrs={"name": _CONCORDANCIA_RE}
    ):
        out.append(
            "O SIGAA exige declarar ciência do Regulamento dos Cursos de Graduação antes de "
            "iniciar a matrícula. O sigaa-mcp não faz essa declaração: marque a opção no "
            "próprio SIGAA (Ensino > Matrícula On-Line) e depois use esta ferramenta."
        )
    texto = normalizar(soup.get_text(" "))
    if "necessario atualizar seus dados pessoais" in texto:
        out.append(
            "O SIGAA exige atualizar os dados pessoais antes da matrícula; faça isso no SIGAA."
        )
    return out


def _botao(soup: BeautifulSoup, padrao: str) -> tuple[Tag, Tag] | None:
    """(form, botão submit) do primeiro formulário com botão cujo texto casa ``padrao``."""
    for form in soup.find_all("form"):
        if (b := jsf.botao_por_valor(form, padrao)) is not None:
            return form, b
    return None


def _periodo(soup: BeautifulSoup) -> str | None:
    for h in soup.find_all(["h2", "caption"]):
        t = clean(h.get_text(" "))
        if "matr" in t.lower() and (p := normalizar_periodo(t)):
            return p
    return None


_INICIAR = r"^Iniciar sele[çc][ãa]o de turmas$"
_BUSCAR = r"^Buscar$"
_CONFIRMAR_FINAL = r"^Confirmar Matr[íi]culas?$"


def tipo_de_tela(soup: BeautifulSoup) -> str:
    """Qual tela do fluxo de matrícula o SIGAA devolveu."""
    if soup.find("input", attrs={"type": re.compile("^password$", re.IGNORECASE)}) is not None:
        return "confirmacao"
    if _botao(soup, _INICIAR) is not None:
        return "instrucoes"
    if soup.find("input", id=re.compile(r"txtCodigo$")) is not None and _botao(soup, _BUSCAR):
        return "busca"
    if _box_secao(soup, "Turmas selecionadas") is not None:
        return "selecionadas"
    for cap in soup.find_all("caption"):
        t = normalizar(cap.get_text(" "))
        if "turmas de ferias abertas" in t:
            return "ferias"
        if "flexibilizacao de pre-requisito" in t:
            return "flexibilizacao"
    if soup.find("input", attrs={"name": "selecaoTurmas"}) is not None or _tabelas_turmas(soup):
        return "selecao"
    if eh_portal(soup):
        return "portal"
    return "desconhecida"


def parse_tela(html: str, tipo: str = "regular") -> TelaMatricula:
    """Qualquer tela do fluxo (pura). Fora do período o SIGAA volta ao portal com "Ops!":
    lista vazia + mensagens. Página desconhecida sem mensagem nenhuma -> ``SigaaError``."""
    soup = soup_of(html)
    tela = TelaMatricula(tipo=tipo, tela=tipo_de_tela(soup))
    tela.mensagens = [anonimizar(m) for m in extract_messages(soup)]
    tela.pendencias = _pendencias(soup)
    if tela.tela in {"portal", "desconhecida"}:
        if not tela.mensagens:
            raise SigaaError(
                "Tela de matrícula não reconhecida na resposta do SIGAA (o layout mudou?)."
            )
        return tela
    tela.periodo = _periodo(soup)
    tela.regras = _regras(soup)
    tela.ofertadas = parse_turmas_oferecidas(soup)
    sel = parse_selecionadas(soup)
    tela.selecionadas = sel["selecionadas"]
    tela.ja_matriculadas = sel["ja_matriculadas"]
    tela.indeferidas = sel["indeferidas"]
    tela.ch_total_selecionada = sel.get("ch_total")
    tela.quadro = parse_quadro_horarios(soup)
    for e in tela.selecionadas + tela.ja_matriculadas:
        if not e.horario and (slots := tela.quadro.get(e.codigo or "")):
            e.horario = " ".join(slots)
    return tela


def juntar_telas(selecao: TelaMatricula, ofertas: TelaMatricula) -> TelaMatricula:
    """Tela "Turmas selecionadas" + tela de turmas do currículo (aberta a partir dela)."""
    selecao.ofertadas = ofertas.ofertadas
    selecao.regras += [r for r in ofertas.regras if r not in selecao.regras]
    selecao.mensagens += [m for m in ofertas.mensagens if m not in selecao.mensagens]
    return selecao


def marcar_selecao(tela: TelaMatricula) -> TelaMatricula:
    """Marca ofertadas já selecionadas e calcula choques de horário com as escolhidas."""
    ids = {t.id for t in tela.selecionadas + tela.ja_matriculadas if t.id}
    chaves = {(t.codigo, (t.turma or "").lstrip("0")) for t in tela.selecionadas}
    escolhidas = {
        t.codigo: _slots_de_codigos(tela.quadro.get(t.codigo or "", []))
        for t in tela.selecionadas + tela.ja_matriculadas
        if t.codigo
    }
    for o in tela.ofertadas:
        if o.id in ids or (o.codigo, (o.turma or "").lstrip("0")) in chaves:
            o.ja_selecionada = True
            continue
        mine = slots_horario(o.horario)
        o.choque_de_horario_com = sorted(
            c for c, s in escolhidas.items() if c != o.codigo and s & mine
        )
    return tela


def filtrar(tela: TelaMatricula, componente: str | None) -> TelaMatricula:
    """Cópia da tela só com as ofertadas do componente (código exato ou trecho do nome)."""
    if not componente or not componente.strip():
        return tela
    alvo = normalizar(componente)
    ofertadas = [
        t
        for t in tela.ofertadas
        if alvo == normalizar(t.codigo) or alvo in normalizar(t.componente)
    ]
    return replace(tela, ofertadas=ofertadas)


# --------------------------------------------------------------------------- confirmação


@dataclass
class FormConfirmacao:
    """Formulário final ("Confirme Seus Dados" + botão de confirmar)."""

    form_id: str
    action: str
    dados: dict[str, Any]  # campos que o navegador enviaria (hidden...), sem botões
    campo_senha: str | None
    desconhecidos: list[str]  # rótulos de campos que o sigaa-mcp não preenche
    botao: tuple[str, str]  # (name, value) do botão de confirmar


def _rotulo_campo(form: Tag, el: Tag) -> str:
    tr = el.find_parent("tr")
    th = tr.find("th") if tr is not None else None
    if th is not None and clean(th.get_text(" ")):
        return clean(th.get_text(" ")).rstrip(": ")
    if el.get("id") and (lab := form.find("label", attrs={"for": el["id"]})):
        return clean(lab.get_text(" "))
    return clean(el.get("title") or el.get("name") or el.name)


def parse_form_confirmacao(html: str, botao: str = _CONFIRMAR_FINAL) -> FormConfirmacao | None:
    """Formulário com o botão final (``botao``): campos ocultos, o de senha e os campos
    visíveis que o sigaa-mcp não sabe preencher (data de nascimento, CPF, termos...)."""
    achado = _botao(soup_of(html), botao)
    if achado is None:
        return None
    form, b = achado
    senha = None
    desconhecidos = []
    for el in form.find_all(["input", "select", "textarea"]):
        tipo = (el.get("type") or "text").lower() if el.name == "input" else el.name
        if tipo in {"hidden", "submit", "button", "image", "reset"}:
            continue
        if tipo == "password" and senha is None:
            senha = el.get("name")
            continue
        desconhecidos.append(_rotulo_campo(form, el))
    dados = {k: v for k, v in jsf.form_fields(form).items() if k != senha}
    return FormConfirmacao(
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        dados=dados,
        campo_senha=senha,
        desconhecidos=desconhecidos,
        botao=(b["name"], b.get("value") or ""),
    )


def parse_turmas_confirmacao(html: str) -> list[dict[str, Any]]:
    """Turmas listadas na tela de confirmação (resumo da solicitação ou confirmação da
    extraordinária): [{codigo, componente, turma, local, horario, carga_horaria}]."""
    soup = soup_of(html)
    out = []
    for tabela in soup.find_all("table"):
        # a caixa "Confirme Seus Dados" fica aninhada na própria tabela das turmas
        if "confirmacao" in (tabela.get("class") or []):
            continue
        cab = cabecalho_tabela(tabela)
        i_comp, i_turma = indice_coluna(cab, "componente"), indice_coluna(cab, "turma")
        if i_comp is None or i_turma is None:
            continue
        i_local, i_hor = indice_coluna(cab, "local"), indice_coluna(cab, "horario")
        for tr in linhas_proprias(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) <= max(i_comp, i_turma):
                continue
            texto = clean(tds[i_comp].get_text(" "))
            codigo, nome = separar_componente(texto)
            if not codigo:
                continue
            ch = _CH_RE.search(texto) or re.search(r"-\s*(\d+)\s*h\b", texto)
            out.append(
                {
                    "codigo": codigo,
                    "componente": nome,
                    "turma": codigo_turma(tds[i_turma].get_text(" ")),
                    "local": _celula(tds, i_local),
                    "horario": _celula(tds, i_hor),
                    "carga_horaria": int(ch.group(1)) if ch else None,
                }
            )
    return out


def numero_solicitacao(html: str) -> str | None:
    """ "Solicitação de Matrícula N° 2027.1234" (alerta de sucesso)."""
    soup = soup_of(html)
    alerta = soup.select_one("div.alert-success") or soup
    m = re.search(r"\bN\s*[°º]\s*([\d./-]*\d)", clean(alerta.get_text(" ")))
    return m.group(1) if m else None


#: Botões que a CONSULTA/PRÉVIA pode enviar (só navegam; nada é gravado).
_BOTOES_NAVEGACAO = (_INICIAR, _BUSCAR)
_CAMPOS_PROIBIDOS_NAVEGACAO = re.compile(
    r"selecaoTurmas|senha|concordancia|btnConfirmar", re.IGNORECASE
)


def eh_envio_de_navegacao(sub: jsf.FormSubmission) -> bool:
    """O POST só aperta "Iniciar seleção de turmas" ou "Buscar" (sem turmas, senha ou
    ciência do regulamento)? Usado antes de cada envio da consulta/prévia e no e2e."""
    if any(_CAMPOS_PROIBIDOS_NAVEGACAO.search(k) for k in sub.data):
        return False
    return any(
        isinstance(v, str) and any(re.search(p, clean(v), re.IGNORECASE) for p in _BOTOES_NAVEGACAO)
        for k, v in sub.data.items()
        if k not in {"javax.faces.ViewState"}
    )


# --------------------------------------------------------------------------- navegação


def _submissao_botao(pagina: httpx.Response, padrao: str, extra: dict | None = None):
    achado = _botao(soup_of(pagina.text), padrao)
    if achado is None:
        raise SigaaError("Botão esperado não encontrado na tela de matrícula (o layout mudou?).")
    form, b = achado
    dados: dict[str, Any] = jsf.form_fields(form)
    dados.update(extra or {})
    dados[b["name"]] = b.get("value") or ""
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=dados)


async def _enviar_navegacao(nav: Navegador, sub: jsf.FormSubmission) -> httpx.Response:
    if not eh_envio_de_navegacao(sub):  # defesa extra: consulta/prévia nunca grava
        raise SigaaError("Envio inesperado na consulta de matrícula; nada foi enviado.")
    return await nav.enviar(sub)


def _dados_busca(pagina: httpx.Response, componente: str) -> dict[str, str]:
    """Campos da busca de turmas com vagas remanescentes (código ou nome do componente)."""
    soup = soup_of(pagina.text)
    alvo = clean(componente).upper()
    por_codigo = re.fullmatch(_CODIGO, alvo) is not None
    sufixos = ("checkCodigo", "txtCodigo") if por_codigo else ("checkNome", "txtNome")
    dados = {}
    for suf, valor in zip(sufixos, (None, alvo), strict=True):
        el = soup.find("input", id=re.compile(rf"{suf}$"))
        if el is None or not el.get("name"):
            raise SigaaError("Formulário de busca de turmas não reconhecido (o layout mudou?).")
        dados[el["name"]] = valor if valor is not None else (el.get("value") or "true")
    return dados


@dataclass
class Abertura:
    """Telas abertas no SIGAA (a última resposta e a de ofertas, para os POSTs)."""

    tela: TelaMatricula
    pagina: httpx.Response  # última tela aberta
    selecao: httpx.Response | None = None  # "Turmas selecionadas" (fluxo solicitação)
    ofertas: httpx.Response | None = None  # tela com as turmas oferecidas


async def abrir_tela(nav: Navegador, tipo: str, componente: str | None = None) -> Abertura:
    """Portal → item "Realizar Matrícula..." → (instruções → "Iniciar seleção de turmas") →
    tela de seleção. No fluxo de solicitação, se o SIGAA abrir "Turmas selecionadas", abre
    também "Ver as turmas da estr. curricular". Na extraordinária, busca por ``componente``.
    Nada é gravado (veja ``eh_envio_de_navegacao``)."""
    t = TIPOS[tipo]
    portal = await nav.portal()
    pagina = await nav.clicar(portal, t.menu)
    tela = parse_tela(pagina.text, tipo)
    if tela.tela == "instrucoes":
        if tela.pendencias:
            return Abertura(tela, pagina)
        pagina = await _enviar_navegacao(nav, _submissao_botao(pagina, _INICIAR))
        tela = parse_tela(pagina.text, tipo)
    ab = Abertura(tela, pagina)
    if t.fluxo == "solicitacao" and tela.tela == "selecionadas":
        ab.selecao = pagina
        link = jsf.find_link(soup_of(pagina.text), "Ver as turmas da estr. curricular")
        if link is not None:
            ab.ofertas = await nav.clicar_link(pagina, link)
            ab.tela = juntar_telas(tela, parse_tela(ab.ofertas.text, tipo))
            ab.pagina = ab.ofertas
    elif tela.tela in {"selecao", "ferias", "flexibilizacao"}:
        ab.ofertas = pagina
    elif tela.tela == "busca" and componente and componente.strip():
        sub = _submissao_botao(pagina, _BUSCAR, _dados_busca(pagina, componente))
        ab.pagina = ab.ofertas = await _enviar_navegacao(nav, sub)
        ab.tela = parse_tela(ab.pagina.text, tipo)
    elif tela.tela == "busca":
        ab.tela.mensagens.append(
            "A matrícula extraordinária mostra só as turmas buscadas: informe componente "
            "(código ou nome) para buscar turmas com vagas remanescentes."
        )
    marcar_selecao(ab.tela)
    return ab


# --------------------------------------------------------------------------- prévia (pura)

_PEDIDO_RE = re.compile(
    rf"^\s*(?P<codigo>{_CODIGO})\s*(?:[-/ ]\s*(?:T(?:urma)?\s*)?(?P<turma>[A-Z0-9]{{1,6}}))?\s*$"
)


def resolver_ofertada(
    pedido: str, ofertadas: list[TurmaOferecida]
) -> tuple[TurmaOferecida | None, str | None]:
    """'DIN00047-T01' / 'DIN00047 01' / 'DIN00047' (turma única) / id -> (turma, problema)."""
    p = clean(pedido).upper()
    if p.isdigit():
        achadas = [o for o in ofertadas if o.id == p]
    elif m := _PEDIDO_RE.match(p):
        achadas = [
            o
            for o in ofertadas
            if (o.codigo or "").upper() == m.group("codigo")
            and (m.group("turma") is None or _mesma_turma(o.turma, m.group("turma")))
        ]
    else:
        return None, f"'{pedido}': use CÓDIGO-TURMA (ex.: DIN00047-T01) ou o id da turma."
    if len(achadas) == 1:
        return achadas[0], None
    if not achadas:
        return None, f"Turma '{pedido}' não está entre as turmas exibidas pelo SIGAA nesta tela."
    opcoes = ", ".join(rotulo_turma(o.codigo, o.turma) for o in achadas[:10])
    return None, f"'{pedido}' corresponde a várias turmas ({opcoes}); indique a turma."


def resolver_escolhida(
    pedido: str, escolhidas: list[TurmaEscolhida]
) -> tuple[TurmaEscolhida | None, str | None]:
    p = clean(pedido).upper()
    m = _PEDIDO_RE.match(p)
    achadas = [
        e
        for e in escolhidas
        if e.id == p
        or (
            m is not None
            and (e.codigo or "").upper() == m.group("codigo")
            and (m.group("turma") is None or _mesma_turma(e.turma, m.group("turma")))
        )
    ]
    if len(achadas) == 1:
        return achadas[0], None
    if not achadas:
        return None, f"'{pedido}' não está entre as turmas selecionadas/matriculadas."
    return None, f"'{pedido}' corresponde a várias turmas selecionadas; indique a turma."


def _resumo_ofertada(o: TurmaOferecida) -> dict[str, Any]:
    return {
        "turma": rotulo_turma(o.codigo, o.turma),
        "id": o.id,
        "componente": o.componente,
        "docente": o.docente,
        "horario": o.horario,
        "local": o.local,
        "vagas": o.vagas,
        "capacidade": o.capacidade,
    }


def _resumo_escolhida(e: TurmaEscolhida) -> dict[str, Any]:
    return {
        "turma": rotulo_turma(e.codigo, e.turma),
        "id": e.id,
        "componente": e.componente,
        "docente": e.docente,
        "carga_horaria": e.carga_horaria,
    }


@dataclass
class Plano:
    """O que ``realizar_matricula`` fará (resolvido sobre a tela do SIGAA)."""

    novas: list[TurmaOferecida] = field(default_factory=list)
    remover: list[TurmaEscolhida] = field(default_factory=list)
    permanecem: list[TurmaEscolhida] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    choques: list[dict[str, Any]] = field(default_factory=list)
    ch_total: int | None = None


def planejar(tela: TelaMatricula, turmas: list[str], remover: list[str] | None = None) -> Plano:
    """Resolve as turmas pedidas e as remoções e valida localmente (pura): turma oferecida e
    selecionável, sem componente repetido, sem choque de horário com as que ficam."""
    fluxo = TIPOS[tela.tipo].fluxo
    plano = Plano()
    remover = [r for r in (remover or []) if r and r.strip()]
    pedidas = [t for t in turmas if t and t.strip()]
    if fluxo not in FLUXOS_COM_ESCRITA:
        plano.problemas.append(
            f"realizar_matricula ainda não conclui a matrícula do tipo '{tela.tipo}' (fluxo "
            "não suportado: termo/aceite específico ou fluxo sem senha). Faça-a no próprio "
            "SIGAA; a consulta turmas_para_matricula mostra as turmas."
        )
    if tela.tela in {"portal", "desconhecida", "instrucoes"}:
        plano.problemas.append(
            "O SIGAA não abriu a tela de seleção de turmas: "
            + ("; ".join(tela.pendencias + tela.mensagens) or "motivo não informado")
        )
        return plano
    if not pedidas and not remover:
        plano.problemas.append("Informe ao menos uma turma para adicionar ou remover.")
    if fluxo == "extraordinaria":
        if len(pedidas) != 1:
            plano.problemas.append(
                "A matrícula extraordinária é feita em UMA turma por vez: informe exatamente "
                "uma turma."
            )
        if remover:
            plano.problemas.append(
                "A matrícula extraordinária não permite remover turmas (só trancamento)."
            )
    escolhidas = tela.selecionadas + tela.ja_matriculadas
    for pedido in pedidas:
        o, prob = resolver_ofertada(pedido, tela.ofertadas)
        if prob:
            plano.problemas.append(prob)
            continue
        assert o is not None
        nome = rotulo_turma(o.codigo, o.turma)
        if o.ja_selecionada or any(e.id and e.id == o.id for e in escolhidas):
            plano.avisos.append(f"{nome} já está entre as turmas selecionadas (permanece).")
            continue
        if not o.selecionavel or not o.id:
            motivo = "; ".join(o.impedimentos) or "a tela não oferece a seleção desta turma"
            plano.problemas.append(f"{nome}: o SIGAA não permite a matrícula ({motivo}).")
            continue
        if any(n.codigo == o.codigo for n in plano.novas):
            plano.problemas.append(f"Mais de uma turma pedida para o componente {o.codigo}.")
            continue
        plano.novas.append(o)
    for pedido in remover:
        e, prob = resolver_escolhida(pedido, escolhidas)
        if prob:
            plano.problemas.append(prob)
        elif e is not None and not e.removivel:
            plano.problemas.append(
                f"{rotulo_turma(e.codigo, e.turma)}: a tela não oferece remoção desta turma."
            )
        elif e is not None and e not in plano.remover:
            plano.remover.append(e)
    plano.permanecem = [e for e in escolhidas if e not in plano.remover]
    for n in plano.novas:
        if any(p.codigo == n.codigo for p in plano.permanecem):
            plano.problemas.append(
                f"{rotulo_turma(n.codigo, n.turma)}: o componente {n.codigo} já tem turma "
                "selecionada; remova-a no mesmo pedido (remover=[...])."
            )
    _choques(tela, plano)
    chs = [e.carga_horaria for e in plano.permanecem]
    if plano.novas or None in chs:
        plano.ch_total = None
    else:
        plano.ch_total = sum(c for c in chs if c)
    return plano


def _choques(tela: TelaMatricula, plano: Plano) -> None:
    """Choques de horário entre as turmas novas e as que permanecem (quadro de horários da
    tela; turmas novas pelo código de horário, ex.: "35T12")."""
    horarios: dict[str, set[tuple[str, str, str]]] = {}
    for e in plano.permanecem:
        oferta = next((o for o in tela.ofertadas if e.id and o.id == e.id), None)
        slots = slots_horario(oferta.horario) if oferta else set()
        horarios[rotulo_turma(e.codigo, e.turma)] = slots or _slots_de_codigos(
            tela.quadro.get(e.codigo or "", [])
        )
    novas = {rotulo_turma(n.codigo, n.turma): slots_horario(n.horario) for n in plano.novas}
    nomes_novas = list(novas)
    todos = {**horarios, **novas}
    nomes = list(todos)
    for i, a in enumerate(nomes):
        for b in nomes[i + 1 :]:
            comum = todos[a] & todos[b]
            if not comum:
                continue
            choque = {"turmas": [a, b], "horarios": descrever_slots(comum)}
            plano.choques.append(choque)
            if a in nomes_novas or b in nomes_novas:
                plano.problemas.append(
                    f"Choque de horário entre {a} e {b} ({', '.join(choque['horarios'])})."
                )


# --------------------------------------------------------------------------- escrita

AVISO_MATRICULA = (
    "NADA foi feito ainda. A matrícula é um ATO OFICIAL: depois de confirmada, a solicitação "
    "vai para o processamento do SIGAA e as turmas só podem ser alteradas no próprio período "
    "de matrícula ou no de ajuste (rematrícula). Mostre esta prévia ao usuário e peça "
    "confirmação explícita."
)
AVISO_EXTRAORDINARIA = (
    "NADA foi feito ainda. A matrícula extraordinária é um ATO OFICIAL e IMEDIATO: ao "
    "confirmar, o estudante fica MATRICULADO (sem processamento), por ordem de chegada; não "
    "dá para desistir depois a não ser por TRANCAMENTO, e as faltas das aulas anteriores "
    "contam. Mostre esta prévia ao usuário e peça confirmação explícita."
)


def _senha_configurada(nav: Navegador) -> str:
    """Senha do login (``SIGAA_SENHA``), pedida pelo SIGAA em "Confirme Seus Dados". O
    núcleo não expõe a senha; lida do cliente da sessão. Nunca vai para prévia/log."""
    return str(getattr(getattr(nav, "_c", None), "_senha", "") or "")


def _recusa(msgs: list[str], contexto: str) -> dict[str, Any]:
    return {"confirmado": False, "mensagens": [f"{contexto} (nada foi gravado)", *msgs]}


def _erros(html: str) -> list[str]:
    return [anonimizar(m) for m in mensagens_por_tipo(html)["erros"]]


def _chaves(itens: list[Any]) -> set[tuple[str, str]]:
    out = set()
    for i in itens:
        cod = i["codigo"] if isinstance(i, dict) else i.codigo
        tur = i["turma"] if isinstance(i, dict) else i.turma
        out.add(((cod or "").upper(), (tur or "").upper().lstrip("0")))
    return out


def _confirmacao(pagina: httpx.Response, senha: str) -> tuple[jsf.FormSubmission | None, list[str]]:
    """Submissão do botão final com a senha, ou (None, problemas)."""
    f = parse_form_confirmacao(pagina.text)
    if f is None:
        return None, ["a tela de confirmação não tem o botão 'Confirmar Matrícula(s)'"]
    if f.desconhecidos:
        return None, [
            "a tela de confirmação pediu campos que o sigaa-mcp não preenche: "
            + ", ".join(f.desconhecidos)
        ]
    if f.campo_senha is None:
        return None, ["a tela de confirmação não pediu a senha (fluxo diferente do esperado)"]
    if not senha:
        return None, ["senha do SIGAA não configurada no servidor (SIGAA_SENHA)"]
    dados = {**f.dados, f.campo_senha: senha, f.botao[0]: f.botao[1]}
    url = urljoin(str(pagina.url), f.action or str(pagina.url))
    return jsf.FormSubmission(url=url, data=dados), []


async def _conferir_comprovante(
    nav: Navegador, tipo: str, antes: set[tuple[str, str]], esperado: set[tuple[str, str]]
) -> dict[str, Any]:
    """Lê o comprovante depois de confirmar e diz o que mudou (nunca lança exceção)."""
    try:
        portal = await nav.portal()
        r = await nav.clicar(portal, mat.ITENS[mat.TIPOS_COMPROVANTE[TIPOS[tipo].comprovante]])
        comp = mat.parse_comprovante(r.text, TIPOS[tipo].comprovante)
    except (SigaaError, httpx.HTTPError) as e:
        return {"lido": False, "aviso": f"Não foi possível ler o comprovante ({type(e).__name__})."}
    depois = _chaves(comp.turmas)
    rot = lambda s: sorted(rotulo_turma(c, t) for c, t in s)
    return {
        "lido": True,
        "numero": comp.numero,
        "periodo": comp.periodo,
        "turmas": [
            {
                "turma": rotulo_turma(t.codigo, t.turma),
                "componente": t.componente,
                "situacao": t.situacao,
            }
            for t in comp.turmas
        ],
        "adicionadas": rot(depois - antes),
        "removidas": rot(antes - depois),
        "esperadas_ausentes": rot(esperado - depois),
        "mensagens": comp.mensagens,
    }


async def _executar_solicitacao(
    nav: Navegador, ab: Abertura, plano: Plano, tipo: str
) -> dict[str, Any]:
    """Adiciona/remove na seleção da sessão, abre o resumo e só então confirma com a senha
    (único POST que grava). Qualquer divergência antes disso -> recusa sem gravar."""
    pagina = ab.pagina
    if plano.novas:
        if ab.ofertas is None:
            raise SigaaError("Tela de turmas do currículo não aberta; nada foi enviado.")
        link = jsf.find_link(soup_of(ab.ofertas.text), "Adicionar turmas selecionadas")
        acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link is not None else None
        if acao is None:
            raise SigaaError(
                "Botão 'Adicionar turmas selecionadas' não encontrado; nada foi enviado."
            )
        sub = jsf.build_submission(soup_of(ab.ofertas.text), acao, str(ab.ofertas.url))
        sub.data["selecaoTurmas"] = [n.id for n in plano.novas if n.id]
        pagina = await nav.enviar(sub)
        if erros := _erros(pagina.text):
            return _recusa(erros, "O SIGAA não aceitou as turmas")
    elif plano.remover:
        link = jsf.find_link(soup_of(pagina.text), "Ver as turmas selecionadas")
        if link is not None:
            pagina = await nav.clicar_link(pagina, link)
    for e in plano.remover:
        soup = soup_of(pagina.text)
        alvo = next(
            (
                _link_remover(tr)
                for tr in soup.find_all("tr")
                if tr.find("tr") is None and _id_turma(tr) == e.id and _link_remover(tr)
            ),
            None,
        )
        if alvo is None:
            return _recusa([], f"Link de remoção de {rotulo_turma(e.codigo, e.turma)} não achado")
        pagina = await nav.clicar_link(pagina, alvo)
        if erros := _erros(pagina.text):
            return _recusa(erros, "O SIGAA não removeu a turma")
    tela = parse_tela(pagina.text, tipo)
    esperado = _chaves(plano.permanecem) | _chaves(plano.novas)
    atual = _chaves(tela.selecionadas + tela.ja_matriculadas)
    if tela.tela != "selecionadas" or atual != esperado:
        detalhe = (
            f"esperado: {sorted(rotulo_turma(*k) for k in esperado)}; "
            f"no SIGAA: {sorted(rotulo_turma(*k) for k in atual)}"
        )
        return _recusa([detalhe], "A seleção de turmas no SIGAA ficou diferente da prévia")
    link = jsf.find_link_por_titulo(soup_of(pagina.text), r"^Confirmar matr", somente_jsf=True)
    if link is None:
        return _recusa([], "Link 'Confirmar matrículas' não encontrado")
    resumo = await nav.clicar_link(pagina, link)
    if erros := _erros(resumo.text):
        return _recusa(erros, "O SIGAA recusou a submissão")
    listadas = _chaves(parse_turmas_confirmacao(resumo.text))
    if listadas != esperado:
        return _recusa(
            [f"no resumo: {sorted(rotulo_turma(*k) for k in listadas)}"],
            "O resumo da matrícula no SIGAA difere da prévia",
        )
    sub, probs = _confirmacao(resumo, _senha_configurada(nav))
    if sub is None:
        return _recusa(probs, "Matrícula NÃO confirmada")
    final = await nav.enviar(sub)  # ÚNICO POST QUE GRAVA
    res = resultado_operacao(final.text)
    res["numero_solicitacao"] = numero_solicitacao(final.text) if res["confirmado"] else None
    res["mensagens"] = [anonimizar(m) for m in res.get("mensagens", [])]
    if res["confirmado"] is not False:
        antes = _chaves(ab.tela.selecionadas + ab.tela.ja_matriculadas)
        res["comprovante"] = await _conferir_comprovante(nav, tipo, antes, esperado)
    return res


async def _executar_extraordinaria(
    nav: Navegador, ab: Abertura, plano: Plano, tipo: str
) -> dict[str, Any]:
    """ "Selecionar turma" (abre a confirmação) → senha + "Confirmar Matrícula" (grava)."""
    alvo = plano.novas[0]
    soup = soup_of(ab.pagina.text)
    link = next(
        (
            a
            for tr in soup.find_all("tr")
            if tr.find("tr") is None and _id_turma(tr) == alvo.id
            for a in tr.find_all("a")
            if _SELECIONAR_RE.search(jsf.titulo_link(a)) and "jsfcljs" in (a.get("onclick") or "")
        ),
        None,
    )
    if link is None:
        raise SigaaError("Link 'Selecionar turma' não encontrado; nada foi enviado.")
    conf = await nav.clicar_link(ab.pagina, link)
    if erros := _erros(conf.text):
        return _recusa(erros, "O SIGAA não aceitou a turma")
    if _chaves(parse_turmas_confirmacao(conf.text)) != _chaves([alvo]):
        return _recusa([], "A turma na confirmação do SIGAA difere da prévia")
    sub, probs = _confirmacao(conf, _senha_configurada(nav))
    if sub is None:
        return _recusa(probs, "Matrícula NÃO confirmada")
    final = await nav.enviar(sub)  # ÚNICO POST QUE GRAVA
    res = resultado_operacao(final.text)
    res["mensagens"] = [anonimizar(m) for m in res.get("mensagens", [])]
    if res["confirmado"] is not False:
        res["comprovante"] = await _conferir_comprovante(nav, tipo, set(), _chaves([alvo]))
    return res


# --------------------------------------------------------------------------- ferramentas


def _saida_tela(tela: TelaMatricula) -> dict[str, Any]:
    d = to_dict(tela)
    d.pop("quadro", None)
    return d


@ferramenta(SOMENTE_LEITURA)
async def turmas_para_matricula(
    tipo: str = "regular", componente: str | None = None, atualizar: bool = False
) -> Any:
    """Turmas oferecidas para matrícula on-line (Ensino > Matrícula On-Line > Realizar
    Matrícula...). Somente consulta: abre a tela de seleção de turmas sem selecionar nada.

    Retorna a tela aberta, o período, as turmas oferecidas (id, código do componente,
    componente, turma, docente, horário, local, vagas/capacidade, se é selecionável, os
    impedimentos exibidos pelo SIGAA, choque de horário com as já escolhidas e se já está
    selecionada), as turmas já selecionadas/matriculadas (com carga horária e total), as
    indeferidas, as regras exibidas na tela, pendências (ex.: declarar ciência do
    regulamento) e as mensagens do SIGAA. Fora do período, a lista vem vazia com a
    mensagem "Ops! ..." do SIGAA.

    Args:
        tipo: "regular" (Realizar Matrícula, padrão), "ferias", "suplementar",
            "extraordinaria", "extraordinaria_ferias", "extraordinaria_suplementar" ou
            "flexibilizacao" (com flexibilização de pré-requisito).
        componente: filtra por código (ex.: DIN00047) ou trecho do nome. Na extraordinária
            é obrigatório: é o critério da busca de turmas com vagas remanescentes.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    t = normalizar_tipo(tipo)
    extra = TIPOS[t].fluxo == "extraordinaria"
    chave = f"matricula_online:{t}" + (f":{normalizar(componente)}" if extra and componente else "")

    async def f() -> TelaMatricula:
        async with get_client().navegar() as nav:
            return (await abrir_tela(nav, t, componente if extra else None)).tela

    tela = await cached(chave, f, atualizar)
    return _saida_tela(filtrar(tela, None if extra else componente))


@ferramenta(ESCRITA)
async def realizar_matricula(
    turmas: list[str],
    tipo: str = "regular",
    remover: list[str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Faz a matrícula on-line do estudante (AÇÃO DE ESCRITA, ATO OFICIAL): seleciona as
    turmas pedidas, remove as indicadas, revisa e confirma com a senha do login.

    Sem confirmar=true NADA é feito: devolve uma prévia (turmas que serão solicitadas, as que
    permanecem, as removidas, carga horária, choques de horário e problemas detectados) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os MESMOS
    parâmetros, confirmar=true e o token_confirmacao depois da confirmação explícita dele.
    Nunca confirme por conta própria. A senha é a do login, configurada no servidor (nunca
    pedida nem exibida); se o SIGAA pedir outro dado (CPF, data de nascimento, termo), a
    matrícula NÃO é confirmada. Se a resposta trouxer resultado_incerto, NÃO repita: confira
    com comprovante_matricula(atualizar=true). Use turmas_para_matricula antes para ver as
    turmas e os ids.

    Suporta "regular" e "suplementar" (várias turmas; a solicitação vai para o
    processamento) e as extraordinárias (uma turma por vez; matrícula imediata, sem
    remoção). Férias e flexibilização de pré-requisito: só consulta, por enquanto.

    Args:
        turmas: turmas a adicionar: "CÓDIGO-TURMA" (ex.: "DIN00047-T01"), "CÓDIGO" se o
            componente tiver uma turma só, ou o id da turma (de turmas_para_matricula).
        tipo: "regular" (padrão), "suplementar", "extraordinaria", "extraordinaria_ferias",
            "extraordinaria_suplementar" (ferias e flexibilizacao: não suportados).
        remover: turmas já selecionadas a remover da seleção (mesmo formato), se o fluxo
            permitir.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    t = normalizar_tipo(tipo)
    turmas = [x for x in (turmas or []) if isinstance(x, str)]
    fluxo = TIPOS[t].fluxo
    componente = None
    if fluxo == "extraordinaria" and turmas:
        m = _PEDIDO_RE.match(clean(turmas[0]).upper())
        componente = m.group("codigo") if m else None
    async with get_client().navegar() as nav:
        ab = await abrir_tela(nav, t, componente)
        plano = planejar(ab.tela, turmas, remover)
        extraordinaria = fluxo == "extraordinaria"
        previa: dict[str, Any] = {
            "tipo": t,
            "periodo": ab.tela.periodo,
            "turmas_solicitadas": [_resumo_ofertada(o) for o in plano.novas],
            "turmas_que_permanecem": [_resumo_escolhida(e) for e in plano.permanecem],
            "turmas_removidas": [_resumo_escolhida(e) for e in plano.remover],
            "carga_horaria_total": plano.ch_total,
            "carga_horaria_observacao": None
            if plano.ch_total is not None
            else "A tela de seleção não mostra a carga horária das turmas novas; o total "
            "aparece no comprovante depois da confirmação.",
            "choques_de_horario": plano.choques,
            "avisos": plano.avisos + ab.tela.pendencias,
            "mensagens_do_sigaa": ab.tela.mensagens,
            "confirmacao": "senha do login, configurada no servidor (não exibida)",
            "efeito": "matrícula imediata (MATRICULADO), sem processamento"
            if extraordinaria
            else "solicitação de matrícula enviada para o processamento do SIGAA",
        }

        async def executar() -> dict[str, Any]:
            if extraordinaria:
                return await _executar_extraordinaria(nav, ab, plano, t)
            return await _executar_solicitacao(nav, ab, plano, t)

        return await acao_escrita(
            previa=previa,
            problemas=plano.problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": t,
                "turmas": sorted(o.id or "" for o in plano.novas),
                "remover": sorted(e.id or rotulo_turma(e.codigo, e.turma) for e in plano.remover),
            },
            executar=executar,
            aviso=AVISO_EXTRAORDINARIA if extraordinaria else AVISO_MATRICULA,
            consulta="comprovante_matricula(atualizar=true)",
            cache_prefixo="matricula",
            chave="matriculado",
            recusa="O SIGAA recusou a matrícula",
            sem_confirmacao="O SIGAA não exibiu a confirmação da matrícula; confira com "
            "comprovante_matricula(atualizar=true) antes de qualquer nova tentativa.",
        )
