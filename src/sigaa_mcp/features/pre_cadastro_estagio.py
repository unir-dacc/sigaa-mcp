"""Pré-cadastro de estágio pelo discente (portal do discente > Estágio > Pré-cadastro de
Estágio).

Origem (mapeamento em ``docs/features/pre_cadastro_estagio.md``):

1. o item de menu (``estagioMBean.iniciarPreCadastro``) abre o seletor de convênios
   ("Consulta de Convênio de Estágio", ``/sigaa/estagio/convenio_estagio/lista.jsf``, só
   convênios ATIVOS); a busca por concedente (``form:checkEmpresa``/``form:empresa``,
   "Buscar") é somente leitura;
2. o ícone "Selecionar Convênio de Estágio" (``convenioEstagioMBean.selecionarConvenio``) só
   prepara o formulário "Cadastro de Estágio" (``estagio/estagio/form.jsf``: dados do estágio,
   orientador e setor por autocompletar, local, supervisor, horários, seguro, vigência,
   plano de atividades);
3. "Continuar >>" (``proximoPasso``) só valida e mostra a tela de conferência;
4. "Confirmar" (``cadastrar``) é o ÚNICO passo que grava (o estágio vai para análise do
   coordenador do curso).

Os campos são preenchidos pelo rótulo exibido no SIGAA (``dados``: rótulo -> valor); campos de
autocompletar (orientador, setor) são resolvidos pela própria sugestão do SIGAA (consulta AJAX,
só leitura) e selecionados (estado da sessão) apenas na execução. Rótulo desconhecido, campo
obrigatório vazio ou qualquer campo novo na tela de conferência: a ferramenta não envia nada.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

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
from sigaa_mcp.features import estagio
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    anonimizar,
    clean,
    extract_messages,
    linhas_sugestao,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

CACHE = "estagio:precadastro:"
SECAO = ("Estágio",)
MENU = "Pré-cadastro de Estágio"
LIMITE_CONVENIOS = 50

AVISO_COMPROMISSO = (
    "O pré-cadastro registra o estágio no SIGAA para análise do coordenador do curso (depois "
    "de aprovado, o Termo de Compromisso fica disponível para assinatura) e NÃO pode ser "
    "desfeito por este servidor MCP: correções ou cancelamento têm de ser feitos no SIGAA ou "
    "com a coordenação/central de estágios."
)

_SUGESTAO_RE = re.compile(r"Suggestion\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*'([^']+)'")
_DATA_BR = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATA_ISO = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")
_HORA_RE = re.compile(r"^\s*(\d{1,2})[:h](\d{2})\s*$")
_TIPOS_IGNORADOS = {"hidden", "submit", "button", "image", "reset"}


# --------------------------------------------------------------------------- modelos


@dataclass
class Convenio:
    numero: int
    numero_convenio: str | None = None
    concedente: str | None = None
    cnpj: str | None = None
    titulo: str | None = None
    vigencia: str | None = None
    tipo: str | None = None
    situacao: str | None = None


@dataclass
class LinhaConvenio:
    convenio: Convenio
    link: Tag | None


@dataclass
class Autocompletar:
    entrada: str  # name do input de texto
    sugestao: str  # id do rich:suggestionbox
    container: str
    param_selecao: str | None


@dataclass
class Campo:
    rotulo: str
    nome: str
    tipo: str  # texto, area_texto, data, hora, selecao, opcao, marcar, arquivo, autocompletar
    obrigatorio: bool = False
    secao: str | None = None
    opcoes: list[str] = field(default_factory=list)
    valor_atual: str | None = None
    elementos: list[Tag] = field(default_factory=list, repr=False)
    autocompletar: Autocompletar | None = field(default=None, repr=False)

    def resumo(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "rotulo": self.rotulo,
            "tipo": self.tipo,
            "obrigatorio": self.obrigatorio,
            "secao": self.secao,
        }
        if self.opcoes:
            out["opcoes"] = self.opcoes
        if self.valor_atual:
            out["valor_atual"] = self.valor_atual
        return out


@dataclass
class FormEstagio:
    form: Tag
    botao_continuar: Tag
    botao_supervisor: Tag | None
    dados_concedente: dict[str, str]
    campos: list[Campo]


# --------------------------------------------------------------------------- parsers


def parse_convenios(html: str) -> tuple[list[LinhaConvenio], list[str]]:
    """Convênios da "Consulta de Convênio de Estágio" (modo seletor). Sem convênios: "Ops!
    Não foram encontrados resultados para a busca com estes parâmetros."."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    out: list[LinhaConvenio] = []
    for tabela in soup.select("table.listagem"):
        cap = tabela.find("caption")
        if cap is None or "convenio" not in normalizar(cap.get_text(" ")):
            continue
        cab = [
            normalizar(th.get_text(" ")) for th in (tabela.find("thead") or tabela).find_all("th")
        ]
        for tr in jsf.linhas_internas(tabela):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 3 or tr.find("th") is not None:
                continue
            campos = {r: clean(td.get_text(" ")) for r, td in zip(cab, tds, strict=False) if r}

            def campo(prefixo: str, campos: dict[str, str] = campos) -> str | None:
                return next((v for k, v in campos.items() if k.startswith(prefixo)), None) or None

            conced = campo("concedente")
            cnpj = None
            if conced and (m := re.match(r"^\s*([\d./-]{11,20})\s*-\s*(.+)$", conced)):
                digitos = re.sub(r"\D", "", m.group(1))
                cnpj = m.group(1) if len(digitos) == 14 else None  # CPF nunca é devolvido
                conced = clean(m.group(2))
            c = Convenio(
                numero=len(out) + 1,
                numero_convenio=campo("n"),
                concedente=conced,
                cnpj=cnpj,
                titulo=campo("titulo"),
                vigencia=campo("periodo"),
                tipo=campo("tipo"),
                situacao=campo("situa"),
            )
            link = jsf.find_link_por_titulo(tr, r"selecionar", somente_jsf=True)
            out.append(LinhaConvenio(convenio=c, link=link))
    if not out and not msgs and soup.find("form", id="form") is None:
        raise SigaaError("Seletor de convênios de estágio não reconhecido (layout mudou?).")
    return out, msgs


def _autocompletares(soup: BeautifulSoup) -> dict[str, Autocompletar]:
    """``rich:suggestionbox`` da página: id do input -> dados para consultar/selecionar."""
    out: dict[str, Autocompletar] = {}
    for script in soup.find_all("script"):
        texto = script.string or script.get_text() or ""
        for m in _SUGESTAO_RE.finditer(texto):
            resto = texto[m.end() :]
            fim = resto.find("Suggestion(")
            trecho = resto if fim < 0 else resto[:fim]
            containers = re.findall(r"'containerId':'([^']+)'", trecho)
            selecao = re.search(r"'onselect'.*?'parameters':\{'([^']+)'", trecho, re.DOTALL)
            out[m.group(2)] = Autocompletar(
                entrada=m.group(2),
                sugestao=m.group(3),
                container=containers[-1] if containers else "_viewRoot",
                param_selecao=selecao.group(1) if selecao else None,
            )
    return out


def _rotulo_linha(el: Tag) -> tuple[str, bool]:
    """Rótulo (``th`` da linha mais próxima que tenha um) e se ele é obrigatório."""
    tr = el.find_parent("tr")
    while tr is not None:
        th = tr.find("th", recursive=False)
        if th is not None and clean(th.get_text(" ")):
            classes = set(th.get("class") or [])
            obrig = (
                bool({"obrigatorio", "required"} & classes)
                or th.select_one(".obrigatorio, .required") is not None
            )
            return clean(th.get_text(" ")).rstrip(":").strip(), obrig
        tr = tr.find_parent("tr")
    return "", False


def _tipo(el: Tag, autos: dict[str, Autocompletar]) -> str:
    if el.name == "select":
        return "selecao"
    if el.name == "textarea":
        return "area_texto"
    tipo = (el.get("type") or "text").lower()
    if tipo == "radio":
        return "opcao"
    if tipo == "checkbox":
        return "marcar"
    if tipo == "file":
        return "arquivo"
    if (el.get("id") or el.get("name")) in autos:
        return "autocompletar"
    js = (el.get("onkeypress") or "") + (el.get("onkeyup") or "")
    if "formataHora" in js or re.search(r"hor[áa]rio", el.get("title") or "", re.IGNORECASE):
        return "hora"
    if "formataData" in js or re.search(r"data", el.get("id") or "", re.IGNORECASE):
        return "data"
    return "texto"


def parse_formulario(html: str) -> FormEstagio | None:
    """Formulário "Cadastro de Estágio" (``None`` se a página não for ele)."""
    soup = soup_of(html)
    form = None
    continuar = None
    for f in soup.find_all("form"):
        if (b := jsf.botao_por_valor(f, r"continuar")) is not None:
            form, continuar = f, b
            break
    if form is None or continuar is None:
        return None
    dados: dict[str, str] = {}
    for tabela in soup.find_all("table", class_="visualizacao"):
        cap = tabela.find("caption")
        if cap is None or "oferta" not in normalizar(cap.get_text(" ")):
            continue
        for rot, val in fi.pares_formulario(tabela).items():
            if re.search(r"responsavel", normalizar(rot)) or anonimizar(val) != val:
                continue  # pessoas de terceiros e CPF
            dados[rot] = val
    autos = _autocompletares(soup)
    campos: list[Campo] = []
    por_nome: dict[str, Campo] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        nome = el.get("name")
        tipo_el = (el.get("type") or "text").lower() if el.name == "input" else el.name
        if not nome or tipo_el in _TIPOS_IGNORADOS:
            continue
        if el.has_attr("disabled") or el.has_attr("readonly"):
            continue
        if nome in por_nome:  # rádio/checkbox com o mesmo name
            por_nome[nome].elementos.append(el)
            continue
        rotulo, obrig = _rotulo_linha(el)
        if el.get("title"):
            rotulo = clean(el["title"])
        sub = el.find_previous("td", class_="subFormulario")
        if not rotulo and sub is not None:
            rotulo = clean(sub.get_text(" "))  # ex.: textarea do "Plano de Atividades"
        if not rotulo:
            rotulo = fi.rotulo_campo(soup, el)
        c = Campo(
            rotulo=rotulo,
            nome=nome,
            tipo=_tipo(el, autos),
            obrigatorio=obrig,
            secao=clean(sub.get_text(" ")) or None if sub is not None else None,
            elementos=[el],
            autocompletar=autos.get(el.get("id") or nome),
        )
        campos.append(c)
        por_nome[nome] = c
    for c in campos:
        el = c.elementos[0]
        if c.tipo == "selecao":
            c.opcoes = [t for _, t in jsf.opcoes_select(el)]
            sel = el.find("option", selected=True)
            if sel is not None and sel.get("value") not in {"", "0", "-1"}:
                c.valor_atual = clean(sel.get_text(" ")) or None
        elif c.tipo == "opcao":
            c.opcoes = [a.rotulo for a in _alternativas_radio(soup, c)]
            marcado = next((e for e in c.elementos if e.has_attr("checked")), None)
            if marcado is not None:
                c.valor_atual = next(
                    (
                        a.rotulo
                        for a in _alternativas_radio(soup, c)
                        if a.valor == marcado.get("value")
                    ),
                    None,
                )
        elif c.tipo == "marcar":
            c.valor_atual = "sim" if el.has_attr("checked") else None
        elif c.tipo == "area_texto":
            c.valor_atual = clean(jsf.texto_textarea(el)) or None
        elif c.tipo != "arquivo":
            c.valor_atual = clean(el.get("value")) or None
    # rótulos repetidos (ex.: "Nome:" em seções diferentes) ganham a seção na frente
    contagem: dict[str, int] = {}
    for c in campos:
        contagem[normalizar(c.rotulo)] = contagem.get(normalizar(c.rotulo), 0) + 1
    for c in campos:
        if contagem[normalizar(c.rotulo)] > 1 and c.secao:
            c.rotulo = f"{c.secao} - {c.rotulo}"
    return FormEstagio(
        form=form,
        botao_continuar=continuar,
        botao_supervisor=jsf.botao_por_valor(form, r"adicionar supervisor"),
        dados_concedente=dados,
        campos=campos,
    )


def _alternativas_radio(soup: BeautifulSoup | Tag, c: Campo) -> list[fi.Alternativa]:
    out = []
    for e in c.elementos:
        lab = soup.find("label", attrs={"for": e.get("id")}) if e.get("id") else None
        out.append(
            fi.Alternativa(
                rotulo=clean(lab.get_text(" ")) if lab is not None else clean(e.get("value")),
                valor=e.get("value", "on"),
            )
        )
    return out


def _data_br(texto: str) -> str:
    if m := _DATA_BR.match(texto):
        d, mes, a = (int(g) for g in m.groups())
    elif m := _DATA_ISO.match(texto):
        a, mes, d = (int(g) for g in m.groups())
    else:
        raise SigaaError(f"Data inválida: '{texto}' (use dd/mm/aaaa).")
    try:
        return date(a, mes, d).strftime("%d/%m/%Y")
    except ValueError as e:
        raise SigaaError(f"Data inválida: '{texto}'.") from e


def valor_campo(soup: BeautifulSoup | Tag, c: Campo, valor: Any) -> tuple[Any, str]:
    """Valor a enviar e o texto exibido na prévia (campos que não são autocompletar)."""
    texto = clean(str(valor))
    if c.tipo == "selecao":
        v, t = jsf.opcao_por_texto(c.elementos[0], texto, f"opções de '{c.rotulo}'")
        return v, t
    if c.tipo == "opcao":
        p = fi.Pergunta(numero=0, texto=c.rotulo, tipo=fi.UNICA)
        p.alternativas = _alternativas_radio(soup, c)
        a = fi._alternativa(p, texto)
        return a.valor, a.rotulo
    if c.tipo == "marcar":
        n = normalizar(texto)
        if n in {"sim", "s", "true", "1", "marcar", "marcado"}:
            return c.elementos[0].get("value", "on"), "sim"
        if n in {"nao", "n", "false", "0", ""}:
            return None, "não"
        raise SigaaError(f"'{c.rotulo}' é uma caixa de marcar: responda 'sim' ou 'não'.")
    if c.tipo == "data":
        d = _data_br(texto)
        return d, d
    if c.tipo == "hora":
        if not (m := _HORA_RE.match(texto)) or int(m.group(1)) > 23:
            raise SigaaError(f"Horário inválido em '{c.rotulo}': '{texto}' (use HH:MM).")
        h = f"{int(m.group(1)):02d}:{m.group(2)}"
        return h, h
    if c.tipo == "area_texto":
        return str(valor).strip(), str(valor).strip()
    return texto, texto


def _achar_campo(campos: list[Campo], chave: str) -> Campo:
    n = normalizar(chave).rstrip(":")
    exatos = [c for c in campos if normalizar(c.rotulo) == n]
    achados = exatos or [c for c in campos if n and n in normalizar(c.rotulo)]
    if len(achados) == 1:
        return achados[0]
    lista = "; ".join(c.rotulo for c in campos)
    if not achados:
        raise SigaaError(f"Campo '{chave}' não existe no formulário (campos: {lista}).")
    nomes = "; ".join(c.rotulo for c in achados)
    raise SigaaError(f"Campo '{chave}' é ambíguo ({nomes}); use o rótulo completo.")


# --------------------------------------------------------------------------- navegação


async def _abrir_seletor(nav: Navegador, concedente: str | None) -> httpx.Response:
    """Menu "Pré-cadastro de Estágio" (+ busca por concedente, só leitura)."""
    portal = await nav.portal()
    a = jsf.link_na_secao(portal.text, SECAO, MENU)
    if a is None:
        raise SigaaError(f"Item '{MENU}' não encontrado no menu Estágio do portal.")
    pagina = await nav.clicar_link(portal, a)
    if not concedente or not clean(concedente):
        return pagina
    soup = soup_of(pagina.text)
    form = soup.find("form", id="form")
    busca = form.find("input", attrs={"name": re.compile(r":empresa$")}) if form else None
    marca = form.find("input", attrs={"name": re.compile(r":checkEmpresa$")}) if form else None
    botao = jsf.botao_por_valor(form, r"^buscar$") if form else None
    if busca is None or marca is None or botao is None:
        msgs = extract_messages(pagina.text)
        raise SigaaError("; ".join(msgs) or "Busca de convênios de estágio não encontrada.")
    data = jsf.form_fields(form)
    data[marca["name"]] = "on"
    data[busca["name"]] = clean(concedente).upper()
    data[botao["name"]] = botao.get("value", "Buscar")
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return await nav.enviar(jsf.FormSubmission(url, data))


async def _selecionar(nav: Navegador, pagina: httpx.Response, link: Tag) -> httpx.Response:
    """Ícone "Selecionar Convênio de Estágio": só prepara o formulário na sessão."""
    return await nav.clicar_link(pagina, link)


async def _ajax(nav: Navegador, url: str, campos: dict[str, Any], extra: dict[str, Any]) -> str:
    dados = dict(campos) | extra
    with warnings.catch_warnings():  # resposta XHTML do RichFaces
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return (await nav.enviar(jsf.FormSubmission(url=url, data=dados))).text


async def sugestoes(
    nav: Navegador, url: str, campos: dict[str, Any], auto: Autocompletar, consulta: str
) -> list[list[str]]:
    """Consulta o autocompletar do SIGAA (só leitura): células de cada sugestão."""
    xml = await _ajax(
        nav,
        url,
        campos,
        {
            auto.entrada: consulta,
            auto.sugestao: auto.sugestao,
            "ajaxSingle": auto.sugestao,
            "inputvalue": consulta,
            "AJAXREQUEST": auto.container,
            "AJAX:EVENTS_COUNT": "1",
        },
    )
    return linhas_sugestao(xml, re.escape(auto.sugestao) + r":suggest$")


def _escolher_sugestao(linhas: list[list[str]], texto: str, rotulo: str) -> int:
    alvo = normalizar(texto)
    nomes = [normalizar(" ".join(c for c in li if c)) for li in linhas]
    exatos = [i for i, li in enumerate(linhas) if any(normalizar(c) == alvo for c in li)]
    achados = exatos or [i for i, n in enumerate(nomes) if alvo and alvo in n]
    if len(achados) == 1:
        return achados[0]
    exibidos = "; ".join(_exibicao(li) for li in linhas[:10]) or "nenhuma"
    if not achados:
        raise SigaaError(f"'{texto}' não foi encontrado em '{rotulo}' (sugestões: {exibidos}).")
    raise SigaaError(f"'{texto}' é ambíguo em '{rotulo}' (sugestões: {exibidos}).")


def _exibicao(linha: list[str]) -> str:
    """Texto exibido de uma sugestão (última célula não vazia; sem SIAPE/códigos)."""
    return next((c for c in reversed(linha) if c), "")


async def _enviar(
    nav: Navegador, sub: jsf.FormSubmission, files: dict[str, Any] | None = None
) -> httpx.Response:
    """POSTs do fluxo ("Adicionar Supervisor", "Continuar >>", "Confirmar"). Só são chamados
    dentro de ``executar`` (confirmar=True e token válido)."""
    return await nav.enviar(sub, files=files)


# --------------------------------------------------------------------------- consulta


async def _formulario(
    nav: Navegador, concedente: str | None, convenio: str
) -> tuple[LinhaConvenio, httpx.Response, FormEstagio]:
    seletor = await _abrir_seletor(nav, concedente)
    linhas, msgs = parse_convenios(seletor.text)
    if not linhas:
        raise SigaaError(
            "Nenhum convênio de estágio ativo encontrado"
            + (f" para '{concedente}'" if concedente else "")
            + (": " + "; ".join(msgs) if msgs else ".")
        )
    linha = fi.escolher(
        linhas, convenio,
        rotulo=lambda li: f"{li.convenio.numero_convenio or ''} {li.convenio.concedente or ''}"
        f" {li.convenio.titulo or ''}",
        ident=lambda li: li.convenio.numero_convenio, nome="convênio",
    )  # fmt: skip
    if linha.link is None:
        raise SigaaError("O SIGAA não mostra 'Selecionar Convênio de Estágio' para esse convênio.")
    tela = await _selecionar(nav, seletor, linha.link)
    form = parse_formulario(tela.text)
    if form is None:
        raise SigaaError(
            "; ".join(extract_messages(tela.text))
            or "O SIGAA não abriu o formulário de pré-cadastro (layout mudou?)."
        )
    return linha, tela, form


async def consultar(client: Any, concedente: str | None, convenio: str | None) -> dict[str, Any]:
    async with client.navegar() as nav:
        if convenio and clean(convenio):
            linha, _, form = await _formulario(nav, concedente, convenio)
            return {
                "convenio": to_dict(linha.convenio),
                "dados_do_concedente": form.dados_concedente,
                "campos": [c.resumo() for c in form.campos],
                "mensagens": [],
            }
        seletor = await _abrir_seletor(nav, concedente)
    linhas, msgs = parse_convenios(seletor.text)
    convenios = [li.convenio for li in linhas]
    return {
        "total": len(convenios),
        "convenios": to_dict(convenios[:LIMITE_CONVENIOS]),
        "truncado": len(convenios) > LIMITE_CONVENIOS,
        "mensagens": msgs,
    }


@ferramenta(SOMENTE_LEITURA)
async def formulario_pre_cadastro_estagio(
    concedente: str | None = None, convenio: str | None = None, atualizar: bool = False
) -> Any:
    """Convênios de estágio disponíveis para o pré-cadastro e, com convenio, os campos do
    formulário "Cadastro de Estágio" (Estágio > Pré-cadastro de Estágio). Só consulta: não
    cadastra nada (selecionar o convênio só abre o formulário).

    Sem convenio: convênios ATIVOS (número, concedente, CNPJ, título, vigência, tipo,
    situação) ou as mensagens do SIGAA ("Não foram encontrados resultados..."). Com convenio:
    dados do concedente e cada campo (rótulo, tipo, obrigatório, seção, opções e valor atual)
    para montar o parâmetro 'dados' de pre_cadastrar_estagio.

    Args:
        concedente: trecho do nome do concedente (empresa/órgão) para buscar convênios.
        convenio: número do convênio, posição na lista ou trecho único do concedente/título.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    chave = f"{CACHE}{normalizar(concedente)}:{normalizar(convenio)}"
    return await cached(chave, lambda: consultar(get_client(), concedente, convenio), atualizar)


# --------------------------------------------------------------------------- escrita


@dataclass
class _Preenchimento:
    dados: dict[str, Any] = field(default_factory=dict)
    arquivos: dict[str, tuple[str, bytes, str]] = field(default_factory=dict)
    autocompletar: list[tuple[Autocompletar, str, int]] = field(default_factory=list)
    previa: dict[str, Any] = field(default_factory=dict)
    parametros: dict[str, Any] = field(default_factory=dict)
    problemas: list[str] = field(default_factory=list)


async def _preencher(
    nav: Navegador,
    tela: httpx.Response,
    form: FormEstagio,
    dados: dict[str, Any],
    arquivos: dict[str, ArquivoUpload],
) -> _Preenchimento:
    soup = soup_of(tela.text)
    out = _Preenchimento()
    url = urljoin(str(tela.url), form.form.get("action") or str(tela.url))
    base = jsf.form_fields(form.form)
    escolhidos: dict[str, Campo] = {}
    for chave, valor in (dados or {}).items():
        try:
            c = _achar_campo(form.campos, str(chave))
        except SigaaError as e:
            out.problemas.append(str(e))
            continue
        if c.tipo == "arquivo":
            out.problemas.append(f"'{c.rotulo}' pede um arquivo: informe-o em 'arquivos'.")
            continue
        escolhidos[c.nome] = c
        try:
            if c.tipo == "autocompletar":
                assert c.autocompletar is not None
                linhas = await sugestoes(nav, url, base, c.autocompletar, clean(str(valor)))
                i = _escolher_sugestao(linhas, str(valor), c.rotulo)
                exibido = _exibicao(linhas[i])
                out.autocompletar.append((c.autocompletar, exibido, i))
                out.dados[c.nome] = exibido
                out.previa[c.rotulo] = exibido
            else:
                v, exibido = valor_campo(soup, c, valor)
                if v is None:
                    out.dados.pop(c.nome, None)
                else:
                    out.dados[c.nome] = v
                out.previa[c.rotulo] = exibido
            out.parametros[c.rotulo] = out.previa[c.rotulo]
        except SigaaError as e:
            out.problemas.append(str(e))
    for chave, up in (arquivos or {}).items():
        try:
            c = _achar_campo(form.campos, str(chave))
        except SigaaError as e:
            out.problemas.append(str(e))
            continue
        if c.tipo != "arquivo":
            out.problemas.append(f"'{c.rotulo}' não é um campo de arquivo.")
            continue
        escolhidos[c.nome] = c
        out.arquivos[c.nome] = (up.nome, up.conteudo, up.mime)
        out.previa[c.rotulo] = fi.resumo_arquivo(up)
        out.parametros[c.rotulo] = {"arquivo": str(up.caminho), "sha256": up.sha256}
    for c in form.campos:
        if c.obrigatorio and c.nome not in escolhidos and not c.valor_atual:
            out.problemas.append(f"Preencha '{c.rotulo}' (obrigatório).")
    return out


async def _nada() -> dict[str, Any]:  # pragma: no cover - nunca chamado com problemas
    raise SigaaError("NADA foi enviado: há problemas que impedem o pré-cadastro.")


async def _verificar() -> dict[str, Any]:
    try:
        res = await estagio.buscar_estagios(get_client())
    except (SigaaError, httpx.HTTPError) as e:
        return {"estagios": None, "detalhe": mensagem_erro(e)}
    return {"estagios": res.get("estagios"), "mensagens": res.get("mensagens", [])}


@ferramenta(ESCRITA)
async def pre_cadastrar_estagio(
    convenio: str,
    dados: dict[str, Any],
    concedente: str | None = None,
    arquivos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Faz o pré-cadastro de um estágio (Estágio > Pré-cadastro de Estágio): o estágio vai
    para análise do coordenador do curso. AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia com exatamente o que será enviado
    (convênio, concedente e cada campo preenchido, inclusive orientador/setor resolvidos pela
    sugestão do SIGAA e anexos com nome/tamanho/SHA-256 resumido, e o aviso de que o
    pré-cadastro não pode ser desfeito por este servidor), os problemas (rótulo inexistente,
    obrigatório vazio, valor inválido...) e um token_confirmacao. Mostre a prévia ao usuário e
    só chame de novo com confirmar=true e o token_confirmacao da prévia após confirmação
    explícita dele. Na execução: preenche, clica "Continuar >>" (o SIGAA valida) e, se a tela
    de conferência não pedir nada além da senha do login, clica "Confirmar". Se a resposta
    trouxer resultado_incerto, NÃO repita: confira com meus_estagios(atualizar=true).

    Args:
        convenio: número do convênio, posição na lista ou trecho único do concedente/título
            (veja formulario_pre_cadastro_estagio).
        dados: {rótulo do campo (como em formulario_pre_cadastro_estagio): valor}. Seleções
            e opções pelo texto; datas dd/mm/aaaa; horários HH:MM; caixas de marcar
            "sim"/"não"; orientador/setor pelo nome (o SIGAA sugere e o servidor escolhe a
            sugestão única).
        concedente: trecho do nome do concedente para buscar o convênio (quando a lista
            inicial não o mostra).
        arquivos: {rótulo do campo de arquivo: caminho local} (ex.: apólice digitalizada).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    ups = {str(k): preparar_upload(v) for k, v in (arquivos or {}).items()}
    consulta = "meus_estagios(atualizar=true)"
    async with get_client().navegar() as nav:
        linha, tela, form = await _formulario(nav, concedente, convenio)
        preench = await _preencher(nav, tela, form, dados, ups)
        conv = linha.convenio
        previa: dict[str, Any] = {
            "convenio": to_dict(conv),
            "dados_do_concedente": form.dados_concedente,
            "campos_preenchidos": preench.previa,
            "compromisso": AVISO_COMPROMISSO,
        }
        url = urljoin(str(tela.url), form.form.get("action") or str(tela.url))

        def _dados_post(f: Tag) -> dict[str, Any]:
            data: dict[str, Any] = jsf.form_fields(f)
            for c in form.campos:  # checkbox desmarcado pelo usuário não vai no POST
                if c.tipo == "marcar" and c.nome in preench.parametros:
                    data.pop(c.nome, None)
            data.update(preench.dados)
            return data

        def _arquivos(f: Tag) -> dict[str, Any] | None:
            files: dict[str, Any] = dict(preench.arquivos)
            for inp in f.find_all("input", attrs={"type": "file"}):
                if inp.get("name") and inp["name"] not in files and not inp.has_attr("disabled"):
                    files[inp["name"]] = ("", b"", "application/octet-stream")
            return files or None

        async def executar() -> dict[str, Any]:
            base = jsf.form_fields(form.form)
            for auto, exibido, indice in preench.autocompletar:
                # repete a consulta (a seleção usa o índice da última lista) e seleciona
                await sugestoes(nav, url, base, auto, exibido)
                extra = {
                    auto.entrada: exibido,
                    f"{auto.sugestao}_selection": str(indice),
                    "AJAXREQUEST": auto.container,
                    "AJAX:EVENTS_COUNT": "1",
                }
                if auto.param_selecao:
                    extra[auto.param_selecao] = auto.param_selecao
                await _ajax(nav, url, base, extra)
            atual_form, atual_url = form.form, url
            supervisor = next(
                (
                    c
                    for c in form.campos
                    if "supervisor" in normalizar(c.nome) and c.tipo == "selecao"
                ),
                None,
            )
            if (
                form.botao_supervisor is not None
                and supervisor
                and supervisor.nome in preench.dados
            ):
                data = _dados_post(atual_form)
                data[form.botao_supervisor["name"]] = form.botao_supervisor.get("value", "")
                resp = await _enviar(
                    nav, jsf.FormSubmission(atual_url, data), _arquivos(atual_form)
                )
                novo = parse_formulario(resp.text)
                if novo is None:
                    raise SigaaError(
                        "NADA foi gravado: o SIGAA não voltou ao formulário depois de adicionar o "
                        "supervisor: " + "; ".join(extract_messages(resp.text))
                    )
                atual_form = novo.form
                atual_url = urljoin(str(resp.url), novo.form.get("action") or str(resp.url))
            data = _dados_post(atual_form)
            botao = jsf.botao_por_valor(atual_form, r"continuar") or form.botao_continuar
            data[botao["name"]] = botao.get("value", "Continuar >>")
            resp = await _enviar(nav, jsf.FormSubmission(atual_url, data), _arquivos(atual_form))
            if parse_formulario(resp.text) is not None:  # voltou ao formulário: erros
                msgs = [anonimizar(m) for m in extract_messages(resp.text)]
                return {"confirmado": False, "mensagens": msgs or ["O SIGAA não aceitou os dados."]}
            soup = soup_of(resp.text)
            final = next(
                (
                    (f, b)
                    for f in soup.find_all("form")
                    if (b := jsf.botao_por_valor(f, r"^confirmar$")) is not None
                ),
                None,
            )
            if final is None:
                msgs = [anonimizar(m) for m in extract_messages(resp.text)]
                raise SigaaError(
                    "NADA foi gravado: a tela de conferência não tem o botão 'Confirmar'"
                    + (": " + "; ".join(msgs) if msgs else ".")
                )
            f_final, b_final = final
            senha = [
                el
                for el in fi.campos_visiveis(f_final)
                if (el.get("type") or "").lower() == "password"
            ]
            outros = [
                fi.rotulo_campo(soup, el)
                for el in fi.campos_visiveis(f_final)
                if (el.get("type") or "").lower() != "password"
            ]
            if outros:
                raise fi.CamposDesconhecidos(list(dict.fromkeys(outros)), resp.text)
            data = jsf.form_fields(f_final)
            for el in senha:
                if not (s := fi.senha_configurada(nav)):
                    raise SigaaError(
                        "NADA foi gravado: o SIGAA pede a senha e ela não está configurada."
                    )
                data[el["name"]] = s
            data[b_final["name"]] = b_final.get("value", "Confirmar")
            url_final = urljoin(str(resp.url), f_final.get("action") or str(resp.url))
            out = resultado_operacao((await _enviar(nav, jsf.FormSubmission(url_final, data))).text)
            out["mensagens"] = [anonimizar(m) for m in out["mensagens"]]
            return out

        try:
            resultado = await acao_escrita(
                previa=previa,
                problemas=preench.problemas,
                confirmar=confirmar,
                token=token_confirmacao,
                parametros={
                    "convenio": conv.numero_convenio or conv.concedente,
                    "dados": preench.parametros,
                },
                executar=executar if not preench.problemas else _nada,
                aviso=(
                    "NADA foi feito. Mostre esta prévia ao usuário (inclusive o compromisso) e "
                    "peça confirmação explícita; só então chame pre_cadastrar_estagio de novo com "
                    "confirmar=true."
                ),
                consulta=consulta,
                cache_prefixo="estagio:",
                chave="cadastrado",
                recusa="O SIGAA recusou o pré-cadastro",
                sem_confirmacao=(
                    f"O SIGAA não exibiu mensagem de sucesso; confira com {consulta} antes de "
                    "tentar de novo."
                ),
            )
        except fi.CamposDesconhecidos as e:
            return {
                "erro": str(e),
                "cadastrado": False,
                "campos": e.campos,
                "mensagens_sigaa": [anonimizar(m) for m in extract_messages(e.html)],
                "previa": previa,
            }
    if resultado.get("cadastrado") is True:
        resultado["verificacao"] = await _verificar()
    return resultado
