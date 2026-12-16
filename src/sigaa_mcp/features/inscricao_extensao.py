"""Inscrição on-line em ações de extensão (cursos e eventos) do SIGAA.

Origem (mapeamento em ``docs/features/inscricao_extensao.md``):

* consulta: a lista **pública** "Cursos e Eventos de Extensão com Períodos de Inscrição
  Abertos" (``/sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf``,
  um GET, sem formulário);
* escrita: portal do discente > Extensão > "Inscrição On-line em Ações de Extensão"
  (``inscricaoParticipanteAtividadeMBean.iniciaInscricaoCursosEEventosAbertos``: só lista os
  períodos abertos) > ícone "Inscrever-se" (``preIncreverParticipante``: só abre o formulário)
  > botão "Confirmar Inscrição" (``inscreverParticipante``: ÚNICO passo que grava).

Na UNIR (16/12/2026) o item de menu leva à "Área de Inscritos" de Cursos e Eventos, que
exige **login gov.br** (``loginCursosEventosExtensao.jsf``): este servidor não faz esse login
(credencial de terceiro), então a prévia mostra a ação e o motivo, sem token. Se o SIGAA abrir
a lista interna (participante já autenticado ou outra configuração), o fluxo completo é
seguido: instituição, arquivo, questionário; taxa de inscrição (termo de pagamento) ou
qualquer campo desconhecido fazem a ferramenta parar sem enviar.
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
    mensagem_erro,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import _formulario_inscricao as fi
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    anonimizar,
    clean,
    data_iso,
    extract_messages,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

CACHE = "extensao:inscricao:"
URL_PUBLICA = "/sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf"
SECAO = ("Extensão",)
MENU = "Inscrição On-line em Ações de Extensão"
INSTITUICAO_PADRAO = "UNIR - Universidade Federal de Rondônia"

AVISO_COMPROMISSO = (
    "A inscrição numa ação de extensão é um compromisso registrado no SIGAA (vaga ocupada, "
    "frequência, eventual certificado) e NÃO pode ser desfeita por este servidor MCP: um "
    "cancelamento tem de ser pedido no próprio SIGAA ou à coordenação da ação."
)
MOTIVO_GOV_BR = (
    "O SIGAA desta instituição leva a inscrição on-line em ações de extensão para a 'Área de "
    "Inscritos' de Cursos e Eventos, que exige login gov.br. Este servidor não faz login gov.br "
    "(credencial de terceiro): faça a inscrição diretamente no SIGAA (Extensão > Inscrição "
    "On-line em Ações de Extensão)."
)

_CAPTION_RE = re.compile(r"inscri[çc][õo]es\s+abertas", re.IGNORECASE)
_BOTAO_RE = re.compile(r"^\s*confirmar\s+inscri", re.IGNORECASE)


# --------------------------------------------------------------------------- modelos


@dataclass
class AcaoComInscricao:
    """Curso/evento com período de inscrição aberto (lista pública ou interna)."""

    numero: int
    titulo: str
    id: str | None = None  # id da ação no SIGAA (parâmetro do "Ver Detalhes")
    coordenacao: str | None = None
    tipo: str | None = None  # CURSO, EVENTO...
    inscricoes_ate: str | None = None  # ISO
    vagas_total: int | None = None
    vagas_aprovadas: int | None = None
    vagas_pendentes: int | None = None
    vagas_restantes: int | None = None
    inscrito: bool | None = None  # só a lista interna marca (título em verde)
    mini_atividades: list[dict[str, str]] = field(default_factory=list)


@dataclass
class LinhaAcao:
    acao: AcaoComInscricao
    link_inscricao: Tag | None = None  # commandLink "Inscrever-se" (lista interna)


@dataclass
class FormularioInscricao:
    """Tela "Formulário de Inscrição" (``formRealizaInscricaoCursoEventoExtensao``)."""

    form: Tag
    botao: Tag
    titulo: str | None
    dados: dict[str, str]
    instrucoes: str | None
    exige_confirmacao_coordenador: bool
    campo_instituicao: Tag | None
    campo_descricao: Tag | None
    campo_arquivo: Tag | None
    arquivo_obrigatorio: bool
    cobra_taxa: bool
    termos: list[str]
    perguntas: list[fi.Pergunta]
    desconhecidos: list[str]


# --------------------------------------------------------------------------- parsers


def _inteiro(texto: str | None) -> int | None:
    m = re.search(r"-?\d+", texto or "")
    return int(m.group(0)) if m else None


def _tabela(soup: BeautifulSoup) -> Tag | None:
    for cap in soup.find_all("caption"):
        if _CAPTION_RE.search(cap.get_text(" ")):
            return cap.find_parent("table")
    return None


def _cabecalho(tabela: Tag) -> list[str]:
    """Rótulos das colunas: 1ª linha do ``thead`` com os ``colspan`` ("Vagas") expandidos
    pelos rótulos da 2ª linha ("Vagas Total", "Vagas Aprovadas"...)."""
    raiz = tabela.find("thead") or tabela
    linhas = [tr for tr in raiz.find_all("tr") if tr.find("th")][:2]
    if not linhas:
        return []
    sub = [clean(th.get_text(" ")) for th in linhas[1].find_all("th")] if len(linhas) > 1 else []
    sub = [s for s in sub if s]
    out: list[str] = []
    for th in linhas[0].find_all("th"):
        rot = clean(th.get_text(" "))
        span = int(th.get("colspan") or 1) if str(th.get("colspan") or "1").isdigit() else 1
        if span > 1:
            for _ in range(span):
                parte = sub.pop(0) if sub else ""
                out.append(f"{rot} {parte}".strip() if parte else "")
        else:
            out.append(rot)
    return out


_COLUNAS = [
    ("titulo", r"^titulo"),
    ("tipo", r"^tipo"),
    ("inscricoes_ate", r"inscri"),
    ("vagas_total", r"vagas total"),
    ("vagas_aprovadas", r"vagas aprovad"),
    ("vagas_pendentes", r"vagas pendent"),
    ("vagas_restantes", r"vagas restant"),
]


def _param(link: Tag | None, nome: str) -> str | None:
    if link is None:
        return None
    acao = jsf.parse_jsfcljs(link.get("onclick") or "")
    return acao.params.get(nome) if acao else None


def _mini_atividades(tr: Tag) -> list[dict[str, str]]:
    out = []
    for sub in tr.find_all("table"):
        cab = [clean(th.get_text(" ")) for th in sub.find_all("th")]
        for linha in sub.find_all("tr"):
            tds = linha.find_all("td", recursive=False)
            if not tds or linha.find("th"):
                continue
            campos = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}
            campos = {k: v for k, v in campos.items() if v}
            if campos:
                out.append(campos)
    return out


def parse_acoes_abertas(html: str) -> tuple[list[LinhaAcao], list[str]]:
    """Lista "Inscrições Abertas (n)" (pública ou interna). Sem a tabela: só as mensagens
    (ex.: "Nenhum Curso ou Evento de Extensão com período de inscrição aberto")."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela(soup)
    if tabela is None:
        for c in soup.find_all("center"):
            t = clean(c.get_text(" "))
            if re.search(r"nenhum curso ou evento", t, re.IGNORECASE) and t not in msgs:
                msgs.append(t)
        if not msgs and soup.find("form", id=re.compile("formListaCursosEventosExtensao")) is None:
            raise SigaaError(
                "Lista de cursos e eventos de extensão não reconhecida (o layout do SIGAA mudou?)."
            )
        return [], msgs
    cab = [normalizar(c) for c in _cabecalho(tabela)]
    linhas: list[LinhaAcao] = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is not tabela:
            continue
        if re.match(r"atividade", tr.get("id") or ""):  # linha oculta das mini atividades
            if linhas:
                linhas[-1].acao.mini_atividades = _mini_atividades(tr)
            continue
        if tr.find("th") is not None:
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 4:
            continue
        valores: dict[str, str] = {}
        for rot, td in zip(cab, tds, strict=False):
            for campo, rx in _COLUNAS:
                if campo not in valores and re.search(rx, rot):
                    valores[campo] = clean(td.get_text(" "))
                    break
        celula_titulo = tds[0]
        span = celula_titulo.find("span")
        titulo = clean(span.get_text(" ")) if span is not None else valores.get("titulo", "")
        if not titulo:
            continue
        i = celula_titulo.find("i")
        coord = clean(i.get_text(" ")) if i is not None else None
        if coord:
            coord = re.sub(r"^coordena[çc][ãa]o\s*:\s*", "", coord, flags=re.IGNORECASE) or None
        detalhe = jsf.find_link_por_titulo(tr, r"detalhes", somente_jsf=True)
        inscrever = next(
            (
                a
                for a in tr.find_all("a")
                if re.search(r"inscrever", jsf.titulo_link(a), re.IGNORECASE)
                and "jsfcljs" in (a.get("onclick") or "")
            ),
            None,
        )
        estilo = (span.get("style") or "") if span is not None else ""
        acao = AcaoComInscricao(
            numero=len(linhas) + 1,
            titulo=titulo,
            id=_param(detalhe, "idAtividadeExtensaoSelecionada"),
            coordenacao=coord,
            tipo=valores.get("tipo") or None,
            inscricoes_ate=data_iso(valores.get("inscricoes_ate")),
            vagas_total=_inteiro(valores.get("vagas_total")),
            vagas_aprovadas=_inteiro(valores.get("vagas_aprovadas")),
            vagas_pendentes=_inteiro(valores.get("vagas_pendentes")),
            vagas_restantes=_inteiro(valores.get("vagas_restantes")),
            inscrito=True if re.search(r"color\s*:\s*green", estilo) else None,
        )
        if acao.inscrito is None and inscrever is not None:
            acao.inscrito = False  # a lista interna marca as inscritas em verde
        linhas.append(LinhaAcao(acao=acao, link_inscricao=inscrever))
    return linhas, msgs


def eh_login_externo(resp: httpx.Response) -> bool:
    """O SIGAA mandou para a tela de login da Área de Inscritos (gov.br)?"""
    soup = soup_of(resp.text)
    if soup.find("form", id="form-login") is not None:
        return True
    texto = normalizar(soup.get_text(" "))
    return "logincursoseventosextensao" in str(resp.url).casefold() or (
        "entrar com gov.br" in texto and soup.find("table", class_="listagem") is None
    )


def parse_formulario(html: str) -> FormularioInscricao | None:
    """Formulário de inscrição (``None`` se a página não for ele)."""
    soup = soup_of(html)
    form = soup.find("form", id=re.compile(r"formRealizaInscricao")) or next(
        (f for f in soup.find_all("form") if jsf.botao_por_valor(f, _BOTAO_RE) is not None), None
    )
    if form is None:
        return None
    botao = jsf.botao_por_valor(form, _BOTAO_RE)
    if botao is None:
        return None

    def campo(sufixo: str) -> Tag | None:
        return form.find(["input", "select"], attrs={"name": re.compile(rf":{sufixo}$")})

    titulo = None
    desc = soup.find("div", class_="descricaoOperacao")
    if desc is not None and (bi := desc.find("i")) is not None:
        titulo = clean(bi.get_text(" ")) or None
    instr = None
    for d in form.find_all("div", class_="descricaoOperacao"):
        t = clean(d.get_text(" "))
        if t and not re.search(r"^importante", t, re.IGNORECASE):
            instr = t
            break
    arquivo = form.find("input", attrs={"type": "file", "name": re.compile(r"uFile$")})
    obrigatorio = False
    if arquivo is not None and (tr := arquivo.find_parent("tr")) is not None:
        th = tr.find("th")
        obrigatorio = th is not None and bool(
            {"required", "obrigatorio"} & set(th.get("class") or [])
        )
    taxa_campos = [
        el
        for el in form.find_all(["input", "select"])
        if re.search(r"comboModalidades$", el.get("name") or "")
        or ((el.get("type") or "").lower() == "checkbox" and not _questionario(el))
    ]
    termos = [
        clean(d.get_text(" "))
        for d in form.find_all("div", class_="descricaoOperacao")
        if re.search(r"importante|concordo|pago", d.get_text(" "), re.IGNORECASE)
    ]
    perguntas = fi.parse_questionario(form)
    conhecidos = fi.nomes_questionario(perguntas)
    for el in (campo("instituicao"), campo("descricao"), arquivo):
        if el is not None:
            conhecidos.add(el["name"])
    conhecidos |= {el["name"] for el in taxa_campos if el.get("name")}
    texto_form = normalizar(form.get_text(" "))
    return FormularioInscricao(
        form=form,
        botao=botao,
        titulo=titulo,
        dados=fi.pares_formulario(form),
        instrucoes=instr,
        exige_confirmacao_coordenador="exige a confirmacao do coordenador" in texto_form,
        campo_instituicao=campo("instituicao"),
        campo_descricao=campo("descricao"),
        campo_arquivo=arquivo,
        arquivo_obrigatorio=obrigatorio,
        cobra_taxa=bool(taxa_campos) or "taxa de matricula" in texto_form,
        termos=termos,
        perguntas=perguntas,
        desconhecidos=fi.desconhecidos(form, conhecidos, soup),
    )


def _questionario(el: Tag) -> bool:
    return el.find_parent("table", id=re.compile(r"dataTableQuestionario$")) is not None


# --------------------------------------------------------------------------- navegação


async def abrir_inscricao(nav: Navegador) -> httpx.Response:
    """Portal > Extensão > "Inscrição On-line em Ações de Extensão" (só lista; não inscreve)."""
    portal = await nav.portal()
    a = jsf.link_na_secao(portal.text, SECAO, MENU)
    if a is None:
        raise SigaaError(f"Item '{MENU}' não encontrado no menu Extensão do portal.")
    if "jsfcljs" in (a.get("onclick") or ""):
        return await nav.clicar_link(portal, a)
    return await nav.get(urljoin(str(portal.url), a["href"]))


async def _clicar_inscrever(nav: Navegador, lista: httpx.Response, link: Tag) -> httpx.Response:
    """Ícone "Inscrever-se" (``preIncreverParticipante``): só abre o formulário de inscrição."""
    return await nav.clicar_link(lista, link)


async def _enviar_inscricao(
    nav: Navegador, sub: jsf.FormSubmission, files: dict[str, Any]
) -> httpx.Response:
    """POST "Confirmar Inscrição" (ESCRITA). Só com ``confirmar=True`` e token válido."""
    return await nav.enviar(sub, files=files)


async def lista_publica(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        resp = await nav.get(URL_PUBLICA)
    linhas, msgs = parse_acoes_abertas(resp.text)
    return {"acoes": to_dict([li.acao for li in linhas]), "mensagens": msgs}


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def acoes_com_inscricao_aberta(termo: str | None = None, atualizar: bool = False) -> Any:
    """Cursos e eventos de extensão com período de inscrição aberto no SIGAA (lista pública
    "Cursos e Eventos de Extensão com Períodos de Inscrição Abertos"). Só consulta.

    Para cada ação: numero (posição), id, titulo, coordenacao, tipo (CURSO, EVENTO...),
    inscricoes_ate (ISO), vagas_total/aprovadas/pendentes/restantes e mini_atividades. Os
    campos exigidos na inscrição (instituição, arquivo, questionário, taxa) só aparecem no
    formulário: use inscrever_acao_extensao sem confirmar para vê-los.

    Args:
        termo: trecho do título, tipo ou coordenação para filtrar.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    dados = await cached(CACHE + "publica", lambda: lista_publica(get_client()), atualizar)
    acoes = dados["acoes"]
    if termo and clean(termo):
        alvo = normalizar(termo)
        acoes = [
            a
            for a in acoes
            if alvo
            in normalizar(" ".join(str(a.get(k) or "") for k in ("titulo", "tipo", "coordenacao")))
        ]
    return {
        "total": len(acoes),
        "acoes": acoes,
        "mensagens": dados["mensagens"],
        "observacao": (
            "A inscrição é feita pelo portal do discente (Extensão > Inscrição On-line em Ações "
            "de Extensão); use inscrever_acao_extensao para ver a prévia e os campos exigidos."
        ),
    }


def _base_previa(a: AcaoComInscricao) -> dict[str, Any]:
    return {
        "acao": a.titulo,
        "id": a.id,
        "tipo": a.tipo,
        "coordenacao": a.coordenacao,
        "inscricoes_ate": a.inscricoes_ate,
        "vagas_restantes": a.vagas_restantes,
        "ja_inscrito": a.inscrito,
    }


async def _nada() -> dict[str, Any]:  # pragma: no cover - nunca chamado com problemas
    raise SigaaError("NADA foi enviado: há problemas que impedem a inscrição.")


async def _verificar(acao: AcaoComInscricao) -> dict[str, Any]:
    """Reabre a lista interna e diz se a ação aparece como inscrita (título em verde)."""
    try:
        async with get_client().navegar() as nav:
            resp = await abrir_inscricao(nav)
        linhas, _ = parse_acoes_abertas(resp.text)
    except (SigaaError, httpx.HTTPError) as e:
        return {"inscrito": None, "detalhe": f"Não foi possível conferir: {mensagem_erro(e)}"}
    for li in linhas:
        b = li.acao
        if (acao.id and b.id == acao.id) or normalizar(b.titulo) == normalizar(acao.titulo):
            return {"inscrito": b.inscrito}
    return {"inscrito": None, "detalhe": "A ação não apareceu na lista de inscrições abertas."}


@ferramenta(ESCRITA)
async def inscrever_acao_extensao(
    acao: str,
    respostas: dict[str, Any] | None = None,
    arquivo: str | None = None,
    descricao_arquivo: str | None = None,
    instituicao: str | None = None,
    documentos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Inscreve o estudante num curso/evento de extensão com inscrição aberta (Extensão >
    Inscrição On-line em Ações de Extensão). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia com exatamente o que será enviado
    (ação, instituição, anexo com nome/tamanho/SHA-256 resumido, respostas do questionário,
    instruções e o aviso de que a inscrição é um compromisso que este servidor não desfaz),
    os problemas encontrados e um token_confirmacao. Mostre a prévia ao usuário e só chame de
    novo com confirmar=true e o token_confirmacao da prévia após confirmação explícita dele.
    Taxa de inscrição (termo de pagamento), campos desconhecidos ou exigência de login gov.br
    impedem a inscrição por aqui (a prévia explica). Se a resposta trouxer resultado_incerto,
    NÃO repita: confira com acoes_com_inscricao_aberta(atualizar=true) e no SIGAA.

    Args:
        acao: id, número na lista (acoes_com_inscricao_aberta) ou trecho único do título.
        respostas: respostas do questionário da inscrição, se houver: {número ou trecho da
            pergunta: resposta}; escolha pelo texto da alternativa (lista para múltipla
            escolha), "verdadeiro"/"falso" ou texto livre.
        arquivo: caminho de um arquivo local a anexar (campo "Arquivo" do formulário).
        descricao_arquivo: descrição do arquivo (padrão: o nome do arquivo).
        instituicao: campo "Instituição" do vínculo (padrão: o já preenchido pelo SIGAA ou
            "UNIR - Universidade Federal de Rondônia").
        documentos: arquivos para perguntas do tipo arquivo: {número ou trecho: caminho}.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    upload = preparar_upload(arquivo) if arquivo and clean(arquivo) else None
    docs: dict[str, ArquivoUpload] = {
        str(k): preparar_upload(v) for k, v in (documentos or {}).items()
    }
    aviso = (
        "NADA foi feito. Mostre esta prévia ao usuário (inclusive o compromisso) e peça "
        "confirmação explícita; só então chame inscrever_acao_extensao de novo com "
        "confirmar=true."
    )
    consulta = "acoes_com_inscricao_aberta(atualizar=true)"
    async with get_client().navegar() as nav:
        pagina = await abrir_inscricao(nav)
        if eh_login_externo(pagina):
            publica = await nav.get(URL_PUBLICA)
            linhas, _ = parse_acoes_abertas(publica.text)
            linha = fi.escolher(
                linhas, acao, rotulo=lambda li: li.acao.titulo, ident=lambda li: li.acao.id,
                nome="ação",
            )  # fmt: skip
            previa = _base_previa(linha.acao) | {
                "arquivo": fi.resumo_arquivo(upload) if upload else None,
                "respostas_informadas": respostas or None,
                "compromisso": AVISO_COMPROMISSO,
            }
            return await acao_escrita(
                previa=previa,
                problemas=[MOTIVO_GOV_BR],
                confirmar=confirmar,
                token=token_confirmacao,
                parametros={"acao": linha.acao.id or linha.acao.titulo},
                executar=_nada,
                aviso=aviso,
                consulta=consulta,
                chave="inscrito",
            )
        linhas, msgs = parse_acoes_abertas(pagina.text)
        if not linhas and msgs:
            raise SigaaError("; ".join(msgs))
        linha = fi.escolher(
            linhas, acao, rotulo=lambda li: li.acao.titulo, ident=lambda li: li.acao.id,
            nome="ação",
        )  # fmt: skip
        a = linha.acao
        problemas: list[str] = []
        if a.inscrito:
            problemas.append(f"Você já está inscrito em '{a.titulo}'.")
        if a.vagas_restantes is not None and a.vagas_restantes <= 0:
            problemas.append(f"'{a.titulo}' está com as vagas esgotadas.")
        if linha.link_inscricao is None:
            problemas.append(f"O SIGAA não mostra a opção 'Inscrever-se' para '{a.titulo}'.")
        previa = _base_previa(a) | {"compromisso": AVISO_COMPROMISSO}
        form: FormularioInscricao | None = None
        resolvidas = fi.RespostasResolvidas()
        inst = None
        descricao = None
        tela: httpx.Response | None = None
        if not problemas:
            tela = await _clicar_inscrever(nav, pagina, linha.link_inscricao)
            form = parse_formulario(tela.text)
            if form is None:
                problemas.extend(
                    extract_messages(tela.text)
                    or ["O SIGAA não abriu o formulário de inscrição (layout mudou?)."]
                )
        if form is not None:
            resolvidas = fi.resolver_respostas(form.perguntas, respostas, docs)
            problemas.extend(resolvidas.problemas)
            if form.campo_instituicao is not None:
                inst = (
                    clean(instituicao)
                    or clean(form.campo_instituicao.get("value"))
                    or INSTITUICAO_PADRAO
                )
            if upload is not None and form.campo_arquivo is None:
                problemas.append("O formulário desta ação não tem campo de arquivo.")
            if upload is None and form.arquivo_obrigatorio:
                problemas.append("Esta inscrição exige um arquivo (parâmetro 'arquivo').")
            if upload is not None:
                descricao = clean(descricao_arquivo) or upload.nome
            if form.cobra_taxa:
                problemas.append(
                    "Esta inscrição cobra taxa e pede a concordância com os termos de pagamento "
                    "e a modalidade de participação: este servidor não aceita termos pelo "
                    "usuário. Faça a inscrição diretamente no SIGAA."
                )
            if form.desconhecidos:
                problemas.append(
                    "O formulário pede campos que este servidor não preenche: "
                    + "; ".join(form.desconhecidos)
                    + ". Faça a inscrição diretamente no SIGAA."
                )
            previa |= {
                "dados_da_acao": form.dados,
                "instrucoes": form.instrucoes,
                "exige_confirmacao_do_coordenador": form.exige_confirmacao_coordenador,
                "instituicao": inst,
                "arquivo": fi.resumo_arquivo(upload) if upload else None,
                "descricao_arquivo": descricao,
                "questionario": resolvidas.previa or None,
                "termos": form.termos or None,
            }
        else:
            previa |= {"arquivo": fi.resumo_arquivo(upload) if upload else None}

        async def executar() -> dict[str, Any]:
            assert form is not None and tela is not None  # sem formulário há "problemas"
            data: dict[str, Any] = jsf.form_fields(form.form)
            data.update(resolvidas.dados)
            if form.campo_instituicao is not None:
                data[form.campo_instituicao["name"]] = inst or ""
            if form.campo_descricao is not None:
                data[form.campo_descricao["name"]] = descricao or ""
            data[form.botao["name"]] = form.botao.get("value", "Confirmar Inscrição")
            files: dict[str, Any] = dict(resolvidas.arquivos)
            if form.campo_arquivo is not None:
                files[form.campo_arquivo["name"]] = (
                    (upload.nome, upload.conteudo, upload.mime)
                    if upload
                    else ("", b"", "application/octet-stream")
                )
            for inp in form.form.find_all("input", attrs={"type": "file"}):
                if inp.get("name") and inp["name"] not in files:
                    files[inp["name"]] = ("", b"", "application/octet-stream")
            url = urljoin(str(tela.url), form.form.get("action") or str(tela.url))
            resp = await _enviar_inscricao(nav, jsf.FormSubmission(url, data), files)
            out = resultado_operacao(resp.text)
            out["mensagens"] = [anonimizar(m) for m in out["mensagens"]]
            return out

        resultado = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "acao": a.id or a.titulo,
                "titulo": a.titulo,
                "instituicao": inst,
                "descricao_arquivo": descricao,
                "arquivo": str(upload.caminho) if upload else None,
                "sha256": upload.sha256 if upload else None,
                "respostas": resolvidas.parametros,
            },
            executar=executar,
            aviso=aviso,
            consulta=consulta,
            cache_prefixo="extensao:",
            chave="inscrito",
            recusa="O SIGAA recusou a inscrição",
            sem_confirmacao=(
                f"O SIGAA não exibiu mensagem de sucesso; confira com {consulta} e no SIGAA "
                "antes de tentar de novo."
            ),
        )
    if resultado.get("inscrito") is True:
        resultado["verificacao"] = await _verificar(a)
    return resultado
