"""Termo de autorização de produção acadêmica: texto/opções e assinatura (AÇÃO DE ESCRITA).

Origem: menu *Ensino > Produções Acadêmicas > Termo de Autorização* do portal do discente
(``/sigaa/biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsf``): tabela
"Produções Acadêmicas ( N )" com Ata, Título, Status, Status do Termo de Autorização e os
ícones Visualizar / Assinar / Alterar Termo. O ícone "Assinar Termo de Autorização" abre
``assinaTermoAutorizacaoPublicacaoAcademica.jsf`` (``form#formAssinaTermoAutorizacao``): texto
do termo, dados da produção, Agência de Fomento (select), Liberação para Disponibilização
(Pública | Embargada; "Embargada" recarrega a página com a data de disponibilização e a
justificativa do embargo) e "Confirme Sua Senha". Mapeamento em
``docs/features/termo_autorizacao.md``.

Abrir a lista e o formulário não grava nada (no código do SIGAA, ``iniciarEmissaoDiscente`` e
``preAssinarTermoAutorizacaoParaPublicacao`` só consultam). O ícone "Visualizar" nunca é
clicado (o SIGAA gera um documento autenticado a cada visualização). A senha exigida é a do
login, lida da configuração do servidor (``SIGAA_SENHA``) e nunca exibida; dados pessoais do
autor, do orientador e da banca exibidos no formulário nunca são devolvidos.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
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
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    clean_multiline,
    eh_portal,
    extract_messages,
    hoje_sigaa,
    ler_tabela,
    mensagens_por_tipo,
    normalizar,
    resultado_operacao,
    soup_of,
)

SECAO = "Produções Acadêmicas"
LINK_MENU = "Termo de Autorização"
#: Limite da justificativa do embargo (contador do formulário: 250 caracteres).
MAX_JUSTIFICATIVA = 250
#: Dados da produção devolvidos (lista fechada: autor, orientador e banca ficam de fora).
ROTULOS_PRODUCAO = (
    "titulo",
    "palavras-chave",
    "data da defesa",
    "titulacao",
    "instituicao de defesa",
    "cnpj",
)
_ASSINAR_RE = re.compile(r"^assinar termo", re.IGNORECASE)
_ALTERAR_RE = re.compile(r"^alterar termo", re.IGNORECASE)
_SUCESSO_RE = re.compile(r"termo de autoriza\S* (assinado|submetido)", re.IGNORECASE)
_TIPOS_OCULTOS = {"hidden", "submit", "button", "image", "reset"}
_DATA_BR_RE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATA_ISO_RE = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")
DISPONIBILIZACAO = {"publica": "false", "embargada": "true"}


# --------------------------------------------------------------------------- modelos


@dataclass
class ProducaoTermo:
    """Linha de "Produções Acadêmicas"."""

    indice: int
    ata: str | None
    titulo: str | None
    status: str | None
    status_termo: str | None  # ex.: "NÃO ASSINADO", "ASSINADO", "SUBMETIDO..."
    pode_assinar: bool = False
    acoes_disponiveis: list[str] = field(default_factory=list)


@dataclass
class ItemProducao:
    producao: ProducaoTermo
    link_assinar: Tag | None
    id_producao: str | None


@dataclass
class FormularioTermo:
    form_id: str
    action: str
    texto_termo: str | None
    dados_producao: dict[str, str]
    campo_agencia: str | None
    agencias: list[tuple[str, str]]
    agencia_atual: str | None
    campo_disponibilizacao: str | None
    opcoes_disponibilizacao: dict[str, str]  # valor -> rótulo ("false" -> "Pública")
    campo_data_embargo: str | None
    campo_justificativa: str | None
    campo_senha: str | None
    botao_assinar: tuple[str, str] | None
    campos_desconhecidos: list[str] = field(default_factory=list)

    @property
    def hash_texto(self) -> str:
        return hashlib.sha256((self.texto_termo or "").encode()).hexdigest()


# --------------------------------------------------------------------------- parsers (puros)


def _tabela_producoes(soup: BeautifulSoup) -> Tag | None:
    for t in soup.select("table.listagem"):
        cap = t.find("caption")
        if cap is not None and "producoes academicas" in normalizar(cap.get_text(" ")):
            return t
    return None


def parse_lista(html: str) -> tuple[list[ItemProducao], list[str]]:
    """Produções acadêmicas e seus termos. Vazio: "Não existem Publicações Acadêmicas"."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela_producoes(soup)
    if tabela is None:
        if msgs or eh_portal(soup, [LINK_MENU]):
            return [], msgs
        raise SigaaError("Página de termos de autorização não reconhecida (o SIGAA mudou?).")
    linhas, vazias = ler_tabela(tabela)
    msgs += [v for v in vazias if v not in msgs]
    itens: list[ItemProducao] = []
    for linha in linhas:
        campos = {normalizar(k): v for k, v in linha.campos.items()}

        def campo(prefixo: str, campos: dict[str, str] = campos) -> str | None:
            return next((v for k, v in campos.items() if k.startswith(prefixo)), None)

        acoes = sorted({t for a in linha.tr.find_all("a") if (t := jsf.titulo_link(a))})
        assinar = jsf.find_link_por_titulo(linha.tr, _ASSINAR_RE, somente_jsf=True)
        acao = jsf.parse_jsfcljs(assinar.get("onclick", "")) if assinar is not None else None
        itens.append(
            ItemProducao(
                ProducaoTermo(
                    indice=len(itens) + 1,
                    ata=campo("ata"),
                    titulo=campo("titulo"),
                    status=next(
                        (v for k, v in campos.items() if k == "status" or k == "situacao"),
                        None,
                    ),
                    status_termo=campo("status do termo"),
                    pode_assinar=assinar is not None,
                    acoes_disponiveis=acoes,
                ),
                assinar,
                acao.params.get("idPublicacaoAcademica") if acao else None,
            )
        )
    return itens, msgs


def _rotulo(campo: Tag) -> str:
    tr = campo.find_parent("tr")
    th = tr.find("th", recursive=False) if tr is not None else None
    rotulo = clean(th.get_text(" ")).rstrip(": ") if th is not None else ""
    return rotulo or campo.get("name") or campo.get("id") or campo.name


def _texto_termo(form: Tag) -> str | None:
    """Texto do termo: célula ``td[colspan]`` em ``text-align: justify`` da 1ª linha do
    ``table.formulario`` (o SIGAA insere o texto configurado pela instituição)."""
    for td in form.select("table.formulario td"):
        if "justify" in (td.get("style") or "") and td.find("table") is not None:
            return clean_multiline(td) or None
    return None


def _dados_producao(form: Tag) -> dict[str, str]:
    out: dict[str, str] = {}
    for th in form.select("table.visualizacao th"):
        rotulo = clean(th.get_text(" ")).rstrip(": ")
        if not normalizar(rotulo).startswith(ROTULOS_PRODUCAO):
            continue
        td = th.find_next_sibling("td")
        if td is not None and (valor := clean(td.get_text(" "))):
            out.setdefault(rotulo, valor)
    return out


def _rotulo_radio(form: Tag, radio: Tag) -> str:
    rid = radio.get("id")
    label = form.find("label", attrs={"for": rid}) if rid else None
    return clean(label.get_text(" ")) if label is not None else radio.get("value", "")


def parse_formulario(html: str) -> FormularioTermo:
    """Formulário "Termo de Autorização para Produções Acadêmicas"."""
    soup = soup_of(html)
    form = soup.find("form", id=re.compile("AssinaTermo", re.IGNORECASE)) or next(
        (f for f in soup.find_all("form") if jsf.botao_por_valor(f, _ASSINAR_RE)), None
    )
    if form is None:
        msgs = extract_messages(soup)
        raise SigaaError(
            "Formulário do termo de autorização não aberto"
            + (f": {' | '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
        )
    conhecidos: set[int] = set()
    sel = form.find("select", attrs={"name": re.compile("fomento|formento", re.IGNORECASE)}) or (
        form.find("select")
    )
    if sel is not None:
        conhecidos.add(id(sel))
    radios = form.find_all("input", attrs={"type": re.compile("^radio$", re.IGNORECASE)})
    conhecidos.update(id(r) for r in radios)
    data = form.find(
        "input", attrs={"name": re.compile(r"dataAPartirDoDia$|dataEmbargo", re.IGNORECASE)}
    )
    just = form.find("textarea", attrs={"name": re.compile("justificativa", re.IGNORECASE)})
    senha = form.find("input", attrs={"type": re.compile("^password$", re.IGNORECASE)})
    for c in (data, just, senha):
        if c is not None:
            conhecidos.add(id(c))
    desconhecidos = [
        _rotulo(c)
        for c in form.find_all(["input", "select", "textarea"])
        if (c.name != "input" or (c.get("type") or "text").lower() not in _TIPOS_OCULTOS)
        and id(c) not in conhecidos
    ]
    atual = sel.find("option", selected=True) if sel is not None else None
    botao = jsf.botao_por_valor(form, _ASSINAR_RE)
    return FormularioTermo(
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        texto_termo=_texto_termo(form),
        dados_producao=_dados_producao(form),
        campo_agencia=sel.get("name") if sel is not None else None,
        agencias=jsf.opcoes_select(sel) if sel is not None else [],
        agencia_atual=atual.get("value") if atual is not None else None,
        campo_disponibilizacao=radios[0].get("name") if radios else None,
        opcoes_disponibilizacao={r.get("value", ""): _rotulo_radio(form, r) for r in radios},
        campo_data_embargo=data.get("name") if data is not None else None,
        campo_justificativa=just.get("name") if just is not None else None,
        campo_senha=senha.get("name") if senha is not None else None,
        botao_assinar=(botao["name"], botao.get("value", "")) if botao is not None else None,
        campos_desconhecidos=desconhecidos,
    )


# --------------------------------------------------------------------------- escolha


def _resumo(p: ProducaoTermo) -> str:
    return f"{p.indice}) ata {p.ata or '-'}: {(p.titulo or '')[:60]} [{p.status_termo or '-'}]"


def escolher(itens: list[ItemProducao], producao: str) -> ItemProducao:
    """Produção pelo índice (1, 2...), número da ata ou trecho único do título."""
    if not itens:
        raise SigaaError("Não há produções acadêmicas.")
    alvo = normalizar(producao)
    if not alvo:
        raise SigaaError("Informe a produção: índice, número da ata ou trecho do título.")
    for criterio in (
        lambda p: alvo.isdigit() and int(alvo) == p.indice,
        lambda p: alvo == normalizar(p.ata),
        lambda p: alvo == normalizar(p.titulo),
        lambda p: alvo in normalizar(p.titulo),
    ):
        achados = [i for i in itens if criterio(i.producao)]
        if len(achados) == 1:
            return achados[0]
        if len(achados) > 1:
            opcoes = "; ".join(_resumo(i.producao) for i in achados)
            raise SigaaError(f"Produção '{producao}' é ambígua; use o índice. Opções: {opcoes}")
    opcoes = "; ".join(_resumo(i.producao) for i in itens)
    raise SigaaError(f"Produção '{producao}' não encontrada. Produções: {opcoes}")


def normalizar_disponibilizacao(texto: str) -> str:
    alvo = normalizar(texto)
    for chave in DISPONIBILIZACAO:
        if alvo == chave or (alvo and chave.startswith(alvo)):
            return chave
    raise SigaaError("disponibilizacao deve ser 'publica' ou 'embargada'.")


def normalizar_data(texto: str | None) -> date | None:
    if not texto:
        return None
    if m := _DATA_BR_RE.match(texto):
        d, mes, a = map(int, m.groups())
    elif m := _DATA_ISO_RE.match(texto):
        a, mes, d = map(int, m.groups())
    else:
        return None
    try:
        return date(a, mes, d)
    except ValueError:
        return None


# --------------------------------------------------------------------------- navegação


async def abrir_lista(nav: Navegador) -> httpx.Response:
    """Ensino > Produções Acadêmicas > Termo de Autorização (só consulta)."""
    portal = await nav.portal()
    link = jsf.link_na_secao(portal.text, SECAO, LINK_MENU, somente_jsf=True)
    if link is None:
        raise SigaaError(f"Link '{SECAO} > {LINK_MENU}' não encontrado no portal.")
    return await nav.clicar_link(portal, link)


async def _abrir_formulario(
    nav: Navegador, producao: str
) -> tuple[ItemProducao, httpx.Response | None, list[str]]:
    lista = await abrir_lista(nav)
    itens, msgs = parse_lista(lista.text)
    if not itens:
        raise SigaaError(
            "Nenhuma produção acadêmica para o termo de autorização"
            + (f": {' | '.join(msgs)}" if msgs else ".")
        )
    item = escolher(itens, producao)
    if item.link_assinar is None:
        return item, None, msgs
    return item, await nav.clicar_link(lista, item.link_assinar), msgs


def _senha_configurada(nav: Navegador) -> str:
    """Senha do login (``SIGAA_SENHA``), exigida pelo SIGAA para assinar o termo.

    O núcleo não expõe a senha; lida do cliente da sessão. Nunca vai para prévia/log."""
    cliente = getattr(nav, "_c", None)
    return str(getattr(cliente, "_senha", "") or "")


def opcoes_termo(f: FormularioTermo) -> dict[str, Any]:
    return {
        "disponibilizacao": [
            {
                "valor": "publica",
                "rotulo": f.opcoes_disponibilizacao.get("false", "Pública"),
                "descricao": "o trabalho fica disponível na íntegra no repositório.",
            },
            {
                "valor": "embargada",
                "rotulo": f.opcoes_disponibilizacao.get("true", "Embargada"),
                "descricao": "o trabalho só fica disponível a partir da data informada; exige "
                "data_embargo e justificativa_embargo (ex.: pedido de patente), que a "
                "biblioteca precisa validar.",
            },
        ],
        "agencias_fomento": [t for _, t in f.agencias],
        "max_justificativa_embargo": MAX_JUSTIFICATIVA,
    }


@ferramenta(SOMENTE_LEITURA)
async def termo_autorizacao_producao(producao: str, atualizar: bool = False) -> Any:
    """Texto do termo de autorização de uma produção acadêmica (ex.: TCC) e as opções de
    disponibilização no repositório institucional (consulta).

    Origem: SIGAA, Ensino > Produções Acadêmicas > Termo de Autorização; para termos ainda não
    assinados abre o formulário "Assinar Termo de Autorização" SEM enviar nada. Devolve a
    ``producao`` (ata, título, status, status do termo, ações), ``pode_assinar``,
    ``texto_termo`` (o texto que será aceito), ``dados_producao`` (título, palavras-chave,
    data da defesa, instituição), ``opcoes`` (Pública ou Embargada, agências de fomento,
    limite da justificativa) e ``confirmacao_exigida`` (a senha do login, que o servidor já
    tem). Dados pessoais do autor, orientador e banca não são devolvidos. Para assinar, use
    assinar_termo_autorizacao.

    Args:
        producao: índice da produção (1, 2...; veja producoes_academicas), número da ata ou
            trecho único do título.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            item, pagina, msgs = await _abrir_formulario(nav, producao)
        base: dict[str, Any] = {"producao": to_dict(item.producao), "pode_assinar": False}
        if pagina is None:
            return {
                **base,
                "texto_termo": None,
                "observacao": "O SIGAA não oferece 'Assinar Termo de Autorização' para esta "
                f"produção (status do termo: {item.producao.status_termo or 'não informado'}). "
                "O sigaa-mcp não abre 'Visualizar Termo' (cada visualização gera um "
                "documento autenticado no SIGAA).",
                "mensagens": msgs,
            }
        form = parse_formulario(pagina.text)
        return {
            **base,
            "pode_assinar": form.botao_assinar is not None,
            "texto_termo": form.texto_termo,
            "dados_producao": form.dados_producao,
            "opcoes": opcoes_termo(form),
            "confirmacao_exigida": ["senha do SIGAA (a do login, configurada no servidor)"]
            if form.campo_senha
            else [],
            "campos_desconhecidos": form.campos_desconhecidos,
            "mensagens": extract_messages(pagina.text),
        }

    return await cached(f"termo:{normalizar(producao)}", f, atualizar)


def problemas_termo(
    f: FormularioTermo,
    disponibilizacao: str,
    data_embargo: date | None,
    data_bruta: str | None,
    justificativa: str,
    senha: str,
) -> list[str]:
    probs: list[str] = []
    if not f.texto_termo:
        probs.append("Texto do termo não encontrado no formulário; nada será assinado.")
    if f.botao_assinar is None:
        probs.append("Botão 'Assinar Termo de Autorização' não encontrado (o SIGAA mudou?).")
    if f.campo_disponibilizacao is None or set(f.opcoes_disponibilizacao) != {"true", "false"}:
        probs.append("Opções Pública/Embargada não encontradas no formulário (o SIGAA mudou?).")
    if f.campo_senha is None:
        probs.append("Campo de senha não encontrado no formulário (o SIGAA mudou?).")
    elif not senha:
        probs.append("Senha do SIGAA não configurada no servidor (SIGAA_SENHA).")
    if f.campos_desconhecidos:
        probs.append(
            "O formulário do SIGAA tem campos que o sigaa-mcp não conhece ("
            + ", ".join(f.campos_desconhecidos)
            + "); nada será assinado. Conclua pelo SIGAA no navegador, se quiser."
        )
    if disponibilizacao == "embargada":
        if data_bruta is None:
            probs.append("Com disponibilização embargada, informe data_embargo (dd/mm/aaaa).")
        elif data_embargo is None:
            probs.append(f"data_embargo inválida: '{data_bruta}' (use dd/mm/aaaa).")
        elif data_embargo <= hoje_sigaa():
            probs.append("data_embargo deve ser uma data futura.")
        if not justificativa:
            probs.append("Com disponibilização embargada, informe justificativa_embargo.")
        elif len(justificativa) > MAX_JUSTIFICATIVA:
            probs.append(
                f"A justificativa tem {len(justificativa)} caracteres; o SIGAA aceita "
                f"{MAX_JUSTIFICATIVA}."
            )
    elif data_bruta or justificativa:
        probs.append(
            "data_embargo e justificativa_embargo só valem com disponibilizacao='embargada'."
        )
    return probs


def _campos(
    pagina: httpx.Response, f: FormularioTermo, embargada: bool, agencia: str | None
) -> dict[str, Any]:
    tag = jsf.find_form(soup_of(pagina.text), f.form_id)
    data = jsf.form_fields(tag)
    data[f.campo_disponibilizacao] = DISPONIBILIZACAO["embargada" if embargada else "publica"]
    if f.campo_agencia:
        data[f.campo_agencia] = agencia or "0"
    return data


def _sub(pagina: httpx.Response, f: FormularioTermo, data: dict[str, Any]):
    return jsf.FormSubmission(url=urljoin(str(pagina.url), f.action), data=data)


async def _conferir(nav: Navegador, producao: ProducaoTermo) -> dict[str, Any]:
    """Depois de assinar: o status do termo mudou na lista? (não desfaz a assinatura)."""
    try:
        itens, _ = parse_lista((await abrir_lista(nav)).text)
    except (SigaaError, httpx.HTTPError) as e:
        return {
            "verificado_na_lista": None,
            "aviso_verificacao": f"Não foi possível conferir a lista ({mensagem_erro(e)}).",
        }
    item = next(
        (
            i
            for i in itens
            if (i.producao.ata, i.producao.titulo) == (producao.ata, producao.titulo)
        ),
        None,
    )
    if item is None:
        return {"verificado_na_lista": None}
    assinado = not item.producao.pode_assinar and "nao assinado" not in normalizar(
        item.producao.status_termo
    )
    return {"verificado_na_lista": assinado, "status_termo": item.producao.status_termo}


@ferramenta(ESCRITA)
async def assinar_termo_autorizacao(
    producao: str,
    disponibilizacao: str = "publica",
    agencia_fomento: str | None = None,
    data_embargo: str | None = None,
    justificativa_embargo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Assina o termo de autorização de publicação de uma produção acadêmica (ex.: TCC) no
    repositório institucional (AÇÃO DE ESCRITA: aceite oficial, que o SIGAA diz não poder
    ser desfeito).

    Sem confirmar=true NADA é assinado: abre o formulário do SIGAA e devolve uma prévia com
    o TEXTO COMPLETO do termo que será aceito, os dados da produção e as opções escolhidas
    (disponibilização, agência de fomento, embargo), além de um token_confirmacao. Mostre o
    texto e as opções ao usuário e só chame de novo com os MESMOS parâmetros,
    confirmar=true e o token_confirmacao depois que ele aceitar explicitamente. Nunca
    confirme por conta própria. A senha que o SIGAA pede é a do login, já configurada no
    servidor (nunca é pedida nem exibida). Se a resposta trouxer resultado_incerto, NÃO
    repita: confira com producoes_academicas(atualizar=true).

    Args:
        producao: índice da produção (1, 2...; veja producoes_academicas), número da ata ou
            trecho único do título.
        disponibilizacao: "publica" (na íntegra) ou "embargada" (só a partir de data_embargo;
            o embargo é analisado pela biblioteca).
        agencia_fomento: agência que financiou o trabalho, se houver (nome ou trecho; veja
            termo_autorizacao_producao). Omitida = nenhuma.
        data_embargo: com "embargada": data (dd/mm/aaaa) a partir da qual o trabalho fica
            público.
        justificativa_embargo: com "embargada": motivo do embargo (até 250 caracteres; ex.:
            número do pedido de patente).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    disp = normalizar_disponibilizacao(disponibilizacao)
    embargada = disp == "embargada"
    data_bruta = (data_embargo or "").strip() or None
    data = normalizar_data(data_bruta)
    justificativa = (justificativa_embargo or "").strip()
    async with get_client().navegar() as nav:
        item, pagina, _ = await _abrir_formulario(nav, producao)
        if pagina is None:
            raise SigaaError(
                "O SIGAA não oferece 'Assinar Termo de Autorização' para esta produção (status "
                f"do termo: {item.producao.status_termo or 'não informado'})."
            )
        f = parse_formulario(pagina.text)
        agencia = (
            jsf.opcao_por_texto(
                soup_of(pagina.text).find("select", attrs={"name": f.campo_agencia}),
                agencia_fomento,
                "agências de fomento",
            )
            if (agencia_fomento and f.campo_agencia)
            else None
        )
        senha = _senha_configurada(nav)
        problemas = problemas_termo(f, disp, data, data_bruta, justificativa, senha)
        if agencia_fomento and not f.campo_agencia:
            problemas.append("O formulário não tem o campo Agência de Fomento (o SIGAA mudou?).")
        data_br = data.strftime("%d/%m/%Y") if data else None
        previa: dict[str, Any] = {
            "producao": to_dict(item.producao),
            "texto_termo": f.texto_termo,
            "dados_producao": f.dados_producao,
            "opcoes_escolhidas": {
                "disponibilizacao": f.opcoes_disponibilizacao.get(
                    DISPONIBILIZACAO[disp], disp.capitalize()
                ),
                "agencia_fomento": agencia[1] if agencia else None,
                "data_embargo": data_br if embargada else None,
                "justificativa_embargo": justificativa if embargada else None,
            },
            "senha": "a do login, configurada no servidor (não exibida)",
        }

        async def executar() -> dict[str, Any]:
            atual, form = pagina, f
            campos = _campos(atual, form, embargada, agencia[0] if agencia else None)
            if embargada:
                # o SIGAA só mostra data e justificativa depois de escolher "Embargada"
                # (onclick="submit()", sem botão: nada é gravado)
                try:
                    atual = await nav.enviar(_sub(atual, form, campos))
                except httpx.HTTPError as e:
                    raise SigaaError(
                        f"Falha ao escolher 'Embargada' ({mensagem_erro(e)}); nada foi assinado."
                    ) from e
                if erros := mensagens_por_tipo(atual.text)["erros"]:
                    raise SigaaError("O SIGAA recusou a opção 'Embargada': " + " | ".join(erros))
                form = parse_formulario(atual.text)
                campos = _campos(atual, form, True, agencia[0] if agencia else None)
            faltam = [
                n
                for n, c in (
                    ("Data de disponibilização", form.campo_data_embargo),
                    ("Justificativa do embargo", form.campo_justificativa),
                )
                if embargada and c is None
            ]
            if form.campos_desconhecidos or faltam or form.botao_assinar is None:
                return {
                    "erro": "Etapa final com campos que o sigaa-mcp não conhece ou sem os campos "
                    "esperados; o termo NÃO foi assinado.",
                    "campos_desconhecidos": form.campos_desconhecidos,
                    "campos_ausentes": faltam,
                }
            if form.hash_texto != f.hash_texto:
                return {"erro": "O texto do termo mudou desde a prévia; o termo NÃO foi assinado."}
            if embargada:
                campos[form.campo_data_embargo] = data_br
                campos[form.campo_justificativa] = justificativa
            campos[form.campo_senha] = senha
            campos[form.botao_assinar[0]] = form.botao_assinar[1]
            resp = await nav.enviar(_sub(atual, form, campos))
            invalidar_cache("diploma:producoes")
            res = resultado_operacao(resp.text)
            if res["confirmado"] is False:
                return res
            ok = res["confirmado"] or any(_SUCESSO_RE.search(m) for m in res["mensagens"])
            verificacao = await _conferir(nav, item.producao)
            ok = ok or verificacao["verificado_na_lista"]
            return {**res, "confirmado": True if ok else None, **verificacao}

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "producao": item.id_producao or f"{item.producao.ata}|{item.producao.titulo}",
                "disponibilizacao": disp,
                "agencia": agencia[0] if agencia else None,
                "data_embargo": data_br if embargada else None,
                "justificativa": justificativa if embargada else None,
                "texto_termo": f.hash_texto,
            },
            executar=executar,
            aviso=(
                "NADA foi assinado. Ao confirmar, o estudante ACEITA o texto do termo acima e "
                "autoriza a publicação da produção no repositório institucional nas condições "
                "escolhidas; o SIGAA avisa que a operação não pode ser desfeita (embargo "
                "depende de validação). Mostre o texto do termo e as opções ao usuário e peça "
                "confirmação explícita."
            ),
            consulta="producoes_academicas(atualizar=true)",
            cache_prefixo="termo:",
            chave="assinado",
            recusa="O SIGAA recusou a assinatura do termo",
        )
