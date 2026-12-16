"""Reposição de avaliação: avaliações elegíveis e solicitação de reposição (AÇÃO DE ESCRITA).

Origem: menu *Ensino > Reposição de Avaliação > Solicitar Reposição de Avaliação* do portal
do discente (``/sigaa/graduacao/solicitacao_reposicao_prova/lista_turmas.jsf``): lista as
turmas com as avaliações perdidas que ainda estão no prazo; o ícone "Selecionar Avaliação"
abre o formulário multipart (``form.jsf``: justificativa obrigatória + anexo opcional) cujo
botão "Confirmar" grava a solicitação e envia e-mail ao(s) docente(s). Mapeamento em
``docs/features/reposicao_avaliacao.md``.

Abrir a lista e o formulário não grava nada (no código do SIGAA, ``iniciar`` e
``iniciarSolicitacao`` só consultam); só o botão "Confirmar" registra a solicitação, e ele só
é clicado com ``confirmar=True`` e o ``token_confirmacao`` da prévia.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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
    ferramenta,
    get_client,
    invalidar_cache,
    mensagem_erro,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import solicitacoes_academicas as sa
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    data_iso,
    eh_portal,
    extract_messages,
    indice_coluna,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

SECAO = "Reposição de Avaliação"
LINK_SOLICITAR = "Solicitar Reposição de Avaliação"
#: Tamanho máximo do anexo quando o formulário não informa (padrão do SIGAA: 5 MB).
TAMANHO_MAXIMO_PADRAO_MB = 5
MB = 1024 * 1024

_DISCIPLINA_RE = re.compile(r"^(?P<codigo>\S+)\s+-\s+(?P<nome>.+)$")
_TAMANHO_RE = re.compile(r"Tamanho m[áa]ximo:?\s*([\d.,]+)\s*MB", re.IGNORECASE)
_SELECIONAR_RE = re.compile(r"selecionar avalia", re.IGNORECASE)
_TIPOS_OCULTOS = {"hidden", "submit", "button", "image", "reset"}


# --------------------------------------------------------------------------- modelos


@dataclass
class AvaliacaoReposicao:
    """Avaliação perdida que o SIGAA aceita para reposição (lista "Solicitar")."""

    indice: int  # posição na lista (1, 2, ...)
    codigo: str | None  # código do componente (ex.: DIN00059)
    disciplina: str | None
    turma: str | None  # número da turma (ex.: "01")
    docentes: str | None
    avaliacao: str | None  # descrição (ex.: "2ª Avaliação")
    data: str | None  # ISO (aaaa-mm-dd)
    data_original: str | None  # dd/mm/aaaa, como no SIGAA
    hora: str | None


@dataclass
class ItemReposicao:
    """Avaliação + o link "Selecionar Avaliação" (``jsfcljs`` com ``idAvaliacao``)."""

    avaliacao: AvaliacaoReposicao
    link: Tag
    id_avaliacao: str | None


@dataclass
class FormularioReposicao:
    """Formulário multipart "Reposição de Avalição" (``form.jsf``)."""

    form_id: str
    action: str
    multipart: bool
    campo_justificativa: str | None
    campo_arquivo: str | None
    botao_confirmar: tuple[str, str] | None
    tamanho_maximo_mb: float | None
    dados: dict[str, str] = field(default_factory=dict)  # Turma, Avaliação, Data/Hora...
    campos_desconhecidos: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers (puros)


def _link_selecionar(tr: Tag) -> Tag | None:
    for a in tr.find_all("a"):
        if "jsfcljs" not in (a.get("onclick") or ""):
            continue
        img = a.find("img")
        if _SELECIONAR_RE.search(jsf.titulo_link(a)) or (
            img is not None and "avancar" in (img.get("src") or "")
        ):
            return a
    return None


def _tabela_turmas(soup: BeautifulSoup) -> Tag | None:
    """``table.listagem`` externa (cabeçalho Disciplina | Turma | Docente(s))."""
    for t in soup.select("table.listagem"):
        cab = normalizar(" ".join(c.get_text(" ") for c in t.select("thead td, thead th")))
        if "disciplina" in cab and "docente" in cab:
            return t
    return None


def parse_avaliacoes(html: str) -> tuple[list[ItemReposicao], list[str]]:
    """Turmas e avaliações da tela "Solicitar de Reposição de Avaliação".

    Linha da turma (``tr`` da tabela externa): "CÓDIGO - Nome" | turma | docentes; cada
    avaliação fica numa ``table.listagem`` aninhada (Avaliação | Data | Hora | ícone). Sem
    avaliações no prazo o SIGAA volta ao portal com "Não existe nenhuma Avaliação disponível
    para Reposição, ou está fora do prazo...": lista vazia + mensagens."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    externa = _tabela_turmas(soup)
    if externa is None:
        if msgs or eh_portal(soup, [LINK_SOLICITAR]):
            return [], msgs
        raise SigaaError("Página de reposição de avaliação não reconhecida (o SIGAA mudou?).")
    itens: list[ItemReposicao] = []
    grupo: dict[str, str | None] = {}
    cab: list[str] = ["Avaliação", "Data", "Hora"]
    for tr in externa.find_all("tr"):
        tabela = tr.find_parent("table")
        if tabela is externa:
            if tr.find_parent("thead") is not None or tr.find("table") is not None:
                continue
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 2:
                continue
            texto = clean(tds[0].get_text(" "))
            m = _DISCIPLINA_RE.match(texto)
            grupo = {
                "codigo": m.group("codigo") if m else None,
                "disciplina": (m.group("nome") if m else texto) or None,
                "turma": clean(tds[1].get_text(" ")) or None,
                "docentes": clean(tds[2].get_text(" ")) or None if len(tds) > 2 else None,
            }
            continue
        celulas = tr.find_all(["td", "th"], recursive=False)
        if celulas and tr.find("td", recursive=False) is None:  # cabeçalho aninhado
            cab = [clean(c.get_text(" ")) for c in celulas]
            continue
        link = _link_selecionar(tr)
        if link is None:
            continue
        textos = [clean(c.get_text(" ")) for c in celulas]

        def col(
            *prefixos: str, padrao: int, textos: list[str] = textos, cab: list[str] = cab
        ) -> str | None:
            i = indice_coluna(cab, *prefixos, padrao=padrao)
            return (textos[i] or None) if i is not None and i < len(textos) else None

        data = col("data", padrao=1)
        acao = jsf.parse_jsfcljs(link.get("onclick", ""))
        itens.append(
            ItemReposicao(
                AvaliacaoReposicao(
                    indice=len(itens) + 1,
                    codigo=grupo.get("codigo"),
                    disciplina=grupo.get("disciplina"),
                    turma=grupo.get("turma"),
                    docentes=grupo.get("docentes"),
                    avaliacao=col("avalia", padrao=0),
                    data=data_iso(data),
                    data_original=data,
                    hora=col("hora", padrao=2),
                ),
                link,
                acao.params.get("idAvaliacao") if acao else None,
            )
        )
    return itens, msgs


def _rotulo_campo(campo: Tag) -> str:
    tr = campo.find_parent("tr")
    th = tr.find("th", recursive=False) if tr is not None else None
    rotulo = clean(th.get_text(" ")).rstrip(": ") if th is not None else ""
    return rotulo or campo.get("name") or campo.get("id") or campo.name


def campos_visiveis(form: Tag) -> list[Tag]:
    """Campos que o usuário preencheria (``input`` não oculto, ``select``, ``textarea``)."""
    return [
        c
        for c in form.find_all(["input", "select", "textarea"])
        if c.name != "input" or (c.get("type") or "text").lower() not in _TIPOS_OCULTOS
    ]


def parse_formulario(html: str) -> FormularioReposicao:
    """Formulário da solicitação (justificativa + anexo + "Confirmar"). Campos visíveis além
    desses vão para ``campos_desconhecidos`` (a escrita é recusada)."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        textareas = form.find_all("textarea")
        if not textareas or jsf.botao_por_valor(form, r"^Confirmar$") is None:
            continue
        just = next(
            (
                t
                for t in textareas
                if re.search(r"justificativa$", t.get("name") or "", re.IGNORECASE)
            ),
            textareas[0],
        )
        arquivos = form.find_all("input", attrs={"type": re.compile("^file$", re.IGNORECASE)})
        arquivo = next(
            (a for a in arquivos if re.search(r"anexo$", a.get("name") or "", re.IGNORECASE)),
            arquivos[0] if arquivos else None,
        )
        conhecidos = {id(just), id(arquivo)}
        desconhecidos = [_rotulo_campo(c) for c in campos_visiveis(form) if id(c) not in conhecidos]
        botao = jsf.botao_por_valor(form, r"^Confirmar$")
        dados: dict[str, str] = {}
        for tr in form.select("table.visualizacao tr"):
            th, td = tr.find("th"), tr.find("td")
            if th is not None and td is not None:
                rotulo = clean(th.get_text(" ")).rstrip(": ")
                if rotulo and (valor := clean(td.get_text(" "))):
                    dados.setdefault(rotulo, valor)
        m = _TAMANHO_RE.search(str(form))
        return FormularioReposicao(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            multipart="multipart" in (form.get("enctype") or "").lower(),
            campo_justificativa=just.get("name"),
            campo_arquivo=arquivo.get("name") if arquivo is not None else None,
            botao_confirmar=(botao["name"], botao.get("value", "Confirmar")) if botao else None,
            tamanho_maximo_mb=float(m.group(1).replace(",", ".")) if m else None,
            dados=dados,
            campos_desconhecidos=desconhecidos,
        )
    msgs = extract_messages(soup)
    raise SigaaError(
        "Formulário de reposição de avaliação não aberto"
        + (f": {' | '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
    )


# --------------------------------------------------------------------------- escolha


def _resumo(a: AvaliacaoReposicao) -> str:
    return f"{a.indice}) {a.codigo or ''} {a.disciplina or ''} - {a.avaliacao} ({a.data_original})"


def escolher(itens: list[ItemReposicao], turma: str, avaliacao: str) -> ItemReposicao:
    """Avaliação pela turma (código ou nome) e pela avaliação (descrição, data dd/mm/aaaa ou
    o índice de ``avaliacoes_para_reposicao``)."""
    alvo_turma = normalizar(turma)
    if not alvo_turma:
        raise SigaaError("Informe a turma (código ou nome da disciplina).")

    def da_turma(a: AvaliacaoReposicao) -> bool:
        cod, nome = normalizar(a.codigo), normalizar(a.disciplina)
        return alvo_turma in (cod, nome, f"{cod} - {nome}") or (
            len(alvo_turma) >= 4 and alvo_turma in nome
        )

    candidatos = [i for i in itens if da_turma(i.avaliacao)]
    if not candidatos:
        opcoes = "; ".join(_resumo(i.avaliacao) for i in itens)
        raise SigaaError(f"Turma '{turma}' sem avaliação para reposição. Disponíveis: {opcoes}")
    alvo = normalizar(avaliacao)
    if not alvo:
        raise SigaaError("Informe a avaliação (descrição, data ou índice).")
    data = data_iso(avaliacao) if re.search(r"\d{1,2}/\d{1,2}/\d{4}", avaliacao) else None
    for criterio in (
        lambda a: normalizar(a.avaliacao) == alvo,
        lambda a: data is not None and a.data == data,
        lambda a: alvo == (a.data or "") or alvo.isdigit() and int(alvo) == a.indice,
        lambda a: alvo in normalizar(a.avaliacao),
    ):
        achados = [i for i in candidatos if criterio(i.avaliacao)]
        if len(achados) == 1:
            return achados[0]
        if len(achados) > 1:
            opcoes = "; ".join(_resumo(i.avaliacao) for i in achados)
            raise SigaaError(f"Avaliação '{avaliacao}' é ambígua; use o índice. Opções: {opcoes}")
    opcoes = "; ".join(_resumo(i.avaliacao) for i in candidatos)
    raise SigaaError(f"Avaliação '{avaliacao}' não encontrada nesta turma. Opções: {opcoes}")


# --------------------------------------------------------------------------- navegação


async def abrir_lista(nav: Navegador) -> httpx.Response:
    """Ensino > Reposição de Avaliação > Solicitar Reposição de Avaliação (só consulta)."""
    portal = await nav.portal()
    link = jsf.link_na_secao(portal.text, SECAO, LINK_SOLICITAR, somente_jsf=True)
    if link is None:
        raise SigaaError(f"Link '{SECAO} > {LINK_SOLICITAR}' não encontrado no portal.")
    return await nav.clicar_link(portal, link)


def _sem_avaliacoes(msgs: list[str]) -> SigaaError:
    return SigaaError(
        "Nenhuma avaliação disponível para reposição (o SIGAA só lista avaliações no prazo)"
        + (f": {' | '.join(msgs)}" if msgs else ".")
    )


CAMPOS_EXIGIDOS = {
    "justificativa": "obrigatória: motivo pelo qual a avaliação foi perdida",
    "anexo": (
        "opcional: documento que comprove a ausência (um arquivo; tamanho máximo informado no "
        f"formulário, padrão {TAMANHO_MAXIMO_PADRAO_MB} MB)"
    ),
}
REGRAS = [
    "O SIGAA só lista avaliações perdidas ainda dentro do prazo para pedir reposição.",
    "Não é possível solicitar no período de férias.",
    "Só uma solicitação ativa por avaliação.",
    (
        "A solicitação não garante a reposição: o(s) docente(s) recebe(m) e-mail e a "
        "solicitação é DEFERIDA ou INDEFERIDA."
    ),
]


@ferramenta(SOMENTE_LEITURA)
async def avaliacoes_para_reposicao(atualizar: bool = False) -> Any:
    """Avaliações perdidas para as quais o estudante pode pedir reposição (consulta).

    Origem: SIGAA, Ensino > Reposição de Avaliação > Solicitar Reposição de Avaliação (abre
    só a lista; nada é solicitado). Devolve ``avaliacoes`` (indice, codigo e disciplina,
    turma, docentes, avaliacao, data ISO e original, hora), ``campos_exigidos``
    (justificativa obrigatória, anexo opcional), ``regras`` (prazo, férias, uma solicitação
    por avaliação) e as ``mensagens`` do SIGAA (ex.: "Não existe nenhuma Avaliação disponível
    para Reposição, ou está fora do prazo..."). Para solicitar, use
    solicitar_reposicao_avaliacao.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            lista = await abrir_lista(nav)
        itens, msgs = parse_avaliacoes(lista.text)
        return {
            "avaliacoes": [to_dict(i.avaliacao) for i in itens],
            "total": len(itens),
            "campos_exigidos": CAMPOS_EXIGIDOS,
            "regras": REGRAS,
            "mensagens": msgs,
        }

    return await cached("reposicao:avaliacoes", f, atualizar)


def _tamanho_legivel(n: float) -> str:
    for un in ("bytes", "KB", "MB"):
        if n < 1024 or un == "MB":
            return f"{int(n)} {un}" if un == "bytes" else f"{n:.1f} {un}"
        n /= 1024
    return str(n)


def problemas_solicitacao(
    form: FormularioReposicao, justificativa: str, upload: ArquivoUpload | None
) -> list[str]:
    probs: list[str] = []
    if not justificativa.strip():
        probs.append("A justificativa é obrigatória no SIGAA.")
    if form.campo_justificativa is None:
        probs.append("Campo de justificativa não encontrado no formulário (o SIGAA mudou?).")
    if form.botao_confirmar is None:
        probs.append("Botão 'Confirmar' não encontrado no formulário (o SIGAA mudou?).")
    if form.campos_desconhecidos:
        probs.append(
            "O formulário do SIGAA tem campos que o sigaa-mcp não conhece ("
            + ", ".join(form.campos_desconhecidos)
            + "); nada será enviado. Conclua pelo SIGAA no navegador, se quiser."
        )
    if upload is not None:
        limite = form.tamanho_maximo_mb or TAMANHO_MAXIMO_PADRAO_MB
        if form.campo_arquivo is None or not form.multipart:
            probs.append("O formulário do SIGAA não tem campo de anexo (o SIGAA mudou?).")
        if upload.tamanho == 0:
            probs.append("O arquivo do comprovante está vazio.")
        elif upload.tamanho > limite * MB:
            probs.append(
                f"O arquivo tem {_tamanho_legivel(upload.tamanho)}; o SIGAA aceita no máximo "
                f"{limite:g} MB."
            )
    return probs


def _linha_da_solicitacao(
    solicitacoes: list[sa.Solicitacao], item: AvaliacaoReposicao
) -> sa.Solicitacao | None:
    """Linha de "Exibir Solicitações" com a mesma avaliação (descrição e data)."""
    for s in solicitacoes:
        campos = {normalizar(k): v for k, v in s.campos.items()}
        desc = next((v for k, v in campos.items() if k.startswith("avaliacao")), "")
        data = next((v for k, v in campos.items() if k.startswith("data da avaliacao")), None)
        if normalizar(desc) == normalizar(item.avaliacao) and (
            data is None or data_iso(data) == item.data
        ):
            return s
    return None


async def _conferir(
    nav: Navegador, resposta: httpx.Response, item: AvaliacaoReposicao
) -> dict[str, Any]:
    """Depois do POST: a solicitação aparece em "Exibir Solicitações"? (falha aqui não desfaz
    o envio). Após gravar, o SIGAA redireciona para essa lista."""
    try:
        solicitacoes, _ = sa.parse_solicitacoes(resposta.text)
        if not solicitacoes:
            portal = await nav.portal()
            link = sa.link_na_secao(portal.text, SECAO, "Exibir Solicitações")
            if link is not None:
                lista = await nav.clicar_link(portal, link)
                solicitacoes, _ = sa.parse_solicitacoes(lista.text)
    except (SigaaError, httpx.HTTPError) as e:
        return {
            "verificado_na_lista": None,
            "aviso_verificacao": f"Não foi possível conferir na lista ({mensagem_erro(e)}).",
        }
    linha = _linha_da_solicitacao(solicitacoes, item)
    return {
        "verificado_na_lista": linha is not None,
        "solicitacao": linha.campos if linha is not None else None,
    }


@ferramenta(ESCRITA)
async def solicitar_reposicao_avaliacao(
    turma: str,
    avaliacao: str,
    justificativa: str,
    arquivo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita reposição de uma avaliação perdida (AÇÃO DE ESCRITA: solicitação oficial; o
    SIGAA envia e-mail ao(s) docente(s) da turma).

    Sem confirmar=true NADA é enviado: abre o formulário do SIGAA e devolve uma prévia
    (turma, avaliação, data/hora, docentes, justificativa, comprovante) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os MESMOS
    parâmetros, confirmar=true e o token_confirmacao depois que ele confirmar
    explicitamente. Nunca confirme por conta própria. A solicitação não garante a reposição
    (é DEFERIDA ou INDEFERIDA) e não pode ser desfeita por esta ferramenta. Se a resposta
    trouxer resultado_incerto, NÃO repita: confira com
    andamento_solicitacoes(tipos=["reposicao_avaliacao"], atualizar=true). Arquivos ocultos,
    chaves/credenciais e pastas de configuração são recusados.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina (veja avaliacoes_para_reposicao).
        avaliacao: descrição (ex.: "2ª Avaliação"), data (dd/mm/aaaa) ou índice da avaliação
            em avaliacoes_para_reposicao.
        justificativa: motivo pelo qual a avaliação foi perdida (obrigatória).
        arquivo: caminho de um arquivo local que comprove a ausência (opcional).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    upload = preparar_upload(arquivo) if arquivo else None
    justificativa = (justificativa or "").strip()
    async with get_client().navegar() as nav:
        lista = await abrir_lista(nav)
        itens, msgs = parse_avaliacoes(lista.text)
        if not itens:
            raise _sem_avaliacoes(msgs)
        item = escolher(itens, turma, avaliacao)
        pagina = await nav.clicar_link(lista, item.link)
        form = parse_formulario(pagina.text)
        problemas = problemas_solicitacao(form, justificativa, upload)
        a = item.avaliacao
        previa: dict[str, Any] = {
            "codigo": a.codigo,
            "disciplina": a.disciplina,
            "turma": a.turma,
            "docentes": a.docentes,
            "avaliacao": a.avaliacao,
            "data": a.data,
            "hora": a.hora,
            "dados_no_formulario": form.dados,
            "justificativa": justificativa,
            "arquivo": upload.nome if upload else None,
            "caminho": str(upload.caminho) if upload else None,
            "tamanho": _tamanho_legivel(upload.tamanho) if upload else None,
            "sha256": upload.sha256 if upload else None,
            "tamanho_maximo_anexo_mb": form.tamanho_maximo_mb or TAMANHO_MAXIMO_PADRAO_MB,
        }

        async def executar() -> dict[str, Any]:
            tag = jsf.find_form(soup_of(pagina.text), form.form_id)
            data = jsf.form_fields(tag)
            data[form.campo_justificativa] = justificativa
            data[form.botao_confirmar[0]] = form.botao_confirmar[1]
            sub = jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)
            # formulário multipart: sem comprovante, vai sem a parte do arquivo (o SIGAA a
            # trata como "nenhum arquivo", igual ao campo vazio do navegador)
            files = {} if form.multipart else None
            if upload is not None:
                files = {form.campo_arquivo: (upload.nome, upload.conteudo, upload.mime)}
            resp = await nav.enviar(sub, files=files)
            invalidar_cache("solicitacoes:")
            res = resultado_operacao(resp.text)
            if res["confirmado"] is False:
                return res
            verificacao = await _conferir(nav, resp, a)
            ok = res["confirmado"] or verificacao["verificado_na_lista"]
            return {**res, "confirmado": True if ok else None, **verificacao}

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turma": a.codigo or a.disciplina,
                "avaliacao": item.id_avaliacao or f"{a.avaliacao}|{a.data}",
                "justificativa": justificativa,
                "arquivo": str(upload.caminho) if upload else None,
                "sha256": upload.sha256 if upload else None,
            },
            executar=executar,
            aviso=(
                "NADA foi enviado. Esta é uma solicitação OFICIAL de reposição de avaliação: ao "
                "confirmar, o SIGAA registra a solicitação e envia e-mail ao(s) docente(s) da "
                "turma; ela não garante a reposição (será DEFERIDA ou INDEFERIDA) e não pode "
                "ser desfeita por esta ferramenta. Mostre esta prévia ao usuário e peça "
                "confirmação explícita."
            ),
            consulta='andamento_solicitacoes(tipos=["reposicao_avaliacao"], atualizar=true)',
            cache_prefixo="reposicao:",
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação de reposição",
        )
