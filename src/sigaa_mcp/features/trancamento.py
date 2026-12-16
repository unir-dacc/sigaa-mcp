"""Trancamento de matrícula: parcial (turmas), em período suplementar e geral (AÇÕES DE
ESCRITA), com consulta das turmas trancáveis e cancelamento da solicitação.

Origem: menu *Ensino* do portal do discente (mapeamento em ``docs/features/trancamento.md``):

* Trancamento Parcial de Matrícula > "Trancar" / "Trancar Matrícula em Período Suplementar"
  (``/sigaa/ensino/trancamento_matricula/solicitacao.jsf``): turmas com checkbox
  ``matriculas`` e motivo por turma (rádio ``motivo<id>`` + texto ``txtMotivo<id>`` para
  "OUTROS") -> "Solicitar Trancamento >>" (resumo, nada gravado) -> "Confirme Seus Dados"
  (senha) + "Confirmar Solicitação" (grava);
* "Exibir Andamento do Trancamento Parcial/em Período Suplementar": ícone "Cancelar
  Solicitação" -> resumo do cancelamento (senha) -> "Cancelar Solicitação" (grava);
* Trancamento Geral > "Iniciar Solicitação de Trancamento Geral"
  (``/sigaa/ensino/trancamento_programa/instrucoes.jsf``): condições + "Estou ciente" ->
  "Continuar >>" -> "Confirme a Suspensão" (senha) + "Confirmar Solicitação" (grava);
  "Exibir Solicitações de Trancamento Geral": ícone "Cancelar Solicitação" (grava direto).

Abrir as telas iniciais só consulta (fontes públicas do SIGAA: ``popularSolicitacao``,
``iniciarTrancamentoRegular`` e ``iniciarMeusTrancamentos`` só validam e encaminham). Toda
escrita passa por ``app.acao_escrita`` (prévia + token). Os passos intermediários
("Solicitar Trancamento >>", "Continuar >>", resumo do cancelamento) não gravam e ficam
dentro de ``executar``, que interrompe sem confirmar se o SIGAA incluir algo além do que a
prévia mostrou (co-requisitos, subunidades) ou pedir um campo desconhecido. A senha da
confirmação é a do login (servidor) e nunca é exibida.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf, parsers
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.app import invalidar_cache as _invalidar
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import _formularios_ensino as fe
from sigaa_mcp.features import solicitacoes_academicas as sa
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    cabecalho_tabela,
    clean,
    extract_messages,
    indice_coluna,
    linhas_proprias,
    normalizar,
    resultado_operacao,
    soup_of,
    valor_ou_none,
)

SECAO_PARCIAL = ("Trancamento Parcial de Matrícula", "Trancamento de Matrícula")
SECAO_GERAL = ("Trancamento Geral", "Suspensão de Programa", "Trancamento de Programa")
LINK_TRANCAR = ("Trancar",)
LINK_TRANCAR_SUPLEMENTAR = ("Trancar Matrícula em Período Suplementar",)
LINK_ANDAMENTO = ("Exibir Andamento do Trancamento Parcial", "Exibir Andamento do Trancamento")
LINK_ANDAMENTO_SUPLEMENTAR = ("Exibir Andamento do Trancamento em Período Suplementar",)
LINK_GERAL = (
    "Iniciar Solicitação de Trancamento Geral",
    "Iniciar Solicitação de Suspensão Regular",
    "Suspensão Regular",
)
LINK_GERAL_LISTA = ("Exibir Solicitações de Trancamento Geral", "Exibir Solicitações de Suspensão")
CACHE = "trancamento:"

_PRAZO_RE = re.compile(
    r"estende-se de (\d{2}/\d{2}/\d{4}) a (\d{2}/\d{2}/\d{4})|"
    r"de (\d{2}/\d{2}/\d{4}) (?:a|at[ée]) (\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
_DIAS_RE = re.compile(r"(?:depois de passar(?:em)?|passados)\s+(\d+)\s+dias", re.IGNORECASE)
_SOLICITADO_EM_RE = re.compile(r"realizado em\s+(.+)$", re.IGNORECASE)

AVISO_PARCIAL = (
    "TRANCAMENTO PARCIAL: é uma solicitação OFICIAL ao SIGAA. As turmas trancadas deixam de ser "
    "cursadas neste período (a carga horária não conta para a integralização e o componente "
    "terá de ser cursado de novo); co-requisitos podem ser trancados junto. Segundo o SIGAA, o "
    "trancamento só se efetiva depois de alguns dias corridos e pode ser cancelado até lá "
    "(cancelar_trancamento); DEPOIS DE EFETIVADO É IRREVERSÍVEL e não pode ser desfeito pelo "
    "sigaa-mcp."
)
AVISO_GERAL = (
    "TRANCAMENTO GERAL (suspensão do vínculo com o curso no período): tranca TODAS as "
    "disciplinas do período letivo de uma vez, CONTA no limite de períodos trancados do curso "
    "(o SIGAA informa o máximo) e pode afetar bolsas, auxílios estudantis, estágio, "
    "restaurante universitário, prazos de integralização e o próprio vínculo. Exige não ter "
    "empréstimos ativos na biblioteca. É uma solicitação OFICIAL; depois de efetivada NÃO pode "
    "ser desfeita pelo sigaa-mcp. Leia as condições exibidas pelo SIGAA abaixo."
)


# --------------------------------------------------------------------------- modelos


@dataclass
class TurmaTrancavel:
    """Linha de "Selecione as matrículas que deseja trancar"."""

    codigo: str | None
    componente: str | None
    turma: str | None = None
    ano_periodo: str | None = None
    status: str | None = None
    periodo_letivo: str | None = None
    data_limite: str | None = None
    trancavel: bool = False
    motivo_bloqueio: str | None = None
    trancamento_solicitado_em: str | None = None
    id_matricula: str | None = field(default=None, repr=False)  # interno (checkbox)

    def publico(self) -> dict[str, Any]:
        return {
            "codigo": self.codigo,
            "componente": self.componente,
            "turma": self.turma,
            "ano_periodo": self.ano_periodo,
            "status": self.status,
            "periodo_letivo": self.periodo_letivo,
            "data_limite": self.data_limite,
            "trancavel": self.trancavel,
            "motivo_bloqueio": self.motivo_bloqueio,
            "trancamento_solicitado_em": self.trancamento_solicitado_em,
        }


@dataclass
class Motivo:
    valor: str
    descricao: str
    exige_justificativa: bool = False


@dataclass
class FormularioTrancamento:
    """Tela "Solicitação de Trancamento de Matrícula" (ou o portal com a mensagem do SIGAA)."""

    aberto: bool  # a tela abriu (sem ela, ``mensagens`` explica)
    turmas: list[TurmaTrancavel] = field(default_factory=list)
    motivos: list[Motivo] = field(default_factory=list)
    instrucoes: list[str] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)
    prazo: dict[str, str] | None = None
    dias_para_efetivar: int | None = None
    form_id: str | None = None
    botao: str | None = None  # name do "Solicitar Trancamento >>"

    @property
    def trancaveis(self) -> list[TurmaTrancavel]:
        return [t for t in self.turmas if t.trancavel]


# --------------------------------------------------------------------------- parsers


def _texto(no: Tag | None) -> str | None:
    return valor_ou_none(no.get_text(" ")) if no is not None else None


def instrucoes(soup: BeautifulSoup) -> list[str]:
    """Parágrafos/itens de ``div.descricaoOperacao`` (texto do SIGAA)."""
    out: list[str] = []
    for div in soup.select("div.descricaoOperacao"):
        for no in div.find_all(["p", "li"]):
            t = clean(no.get_text(" "))
            if (
                t
                and t not in out
                and not re.fullmatch(r"caro\(?a?\)? (aluno|discente).*", t, re.IGNORECASE)
            ):
                out.append(t)
        if not out and (t := clean(div.get_text(" "))):
            out.append(t)
    return out


def prazo_de(textos: list[str]) -> dict[str, str] | None:
    for t in textos:
        if m := _PRAZO_RE.search(t):
            ini, fim = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            return {"inicio": ini, "fim": fim}
    return None


def dias_de(textos: list[str]) -> int | None:
    for t in textos:
        if m := _DIAS_RE.search(t):
            return int(m.group(1))
    return None


def _tabela_trancamento(soup: BeautifulSoup) -> Tag | None:
    for t in soup.select("table.listagem"):
        if t.select_one("label[for^=mat], input[name=matriculas]") is not None:
            return t
        cap = t.find("caption")
        if cap is not None and "matriculas que deseja trancar" in normalizar(cap.get_text(" ")):
            return t
    return None


def _motivos(form: Tag) -> list[Motivo]:
    out: list[Motivo] = []
    vistos: set[str] = set()
    soup = form
    radios = form.find_all("input", attrs={"type": "radio", "name": re.compile(r"^motivo")})
    if not radios:
        return out
    primeiro = radios[0].get("name")
    for r in radios:
        if r.get("name") != primeiro or (v := r.get("value") or "") in vistos:
            continue
        vistos.add(v)
        lab = soup.find("label", attrs={"for": r.get("id")}) if r.get("id") else None
        desc = clean(lab.get_text(" ")) if lab is not None else v
        exige = normalizar(desc) == "outros" or "setDisplayed(true)" in (r.get("onclick") or "")
        out.append(Motivo(valor=v, descricao=desc, exige_justificativa=exige))
    return out


def parse_formulario_trancamento(html: str) -> FormularioTrancamento:
    """Tela de solicitação de trancamento parcial; o portal (fora do prazo/sem calendário)
    vira ``aberto=False`` com as mensagens do SIGAA. Outra página: ``SigaaError``."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela_trancamento(soup)
    if tabela is None:
        if parsers.eh_portal(soup) or msgs:
            return FormularioTrancamento(aberto=False, mensagens=msgs)
        raise SigaaError("Tela de trancamento não reconhecida (o layout do SIGAA mudou?).")
    form = tabela.find_parent("form")
    if form is None:
        raise SigaaError("Formulário de trancamento não encontrado (o layout do SIGAA mudou?).")
    cab = cabecalho_tabela(tabela)
    i_ano = indice_coluna(cab, "ano")
    i_comp = indice_coluna(cab, "componente")
    i_nome = (
        i_comp + 1 if i_comp is not None and cab[i_comp + 1 : i_comp + 2] == [cab[i_comp]] else None
    )
    i_turma = indice_coluna(cab, "turma")
    i_status = indice_coluna(cab, "status", "situa")
    i_per = indice_coluna(cab, "periodo letivo")
    i_lim = indice_coluna(cab, "data limite", "prazo")
    turmas: list[TurmaTrancavel] = []
    for tr in linhas_proprias(tabela):
        if "esconder" in (tr.get("class") or []) or (tr.get("id") or "").startswith("tr_"):
            continue
        cels = tr.find_all("td", recursive=False)
        if len(cels) < max(len(cab) - 1, 4):
            continue

        def cel(i: int | None, cels: list[Tag] = cels) -> Tag | None:
            return cels[i] if i is not None and i < len(cels) else None

        chk = tr.find("input", attrs={"type": "checkbox", "name": "matriculas"})
        lab = tr.find("label", attrs={"for": re.compile(r"^mat")})
        id_mat = chk.get("value") if chk is not None else None
        if id_mat is None and lab is not None:
            id_mat = lab["for"][3:]
        c_nome = cel(i_nome) if i_nome is not None else None
        nome = _texto(lab) if lab is not None else _texto(c_nome)
        cod = _texto(cel(i_comp)) if i_nome is not None else None
        if cod is None or not fe.CODIGO_RE.fullmatch(cod):
            desc = _texto(cel(i_comp)) or ""
            cod = fe.codigo_componente(desc)
            if nome is None:
                nome = valor_ou_none(re.sub(rf"^{re.escape(cod or '')}\s*-?\s*", "", desc))
        solicitado = None
        italico = (c_nome or tr).find("i")
        if italico is not None and (m := _SOLICITADO_EM_RE.search(clean(italico.get_text(" ")))):
            solicitado = m.group(1)
        turmas.append(
            TurmaTrancavel(
                codigo=cod,
                componente=nome,
                turma=_texto(cel(i_turma)),
                ano_periodo=_texto(cel(i_ano)),
                status=_texto(cel(i_status)),
                periodo_letivo=_texto(cel(i_per)),
                data_limite=_texto(cel(i_lim)),
                trancavel=chk is not None and not chk.has_attr("disabled"),
                motivo_bloqueio=valor_ou_none(tr.get("title")),
                trancamento_solicitado_em=solicitado,
                id_matricula=id_mat,
            )
        )
    botao = fe.botao_submit(form, r"solicitar trancamento")
    textos = instrucoes(soup)
    return FormularioTrancamento(
        aberto=True,
        turmas=turmas,
        motivos=_motivos(form),
        instrucoes=textos,
        mensagens=msgs,
        prazo=prazo_de(msgs + textos),
        dias_para_efetivar=dias_de(textos),
        form_id=form.get("id") or form.get("name"),
        botao=botao.get("name") if botao is not None else None,
    )


@dataclass
class ItemResumo:
    codigo: str | None
    descricao: str
    turma: str | None = None
    motivo: str | None = None


def parse_resumo(html: str, legenda: str) -> list[ItemResumo] | None:
    """Turmas da tabela de resumo (``legenda``: "Disciplinas com Trancamento Solicitado" ou
    "Solicitações de Trancamento que Serão Canceladas"); ``None`` se a tabela não existe."""
    soup = soup_of(html)
    alvo = normalizar(legenda)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if t.find("caption") is not None and alvo in normalizar(t.find("caption").get_text())
        ),
        None,
    )
    if tabela is None:
        return None
    cab = cabecalho_tabela(tabela)
    i_comp = indice_coluna(cab, "componente", padrao=0)
    i_turma = indice_coluna(cab, "turma")
    itens: list[ItemResumo] = []
    for tr in linhas_proprias(tabela):
        cels = tr.find_all("td", recursive=False)
        if len(cels) == 1 and itens:
            t = clean(cels[0].get_text(" "))
            if m := re.match(r"motivo\s*:?\s*(.*)$", t, re.IGNORECASE):
                itens[-1].motivo = valor_ou_none(m.group(1))
            continue
        if len(cels) < 2 or i_comp >= len(cels):
            continue
        desc = clean(cels[i_comp].get_text(" "))
        if not desc:
            continue
        itens.append(
            ItemResumo(
                codigo=fe.codigo_componente(desc),
                descricao=desc,
                turma=_texto(cels[i_turma])
                if i_turma is not None and i_turma < len(cels)
                else None,
            )
        )
    return itens


# --------------------------------------------------------------------------- escolhas


def escolher_turmas(
    form: FormularioTrancamento, pedidas: list[str]
) -> tuple[list[TurmaTrancavel], list[str]]:
    """Turmas do formulário pelo código (ex.: DIN00059) ou pelo nome do componente."""
    escolhidas: list[TurmaTrancavel] = []
    probs: list[str] = []
    for pedido in pedidas:
        alvo = normalizar(pedido)
        cands = [t for t in form.turmas if normalizar(t.codigo) == alvo]
        if not cands:
            cands = [t for t in form.turmas if normalizar(t.componente) == alvo]
        if not cands:
            cands = [t for t in form.turmas if alvo and alvo in normalizar(t.componente)]
        if not cands:
            disp = "; ".join(f"{t.codigo} {t.componente}" for t in form.turmas) or "nenhuma"
            probs.append(f"Turma '{pedido}' não está entre as matrículas do período ({disp}).")
            continue
        if len(cands) > 1:
            nomes = "; ".join(f"{t.codigo} {t.componente}" for t in cands)
            probs.append(f"'{pedido}' corresponde a várias turmas ({nomes}); use o código.")
            continue
        t = cands[0]
        if t in escolhidas:
            continue
        if not t.trancavel:
            motivo = t.motivo_bloqueio or (
                f"trancamento já solicitado em {t.trancamento_solicitado_em}"
                if t.trancamento_solicitado_em
                else "o SIGAA não oferece a opção de trancar esta turma"
            )
            probs.append(f"{t.codigo} ({t.componente}) não pode ser trancada: {motivo}")
            continue
        escolhidas.append(t)
    return escolhidas, probs


def escolher_motivo(motivos: list[Motivo], texto: str) -> tuple[Motivo | None, str | None]:
    """Motivo pela descrição (igual > começa com > contém, sem acento) ou pelo valor."""
    alvo = normalizar(texto)
    opcoes = "; ".join(m.descricao for m in motivos) or "nenhum"
    for criterio in (
        lambda m: normalizar(m.descricao) == alvo or m.valor == texto.strip(),
        lambda m: normalizar(m.descricao).startswith(alvo),
        lambda m: alvo in normalizar(m.descricao),
    ):
        achados = [m for m in motivos if alvo and criterio(m)]
        if len(achados) == 1:
            return achados[0], None
        if len(achados) > 1:
            return None, f"Motivo '{texto}' ambíguo; opções do SIGAA: {opcoes}."
    return None, f"Motivo '{texto}' não está entre as opções do SIGAA: {opcoes}."


# --------------------------------------------------------------------------- navegação


def _link(html: str, secoes: tuple[str, ...], textos: tuple[str, ...]) -> Tag | None:
    for s in secoes:
        for t in textos:
            if (a := jsf.link_na_secao(html, s, t, somente_jsf=True)) is not None:
                return a
    return None


async def abrir_menu(
    nav: Navegador, secoes: tuple[str, ...], textos: tuple[str, ...]
) -> httpx.Response:
    """Portal -> item do menu Ensino (clique ``jsfcljs`` que só abre a tela)."""
    portal = await nav.portal()
    link = _link(portal.text, secoes, textos)
    if link is None:
        raise SigaaError(
            f"Item '{secoes[0]} > {textos[0]}' não encontrado no menu Ensino do portal "
            "(a opção não existe para este vínculo ou o SIGAA mudou)."
        )
    return await nav.clicar_link(portal, link)


async def abrir_formulario(
    nav: Navegador, suplementar: bool
) -> tuple[httpx.Response, FormularioTrancamento]:
    links = LINK_TRANCAR_SUPLEMENTAR if suplementar else LINK_TRANCAR
    pagina = await abrir_menu(nav, SECAO_PARCIAL, links)
    return pagina, parse_formulario_trancamento(pagina.text)


def _resumo_formulario(f: FormularioTrancamento, suplementar: bool) -> dict[str, Any]:
    trancaveis = f.trancaveis
    return {
        "suplementar": suplementar,
        "aberto": f.aberto,
        "pode_trancar": bool(trancaveis),
        "prazo": f.prazo,
        "dias_para_efetivar": f.dias_para_efetivar,
        "turmas": [t.publico() for t in f.turmas],
        "motivos": [
            {
                "descricao": m.descricao,
                "valor": m.valor,
                "exige_justificativa": m.exige_justificativa,
            }
            for m in f.motivos
        ],
        "efeitos": f.instrucoes,
        "mensagens": f.mensagens,
        "observacao": (
            "Use trancar_turmas com os códigos das turmas trancáveis e um dos motivos."
            if trancaveis
            else "Nenhuma turma pode ser trancada agora; veja as mensagens/motivos do SIGAA."
        ),
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def turmas_trancaveis(suplementar: bool = False, atualizar: bool = False) -> Any:
    """Turmas que podem ter o trancamento parcial solicitado (consulta; não tranca nada).

    Origem: Ensino > Trancamento Parcial de Matrícula > Trancar (ou "Trancar Matrícula em
    Período Suplementar"). Retorna: aberto (a tela abriu), pode_trancar, prazo
    ({inicio, fim} do calendário, quando o SIGAA informa), dias_para_efetivar (o trancamento
    só se efetiva depois desses dias, e pode ser cancelado até lá), turmas (codigo,
    componente, turma, status, data_limite, trancavel e motivo_bloqueio, ex.: "Prazo
    expirado"), motivos aceitos pelo SIGAA (descricao; exige_justificativa no "OUTROS"),
    efeitos (texto do SIGAA) e mensagens (ex.: fora do período).

    Args:
        suplementar: true para o trancamento em período suplementar.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            _, form = await abrir_formulario(nav, suplementar)
        return _resumo_formulario(form, suplementar)

    return await cached(f"{CACHE}parcial:{int(suplementar)}", f, atualizar)


async def _resumir_trancamento(
    nav: Navegador,
    pagina: httpx.Response,
    form: FormularioTrancamento,
    turmas: list[TurmaTrancavel],
    motivo: Motivo,
    justificativa: str | None,
    dados: dict[str, str | None],
) -> tuple[httpx.Response | None, dict[str, Any] | None]:
    """ "Solicitar Trancamento >>" (não grava): resumo conferido + caixa de confirmação que dê
    para preencher (até ``TENTATIVAS`` envios). ``(resumo, None)`` ou ``(None, erro)``."""
    soup = soup_of(pagina.text)
    form_tag = jsf.find_form(soup, form.form_id or "")
    botao = form_tag.find("input", attrs={"name": form.botao}) if form.botao else None
    if botao is None:
        return None, fe.nada_enviado("botão 'Solicitar Trancamento' não encontrado.")
    extra: dict[str, Any] = {"matriculas": [t.id_matricula for t in turmas]}
    for t in turmas:
        extra[f"motivo{t.id_matricula}"] = motivo.valor
        extra[f"txtMotivo{t.id_matricula}"] = justificativa or ""
    sub = fe.submissao_botao(soup, botao, str(pagina.url), extra, form=form_tag)
    esperado = {normalizar(t.codigo) for t in turmas}
    resumo = None
    for _ in range(fe.TENTATIVAS):
        try:
            resumo = await nav.enviar(sub)
        except httpx.HTTPError as e:
            raise SigaaError(
                "O SIGAA não respondeu ao preparar o resumo do trancamento; nada foi registrado."
            ) from e
        itens = parse_resumo(resumo.text, "Disciplinas com Trancamento Solicitado")
        if itens is None or fe.botao_submit(soup_of(resumo.text), r"^confirmar") is None:
            msgs = extract_messages(resumo.text)
            return None, fe.nada_enviado(
                "o SIGAA não aceitou a seleção" + (f": {'; '.join(msgs)}" if msgs else "."), msgs
            )
        listados = {normalizar(i.codigo or i.descricao) for i in itens}
        if listados != esperado:
            extras = [
                i.descricao for i in itens if normalizar(i.codigo or i.descricao) not in esperado
            ]
            return None, fe.nada_enviado(
                "o SIGAA trancaria também "
                + ("; ".join(extras) or "outras turmas")
                + " (co-requisito ou subunidade de bloco), o que não estava na prévia. Inclua "
                "essas turmas em 'turmas' e gere uma nova prévia.",
                extract_messages(resumo.text),
            )
        conf_form = _form_confirmacao(soup_of(resumo.text))
        if conf_form is None or fe.satisfaz(fe.confirmacao_do_form(conf_form), dados):
            return resumo, None
    return resumo, None


def _form_confirmacao(soup: BeautifulSoup) -> Tag | None:
    botao = fe.botao_submit(soup, r"^confirmar")
    return fe.form_do_botao(soup, botao) if botao is not None else None


async def _confirmar(
    nav: Navegador,
    pagina: httpx.Response,
    padrao_botao: str,
    dados: dict[str, str | None],
    conhecidos: tuple[str, ...] = (),
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Preenche "Confirme Seus Dados" e clica no botão final (o POST que GRAVA). Campo
    visível desconhecido ou dado de confirmação faltando: nada é enviado."""
    soup = soup_of(pagina.text)
    botao = fe.botao_submit(soup, padrao_botao)
    form = fe.form_do_botao(soup, botao) if botao is not None else None
    if botao is None or form is None:
        msgs = extract_messages(soup)
        return fe.nada_enviado("tela de confirmação não reconhecida.", msgs)
    desconhecidos = [
        fe.rotulo_campo(soup, c)
        for c in fe.campos_visiveis(form)
        if not any(re.search(k, c.get("name") or "", re.IGNORECASE) for k in conhecidos)
    ]
    if desconhecidos:
        return fe.nada_enviado(
            "a tela de confirmação pede campos que o sigaa-mcp não conhece ("
            + "; ".join(desconhecidos)
            + "); faça esta operação diretamente no SIGAA."
        )
    valores, probs = fe.preencher_confirmacao(
        fe.confirmacao_do_form(form), dados, fe.senha_servidor(nav)
    )
    if probs:
        return fe.nada_enviado(" ".join(probs))
    sub = fe.submissao_botao(soup, botao, str(pagina.url), {**valores, **(extra or {})}, form=form)
    resp = await nav.enviar(sub)
    _invalidar("solicitacoes:")
    return {**resultado_operacao(resp.text), "_resposta": resp}


@ferramenta(ESCRITA)
async def trancar_turmas(
    turmas: list[str],
    motivo: str,
    justificativa: str | None = None,
    suplementar: bool = False,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita o TRANCAMENTO PARCIAL de turmas do período (AÇÃO DE ESCRITA, solicitação
    oficial). Sem confirmar=true NADA é feito: devolve uma prévia (turmas, motivo, prazo,
    efeitos e o aviso) e um token_confirmacao. Mostre a prévia ao usuário e só chame de novo
    com os MESMOS parâmetros, confirmar=true e o token após confirmação explícita. Depois de
    efetivado (alguns dias após o pedido) o trancamento é IRREVERSÍVEL. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com andamento_solicitacoes(tipos=
    ["trancamento_parcial"], atualizar=true).

    Antes, consulte turmas_trancaveis (turmas e motivos aceitos). Se o SIGAA quiser trancar
    junto co-requisitos/subunidades que não estão na lista, nada é enviado.

    Args:
        turmas: códigos (ex.: ["DIN00059"]) ou nomes dos componentes a trancar.
        motivo: um dos motivos do SIGAA (ex.: "Semestre com carga horária excessiva"); o
            mesmo para todas as turmas.
        justificativa: texto obrigatório quando o motivo é "OUTROS" (só usado nesse caso).
        suplementar: true para trancar no período suplementar.
        data_nascimento: dd/mm/aaaa, só se o SIGAA pedir na confirmação (opcional).
        cpf: só se o SIGAA pedir na confirmação (opcional).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    turmas = [t for t in (turmas or []) if t and t.strip()]
    probs_locais = fe.problemas_dados(data_nascimento, cpf)
    if not turmas:
        probs_locais.append("Informe ao menos uma turma (código ou nome).")
    dados = fe.dados_confirmacao(data_nascimento, cpf)
    async with get_client().navegar() as nav:
        pagina, form = await abrir_formulario(nav, suplementar)
        problemas = list(probs_locais)
        escolhidas: list[TurmaTrancavel] = []
        mot: Motivo | None = None
        if not form.aberto:
            problemas.append(
                "O SIGAA não abriu a tela de trancamento: "
                + ("; ".join(form.mensagens) or "motivo não informado.")
            )
        else:
            escolhidas, probs = escolher_turmas(form, turmas)
            problemas += probs
            mot, prob = escolher_motivo(form.motivos, motivo or "")
            if prob:
                problemas.append(prob)
            if mot is not None and mot.exige_justificativa and not (justificativa or "").strip():
                problemas.append(f"O motivo '{mot.descricao}' exige justificativa.")
            if mot is not None and not mot.exige_justificativa and (justificativa or "").strip():
                problemas.append(
                    "justificativa só é usada com o motivo 'OUTROS'; retire-a ou use esse motivo."
                )
            if form.botao is None:
                problemas.append("Botão 'Solicitar Trancamento' não encontrado (o SIGAA mudou?).")
        previa = {
            "ATENCAO": AVISO_PARCIAL,
            "tipo": "trancamento em período suplementar" if suplementar else "trancamento parcial",
            "turmas": [t.publico() for t in escolhidas],
            "motivo": mot.descricao if mot else motivo,
            "justificativa": justificativa if mot and mot.exige_justificativa else None,
            "prazo": form.prazo,
            "dias_para_efetivar": form.dias_para_efetivar,
            "efeitos_segundo_o_sigaa": form.instrucoes,
            "mensagens_do_sigaa": form.mensagens,
            "confirmacao": fe.nota_confirmacao(),
        }

        async def executar() -> dict[str, Any]:
            assert mot is not None
            resumo, erro = await _resumir_trancamento(
                nav, pagina, form, escolhidas, mot, justificativa, dados
            )
            if erro is not None or resumo is None:
                return erro or fe.nada_enviado("resumo não obtido.")
            res = await _confirmar(nav, resumo, r"^confirmar solicita", dados)
            res.pop("_resposta", None)
            if res.get("confirmado"):
                chave = "trancamento_periodo_suplementar" if suplementar else "trancamento_parcial"
                res["conferencia"] = await fe.conferir_andamento(nav, chave)
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turmas": sorted(f"{t.id_matricula}:{t.codigo}:{t.turma}" for t in escolhidas),
                "motivo": mot.valor if mot else motivo,
                "justificativa": justificativa,
                "suplementar": suplementar,
                **fe.parametros_confirmacao(data_nascimento, cpf),
            },
            executar=executar,
            aviso="NADA foi feito. " + AVISO_PARCIAL + " Mostre esta prévia ao usuário e peça "
            "confirmação explícita.",
            consulta='andamento_solicitacoes(tipos=["trancamento_parcial"], atualizar=true)',
            cache_prefixo=CACHE,
            chave="solicitado",
            recusa="O SIGAA recusou o trancamento",
        )


# --------------------------------------------------------------------------- trancamento geral


@dataclass
class InstrucoesGeral:
    aberto: bool
    instrucoes: list[str] = field(default_factory=list)
    ciente: str | None = None  # rótulo do "Estou ciente..."
    mensagens: list[str] = field(default_factory=list)
    prazo: dict[str, str] | None = None
    dias_para_efetivar: int | None = None


def parse_instrucoes_geral(html: str) -> tuple[InstrucoesGeral, Tag | None, Tag | None]:
    """Tela de condições do trancamento geral: (dados, checkbox "ciente", botão
    "Continuar"). Portal (fora do prazo, pendências) -> ``aberto=False`` com as mensagens."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    botao = fe.botao_submit(soup, r"^continuar")
    chk = None
    if botao is not None and (form := fe.form_do_botao(soup, botao)) is not None:
        chk = next(
            (
                c
                for c in form.find_all("input", attrs={"type": "checkbox"})
                if "ciente" in f"{c.get('id')} {c.get('name')}".casefold()
            ),
            None,
        )
    if botao is None or chk is None:
        if parsers.eh_portal(soup) or msgs:
            return InstrucoesGeral(aberto=False, mensagens=msgs, prazo=prazo_de(msgs)), None, None
        raise SigaaError("Tela do trancamento geral não reconhecida (o layout do SIGAA mudou?).")
    textos = instrucoes(soup)
    lab = fe.rotulo_campo(soup, chk)
    return (
        InstrucoesGeral(
            aberto=True,
            instrucoes=textos,
            ciente=lab,
            mensagens=msgs,
            prazo=prazo_de(msgs + textos),
            dias_para_efetivar=dias_de(textos),
        ),
        chk,
        botao,
    )


#: Campos (name, regex) do formulário final do trancamento geral que o sigaa-mcp preenche.
_CAMPO_MOTIVO = r"motivo"
_CAMPO_JUSTIFICATIVA = r"justificativa|observa|outroMotivo"


def _preencher_motivo_geral(
    soup: BeautifulSoup, form: Tag, motivo: str | None, justificativa: str | None
) -> tuple[dict[str, Any], dict[str, bool], str | None]:
    """Valores de motivo/justificativa se o formulário tiver esses campos. Devolve (campos,
    {"motivo_enviado", "justificativa_enviada"}, problema)."""
    extra: dict[str, Any] = {}
    enviados = {"motivo_enviado": False, "justificativa_enviada": False}
    campos = fe.campos_visiveis(form)
    mot = [c for c in campos if re.search(_CAMPO_MOTIVO, c.get("name") or "", re.IGNORECASE)]
    jus = [
        c
        for c in campos
        if c not in mot and re.search(_CAMPO_JUSTIFICATIVA, c.get("name") or "", re.IGNORECASE)
    ]
    if mot:
        if not motivo:
            return extra, enviados, "o SIGAA pede o motivo do trancamento geral: informe motivo."
        c = mot[0]
        if c.name == "select":
            valor, _ = jsf.opcao_por_texto(c, motivo, "motivos")
        else:  # rádios
            radios = form.find_all("input", attrs={"type": "radio", "name": c.get("name")})
            opcoes = [Motivo(r.get("value") or "", fe.rotulo_campo(soup, r)) for r in radios]
            m, prob = escolher_motivo(opcoes, motivo)
            if m is None:
                return extra, enviados, prob
            valor = m.valor
        extra[c["name"]] = valor
        enviados["motivo_enviado"] = True
    if jus and justificativa:
        extra[jus[0]["name"]] = justificativa
        enviados["justificativa_enviada"] = True
    return extra, enviados, None


@ferramenta(ESCRITA)
async def trancamento_geral(
    motivo: str | None = None,
    justificativa: str | None = None,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    confirmar_trancamento_geral: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Inicia a solicitação de TRANCAMENTO GERAL do curso no período (AÇÃO DE ESCRITA GRAVE,
    solicitação oficial): tranca TODAS as disciplinas, conta no limite de trancamentos e pode
    afetar bolsas, auxílios e o vínculo.

    Sem confirmar=true NADA é feito: devolve o AVISO, as condições exibidas pelo SIGAA e o
    prazo. Para executar são necessários DOIS confirmadores explícitos:
    confirmar_trancamento_geral=true (só depois de o usuário declarar que entende as
    consequências do trancamento GERAL; só com ele a prévia traz token_confirmacao) e
    confirmar=true com o token_confirmacao dessa prévia. Nunca confirme por conta própria. Se
    a resposta trouxer resultado_incerto, NÃO repita: confira com andamento_solicitacoes(tipos=
    ["trancamento_geral"], atualizar=true).

    Args:
        motivo: motivo do trancamento, enviado só se o formulário do SIGAA pedir (a versão
            conhecida não pede); se pedir e faltar, nada é enviado.
        justificativa: texto livre, enviado só se o formulário tiver esse campo.
        data_nascimento: dd/mm/aaaa, só se o SIGAA pedir na confirmação (opcional).
        cpf: só se o SIGAA pedir na confirmação (opcional).
        confirmar: true somente após confirmação explícita do usuário.
        confirmar_trancamento_geral: true somente se o usuário confirmou que quer TRANCAR O
            CURSO inteiro no período.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    dados = fe.dados_confirmacao(data_nascimento, cpf)
    problemas = fe.problemas_dados(data_nascimento, cpf)
    async with get_client().navegar() as nav:
        pagina = await abrir_menu(nav, SECAO_GERAL, LINK_GERAL)
        info, chk, botao = parse_instrucoes_geral(pagina.text)
        if not info.aberto:
            problemas.append(
                "Trancamento geral indisponível no SIGAA agora: "
                + ("; ".join(info.mensagens) or "motivo não informado.")
            )
        if not confirmar_trancamento_geral:
            problemas.append(
                "Trancamento geral NÃO solicitado: é obrigatório confirmar_trancamento_geral=true, "
                "só depois de o usuário confirmar explicitamente que quer TRANCAR O CURSO no "
                "período (só com ele a prévia traz token_confirmacao)."
            )
        previa = {
            "ATENCAO": AVISO_GERAL,
            "condicoes_do_sigaa": info.instrucoes,
            "declaracao_de_ciencia": info.ciente,
            "prazo": info.prazo,
            "dias_para_efetivar": info.dias_para_efetivar,
            "mensagens_do_sigaa": info.mensagens,
            "motivo": motivo,
            "justificativa": justificativa,
            "observacao_motivo": "motivo/justificativa só são enviados se o formulário final do "
            "SIGAA tiver esses campos (a versão conhecida pede apenas a confirmação com senha).",
            "confirmacao": fe.nota_confirmacao(),
        }

        async def executar() -> dict[str, Any]:
            assert chk is not None and botao is not None
            soup = soup_of(pagina.text)
            sub = fe.submissao_botao(
                soup, botao, str(pagina.url), {chk["name"]: chk.get("value") or "on"}
            )
            form_final = None
            for _ in range(fe.TENTATIVAS):
                try:
                    tela = await nav.enviar(sub)  # "Continuar >>": não grava
                except httpx.HTTPError as e:
                    raise SigaaError(
                        "O SIGAA não respondeu ao abrir a confirmação; nada foi registrado."
                    ) from e
                form_final = _form_confirmacao(soup_of(tela.text))
                if form_final is None:
                    msgs = extract_messages(tela.text)
                    return fe.nada_enviado(
                        "o SIGAA não abriu a confirmação"
                        + (f": {'; '.join(msgs)}" if msgs else "."),
                        msgs,
                    )
                if fe.satisfaz(fe.confirmacao_do_form(form_final), dados):
                    break
            soup_t = soup_of(tela.text)
            extra, enviados, prob = _preencher_motivo_geral(
                soup_t, form_final, motivo, justificativa
            )
            if prob:
                return fe.nada_enviado(prob)
            res = await _confirmar(
                nav,
                tela,
                r"^confirmar solicita",
                dados,
                conhecidos=(_CAMPO_MOTIVO, _CAMPO_JUSTIFICATIVA),
                extra=extra,
            )
            resp = res.pop("_resposta", None)
            if "erro" not in res:
                res.update(enviados)
            if res.get("confirmado") and resp is not None:
                sols, msgs = sa.parse_solicitacoes(resp.text)
                res["conferencia"] = {
                    "tipo": "trancamento_geral",
                    "solicitacoes": to_dict(sols),
                    "mensagens": msgs,
                }
            return res

        out = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "motivo": motivo,
                "justificativa": justificativa,
                "confirmar_trancamento_geral": confirmar_trancamento_geral,
                **fe.parametros_confirmacao(data_nascimento, cpf),
            },
            executar=executar,
            aviso="NADA foi feito. " + AVISO_GERAL + " Mostre este aviso ao usuário; só execute "
            "se ele pedir explicitamente para TRANCAR O CURSO, chamando trancamento_geral com "
            "confirmar=true E confirmar_trancamento_geral=true.",
            consulta='andamento_solicitacoes(tipos=["trancamento_geral"], atualizar=true)',
            cache_prefixo=CACHE,
            chave="solicitado",
            recusa="O SIGAA recusou o trancamento geral",
        )
        return {"ATENCAO": AVISO_GERAL, **out}


# --------------------------------------------------------------------------- cancelamento


@dataclass
class SolicitacaoCancelavel:
    tipo: str
    descricao: str  # componente ("COD - NOME") ou "Trancamento geral AAAA.P"
    codigo: str | None = None
    turma: str | None = None
    ano_periodo: str | None = None
    status: str | None = None
    data: str | None = None
    cancelavel: bool = False
    _botao: Tag | None = field(default=None, repr=False)

    def publico(self) -> dict[str, Any]:
        return {
            "descricao": self.descricao,
            "codigo": self.codigo,
            "turma": self.turma,
            "ano_periodo": self.ano_periodo,
            "status": self.status,
            "data": self.data,
            "cancelavel": self.cancelavel,
        }


def _botao_cancelar(tr: Tag) -> Tag | None:
    return fe.botao_submit(tr, r"cancelar solicita")


def parse_solicitacoes_cancelaveis(
    html: str, tipo: str
) -> tuple[list[SolicitacaoCancelavel], list[str]]:
    """Linhas das listas de andamento (parcial/suplementar: "Solicitações de Trancamento
    Realizadas"; geral: "Solicitações Cadastradas") com o ícone "Cancelar Solicitação"."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    out: list[SolicitacaoCancelavel] = []
    for tabela in soup.select("table.listagem"):
        cab = cabecalho_tabela(tabela)
        if not cab or indice_coluna(cab, "status", "situa") is None:
            continue
        i_comp = indice_coluna(cab, "componente")
        i_turma = indice_coluna(cab, "turma")
        i_ano = indice_coluna(cab, "ano")
        i_status = indice_coluna(cab, "status", "situa")
        i_data = indice_coluna(cab, "data solicita", "data de cadastro", "data")
        for tr in linhas_proprias(tabela):
            cels = tr.find_all("td", recursive=False)
            if len(cels) < 3:
                continue

            def cel(i: int | None, cels: list[Tag] = cels) -> str | None:
                return _texto(cels[i]) if i is not None and i < len(cels) else None

            comp = cel(i_comp)
            ano = cel(i_ano)
            botao = _botao_cancelar(tr)
            out.append(
                SolicitacaoCancelavel(
                    tipo=tipo,
                    descricao=comp or f"Trancamento geral {ano or ''}".strip(),
                    codigo=fe.codigo_componente(comp),
                    turma=cel(i_turma),
                    ano_periodo=ano,
                    status=cel(i_status),
                    data=cel(i_data),
                    cancelavel=botao is not None,
                    _botao=botao,
                )
            )
    return out, msgs


_LISTAS = {
    "parcial": (SECAO_PARCIAL, LINK_ANDAMENTO, "trancamento_parcial"),
    "suplementar": (SECAO_PARCIAL, LINK_ANDAMENTO_SUPLEMENTAR, "trancamento_periodo_suplementar"),
    "geral": (SECAO_GERAL, LINK_GERAL_LISTA, "trancamento_geral"),
}


def escolher_cancelavel(
    sols: list[SolicitacaoCancelavel], tipo: str, turma: str | None
) -> tuple[SolicitacaoCancelavel | None, str | None]:
    cands = [s for s in sols if s.cancelavel]
    if turma:
        alvo = normalizar(turma)
        cands = [
            s for s in cands if normalizar(s.codigo) == alvo or alvo in normalizar(s.descricao)
        ]
    elif tipo != "geral":
        return None, "Informe a turma (código ou nome do componente) cujo trancamento cancelar."
    if len(cands) == 1:
        return cands[0], None
    lista = "; ".join(f"{s.descricao} ({s.status})" for s in sols) or "nenhuma"
    if not cands:
        return None, (
            "Nenhuma solicitação cancelável" + (f" para '{turma}'" if turma else "") + ". "
            f"Solicitações: {lista}. (O SIGAA só oferece cancelar dentro do prazo.)"
        )
    return None, f"Várias solicitações canceláveis; especifique a turma. Solicitações: {lista}."


@ferramenta(ESCRITA)
async def cancelar_trancamento(
    tipo: str = "parcial",
    turma: str | None = None,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Cancela uma solicitação de trancamento ainda não efetivada (AÇÃO DE ESCRITA), pelo
    ícone "Cancelar Solicitação" das listas de andamento do SIGAA (só existe dentro do
    prazo). Sem confirmar=true NADA é feito: devolve uma prévia e um token_confirmacao.
    Mostre a prévia ao usuário e só chame de novo com os MESMOS parâmetros, confirmar=true e
    o token após confirmação explícita. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com andamento_solicitacoes(atualizar=true).

    Args:
        tipo: "parcial" (padrão), "suplementar" (período suplementar) ou "geral".
        turma: código ou nome do componente (obrigatório para parcial/suplementar).
        data_nascimento: dd/mm/aaaa, só se o SIGAA pedir na confirmação (opcional).
        cpf: só se o SIGAA pedir na confirmação (opcional).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    tipo = normalizar(tipo or "parcial").replace(" ", "_")
    if tipo not in _LISTAS:
        raise SigaaError(f"Tipo inválido: '{tipo}'. Use parcial, suplementar ou geral.")
    secoes, links, chave = _LISTAS[tipo]
    dados = fe.dados_confirmacao(data_nascimento, cpf)
    problemas = fe.problemas_dados(data_nascimento, cpf)
    async with get_client().navegar() as nav:
        pagina = await abrir_menu(nav, secoes, links)
        sols, msgs = parse_solicitacoes_cancelaveis(pagina.text, tipo)
        alvo, prob = escolher_cancelavel(sols, tipo, turma)
        if prob:
            problemas.append(prob + (f" Mensagens do SIGAA: {'; '.join(msgs)}" if msgs else ""))
        previa = {
            "tipo": tipo,
            "solicitacao": alvo.publico() if alvo else None,
            "efeito": (
                "A solicitação de trancamento será CANCELADA e a matrícula continua ativa; "
                "co-requisitos trancados junto também têm o trancamento cancelado (o SIGAA "
                "mostra no resumo)."
                if tipo != "geral"
                else "A solicitação de trancamento geral será CANCELADA (o curso segue ativo)."
            ),
            "confirmacao": fe.nota_confirmacao() if tipo != "geral" else None,
            "mensagens_do_sigaa": msgs,
        }

        async def executar() -> dict[str, Any]:
            assert alvo is not None and alvo._botao is not None
            soup = soup_of(pagina.text)
            sub = fe.submissao_botao(soup, alvo._botao, str(pagina.url))
            if tipo == "geral":  # o ícone grava direto (sem tela de confirmação)
                resp = await nav.enviar(sub)
                _invalidar("solicitacoes:")
                return resultado_operacao(resp.text)
            try:
                resumo = await nav.enviar(sub)  # resumo do cancelamento: não grava
            except httpx.HTTPError as e:
                raise SigaaError(
                    "O SIGAA não respondeu ao abrir o resumo do cancelamento; nada foi registrado."
                ) from e
            itens = parse_resumo(resumo.text, "Solicitações de Trancamento que Serão Canceladas")
            if not itens:
                msgs2 = extract_messages(resumo.text)
                return fe.nada_enviado(
                    "o SIGAA não abriu o resumo do cancelamento"
                    + (f": {'; '.join(msgs2)}" if msgs2 else "."),
                    msgs2,
                )
            outros = [i.descricao for i in itens if normalizar(i.codigo) != normalizar(alvo.codigo)]
            if outros:
                return fe.nada_enviado(
                    "o SIGAA cancelaria também " + "; ".join(outros) + " (co-requisitos), o que "
                    "não estava na prévia; faça este cancelamento diretamente no SIGAA."
                )
            res = await _confirmar(nav, resumo, r"^cancelar solicita", dados)
            res.pop("_resposta", None)
            if res.get("confirmado"):
                res["conferencia"] = await fe.conferir_andamento(nav, chave)
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": tipo,
                "solicitacao": f"{alvo.codigo}:{alvo.turma}:{alvo.ano_periodo}" if alvo else None,
                **fe.parametros_confirmacao(data_nascimento, cpf),
            },
            executar=executar,
            aviso="NADA foi feito. Mostre esta prévia ao usuário e peça confirmação explícita; "
            "só então chame cancelar_trancamento de novo com confirmar=true.",
            consulta=f'andamento_solicitacoes(tipos=["{chave}"], atualizar=true)',
            cache_prefixo=CACHE,
            chave="cancelado",
            recusa="O SIGAA recusou o cancelamento",
        )
