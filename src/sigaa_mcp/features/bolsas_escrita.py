"""Bolsas e assistência estudantil: solicitações oficiais (AÇÕES DE ESCRITA).

Origem: menu *Bolsas* do portal do discente (mapeamento em ``docs/features/bolsas_escrita.md``;
as consultas ficam em ``features/bolsas.py``):

* Cadastro Único > "Aderir" (apresentação + termo -> perfil -> endereço da família ->
  questionário socioeconômico e conforto familiar -> grupo familiar e documentos ->
  "Confirmar Inscrição");
* Declaração de Bolsista > "Assinar Declaração" (termo + "Confirme Seus Dados");
* Solicitação de Bolsas > "Solicitação de Bolsa Auxílio" (período/tipo/termo -> "Continuar"
  -> formulário do auxílio), "Renovar Bolsa Auxílio" (lista de bolsas passíveis de renovação
  -> "Solicitar Renovação da Bolsa" -> o mesmo formulário) e "Solicitar Desbloqueio de
  Acesso ao RU" (período, datas, justificativa e anexos);
* "Oportunidades de Bolsa" > "Cadastrar Interesse" (registro de interesse numa vaga).

Todas seguem ``app.acao_escrita`` (prévia + ``token_confirmacao`` + ``confirmar=true``). Os
fluxos foram modelados pelos fontes públicos do SIGAA (JSPs e MBeans) e pelas telas iniciais
reais, abertas só para leitura: nenhuma confirmação foi executada no SIGAA real.

Privacidade: as prévias mostram só o que o próprio usuário informou (CPFs mascarados) e a
estrutura dos formulários; valores já preenchidos no SIGAA (questionário de adesões
anteriores, endereço, grupo familiar, dados pessoais do termo) nunca são devolvidos e as
respostas não vão para o log. "Não Solicitar Renovação da Bolsa" (encerra a bolsa) e
"Detalhes do Cadastro Único" nunca são clicados.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from sigaa_mcp import jsf, parsers
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import bolsas
from sigaa_mcp.features.foto_perfil import (
    _campos_confirmacao,
    _senha_configurada,
    normalizar_cpf,
    normalizar_data,
    satisfaz,
    valores_confirmacao,
)
from sigaa_mcp.parsers import clean, normalizar, soup_of
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

# --------------------------------------------------------------------------- menu

ADERIR = "Aderir"
ASSINAR = "Assinar Declaração"
SOLICITAR_AUXILIO = "Solicitação de Bolsa Auxílio"
SOLICITAR_DESBLOQUEIO = "Solicitar Desbloqueio de Acesso ao RU"
RENOVAR = "Renovar Bolsa Auxílio"

#: Links que este módulo NUNCA segue (encerram a bolsa ou abrem dados sensíveis).
_PROIBIDOS = re.compile(
    r"n[ãa]o solicitar renova|detalhes do cadastro|remover|excluir", re.IGNORECASE
)

#: Cargas da tela de assinatura para obter uma variante de "Confirme Seus Dados" preenchível.
TENTATIVAS_CONFIRMACAO = 3
#: Extensões aceitas pelo SIGAA (fontes públicos: ``ValidatorArquivoUtil`` de cada tela).
EXTENSOES_DESBLOQUEIO = ("jpeg", "jpg", "png", "bmp", "gif", "pdf", "doc", "docx", "odt")
EXTENSOES_CADASTRO_UNICO = ("pdf", "png", "jpg", "zip", "rar")

AVISO_OFICIAL = (
    "NADA foi enviado. Esta é uma SOLICITAÇÃO OFICIAL à assistência estudantil da UNIR "
    "(PRAE): as informações prestadas são declaradas verdadeiras pelo estudante, sob as penas "
    "da lei. Mostre esta prévia ao usuário e peça confirmação explícita."
)

# --------------------------------------------------------------------------- formulário genérico

_CONTROLES = ("input", "select", "textarea")
_IGNORADOS = {"hidden", "submit", "button", "image", "reset", "password"}
#: Rótulos de campos com dados pessoais: as opções/valores atuais nunca são devolvidos.
_SENSIVEL_RE = re.compile(
    r"\b(cpf|rg|nome|e-?mail|telefone|tel|celular|cep|endereco|logradouro|bairro|complemento"
    r"|numero|n\.?|data de nascimento|senha|membro|participante|renda|municipio|uf)\b"
)
_VAZIOS = {"", "0", "-1"}
_SIM = {"sim", "s", "true", "verdadeiro", "yes", "1", "on", "x", "marcar", "concordo"}


@dataclass
class Campo:
    """Campo de um formulário do SIGAA (um ``name``; rádios/caixas agrupados)."""

    rotulo: str
    nome: str
    tipo: str  # texto, area, selecao, multipla, radio, caixas, marcar, arquivo
    obrigatorio: bool = False
    #: (valor, texto) das opções; em ``marcar``, o valor enviado quando marcado.
    opcoes: list[tuple[str, str]] = field(default_factory=list)
    secao: str | None = None
    preenchido: bool = False

    @property
    def sensivel(self) -> bool:
        return bool(_SENSIVEL_RE.search(normalizar(self.rotulo)))

    def publico(self) -> dict[str, Any]:
        """Estrutura para o usuário: nunca o valor atual (pode ser dado pessoal)."""
        out: dict[str, Any] = {"rotulo": self.rotulo, "tipo": self.tipo}
        out["obrigatorio"] = self.obrigatorio
        if self.secao:
            out["secao"] = self.secao
        if self.opcoes and self.tipo != "marcar" and not self.sensivel:
            out["opcoes"] = [t for _, t in self.opcoes]
        out["ja_preenchido_no_sigaa"] = self.preenchido
        return out


def _limpar_rotulo(texto: str) -> str:
    texto = re.sub(r"\s+([,.;:)])", r"\1", clean(texto))
    return re.sub(r"[\s:*]+$", "", texto).strip()


def _marcado_obrigatorio(no: Tag | None) -> bool:
    if no is None:
        return False
    if {"obrigatorio", "required"} & set(no.get("class") or []):
        return True
    return no.select_one(".required, .obrigatorio") is not None


def _tem_controle(no: Tag) -> bool:
    return any((c.get("type") or "").lower() not in ("hidden",) for c in no.find_all(_CONTROLES))


def _texto_sem(no: Tag, excluir: Tag) -> str:
    """Texto de ``no`` sem o texto de ``excluir`` (ex.: a tabela de opções de um rádio)."""
    partes = []
    for s in no.find_all(string=True):
        if isinstance(s, NavigableString) and excluir not in s.parents:
            if s.parent is not None and s.parent.name in ("script", "style"):
                continue
            partes.append(str(s))
    return clean(" ".join(partes))


def _celula_da_linha(el: Tag) -> Tag | None:
    """Célula (``td``/``th`` filho direto de um ``tr``) que contém ``el``."""
    for p in el.parents:
        if p.name in ("td", "th") and p.parent is not None and p.parent.name == "tr":
            return p
    return None


def _rotulo_controle(el: Tag, inicio: Tag, form: Tag, grupo: bool) -> tuple[str, bool]:
    """Rótulo e obrigatoriedade de um controle, pela ordem: pergunta do questionário
    (``rich:dataTable`` ``dataTableQuestionario``), ``label for``, ``th`` anterior na linha,
    outras células da linha, cabeçalho de ``rich:panel``, linha anterior sem controles,
    texto do contêiner, ``title`` e o fim do ``name``."""
    tab_q = el.find_parent("table", id=re.compile(r"dataTableQuestionario$"))
    if tab_q is not None:
        for p in el.parents:
            if p.name == "td" and p.find_parent("table") is tab_q:
                b = p.find("b")
                if b is not None and (t := _limpar_rotulo(b.get_text(" "))):
                    return t, _marcado_obrigatorio(p)
                break
    if not grupo and el.get("id"):
        lab = form.find("label", attrs={"for": el["id"]})
        if lab is not None and (t := _limpar_rotulo(lab.get_text(" "))):
            return t, _marcado_obrigatorio(lab) or _marcado_obrigatorio(lab.parent)
    painel = inicio.find_parent("div", class_=re.compile(r"^(rich-panel|dr-pnl)$"))
    if painel is not None:
        cab = painel.find(class_=re.compile(r"rich-panel-header|dr-pnl-h"))
        if cab is not None and (t := _limpar_rotulo(cab.get_text(" "))):
            return t, False
    celula = _celula_da_linha(inicio)
    if celula is not None:
        tr = celula.parent
        for irmao in celula.find_previous_siblings(["th", "td"]):
            if irmao.name == "th" and (t := _limpar_rotulo(irmao.get_text(" "))):
                return t, _marcado_obrigatorio(irmao)
        if celula.name == "th" and (t := _limpar_rotulo(_texto_sem(celula, inicio))):
            return t, _marcado_obrigatorio(celula)
        outras = [c for c in tr.find_all(["td", "th"], recursive=False) if not _tem_controle(c)]
        texto = _limpar_rotulo(" ".join(c.get_text(" ") for c in outras))
        if texto and len(texto) <= 200:
            return texto, any(_marcado_obrigatorio(c) for c in outras)
        ant = tr.find_previous_sibling("tr")
        while ant is not None and not clean(ant.get_text(" ")) and not _tem_controle(ant):
            ant = ant.find_previous_sibling("tr")
        if ant is not None and not _tem_controle(ant):
            texto = _limpar_rotulo(ant.get_text(" "))
            if texto and len(texto) <= 200:
                return texto, _marcado_obrigatorio(ant)
    pai = inicio.parent
    for _ in range(3):
        if pai is None or pai.name in ("form", "body", "tr", "table"):
            break
        texto = _limpar_rotulo(_texto_sem(pai, inicio))
        if texto and len(texto) <= 200:
            return texto, _marcado_obrigatorio(pai)
        pai = pai.parent
    if t := clean(el.get("title")):
        return t, False
    return re.split(r"[:]", el.get("name") or "")[-1], False


def _rotulo_opcao(form: Tag, inp: Tag) -> str:
    if inp.get("id"):
        lab = form.find("label", attrs={"for": inp["id"]})
        if lab is not None:
            return clean(lab.get_text(" "))
    irmao = inp.next_sibling
    return clean(str(irmao)) if isinstance(irmao, NavigableString) else ""


def _opcoes_select(sel: Tag) -> list[tuple[str, str]]:
    """Opções reais (sem "-- SELECIONE --"); "Nenhum"/0 fica (ex.: conforto familiar)."""
    out = []
    for o in sel.find_all("option"):
        texto = clean(o.get_text(" "))
        if texto.startswith("-") or "selecione" in normalizar(texto):
            continue
        out.append((o.get("value", texto), texto))
    return out


def _secao(el: Tag, form: Tag) -> str | None:
    sub = el.find_previous("td", class_="subFormulario")
    if sub is not None and form in sub.parents:
        return _limpar_rotulo(sub.get_text(" ")) or None
    return None


def ler_campos(form: Tag) -> list[Campo]:
    """Campos preenchíveis de um formulário (sem ocultos, botões, senha e a caixa "Confirme
    Seus Dados"), com rótulo, tipo, opções e se o SIGAA já trouxe valor."""
    grupos: dict[str, list[Tag]] = {}
    for el in form.find_all(_CONTROLES):
        nome = el.get("name")
        if not nome or el.has_attr("disabled") or el.has_attr("readonly"):
            continue
        tipo_html = (el.get("type") or "text").lower() if el.name == "input" else el.name
        if tipo_html in _IGNORADOS or el.find_parent("table", class_="confirmacao") is not None:
            continue
        grupos.setdefault(nome, []).append(el)
    campos: list[Campo] = []
    for nome, els in grupos.items():
        el = els[0]
        tipo_html = (el.get("type") or "text").lower() if el.name == "input" else el.name
        opcoes: list[tuple[str, str]] = []
        preenchido = False
        if el.name == "select":
            tipo = "multipla" if el.has_attr("multiple") else "selecao"
            opcoes = _opcoes_select(el)
            sel = [o for o in el.find_all("option") if o.has_attr("selected")]
            preenchido = any(o.get("value", "") not in _VAZIOS for o in sel)
        elif el.name == "textarea":
            tipo, preenchido = "area", bool(jsf.texto_textarea(el).strip())
        elif tipo_html == "file":
            tipo = "arquivo"
        elif tipo_html in ("radio", "checkbox"):
            caixa_tabela = el.find_parent("table", id=nome)
            grupo = tipo_html == "radio" or len(els) > 1 or caixa_tabela is not None
            if tipo_html == "checkbox" and not grupo:
                tipo, opcoes = "marcar", [(el.get("value", "on"), "")]
            else:
                tipo = "radio" if tipo_html == "radio" else "caixas"
                opcoes = [(i.get("value", "on"), _rotulo_opcao(form, i)) for i in els]
            preenchido = any(i.has_attr("checked") for i in els)
        else:
            tipo, preenchido = "texto", bool((el.get("value") or "").strip())
        grupo = tipo in ("radio", "caixas")
        inicio = (el.find_parent("table", id=nome) if grupo else None) or el
        if grupo and inicio is el:
            # opções sem tabela própria: o contêiner comum de todas
            comum = el.parent
            while comum is not None and not all(comum in i.parents for i in els):
                comum = comum.parent
            inicio = comum or el
        rotulo, obrig = _rotulo_controle(el, inicio, form, grupo)
        campos.append(Campo(rotulo, nome, tipo, obrig, opcoes, _secao(el, form), preenchido))
    # rótulos repetidos (ex.: DDD + número sob "Tel. Celular"): acrescenta o fim do id
    contagem: dict[str, int] = {}
    for c in campos:
        contagem[normalizar(c.rotulo)] = contagem.get(normalizar(c.rotulo), 0) + 1
    for c in campos:
        if contagem[normalizar(c.rotulo)] > 1:
            c.rotulo = f"{c.rotulo} ({c.nome.split(':')[-1]})"
    return campos


def _sem_numero(rotulo: str) -> str:
    return re.sub(r"^\s*\d+\s*[.)-]\s*", "", rotulo)


def casar_campo(campos: list[Campo], chave: str) -> tuple[Campo | None, str | None]:
    """Campo cujo rótulo casa com ``chave`` (número da pergunta, ex.: "3", ou texto: igual >
    começa com > contém, sem acentos/maiúsculas). ``(None, problema)`` se ambíguo/inexistente.
    O problema cita só rótulos (nunca valores)."""
    alvo = normalizar(str(chave)).rstrip(" :*")
    if not alvo:
        return None, "Há uma resposta sem nome de campo."
    achados: list[Campo] = []
    if m := re.fullmatch(r"(\d+)\s*[.)]?", alvo):
        rx = re.compile(rf"^{m.group(1)}\s*[.)-]")
        achados = [c for c in campos if rx.match(normalizar(c.rotulo))]
    else:
        for criterio in (
            lambda t: t == alvo,
            lambda t: t.startswith(alvo),
            lambda t: alvo in t,
        ):
            achados = [
                c
                for c in campos
                if criterio(normalizar(_sem_numero(c.rotulo))) or criterio(normalizar(c.rotulo))
            ]
            if achados:
                break
    if len(achados) == 1:
        return achados[0], None
    if len(achados) > 1:
        nomes = "; ".join(c.rotulo for c in achados[:8])
        return None, f"'{chave}' corresponde a vários campos: {nomes}."
    return None, f"Campo desconhecido: '{chave}' (não existe neste formulário do SIGAA)."


def _opcao(campo: Campo, valor: Any) -> tuple[str | None, str | None]:
    """Valor da opção escolhida (pelo texto; igual > começa com > contém; ou pelo valor)."""
    if isinstance(valor, bool):
        valor = "Sim" if valor else "Não"
    bruto = str(valor).strip()
    alvo = normalizar(bruto)
    for criterio in (
        lambda t: t == alvo,
        lambda t: t.startswith(alvo),
        lambda t: alvo in t,
    ):
        achadas = [(v, t) for v, t in campo.opcoes if alvo and criterio(normalizar(t))]
        if len(achadas) == 1:
            return achadas[0][0], None
        if len(achadas) > 1:
            return None, (
                f"A resposta de '{campo.rotulo}' casa com várias opções: "
                + "; ".join(t for _, t in achadas[:8])
                + "."
            )
    if por_valor := [v for v, _ in campo.opcoes if v == bruto]:
        return por_valor[0], None
    opcoes = "" if campo.sensivel else " Opções: " + "; ".join(t for _, t in campo.opcoes[:20])
    return None, f"A resposta de '{campo.rotulo}' não corresponde a nenhuma opção.{opcoes}"


def _verdadeiro(valor: Any) -> bool:
    if isinstance(valor, bool):
        return valor
    return normalizar(str(valor)) in _SIM


def preencher(data: dict[str, Any], campos: list[Campo], respostas: dict[str, Any]) -> list[str]:
    """Aplica ``respostas`` (rótulo -> valor) sobre ``data`` (campos do formulário como o
    navegador enviaria); devolve os problemas (campo desconhecido, opção inexistente...)."""
    problemas: list[str] = []
    for chave, valor in respostas.items():
        campo, prob = casar_campo(campos, chave)
        if campo is None:
            problemas.append(prob or "")
            continue
        if campo.tipo == "arquivo":
            problemas.append(f"'{campo.rotulo}' é um anexo: informe o arquivo em 'documentos'.")
        elif campo.tipo in ("texto", "area"):
            if isinstance(valor, list | dict):
                problemas.append(f"A resposta de '{campo.rotulo}' deve ser um texto.")
            else:
                data[campo.nome] = "" if valor is None else str(valor)
        elif campo.tipo in ("selecao", "radio"):
            v, prob = _opcao(campo, valor)
            if prob:
                problemas.append(prob)
            else:
                data[campo.nome] = v
        elif campo.tipo in ("multipla", "caixas"):
            itens = valor if isinstance(valor, list) else re.split(r"[;\n]", str(valor or ""))
            escolhidos = []
            for item in (i for i in itens if str(i).strip()):
                v, prob = _opcao(campo, item)
                if prob:
                    problemas.append(prob)
                else:
                    escolhidos.append(v)
            if escolhidos:
                data[campo.nome] = escolhidos
            else:
                data.pop(campo.nome, None)
        elif campo.tipo == "marcar":
            if _verdadeiro(valor):
                data[campo.nome] = campo.opcoes[0][0] if campo.opcoes else "on"
            else:
                data.pop(campo.nome, None)
    return problemas


def faltando(campos: list[Campo], data: dict[str, Any]) -> list[str]:
    """Rótulos obrigatórios sem valor no que será enviado (anexos ficam de fora)."""
    out = []
    for c in campos:
        if not c.obrigatorio or c.tipo == "arquivo":
            continue
        v = data.get(c.nome)
        if v is None or (isinstance(v, str) and v.strip() in _VAZIOS) or v == []:
            out.append(c.rotulo)
    return out


def _form_com_botao(soup: BeautifulSoup, padrao: str) -> tuple[Tag, Tag] | None:
    """(formulário, botão submit) do 1º formulário com um botão cujo texto casa com
    ``padrao``."""
    for form in soup.find_all("form"):
        if (b := jsf.botao_por_valor(form, padrao)) is not None:
            return form, b
    return None


def _envio(pagina: httpx.Response, form: Tag, data: dict[str, Any], botao: Tag | None):
    d = dict(data)
    if botao is not None:
        d[botao["name"]] = botao.get("value", "")
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=d)


def _multipart(form: Tag) -> bool:
    return "multipart" in (form.get("enctype") or "").lower()


def _arquivos(form: Tag, anexos: dict[str, ArquivoUpload] | None = None) -> dict[str, Any] | None:
    """``files`` do POST: anexos informados + partes vazias para os demais campos de arquivo
    (como o navegador envia um formulário multipart); ``None`` se o formulário não for
    multipart e não houver anexos."""
    anexos = anexos or {}
    if not _multipart(form) and not anexos:
        return None
    files: dict[str, Any] = {}
    for inp in form.find_all("input", attrs={"type": "file"}):
        if nome := inp.get("name"):
            files[nome] = ("", b"", "application/octet-stream")
    for nome, up in anexos.items():
        files[nome] = (up.nome, up.conteudo, up.mime)
    return files


# --------------------------------------------------------------------------- navegação comum


async def _abrir_item(nav: Navegador, texto: str) -> httpx.Response:
    """Portal -> item do menu Bolsas (GET + POST ``jsfcljs``). Só telas iniciais, que pelos
    fontes públicos não gravam nada."""
    portal = await nav.portal()
    soup = soup_of(portal.text)
    link = jsf.link_na_secao(soup, "Bolsas", texto, somente_jsf=True) or jsf.find_link(soup, texto)
    if link is None:
        raise SigaaError(f"Item '{texto}' não encontrado no menu Bolsas do portal.")
    return await nav.clicar_link(portal, link)


def _voltou_ao_portal(html: str) -> list[str] | None:
    """Mensagens do SIGAA se a resposta for o portal (o item recusou abrir: fora do período,
    sem bolsa...); ``None`` se for uma página interna."""
    if bolsas.eh_portal(html):
        return bolsas.mensagens(html) or ["O SIGAA voltou ao portal sem abrir a tela."]
    return None


def _erros_pagina(html: str) -> list[str]:
    return parsers.mensagens_por_tipo(html)["erros"]


def _mascarar_cpf(texto: str) -> str:
    def masc(m: re.Match[str]) -> str:
        d = re.sub(r"\D", "", m.group(0))
        return "***.***.***-" + d[-2:]

    return re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", masc, texto)


def _previa_respostas(respostas: Any) -> Any:
    """Cópia das respostas do usuário para a prévia (CPFs mascarados)."""
    if isinstance(respostas, dict):
        return {k: _previa_respostas(v) for k, v in respostas.items()}
    if isinstance(respostas, list):
        return [_previa_respostas(v) for v in respostas]
    if isinstance(respostas, str):
        return _mascarar_cpf(respostas)
    return respostas


def _preparar_anexos(
    documentos: dict[str, str] | list[str] | None, extensoes: tuple[str, ...] | None
) -> tuple[list[tuple[str | None, ArquivoUpload]], list[str]]:
    """Valida os arquivos locais ANTES de acessar o SIGAA (``uploads.preparar_upload``).

    ``documentos``: ``{tipo de documento: caminho}`` ou lista de caminhos."""
    itens: list[tuple[str | None, str]]
    if documentos is None:
        itens = []
    elif isinstance(documentos, dict):
        itens = [(str(k), str(v)) for k, v in documentos.items()]
    elif isinstance(documentos, list):
        itens = [(None, str(v)) for v in documentos]
    else:
        return [], ["'documentos' deve ser um objeto {tipo de documento: caminho} ou lista."]
    out: list[tuple[str | None, ArquivoUpload]] = []
    problemas: list[str] = []
    for tipo, caminho in itens:
        try:
            up = preparar_upload(caminho)
        except SigaaError as e:
            problemas.append(f"Arquivo recusado: {e}")
            continue
        ext = up.nome.rsplit(".", 1)[-1].lower() if "." in up.nome else ""
        if extensoes and ext not in extensoes:
            problemas.append(
                f"O SIGAA só aceita anexos {', '.join(extensoes)} nesta tela: '{up.nome}'."
            )
        if not up.tamanho:
            problemas.append(f"O arquivo '{up.nome}' está vazio.")
        out.append((tipo, up))
    return out, problemas


def _resumo_anexos(anexos: list[tuple[str | None, ArquivoUpload]]) -> list[dict[str, Any]]:
    return [{"tipo": tipo, "arquivo": up.nome, "tamanho_bytes": up.tamanho} for tipo, up in anexos]


def _parametros_anexos(anexos: list[tuple[str | None, ArquivoUpload]]) -> list[list[Any]]:
    return [[tipo, str(up.caminho), up.sha256] for tipo, up in anexos]


# --------------------------------------------------------------------------- Declaração de bolsista


@dataclass
class TermoBolsista:
    titulo: str
    texto: str
    form_id: str
    botao: tuple[str, str]
    confirmacao: list[Any]


#: Marca de quebra de linha (``<br>``) no texto do termo.
_QUEBRA = "\u2028"


def _anonimizar_termo(corpo: Tag) -> str:
    """Texto do termo sem nome, matrícula e CPF do estudante (vêm em ``<b>`` logo depois de
    "discente:", "matrícula n°" e "CPF nº")."""
    corpo = BeautifulSoup(str(corpo), "lxml")
    for b in corpo.find_all("b"):
        anterior = b.find_previous(string=True)
        while anterior is not None and not clean(str(anterior)):
            anterior = anterior.find_previous(string=True)
        ctx = normalizar(str(anterior or ""))[-40:]
        if re.search(r"cpf\s*(n\S*)?\s*$", ctx):
            b.string = "[seu CPF]"
        elif re.search(r"matricula\s*(n\S*)?\s*$", ctx):
            b.string = "[sua matrícula]"
        elif re.search(r"(discente|eu)\s*[:,]?\s*$", ctx):
            b.string = "[seu nome]"
    for br in corpo.find_all(["br", "center", "p"]):
        br.insert_before(_QUEBRA)
    linhas = [
        re.sub(r"\s+([,.;:)])", r"\1", clean(li)) for li in corpo.get_text(" ").split(_QUEBRA)
    ]
    texto = "\n".join(li for li in linhas if li)
    texto = parsers.anonimizar(texto)
    return re.sub(r"\b\d{9,}\b", "[número omitido]", texto)


def parse_termo_bolsista(html: str) -> TermoBolsista:
    """'Declaração de Bolsista > Assinar Declaração': termo (``th.tituloDecl`` +
    ``td.corpoDecl``), "Confirme Seus Dados" e o botão "Confirmar"."""
    soup = soup_of(html)
    corpo = soup.select_one("td.corpoDecl")
    if corpo is None or (form := corpo.find_parent("form")) is None:
        msgs = bolsas.mensagens(soup)
        raise SigaaError(
            "Tela de assinatura da declaração não encontrada"
            + (f": {' | '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
        )
    titulo_no = soup.select_one("th.tituloDecl")
    titulo = clean(titulo_no.get_text(" ")) if titulo_no is not None else "Declaração"
    botao = jsf.botao_por_valor(form, r"^\s*(confirmar|assinar)")
    if botao is None:
        raise SigaaError("Botão 'Confirmar' da declaração não encontrado (o SIGAA mudou?).")
    return TermoBolsista(
        titulo=titulo,
        texto=_anonimizar_termo(corpo),
        form_id=form.get("id") or form.get("name") or "",
        botao=(botao["name"], botao.get("value", "")),
        confirmacao=_campos_confirmacao(form),
    )


# --------------------------------------------------------------------------- Bolsa auxílio


@dataclass
class TelaSolicitacaoAuxilio:
    """Tela inicial "Solicitação de Bolsa Auxílio" (período, tipo, termo)."""

    periodos_inscricao: list[dict[str, str]]
    instrucoes: str | None
    ano_periodo: str | None
    tipos: list[tuple[str, str]]
    termo: str | None
    sem_calendario: str | None
    campo_tipo: str | None
    campo_termo: str | None


def parse_tela_auxilio(html: str) -> TelaSolicitacaoAuxilio:
    """``form#formAviso``: tabela "PERÍODOS DE INSCRIÇÃO", ``select`` de ano/período e de tipo,
    caixa do termo (``idTermoConcordancia``) e "Continuar >>>"."""
    soup = soup_of(html)
    form = soup.find("form", id="formAviso") or soup.find(
        "form", attrs={"id": re.compile("aviso", re.IGNORECASE)}
    )
    if form is None:
        raise SigaaError("Tela de solicitação de bolsa auxílio não encontrada (layout mudou?).")
    periodos: list[dict[str, str]] = []
    for t in form.select("table.listagem"):
        if "inscri" in normalizar(t.find("caption").get_text() if t.find("caption") else ""):
            periodos = [li.campos for li in parsers.ler_tabela(t)[0]]
    desc = form.select_one("div.descricaoOperacao")
    instrucoes = parsers.clean_multiline(desc) if desc is not None else None
    sem_cal = next(
        (
            clean(d.get_text(" "))
            for d in form.find_all("div")
            if "ainda nao foram cadastrados periodos" in normalizar(d.get_text(" "))
        ),
        None,
    )
    campos = ler_campos(form)
    ano = next((c for c in campos if "ano" in normalizar(c.rotulo)), None)
    tipo = next((c for c in campos if "tipo" in normalizar(c.rotulo)), None)
    termo = next((c for c in campos if c.tipo == "marcar"), None)
    ano_texto = None
    if ano is not None:
        sel = form.find("select", attrs={"name": ano.nome})
        opt = sel.find("option", selected=True) or sel.find("option") if sel else None
        ano_texto = clean(opt.get_text(" ")) if opt is not None else None
    return TelaSolicitacaoAuxilio(
        periodos_inscricao=periodos,
        instrucoes=instrucoes,
        ano_periodo=ano_texto,
        tipos=[o for o in (tipo.opcoes if tipo else []) if o[0] not in _VAZIOS],
        termo=termo.rotulo if termo else None,
        sem_calendario=sem_cal,
        campo_tipo=tipo.nome if tipo else None,
        campo_termo=termo.nome if termo else None,
    )


def janela_inscricao(linha: dict[str, str]) -> tuple[datetime | None, datetime | None]:
    """Início e fim (inclusive) de uma linha de "PERÍODOS DE INSCRIÇÃO"."""
    campos = {normalizar(k): v for k, v in linha.items()}
    ini = parsers.data_hora(next((v for k, v in campos.items() if k.startswith("inicio")), None))
    fim = parsers.data_hora(next((v for k, v in campos.items() if k.startswith("fim")), None))
    hora = next((v for k, v in campos.items() if k.startswith("hora")), "") or ""
    if fim is not None:
        if (m := re.fullmatch(r"(\d{1,2}):(\d{2})", hora.strip())) and hora.strip() != "00:00":
            fim = fim.replace(hour=int(m.group(1)), minute=int(m.group(2)))
        else:
            fim = fim.replace(hour=23, minute=59)
    return ini, fim


def tipo_da_linha(linha: dict[str, str]) -> str:
    """Tipo da bolsa de uma linha de "PERÍODOS DE INSCRIÇÃO"."""
    return next((v for k, v in linha.items() if normalizar(k).startswith("tipo")), "")


def _escolher(opcoes: list[tuple[str, str]], texto: str) -> list[tuple[str, str]]:
    alvo = normalizar(texto)
    for criterio in (
        lambda t: t == alvo,
        lambda t: t.startswith(alvo),
        lambda t: alvo in t,
    ):
        achadas = [o for o in opcoes if alvo and criterio(normalizar(o[1]))]
        if achadas:
            return achadas
    return []


def problemas_tipo(
    tela: TelaSolicitacaoAuxilio, tipo: str, agora: datetime | None = None
) -> tuple[tuple[str, str] | None, list[str]]:
    """Tipo escolhido e problemas (sem calendário, tipo inexistente, fora do período)."""
    if tela.sem_calendario:
        return None, [f"Fora do período: {tela.sem_calendario}"]
    achadas = _escolher(tela.tipos, tipo)
    if not achadas:
        disp = "; ".join(t for _, t in tela.tipos) or "nenhum"
        return None, [f"Tipo de bolsa '{tipo}' não disponível agora. Tipos abertos: {disp}."]
    if len(achadas) > 1:
        return None, [f"'{tipo}' casa com vários tipos: {'; '.join(t for _, t in achadas)}."]
    escolhido = achadas[0]
    agora = agora or datetime.now(parsers.FUSO_SIGAA)
    janelas = [
        janela_inscricao(li)
        for li in tela.periodos_inscricao
        if normalizar(tipo_da_linha(li)) == normalizar(escolhido[1])
    ]
    if janelas and not any(
        (ini is None or ini <= agora) and (fim is None or agora <= fim) for ini, fim in janelas
    ):
        datas = "; ".join(
            f"{parsers.formatar_data_hora(i) or '?'} a {parsers.formatar_data_hora(f) or '?'}"
            for i, f in janelas
        )
        return escolhido, [f"Fora do período de inscrição de '{escolhido[1]}' ({datas})."]
    return escolhido, []


@dataclass
class FormularioAuxilio:
    """Formulário do auxílio (2ª etapa): campos, tipos de documento e botões."""

    campos: list[Campo]
    tipos_documento: list[tuple[str, str]]
    campo_tipo_documento: str | None
    campo_arquivo: str | None
    botao_anexar: tuple[str, str] | None
    botao_enviar: tuple[str, str] | None
    tipo_bolsa: str | None


def _botao_nome(form: Tag, sufixo: str, padrao: str) -> Tag | None:
    for b in form.find_all("input", attrs={"type": "submit"}):
        if (b.get("name") or "").split(":")[-1] == sufixo:
            return b
    return jsf.botao_por_valor(form, padrao)


def parse_formulario_auxilio(html: str) -> FormularioAuxilio:
    """``form#form`` (multipart) de ``/sae/BolsaAuxilio/form.jsf``. Os dados pessoais
    exibidos no topo (matrícula, CPF, endereço...) são só texto e não são lidos."""
    soup = soup_of(html)
    form = next(
        (f for f in soup.find_all("form") if _botao_nome(f, "cadastrar", r"cadastrar|renovar")),
        None,
    )
    if form is None:
        msgs = bolsas.mensagens(soup)
        raise SigaaError(
            "Formulário da bolsa auxílio não encontrado"
            + (f": {' | '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
        )
    campos = ler_campos(form)
    arquivo = next((c for c in campos if c.tipo == "arquivo"), None)
    tipo_doc = None
    if arquivo is not None:
        tab = form.find("input", attrs={"name": arquivo.nome}).find_parent("table")
        nomes = {s.get("name") for s in tab.find_all("select")} if tab is not None else set()
        tipo_doc = next((c for c in campos if c.nome in nomes), None)
    anexar = jsf.botao_por_valor(form, r"anexar")
    enviar = _botao_nome(form, "cadastrar", r"cadastrar|renovar|solicitar|confirmar")
    tipo_bolsa = None
    for th in form.find_all("th"):
        if "tipo da bolsa" in normalizar(th.get_text(" ")):
            td = th.find_next_sibling("td")
            tipo_bolsa = clean(td.get_text(" ")) if td is not None else None
            break
    preench = [c for c in campos if c not in (arquivo, tipo_doc)]
    return FormularioAuxilio(
        campos=preench,
        tipos_documento=tipo_doc.opcoes if tipo_doc else [],
        campo_tipo_documento=tipo_doc.nome if tipo_doc else None,
        campo_arquivo=arquivo.nome if arquivo else None,
        botao_anexar=(anexar["name"], anexar.get("value", "")) if anexar is not None else None,
        botao_enviar=(enviar["name"], enviar.get("value", "")) if enviar is not None else None,
        tipo_bolsa=tipo_bolsa,
    )


def problemas_formulario_auxilio(
    f: FormularioAuxilio,
    data: dict[str, Any],
    respostas: dict[str, Any],
    anexos: list[tuple[str | None, ArquivoUpload]],
) -> list[str]:
    problemas = preencher(data, f.campos, respostas)
    if falta := faltando(f.campos, data):
        problemas.append("Campos obrigatórios sem resposta: " + "; ".join(falta) + ".")
    if anexos and (f.campo_arquivo is None or f.botao_anexar is None):
        problemas.append("Este formulário do SIGAA não pede documentos; remova 'documentos'.")
    for tipo, up in anexos:
        if tipo is None:
            problemas.append(f"Informe o tipo de documento de '{up.nome}' ({{tipo: caminho}}).")
        elif f.tipos_documento and len(_escolher(f.tipos_documento, tipo)) != 1:
            disp = "; ".join(t for _, t in f.tipos_documento)
            problemas.append(f"Tipo de documento '{tipo}' inválido ou ambíguo. Opções: {disp}.")
    if f.botao_enviar is None:
        problemas.append("Botão de envio do formulário não encontrado (o SIGAA mudou?).")
    return problemas


def resultado_auxilio(html: str) -> dict[str, Any]:
    """Depois de "Cadastrar": comprovante ("Número do Comprovante") = registrado."""
    res = parsers.resultado_operacao(html)
    texto = normalizar(soup_of(html).get_text(" "))
    if res["confirmado"] is None and "numero do comprovante" in texto:
        res["confirmado"] = True
        res["mensagens"] = res["mensagens"] or ["Comprovante de solicitação emitido pelo SIGAA."]
    return res


async def _anexar_e_enviar_auxilio(
    nav: Navegador,
    pagina: httpx.Response,
    data: dict[str, Any],
    anexos: list[tuple[str | None, ArquivoUpload]],
) -> dict[str, Any]:
    """Anexa cada documento ("Anexar Arquivo": guarda o arquivo na sessão da solicitação) e
    envia o formulário ("Cadastrar"). Recusa de anexo = nada enviado."""
    atual = pagina
    for tipo, up in anexos:
        soup = soup_of(atual.text)
        f = parse_formulario_auxilio(atual.text)
        form = next(fm for fm in soup.find_all("form") if fm.find(attrs={"name": f.campo_arquivo}))
        dados = {**jsf.form_fields(form), **data}
        valor_tipo = _escolher(f.tipos_documento, tipo or "")[0][0] if f.tipos_documento else ""
        if f.campo_tipo_documento:
            dados[f.campo_tipo_documento] = valor_tipo
        botao = form.find("input", attrs={"name": f.botao_anexar[0]}) if f.botao_anexar else None
        sub = _envio(atual, form, dados, botao)
        resp = await nav.enviar(sub, files=_arquivos(form, {f.campo_arquivo: up}))
        if erros := _erros_pagina(resp.text):
            return {
                "erro": "O SIGAA recusou o anexo; a solicitação NÃO foi enviada: "
                + " | ".join(erros),
                "confirmado": False,
            }
        atual = resp
    soup = soup_of(atual.text)
    f = parse_formulario_auxilio(atual.text)
    form = next(fm for fm in soup.find_all("form") if fm.find(attrs={"name": f.botao_enviar[0]}))
    dados = {**jsf.form_fields(form), **data}
    botao = form.find("input", attrs={"name": f.botao_enviar[0]})
    resp = await nav.enviar(_envio(atual, form, dados, botao), files=_arquivos(form))
    return resultado_auxilio(resp.text)


# --------------------------------------------------------------------------- Desbloqueio do RU


@dataclass
class FormularioDesbloqueio:
    periodo: str | None
    bolsas: list[str]
    campos: list[Campo]
    campo_inicio: str | None
    campo_fim: str | None
    campo_justificativa: str | None
    campo_arquivo: str | None
    link_anexar: Tag | None
    botao_enviar: tuple[str, str] | None


def parse_formulario_desbloqueio(html: str) -> FormularioDesbloqueio:
    """``/sae/desbloqueioAcessoRU/form.jsf`` (``form#form`` multipart): "Período de
    Referência", bolsas do discente, "Solicitação de Desbloqueio" (``dataInicio`` a
    ``dataFim``), "Justificativa", "Documento" + ícone "Anexar Documento" e o botão de
    cadastro (``submeter``)."""
    soup = soup_of(html)
    form = next(
        (f for f in soup.find_all("form") if f.find(attrs={"name": re.compile(r"dataInicio")})),
        None,
    )
    if form is None:
        msgs = bolsas.mensagens(soup)
        raise SigaaError(
            "Formulário de desbloqueio do RU não encontrado"
            + (f": {' | '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
        )
    campos = ler_campos(form)

    def nome(rx: str) -> str | None:
        return next(
            (c.nome for c in campos if re.search(rx, c.nome.split(":")[-1], re.IGNORECASE)), None
        )

    periodo = None
    sel = next(
        (
            form.find("select", attrs={"name": c.nome})
            for c in campos
            if "periodo" in normalizar(c.rotulo)
        ),
        None,
    )
    if sel is not None:
        opt = sel.find("option", selected=True)
        if opt is not None and opt.get("value") not in _VAZIOS:
            periodo = clean(opt.get_text(" "))
    lista_bolsas = []
    for th in form.find_all("th"):
        if normalizar(th.get_text(" ")).startswith("bolsa"):
            td = th.find_next_sibling("td")
            if td is not None and (t := clean(td.get_text(" "))):
                lista_bolsas.append(t)
    link = next(
        (a for a in form.find_all("a") if re.search(r"anexar", jsf.titulo_link(a), re.IGNORECASE)),
        None,
    )
    enviar = _botao_nome(form, "submeter", r"cadastrar|solicitar|confirmar|enviar")
    arquivo = next((c.nome for c in campos if c.tipo == "arquivo"), None)
    justificativa = next((c.nome for c in campos if c.tipo == "area"), None)
    return FormularioDesbloqueio(
        periodo=periodo,
        bolsas=lista_bolsas,
        campos=campos,
        campo_inicio=nome(r"datainicio"),
        campo_fim=nome(r"datafim"),
        campo_justificativa=justificativa,
        campo_arquivo=arquivo,
        link_anexar=link,
        botao_enviar=(enviar["name"], enviar.get("value", "")) if enviar is not None else None,
    )


def resultado_desbloqueio(html: str) -> dict[str, Any]:
    """Depois de cadastrar, o SIGAA abre "Acompanhar Solicitação": uma linha na tabela de
    solicitações = registrado."""
    res = parsers.resultado_operacao(html)
    if res["confirmado"] is None:
        try:
            consulta = bolsas.parse_consulta(html, "desbloqueio")
        except SigaaError:
            return res
        if any("solicita" in normalizar(t.titulo) and t.linhas for t in consulta.tabelas):
            res["confirmado"] = True
            res["mensagens"] = res["mensagens"] or ["Solicitação listada em Acompanhar."]
    return res


# --------------------------------------------------------------------------- Renovação


@dataclass
class BolsaRenovavel:
    ano_periodo: str | None
    tipo: str | None
    situacao: str | None
    link: Tag | None

    def descricao(self) -> str:
        return " - ".join(p for p in (self.ano_periodo, self.tipo, self.situacao) if p)


def parse_bolsas_renovaveis(html: str) -> list[BolsaRenovavel]:
    """``renovar_bolsa.jsf``: ``table.listagem`` "Bolsas Passíveis de Renovação" (Ano Período,
    Tipo Bolsa, Situação + ícones). Só o ícone "Solicitar Renovação da Bolsa" é guardado: o
    "Não Solicitar Renovação" (encerra a bolsa) nunca é usado."""
    soup = soup_of(html)
    tabela = next(
        (t for t in soup.select("table.listagem") if "renova" in normalizar(t.get_text(" ")[:200])),
        None,
    )
    if tabela is None:
        raise SigaaError("Lista de bolsas passíveis de renovação não encontrada (layout mudou?).")
    linhas, _ = parsers.ler_tabela(tabela)
    out = []
    for li in linhas:
        campos = {normalizar(k): v for k, v in li.campos.items()}
        link = jsf.find_link_por_titulo(li.tr, r"^\s*solicitar renova", somente_jsf=True)
        if link is not None and _PROIBIDOS.search(jsf.titulo_link(link)):
            link = None
        out.append(
            BolsaRenovavel(
                ano_periodo=next((v for k, v in campos.items() if k.startswith("ano")), None),
                tipo=next((v for k, v in campos.items() if k.startswith("tipo")), None),
                situacao=next((v for k, v in campos.items() if k.startswith("situa")), None),
                link=link,
            )
        )
    return out


def escolher_bolsa(
    itens: list[BolsaRenovavel], alvo: str
) -> tuple[BolsaRenovavel | None, str | None]:
    palavras = normalizar(alvo).split()
    achadas = [
        b for b in itens if palavras and all(p in normalizar(b.descricao()) for p in palavras)
    ]
    if len(achadas) == 1:
        return achadas[0], None
    disp = "; ".join(b.descricao() for b in itens) or "nenhuma"
    if achadas:
        return None, f"'{alvo}' casa com várias bolsas: {disp}."
    return None, f"Bolsa '{alvo}' não está entre as passíveis de renovação: {disp}."


# --------------------------------------------------------------------------- Cadastro Único

#: Rótulos conhecidos (fontes públicos) das etapas validadas já na prévia.
ROTULOS_PERFIL = ["Descrição Pessoal", "Áreas de Interesse", "Currículo Lattes"]
ROTULOS_ENDERECO = [
    "O Endereço da Família e Contatos são diferentes do apresentado acima?",
    "CEP",
    "Logradouro (tipoLogradouro)",
    "Logradouro (logradouro)",
    "N.°",
    "Bairro",
    "Complemento",
    "UF",
    "Município",
    "Tel. Fixo (telFixoDDD)",
    "Tel. Fixo (telFixoNumero)",
    "Tel. Celular (telCelDDD)",
    "Tel. Celular (telCelNumero)",
    "E-mail",
]
ROTULOS_PARTICIPANTE = [
    "CPF",
    "Nome",
    "Ocupação",
    "Valor da Renda Bruta",
    "Sexo",
    "Grau de Parentesco",
]
SECOES_CADASTRO = {
    "periodo": "ano/período da adesão (padrão: o selecionado pelo SIGAA)",
    "perfil": "objeto {rótulo: valor}: " + ", ".join(ROTULOS_PERFIL),
    "endereco": "objeto {rótulo: valor} do endereço da família e contatos",
    "questionario": "objeto {número ou texto da pergunta: resposta} do questionário "
    "socioeconômico (múltipla escolha: lista)",
    "conforto_familiar": "objeto {item: quantidade (Nenhum, 1, 2 ou 3)}",
    "grupo_familiar": "lista de participantes da renda familiar, cada um {rótulo: valor}: "
    + ", ".join(ROTULOS_PARTICIPANTE),
}
ETAPAS_CADASTRO = [
    {
        "etapa": "apresentacao",
        "descricao": "Termo de veracidade das informações + ano/período (o sigaa-mcp marca o "
        "termo; a confirmação do usuário vale como aceite).",
    },
    {
        "etapa": "perfil",
        "descricao": "Descrição Pessoal*, Áreas de Interesse* e Currículo Lattes. ATENÇÃO: o "
        "SIGAA GRAVA o perfil ao avançar desta etapa (antes de concluir a adesão).",
    },
    {
        "etapa": "endereco",
        "descricao": "Se o endereço da família é diferente do do estudante; se for: CEP, "
        "logradouro, número, bairro, complemento, UF, município, telefones e e-mail.",
    },
    {
        "etapa": "questionario",
        "descricao": "Questionário socioeconômico definido pela PRAE (perguntas só aparecem "
        "depois do perfil) e itens do conforto familiar (quantidade de cada item).",
    },
    {
        "etapa": "grupo_familiar",
        "descricao": "Participantes da renda familiar (CPF, nome, ocupação, renda bruta, "
        "sexo, grau de parentesco) e documentos comprobatórios; por fim 'Confirmar "
        "Inscrição'.",
    },
]


def parse_apresentacao(html: str) -> dict[str, Any]:
    """Tela "Cadastro Único de Bolsistas > Apresentação": texto informativo, termo
    (``checkConcorda``), ``select`` de ano/período e "Continuar >>"."""
    soup = soup_of(html)
    form = next(
        (f for f in soup.find_all("form") if f.find(attrs={"name": re.compile("checkConcorda")})),
        None,
    )
    if form is None:
        raise SigaaError("Tela de adesão ao Cadastro Único não encontrada (layout mudou?).")
    campos = ler_campos(form)
    termo = next((c for c in campos if c.tipo == "marcar"), None)
    periodo = next((c for c in campos if c.tipo == "selecao"), None)
    desc = soup.select_one("div.descricaoOperacao")
    selecionado = None
    if periodo is not None:
        sel = form.find("select", attrs={"name": periodo.nome})
        opt = sel.find("option", selected=True) or sel.find("option")
        selecionado = clean(opt.get_text(" ")) if opt is not None else None
    return {
        "texto_informativo": parsers.clean_multiline(desc) if desc is not None else None,
        "termo": termo.rotulo if termo else None,
        "periodos": [t for _, t in (periodo.opcoes if periodo else [])],
        "periodo_selecionado": selecionado,
        "campo_termo": termo.nome if termo else None,
        "campo_periodo": periodo.nome if periodo else None,
    }


def _validar_secao(rotulos: list[str], respostas: Any, secao: str) -> list[str]:
    if respostas is None:
        return []
    if not isinstance(respostas, dict):
        return [f"'{secao}' deve ser um objeto {{rótulo: valor}}."]
    campos = [Campo(r, r, "texto") for r in rotulos]
    return [p for k in respostas if (p := casar_campo(campos, k)[1])]


def validar_respostas_cadastro(respostas: Any) -> list[str]:
    """Problemas detectáveis antes de acessar o SIGAA (seções e rótulos conhecidos)."""
    if not isinstance(respostas, dict):
        return ["'respostas' deve ser um objeto com as seções: " + ", ".join(SECOES_CADASTRO)]
    problemas = [
        f"Seção desconhecida em 'respostas': '{k}'. Use: {', '.join(SECOES_CADASTRO)}."
        for k in respostas
        if k not in SECOES_CADASTRO
    ]
    problemas += _validar_secao(ROTULOS_PERFIL, respostas.get("perfil"), "perfil")
    problemas += _validar_secao(ROTULOS_ENDERECO, respostas.get("endereco"), "endereco")
    for nome in ("questionario", "conforto_familiar"):
        if respostas.get(nome) is not None and not isinstance(respostas[nome], dict):
            problemas.append(f"'{nome}' deve ser um objeto {{pergunta: resposta}}.")
    grupo = respostas.get("grupo_familiar")
    if grupo is not None:
        if not isinstance(grupo, list):
            problemas.append("'grupo_familiar' deve ser uma lista de participantes.")
        else:
            for i, p in enumerate(grupo, 1):
                problemas += [
                    f"Participante {i}: {x}"
                    for x in _validar_secao(ROTULOS_PARTICIPANTE, p, "grupo_familiar")
                ]
                if isinstance(p, dict):
                    cpf = next((v for k, v in p.items() if normalizar(k) == "cpf"), None)
                    if cpf is None:
                        problemas.append(f"Participante {i}: falta o CPF.")
                    elif normalizar_cpf(str(cpf)) is None:
                        problemas.append(f"Participante {i}: CPF inválido.")
    return problemas


def etapa_cadastro(html: str) -> str | None:
    """Etapa do fluxo de adesão mostrada na página (pelos botões/campos)."""
    soup = soup_of(html)
    if soup.find(attrs={"name": re.compile("checkConcorda")}) is not None:
        return "apresentacao"
    for form in soup.find_all("form"):
        if jsf.botao_por_valor(form, r"confirmar inscri") is not None:
            return "grupo_familiar"
        if jsf.botao_por_valor(form, r"gravar perfil") is not None:
            return "perfil"
        if form.find(id=re.compile(r"dataTableQuestionario")) is not None:
            return "questionario"
        if form.find(attrs={"name": re.compile(r"checkMesmaMoradia|endCEP")}) is not None:
            return "endereco"
    return None


async def _avancar(
    nav: Navegador,
    pagina: httpx.Response,
    padrao: str,
    respostas: dict[str, Any] | None,
    anexos: dict[str, ArquivoUpload] | None = None,
    extras: dict[str, Any] | None = None,
) -> tuple[httpx.Response | None, list[str]]:
    """Preenche o formulário da página com ``respostas`` e clica no botão ``padrao``.
    ``(resposta, [])`` ou ``(None, problemas)`` se as respostas não casam (nada enviado)."""
    soup = soup_of(pagina.text)
    achado = _form_com_botao(soup, padrao)
    if achado is None:
        return None, [f"Botão '{padrao}' não encontrado (o layout do SIGAA mudou?)."]
    form, botao = achado
    data = jsf.form_fields(form)
    if extras:
        data.update(extras)
    problemas = preencher(data, ler_campos(form), respostas or {})
    if problemas:
        return None, problemas
    return await nav.enviar(_envio(pagina, form, data, botao), files=_arquivos(form, anexos)), []


def _falha(etapa: str, problemas: list[str], gravou_perfil: bool) -> dict[str, Any]:
    nota = (
        " O perfil (descrição, áreas de interesse, Lattes) já tinha sido gravado pelo SIGAA na "
        "etapa 'perfil'; a adesão NÃO foi concluída."
        if gravou_perfil
        else " Nada foi gravado."
    )
    return {
        "erro": f"Adesão interrompida na etapa '{etapa}': " + " | ".join(problemas) + nota,
        "confirmado": False,
        "etapa": etapa,
    }


async def executar_adesao(
    nav: Navegador,
    pagina: httpx.Response,
    respostas: dict[str, Any],
    anexos: list[tuple[str | None, ArquivoUpload]],
    info: dict[str, Any],
) -> dict[str, Any]:
    """Percorre as etapas da adesão a partir da apresentação. Para antes de "Confirmar
    Inscrição" se alguma resposta não casar com o formulário real."""
    gravou = False
    atual = pagina
    extras: dict[str, Any] = {}
    if info.get("campo_termo"):
        extras[info["campo_termo"]] = "on"
    for _ in range(8):
        etapa = etapa_cadastro(atual.text)
        if etapa == "apresentacao":
            achado = _form_com_botao(soup_of(atual.text), r"continuar")
            if achado is None:
                return _falha(etapa, ["Botão 'Continuar' não encontrado."], gravou)
            form, botao = achado
            data = {**jsf.form_fields(form), **extras}
            per = respostas.get("periodo")
            campo = next((c for c in ler_campos(form) if c.nome == info.get("campo_periodo")), None)
            if per and campo is not None:
                v, prob = _opcao(campo, per)
                if prob:
                    return _falha(etapa, [prob], gravou)
                data[campo.nome] = v
            resp = await nav.enviar(_envio(atual, form, data, botao))
        elif etapa == "perfil":
            resp, probs = await _avancar(nav, atual, r"gravar perfil", respostas.get("perfil"))
            if resp is None:
                return _falha(etapa, probs, gravou)
            gravou = True
        elif etapa == "endereco":
            resp, probs = await _avancar(nav, atual, r"continuar", respostas.get("endereco"))
            if resp is None:
                return _falha(etapa, probs, gravou)
        elif etapa == "questionario":
            resp_q = {**(respostas.get("questionario") or {})}
            resp_q.update(respostas.get("conforto_familiar") or {})
            resp, probs = await _avancar(nav, atual, r"continuar", resp_q)
            if resp is None:
                return _falha(etapa, probs, gravou)
        elif etapa == "grupo_familiar":
            return await _concluir_grupo_familiar(nav, atual, respostas, anexos, gravou)
        else:
            msgs = bolsas.mensagens(atual.text)
            return _falha("desconhecida", msgs or ["Página inesperada do SIGAA."], gravou)
        if etapa_cadastro(resp.text) == etapa:
            erros = _erros_pagina(resp.text) or bolsas.mensagens(resp.text)
            return _falha(etapa, erros or ["O SIGAA não avançou para a próxima etapa."], gravou)
        atual = resp
    return _falha("desconhecida", ["Etapas demais (o fluxo do SIGAA mudou?)."], gravou)


async def _concluir_grupo_familiar(
    nav: Navegador,
    pagina: httpx.Response,
    respostas: dict[str, Any],
    anexos: list[tuple[str | None, ArquivoUpload]],
    gravou: bool,
) -> dict[str, Any]:
    atual = pagina
    for i, participante in enumerate(respostas.get("grupo_familiar") or [], 1):
        resp, probs = await _avancar(nav, atual, r"adicionar participante", participante)
        if resp is None:
            return _falha("grupo_familiar", [f"Participante {i}: {p}" for p in probs], gravou)
        if erros := _erros_pagina(resp.text):
            return _falha("grupo_familiar", [f"Participante {i}: {e}" for e in erros], gravou)
        atual = resp
    for tipo, up in anexos:
        soup = soup_of(atual.text)
        achado = _form_com_botao(soup, r"adicionar documento")
        if achado is None:
            return _falha("grupo_familiar", ["Botão 'Adicionar Documento' não encontrado."], gravou)
        form, _ = achado
        campos = ler_campos(form)
        arquivo = next((c for c in campos if c.tipo == "arquivo"), None)
        if arquivo is None:
            return _falha("grupo_familiar", ["Campo de arquivo não encontrado."], gravou)
        doc = {"Tipo de Documento": tipo or "", "Descrição": up.nome.rsplit(".", 1)[0]}
        comprovacao = next((c for c in campos if "comprova" in normalizar(c.rotulo)), None)
        if comprovacao is not None and any(
            "discente" in normalizar(t) for _, t in comprovacao.opcoes
        ):
            doc[comprovacao.rotulo] = "Discente"
        resp, probs = await _avancar(
            nav, atual, r"adicionar documento", doc, anexos={arquivo.nome: up}
        )
        if resp is None:
            return _falha("grupo_familiar", [f"Documento '{up.nome}': {p}" for p in probs], gravou)
        if erros := _erros_pagina(resp.text):
            return _falha("grupo_familiar", [f"Documento '{up.nome}': {e}" for e in erros], gravou)
        atual = resp
    soup = soup_of(atual.text)
    achado = _form_com_botao(soup, r"confirmar inscri")
    if achado is None:
        return _falha("grupo_familiar", ["Botão 'Confirmar Inscrição' não encontrado."], gravou)
    form, botao = achado
    resp = await nav.enviar(
        _envio(atual, form, jsf.form_fields(form), botao), files=_arquivos(form)
    )
    res = parsers.resultado_operacao(resp.text)
    if res["confirmado"] is False:
        res["erro"] = (
            "O SIGAA recusou a adesão: "
            + " | ".join(res["mensagens"])
            + (" O perfil já tinha sido gravado na etapa 'perfil'." if gravou else "")
        )
    return res


# --------------------------------------------------------------------------- Registro de interesse

_LINK_INTERESSE = r"^\s*(cadastrar interesse|participar da sele)"


def achar_oportunidade(
    html: str, oportunidade: str
) -> tuple[dict[str, Any] | None, Tag | None, str | None]:
    """Linha da busca de oportunidades cujo título contém ``oportunidade`` e o link
    "Cadastrar Interesse"/"Participar da Seleção..." dela."""
    soup = soup_of(html)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if "oportunidade" in normalizar(t.get_text(" ")[:200])
        ),
        None,
    )
    if tabela is None:
        return None, None, "Nenhuma oportunidade encontrada para esse tipo."
    alvo = normalizar(oportunidade)
    cab = [normalizar(c) for c in parsers.cabecalho_tabela(tabela)]
    responsavel = None
    achadas: list[tuple[dict[str, Any], Tag]] = []
    for tr in parsers.linhas_proprias(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) == 1 or (tds and "responsavelBolsa" in (tds[0].get("class") or [])):
            responsavel = clean(tds[0].get_text(" ")).split(":")[0] or None
            continue
        if not tds:
            continue
        info: dict[str, Any] = {"responsavel": responsavel}
        for rotulo, td in zip(cab, tds, strict=False):
            v = clean(td.get_text(" ")) or None
            if rotulo.startswith("descri"):
                info["titulo"] = v
            elif rotulo.startswith(("responsavel", "orientador")):
                info["responsavel"] = v or responsavel
            elif rotulo.startswith("unidade"):
                info["unidade"] = v
            elif rotulo.startswith("vaga"):
                info["vagas_remuneradas"] = v
        if alvo and alvo in normalizar(info.get("titulo")):
            link = jsf.find_link_por_titulo(tr, _LINK_INTERESSE, somente_jsf=True)
            achadas.append((info, link))
    exatas = [a for a in achadas if normalizar(a[0].get("titulo")) == alvo]
    achadas = exatas or achadas
    if not achadas:
        return None, None, f"Oportunidade '{oportunidade}' não encontrada na busca."
    if len(achadas) > 1:
        nomes = "; ".join(str(a[0].get("titulo")) for a in achadas[:8])
        return None, None, f"'{oportunidade}' casa com várias oportunidades: {nomes}."
    info, link = achadas[0]
    if link is None:
        return info, None, "Esta oportunidade não aceita registro de interesse pelo SIGAA."
    return info, link, None


def _form_interesse(html: str) -> tuple[Tag, Tag] | None:
    return _form_com_botao(soup_of(html), r"inscrever|participar|confirmar|cadastrar|enviar")


# --------------------------------------------------------------------------- ferramentas MCP


def _dict_ou_vazio(valor: Any, nome: str) -> tuple[dict[str, Any], list[str]]:
    if valor is None:
        return {}, []
    if isinstance(valor, dict):
        return valor, []
    return {}, [f"'{nome}' deve ser um objeto {{rótulo do campo: valor}}."]


@ferramenta(SOMENTE_LEITURA)
async def formulario_cadastro_unico(atualizar: bool = False) -> Any:
    """Estrutura da adesão ao Cadastro Único da assistência estudantil (Bolsas > Cadastro
    Único > Aderir), sem aderir a nada.

    Abre só a tela de apresentação e devolve: aberto (se o SIGAA permite aderir agora),
    mensagens, periodos e periodo_selecionado, texto_informativo, termo (texto que o
    estudante declara aceitar), etapas do fluxo, formato de 'respostas' para
    aderir_cadastro_unico e as extensões de documentos aceitas. As perguntas do questionário
    socioeconômico só são exibidas pelo SIGAA depois da etapa do perfil (que já grava o
    perfil), por isso não aparecem aqui. Nenhum dado já preenchido é lido.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            pagina = await _abrir_item(nav, ADERIR)
        out: dict[str, Any] = {
            "etapas": ETAPAS_CADASTRO,
            "formato_respostas": SECOES_CADASTRO,
            "documentos": "objeto {tipo de documento: caminho do arquivo} (documentos do "
            "próprio estudante; extensões: " + ", ".join(EXTENSOES_CADASTRO_UNICO) + ")",
        }
        if (msgs := _voltou_ao_portal(pagina.text)) is not None:
            return {"aberto": False, "mensagens": msgs, **out}
        ap = parse_apresentacao(pagina.text)
        return {
            "aberto": True,
            "mensagens": bolsas.mensagens(pagina.text),
            **{k: v for k, v in ap.items() if not k.startswith("campo_")},
            **out,
        }

    return await cached("bolsas_escrita:cadastro_unico", f, atualizar)


@ferramenta(ESCRITA)
async def aderir_cadastro_unico(
    respostas: dict[str, Any],
    documentos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Adere ao Cadastro Único da assistência estudantil (Bolsas > Cadastro Único > Aderir):
    SOLICITAÇÃO OFICIAL com questionário socioeconômico (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (período, termo de veracidade,
    respostas informadas pelo usuário com CPFs mascarados, documentos) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os mesmos
    parâmetros, confirmar=true e esse token depois da confirmação explícita dele. Veja a
    estrutura em formulario_cadastro_unico. O SIGAA grava o perfil (descrição pessoal, áreas
    de interesse, Lattes) já na 2ª etapa; se alguma resposta do questionário não casar com
    as perguntas reais, o envio para antes de "Confirmar Inscrição" e devolve erro. Respostas
    não informadas mantêm o que o SIGAA já trouxer preenchido. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com cadastro_unico(atualizar=true).

    Args:
        respostas: objeto com as seções periodo, perfil, endereco, questionario,
            conforto_familiar e grupo_familiar (veja formulario_cadastro_unico).
        documentos: {tipo de documento: caminho do arquivo local} (pdf, png, jpg, zip, rar).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    problemas = validar_respostas_cadastro(respostas)
    anexos, probs_anexos = _preparar_anexos(documentos, EXTENSOES_CADASTRO_UNICO)
    problemas += probs_anexos
    problemas += [f"Informe o tipo de documento de '{up.nome}'." for tipo, up in anexos if not tipo]
    resp_dict = respostas if isinstance(respostas, dict) else {}
    async with get_client().navegar() as nav:
        adesoes: list[str] = []
        try:
            lista, _ = bolsas.parse_adesoes((await _abrir_item(nav, bolsas.CONSULTAR_ADESOES)).text)
            adesoes = [a.ano_periodo for a in lista if a.ano_periodo]
        except SigaaError:
            pass
        pagina = await _abrir_item(nav, ADERIR)
        info: dict[str, Any] = {}
        if (msgs := _voltou_ao_portal(pagina.text)) is not None:
            problemas.append("O SIGAA não permite aderir agora: " + " | ".join(msgs))
        else:
            info = parse_apresentacao(pagina.text)
            per = resp_dict.get("periodo") or info.get("periodo_selecionado")
            if resp_dict.get("periodo") and not _escolher(
                [(t, t) for t in info["periodos"]], str(resp_dict["periodo"])
            ):
                problemas.append(
                    f"Período '{resp_dict['periodo']}' indisponível. Opções: "
                    + "; ".join(info["periodos"])
                )
            if per and normalizar(str(per)) in {normalizar(a) for a in adesoes}:
                problemas.append(f"Já existe adesão ao Cadastro Único em {per} (cadastro_unico).")
            if not info.get("campo_termo"):
                problemas.append("Termo de veracidade não encontrado (o layout do SIGAA mudou?).")
        previa = {
            "solicitacao": "Adesão ao Cadastro Único (assistência estudantil)",
            "periodo": resp_dict.get("periodo") or info.get("periodo_selecionado"),
            "termo_aceito": info.get("termo"),
            "respostas_informadas": _previa_respostas(resp_dict),
            "documentos": _resumo_anexos(anexos),
            "etapas": [e["etapa"] for e in ETAPAS_CADASTRO],
            "observacoes": [
                (
                    "O SIGAA grava o perfil (descrição pessoal, áreas de interesse, Lattes) ao "
                    "passar da 2ª etapa, antes de concluir a adesão."
                ),
                (
                    "Perguntas não respondidas mantêm o valor que o SIGAA trouxer (ex.: da "
                    "adesão anterior); obrigatórias em branco fazem o SIGAA recusar."
                ),
                "Depois de preenchido, o estudante não pode alterar as informações declaradas.",
            ],
        }

        async def executar() -> dict[str, Any]:
            return await executar_adesao(nav, pagina, resp_dict, anexos, info)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={"respostas": resp_dict, "documentos": _parametros_anexos(anexos)},
            executar=executar,
            aviso=AVISO_OFICIAL
            + " A adesão fica registrada no SIGAA e não pode ser alterada pelo estudante.",
            consulta="cadastro_unico(atualizar=true)",
            cache_prefixo="bolsas",
            chave="aderido",
            recusa="O SIGAA recusou a adesão ao Cadastro Único",
        )


async def _tela_auxilio(
    nav: Navegador,
) -> tuple[httpx.Response, TelaSolicitacaoAuxilio | None, list[str]]:
    pagina = await _abrir_item(nav, SOLICITAR_AUXILIO)
    if (msgs := _voltou_ao_portal(pagina.text)) is not None:
        return pagina, None, msgs
    return pagina, parse_tela_auxilio(pagina.text), []


async def _continuar_auxilio(
    nav: Navegador, pagina: httpx.Response, tela: TelaSolicitacaoAuxilio, valor_tipo: str
) -> httpx.Response:
    """ "Continuar >>>" da 1ª tela (tipo + termo). Pelos fontes públicos só valida e abre o
    formulário (``solicitacaoBolsaAuxilio``): não grava nada."""
    soup = soup_of(pagina.text)
    achado = _form_com_botao(soup, r"continuar")
    if achado is None:
        raise SigaaError("Botão 'Continuar' da solicitação não encontrado (layout mudou?).")
    form, botao = achado
    data = jsf.form_fields(form)
    if tela.campo_tipo:
        data[tela.campo_tipo] = valor_tipo
    if tela.campo_termo:
        data[tela.campo_termo] = "on"
    return await nav.enviar(_envio(pagina, form, data, botao))


@ferramenta(SOMENTE_LEITURA)
async def formulario_bolsa_auxilio(tipo: str | None = None) -> Any:
    """Tela de solicitação de bolsa/auxílio da assistência estudantil (Bolsas > Solicitação
    de Bolsas > Solicitação de Bolsa Auxílio), sem solicitar nada.

    Sem tipo: devolve periodos_inscricao (tipo, início, fim, município, discentes
    permitidos), ano_periodo, tipos disponíveis, termo e instrucoes. Com tipo (e dentro do
    período): avança com "Continuar" (que, pelo SIGAA, só abre o formulário, sem gravar) e
    devolve também os campos do formulário do auxílio (rótulo, tipo, obrigatório, opções) e
    os tipos_documento aceitos, para montar 'respostas' e 'documentos' de
    solicitar_bolsa_auxilio. Dados pessoais exibidos no formulário não são devolvidos.

    Args:
        tipo: tipo de bolsa (ex.: "AUXILIO INTERNET"); opcional.
    """
    async with get_client().navegar() as nav:
        pagina, tela, msgs = await _tela_auxilio(nav)
        if tela is None:
            return {"aberto": False, "mensagens": msgs}
        out: dict[str, Any] = {
            "aberto": not tela.sem_calendario and bool(tela.tipos),
            "mensagens": bolsas.mensagens(pagina.text),
            "ano_periodo": tela.ano_periodo,
            "periodos_inscricao": tela.periodos_inscricao,
            "tipos": [t for _, t in tela.tipos],
            "termo": tela.termo,
            "instrucoes": tela.instrucoes,
        }
        if tela.sem_calendario:
            out["observacao"] = tela.sem_calendario
        if tipo:
            escolhido, probs = problemas_tipo(tela, tipo)
            if probs or escolhido is None:
                out["problemas"] = probs
                return out
            resp = await _continuar_auxilio(nav, pagina, tela, escolhido[0])
            try:
                f = parse_formulario_auxilio(resp.text)
            except SigaaError as e:
                out["problemas"] = [str(e)]
                return out
            out["formulario"] = {
                "tipo_bolsa": f.tipo_bolsa or escolhido[1],
                "campos": [c.publico() for c in f.campos],
                "tipos_documento": [t for _, t in f.tipos_documento],
            }
        return out


def _previa_formulario_auxilio(
    resp: httpx.Response,
    respostas: dict[str, Any],
    anexos: list[tuple[str | None, ArquivoUpload]],
) -> tuple[FormularioAuxilio | None, dict[str, Any], list[str]]:
    msgs = _voltou_ao_portal(resp.text)
    if msgs is not None:
        return None, {}, ["O SIGAA não abriu o formulário: " + " | ".join(msgs)]
    try:
        f = parse_formulario_auxilio(resp.text)
    except SigaaError as e:
        erros = _erros_pagina(resp.text)
        return None, {}, [" | ".join(erros) if erros else str(e)]
    form = (
        next(
            fm
            for fm in soup_of(resp.text).find_all("form")
            if fm.find(attrs={"name": f.botao_enviar[0]})
        )
        if f.botao_enviar
        else None
    )
    data = jsf.form_fields(form) if form is not None else {}
    base = dict(data)
    problemas = problemas_formulario_auxilio(f, data, respostas, anexos)
    alterados = {k: v for k, v in data.items() if base.get(k) != v}
    return f, alterados, problemas


@ferramenta(ESCRITA)
async def solicitar_bolsa_auxilio(
    tipo: str,
    respostas: dict[str, Any] | None = None,
    documentos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita uma bolsa/auxílio da assistência estudantil (Bolsas > Solicitação de Bolsas
    > Solicitação de Bolsa Auxílio): SOLICITAÇÃO OFICIAL (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (tipo, período de inscrição, termo
    aceito, campos do formulário, respostas e documentos informados, problemas) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os mesmos
    parâmetros, confirmar=true e esse token depois da confirmação explícita dele. Fora do
    período de inscrição, com campo desconhecido ou obrigatório em branco, não há token.
    Use formulario_bolsa_auxilio(tipo) para ver os campos. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com acompanhar_bolsa_auxilio(atualizar=true).

    Args:
        tipo: tipo de bolsa, como aparece no SIGAA (ex.: "AUXILIO INTERNET").
        respostas: {rótulo do campo: valor} do formulário do auxílio (ex.: {"Justificativa
            de Requerimento": "...", "Meio de Transporte Utilizado": ["ÔNIBUS"]}).
        documentos: {tipo de documento: caminho do arquivo local}.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    respostas_ok, problemas = _dict_ou_vazio(respostas, "respostas")
    anexos, probs_anexos = _preparar_anexos(documentos, None)
    problemas += probs_anexos
    async with get_client().navegar() as nav:
        pagina, tela, msgs = await _tela_auxilio(nav)
        escolhido = None
        f: FormularioAuxilio | None = None
        dados: dict[str, Any] = {}
        resp2: httpx.Response | None = None
        if tela is None:
            problemas.append("O SIGAA não abriu a solicitação: " + " | ".join(msgs))
        else:
            escolhido, probs = problemas_tipo(tela, tipo)
            problemas += probs
            if escolhido is not None and not probs and not tela.campo_termo:
                problemas.append("Termo de ciência não encontrado (o layout do SIGAA mudou?).")
            if escolhido is not None and not probs:
                resp2 = await _continuar_auxilio(nav, pagina, tela, escolhido[0])
                f, dados, probs2 = _previa_formulario_auxilio(resp2, respostas_ok, anexos)
                problemas += probs2
        periodo = None
        if tela is not None and escolhido is not None:
            periodo = next(
                (
                    li
                    for li in tela.periodos_inscricao
                    if normalizar(tipo_da_linha(li)) == normalizar(escolhido[1])
                ),
                None,
            )
        previa = {
            "solicitacao": "Solicitação de bolsa auxílio (assistência estudantil)",
            "tipo": escolhido[1] if escolhido else tipo,
            "ano_periodo": tela.ano_periodo if tela else None,
            "periodo_inscricao": periodo,
            "termo_aceito": tela.termo if tela else None,
            "campos_do_formulario": [c.publico() for c in f.campos] if f else None,
            "respostas_informadas": _previa_respostas(respostas_ok),
            "documentos": _resumo_anexos(anexos),
        }

        async def executar() -> dict[str, Any]:
            return await _anexar_e_enviar_auxilio(nav, resp2, dados, anexos)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": escolhido[1] if escolhido else tipo,
                "respostas": respostas_ok,
                "documentos": _parametros_anexos(anexos),
            },
            executar=executar,
            aviso=AVISO_OFICIAL,
            consulta="acompanhar_bolsa_auxilio(atualizar=true)",
            cache_prefixo="bolsas",
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação de bolsa auxílio",
        )


@ferramenta(ESCRITA)
async def renovar_bolsa_auxilio(
    bolsa: str,
    respostas: dict[str, Any] | None = None,
    documentos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita a renovação de uma bolsa/auxílio da assistência estudantil (Bolsas >
    Solicitação de Bolsas > Renovar Bolsa Auxílio): SOLICITAÇÃO OFICIAL (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (bolsa escolhida, campos do
    formulário de renovação, respostas e documentos) e um token_confirmacao. Mostre a prévia
    ao usuário e só chame de novo com os mesmos parâmetros, confirmar=true e esse token
    depois da confirmação explícita dele. Nunca usa "Não Solicitar Renovação" (que encerra
    a bolsa). Se o SIGAA exigir nova adesão ao Cadastro Único, a prévia avisa (use
    aderir_cadastro_unico antes). Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com acompanhar_bolsa_auxilio(atualizar=true).

    Args:
        bolsa: trecho que identifica a bolsa na lista de renováveis (tipo e/ou ano.período,
            ex.: "AUXILIO ALIMENTACAO 2026.2").
        respostas: {rótulo do campo: valor} do formulário de renovação.
        documentos: {tipo de documento: caminho do arquivo local}.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    respostas_ok, problemas = _dict_ou_vazio(respostas, "respostas")
    anexos, probs_anexos = _preparar_anexos(documentos, None)
    problemas += probs_anexos
    async with get_client().navegar() as nav:
        pagina = await _abrir_item(nav, RENOVAR)
        escolhida: BolsaRenovavel | None = None
        f: FormularioAuxilio | None = None
        dados: dict[str, Any] = {}
        resp2: httpx.Response | None = None
        if (msgs := _voltou_ao_portal(pagina.text)) is not None:
            problemas.append("O SIGAA não abriu a renovação: " + " | ".join(msgs))
        else:
            escolhida, prob = escolher_bolsa(parse_bolsas_renovaveis(pagina.text), bolsa)
            if prob:
                problemas.append(prob)
            elif escolhida is not None and escolhida.link is None:
                problemas.append("Esta bolsa não tem o ícone 'Solicitar Renovação da Bolsa'.")
            elif escolhida is not None:
                # "Solicitar Renovação" só abre o formulário (ou manda aderir ao Cadastro Único)
                resp2 = await nav.clicar_link(pagina, escolhida.link)
                if etapa_cadastro(resp2.text) == "apresentacao":
                    problemas.append(
                        "O SIGAA exige adesão ao Cadastro Único deste período antes da "
                        "renovação: use aderir_cadastro_unico."
                    )
                else:
                    f, dados, probs2 = _previa_formulario_auxilio(resp2, respostas_ok, anexos)
                    problemas += probs2
        previa = {
            "solicitacao": "Renovação de bolsa auxílio (assistência estudantil)",
            "bolsa": (
                {
                    "ano_periodo": escolhida.ano_periodo,
                    "tipo": escolhida.tipo,
                    "situacao": escolhida.situacao,
                }
                if escolhida
                else bolsa
            ),
            "campos_do_formulario": [c.publico() for c in f.campos] if f else None,
            "respostas_informadas": _previa_respostas(respostas_ok),
            "documentos": _resumo_anexos(anexos),
            "observacao": "A solicitação de renovação não garante a renovação: a PRAE analisa "
            "a documentação no período do edital.",
        }

        async def executar() -> dict[str, Any]:
            return await _anexar_e_enviar_auxilio(nav, resp2, dados, anexos)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "bolsa": escolhida.descricao() if escolhida else bolsa,
                "respostas": respostas_ok,
                "documentos": _parametros_anexos(anexos),
            },
            executar=executar,
            aviso=AVISO_OFICIAL,
            consulta="acompanhar_bolsa_auxilio(atualizar=true)",
            cache_prefixo="bolsas",
            chave="solicitado",
            recusa="O SIGAA recusou a renovação da bolsa auxílio",
        )


@ferramenta(ESCRITA)
async def solicitar_desbloqueio_ru(
    justificativa: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    documentos: list[str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Pede o desbloqueio do acesso ao Restaurante Universitário durante o recesso (Bolsas
    > Solicitação de Bolsas > Solicitar Desbloqueio de Acesso ao RU): SOLICITAÇÃO OFICIAL
    (AÇÃO DE ESCRITA). Só para quem tem bolsa que dá direito ao RU no semestre.

    Sem confirmar=true NADA é enviado: devolve uma prévia (período de referência, bolsas que
    dão direito, datas, justificativa, anexos) e um token_confirmacao. Mostre a prévia ao
    usuário e só chame de novo com os mesmos parâmetros, confirmar=true e esse token depois
    da confirmação explícita dele. Fora do período de solicitação o SIGAA não abre o
    formulário e a prévia traz o motivo. Se a resposta trouxer resultado_incerto, NÃO
    repita: confira com acompanhar_desbloqueio_ru(atualizar=true).

    Args:
        justificativa: motivo do pedido (obrigatório).
        data_inicio: início do desbloqueio (dd/mm/aaaa; dentro do recesso definido pelo RU).
        data_fim: fim do desbloqueio (dd/mm/aaaa).
        documentos: caminhos de arquivos locais para anexar (jpg, png, gif, bmp, pdf, doc,
            docx, odt); opcional.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    problemas: list[str] = []
    anexos, probs_anexos = _preparar_anexos(documentos, EXTENSOES_DESBLOQUEIO)
    problemas += probs_anexos
    ini, fim = normalizar_data(data_inicio), normalizar_data(data_fim)
    if not (justificativa or "").strip():
        problemas.append("Informe a justificativa (obrigatória no SIGAA).")
    for rotulo, bruto, valor in (("data_inicio", data_inicio, ini), ("data_fim", data_fim, fim)):
        if not bruto:
            problemas.append(f"Informe {rotulo} (dd/mm/aaaa).")
        elif valor is None:
            problemas.append(f"{rotulo} inválida; use dd/mm/aaaa.")
    if ini and fim and datetime.strptime(ini, "%d/%m/%Y") > datetime.strptime(fim, "%d/%m/%Y"):
        problemas.append("data_inicio é posterior a data_fim.")
    async with get_client().navegar() as nav:
        pagina = await _abrir_item(nav, SOLICITAR_DESBLOQUEIO)
        f: FormularioDesbloqueio | None = None
        if (msgs := _voltou_ao_portal(pagina.text)) is not None:
            problemas.append("O SIGAA não abriu a solicitação: " + " | ".join(msgs))
        else:
            f = parse_formulario_desbloqueio(pagina.text)
            if f.periodo is None:
                problemas.append("O SIGAA não indicou o período de referência da solicitação.")
            if not (f.campo_inicio and f.campo_fim and f.campo_justificativa and f.botao_enviar):
                problemas.append("Campos do formulário de desbloqueio não encontrados.")
            if anexos and (f.campo_arquivo is None or f.link_anexar is None):
                problemas.append("O formulário não tem campo de anexo; remova 'documentos'.")
        previa = {
            "solicitacao": "Desbloqueio de acesso ao Restaurante Universitário (recesso)",
            "periodo_referencia": f.periodo if f else None,
            "bolsas_que_dao_direito": f.bolsas if f else None,
            "data_inicio": ini or data_inicio,
            "data_fim": fim or data_fim,
            "justificativa": justificativa,
            "documentos": _resumo_anexos(anexos),
        }

        async def executar() -> dict[str, Any]:
            assert f is not None
            atual = pagina
            for _, up in anexos:
                fd = parse_formulario_desbloqueio(atual.text)
                form = fd.link_anexar.find_parent("form")
                acao = jsf.parse_jsfcljs(fd.link_anexar.get("onclick", ""))
                dados = {**jsf.form_fields(form), **(acao.params if acao else {})}
                dados.update(_valores_desbloqueio(fd, justificativa, ini, fim))
                sub = _envio(atual, form, dados, None)
                resp = await nav.enviar(sub, files=_arquivos(form, {fd.campo_arquivo: up}))
                if erros := _erros_pagina(resp.text):
                    return {
                        "erro": "O SIGAA recusou o anexo; a solicitação NÃO foi enviada: "
                        + " | ".join(erros),
                        "confirmado": False,
                    }
                atual = resp
            fd = parse_formulario_desbloqueio(atual.text)
            form = next(
                fm
                for fm in soup_of(atual.text).find_all("form")
                if fm.find(attrs={"name": fd.botao_enviar[0]})
            )
            dados = {**jsf.form_fields(form), **_valores_desbloqueio(fd, justificativa, ini, fim)}
            botao = form.find("input", attrs={"name": fd.botao_enviar[0]})
            resp = await nav.enviar(_envio(atual, form, dados, botao), files=_arquivos(form))
            return resultado_desbloqueio(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "justificativa": justificativa,
                "data_inicio": ini or data_inicio,
                "data_fim": fim or data_fim,
                "documentos": _parametros_anexos(anexos),
            },
            executar=executar,
            aviso=AVISO_OFICIAL,
            consulta="acompanhar_desbloqueio_ru(atualizar=true)",
            cache_prefixo="bolsas",
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação de desbloqueio do RU",
        )


def _valores_desbloqueio(
    f: FormularioDesbloqueio, justificativa: str | None, ini: str | None, fim: str | None
) -> dict[str, str]:
    out: dict[str, str] = {}
    if f.campo_inicio:
        out[f.campo_inicio] = ini or ""
    if f.campo_fim:
        out[f.campo_fim] = fim or ""
    if f.campo_justificativa:
        out[f.campo_justificativa] = justificativa or ""
    return out


async def _tela_termo(
    nav: Navegador, dados: dict[str, str | None]
) -> tuple[httpx.Response, TermoBolsista | None, list[str]]:
    """Abre "Assinar Declaração" até a variante de "Confirme Seus Dados" poder ser preenchida
    (no máximo ``TENTATIVAS_CONFIRMACAO`` cargas, como em ``foto_perfil``)."""
    pagina: httpx.Response | None = None
    termo: TermoBolsista | None = None
    for _ in range(TENTATIVAS_CONFIRMACAO):
        pagina = await _abrir_item(nav, ASSINAR)
        if (msgs := _voltou_ao_portal(pagina.text)) is not None:
            return pagina, None, msgs
        termo = parse_termo_bolsista(pagina.text)
        if satisfaz(SimpleNamespace(confirmacao=termo.confirmacao), dados):
            break
    assert pagina is not None
    return pagina, termo, []


@ferramenta(ESCRITA)
async def assinar_declaracao_bolsista(
    declaracao: str | None = None,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Assina a declaração/termo de bolsista do período (Bolsas > Declaração de Bolsista >
    Assinar Declaração): COMPROMISSO OFICIAL com a assistência estudantil (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é assinado: devolve uma prévia com o TEXTO da declaração que
    será assinada (nome, matrícula e CPF do estudante omitidos), os dados de confirmação
    pedidos pelo SIGAA e um token_confirmacao. Mostre o texto ao usuário e só chame de novo
    com os mesmos parâmetros, confirmar=true e esse token depois da confirmação explícita
    dele. Para assinar, o SIGAA pede "Confirme Seus Dados": senha (a do login, já
    configurada no servidor, nunca exibida) e às vezes data de nascimento ou CPF. Se já
    houver declaração assinada no período, a prévia traz o aviso do SIGAA. Se a resposta
    trouxer resultado_incerto, NÃO repita: confira com declaracao_bolsista(atualizar=true).

    Args:
        declaracao: trecho do título esperado (ex.: "termo de compromisso"); se informado e
            o SIGAA mostrar outra declaração, nada é assinado.
        data_nascimento: data de nascimento (dd/mm/aaaa), se o SIGAA pedir.
        cpf: CPF do estudante, se o SIGAA pedir.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    dados = {"data_nascimento": data_nascimento, "cpf": cpf}
    problemas: list[str] = []
    async with get_client().navegar() as nav:
        pagina, termo, msgs = await _tela_termo(nav, dados)
        valores: dict[str, str] = {}
        if termo is None:
            problemas.append("O SIGAA não abriu a declaração: " + " | ".join(msgs))
        else:
            if declaracao and normalizar(declaracao) not in normalizar(
                f"{termo.titulo} {termo.texto}"
            ):
                problemas.append(
                    f"O SIGAA mostrou '{termo.titulo}', que não corresponde a '{declaracao}'."
                )
            conf = SimpleNamespace(confirmacao=termo.confirmacao)
            valores, probs = valores_confirmacao(conf, dados, _senha_configurada(nav))
            problemas += probs
        previa = {
            "declaracao": termo.titulo if termo else declaracao,
            "texto": termo.texto if termo else None,
            "confirmacao_pedida_pelo_sigaa": [c.rotulo for c in termo.confirmacao]
            if termo
            else None,
            "dados_informados": [k for k, v in dados.items() if v],
            "senha": "a do login, configurada no servidor (não exibida)",
        }

        async def executar() -> dict[str, Any]:
            assert termo is not None
            soup = soup_of(pagina.text)
            form = jsf.find_form(soup, termo.form_id)
            data = {**jsf.form_fields(form), **valores, termo.botao[0]: termo.botao[1]}
            sub = jsf.FormSubmission(
                url=urljoin(str(pagina.url), form.get("action") or str(pagina.url)), data=data
            )
            return parsers.resultado_operacao((await nav.enviar(sub)).text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "declaracao": termo.titulo if termo else declaracao,
                "data_nascimento": normalizar_data(data_nascimento) or data_nascimento,
                "cpf": normalizar_cpf(cpf) or cpf,
            },
            executar=executar,
            aviso="NADA foi assinado. Assinar é um COMPROMISSO OFICIAL: o estudante declara, "
            "sob as penas da lei, cumprir as condições do texto. Mostre o texto completo ao "
            "usuário e peça confirmação explícita.",
            consulta="declaracao_bolsista(atualizar=true)",
            cache_prefixo="bolsas",
            chave="assinado",
            recusa="O SIGAA recusou a assinatura",
        )


@ferramenta(ESCRITA)
async def registrar_interesse_bolsa(
    oportunidade: str,
    tipo: str,
    respostas: dict[str, Any] | None = None,
    ano: int | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Registra interesse numa vaga de bolsa (Bolsas > Oportunidades de Bolsa > "Cadastrar
    Interesse" ou "Participar da Seleção") (AÇÃO DE ESCRITA: o responsável é avisado).

    Sem confirmar=true NADA é enviado: devolve uma prévia (oportunidade, campos do formulário
    de inscrição, respostas) e um token_confirmacao. Mostre a prévia ao usuário e só chame de
    novo com os mesmos parâmetros, confirmar=true e esse token depois da confirmação
    explícita dele. O formulário de pesquisa/apoio técnico pede Descrição Pessoal, Áreas de
    Interesse, Currículo Lattes e Qualificações (o SIGAA atualiza o perfil com os 3
    primeiros). Se o SIGAA exigir adesão ao Cadastro Único, a prévia avisa. Se a resposta
    trouxer resultado_incerto, NÃO repita: confira com registros_interesse(atualizar=true).

    Args:
        oportunidade: título (ou trecho único) da vaga, como em oportunidades_bolsa.
        tipo: pesquisa, extensao, apoio_tecnico, acoes_integradas, monitoria ou tutoria.
        respostas: {rótulo do campo: valor} (ex.: {"Qualificações": "..."}).
        ano: ano das atividades (padrão do SIGAA: o atual).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    respostas_ok, problemas = _dict_ou_vazio(respostas, "respostas")
    (tipo_chave,) = bolsas._tipos_validos(tipo)
    async with get_client().navegar() as nav:
        busca = await _abrir_item(nav, bolsas.OPORTUNIDADES)
        # a busca só consulta (mesmo POST de oportunidades_bolsa)
        resultado = await nav.enviar(bolsas.montar_busca(busca, tipo_chave, ano, False))
        info, link, prob = achar_oportunidade(resultado.text, oportunidade)
        campos: list[Campo] = []
        tela: httpx.Response | None = None
        dados: dict[str, Any] = {}
        if prob:
            problemas.append(prob)
        elif link is not None:
            # "Cadastrar Interesse" só abre o formulário de inscrição (fontes públicos)
            tela = await nav.clicar_link(resultado, link)
            achado = _form_interesse(tela.text)
            if etapa_cadastro(tela.text) == "apresentacao":
                problemas.append(
                    "O SIGAA exige adesão ao Cadastro Único antes: use aderir_cadastro_unico."
                )
            elif achado is None:
                msgs = bolsas.mensagens(tela.text)
                problemas.append(
                    "O SIGAA não abriu a inscrição: "
                    + (" | ".join(msgs) if msgs else "formulário não encontrado.")
                )
            else:
                form, _ = achado
                campos = ler_campos(form)
                dados = jsf.form_fields(form)
                problemas += preencher(dados, campos, respostas_ok)
                if falta := faltando(campos, dados):
                    problemas.append("Campos obrigatórios sem resposta: " + "; ".join(falta))
        previa = {
            "solicitacao": "Registro de interesse em oportunidade de bolsa",
            "tipo": tipo_chave,
            "oportunidade": info,
            "campos_do_formulario": [c.publico() for c in campos] or None,
            "respostas_informadas": _previa_respostas(respostas_ok),
        }

        async def executar() -> dict[str, Any]:
            assert tela is not None
            form, botao = _form_interesse(tela.text)  # type: ignore[misc]
            resp = await nav.enviar(_envio(tela, form, dados, botao), files=_arquivos(form))
            return parsers.resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "oportunidade": (info or {}).get("titulo") or oportunidade,
                "tipo": tipo_chave,
                "ano": ano,
                "respostas": respostas_ok,
            },
            executar=executar,
            aviso="NADA foi enviado. O registro de interesse é enviado ao responsável pela "
            "bolsa e atualiza o perfil do estudante no SIGAA. Mostre esta prévia ao usuário e "
            "peça confirmação explícita.",
            consulta="registros_interesse(atualizar=true)",
            cache_prefixo="bolsas",
            chave="registrado",
            recusa="O SIGAA recusou o registro de interesse",
        )
