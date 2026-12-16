"""Validação de documentos para registro de diploma: consulta e solicitação (AÇÃO DE ESCRITA).

Origem: menu *Ensino > Solicitar Validação de Documentos para Registro de Diploma* do portal
do discente. Sem solicitação anterior, o SIGAA abre direto o formulário multipart
``/sigaa/diplomas/documentos_diploma/form_solicitacao_discente.jsf`` ("Documentos para
Registro de Diploma": um campo de arquivo por documento exigido); com solicitações
anteriores, abre a lista "Solicitações Encontradas" (Data, Situação) com o link "Cadastrar
Nova Solicitação". Mapeamento em ``docs/features/validacao_diploma.md``.

No formulário, cada arquivo escolhido é enviado na hora (``onchange="submit()"``) e só fica
guardado na sessão; a solicitação só é gravada pelo botão "Submeter". Abrir a página e
"Cadastrar Nova Solicitação" não gravam nada (no código do SIGAA, ``iniciarSolicitacao`` e
``preCadastrar`` só consultam). Esta ferramenta reproduz o navegador: um POST por arquivo e
o "Submeter" no fim, só com ``confirmar=True`` e o ``token_confirmacao`` da prévia.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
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
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    data_iso,
    eh_portal,
    extract_messages,
    ler_tabela,
    mensagens_por_tipo,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

LINK_MENU = "Solicitar Validação de Documentos para Registro de Diploma"
LINK_NOVA = "Cadastrar Nova Solicitação"
_TIPOS_OCULTOS = {"hidden", "submit", "button", "image", "reset"}
_SITUACAO_PENDENTE = "solicitada"


# --------------------------------------------------------------------------- modelos


@dataclass
class DocumentoFormulario:
    """Linha do formulário: um documento exigido."""

    tipo: str  # rótulo do SIGAA (ex.: "Documento de Identificação (identidade, ...)")
    obrigatorio: bool
    campo_arquivo: str | None  # name do input file (None se já há arquivo escolhido)
    arquivo_escolhido: str | None  # nome do arquivo já enviado nesta sessão


@dataclass
class FormularioValidacao:
    form_id: str
    action: str
    documentos: list[DocumentoFormulario]
    botao_submeter: tuple[str, str] | None
    campos_desconhecidos: list[str] = field(default_factory=list)


@dataclass
class SolicitacaoValidacao:
    data: str | None  # ISO (aaaa-mm-dd)
    data_original: str | None  # como no SIGAA ("dd/mm/aaaa às HH:MM")
    situacao: str | None  # Solicitada, Validada, Negada, Cancelada


@dataclass
class PaginaValidacao:
    documentos_obrigatorios: list[str] = field(default_factory=list)
    exige_pdf: bool = False
    solicitacoes: list[SolicitacaoValidacao] = field(default_factory=list)
    formulario: FormularioValidacao | None = None
    pode_cadastrar_nova: bool = False  # há o link "Cadastrar Nova Solicitação"
    mensagens: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers (puros)


def _rotulo(campo: Tag) -> str:
    tr = campo.find_parent("tr")
    th = tr.find("th", recursive=False) if tr is not None else None
    rotulo = clean(th.get_text(" ")).rstrip(": ") if th is not None else ""
    return rotulo or campo.get("name") or campo.get("id") or campo.name


def parse_formulario(soup: BeautifulSoup) -> FormularioValidacao | None:
    """Formulário multipart com o botão "Submeter" e uma linha (``th`` + arquivo) por
    documento. Outros campos visíveis vão para ``campos_desconhecidos``."""
    for form in soup.find_all("form"):
        botao = jsf.botao_por_valor(form, r"^Submeter$")
        if botao is None or "multipart" not in (form.get("enctype") or "").lower():
            continue
        documentos: list[DocumentoFormulario] = []
        arquivos: set[int] = set()
        for th in form.find_all("th"):
            tr = th.find_parent("tr")
            arq = tr.find("input", attrs={"type": re.compile("^file$", re.IGNORECASE)})
            link = tr.find("a")
            if arq is None and link is None:
                continue
            if arq is not None:
                arquivos.add(id(arq))
            documentos.append(
                DocumentoFormulario(
                    tipo=clean(th.get_text(" ")).rstrip(": "),
                    obrigatorio="obrigatorio" in (th.get("class") or []),
                    campo_arquivo=arq.get("name") if arq is not None else None,
                    arquivo_escolhido=clean(link.get_text(" ")) or None
                    if arq is None and link is not None
                    else None,
                )
            )
        desconhecidos = [
            _rotulo(c)
            for c in form.find_all(["input", "select", "textarea"])
            if (c.name != "input" or (c.get("type") or "text").lower() not in _TIPOS_OCULTOS)
            and id(c) not in arquivos
        ]
        return FormularioValidacao(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            documentos=documentos,
            botao_submeter=(botao["name"], botao.get("value", "Submeter")),
            campos_desconhecidos=desconhecidos,
        )
    return None


def _solicitacoes(soup: BeautifulSoup) -> list[SolicitacaoValidacao]:
    out = []
    for tabela in soup.select("table.listagem"):
        cap = tabela.find("caption")
        if cap is None or "solicita" not in normalizar(cap.get_text(" ")):
            continue
        linhas, _ = ler_tabela(tabela)
        for linha in linhas:
            campos = {normalizar(k): v for k, v in linha.campos.items()}
            data = next((v for k, v in campos.items() if k.startswith("data")), None)
            situacao = next((v for k, v in campos.items() if k.startswith("situa")), None)
            out.append(SolicitacaoValidacao(data_iso(data), data, situacao))
    return out


def parse_pagina(html: str) -> PaginaValidacao:
    """Formulário ou lista de solicitações (+ documentos exigidos do texto explicativo).

    A tabela com Matrícula/Nome/CPF/Curso do estudante é ignorada."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    desc = soup.find("div", class_="descricaoOperacao")
    obrigatorios = (
        [t for li in desc.find_all("li") if (t := clean(li.get_text(" ")))] if desc else []
    )
    texto = normalizar(desc.get_text(" ")) if desc else ""
    pagina = PaginaValidacao(
        documentos_obrigatorios=obrigatorios,
        exige_pdf="formato pdf" in texto,
        solicitacoes=_solicitacoes(soup),
        formulario=parse_formulario(soup),
        pode_cadastrar_nova=jsf.find_link(soup, LINK_NOVA) is not None,
        mensagens=msgs,
    )
    if pagina.formulario is None and desc is None and not pagina.solicitacoes:
        if msgs or eh_portal(soup, [LINK_MENU]):
            return pagina
        raise SigaaError("Página de validação de documentos não reconhecida (o SIGAA mudou?).")
    return pagina


def pendente(pagina: PaginaValidacao) -> bool:
    """Há solicitação aguardando validação ("Solicitada")? O SIGAA não aceita outra."""
    return any(normalizar(s.situacao) == _SITUACAO_PENDENTE for s in pagina.solicitacoes)


# --------------------------------------------------------------------------- escolha


def associar_documentos(
    docs: list[DocumentoFormulario], chaves: list[str]
) -> tuple[dict[str, DocumentoFormulario], list[str]]:
    """{chave do usuário: documento do formulário} e problemas (tipos desconhecidos,
    ambíguos ou repetidos). Casa por índice (1, 2...), igual, começo ou trecho (sem
    acento/maiúsculas)."""
    out: dict[str, DocumentoFormulario] = {}
    probs: list[str] = []
    tipos = "; ".join(f"{i}) {d.tipo}" for i, d in enumerate(docs, 1)) or "(nenhum)"
    for chave in chaves:
        alvo = normalizar(chave)
        achados: list[DocumentoFormulario] = []
        if alvo.isdigit() and 1 <= int(alvo) <= len(docs):
            achados = [docs[int(alvo) - 1]]
        for criterio in (
            lambda t, alvo=alvo: t == alvo,
            lambda t, alvo=alvo: t.startswith(alvo),
            lambda t, alvo=alvo: alvo in t,
        ):
            if achados or not alvo:
                break
            achados = [d for d in docs if criterio(normalizar(d.tipo))]
        if len(achados) != 1:
            motivo = "ambíguo" if achados else "desconhecido"
            probs.append(f"Tipo de documento '{chave}' {motivo}. Tipos do formulário: {tipos}.")
            continue
        if any(d is achados[0] for d in out.values()):
            probs.append(f"O documento '{achados[0].tipo}' foi informado mais de uma vez.")
            continue
        out[chave] = achados[0]
    return out, probs


def _tamanho_legivel(n: float) -> str:
    for un in ("bytes", "KB", "MB"):
        if n < 1024 or un == "MB":
            return f"{int(n)} {un}" if un == "bytes" else f"{n:.1f} {un}"
        n /= 1024
    return str(n)


def problemas_documentos(
    form: FormularioValidacao,
    escolhidos: dict[str, DocumentoFormulario],
    uploads: dict[str, ArquivoUpload],
    exige_pdf: bool,
) -> list[str]:
    probs: list[str] = []
    informados = {id(d) for d in escolhidos.values()}
    faltando = [
        d.tipo
        for d in form.documentos
        if d.obrigatorio and id(d) not in informados and d.arquivo_escolhido is None
    ]
    if faltando:
        probs.append("Faltam documentos obrigatórios: " + "; ".join(faltando) + ".")
    if not form.documentos:
        probs.append("O formulário do SIGAA não tem documentos para enviar (o SIGAA mudou?).")
    if form.campos_desconhecidos:
        probs.append(
            "O formulário do SIGAA tem campos que o sigaa-mcp não conhece ("
            + ", ".join(form.campos_desconhecidos)
            + "); nada será enviado. Conclua pelo SIGAA no navegador, se quiser."
        )
    for chave, doc in escolhidos.items():
        up = uploads[chave]
        if doc.campo_arquivo is None:
            probs.append(f"'{doc.tipo}': o formulário não tem campo de arquivo livre.")
        if up.tamanho == 0:
            probs.append(f"'{doc.tipo}': o arquivo {up.nome} está vazio.")
        if exige_pdf and (
            Path(up.nome).suffix.lower() != ".pdf" or not up.conteudo.startswith(b"%PDF")
        ):
            probs.append(f"'{doc.tipo}': o SIGAA exige PDF e {up.nome} não é um PDF.")
    return probs


# --------------------------------------------------------------------------- navegação


async def abrir(nav: Navegador) -> httpx.Response:
    """Ensino > Solicitar Validação de Documentos para Registro de Diploma (não grava)."""
    portal = await nav.portal()
    link = jsf.link_na_secao(portal.text, "Ensino", LINK_MENU, somente_jsf=True) or jsf.find_link(
        soup_of(portal.text), LINK_MENU
    )
    if link is None:
        raise SigaaError(f"Link '{LINK_MENU}' não encontrado no portal.")
    return await nav.clicar_link(portal, link)


def resumo(p: PaginaValidacao) -> dict[str, Any]:
    form = p.formulario
    return {
        "documentos_obrigatorios": p.documentos_obrigatorios
        or ([d.tipo for d in form.documentos if d.obrigatorio] if form else []),
        "formato_exigido": "PDF" if p.exige_pdf else None,
        "solicitacoes": to_dict(p.solicitacoes),
        "solicitacao_pendente": pendente(p),
        "pode_solicitar": (form is not None or p.pode_cadastrar_nova) and not pendente(p),
        "campos_formulario": [
            {"tipo": d.tipo, "obrigatorio": d.obrigatorio} for d in form.documentos
        ]
        if form
        else None,
        "mensagens": p.mensagens,
    }


@ferramenta(SOMENTE_LEITURA)
async def documentos_validacao_diploma(atualizar: bool = False) -> Any:
    """Documentos exigidos para o registro do diploma e situação das solicitações de
    validação (consulta).

    Origem: SIGAA, Ensino > Solicitar Validação de Documentos para Registro de Diploma (só
    abre a página; nada é solicitado). Devolve ``documentos_obrigatorios`` (ex.: documento
    de identificação), ``formato_exigido`` ("PDF"), ``solicitacoes`` anteriores (data ISO e
    original, situação: Solicitada, Validada, Negada, Cancelada), ``solicitacao_pendente``
    (há uma aguardando validação: o SIGAA não aceita outra), ``pode_solicitar``,
    ``campos_formulario`` (quando o formulário abre direto) e as ``mensagens`` do SIGAA. Para
    solicitar, use solicitar_validacao_documentos.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            pagina = await abrir(nav)
        return resumo(parse_pagina(pagina.text))

    return await cached("validacao_diploma:documentos", f, atualizar)


def _sub(pagina: httpx.Response, form: FormularioValidacao, data: dict[str, Any]):
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)


async def _anexar(
    nav: Navegador, pagina: httpx.Response, tipo: str, up: ArquivoUpload
) -> httpx.Response:
    """Envia um arquivo como o ``onchange="submit()"`` do navegador (sem botão: o SIGAA só
    guarda o arquivo na sessão). Qualquer falha aqui garante que nada foi solicitado."""
    form = parse_formulario(soup_of(pagina.text))
    doc = next((d for d in form.documentos if d.tipo == tipo), None) if form else None
    if form is None or doc is None or doc.campo_arquivo is None:
        raise SigaaError(
            f"Campo do documento '{tipo}' não encontrado; nada foi solicitado (o 'Submeter' "
            "não foi clicado)."
        )
    tag = jsf.find_form(soup_of(pagina.text), form.form_id)
    # como o onchange do navegador: o formulário inteiro + este arquivo (campos de arquivo
    # vazios não são enviados; o SIGAA os trata como "nenhum arquivo")
    files = {doc.campo_arquivo: (up.nome, up.conteudo, "application/pdf")}
    try:
        resp = await nav.enviar(_sub(pagina, form, jsf.form_fields(tag)), files=files)
    except httpx.HTTPError as e:
        raise SigaaError(
            f"Falha ao anexar '{up.nome}' ({mensagem_erro(e)}); nada foi solicitado (o "
            "'Submeter' não foi clicado)."
        ) from e
    depois = parse_formulario(soup_of(resp.text))
    erros = mensagens_por_tipo(resp.text)["erros"]
    novo = next((d for d in depois.documentos if d.tipo == tipo), None) if depois else None
    if erros or novo is None or novo.arquivo_escolhido is None:
        detalhe = " | ".join(erros or extract_messages(resp.text)) or "o arquivo não ficou anexado"
        raise SigaaError(
            f"O SIGAA não aceitou '{up.nome}' para '{tipo}': {detalhe}. Nada foi solicitado "
            "(o 'Submeter' não foi clicado)."
        )
    return resp


async def _conferir(nav: Navegador) -> dict[str, Any]:
    """Depois do "Submeter": a solicitação aparece como "Solicitada"? (não desfaz o envio)."""
    try:
        p = parse_pagina((await abrir(nav)).text)
    except (SigaaError, httpx.HTTPError) as e:
        return {
            "verificado_na_lista": None,
            "aviso_verificacao": f"Não foi possível conferir a lista ({mensagem_erro(e)}).",
        }
    nova = next((s for s in p.solicitacoes if normalizar(s.situacao) == _SITUACAO_PENDENTE), None)
    return {"verificado_na_lista": nova is not None, "solicitacao": to_dict(nova)}


@ferramenta(ESCRITA)
async def solicitar_validacao_documentos(
    documentos: dict[str, str],
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita à coordenação a validação dos documentos para o registro do diploma (AÇÃO DE
    ESCRITA: solicitação oficial, com envio de arquivos PDF).

    Sem confirmar=true NADA é enviado: abre o formulário do SIGAA e devolve uma prévia
    (documento -> arquivo, tamanho e SHA-256; documentos obrigatórios; problemas) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os MESMOS
    parâmetros, confirmar=true e o token_confirmacao depois que ele confirmar
    explicitamente. Nunca confirme por conta própria. O SIGAA aceita uma solicitação
    pendente por vez; se for negada, é preciso fazer outra. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com documentos_validacao_diploma(atualizar=true).
    Arquivos ocultos, chaves/credenciais e pastas de configuração são recusados.

    Args:
        documentos: tipo do documento -> caminho do arquivo PDF local. O tipo pode ser o
            rótulo do SIGAA, um trecho único dele ou o número da linha (1, 2...), conforme
            documentos_validacao_diploma; ex.: {"Documento de Identificação": "/docs/rg.pdf"}.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    if not documentos:
        raise SigaaError("Informe os documentos: {tipo do documento: caminho do arquivo PDF}.")
    uploads = {chave: preparar_upload(caminho) for chave, caminho in documentos.items()}
    async with get_client().navegar() as nav:
        resp = await abrir(nav)
        p = parse_pagina(resp.text)
        if pendente(p):
            raise SigaaError(
                "Já há uma solicitação de validação aguardando análise ('Solicitada'); o SIGAA "
                "não aceita outra. Acompanhe com documentos_validacao_diploma."
            )
        anteriores = p.solicitacoes
        if p.formulario is None and p.pode_cadastrar_nova:
            resp = await nav.clicar(resp, LINK_NOVA)
            p = parse_pagina(resp.text)
        form = p.formulario
        if form is None:
            raise SigaaError(
                "O SIGAA não abriu o formulário de validação de documentos"
                + (f": {' | '.join(p.mensagens)}" if p.mensagens else ".")
            )
        pagina = resp
        escolhidos, problemas = associar_documentos(form.documentos, list(documentos))
        problemas += problemas_documentos(form, escolhidos, uploads, p.exige_pdf)
        avisos = []
        if any(normalizar(s.situacao) == "validada" for s in anteriores):
            avisos.append(
                "Já há documentos validados: se esta solicitação também for validada, os "
                "documentos anteriores serão desconsiderados (aviso do SIGAA)."
            )
        ordem = [(d, chave) for d in form.documentos for chave, e in escolhidos.items() if e is d]
        previa: dict[str, Any] = {
            "documentos": [
                {
                    "tipo": d.tipo,
                    "arquivo": uploads[chave].nome,
                    "caminho": str(uploads[chave].caminho),
                    "tamanho": _tamanho_legivel(uploads[chave].tamanho),
                    "sha256": uploads[chave].sha256,
                }
                for d, chave in ordem
            ],
            "documentos_obrigatorios": p.documentos_obrigatorios,
            "formato_exigido": "PDF" if p.exige_pdf else None,
            "solicitacoes_anteriores": to_dict(anteriores),
        }

        async def executar() -> dict[str, Any]:
            atual = pagina
            for d, chave in ordem:
                atual = await _anexar(nav, atual, d.tipo, uploads[chave])
            final = parse_formulario(soup_of(atual.text))
            if final is None or final.botao_submeter is None:
                raise SigaaError("Formulário perdido após anexar os arquivos; nada foi solicitado.")
            faltando = [
                d.tipo for d in final.documentos if d.obrigatorio and d.arquivo_escolhido is None
            ]
            if final.campos_desconhecidos or faltando:
                return {
                    "erro": "Etapa final com campos que o sigaa-mcp não conhece ou documentos "
                    "sem arquivo; o 'Submeter' NÃO foi clicado e nada foi solicitado.",
                    "campos_desconhecidos": final.campos_desconhecidos,
                    "documentos_sem_arquivo": faltando,
                }
            tag = jsf.find_form(soup_of(atual.text), final.form_id)
            data = jsf.form_fields(tag)
            data[final.botao_submeter[0]] = final.botao_submeter[1]
            resp_final = await nav.enviar(_sub(atual, final, data), files={})
            res = resultado_operacao(resp_final.text)
            if res["confirmado"] is False:
                return res
            verificacao = await _conferir(nav)
            ok = res["confirmado"] or verificacao["verificado_na_lista"]
            return {**res, "confirmado": True if ok else None, **verificacao}

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "documentos": {
                    d.tipo: [str(uploads[chave].caminho), uploads[chave].sha256]
                    for d, chave in ordem
                }
            },
            executar=executar,
            aviso=(
                "NADA foi enviado. Esta é uma solicitação OFICIAL: ao confirmar, os arquivos são "
                "enviados ao SIGAA para a coordenação do curso validar (necessário para o "
                "registro do diploma); não pode ser desfeita por esta ferramenta. Mostre esta "
                "prévia ao usuário e peça confirmação explícita."
            ),
            consulta="documentos_validacao_diploma(atualizar=true)",
            cache_prefixo="validacao_diploma:",
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação de validação",
            extras={"avisos": avisos},
        )
