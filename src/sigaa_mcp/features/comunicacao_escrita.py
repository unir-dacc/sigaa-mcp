"""Comunicação com a coordenação do curso e a Ouvidoria (AÇÕES DE ESCRITA).

Origem: portal do discente > Outros (mapeamento em ``docs/features/comunicacao_escrita.md``):

* Coordenação de Curso > "Atendimento ao Aluno" (``/sigaa/geral/atendimento_aluno/form.jsf``,
  ``form#novaPergunta``: título, pergunta, "Enviar"): ``enviar_pergunta_coordenacao``.
  ``responder_esclarecimento_coordenacao`` só age se a linha da pergunta tiver a ação
  "Responder Pedido de Esclarecimento" (o Atendimento ao Aluno do SIGAA padrão só tem o ícone
  de ver a resposta);
* Ouvidoria > "Entrar em Contato": na UNIR o item abre o Fala.BR (``window.open`` para
  ``sistema.ouvidorias.gov.br``); a ferramenta não envia nada e devolve o link oficial. Onde
  o SIGAA tem o formulário interno (``form#formManifestacao``: categoria do assunto, assunto,
  tipo, título, arquivo, sigilo e mensagem; "Cadastrar Manifestação"), ele é preenchido e
  enviado após confirmação;
* Ouvidoria > "Acompanhar Manifestações": ícone "Responder Pedido de Esclarecimento"
  (``responder_esclarecimento_ouvidoria``).

Toda escrita usa ``app.acao_escrita`` (prévia + ``token_confirmacao``). Campos que o
sigaa-mcp não reconhece no formulário impedem a confirmação. Abrir os formulários não grava
nada no SIGAA (``novaPergunta``/``preCadastrar``/``iniciarResponderEsclarecimento`` só
preparam a operação); escolher a categoria do assunto só recarrega o formulário.
"""

from __future__ import annotations

import html as html_mod
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import (
    COLUNAS_PESSOAIS,
    cabecalho_tabela,
    clean,
    linhas_proprias,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

from . import _outros, atendimento_coordenacao, ouvidoria

MENU_ATENDIMENTO = atendimento_coordenacao.MENU
MENU_MANIFESTACOES = ouvidoria.MENU_MANIFESTACOES
MENU_CONTATO = "Entrar em Contato"
SECAO_OUVIDORIA = "Ouvidoria"

#: ``AtendimentoAlunoMBean.cadastrar`` recusa título com 110 caracteres ou mais.
TITULO_PERGUNTA_MAX = 109
#: Limite do sigaa-mcp para textos livres (o SIGAA não declara limite para a mensagem).
TEXTO_MAX = 20_000
#: Anexo da manifestação: "no máximo 50Mb" (ajuda do formulário) se a página não disser outro.
ANEXO_MAX_PADRAO = 50 * 1024 * 1024
#: Nome do anexo: ``ManifestacaoAbstractController`` recusa nomes com mais de 100 caracteres.
NOME_ANEXO_MAX = 100

_TIPOS_IGNORADOS = {"hidden", "submit", "button", "image", "reset"}
#: chave -> (regex do sufixo do ``name``, regex do rótulo), ambos sem acento/caixa.
_REGRAS: dict[str, tuple[str, str]] = {
    "categoria": (r"categoria", r"^categoria"),
    "assunto": (r"assunto", r"^assunto"),
    "tipo": (r"^tipo", r"^tipo"),
    "titulo": (r"titulo", r"titulo"),
    "sigilo": (r"anonim|sigil", r"sigilo|anonim"),
    "texto": (
        r"mensagem|pergunta|texto|descricao|resposta",
        r"mensagem|pergunta|texto|resposta|descri|esclarec",
    ),
}
_TIPOS_OK = {
    "texto": {"textarea"},
    "titulo": {"text"},
    "categoria": {"select"},
    "assunto": {"select"},
    "tipo": {"radio", "select"},
    "sigilo": {"checkbox"},
    "arquivo": {"file"},
}
_ESCLARECIMENTO = re.compile(r"esclarec", re.IGNORECASE)
_SELECIONE = re.compile(r"selecione", re.IGNORECASE)
_FUNCAO_JS = re.compile(r"(?:javascript:)?\s*([A-Za-z_$][\w$]*)\s*\(\s*\)")
_URL_JS = re.compile(
    r"(?:window\.open|location\.(?:assign|replace))\s*\(\s*['\"]([^'\"]+)['\"]"
    r"|location(?:\.href)?\s*=\s*['\"]([^'\"]+)['\"]"
)
_PROTOCOLO = re.compile(
    r"protocolo(?:/ano)?\s*(?:n[ºo°]\.?\s*)?:?\s*(\d+\s*/\s*\d{4})", re.IGNORECASE
)

NAO_DESFAZ = "não pode ser desfeita nem apagada pelo sigaa-mcp"


# --------------------------------------------------------------------------- modelos


@dataclass
class Opcao:
    valor: str
    rotulo: str
    selecionada: bool = False


@dataclass
class Campo:
    """Um controle visível de formulário (radios com o mesmo ``name`` = um campo)."""

    nome: str
    tipo: str  # text, textarea, select, radio, checkbox, file...
    rotulo: str | None = None
    obrigatorio: bool = False
    tamanho_maximo: int | None = None
    opcoes: list[Opcao] = field(default_factory=list)
    desabilitado: bool = False
    editor_html: bool = False


@dataclass
class Formulario:
    """Formulário de escrita já classificado: ``campos`` (chave conhecida -> campo) e os
    ``desconhecidos`` (bloqueiam a confirmação)."""

    form_id: str
    action: str
    multipart: bool
    campos: dict[str, Campo]
    desconhecidos: list[Campo]
    botao: tuple[str, str] | None
    descricao: str | None = None
    destino: str | None = None
    sigilo_explicacao: str | None = None
    anexo_max: int | None = None
    solicitacao: str | None = None


# --------------------------------------------------------------------------- formulários (puro)


def _raiz(tag: Tag) -> Tag:
    while tag.parent is not None:
        tag = tag.parent
    return tag


def _marcado_obrigatorio(tag: Tag) -> bool:
    if "required" in (tag.get("class") or []):
        return True
    return (
        tag.find(class_="required") is not None
        or tag.find("img", src=re.compile(r"required", re.IGNORECASE)) is not None
    )


def _texto_rotulo(tag: Tag) -> str:
    return clean(tag.get_text(" ")).rstrip(":*").strip()


def _dentro(tag: Tag | None, form: Tag) -> bool:
    return tag is not None and (tag is form or form in tag.parents)


def _rotulo(el: Tag, form: Tag, *, grupo: bool = False) -> tuple[str | None, bool]:
    """Rótulo do controle: ``label[for]`` > ``th`` da linha > ``label`` da linha >
    ``p.descricao`` anterior (Atendimento ao Aluno) > ``caption`` da tabela."""
    ident = el.get("id") or ""
    if ident and not grupo:
        for alvo in (ident, ident.rsplit(":", 1)[-1]):
            lab = form.find("label", attrs={"for": alvo})
            if lab is not None and _texto_rotulo(lab):
                return _texto_rotulo(lab), _marcado_obrigatorio(lab)
    for tr in el.find_parents("tr"):
        if not _dentro(tr, form):
            break
        th = tr.find("th", recursive=False)
        if th is not None and _texto_rotulo(th):
            return _texto_rotulo(th), _marcado_obrigatorio(th)
    tr = el.find_parent("tr")
    if not grupo and _dentro(tr, form):
        lab = tr.find("label")
        if lab is not None and _texto_rotulo(lab):
            return _texto_rotulo(lab), _marcado_obrigatorio(lab)
    p = el.find_previous("p", class_="descricao")
    if _dentro(p, form):
        return _texto_rotulo(p), _marcado_obrigatorio(p)
    tabela = el.find_parent("table")
    cap = tabela.find("caption", recursive=False) if _dentro(tabela, form) else None
    if cap is not None and _texto_rotulo(cap):
        return _texto_rotulo(cap), _marcado_obrigatorio(cap)
    return None, False


def _opcoes_select(sel: Tag) -> list[Opcao]:
    out = []
    for o in sel.find_all("option"):
        valor = (o.get("value") or "").strip()
        rotulo = clean(o.get_text(" "))
        if not valor or valor in {"0", "-1"} or _SELECIONE.search(rotulo):
            continue
        out.append(Opcao(valor, rotulo, o.has_attr("selected")))
    return out


def _eh_editor(ta: Tag) -> bool:
    """Textarea transformada em editor HTML (TinyMCE/CKEditor)?"""
    classes = " ".join(ta.get("class") or []).casefold()
    if re.search(r"mce|ckeditor|editor", classes):
        return True
    ident = ta.get("id") or ""
    for script in _raiz(ta).find_all("script"):
        txt = script.string or ""
        if re.search(r"tinymce|ckeditor", txt, re.IGNORECASE) and (
            (ident and ident in txt) or "textareas" in txt
        ):
            return True
    return False


def ler_campos(form: Tag) -> list[Campo]:
    """Controles visíveis do formulário (sem hidden/botões), com rótulo, obrigatoriedade,
    ``maxlength``, opções e se a ``textarea`` é um editor HTML."""
    campos: list[Campo] = []
    radios: dict[str, Campo] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        nome = el.get("name")
        if not nome:
            continue
        tipo = el.name if el.name != "input" else (el.get("type") or "text").lower()
        if tipo in _TIPOS_IGNORADOS:
            continue
        if tipo == "radio":
            c = radios.get(nome)
            if c is None:
                rot, obrig = _rotulo(el, form, grupo=True)
                c = radios[nome] = Campo(nome, "radio", rot, obrig)
                campos.append(c)
            ident = el.get("id") or ""
            lab = form.find("label", attrs={"for": ident}) if ident else None
            texto = _texto_rotulo(lab) if lab is not None else ""
            valor = el.get("value", "on")
            c.opcoes.append(Opcao(valor, texto or valor, el.has_attr("checked")))
            continue
        rot, obrig = _rotulo(el, form)
        maximo = el.get("maxlength") or ""
        c = Campo(
            nome,
            tipo,
            rot,
            obrig,
            int(maximo) if maximo.isdigit() else None,
            desabilitado=el.has_attr("disabled"),
        )
        if tipo == "select":
            c.opcoes = _opcoes_select(el)
        elif tipo == "textarea":
            c.editor_html = _eh_editor(el)
        campos.append(c)
    return campos


def classificar(
    campos: Sequence[Campo], permitidas: Sequence[str]
) -> tuple[dict[str, Campo], list[Campo]]:
    """Campo de cada chave permitida (pelo sufixo do ``name`` ou pelo rótulo, com o tipo de
    controle esperado) e os campos que sobram (desconhecidos)."""
    mapa: dict[str, Campo] = {}
    desconhecidos: list[Campo] = []
    for c in campos:
        sufixo = normalizar(c.nome.rsplit(":", 1)[-1])
        rot = normalizar(c.rotulo or "")
        chave = None
        for k in permitidas:
            if c.tipo not in _TIPOS_OK.get(k, set()) or k in mapa:
                continue
            if k == "arquivo":
                chave = k
                break
            rx_nome, rx_rot = _REGRAS[k]
            if re.search(rx_nome, sufixo) or (rot and re.search(rx_rot, rot)):
                chave = k
                break
        if chave is None:
            desconhecidos.append(c)
        else:
            mapa[chave] = c
    return mapa, desconhecidos


def _descricao(soup: BeautifulSoup | Tag) -> str | None:
    d = soup.select_one("#ajuda, div.descricaoOperacao")
    return (clean(d.get_text(" ")) or None) if d is not None else None


def _formulario(
    form: Tag, permitidas: Sequence[str], botao_rx: str
) -> tuple[Formulario, Tag | None]:
    mapa, desconhecidos = classificar(ler_campos(form), permitidas)
    botao = jsf.botao_por_valor(form, botao_rx)
    f = Formulario(
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        multipart="multipart" in (form.get("enctype") or "").casefold(),
        campos=mapa,
        desconhecidos=desconhecidos,
        botao=(botao["name"], botao.get("value", "")) if botao is not None else None,
    )
    return f, botao


def parse_form_pergunta(html: str) -> Formulario | None:
    """``form#novaPergunta`` do Atendimento ao Aluno (título, pergunta, "Enviar"); ``None``
    se a página não tiver o formulário."""
    soup = soup_of(html)
    forms = [f for f in [soup.find("form", id="novaPergunta")] if f is not None]
    for form in forms or soup.find_all("form"):
        f, _ = _formulario(form, ("titulo", "texto"), r"^\s*enviar\s*$")
        if "texto" not in f.campos or (form.get("id") != "novaPergunta" and f.botao is None):
            continue
        f.descricao = _descricao(soup)
        info = form.select_one("div.infoAltRem")
        if info is not None:
            m = re.search(r"enviada para\s*(.+)$", clean(info.get_text(" ")), re.IGNORECASE)
            f.destino = (m.group(1).strip() if m else clean(info.get_text(" "))) or None
        return f
    return None


def parse_form_manifestacao(html: str) -> Formulario | None:
    """Formulário interno "Entrar em Contato com a Ouvidoria" (``form#formManifestacao``):
    categoria do assunto, assunto, tipo, título, arquivo, sigilo e mensagem."""
    soup = soup_of(html)
    chaves = ("categoria", "assunto", "tipo", "titulo", "sigilo", "texto", "arquivo")
    for form in soup.find_all("form"):
        f, _ = _formulario(form, chaves, r"cadastrar|registrar|enviar")
        if "texto" not in f.campos or not ({"assunto", "categoria", "tipo"} & f.campos.keys()):
            continue
        f.descricao = _descricao(soup)
        for d in form.select("div.descricaoOperacao, p, i"):
            t = clean(d.get_text(" "))
            if re.search(r"sigilo", t, re.IGNORECASE) and len(t) > 30:
                f.sigilo_explicacao = t
                break
        m = re.search(r"(\d+)\s*mb", normalizar(f.descricao or ""))
        f.anexo_max = int(m.group(1)) * 1024 * 1024 if m else None
        return f
    return None


def parse_form_esclarecimento(html: str) -> Formulario | None:
    """Página "Responder Esclarecimento": a solicitação feita ao estudante, a ``textarea`` da
    resposta e o botão "Responder Solicitação"."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        f, _ = _formulario(form, ("texto",), r"^\s*(responder|enviar)")
        if "texto" not in f.campos or f.botao is None:
            continue
        pares = _outros.pares_rotulo_valor(form)
        f.solicitacao = _outros.atalho(
            pares, r"solicitacao de esclarecimento", r"esclarecimento", r"^pergunta"
        )
        f.descricao = _descricao(soup)
        return f
    return None


def _campos_desconhecidos(f: Formulario) -> str | None:
    if not f.desconhecidos:
        return None
    nomes = "; ".join(c.rotulo or c.nome.rsplit(":", 1)[-1] for c in f.desconhecidos)
    return (
        f"O formulário do SIGAA tem campos que o sigaa-mcp não conhece ({nomes}); por "
        "segurança nada será enviado. Use o SIGAA pelo navegador."
    )


def _resumo_campos(f: Formulario) -> list[dict[str, Any]]:
    out = []
    for chave, c in f.campos.items():
        out.append(
            {
                "campo": chave,
                "rotulo": c.rotulo,
                "tipo": c.tipo,
                "obrigatorio": c.obrigatorio,
                "tamanho_maximo": c.tamanho_maximo,
                "formato": "html" if c.editor_html else None,
            }
        )
    for c in f.desconhecidos:
        out.append(
            {
                "campo": None,
                "rotulo": c.rotulo or c.nome.rsplit(":", 1)[-1],
                "tipo": c.tipo,
                "obrigatorio": c.obrigatorio,
                "desconhecido": True,
            }
        )
    return out


# --------------------------------------------------------------------------- textos (puro)


def texto_para_html(texto: str) -> str:
    """Texto simples -> HTML (para campos com editor): parágrafos por linha em branco e
    ``<br />`` nas quebras simples, com o conteúdo escapado."""
    blocos = [b for b in re.split(r"\n\s*\n", texto.strip()) if b.strip()]
    return "".join(
        "<p>" + "<br />".join(html_mod.escape(li) for li in b.strip().splitlines()) + "</p>"
        for b in blocos
    )


_CPF_RE = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TELEFONE_RE = re.compile(r"(?<!\d)(?:\(?\d{2}\)?\s?)?9?\d{4}[-\s]\d{4}(?!\d)")
_MATRICULA_RE = re.compile(r"(?<!\d)\d{9,12}(?!\d)")
_NOME_RE = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ]+(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ý][a-zà-ÿ]+)+")
#: Palavras de nomes institucionais (não indicam pessoa).
_PALAVRAS_INSTITUCIONAL = (
    "coordenacao curso departamento universidade federal rondonia ouvidoria reitoria pro "
    "prograd proe propesq unir sigaa campus nucleo diretoria secretaria prezado prezada "
    "prezados prezadas caro cara bom boa dia tarde noite atenciosamente obrigado obrigada "
    "ensino pesquisa extensao graduacao biblioteca restaurante universitario central "
    "professor professora prof profa senhor senhora dr dra"
)
_INSTITUCIONAL = frozenset(_PALAVRAS_INSTITUCIONAL.split())


#: Palavras que costumam vir antes de um nome de pessoa.
_PALAVRAS_PISTAS_PESSOA = (
    "professor professora prof profa colega aluno aluna discente docente servidor "
    "servidora tecnico tecnica coordenador coordenadora sr sra dr dra senhor senhora"
)
_PISTAS_PESSOA = frozenset(_PALAVRAS_PISTAS_PESSOA.split())
_CONECTIVOS = {"da", "de", "do", "das", "dos"}


def avisos_privacidade(texto: str) -> list[str]:
    """Avisos (não bloqueiam) sobre dados pessoais no texto: CPF, matrícula, e-mail,
    telefone e nomes próprios de pessoas."""
    out: list[str] = []
    resto = texto
    achados = {
        "CPF": _CPF_RE,
        "e-mail": _EMAIL_RE,
        "telefone": _TELEFONE_RE,
        "número de matrícula ou documento": _MATRICULA_RE,
    }
    tipos = []
    for nome, rx in achados.items():
        if rx.search(resto):
            tipos.append(nome)
            resto = rx.sub(" ", resto)
    if tipos:
        out.append(
            "O texto contém " + ", ".join(tipos) + ". Confira se é necessário: a mensagem é "
            "lida por servidores e fica registrada no SIGAA; evite expor dados de terceiros."
        )
    nomes = []
    for m in _NOME_RE.finditer(resto):
        palavras = m.group(0).split()
        anterior = resto[: m.start()].split()[-1:] or [""]
        pista = normalizar(anterior[0].rstrip(".,:;")) in _PISTAS_PESSOA
        if normalizar(palavras[0]) in _PISTAS_PESSOA:
            pista, palavras = True, palavras[1:]
        relevantes = [p for p in palavras if normalizar(p) not in _INSTITUCIONAL | _CONECTIVOS]
        if (len(relevantes) >= 3 or (pista and len(relevantes) >= 2)) and m.group(0) not in nomes:
            nomes.append(" ".join(palavras))
    if nomes:
        out.append(
            "O texto parece citar nomes de pessoas (ex.: "
            + "; ".join(nomes[:3])
            + "). Cite terceiros só quando for necessário para o pedido."
        )
    return out


def _validar_texto(
    texto: str, campo: Campo | None, descricao: str, maximo_padrao: int = TEXTO_MAX
) -> list[str]:
    if campo is None:
        return [f"Campo de {descricao} não encontrado no formulário (o layout mudou?)."]
    if campo.desabilitado:
        return [f"O campo de {descricao} está desabilitado no SIGAA (já foi respondido?)."]
    if not texto:
        return [f"Informe {descricao} (o campo é obrigatório)."]
    maximo = campo.tamanho_maximo or maximo_padrao
    if len(texto) > maximo:
        return [f"{descricao.capitalize()} tem {len(texto)} caracteres; o máximo é {maximo}."]
    return []


def _valor_texto(texto: str, campo: Campo) -> str:
    return texto_para_html(texto) if campo.editor_html else texto


def escolher_opcao(
    opcoes: Sequence[Opcao], alvo: str | None, descricao: str
) -> tuple[Opcao | None, str | None]:
    """(opção, problema): pelo rótulo exato ou valor, começo único ou trecho único (sem
    acentos/maiúsculas)."""
    lista = "; ".join(o.rotulo for o in opcoes)
    if not opcoes:
        return None, f"O formulário não oferece opções de {descricao}."
    a = normalizar(alvo or "")
    if not a:
        return None, f"Informe {descricao}. Opções: {lista}"
    exatos = [o for o in opcoes if normalizar(o.rotulo) == a or o.valor == (alvo or "").strip()]
    if exatos:
        return exatos[0], None
    for teste in (lambda r: r.startswith(a), lambda r: a in r):
        achados = [o for o in opcoes if teste(normalizar(o.rotulo))]
        if len(achados) == 1:
            return achados[0], None
        if len(achados) > 1:
            nomes = "; ".join(o.rotulo for o in achados)
            return None, f"'{alvo}' é ambíguo para {descricao}; opções: {nomes}"
    return None, f"'{alvo}' não é uma opção de {descricao}. Opções: {lista}"


def montar_envio(
    pagina_html: str, base_url: str, f: Formulario, valores: dict[str, Any]
) -> jsf.FormSubmission:
    """POST do botão de envio com os campos do formulário e os ``valores`` (``name`` ->
    valor; ``None`` remove o campo, como um checkbox desmarcado)."""
    form = jsf.find_form(soup_of(pagina_html), f.form_id)
    dados: dict[str, Any] = jsf.form_fields(form)
    for nome, valor in valores.items():
        if valor is None:
            dados.pop(nome, None)
        else:
            dados[nome] = valor
    if f.botao:
        dados[f.botao[0]] = f.botao[1]
    return jsf.FormSubmission(url=urljoin(base_url, f.action or base_url), data=dados)


# --------------------------------------------------------------------------- linhas (puro)


@dataclass
class LinhaAcao:
    """Linha de uma ``table.listagem`` com as colunas (rótulo -> texto, sem as pessoais)."""

    campos: dict[str, str]
    tr: Tag
    acao: Tag | None = None

    @property
    def nome(self) -> str:
        return (
            _outros.atalho(self.campos, r"^titulo", r"^pergunta", r"^assunto")
            or _outros.atalho(self.campos, r"^numero", r"protocolo")
            or " ".join(self.campos.values())
        )


def acao_esclarecimento(tr: Tag) -> Tag | None:
    """Link/botão "Responder Pedido de Esclarecimento" da linha (``title``/``alt`` com
    "esclarecimento" ou ícone ``email_go``)."""
    for el in tr.find_all(["a", "input"]):
        if el.name == "input" and (el.get("type") or "").lower() not in {"image", "submit"}:
            continue
        img = el if el.name == "input" else el.find("img")
        src = (img.get("src") or "") if img is not None else ""
        rot = (
            jsf.titulo_link(el)
            if el.name == "a"
            else (el.get("title") or el.get("alt") or el.get("value") or "")
        )
        rot = f"{rot} {clean(el.get_text(' '))}"
        if _ESCLARECIMENTO.search(rot) or re.search(r"email_go", src, re.IGNORECASE):
            return el
    return None


def linhas_listagem(html: str) -> list[LinhaAcao]:
    """Linhas de dados de todas as ``table.listagem`` (inclusive aninhadas, como a da lista
    de manifestações, cujas células são ``th``), com a ação de esclarecimento, se houver."""
    soup = soup_of(html)
    out: list[LinhaAcao] = []
    for tabela in soup.select("table.listagem"):
        cab = cabecalho_tabela(tabela)
        tem_thead = tabela.find("thead") is not None
        for tr in linhas_proprias(tabela):
            if tr.find("tr") is not None:
                continue
            celulas = tr.find_all(["td", "th"], recursive=False)
            textos = [clean(c.get_text(" ")) for c in celulas]
            if len(celulas) < 2 or not any(textos):
                continue
            if not tem_thead and tr.find("td", recursive=False) is None and textos == cab:
                continue  # linha de cabeçalho
            campos = {
                r: _outros.anonimizar(t)
                for r, t in zip(cab, textos, strict=False)
                if r and t and not COLUNAS_PESSOAIS.match(normalizar(r))
            }
            if not campos:
                campos = {f"coluna {i + 1}": t for i, t in enumerate(textos) if t}
            out.append(LinhaAcao(campos, tr, acao_esclarecimento(tr)))
    return out


# --------------------------------------------------------------------------- Ouvidoria (puro)


@dataclass
class DestinoContato:
    """Para onde vai "Ouvidoria > Entrar em Contato": formulário do SIGAA ou site externo."""

    externo: bool
    url: str | None = None
    link: Tag | None = None


def _link_contato(soup: BeautifulSoup) -> Tag | None:
    alvo_secao, alvo = normalizar(SECAO_OUVIDORIA), normalizar(MENU_CONTATO)
    for li in soup.find_all("li"):
        rot = li.find(["span", "a"], recursive=False)
        if rot is None or normalizar(rot.get_text(" ")) != alvo_secao:
            continue
        for a in li.find_all("a"):
            if a is not rot and normalizar(a.get_text(" ")) == alvo:
                return a
    return None


def _url_de_funcao(soup: BeautifulSoup, nome: str) -> str | None:
    rx = re.compile(rf"function\s+{re.escape(nome)}\s*\([^)]*\)\s*\{{(.*?)\}}", re.DOTALL)
    for script in soup.find_all("script"):
        if (m := rx.search(script.string or "")) and (u := _URL_JS.search(m.group(1))):
            return u.group(1) or u.group(2)
    return None


def nome_sistema(url: str) -> str:
    host = urlparse(url).netloc
    if "ouvidorias.gov.br" in host:
        return "Fala.BR (plataforma federal de ouvidoria)"
    return f"sistema externo ({host})"


def destino_contato(html: str, base_url: str) -> DestinoContato:
    """Lê o item "Ouvidoria > Entrar em Contato" do portal: link ``jsfcljs`` (formulário do
    SIGAA) ou ``window.open``/``href`` para outro site (ex.: Fala.BR)."""
    soup = soup_of(html)
    a = _link_contato(soup)
    if a is None:
        raise SigaaError(
            "Item 'Ouvidoria > Entrar em Contato' não encontrado no portal (o menu mudou?)."
        )
    onclick = a.get("onclick") or ""
    href = (a.get("href") or "").strip()
    if "jsfcljs" in onclick:
        return DestinoContato(False, link=a)
    url = None
    if href and not href.startswith(("#", "javascript")):
        url = href
    elif u := _URL_JS.search(onclick + " " + href):
        url = u.group(1) or u.group(2)
    elif m := _FUNCAO_JS.search(onclick or href):
        url = _url_de_funcao(soup, m.group(1))
    if not url:
        raise SigaaError(
            "Não foi possível descobrir para onde 'Ouvidoria > Entrar em Contato' leva "
            "(o portal mudou?)."
        )
    absoluta = urljoin(base_url, url)
    host_sigaa = urlparse(base_url).netloc
    return DestinoContato(urlparse(absoluta).netloc != host_sigaa, url=absoluta)


def _resposta_externa(url: str) -> dict[str, Any]:
    sistema = nome_sistema(url)
    return {
        "disponivel_no_sigaa": False,
        "redirecionamento_externo": True,
        "sistema": sistema,
        "link": url,
        "explicacao": (
            "No SIGAA desta instituição, 'Ouvidoria > Entrar em Contato' não tem formulário "
            f"próprio: abre o {sistema}. O sigaa-mcp não registra manifestações em sistemas "
            "externos. Abra o link oficial no navegador e registre a manifestação lá (o site "
            "pode pedir login próprio, como gov.br). As manifestações antigas registradas no "
            "SIGAA continuam em manifestacoes_ouvidoria."
        ),
    }


def protocolo_manifestacao(html: str) -> str | None:
    """Número/ano do comprovante ("...cadastrada com sucesso sob o número de protocolo/ano
    <b>N/AAAA</b>...")."""
    m = _PROTOCOLO.search(clean(soup_of(html).get_text(" ")))
    return re.sub(r"\s+", "", m.group(1)) if m else None


# --------------------------------------------------------------------------- navegação


def _sem_formulario(pagina: httpx.Response, nome: str) -> SigaaError:
    msgs = _outros.mensagens(pagina.text)
    return SigaaError(
        f"Formulário '{nome}' indisponível"
        + (f": {' '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
    )


def _link_recarregar(form_id: str, campo: str, valor: str) -> Tag:
    """``<a>`` sintético equivalente ao ``onchange="submit()"`` de um select (só recarrega o
    formulário com o valor escolhido; nenhum botão de envio vai junto)."""
    if any("'" in s or "\\" in s for s in (form_id, campo, valor)):
        raise SigaaError("Valor de opção em formato inesperado no formulário.")
    html = (
        f'<a href="#" onclick="jsfcljs(document.getElementById(\'{form_id}\'),'
        f"{{'{campo}':'{valor}'}},'');return false\">recarregar</a>"
    )
    return BeautifulSoup(html, "html.parser").a


async def _abrir_link(nav: Navegador, pagina: httpx.Response, el: Tag) -> httpx.Response:
    """Abre um link de ação (``jsfcljs`` ou GET). Botões de formulário não são acionados."""
    if el.name == "a":
        if "jsfcljs" in (el.get("onclick") or ""):
            return await nav.clicar_link(pagina, el)
        href = (el.get("href") or "").strip()
        if href and not href.startswith(("#", "javascript")):
            return await nav.get(urljoin(str(pagina.url), href))
    raise SigaaError("Ação 'Responder Pedido de Esclarecimento' em formato não suportado.")


async def _abrir_contato(
    nav: Navegador,
) -> tuple[DestinoContato, httpx.Response | None]:
    portal = await nav.portal()
    destino = destino_contato(portal.text, str(portal.url))
    if destino.externo:
        return destino, None
    if destino.link is not None:
        return destino, await nav.clicar_link(portal, destino.link)
    assert destino.url is not None
    return destino, await nav.get(destino.url)


async def _escolher_categoria(
    nav: Navegador, pagina: httpx.Response, f: Formulario, categoria: Opcao
) -> tuple[httpx.Response, Formulario]:
    if categoria.selecionada and f.campos.get("assunto") and f.campos["assunto"].opcoes:
        return pagina, f
    link = _link_recarregar(f.form_id, f.campos["categoria"].nome, categoria.valor)
    nova = await nav.clicar_link(pagina, link)
    f2 = parse_form_manifestacao(nova.text)
    if f2 is None:
        raise _sem_formulario(nova, "Entrar em Contato com a Ouvidoria")
    return nova, f2


def _resumo_formulario(f: Formulario) -> dict[str, Any]:
    sigilo = f.campos.get("sigilo")
    arquivo = f.campos.get("arquivo")
    tipo = f.campos.get("tipo")
    return {
        "disponivel_no_sigaa": True,
        "redirecionamento_externo": False,
        "tipos": [o.rotulo for o in tipo.opcoes] if tipo else [],
        "tipo_padrao": next((o.rotulo for o in tipo.opcoes if o.selecionada), None)
        if tipo
        else None,
        "categorias": [o.rotulo for o in f.campos["categoria"].opcoes]
        if "categoria" in f.campos
        else [],
        "campos": _resumo_campos(f),
        "sigilo": {
            "disponivel": sigilo is not None,
            "rotulo": sigilo.rotulo if sigilo else None,
            "explicacao": f.sigilo_explicacao,
        },
        "anexos": {
            "aceita": arquivo is not None,
            "quantidade_maxima": 1 if arquivo is not None else 0,
            "tamanho_maximo_mb": round((f.anexo_max or ANEXO_MAX_PADRAO) / 1024 / 1024)
            if arquivo is not None
            else None,
        },
        "identificacao": (
            "O formulário do SIGAA identifica o manifestante (nome e matrícula); o sigilo, "
            "quando pedido, vale apenas para a unidade que responde, segundo o próprio SIGAA."
            if sigilo is not None
            else "O formulário do SIGAA identifica o manifestante (nome e matrícula)."
        ),
        "campos_desconhecidos": [c.rotulo or c.nome for c in f.desconhecidos],
        "descricao": f.descricao,
    }


async def dados_formulario_manifestacao(client: Any, categoria: str | None) -> dict[str, Any]:
    async with client.navegar() as nav:
        destino, pagina = await _abrir_contato(nav)
        if destino.externo:
            assert destino.url is not None
            return _resposta_externa(destino.url)
        assert pagina is not None
        f = parse_form_manifestacao(pagina.text)
        if f is None:
            raise _sem_formulario(pagina, "Entrar em Contato com a Ouvidoria")
        out = _resumo_formulario(f)
        out["mensagens"] = _outros.mensagens(pagina.text)
        if categoria and "categoria" in f.campos:
            cat, problema = escolher_opcao(f.campos["categoria"].opcoes, categoria, "categoria")
            if cat is None:
                raise SigaaError(problema or "Categoria inválida.")
            _, f2 = await _escolher_categoria(nav, pagina, f, cat)
            assunto = f2.campos.get("assunto")
            out["categoria"] = {
                "nome": cat.rotulo,
                "assuntos": [o.rotulo for o in assunto.opcoes] if assunto else [],
            }
        elif "assunto" in f.campos and f.campos["assunto"].opcoes:
            out["assuntos"] = [o.rotulo for o in f.campos["assunto"].opcoes]
        return out


def _aviso_previa(destinatario: str, nome_ferramenta: str) -> str:
    return (
        f"NADA foi enviado. A mensagem é entregue à {destinatario} (identificada com o seu "
        f"nome e matrícula) e {NAO_DESFAZ}. Mostre a prévia completa, com o texto inteiro, ao "
        f"usuário e peça confirmação explícita; só então chame {nome_ferramenta} de novo com "
        "confirmar=true."
    )


def _conferir_pergunta(lista: Any, titulo: str) -> dict[str, Any]:
    """Procura a pergunta recém-enviada em ``perguntas_coordenacao(atualizar=true)``."""
    if not isinstance(lista, dict) or "erro" in lista:
        motivo = lista.get("erro") if isinstance(lista, dict) else None
        return {"encontrada": None, "observacao": f"Não foi possível conferir: {motivo}"}
    alvo = normalizar(titulo)
    for p in lista.get("perguntas") or []:
        t = normalizar(p.get("titulo") or " ".join((p.get("campos") or {}).values()))
        if t == alvo or alvo in t:
            return {"encontrada": True, "titulo": p.get("titulo"), "situacao": p.get("situacao")}
    return {
        "encontrada": False,
        "observacao": "A pergunta não apareceu em perguntas_coordenacao; confira no SIGAA.",
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(ESCRITA)
async def enviar_pergunta_coordenacao(
    titulo: str,
    texto: str,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Envia uma pergunta à coordenação do curso pelo Atendimento ao Aluno do SIGAA (Outros >
    Coordenação de Curso) (AÇÃO DE ESCRITA). Sem confirmar=true NADA é enviado: devolve uma
    prévia (destino, título, texto completo, avisos de privacidade) e um token_confirmacao.
    A pergunta vai para a coordenação identificada com o nome e a matrícula do estudante e
    não pode ser desfeita pelo sigaa-mcp. Mostre a prévia ao usuário e só chame de novo com
    os mesmos parâmetros, confirmar=true e o token depois da confirmação explícita dele. Se
    a resposta trouxer resultado_incerto, NÃO repita: confira com
    perguntas_coordenacao(atualizar=true).

    Args:
        titulo: título da pergunta (até 109 caracteres, limite do SIGAA).
        texto: texto da pergunta (texto simples).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    titulo = (titulo or "").strip()
    texto = (texto or "").strip()
    async with get_client().navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_ATENDIMENTO)
        f = parse_form_pergunta(pagina.text)
        if f is None:
            raise _sem_formulario(pagina, MENU_ATENDIMENTO)
        c_titulo, c_texto = f.campos.get("titulo"), f.campos.get("texto")
        problemas = _validar_texto(titulo, c_titulo, "o título", TITULO_PERGUNTA_MAX)
        problemas += _validar_texto(texto, c_texto, "o texto da pergunta")
        if (d := _campos_desconhecidos(f)) is not None:
            problemas.append(d)
        if f.botao is None:
            problemas.append("Botão 'Enviar' não encontrado no formulário (o SIGAA mudou?).")
        previa = {
            "destino": f.destino or "coordenação do curso",
            "titulo": titulo,
            "texto": texto,
            "formato_texto": "html" if c_texto and c_texto.editor_html else "texto simples",
            "resposta": "A resposta chega ao e-mail cadastrado no SIGAA e aparece em "
            "perguntas_coordenacao/ler_pergunta_coordenacao.",
            "pode_ser_desfeita": False,
        }

        async def executar() -> dict[str, Any]:
            assert c_titulo is not None and c_texto is not None  # senão há "problemas"
            sub = montar_envio(
                pagina.text,
                str(pagina.url),
                f,
                {c_titulo.nome: titulo, c_texto.nome: _valor_texto(texto, c_texto)},
            )
            resp = await nav.enviar(sub)
            res = resultado_operacao(resp.text)
            msgs = _outros.mensagens(resp.text) or res["mensagens"]
            if res["confirmado"] is None and any(
                re.search(r"pergunta foi enviada", m, re.IGNORECASE) for m in msgs
            ):
                res["confirmado"] = True
            res["mensagens"] = msgs
            return res

        res = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={"titulo": titulo, "texto": texto, "form": f.form_id},
            executar=executar,
            aviso=_aviso_previa("coordenação do curso", "enviar_pergunta_coordenacao"),
            consulta="perguntas_coordenacao(atualizar=true)",
            cache_prefixo="atendimento:",
            chave="enviado",
            recusa="O SIGAA recusou a pergunta",
            extras={"avisos_privacidade": avisos_privacidade(f"{titulo}\n{texto}")},
        )
    if res.get("enviado") is True:
        lista = await atendimento_coordenacao.perguntas_coordenacao(atualizar=True)
        res["conferencia"] = _conferir_pergunta(lista, titulo)
    return res


async def _responder_esclarecimento(
    nav: Navegador,
    pagina: httpx.Response,
    linha: LinhaAcao,
    texto: str,
    *,
    destinatario: str,
    nome_ferramenta: str,
    consulta: str,
    cache_prefixo: str,
    confirmar: bool,
    token: str | None,
) -> dict[str, Any]:
    """Abre "Responder Pedido de Esclarecimento" da linha e envia a resposta (prévia +
    token). Abrir o formulário não grava nada."""
    assert linha.acao is not None
    form_pag = await _abrir_link(nav, pagina, linha.acao)
    f = parse_form_esclarecimento(form_pag.text)
    if f is None:
        raise _sem_formulario(form_pag, "Responder Esclarecimento")
    c_texto = f.campos.get("texto")
    problemas = _validar_texto(texto, c_texto, "a resposta")
    if (d := _campos_desconhecidos(f)) is not None:
        problemas.append(d)
    previa = {
        "destino": destinatario,
        "item": linha.nome,
        "dados_do_item": linha.campos,
        "solicitacao_de_esclarecimento": f.solicitacao,
        "resposta": texto,
        "formato_texto": "html" if c_texto and c_texto.editor_html else "texto simples",
        "pode_ser_desfeita": False,
    }

    async def executar() -> dict[str, Any]:
        assert c_texto is not None
        sub = montar_envio(
            form_pag.text, str(form_pag.url), f, {c_texto.nome: _valor_texto(texto, c_texto)}
        )
        resp = await nav.enviar(sub)
        res = resultado_operacao(resp.text)
        res["mensagens"] = _outros.mensagens(resp.text) or res["mensagens"]
        return res

    return await acao_escrita(
        previa=previa,
        problemas=problemas,
        confirmar=confirmar,
        token=token,
        parametros={"item": linha.nome, "campos": linha.campos, "texto": texto},
        executar=executar,
        aviso=_aviso_previa(destinatario, nome_ferramenta),
        consulta=consulta,
        cache_prefixo=cache_prefixo,
        chave="enviado",
        recusa="O SIGAA recusou a resposta ao esclarecimento",
        extras={"avisos_privacidade": avisos_privacidade(texto)},
    )


@ferramenta(ESCRITA)
async def responder_esclarecimento_coordenacao(
    pergunta: str,
    texto: str,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Responde a um pedido de esclarecimento da coordenação sobre uma pergunta do
    Atendimento ao Aluno, SE o SIGAA oferecer essa ação na linha da pergunta (AÇÃO DE
    ESCRITA). Quando a ação não existe (o normal no Atendimento ao Aluno, que só mostra a
    resposta), nada é enviado e a resposta explica como complementar a pergunta. Sem
    confirmar=true NADA é enviado: devolve uma prévia com o texto completo e um
    token_confirmacao; mostre-a ao usuário e só confirme após a confirmação explícita dele.
    Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    perguntas_coordenacao(atualizar=true).

    Args:
        pergunta: título como aparece em perguntas_coordenacao, um trecho único dele ou a
            posição na lista ("1" = primeira).
        texto: texto da resposta ao esclarecimento.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    texto = (texto or "").strip()
    async with get_client().navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_ATENDIMENTO)
        linhas = linhas_listagem(pagina.text)
        if not linhas:
            msgs = atendimento_coordenacao.parse_perguntas(pagina.text)[1]
            raise SigaaError(
                "Não há perguntas à coordenação" + (f": {' '.join(msgs)}" if msgs else ".")
            )
        linha = _outros.escolher(
            linhas, pergunta, lambda li: li.nome, "pergunta", lambda li: list(li.campos.values())
        )
        if linha.acao is None:
            return {
                "erro": (
                    "O SIGAA não oferece 'Responder Pedido de Esclarecimento' para a pergunta "
                    f"'{linha.nome}' (no Atendimento ao Aluno só há o ícone de ver a "
                    "resposta). NADA foi enviado."
                ),
                "enviado": False,
                "disponivel": False,
                "pergunta": linha.campos,
                "sugestao": (
                    "Para complementar, envie uma nova pergunta com enviar_pergunta_coordenacao "
                    "citando o título desta."
                ),
            }
        return await _responder_esclarecimento(
            nav,
            pagina,
            linha,
            texto,
            destinatario="coordenação do curso",
            nome_ferramenta="responder_esclarecimento_coordenacao",
            consulta="perguntas_coordenacao(atualizar=true)",
            cache_prefixo="atendimento:",
            confirmar=confirmar,
            token=token_confirmacao,
        )


@ferramenta(ESCRITA)
async def responder_esclarecimento_ouvidoria(
    manifestacao: str,
    texto: str,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Responde a um pedido de esclarecimento da Ouvidoria sobre uma manifestação (Outros >
    Ouvidoria > Acompanhar Manifestações, ícone "Responder Pedido de Esclarecimento") (AÇÃO
    DE ESCRITA). Só manifestações aguardando esclarecimento têm a ação. Sem confirmar=true
    NADA é enviado: devolve uma prévia (manifestação, pergunta da Ouvidoria e a resposta
    completa) e um token_confirmacao; mostre-a ao usuário e só confirme após a confirmação
    explícita dele. A resposta vai para a Ouvidoria, fica no histórico da manifestação e não
    pode ser desfeita. Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    manifestacoes_ouvidoria(atualizar=true).

    Args:
        manifestacao: número/ano do protocolo (como em manifestacoes_ouvidoria), trecho
            único do título ou posição entre as que aguardam esclarecimento ("1").
        texto: texto da resposta ao esclarecimento.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    texto = (texto or "").strip()
    async with get_client().navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_MANIFESTACOES)
        pendentes = [li for li in linhas_listagem(pagina.text) if li.acao is not None]
        if not pendentes:
            msgs = _outros.mensagens(pagina.text)
            return {
                "erro": "Nenhuma manifestação aguarda esclarecimento seu na Ouvidoria do SIGAA. "
                "NADA foi enviado.",
                "enviado": False,
                "disponivel": False,
                "mensagens": msgs,
            }
        linha = _outros.escolher(
            pendentes,
            manifestacao,
            lambda li: _outros.atalho(li.campos, r"^numero", r"protocolo") or li.nome,
            "manifestação aguardando esclarecimento",
            lambda li: list(li.campos.values()),
        )
        return await _responder_esclarecimento(
            nav,
            pagina,
            linha,
            texto,
            destinatario="Ouvidoria",
            nome_ferramenta="responder_esclarecimento_ouvidoria",
            consulta="manifestacoes_ouvidoria(atualizar=true)",
            cache_prefixo="ouvidoria:",
            confirmar=confirmar,
            token=token_confirmacao,
        )


@ferramenta(SOMENTE_LEITURA)
async def formulario_manifestacao_ouvidoria(
    categoria: str | None = None, atualizar: bool = False
) -> Any:
    """O que "Ouvidoria > Entrar em Contato" do SIGAA oferece (não envia nada). Se o SIGAA
    redirecionar para um sistema externo (na UNIR, o Fala.BR), devolve
    redirecionamento_externo=true com o link oficial e a explicação. Com o formulário do
    próprio SIGAA: tipos de manifestação (reclamação, denúncia, sugestão, elogio...),
    categorias de assunto, campos e quais são obrigatórios, opção de sigilo e o limite de
    anexos. Com categoria, lista também os assuntos dela (use-os em
    abrir_manifestacao_ouvidoria).

    Args:
        categoria: categoria do assunto (nome ou trecho) para listar os assuntos.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        return await dados_formulario_manifestacao(get_client(), categoria)

    return await cached(f"comunicacao:ouvidoria:{normalizar(categoria or '')}", f, atualizar)


@ferramenta(ESCRITA)
async def abrir_manifestacao_ouvidoria(
    tipo: str,
    assunto: str,
    texto: str,
    titulo: str | None = None,
    categoria: str | None = None,
    sigilo: bool | None = None,
    arquivos: list[str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Abre uma manifestação na Ouvidoria pelo SIGAA (Outros > Ouvidoria > Entrar em
    Contato) (AÇÃO DE ESCRITA). Se o SIGAA redirecionar para um sistema externo (na UNIR, o
    Fala.BR), NADA é enviado: devolve o link oficial e a explicação. Com o formulário do
    próprio SIGAA, sem confirmar=true NADA é enviado: devolve uma prévia (tipo, categoria,
    assunto, título, texto completo, sigilo, anexo, avisos de privacidade) e um
    token_confirmacao. A manifestação vai para a Ouvidoria identificada com o nome e a
    matrícula do estudante e não pode ser desfeita. Mostre a prévia ao usuário e só confirme
    após a confirmação explícita dele. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com manifestacoes_ouvidoria(atualizar=true). Veja as opções em
    formulario_manifestacao_ouvidoria.

    Args:
        tipo: tipo da manifestação (ex.: "Reclamação", "Denúncia", "Sugestão", "Elogio").
        assunto: assunto (nome ou trecho único) da categoria escolhida.
        texto: mensagem da manifestação (texto simples).
        titulo: título curto (o SIGAA limita o tamanho); padrão: o assunto escolhido.
        categoria: categoria do assunto (obrigatória se houver mais de uma).
        sigilo: true pede sigilo da identidade; false não pede. Obrigatório quando o
            formulário oferece a opção.
        arquivos: caminho de um arquivo local para anexar (o formulário aceita um).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    texto = (texto or "").strip()
    uploads: list[ArquivoUpload] = [preparar_upload(a) for a in (arquivos or []) if a]
    async with get_client().navegar() as nav:
        destino, pagina = await _abrir_contato(nav)
        if destino.externo:
            assert destino.url is not None
            return {"enviado": False, **_resposta_externa(destino.url)}
        assert pagina is not None
        f = parse_form_manifestacao(pagina.text)
        if f is None:
            raise _sem_formulario(pagina, "Entrar em Contato com a Ouvidoria")
        problemas: list[str] = []
        cat: Opcao | None = None
        if "categoria" in f.campos:
            ops = f.campos["categoria"].opcoes
            if not categoria and len(ops) == 1:
                cat = ops[0]
            else:
                cat, p = escolher_opcao(ops, categoria, "categoria do assunto")
                problemas += [p] if p else []
            if cat is not None:
                pagina, f = await _escolher_categoria(nav, pagina, f, cat)
        c = f.campos
        ass, p = escolher_opcao(c["assunto"].opcoes if "assunto" in c else [], assunto, "assunto")
        problemas += [p] if p and "assunto" in c else []
        tp, p = escolher_opcao(c["tipo"].opcoes if "tipo" in c else [], tipo, "tipo")
        problemas += [p] if p and "tipo" in c else []
        if "tipo" not in c and "assunto" not in c:
            problemas.append("O formulário não tem tipo nem assunto (o layout mudou?).")
        titulo_final = (titulo or "").strip() or (ass.rotulo if ass else "")
        c_titulo = c.get("titulo")
        if c_titulo is not None:
            if not titulo and c_titulo.tamanho_maximo:
                titulo_final = titulo_final[: c_titulo.tamanho_maximo].strip()
            problemas += _validar_texto(titulo_final, c_titulo, "o título")
        problemas += _validar_texto(texto, c.get("texto"), "o texto da manifestação")
        if "sigilo" in c and sigilo is None:
            problemas.append(
                "Informe sigilo=true (pedir sigilo da identidade) ou sigilo=false. "
                + (f.sigilo_explicacao or "")
            )
        if sigilo and "sigilo" not in c:
            problemas.append("O formulário do SIGAA não oferece a opção de sigilo.")
        c_arquivo = c.get("arquivo")
        maximo = f.anexo_max or ANEXO_MAX_PADRAO
        if uploads and c_arquivo is None:
            problemas.append("O formulário do SIGAA não aceita anexos.")
        elif len(uploads) > 1:
            problemas.append(f"O formulário aceita 1 anexo; foram informados {len(uploads)}.")
        for up in uploads:
            if up.tamanho > maximo:
                problemas.append(f"'{up.nome}' passa do limite de {maximo // 1024 // 1024} MB.")
            if len(up.nome) > NOME_ANEXO_MAX:
                problemas.append(f"O nome '{up.nome}' passa de {NOME_ANEXO_MAX} caracteres.")
        if (d := _campos_desconhecidos(f)) is not None:
            problemas.append(d)
        if f.botao is None:
            problemas.append("Botão de envio não encontrado no formulário (o SIGAA mudou?).")
        previa = {
            "destino": "Ouvidoria",
            "tipo": tp.rotulo if tp else tipo,
            "categoria": cat.rotulo if cat else categoria,
            "assunto": ass.rotulo if ass else assunto,
            "titulo": titulo_final,
            "titulo_gerado_do_assunto": not (titulo or "").strip(),
            "texto": texto,
            "sigilo_solicitado": bool(sigilo) if "sigilo" in c else None,
            "sigilo_explicacao": f.sigilo_explicacao,
            "anexos": [{"nome": u.nome, "tamanho_bytes": u.tamanho} for u in uploads],
            "identificacao": "nome e matrícula do estudante vão junto com a manifestação",
            "pode_ser_desfeita": False,
        }
        pagina_form = pagina
        form_final = f

        async def executar() -> dict[str, Any]:
            cc = form_final.campos
            valores: dict[str, Any] = {}
            if cat is not None and "categoria" in cc:
                valores[cc["categoria"].nome] = cat.valor
            if ass is not None:
                valores[cc["assunto"].nome] = ass.valor
            if tp is not None:
                valores[cc["tipo"].nome] = tp.valor
            if "titulo" in cc:
                valores[cc["titulo"].nome] = titulo_final
            valores[cc["texto"].nome] = _valor_texto(texto, cc["texto"])
            if "sigilo" in cc:
                valores[cc["sigilo"].nome] = "on" if sigilo else None
            sub = montar_envio(pagina_form.text, str(pagina_form.url), form_final, valores)
            files = None
            if "arquivo" in cc and (uploads or form_final.multipart):
                nome = cc["arquivo"].nome
                files = {
                    nome: (uploads[0].nome, uploads[0].conteudo, uploads[0].mime)
                    if uploads
                    else ("", b"", "application/octet-stream")
                }
            resp = await nav.enviar(sub, files=files)
            res = resultado_operacao(resp.text)
            res["mensagens"] = _outros.mensagens(resp.text) or res["mensagens"]
            if protocolo := protocolo_manifestacao(resp.text):
                res["protocolo"] = protocolo
                if res["confirmado"] is None:
                    res["confirmado"] = True
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": tp.valor if tp else tipo,
                "categoria": cat.valor if cat else categoria,
                "assunto": ass.valor if ass else assunto,
                "titulo": titulo_final,
                "texto": texto,
                "sigilo": sigilo,
                "arquivos": [[str(u.caminho), u.sha256] for u in uploads],
            },
            executar=executar,
            aviso=_aviso_previa("Ouvidoria", "abrir_manifestacao_ouvidoria"),
            consulta="manifestacoes_ouvidoria(atualizar=true)",
            cache_prefixo="ouvidoria:",
            chave="enviado",
            recusa="O SIGAA recusou a manifestação",
            extras={"avisos_privacidade": avisos_privacidade(f"{titulo_final}\n{texto}")},
        )
