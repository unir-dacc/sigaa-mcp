"""Conta do estudante na biblioteca: situação/quitação, cadastro, reservas, agendamentos,
políticas de empréstimo e vínculos (menu Biblioteca do portal do discente).

Mapeamento em ``docs/features/biblioteca_conta.md``. Consultas abrem só telas de leitura.
Escritas (``cadastrar_biblioteca``, ``solicitar_reserva``, ``cancelar_reserva``,
``agendar_emprestimo``, ``emitir_quitacao``) seguem ``app.acao_escrita``: sem
``confirmar=True`` devolvem apenas uma prévia com ``token_confirmacao``, exigido na
confirmação. ``emitir_quitacao`` **encerra o vínculo do estudante com a biblioteca** e exige
um segundo confirmador explícito (sem ele a prévia não traz token).
"""

from __future__ import annotations

import hashlib
import re
import warnings
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features.biblioteca import (
    MENU_ACERVO,
    TituloAcervo,
    montar_busca_acervo,
    parse_exemplares,
    parse_resultados_acervo,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    data_hora_iso,
    extract_messages,
    hoje_sigaa,
    mensagens_por_tipo,
    soup_of,
)

#: Mensagens do SIGAA (núcleo: ``ul.erros/info``, "Ops!" do portal beta, sem avisos globais).
mensagens_pagina = extract_messages
#: '21/11/2023 23:59' -> '2023-11-21T23:59'; '21/11/2023' -> '2023-11-21' (núcleo).
data_iso = data_hora_iso

MENU_SITUACAO = "Verificar minha Situação / Emitir Documento de Quitação"
MENU_RESERVAS = "Visualizar Minhas Reservas"
MENU_AGENDAMENTOS = "Agendamento de Empréstimo"
MENU_POLITICAS = "Visualizar as Políticas de Empréstimo"
MENU_VINCULOS = "Visualizar meus Vínculos no Sistema"
#: Item de cadastro: NUNCA é aberto sem ``confirmar=True`` (pode iniciar o cadastro).
MENU_CADASTRO = "Cadastrar para Utilizar os Serviços da Biblioteca"

CACHE = "biblioteca:"

AVISO_QUITACAO = (
    "ATENÇÃO: emitir o documento de quitação ENCERRA O VÍNCULO do estudante com a "
    "biblioteca. Depois disso não é mais possível fazer empréstimos com esse vínculo (para "
    "usar a biblioteca de novo com outro vínculo é preciso se recadastrar). Normalmente só se "
    "emite a quitação na formatura, transferência ou desligamento da instituição."
)

_SEM_VINCULO_RE = re.compile(r"nunca utilizou,?\s+nem\s+possui v[íi]nculos", re.IGNORECASE)
_PERIODO_AGEND_RE = re.compile(
    r"Per[íi]odo dispon[íi]vel para agendamento:\s*(\d{2}/\d{2}/\d{4})\s*at[ée]\s*"
    r"(\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)


def _sopa(html: str) -> BeautifulSoup:
    """``soup_of`` sem o aviso do bs4 nas respostas AJAX (XHTML servido como text/xml)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(html)


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip().casefold()


def _int(s: str | None) -> int | None:
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


def _vazio(s: str | None) -> str | None:
    s = clean(s)
    return None if s in {"", "-", "--"} else s


# --------------------------------------------------------------------------- modelos


@dataclass
class EmprestimoVinculo:
    """Empréstimo ativo listado na tela "Verificar minha Situação"."""

    codigo_barras: str | None = None
    data_emprestimo: str | None = None
    data_renovacao: str | None = None
    prazo_devolucao: str | None = None
    biblioteca: str | None = None
    renovavel: bool | None = None
    atrasado: bool = False


@dataclass
class VinculoSituacao:
    vinculo: str
    ativo: bool  # tabela "Vínculos Ativos" (True) ou "Vínculos Inativos" (False)
    atual: bool = False  # [ VÍNCULO ATUAL ]: o vínculo usado nos empréstimos
    quitado: bool = False  # [ VÍNCULO QUITADO ]
    nunca_utilizado: bool = False
    detalhe: str | None = None  # "(matrícula - curso, unidade)" como o SIGAA mostra
    emprestimos_ativos: list[EmprestimoVinculo] = field(default_factory=list)
    pode_emitir_quitacao: bool = False  # o SIGAA mostra o botão "Emitir Quitação"


@dataclass
class Reserva:
    titulo: str | None = None
    biblioteca: str | None = None
    status: str | None = None
    data_solicitacao: str | None = None
    posicao: int | None = None
    previsao_retirada: str | None = None
    data_retirada: str | None = None
    pode_cancelar: bool = False


@dataclass
class Agendamento:
    numero: str | None = None
    tipo: str | None = None
    biblioteca: str | None = None
    horario: str | None = None
    data_solicitacao: str | None = None
    situacao: str | None = None
    pode_cancelar: bool = False


@dataclass
class Politica:
    tipo_emprestimo: str | None = None
    status_materiais: str | None = None
    tipos_materiais: str | None = None
    quantidade_materiais: int | None = None
    prazo: int | None = None
    unidade_prazo: str | None = None  # DIAS, HORAS...
    renovacoes: int | None = None


@dataclass
class VinculoSistema:
    categoria: str  # caption da tabela (ex.: "Vínculos de Discente")
    matricula: str | None = None
    nivel: str | None = None
    tipo: str | None = None
    status: str | None = None
    permite_emprestimos: bool | None = None
    outros: dict[str, str] | None = None


# --------------------------------------------------------------------------- utilitários JSF


def _form(soup: BeautifulSoup | Tag, id_: str | None = None, acao: str | None = None) -> Tag | None:
    if id_ and (f := soup.find("form", id=id_)) is not None:
        return f
    if acao:
        return soup.find("form", action=re.compile(re.escape(acao)))
    return None


def _cabecalhos(tabela: Tag) -> list[str]:
    ths = tabela.select("thead th") or [
        th for th in tabela.find_all("th") if th.find_parent("table") is tabela
    ]
    return [_norm(th.get_text(" ")) for th in ths]


def _linhas(tabela: Tag) -> list[Tag]:
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("table") is tabela and tr.find_parent(["thead", "tfoot"]) is None
    ]


def _listagem(raiz: Tag) -> Tag | None:
    """``table.listagem`` de dados (não o quadro de dados cadastrais ``tabelaRelatorio``)."""
    for t in raiz.find_all("table", class_="listagem"):
        if "tabelaRelatorio" not in (t.get("class") or []):
            return t
    return None


def _botao(form: Tag, padrao: str) -> Tag | None:
    """``input[type=submit]`` cujo valor casa com ``padrao`` (regex, sem maiúsculas)."""
    rx = re.compile(padrao, re.IGNORECASE)
    for inp in form.find_all("input", attrs={"type": "submit"}):
        if inp.get("name") and rx.search(inp.get("value") or ""):
            return inp
    return None


def _submissao(form: Tag, base_url: str, botao: Tag | None = None, **campos: str) -> Any:
    """POST do formulário (campos padrão + ``campos``) clicando em ``botao``."""
    data = jsf.form_fields(form)
    data.update(campos)
    if botao is not None:
        data[botao["name"]] = botao.get("value", "")
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=data)


def submissao_a4j(
    form: Tag,
    campo: Tag,
    valor: str,
    base_url: str,
    dados: dict[str, str] | None = None,
) -> jsf.FormSubmission:
    """Requisição AJAX (RichFaces ``a4j:support``) disparada pelo ``onchange`` de ``campo``.

    Monta o POST como o navegador: campos do formulário (``dados`` sobrepõe), o novo
    ``valor`` do campo, ``AJAXREQUEST`` (``containerId``) e os ``parameters`` do onchange.
    """
    onchange = campo.get("onchange") or ""
    m = re.search(r"'parameters'\s*:\s*\{(.*?)\}", onchange)
    if "A4J.AJAX.Submit" not in onchange or m is None:
        raise SigaaError(f"Campo '{campo.get('name')}' sem AJAX reconhecível (layout mudou?).")
    data = jsf.form_fields(form)
    data.update(dados or {})
    data[campo["name"]] = valor
    data.update(dict(re.findall(r"'([^']*)'\s*:\s*'([^']*)'", m.group(1))))
    cont = re.search(r"'containerId'\s*:\s*'([^']*)'", onchange)
    data["AJAXREQUEST"] = cont.group(1) if cont else "_viewRoot"
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=data)


def _viewstate(html: str) -> str | None:
    """ViewState devolvido numa resposta AJAX (``span#ajax-view-state``) ou página."""
    soup = _sopa(html)
    inp = soup.select_one("#ajax-view-state input") or soup.find(
        "input", attrs={"name": "javax.faces.ViewState"}
    )
    return inp.get("value") if inp is not None else None


def interpretar_resultado(html: str, sucesso: str) -> dict[str, Any]:
    """``{"confirmado", "mensagens"}``: True se alguma mensagem casa com ``sucesso`` (regex);
    False se houver erro (``ul.erros``, "Ops! ..."); None se o SIGAA não disse nada."""
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    if any(re.search(sucesso, m, re.IGNORECASE) for m in msgs):
        return {"confirmado": True, "mensagens": msgs}
    erros = mensagens_por_tipo(soup)["erros"]
    if erros:
        return {"confirmado": False, "mensagens": erros}
    return {"confirmado": None, "mensagens": msgs}


# --------------------------------------------------------------------------- parsers (puros)


def _empty(soup: BeautifulSoup, msgs: list[str], nome: str) -> list[str]:
    if msgs:
        return msgs
    raise SigaaError(f"Página '{nome}' não reconhecida (o layout do SIGAA mudou?).")


def eh_formulario_cadastro(soup: BeautifulSoup) -> bool:
    """Tela de cadastro/termo da biblioteca (o SIGAA manda para cá quem não tem cadastro)."""
    return bool(
        soup.find("form", action=re.compile("criarSenhaUsuarioBiblioteca|termoResponsabilidade"))
        or soup.find("input", attrs={"name": "senha1"})
        or re.search(r"Termo de Responsabilidade de Ades", soup.get_text(" "))
    )


def parse_situacao(html: str) -> dict[str, Any]:
    """Tela "Verificar a Situação do Usuário" (``verificaSituacaoUsuarioBiblioteca.jsf``).

    Devolve situação (ex.: "Usuário Sem Pendências"), vínculos ativos/inativos com os
    empréstimos ativos de cada um e se o SIGAA oferece "Emitir Quitação". O quadro de dados
    cadastrais (CPF, nome, endereço...) é ignorado. ``_botoes`` (uso interno) liga cada
    vínculo ao botão de quitação (``None`` = botão geral de quem nunca teve vínculo).
    """
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    form = _form(soup, "formVerificaSituacaoUsario", "verificaSituacaoUsuarioBiblioteca")
    base = {
        "cadastrado": None,
        "situacao": [],
        "sem_pendencias": None,
        "sem_vinculo": False,
        "vinculos": [],
        "mensagens": msgs,
        "_botoes": [],
    }
    if form is None:
        if eh_formulario_cadastro(soup):
            base["cadastrado"] = False
            base["mensagens"] = msgs or ["Usuário não cadastrado no sistema de bibliotecas."]
            return base
        base["mensagens"] = _empty(soup, msgs, "Verificar minha Situação")
        return base
    situacoes: list[str] = []
    cores: list[str] = []
    for span in form.find_all("span"):
        if span.find_parent("table", class_=["subFormulario", "tabelaRelatorio"]) is not None:
            continue
        estilo = (span.get("style") or "").replace(" ", "").lower()
        t = clean(span.get_text(" "))
        if t and ("color:green" in estilo or "color:red" in estilo):
            situacoes.append(t)
            cores.append("green" if "green" in estilo else "red")
    vinculos: list[VinculoSituacao] = []
    botoes: list[tuple[VinculoSituacao | None, Tag]] = []
    for sub in form.select("table.subFormulario"):
        cap = sub.find("caption")
        ativo = "inativ" not in _norm(cap.get_text(" ") if cap else "")
        atual: VinculoSituacao | None = None
        for tr in _linhas(sub):
            tds = tr.find_all("td", recursive=False)
            if not tds or tr.find("th") is not None:
                continue
            texto = clean(tr.get_text(" "))
            botao = tr.find("input", attrs={"type": "submit", "value": re.compile("Quita")})
            if len(tds) <= 2 and not texto.startswith("(") and "possui empr" not in _norm(texto):
                nome = clean(tds[0].get_text(" "))
                flags = _norm(nome)
                nome_limpo = clean(re.sub(r"\[[^\]]*\]", " ", nome))
                atual = VinculoSituacao(
                    vinculo=nome_limpo,
                    ativo=ativo,
                    atual="vínculo atual" in flags or "vinculo atual" in flags,
                    quitado="quitado" in flags,
                    nunca_utilizado="nunca utilizado" in flags,
                    pode_emitir_quitacao=botao is not None,
                )
                vinculos.append(atual)
                if botao is not None:
                    botoes.append((atual, botao))
            elif texto.startswith("(") and atual is not None:
                atual.detalhe = texto.strip("() ").strip() or None
            elif len(tds) >= 6 and atual is not None:
                v = [clean(td.get_text(" ")) for td in tds]
                prazo_vermelho = "ff0000" in (tds[3].get("style") or "").lower() or "red" in (
                    tds[3].get("style") or ""
                ).lower().replace(" ", "")
                atual.emprestimos_ativos.append(
                    EmprestimoVinculo(
                        codigo_barras=_vazio(v[0]),
                        data_emprestimo=data_iso(v[1]),
                        data_renovacao=data_iso(v[2]),
                        prazo_devolucao=data_iso(v[3]),
                        biblioteca=_vazio(v[4]),
                        renovavel={"sim": True, "não": False, "nao": False}.get(_norm(v[5])),
                        atrasado=prazo_vermelho,
                    )
                )
    sem_vinculo = bool(_SEM_VINCULO_RE.search(form.get_text(" ")))
    if sem_vinculo:
        geral = _botao(form.find("tfoot") or form, "Quita")
        if geral is not None:
            botoes.append((None, geral))
    base.update(
        {
            "cadastrado": True
            if any(v.atual and not v.quitado for v in vinculos)
            else (False if sem_vinculo else None),
            "situacao": situacoes,
            "sem_pendencias": (all(c == "green" for c in cores) if cores else None),
            "sem_vinculo": sem_vinculo,
            "vinculos": vinculos,
            "_botoes": botoes,
        }
    )
    if not vinculos and not sem_vinculo and not situacoes:
        raise SigaaError("Tela de situação na biblioteca não reconhecida (layout mudou?).")
    return base


def parse_reservas(html: str) -> dict[str, Any]:
    """Tela "Visualizar Minhas Reservas" (``table.listagem`` com as reservas ativas).

    Sem reservas o SIGAA volta ao portal com "Ops! O discente não possui solitações de
    reserva de materiais." (lista vazia + mensagem). ``_links`` = link "Cancelar Reserva"
    de cada linha (uso interno).
    """
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    form = _form(soup, "formularioListaReservasDoUsuario", "ReservasMaterialBiblioteca")
    tabela = _listagem(form) if form is not None else None
    if tabela is None:
        return {"reservas": [], "mensagens": _empty(soup, msgs, "Minhas Reservas"), "_links": []}
    cab = _cabecalhos(tabela)
    reservas: list[Reserva] = []
    links: list[Tag | None] = []
    for tr in _linhas(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 4:
            continue
        col = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}

        def achar(*chaves: str, col: dict[str, str] = col) -> str | None:
            return next((_vazio(v) for k, v in col.items() if any(c in k for c in chaves)), None)

        link = jsf.find_link_por_titulo(tr, "Cancelar", somente_jsf=True)
        reservas.append(
            Reserva(
                titulo=achar("título", "titulo"),
                biblioteca=achar("biblioteca"),
                status=achar("status", "situação"),
                data_solicitacao=data_iso(achar("solicita")),
                posicao=_int(achar("posi")),
                previsao_retirada=data_iso(achar("previs")),
                data_retirada=data_iso(achar("data para", "prazo")),
                pode_cancelar=link is not None,
            )
        )
        links.append(link)
    return {"reservas": reservas, "mensagens": msgs, "_links": links}


def parse_agendamentos(html: str) -> dict[str, Any]:
    """Tela "Meus Agendamentos de Empréstimo" (``minhasSolicitacoes.jsf``).

    ``novo_agendamento`` diz se o SIGAA oferece "Novo Agendamento" (só aparece quando alguma
    biblioteca está realizando agendamentos). ``_links`` = link "Cancelar" por linha.
    """
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    form = _form(soup, None, "solicitacao_emprestimo/minhasSolicitacoes")
    if form is None:
        return {
            "agendamentos": [],
            "novo_agendamento": False,
            "mensagens": _empty(soup, msgs, "Meus Agendamentos"),
            "_links": [],
        }
    tabela = _listagem(form)
    agendamentos: list[Agendamento] = []
    links: list[Tag | None] = []
    if tabela is not None:
        cab = _cabecalhos(tabela)
        for tr in _linhas(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) == 1:
                t = clean(tds[0].get_text(" "))
                if t and t not in msgs:
                    msgs.append(t)  # "Não há solicitações cadastradas."
                continue
            if len(tds) < 5:
                continue
            col = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}

            def achar(*chaves: str, col: dict[str, str] = col) -> str | None:
                return next(
                    (_vazio(v) for k, v in col.items() if any(c in k for c in chaves)), None
                )

            link = jsf.find_link_por_titulo(tr, "^Cancelar", somente_jsf=True)
            agendamentos.append(
                Agendamento(
                    numero=achar("número", "numero"),
                    tipo=achar("tipo"),
                    biblioteca=achar("biblioteca"),
                    horario=achar("horário", "horario"),
                    data_solicitacao=data_iso(achar("data da solicita")),
                    situacao=achar("situação", "situacao"),
                    pode_cancelar=link is not None,
                )
            )
            links.append(link)
    novo = jsf.find_link(form, "Novo Agendamento") is not None
    return {
        "agendamentos": agendamentos,
        "novo_agendamento": novo,
        "mensagens": msgs,
        "_links": links,
    }


def parse_politicas_inicial(html: str) -> dict[str, Any]:
    """Tela "Políticas de Empréstimo": política em uso e as opções de biblioteca/vínculo."""
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    form = _form(soup, "formVisualizarPoliticaPolitica", "InformacoesPoliticasEmprestimos")
    if form is None:
        return {"form": None, "mensagens": _empty(soup, msgs, "Políticas de Empréstimo")}
    ths = [clean(th.get_text(" ")) for th in form.find_all("th")]
    em_uso = None
    for i, t in enumerate(ths):
        if "está utilizando a Política" in t and i + 1 < len(ths) and ths[i + 1]:
            em_uso = ths[i + 1]
    sel_bib = form.find("select", id=re.compile(r"biblioteca$"))
    sel_vin = form.find("select", id=re.compile(r"selectTipoUsuario$"))

    def opcoes(sel: Tag | None) -> dict[str, str]:
        if sel is None:
            return {}
        return {
            clean(o.get_text(" ")): o.get("value", "")
            for o in sel.find_all("option")
            if o.get("value") not in (None, "", "-1")
        }

    return {
        "form": form,
        "vinculo_em_uso": em_uso,
        "bibliotecas": opcoes(sel_bib),
        "vinculos": opcoes(sel_vin),
        "_select_biblioteca": sel_bib,
        "_select_vinculo": sel_vin,
        "mensagens": msgs,
    }


def parse_politicas(html: str) -> list[Politica]:
    """Tabela ``...:dataTablePoliticas`` (resposta AJAX depois de escolher biblioteca e vínculo)."""
    soup = _sopa(html)
    tabela = soup.find("table", id=re.compile(r"dataTablePoliticas$"))
    if tabela is None:
        return []
    cab = _cabecalhos(tabela)
    out: list[Politica] = []
    for tr in _linhas(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 3:
            continue
        col = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False)}

        def achar(*chaves: str, col: dict[str, str] = col) -> str | None:
            return next((_vazio(v) for k, v in col.items() if any(c in k for c in chaves)), None)

        out.append(
            Politica(
                tipo_emprestimo=achar("tipo do emp"),
                status_materiais=achar("status"),
                tipos_materiais=achar("tipo dos mat"),
                quantidade_materiais=_int(achar("quantidade de mat")),
                prazo=_int(achar("prazo")),
                unidade_prazo=achar("unidade"),
                renovacoes=_int(achar("renova")),
            )
        )
    return out


def parse_vinculos(html: str) -> dict[str, Any]:
    """Tela "Informações sobre os Vínculos do Usuário" (``paginaMostraInforamacoesVinculos...``):
    uma ``table.subFormulario`` por tipo de vínculo (discente, servidor...)."""
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    form = _form(soup, None, "InforamacoesVinculosUsuario") or _form(
        soup, None, "InformacoesVinculosUsuario"
    )
    if form is None:
        return {"vinculos": [], "mensagens": _empty(soup, msgs, "Vínculos no Sistema")}
    out: list[VinculoSistema] = []
    for sub in form.select("table.subFormulario"):
        cap = sub.find("caption")
        categoria = clean(cap.get_text(" ")) if cap else "Vínculos"
        cab = _cabecalhos(sub)
        for tr in _linhas(sub):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 2:
                continue
            v = VinculoSistema(categoria=categoria)
            outros: dict[str, str] = {}
            for c, td in zip(cab, tds, strict=False):
                t = _vazio(td.get_text(" "))
                if "matr" in c or c in {"siape", "identificação", "identificacao"}:
                    v.matricula = t
                elif "nível" in c or "nivel" in c:
                    v.nivel = t
                elif c.startswith("status"):
                    v.status = t
                elif c.startswith("tipo"):
                    v.tipo = t
                elif "permite" in c:
                    v.permite_emprestimos = {"sim": True, "não": False, "nao": False}.get(_norm(t))
                elif t:
                    outros[c or "observação"] = t
            v.outros = outros or None
            out.append(v)
    return {"vinculos": out, "mensagens": msgs}


def bibliotecas_reserva(html: str) -> list[tuple[str, Tag]]:
    """Na ficha do título (``paginaDetalhesMateriaisInterna``): bibliotecas com o ícone
    "Solicitar Reserva" (``linkSolicitarReserva``), na ordem da página."""
    soup = _sopa(html)
    out: list[tuple[str, Tag]] = []
    for tr in soup.select("tr.biblioteca"):
        td = tr.find("td")
        link = tr.find("a", id=re.compile("linkSolicitarReserva")) or jsf.find_link_por_titulo(
            tr, "Solicitar Reserva", somente_jsf=True
        )
        if td is not None and link is not None:
            out.append((clean(td.get_text(" ")), link))
    return out


def escolher_titulo(
    titulos: list[TituloAcervo], material: str, id_titulo: str | None
) -> tuple[TituloAcervo | None, list[str]]:
    """Título pelo ``id_titulo`` (de ``pesquisar_acervo``), pelo título exato ou único resultado."""
    if id_titulo:
        achados = [t for t in titulos if t.id_titulo == str(id_titulo).strip()]
    else:
        alvo = _norm(material).rstrip(" /:;.")
        achados = [t for t in titulos if _norm(t.titulo).rstrip(" /:;.") == alvo]
        if not achados and len(titulos) == 1:
            achados = titulos
    if len(achados) == 1:
        return achados[0], []
    opcoes = "; ".join(f"{t.id_titulo}: {t.titulo} ({t.autor or '?'})" for t in titulos[:10])
    if not titulos:
        return None, [f"Nenhum título encontrado no acervo para '{material}'."]
    motivo = "é ambíguo" if len(achados) > 1 or not id_titulo else "não está no resultado"
    return None, [
        (
            f"O material '{id_titulo or material}' {motivo}. Informe id_titulo (veja "
            f"pesquisar_acervo). Opções: {opcoes}"
        )
    ]


def _escolher_texto(
    opcoes: list[str], alvo: str | None, nome: str
) -> tuple[str | None, str | None]:
    """Escolhe uma opção pelo texto (exato, início ou trecho único). Devolve (opção, problema)."""
    if not opcoes:
        return None, f"O SIGAA não ofereceu nenhuma opção de {nome}."
    if not alvo:
        if len(opcoes) == 1:
            return opcoes[0], None
        return None, f"Informe {nome}. Opções: {'; '.join(opcoes)}"
    a = _norm(alvo)
    exatos = [o for o in opcoes if _norm(o) == a]
    prefixo = [o for o in opcoes if _norm(o).startswith(a)]
    cand = exatos or prefixo or [o for o in opcoes if a in _norm(o)]
    if len(cand) == 1:
        return cand[0], None
    motivo = "é ambíguo" if cand else "não foi encontrado"
    return None, f"{nome.capitalize()} '{alvo}' {motivo}. Opções: {'; '.join(opcoes)}"


def _data_br(texto: str | None) -> date | None:
    m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", texto or "")
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


# --------------------------------------------------------------------------- navegação


async def _abrir(nav: Navegador, menu: str) -> httpx.Response:
    return await nav.clicar(await nav.portal(), menu)


def _publico(res: dict[str, Any]) -> dict[str, Any]:
    """Tira as chaves internas (``_...``, ``form``) e converte dataclasses."""
    return {k: to_dict(v) for k, v in res.items() if not k.startswith("_") and k != "form"}


async def dados_situacao(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        res = parse_situacao((await _abrir(nav, MENU_SITUACAO)).text)
    return _publico(res)


async def dados_reservas(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        res = parse_reservas((await _abrir(nav, MENU_RESERVAS)).text)
    out = _publico(res)
    out["total"] = len(res["reservas"])
    return out


async def dados_agendamentos(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        res = parse_agendamentos((await _abrir(nav, MENU_AGENDAMENTOS)).text)
    out = _publico(res)
    out["total"] = len(res["agendamentos"])
    return out


async def dados_vinculos(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        return _publico(parse_vinculos((await _abrir(nav, MENU_VINCULOS)).text))


async def dados_politicas(
    client: Any, biblioteca: str | None, vinculo: str | None
) -> dict[str, Any]:
    """Abre "Políticas de Empréstimo" e faz as duas requisições AJAX (escolher biblioteca e
    vínculo), como o navegador. Somente leitura."""
    async with client.navegar() as nav:
        pagina = await _abrir(nav, MENU_POLITICAS)
        ini = parse_politicas_inicial(pagina.text)
        if ini["form"] is None:
            return {"politicas": [], "mensagens": ini["mensagens"]}
        bib, prob = _escolher_texto(list(ini["bibliotecas"]), biblioteca, "biblioteca")
        if bib is None:
            raise SigaaError(prob or "Biblioteca inválida.")
        vin, prob = _escolher_texto(
            list(ini["vinculos"]), vinculo or ini["vinculo_em_uso"], "vínculo"
        )
        if vin is None:
            raise SigaaError(prob or "Vínculo inválido.")
        form, base = ini["form"], str(pagina.url)
        sel_bib, sel_vin = ini["_select_biblioteca"], ini["_select_vinculo"]
        r1 = await nav.enviar(submissao_a4j(form, sel_bib, ini["bibliotecas"][bib], base))
        # o select de vínculo volta habilitado (e com o onchange) na resposta AJAX
        novo_vin = _sopa(r1.text).find("select", id=re.compile(r"selectTipoUsuario$"))
        dados = {sel_bib["name"]: ini["bibliotecas"][bib]}
        if vs := _viewstate(r1.text):
            dados["javax.faces.ViewState"] = vs
        sub = submissao_a4j(form, novo_vin or sel_vin, ini["vinculos"][vin], base, dados)
        r2 = await nav.enviar(sub)
    politicas = parse_politicas(r2.text)
    out: dict[str, Any] = {
        "biblioteca": bib,
        "vinculo": vin,
        "vinculo_em_uso": ini["vinculo_em_uso"],
        "politicas": to_dict(politicas),
        "bibliotecas_disponiveis": list(ini["bibliotecas"]),
        "vinculos_disponiveis": list(ini["vinculos"]),
        "mensagens": ini["mensagens"] + [m for m in mensagens_pagina(_sopa(r2.text)) if m],
    }
    if not politicas:
        out["mensagens"].append("Nenhuma política cadastrada para esta biblioteca e vínculo.")
    return out


# --------------------------------------------------------------------------- consultas MCP


@ferramenta(SOMENTE_LEITURA)
async def situacao_biblioteca(atualizar: bool = False) -> Any:
    """Situação do estudante nas bibliotecas (Biblioteca > Verificar minha Situação).

    Devolve: "situacao" (ex.: ["Usuário Sem Pendências"]), "sem_pendencias", se está
    "cadastrado", e os vínculos (ativos e inativos) com: nome do vínculo, se é o atual, se
    foi quitado, os empréstimos ativos de cada um (código de barras, datas ISO, biblioteca,
    se é renovável, se está atrasado) e "pode_emitir_quitacao". Só consulta: nunca emite o
    documento de quitação (veja emitir_quitacao).

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}situacao", lambda: dados_situacao(get_client()), atualizar)


@ferramenta(SOMENTE_LEITURA)
async def minhas_reservas(atualizar: bool = False) -> Any:
    """Reservas ativas de materiais da biblioteca (Biblioteca > Reservas de Materiais >
    Visualizar Minhas Reservas).

    Para cada reserva: título, biblioteca, status, data da solicitação, posição na fila,
    previsão de retirada e data limite para retirada (ISO) e se pode ser cancelada. Sem
    reservas devolve lista vazia e a mensagem do SIGAA em "mensagens".

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}reservas", lambda: dados_reservas(get_client()), atualizar)


@ferramenta(SOMENTE_LEITURA)
async def meus_agendamentos(atualizar: bool = False) -> Any:
    """Agendamentos de empréstimo (Biblioteca > Empréstimos > Agendamento de Empréstimo).

    Para cada agendamento: número, tipo, biblioteca, horário agendado, data da solicitação,
    situação (Solicitado, Confirmado, Cancelado..., Atendido) e se pode ser cancelado.
    "novo_agendamento" diz se alguma biblioteca está aceitando agendamentos agora.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}agendamentos", lambda: dados_agendamentos(get_client()), atualizar)


@ferramenta(SOMENTE_LEITURA)
async def politicas_emprestimo(
    biblioteca: str | None = None, vinculo: str | None = None, atualizar: bool = False
) -> Any:
    """Políticas de empréstimo (Biblioteca > Informações ao Usuário > Visualizar as Políticas
    de Empréstimo): por tipo de empréstimo, quantidade de materiais, prazo (e unidade, ex.:
    DIAS) e número de renovações permitidas.

    Args:
        biblioteca: nome (ou trecho) da biblioteca; padrão: a única/primeira oferecida.
        vinculo: tipo de usuário (ex.: "ALUNO DE GRADUAÇÃO"); padrão: o vínculo em uso.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    chave = f"{CACHE}politicas:{_norm(biblioteca)}:{_norm(vinculo)}"
    return await cached(
        chave, lambda: dados_politicas(get_client(), biblioteca, vinculo), atualizar
    )


@ferramenta(SOMENTE_LEITURA)
async def vinculos_biblioteca(atualizar: bool = False) -> Any:
    """Vínculos do estudante no sistema e se cada um permite empréstimos na biblioteca
    (Biblioteca > Informações ao Usuário > Visualizar meus Vínculos no Sistema): categoria,
    matrícula, nível, tipo, status e "permite_emprestimos".

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(f"{CACHE}vinculos", lambda: dados_vinculos(get_client()), atualizar)


# --------------------------------------------------------------------------- escritas MCP


def _senha_sigaa(client: Any) -> str:
    """Senha do SIGAA (do ambiente do servidor), pedida pelo formulário de cadastro."""
    return getattr(client, "_senha", "") or ""


def analisar_cadastro(html: str) -> dict[str, Any]:
    """Resposta do clique em "Cadastrar para Utilizar os Serviços da Biblioteca".

    ``tipo``: "termo" (Termo de Responsabilidade com checkbox "concordo" e "Iniciar
    Cadastro >>"), "formulario" (vínculo + senha da biblioteca 2x + senha do SIGAA, botão
    "Cadastrar" ou "Alterar") ou "outro" (mensagens).
    """
    soup = _sopa(html)
    msgs = mensagens_pagina(soup)
    for form in soup.find_all("form"):
        if form.find("input", attrs={"name": "senha1"}) is not None:
            sel = form.find("select")
            vinculos = {
                clean(o.get_text(" ")): o.get("value", "")
                for o in (sel.find_all("option") if sel is not None else [])
                if o.get("value") not in (None, "", "0", "-1")
            }
            return {
                "tipo": "formulario",
                "form": form,
                "select": sel,
                "vinculos": vinculos,
                "cadastrar": _botao(form, r"^Cadastrar$"),
                "alterar": _botao(form, r"^Alterar$"),
                "mensagens": msgs,
            }
        check = form.find("input", attrs={"type": "checkbox", "id": re.compile("Concordancia")})
        if check is not None:
            desc = form.find(class_="descricaoOperacao") or form
            return {
                "tipo": "termo",
                "form": form,
                "check": check,
                "botao": _botao(form, r"Iniciar Cadastro"),
                "termo": clean(desc.get_text(" "))[:4000],
                "mensagens": msgs,
            }
    return {"tipo": "outro", "mensagens": msgs}


def _validar_senha(senha: str | None) -> list[str]:
    if not senha:
        return [
            (
                "Informe senha_biblioteca: a senha numérica (6 a 8 dígitos) que será usada "
                "nos empréstimos no balcão da biblioteca."
            )
        ]
    if not re.fullmatch(r"\d{6,8}", senha):
        return ["senha_biblioteca deve ter de 6 a 8 dígitos, somente números."]
    return []


@ferramenta(ESCRITA)
async def cadastrar_biblioteca(
    senha_biblioteca: str | None = None,
    vinculo: str | None = None,
    aceitar_termo: bool = False,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Cadastra o estudante para usar os serviços da biblioteca (Biblioteca > Cadastrar para
    Utilizar os Serviços da Biblioteca). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito (nem a tela de cadastro é aberta): devolve uma prévia com
    a situação atual (se já há cadastro, vínculos que permitem empréstimo) e os problemas.
    Mostre a prévia ao usuário e só chame com confirmar=true e o token_confirmacao da prévia
    após confirmação explícita. O cadastro cria a senha numérica usada nos empréstimos; a senha do SIGAA, exigida pelo
    formulário, é preenchida pelo servidor. Se o SIGAA exigir o Termo de Responsabilidade,
    nada é cadastrado até o usuário ler o termo e aceitar (aceitar_termo=true).

    Args:
        senha_biblioteca: senha para a biblioteca, de 6 a 8 dígitos (somente números).
        vinculo: vínculo a usar (texto da opção); padrão: o primeiro, recomendado pelo SIGAA.
        aceitar_termo: true somente se o usuário leu e aceitou o Termo de Responsabilidade.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: token devolvido na prévia (obrigatório para confirmar).
    """
    client = get_client()
    async with client.navegar() as nav:
        # Prévia só com telas de consulta; o item de cadastro não é tocado aqui.
        ini = parse_politicas_inicial((await _abrir(nav, MENU_POLITICAS)).text)
        vinc = parse_vinculos((await _abrir(nav, MENU_VINCULOS)).text)
        ja_cadastrado = bool(ini.get("vinculo_em_uso"))
        problemas = _validar_senha(senha_biblioteca)
        if ja_cadastrado:
            problemas.append(
                "Você já está cadastrado na biblioteca (vínculo em uso: "
                f"{ini['vinculo_em_uso']}). Nada a fazer."
            )
        permitidos = [v for v in vinc["vinculos"] if v.permite_emprestimos]
        if vinc["vinculos"] and not permitidos:
            problemas.append("Nenhum dos seus vínculos permite empréstimos na biblioteca.")
        if not _senha_sigaa(client):
            problemas.append("A senha do SIGAA não está disponível no servidor (SIGAA_SENHA).")
        previa = {
            "acao": "Cadastrar para utilizar os serviços da biblioteca",
            "ja_cadastrado": ja_cadastrado,
            "vinculos_que_permitem_emprestimo": [
                f"{v.categoria}: {v.nivel or ''} {v.tipo or ''} ({v.status or '?'})".strip()
                for v in permitidos
            ],
            "vinculo_escolhido": vinculo or "o primeiro da lista do SIGAA (recomendado)",
            "senha_biblioteca": "******" if senha_biblioteca else None,
            "aceitar_termo": aceitar_termo,
            "observacao": "O SIGAA pode exibir um Termo de Responsabilidade de Adesão às "
            "Bibliotecas antes do formulário; ele só é aceito com aceitar_termo=true.",
        }

        async def executar() -> dict[str, Any]:
            resp = await _abrir(nav, MENU_CADASTRO)
            tela = analisar_cadastro(resp.text)
            if tela["tipo"] == "termo":
                if not aceitar_termo:
                    return {
                        "confirmado": False,
                        "mensagens": [
                            "O SIGAA exige aceitar o Termo de Responsabilidade de Adesão às "
                            "Bibliotecas. Mostre o termo ao usuário e, se ele concordar, chame "
                            "de novo com aceitar_termo=true. Termo: " + tela["termo"]
                        ],
                    }
                if tela["botao"] is None:
                    raise SigaaError("Botão 'Iniciar Cadastro' não encontrado (layout mudou?).")
                sub = _submissao(tela["form"], str(resp.url), tela["botao"])
                sub.data[tela["check"]["name"]] = "on"
                resp = await nav.enviar(sub)
                tela = analisar_cadastro(resp.text)
            if tela["tipo"] != "formulario":
                return {
                    "confirmado": False,
                    "mensagens": tela["mensagens"] or ["Tela de cadastro não reconhecida."],
                }
            if tela["cadastrar"] is None:
                motivo = (
                    "Você já possui cadastro (o SIGAA só oferece alterar a senha)."
                    if tela["alterar"] is not None
                    else "O SIGAA não ofereceu o botão 'Cadastrar' (sem vínculo que permita "
                    "empréstimos?)."
                )
                return {"confirmado": False, "mensagens": tela["mensagens"] + [motivo]}
            if vinculo is None and tela["vinculos"]:  # o 1º é o recomendado pelo SIGAA
                escolhido, prob = next(iter(tela["vinculos"])), None
            else:
                escolhido, prob = _escolher_texto(list(tela["vinculos"]), vinculo, "vínculo")
            if escolhido is None:
                return {"confirmado": False, "mensagens": [prob or "Vínculo inválido."]}
            sub = _submissao(tela["form"], str(resp.url), tela["cadastrar"])
            if tela["select"] is not None and tela["select"].get("name"):
                sub.data[tela["select"]["name"]] = tela["vinculos"][escolhido]
            sub.data.update(
                {
                    "senha1": senha_biblioteca or "",
                    "senha2": senha_biblioteca or "",
                    "senhaSigaa": _senha_sigaa(client),
                }
            )
            final = await nav.enviar(sub)
            res = interpretar_resultado(final.text, r"cadastrad|sucesso")
            res["mensagens"] = res["mensagens"] + [f"Vínculo usado: {escolhido}"]
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "vinculo": vinculo,
                "vinculos_permitidos": previa["vinculos_que_permitem_emprestimo"],
                # a senha não vai para a prévia; o token fica amarrado ao hash dela
                "senha_biblioteca_sha256": hashlib.sha256(
                    (senha_biblioteca or "").encode()
                ).hexdigest(),
                "aceitar_termo": aceitar_termo,
            },
            executar=executar,
            aviso="NADA foi feito. Mostre esta prévia ao usuário e peça confirmação explícita; "
            "só então chame cadastrar_biblioteca de novo com confirmar=true.",
            consulta="politicas_emprestimo(atualizar=true) (campo vinculo_em_uso)",
            cache_prefixo=CACHE,
            recusa="Cadastro na biblioteca não realizado",
        )


async def _ficha_titulo(
    nav: Navegador, material: str, id_titulo: str | None
) -> tuple[TituloAcervo | None, httpx.Response | None, list[str], dict[str, Any]]:
    """Busca o título no acervo (multicampo, por título) e abre a ficha dele (consultas)."""
    pagina = await _abrir(nav, MENU_ACERVO)
    if _sopa(pagina.text).find("form", id="formBuscaInternaMultiCampo") is None:
        return None, None, mensagens_pagina(pagina.text) or ["Busca no acervo indisponível."], {}
    resp = await nav.enviar(montar_busca_acervo(pagina, material, "titulo", 25))
    res = parse_resultados_acervo(resp.text)
    titulo, problemas = escolher_titulo(res["titulos"], material, id_titulo)
    if titulo is None:
        return None, None, problemas or res["mensagens"], res
    link = _sopa(resp.text).find(
        "a", onclick=re.compile(rf"'idTitulo'\s*:\s*'{re.escape(titulo.id_titulo or '')}'")
    )
    if link is None:
        return titulo, None, ["Ficha do título não encontrada no resultado da busca."], res
    return titulo, await nav.clicar_link(resp, link), [], res


@ferramenta(ESCRITA)
async def solicitar_reserva(
    material: str,
    biblioteca: str | None = None,
    id_titulo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita a reserva de um título do acervo (ícone "Solicitar Reserva" na ficha do
    título, Biblioteca > Pesquisar Material no Acervo). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é reservado: devolve uma prévia com o título encontrado, as
    bibliotecas que aceitam reserva e a disponibilidade dos exemplares. Mostre a prévia ao
    usuário e só chame com confirmar=true e o token_confirmacao da prévia após confirmação
    explícita. O SIGAA só aceita
    reserva de títulos sem exemplar disponível e avisa por e-mail quando o material chegar.

    Args:
        material: título do livro (como em pesquisar_acervo).
        biblioteca: nome (ou trecho) da biblioteca; obrigatório se mais de uma aceitar reserva.
        id_titulo: id do título (campo id_titulo de pesquisar_acervo) para desambiguar.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: token devolvido na prévia (obrigatório para confirmar).
    """
    material = clean(material)
    if len(material) < 2:
        return {"erro": "Informe o título do material (pelo menos 2 caracteres)."}
    async with get_client().navegar() as nav:
        titulo, ficha, problemas, _ = await _ficha_titulo(nav, material, id_titulo)
        previa: dict[str, Any] = {"material": material, "id_titulo": id_titulo}
        link: Tag | None = None
        if titulo is not None and ficha is not None:
            exemplares = parse_exemplares(ficha.text)
            opcoes = bibliotecas_reserva(ficha.text)
            escolhida, prob = _escolher_texto([n for n, _ in opcoes], biblioteca, "biblioteca")
            if not opcoes:
                prob = "Nenhuma biblioteca aceita reserva deste título no SIGAA."
            if prob:
                problemas.append(prob)
            link = next((lk for n, lk in opcoes if n == escolhida), None)
            ex = next((e for e in exemplares if escolhida and e.biblioteca == escolhida), None)
            previa.update(
                {
                    "titulo": titulo.titulo,
                    "autor": titulo.autor,
                    "id_titulo": titulo.id_titulo,
                    "biblioteca": escolhida,
                    "bibliotecas_que_aceitam_reserva": [n for n, _ in opcoes],
                    "exemplares": to_dict(exemplares),
                }
            )
            if ex is not None and ex.disponiveis > 0:
                previa["aviso_disponivel"] = (
                    f"Há {ex.disponiveis} exemplar(es) disponível(is) em {escolhida}; o SIGAA "
                    "costuma recusar reserva de título com material disponível (basta "
                    "emprestar no balcão)."
                )

        async def executar() -> dict[str, Any]:
            assert ficha is not None and link is not None
            tela = await nav.clicar_link(ficha, link)
            soup = _sopa(tela.text)
            form = _form(soup, "formularioSolicitarReserva", "confirmaReservaMaterial")
            botao = _botao(form, r"Confirmar Reserva") if form is not None else None
            if botao is None:
                msgs = mensagens_pagina(soup)
                if soup.find(string=re.compile(r"volume", re.IGNORECASE)) and not msgs:
                    msgs = ["Este título exige escolher o volume; faça a reserva pelo SIGAA."]
                return {"confirmado": False, "mensagens": msgs or ["Reserva não disponível."]}
            previsao = re.search(
                r"Previs[ãa]o para retirada do material:\s*([\d/]+(?:\s+[\d:]+)?)",
                clean(form.get_text(" ")),
            )
            resp = await nav.enviar(_submissao(form, str(tela.url), botao))
            res = interpretar_resultado(resp.text, r"sucesso|confirmad")
            if previsao:
                res["mensagens"] = res["mensagens"] + [
                    f"Previsão para retirada: {data_iso(previsao.group(1)) or previsao.group(1)}"
                ]
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "material": material,
                "id_titulo": previa.get("id_titulo"),
                "biblioteca": previa.get("biblioteca"),
            },
            executar=executar,
            aviso="NADA foi reservado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita; só então chame solicitar_reserva de novo com confirmar=true.",
            consulta="minhas_reservas(atualizar=true)",
            cache_prefixo=CACHE,
            recusa="O SIGAA recusou a reserva",
        )


def _escolher_reserva(reservas: list[Reserva], alvo: str) -> tuple[int | None, str | None]:
    a = _norm(alvo)
    if a.isdigit() and 1 <= int(a) <= len(reservas):
        return int(a) - 1, None
    cand = [i for i, r in enumerate(reservas) if a and a in _norm(r.titulo)]
    if len(cand) == 1:
        return cand[0], None
    opcoes = "; ".join(f"{i + 1}: {r.titulo}" for i, r in enumerate(reservas))
    motivo = "é ambígua" if cand else "não foi encontrada"
    return None, f"Reserva '{alvo}' {motivo}. Opções: {opcoes or '(nenhuma)'}"


@ferramenta(ESCRITA)
async def cancelar_reserva(
    reserva: str, confirmar: bool = False, token_confirmacao: str | None = None
) -> Any:
    """Cancela uma reserva ativa (Biblioteca > Reservas de Materiais > Visualizar Minhas
    Reservas, ícone "Cancelar Reserva"). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é cancelado: devolve uma prévia com a reserva escolhida. Mostre
    a prévia ao usuário e só chame com confirmar=true e o token_confirmacao da prévia após
    confirmação explícita.

    Args:
        reserva: trecho do título reservado ou a posição na lista de minhas_reservas (1, 2...).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: token devolvido na prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        pagina = await _abrir(nav, MENU_RESERVAS)
        res = parse_reservas(pagina.text)
        if not res["reservas"]:
            return {
                "executado": False,
                "reservas": [],
                "mensagens": res["mensagens"],
                "aviso": "Não há reservas ativas no SIGAA; nada foi feito.",
            }
        idx, prob = _escolher_reserva(res["reservas"], reserva)
        problemas = [prob] if prob else []
        alvo = res["reservas"][idx] if idx is not None else None
        link = res["_links"][idx] if idx is not None else None
        if alvo is not None and link is None:
            problemas.append("O SIGAA não permite cancelar esta reserva.")
        previa = {
            "reserva": to_dict(alvo),
            "reservas_ativas": [r.titulo for r in res["reservas"]],
        }

        async def executar() -> dict[str, Any]:
            resp = await nav.clicar_link(pagina, link)
            return interpretar_resultado(resp.text, r"cancelad|sucesso")

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "titulo": alvo.titulo if alvo else None,
                "biblioteca": alvo.biblioteca if alvo else None,
                "data_solicitacao": alvo.data_solicitacao if alvo else None,
            },
            executar=executar,
            aviso="NADA foi cancelado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita; só então chame cancelar_reserva de novo com confirmar=true.",
            consulta="minhas_reservas(atualizar=true)",
            cache_prefixo=CACHE,
            recusa="O SIGAA recusou o cancelamento",
        )


def analisar_form_agendamento(html: str) -> dict[str, Any]:
    """Formulário "Novo Agendamento de Empréstimo" (``formSolicitaAgendamento``)."""
    soup = _sopa(html)
    form = soup.find("form", id="formSolicitaAgendamento") or soup.find(
        "form", action=re.compile("novaSolicitacao")
    )
    if form is None:
        return {"form": None, "mensagens": mensagens_pagina(soup)}

    def opcoes(sel: Tag | None) -> dict[str, str]:
        if sel is None:
            return {}
        return {
            clean(o.get_text(" ")): o.get("value", "")
            for o in sel.find_all("option")
            if o.get("value") not in (None, "", "0", "-1")
        }

    sel_tipo = form.find("select", id=re.compile("comBoxTiposAgendamento"))
    sel_bib = form.find("select", id=re.compile("comBoxBibliotecas"))
    data_inp = None
    for tr in form.find_all("tr"):
        th = tr.find("th")
        if th is not None and "data do agendamento" in _norm(th.get_text(" ")):
            data_inp = tr.find("input", attrs={"type": "text"})
    horarios = form.find("select", id=re.compile("horarioSolicitacao"))
    periodo = _PERIODO_AGEND_RE.search(clean(form.get_text(" ")))
    texto = _norm(form.get_text(" "))
    return {
        "form": form,
        "select_tipo": sel_tipo,
        "tipos": opcoes(sel_tipo),
        "select_biblioteca": sel_bib,
        "bibliotecas": opcoes(sel_bib),
        "data": data_inp,
        "select_horario": horarios,
        "horarios": opcoes(horarios),
        "periodo": periodo.groups() if periodo else None,
        "fechada": "não possui dia para agendamento" in texto,
        "titulos": [
            clean(tr.get_text(" "))
            for t in form.find_all("table", id=re.compile(r"titulo$"))
            for tr in t.select("tbody tr")
        ],
        "comentarios": form.find("textarea"),
        "avancar": _botao(form, r"Avan[çc]ar"),
        "link_acervo": jsf.find_link(form, "Pesquisar no Acervo"),
        "mensagens": mensagens_pagina(soup),
    }


def _form_de(html: str, anterior: dict[str, Any]) -> dict[str, Any]:
    """Estado do formulário após uma resposta (AJAX re-renderiza o form inteiro)."""
    novo = analisar_form_agendamento(html)
    if novo["form"] is None:
        novo = {**anterior, "mensagens": novo["mensagens"]}
    vs = _viewstate(html)
    novo["viewstate"] = vs or anterior.get("viewstate")
    return novo


@ferramenta(ESCRITA)
async def agendar_emprestimo(
    material: str,
    biblioteca: str,
    data: str,
    horario: str | None = None,
    tipo: str | None = None,
    comentarios: str | None = None,
    id_titulo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita o agendamento de um empréstimo (Biblioteca > Empréstimos > Agendamento de
    Empréstimo > Novo Agendamento): a biblioteca separa o livro para retirada no dia e horário
    escolhidos, depois de confirmar a solicitação. AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é solicitado: devolve uma prévia com as bibliotecas e tipos de
    agendamento oferecidos e os problemas encontrados. Mostre a prévia ao usuário e só chame
    com confirmar=true e o token_confirmacao da prévia após confirmação explícita. Só livros com exemplar disponível.

    Args:
        material: título do livro (como em pesquisar_acervo).
        biblioteca: biblioteca de envio da solicitação (nome ou trecho).
        data: data do agendamento, dd/mm/aaaa (dentro do período aceito pela biblioteca).
        horario: horário (ex.: "14:00"); obrigatório se houver mais de um disponível.
        tipo: tipo de agendamento, se o SIGAA oferecer mais de um.
        comentarios: observações para o bibliotecário (até 100 caracteres).
        id_titulo: id do título (campo id_titulo de pesquisar_acervo) para desambiguar.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: token devolvido na prévia (obrigatório para confirmar).
    """
    material = clean(material)
    async with get_client().navegar() as nav:
        lista = await _abrir(nav, MENU_AGENDAMENTOS)
        ag = parse_agendamentos(lista.text)
        problemas: list[str] = []
        if len(material) < 2:
            problemas.append("Informe o título do livro (pelo menos 2 caracteres).")
        dia = _data_br(data)
        if dia is None:
            problemas.append(f"Data inválida: '{data}'. Use dd/mm/aaaa.")
        elif dia < hoje_sigaa():
            problemas.append(f"A data {data} já passou.")
        if comentarios and len(comentarios) > 100:
            problemas.append("Comentários: no máximo 100 caracteres.")
        previa: dict[str, Any] = {
            "material": material,
            "biblioteca": biblioteca,
            "data": data,
            "horario": horario,
            "tipo": tipo,
            "comentarios": comentarios,
        }
        tela: dict[str, Any] = {"form": None}
        novo = jsf.find_link(_sopa(lista.text), "Novo Agendamento")
        if novo is None:
            problemas.append(
                "No momento nenhuma biblioteca está aceitando agendamento de empréstimo no "
                "SIGAA (não há a opção 'Novo Agendamento')."
            )
            previa["mensagens_sigaa"] = ag["mensagens"]
        else:
            # abrir o formulário não cria nada (só prepara a operação no SIGAA)
            pagina = await nav.clicar_link(lista, novo)
            tela = analisar_form_agendamento(pagina.text)
            tela["url"] = str(pagina.url)
            if tela["form"] is None:
                problemas.append("; ".join(tela["mensagens"]) or "Formulário não disponível.")
            else:
                previa["bibliotecas_disponiveis"] = list(tela["bibliotecas"])
                previa["tipos_disponiveis"] = list(tela["tipos"])
                bib, prob = _escolher_texto(list(tela["bibliotecas"]), biblioteca, "biblioteca")
                previa["biblioteca"] = bib or biblioteca
                tela["bib"] = bib
                if prob:
                    problemas.append(prob)
                if tela["select_tipo"] is not None:
                    tp, prob = _escolher_texto(list(tela["tipos"]), tipo, "tipo de agendamento")
                    previa["tipo"] = tp or tipo
                    tela["tp"] = tp
                    if prob:
                        problemas.append(prob)

        async def executar() -> dict[str, Any]:
            return await _executar_agendamento(
                nav, tela, material, data, horario, comentarios, id_titulo
            )

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "material": material,
                "id_titulo": id_titulo,
                "biblioteca": tela.get("bib") or biblioteca,
                "tipo": tela.get("tp") or tipo,
                "data": data,
                "horario": horario,
                "comentarios": comentarios,
            },
            executar=executar,
            aviso="NADA foi solicitado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita; só então chame agendar_emprestimo de novo com confirmar=true.",
            consulta="meus_agendamentos(atualizar=true)",
            cache_prefixo=CACHE,
            recusa="Agendamento não realizado",
        )


async def _executar_agendamento(
    nav: Navegador,
    tela: dict[str, Any],
    material: str,
    data: str,
    horario: str | None,
    comentarios: str | None,
    id_titulo: str | None,
) -> dict[str, Any]:
    """Passos do formulário de agendamento como no navegador: tipo/biblioteca e data (AJAX),
    horário, livro (busca no acervo + "Selecionar"), "Avançar >>" e "Cadastrar Solicitação"."""
    base = tela["url"]

    def falha(msg: str, extra: list[str] | None = None) -> dict[str, Any]:
        return {"confirmado": False, "mensagens": (extra or []) + [msg]}

    def dados_atuais(t: dict[str, Any]) -> dict[str, str]:
        d: dict[str, str] = {}
        if t.get("viewstate"):
            d["javax.faces.ViewState"] = t["viewstate"]
        if t.get("select_tipo") is not None and t.get("tp"):
            d[t["select_tipo"]["name"]] = t["tipos"][t["tp"]]
        if t.get("select_biblioteca") is not None and t.get("bib"):
            d[t["select_biblioteca"]["name"]] = t["bibliotecas"][t["bib"]]
        return d

    sel = tela
    if tela["select_biblioteca"] is None or not tela.get("bib"):
        return falha("Campo 'Biblioteca de Envio da Solicitação' não encontrado.")
    if tela["select_tipo"] is not None and tela.get("tp"):
        resp = await nav.enviar(
            submissao_a4j(tela["form"], tela["select_tipo"], tela["tipos"][tela["tp"]], base)
        )
        sel = {**_form_de(resp.text, tela), "tp": tela["tp"], "bib": tela.get("bib")}
    resp = await nav.enviar(
        submissao_a4j(
            sel["form"],
            sel["select_biblioteca"],
            sel["bibliotecas"][tela["bib"]],
            base,
            dados_atuais(sel),
        )
    )
    sel = {**_form_de(resp.text, sel), "tp": tela.get("tp"), "bib": tela["bib"]}
    if sel["fechada"]:
        return falha("A biblioteca não possui dia disponível para agendamento.")
    if sel["periodo"]:
        ini, fim = (_data_br(x) for x in sel["periodo"])
        dia = _data_br(data)
        if ini and fim and dia and not ini <= dia <= fim:
            return falha(
                f"Data fora do período disponível ({sel['periodo'][0]} a {sel['periodo'][1]})."
            )
    if sel["data"] is None:
        return falha("Campo 'Data do Agendamento' não encontrado.", sel["mensagens"])
    resp = await nav.enviar(submissao_a4j(sel["form"], sel["data"], data, base, dados_atuais(sel)))
    sel = {**_form_de(resp.text, sel), "tp": tela.get("tp"), "bib": tela["bib"]}
    hora, prob = _escolher_texto(list(sel["horarios"]), horario, "horário")
    if hora is None:
        return falha(prob or "Nenhum horário disponível nesta data.", sel["mensagens"])
    campos = dados_atuais(sel)
    campos[sel["data"]["name"]] = data
    campos[sel["select_horario"]["name"]] = sel["horarios"][hora]
    if sel["comentarios"] is not None and sel["comentarios"].get("name"):
        campos[sel["comentarios"]["name"]] = comentarios or ""
    # livro: "Pesquisar no Acervo" -> busca -> "Selecionar" (volta ao formulário)
    if sel["link_acervo"] is None:
        return falha("Link 'Pesquisar no Acervo' não encontrado.")
    acao = jsf.parse_jsfcljs(sel["link_acervo"].get("onclick", ""))
    sub = _submissao(sel["form"], base, None, **campos)
    sub.data.update(acao.params if acao else {})
    busca = await nav.enviar(sub)
    resultado = await nav.enviar(montar_busca_acervo(busca, material, "titulo", 25))
    res = parse_resultados_acervo(resultado.text)
    titulo, probs = escolher_titulo(res["titulos"], material, id_titulo)
    if titulo is None:
        return falha("; ".join(probs or res["mensagens"]))
    link = None
    for a in _sopa(resultado.text).find_all(
        "a", onclick=re.compile(rf"'idTitulo'\s*:\s*'{re.escape(titulo.id_titulo or '')}'")
    ):
        if re.search(r"selecionar", jsf.titulo_link(a), re.IGNORECASE):
            link = a
    if link is None:
        return falha("Opção 'Selecionar' do título não encontrada na busca.")
    volta = await nav.clicar_link(resultado, link)
    sel = {**_form_de(volta.text, sel), "tp": tela.get("tp"), "bib": tela["bib"]}
    if sel["form"] is None or not sel["titulos"]:
        return falha("O SIGAA não adicionou o livro à solicitação.", mensagens_pagina(volta.text))
    campos = dados_atuais(sel)
    if sel["select_horario"] is not None:
        campos[sel["select_horario"]["name"]] = sel["horarios"].get(hora, "")
    if sel["comentarios"] is not None and sel["comentarios"].get("name"):
        campos[sel["comentarios"]["name"]] = comentarios or ""
    if sel["avancar"] is None:
        return falha("Botão 'Avançar' não encontrado.")
    resumo = await nav.enviar(_submissao(sel["form"], str(volta.url), sel["avancar"], **campos))
    soup = _sopa(resumo.text)
    form = next((f for f in soup.find_all("form") if _botao(f, r"Cadastrar Solicita")), None)
    if form is None:
        return falha("O SIGAA não aceitou os dados do agendamento.", mensagens_pagina(soup))
    final = await nav.enviar(_submissao(form, str(resumo.url), _botao(form, r"Cadastrar Solicita")))
    return interpretar_resultado(final.text, r"cadastrada com sucesso|sucesso")


@ferramenta(ESCRITA)
async def emitir_quitacao(
    vinculo: str | None = None,
    confirmar: bool = False,
    confirmar_encerramento_vinculo: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Emite o documento de quitação da biblioteca (Biblioteca > Verificar minha Situação /
    Emitir Documento de Quitação). AÇÃO DE ESCRITA IRREVERSÍVEL: ENCERRA O VÍNCULO do
    estudante com a biblioteca (não poderá mais fazer empréstimos com ele). Normalmente só é
    usada na formatura, transferência ou desligamento.

    Sem confirmar=true NADA é feito: devolve um AVISO e a situação atual (vínculos,
    empréstimos ativos, pendências). Mostre o aviso ao usuário. Para executar são necessários
    DOIS confirmadores explícitos: confirmar_encerramento_vinculo=true (só depois de o usuário
    declarar que entende que o vínculo com a biblioteca será encerrado; só com ele a prévia
    traz token_confirmacao) e confirmar=true com o token_confirmacao dessa prévia.

    Args:
        vinculo: vínculo a quitar (trecho do nome), se houver mais de um com quitação.
        confirmar: true somente após confirmação explícita do usuário.
        confirmar_encerramento_vinculo: true somente se o usuário confirmou que quer
            ENCERRAR o vínculo com a biblioteca.
        token_confirmacao: token devolvido na prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        pagina = await _abrir(nav, MENU_SITUACAO)
        res = parse_situacao(pagina.text)
        botoes: list[tuple[VinculoSituacao | None, Tag]] = res["_botoes"]
        problemas: list[str] = []
        nomes = [
            v.vinculo + (" (inativo)" if not v.ativo else "") if v else "sem vínculo"
            for v, _ in botoes
        ]
        escolhido, prob = _escolher_texto(nomes, vinculo, "vínculo") if botoes else (None, None)
        if not botoes:
            motivo = "; ".join(res["mensagens"]) or (
                "o SIGAA não oferece 'Emitir Quitação' (há empréstimos ativos ou pendências?)"
            )
            problemas.append(f"Quitação indisponível: {motivo}")
        elif prob:
            problemas.append(prob)
        idx = nomes.index(escolhido) if escolhido in nomes else None
        alvo = botoes[idx][0] if idx is not None else None
        pendentes = [to_dict(e) for v in res["vinculos"] for e in v.emprestimos_ativos]
        if pendentes:
            problemas.append("Há empréstimos ativos: devolva os livros antes da quitação.")
        if res["sem_pendencias"] is False:
            problemas.append("O SIGAA indica pendências: " + "; ".join(res["situacao"]))
        previa = {
            "ATENCAO": AVISO_QUITACAO,
            "vinculo_a_quitar": escolhido,
            "vinculo_detalhe": alvo.detalhe if alvo else None,
            "situacao": res["situacao"],
            "sem_pendencias": res["sem_pendencias"],
            "emprestimos_ativos": pendentes,
            "vinculos": to_dict(res["vinculos"]),
        }
        if not confirmar_encerramento_vinculo:
            problemas.append(
                "Quitação NÃO emitida: é obrigatório confirmar_encerramento_vinculo=true, só "
                "depois de o usuário confirmar explicitamente que quer ENCERRAR o vínculo com a "
                "biblioteca (só com ele a prévia traz token_confirmacao)."
            )

        async def executar() -> dict[str, Any]:
            assert idx is not None
            form = _form(
                _sopa(pagina.text), "formVerificaSituacaoUsario", "verificaSituacaoUsuario"
            )
            resp = await nav.enviar(_submissao(form, str(pagina.url), botoes[idx][1]))
            soup = _sopa(resp.text)
            texto = clean(soup.get_text(" "))
            if re.search(r"DECLARA[ÇC][ÃA]O DE QUITA[ÇC][ÃA]O", texto):
                cod = re.search(r"c[óo]digo de verifica[çc][ãa]o\s*([\w-]+)", texto, re.IGNORECASE)
                msgs = ["Documento de quitação emitido; o vínculo foi encerrado."]
                if cod:
                    msgs.append(f"Código de verificação: {cod.group(1)}")
                return {"confirmado": True, "mensagens": msgs}
            return interpretar_resultado(resp.text, r"quita[çc][ãa]o emitid|sucesso")

        out = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "vinculo": escolhido,
                "vinculo_detalhe": alvo.detalhe if alvo else None,
                "confirmar_encerramento_vinculo": confirmar_encerramento_vinculo,
            },
            executar=executar,
            aviso="NADA foi feito. " + AVISO_QUITACAO + " Mostre este aviso ao usuário; só "
            "execute se ele pedir explicitamente para ENCERRAR o vínculo, chamando "
            "emitir_quitacao com confirmar=true E confirmar_encerramento_vinculo=true.",
            consulta="situacao_biblioteca(atualizar=true)",
            cache_prefixo=CACHE,
            recusa="O SIGAA recusou a quitação",
        )
        return {"ATENCAO": AVISO_QUITACAO, **out}
