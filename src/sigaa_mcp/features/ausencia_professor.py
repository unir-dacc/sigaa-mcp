"""Avisar Ausência do Professor: consultar o formulário e enviar o aviso (AÇÃO DE ESCRITA).

Origem: portal do discente, menu *Outros > Avisar Ausência do Professor*
(``/sigaa/ensino/aviso_falta/discente/form.jsf``, ``form#formDenuncia``). Escolher a
disciplina recarrega o formulário (``onchange="submit()"``, só leitura) com os docentes e as
datas de aula; "Notificar" envia o aviso, que o SIGAA diz ser anônimo e encaminhado ao chefe
do departamento da disciplina e à PROGRAD. Mapeamento em ``docs/features/ausencia_professor.md``.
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
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    normalizar,
    parse_turmas_portal,
    resultado_operacao,
    soup_of,
)

MENU = "Avisar Ausência do Professor"
_BOTAO_RE = re.compile(r"notificar|enviar|avisar", re.IGNORECASE)
_SELECIONE_RE = re.compile(r"selecione", re.IGNORECASE)
_DATA_BR_RE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATA_ISO_RE = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")
#: Rótulo (th) de cada campo -> chave interna.
_ROTULOS = {
    "disciplina": "disciplina",
    "turma": "disciplina",
    "professor": "docente",
    "docente": "docente",
    "data": "data",
    "observa": "observacao",
}
DESTINO_PADRAO = (
    "Segundo o SIGAA, a notificação é anônima e vai para o Chefe do Departamento "
    "responsável pela disciplina e para a PROGRAD."
)


# --------------------------------------------------------------------------- modelos


@dataclass
class Opcao:
    valor: str
    rotulo: str
    selecionada: bool = False


@dataclass
class FormularioAusencia:
    form_id: str
    action: str
    campos: dict[str, str]  # chave interna (disciplina/docente/data/observacao) -> name
    obrigatorios: list[str]  # rótulos marcados como obrigatórios
    rotulos: dict[str, str]  # chave interna -> rótulo exibido
    botao: tuple[str, str] | None
    disciplinas: list[Opcao] = field(default_factory=list)
    docentes: list[Opcao] = field(default_factory=list)
    datas: list[Opcao] = field(default_factory=list)  # sem repetição, na ordem do SIGAA
    descricao: str | None = None  # texto explicativo do SIGAA (anonimato, destinatários)


# --------------------------------------------------------------------------- parsers (puros)


_norm = normalizar


def _opcoes(sel: Tag | None, *, unicas: bool = False) -> list[Opcao]:
    if sel is None:
        return []
    out: list[Opcao] = []
    vistos: set[str] = set()
    for o in sel.find_all("option"):
        valor = (o.get("value") or "").strip()
        rotulo = clean(o.get_text(" "))
        if not valor or valor == "0" or _SELECIONE_RE.search(rotulo):
            continue
        if unicas and valor in vistos:
            continue
        vistos.add(valor)
        out.append(Opcao(valor, rotulo, o.has_attr("selected")))
    return out


def _chave_rotulo(rotulo: str) -> str | None:
    r = _norm(rotulo)
    for prefixo, chave in _ROTULOS.items():
        if r.startswith(prefixo):
            return chave
    return None


def parse_formulario(html: str | BeautifulSoup) -> FormularioAusencia | None:
    """Formulário "Avisar Ausência do Professor"; ``None`` se o SIGAA não o exibiu
    (ex.: voltou ao portal com "Ops! ..."). Campos achados pelo rótulo (``th``) da linha,
    com o ``name`` como alternativa."""
    soup = soup_of(html) if isinstance(html, str) else html
    for form in soup.find_all("form"):
        campos: dict[str, str] = {}
        rotulos: dict[str, str] = {}
        obrigatorios: list[str] = []
        tags: dict[str, Tag] = {}
        for tr in form.find_all("tr"):
            th = tr.find("th")
            ctrl = tr.find(["select", "textarea"])
            if th is None or ctrl is None or not ctrl.get("name"):
                continue
            rotulo = clean(th.get_text(" ")).rstrip(": ").strip()
            chave = _chave_rotulo(rotulo)
            if chave is None or chave in campos:
                continue
            campos[chave], rotulos[chave], tags[chave] = ctrl["name"], rotulo, ctrl
            classes = set(th.get("class") or [])
            if classes & {"required", "obrigatorio"}:
                obrigatorios.append(rotulo)
        for ctrl in form.find_all(["select", "textarea"]):
            nome = ctrl.get("name") or ""
            chave = _chave_rotulo(nome.rsplit(":", 1)[-1])
            if chave and chave not in campos:
                campos[chave], tags[chave] = nome, ctrl
                rotulos.setdefault(chave, chave)
        if "disciplina" not in campos or "docente" not in campos:
            continue
        botao = next(
            (
                b
                for b in form.find_all("input", attrs={"type": "submit"})
                if b.get("name") and _BOTAO_RE.search(b.get("value") or "")
            ),
            None,
        )
        desc = soup.select_one("#ajuda, div.descricaoOperacao")
        data = tags.get("data")
        return FormularioAusencia(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            campos=campos,
            obrigatorios=obrigatorios,
            rotulos=rotulos,
            botao=(botao["name"], botao.get("value", "")) if botao is not None else None,
            disciplinas=_opcoes(tags.get("disciplina")),
            docentes=_opcoes(tags.get("docente")),
            datas=_opcoes(
                data if data is not None and data.name == "select" else None, unicas=True
            ),
            descricao=(clean(desc.get_text(" ")) or None) if desc is not None else None,
        )
    return None


def normalizar_data(texto: str | None) -> str | None:
    """'dd/mm/aaaa' ou 'aaaa-mm-dd' -> 'dd/mm/aaaa' (data válida); senão ``None``."""
    if not texto:
        return None
    if m := _DATA_BR_RE.match(texto):
        d, mes, a = m.groups()
    elif m := _DATA_ISO_RE.match(texto):
        a, mes, d = m.groups()
    else:
        return None
    try:
        return datetime(int(a), int(mes), int(d)).strftime("%d/%m/%Y")
    except ValueError:
        return None


def _iso(data_br: str) -> str | None:
    try:
        return datetime.strptime(data_br, "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def escolher_disciplina(
    opcoes: list[Opcao], turma: str, turmas_portal: dict[str, str] | None = None
) -> Opcao:
    """Disciplina pelo código (via "Minhas turmas" do portal: código -> nome) ou pelo nome
    (exato ou trecho único, sem diferenciar acentos/maiúsculas)."""
    if not opcoes:
        raise SigaaError("O formulário não oferece nenhuma disciplina para avisar ausência.")
    alvo = _norm(turma)
    if not alvo:
        raise SigaaError("Informe a turma (código ou nome; veja turmas_ausencia).")
    nomes = [alvo]
    for codigo, nome in (turmas_portal or {}).items():
        if _norm(codigo) == alvo:
            nomes.insert(0, _norm(nome))
    for n in nomes:
        exatas = [o for o in opcoes if _norm(o.rotulo) == n]
        if len(exatas) == 1:
            return exatas[0]
    parciais = [o for o in opcoes if alvo in _norm(o.rotulo)]
    if len(parciais) == 1:
        return parciais[0]
    lista = "; ".join(o.rotulo for o in (parciais or opcoes))
    if parciais:
        raise SigaaError(f"Turma '{turma}' é ambígua; opções: {lista}")
    raise SigaaError(f"Turma '{turma}' não está no formulário de aviso. Disciplinas: {lista}")


def escolher_docente(opcoes: list[Opcao], docente: str | None) -> tuple[Opcao | None, str | None]:
    """(docente, problema). Sem ``docente``: o único oferecido; trecho único do nome."""
    if not opcoes:
        return None, "O SIGAA não listou nenhum docente para esta disciplina."
    if not docente or not docente.strip():
        if len(opcoes) == 1:
            return opcoes[0], None
        nomes = "; ".join(o.rotulo for o in opcoes)
        return None, f"A disciplina tem mais de um docente; informe docente. Opções: {nomes}"
    alvo = _norm(docente)
    exatos = [o for o in opcoes if _norm(o.rotulo) == alvo]
    candidatos = exatos or [o for o in opcoes if alvo in _norm(o.rotulo)]
    if len(candidatos) == 1:
        return candidatos[0], None
    nomes = "; ".join(o.rotulo for o in (candidatos or opcoes))
    if candidatos:
        return None, f"Docente '{docente}' é ambíguo; opções: {nomes}"
    return None, f"Docente '{docente}' não leciona esta disciplina no SIGAA. Opções: {nomes}"


def escolher_data(opcoes: list[Opcao], data: str) -> tuple[Opcao | None, str | None]:
    """(data oferecida, problema). Aceita dd/mm/aaaa ou aaaa-mm-dd."""
    norm = normalizar_data(data)
    if norm is None:
        return None, f"Data '{data}' inválida; use dd/mm/aaaa."
    for o in opcoes:
        if o.valor == norm:
            return o, None
    if not opcoes:
        return None, "O SIGAA não oferece nenhuma data de aula para esta disciplina."
    ultimas = ", ".join(o.valor for o in opcoes[-8:])
    return None, (
        f"{norm} não é uma data de aula oferecida pelo SIGAA para esta disciplina "
        f"(últimas: {ultimas}; veja turmas_ausencia)."
    )


def _datas(opcoes: list[Opcao]) -> list[dict[str, Any]]:
    return [{"data": o.valor, "data_iso": _iso(o.valor), "dia": o.rotulo} for o in opcoes]


def _campos(f: FormularioAusencia) -> list[dict[str, Any]]:
    out = []
    for chave in ("disciplina", "docente", "data", "observacao"):
        if chave in f.campos:
            rotulo = f.rotulos.get(chave, chave)
            out.append({"campo": chave, "rotulo": rotulo, "obrigatorio": rotulo in f.obrigatorios})
    return out


def montar_envio(
    pagina_html: str,
    base_url: str,
    f: FormularioAusencia,
    disciplina: Opcao,
    docente: Opcao,
    data: Opcao,
    observacao: str,
) -> jsf.FormSubmission:
    """POST "Notificar" (sobre o formulário já recarregado com a disciplina)."""
    form = jsf.find_form(soup_of(pagina_html), f.form_id)
    dados = jsf.form_fields(form)
    dados[f.campos["disciplina"]] = disciplina.valor
    dados[f.campos["docente"]] = docente.valor
    if "data" in f.campos:
        dados[f.campos["data"]] = data.valor
    if "observacao" in f.campos:
        dados[f.campos["observacao"]] = observacao
    if f.botao:
        dados[f.botao[0]] = f.botao[1]
    return jsf.FormSubmission(url=urljoin(base_url, f.action or base_url), data=dados)


# --------------------------------------------------------------------------- navegação


def _link_recarregar(form_id: str, campo: str, valor: str) -> Tag:
    """``<a>`` sintético equivalente ao ``onchange="submit()"`` do select (só recarrega o
    formulário com o valor escolhido; não é o botão de envio)."""
    if "'" in valor or "'" in campo or "'" in form_id:
        raise SigaaError("Valor de opção em formato inesperado no formulário.")
    html = (
        f'<a href="#" onclick="jsfcljs(document.getElementById(\'{form_id}\'),'
        f"{{'{campo}':'{valor}'}},'');return false\">recarregar</a>"
    )
    return BeautifulSoup(html, "html.parser").a


async def _abrir(nav: Navegador) -> tuple[httpx.Response, httpx.Response]:
    portal = await nav.portal()
    return portal, await nav.clicar(portal, MENU)


async def _selecionar(
    nav: Navegador, pagina: httpx.Response, f: FormularioAusencia, disciplina: Opcao
) -> tuple[httpx.Response, FormularioAusencia]:
    link = _link_recarregar(f.form_id, f.campos["disciplina"], disciplina.valor)
    nova = await nav.clicar_link(pagina, link)
    f2 = parse_formulario(nova.text)
    if f2 is None:
        msgs = extract_messages(nova.text)
        raise SigaaError(
            "O SIGAA não reexibiu o formulário após escolher a disciplina"
            + (f": {' '.join(msgs)}" if msgs else " (o layout mudou?).")
        )
    return nova, f2


def _turmas_portal(html: str) -> dict[str, str]:
    return {t.codigo: t.nome for t in parse_turmas_portal(html) if t.codigo}


def _sem_formulario(pagina: httpx.Response) -> SigaaError:
    msgs = extract_messages(pagina.text)
    return SigaaError(
        "Formulário 'Avisar Ausência do Professor' indisponível"
        + (f": {' '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
    )


async def dados_turmas(client: Any, turma: str | None) -> dict[str, Any]:
    async with client.navegar() as nav:
        portal, pagina = await _abrir(nav)
        f = parse_formulario(pagina.text)
        if f is None:
            msgs = extract_messages(pagina.text)
            if msgs:
                return {"disponivel": False, "turmas": [], "mensagens": msgs}
            raise _sem_formulario(pagina)
        mapa = _turmas_portal(portal.text)
        por_nome = {_norm(n): c for c, n in mapa.items()}
        out: dict[str, Any] = {
            "disponivel": True,
            "turmas": [
                {"nome": o.rotulo, "codigo": por_nome.get(_norm(o.rotulo))} for o in f.disciplinas
            ],
            "campos": _campos(f),
            "destino": f.descricao or DESTINO_PADRAO,
            "mensagens": extract_messages(pagina.text),
        }
        if turma:
            disc = escolher_disciplina(f.disciplinas, turma, mapa)
            _, f2 = await _selecionar(nav, pagina, f, disc)
            out["turma"] = {
                "nome": disc.rotulo,
                "codigo": por_nome.get(_norm(disc.rotulo)),
                "docentes": [o.rotulo for o in f2.docentes],
                "datas": _datas(f2.datas),
            }
        return out


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def turmas_ausencia(turma: str | None = None, atualizar: bool = False) -> Any:
    """O que o formulário "Avisar Ausência do Professor" do SIGAA oferece (não envia nada).

    Origem: portal do discente > Outros > Avisar Ausência do Professor. Sem turma: lista as
    turmas (nome e código, quando identificado) em que é possível avisar ausência, os campos
    do formulário (e quais são obrigatórios) e para quem o aviso vai, segundo o SIGAA. Com
    turma: também os docentes da turma e as datas de aula oferecidas (dd/mm/aaaa, ISO e dia
    da semana) — use uma dessas datas em avisar_ausencia_professor.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina para listar docentes e datas.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        return await dados_turmas(get_client(), turma)

    chave = "ausencia:" + _norm(turma or "")
    return await cached(chave, f, atualizar)


@ferramenta(ESCRITA)
async def avisar_ausencia_professor(
    turma: str,
    data: str,
    observacao: str | None = None,
    docente: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Avisa a ausência do professor numa aula, pelo formulário do SIGAA (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (turma, docente, data da aula,
    observação, destinatários e problemas). O aviso é enviado à chefia do departamento da
    disciplina e à PROGRAD (o SIGAA diz que é anônimo) e NÃO pode ser desfeito pelo
    sigaa-mcp. A prévia traz um token_confirmacao: mostre a prévia ao usuário e só chame de
    novo com os mesmos parâmetros, confirmar=true e esse token depois que ele confirmar
    explicitamente. Nunca confirme por conta própria.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina (veja turmas_ausencia).
        data: data da aula em que o professor faltou (dd/mm/aaaa ou aaaa-mm-dd); precisa ser
            uma das datas oferecidas pelo SIGAA (turmas_ausencia com a turma).
        observacao: relato da ausência (o SIGAA marca o campo como obrigatório).
        docente: nome (ou trecho) do docente, só se a turma tiver mais de um.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido na prévia (obrigatório para confirmar).
    """
    obs = (observacao or "").strip()
    async with get_client().navegar() as nav:
        portal, pagina = await _abrir(nav)
        f = parse_formulario(pagina.text)
        if f is None:
            raise _sem_formulario(pagina)
        mapa = _turmas_portal(portal.text)
        disc = escolher_disciplina(f.disciplinas, turma, mapa)
        pagina2, f2 = await _selecionar(nav, pagina, f, disc)
        doc, prob_doc = escolher_docente(f2.docentes, docente)
        dia, prob_data = escolher_data(f2.datas, data)
        problemas = [p for p in (prob_doc, prob_data) if p]
        rot_obs = f2.rotulos.get("observacao", "Observações")
        if not obs and rot_obs in f2.obrigatorios:
            problemas.append(f"O campo '{rot_obs}' é obrigatório no SIGAA: informe observacao.")
        if f2.botao is None:
            problemas.append("Botão 'Notificar' não encontrado no formulário (o SIGAA mudou?).")
        por_nome = {_norm(n): c for c, n in mapa.items()}
        previa: dict[str, Any] = {
            "turma": disc.rotulo,
            "codigo": por_nome.get(_norm(disc.rotulo)),
            "docente": doc.rotulo if doc else None,
            "data": dia.valor if dia else normalizar_data(data) or data,
            "data_iso": _iso(dia.valor) if dia else None,
            "dia": dia.rotulo if dia else None,
            "observacao": obs or None,
            "destino": f2.descricao or DESTINO_PADRAO,
            "pode_ser_desfeito": False,
        }
        aviso = (
            "NADA foi enviado. O aviso vai para a chefia do departamento/coordenação e a "
            "PROGRAD e não pode ser desfeito pelo sigaa-mcp. Mostre esta prévia ao usuário e "
            "peça confirmação explícita."
        )

        async def executar() -> dict[str, Any]:
            assert doc is not None and dia is not None  # senão há "problemas"
            sub = montar_envio(pagina2.text, str(pagina2.url), f2, disc, doc, dia, obs)
            resp = await nav.enviar(sub)
            res = resultado_operacao(resp.text)
            if res["confirmado"] is None and parse_formulario(resp.text) is not None:
                # voltou ao formulário sem mensagem: não dá para afirmar que foi registrado
                res["mensagens"] = res["mensagens"] or [
                    "O SIGAA reexibiu o formulário sem mensagem."
                ]
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "disciplina": disc.valor,
                "docente": doc.valor if doc else None,
                "data": dia.valor if dia else None,
                "observacao": obs,
            },
            executar=executar,
            aviso=aviso,
            consulta=(
                "o próprio SIGAA (o sigaa-mcp não lista os avisos de ausência já enviados; "
                "pergunte ao usuário ou à coordenação)"
            ),
            cache_prefixo="ausencia:",
            chave="enviado",
            recusa="O SIGAA recusou o aviso de ausência",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; não é possível conferir pelo "
                "sigaa-mcp se o aviso foi registrado. Não reenvie sem verificar no SIGAA."
            ),
        )
