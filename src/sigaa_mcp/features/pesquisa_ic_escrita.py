"""Pesquisa / Iniciação Científica: envio de relatórios de IC, submissão de trabalho ao
Congresso de Iniciação Científica (CIC) e justificativa de ausência no CIC (ESCRITA).

Origem: menu *Pesquisa* do portal do discente (mapeamento em
``docs/features/pesquisa_ic_escrita.md``; as consultas ficam em ``pesquisa_ic``):

* Relatórios de Iniciação Científica > Relatórios Parciais/Finais > **Enviar** (GET
  ``relatorioBolsa{Parcial,Final}.do?dispatch=listarPlanos``) → seta "Enviar Relatório" de um
  plano (GET ``dispatch=popularEnvio``, só abre o formulário) → "Apenas Gravar (Rascunho)"
  (``dispatch=gravar``) ou "Gravar e Enviar" (``dispatch=enviar``, vai ao orientador);
* Congresso de Iniciação Científica > **Submeter Trabalho Completo** (``jsfcljs``, lista os
  planos) → seta do plano (``iniciarEnvio``: só abre o formulário, preenchido com o relatório
  final) → anexar vídeo (opcional) → "Avançar >>" → termo de uso de imagem → "Submeter
  Resumo" (grava e envia à comissão);
* Congresso de Iniciação Científica > **Justificar Ausência - Autor** (``jsfcljs``: abre o
  formulário só no período de justificativa) → "Cadastrar".

Toda escrita segue ``app.acao_escrita`` (prévia + ``confirmar`` + ``token_confirmacao``). As
prévias abrem só as telas iniciais (que, pelas fontes públicas do SIGAA, não gravam nada) e
mostram tudo o que será enviado: textos completos, contagem de caracteres x limite, anexos.
Campos que o módulo não conhece (no formulário ou pedidos pelo usuário) impedem a confirmação.
A identificação do próprio estudante (nome, matrícula, CPF) não é devolvida.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, ferramenta, get_client
from sigaa_mcp.client import CHARSET_FORM, Navegador, SigaaError, codificar
from sigaa_mcp.features import pesquisa_ic as leitura
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    clean,
    extract_messages,
    hoje_sigaa,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

URL_LISTAR_PLANOS = {
    "parcial": "/sigaa/pesquisa/relatorioBolsaParcial.do?dispatch=listarPlanos",
    "final": "/sigaa/pesquisa/relatorioBolsaFinal.do?dispatch=listarPlanos",
}
MENU_SUBMETER_CIC = ("Congresso de Iniciação Científica", "Submeter Trabalho Completo")
MENU_JUSTIFICAR = ("Congresso de Iniciação Científica", "Justificar Ausência - Autor")
#: Máximo de planos cujo título é buscado no detalhe (um GET por plano).
MAX_DETALHES = 10
CACHE = "pesquisa_ic:"

AVISO_RELATORIO = (
    "NADA foi enviado. 'Gravar e Enviar' (finalizar=true) submete o relatório OFICIALMENTE ao "
    "orientador, que emitirá o parecer; depois disso o texto NÃO pode mais ser editado. "
    "finalizar=false só grava um rascunho (editável até o prazo). Mostre ao usuário a prévia "
    "COMPLETA (textos, caracteres x limite) e peça confirmação explícita; só então chame "
    "enviar_relatorio_ic de novo com confirmar=true."
)
AVISO_CIC = (
    "NADA foi enviado. A submissão grava o trabalho no Congresso de Iniciação Científica e o "
    "envia OFICIALMENTE à comissão/orientador para avaliação (só é permitido UM trabalho como "
    "autor por congresso) e aceita o termo de autorização de uso de imagem, voz e vídeo. "
    "Mostre ao usuário a prévia COMPLETA (textos, caracteres x limite, anexo, termo) e peça "
    "confirmação explícita; só então chame submeter_trabalho_cic de novo com confirmar=true."
)
AVISO_JUSTIFICATIVA = (
    "NADA foi enviado. A justificativa é registrada OFICIALMENTE para análise da comissão do "
    "Congresso de Iniciação Científica e só pode ser feita uma vez por congresso. Mostre a "
    "prévia (texto completo, caracteres x limite, anexo) ao usuário e peça confirmação "
    "explícita; só então chame justificar_ausencia_cic de novo com confirmar=true."
)
TERMO_IMAGEM = (
    "Autorizo a utilização de minha imagem e voz obtidas durante minha participação no "
    "Congresso de Iniciação Científica, bem como do vídeo de divulgação científica submetido, "
    "em caráter gratuito, pela instituição, para fins institucionais, de divulgação, mídia "
    "social e publicidade do evento ou da instituição, por qualquer veículo ou meio de "
    "comunicação (texto do SIGAA resumido; a página do termo é a última etapa da submissão)."
)

# --------------------------------------------------------------------------- campos conhecidos


@dataclass(frozen=True)
class Conhecido:
    """Campo de texto conhecido: identificadores (``name``/``id`` sem prefixos, sem
    pontuação e em minúsculas), rótulo e limite de caracteres das fontes do SIGAA."""

    ids: tuple[str, ...]
    rotulo: str
    limite: int


CAMPOS: dict[str, Conhecido] = {
    "titulo": Conhecido(("titulo",), "Título", 200),
    "resumo": Conhecido(("resumo",), "Resumo", 1500),
    "palavras_chave": Conhecido(("palavraschave",), "Palavras-Chave", 70),
    "title": Conhecido(("title",), "Title", 200),
    "abstract": Conhecido(("abstracts", "abstract"), "Abstract", 1500),
    "keywords": Conhecido(("keywords",), "Keywords", 70),
    "introducao": Conhecido(("introducao",), "Introdução", 4000),
    "metodologia": Conhecido(("metodologia",), "Metodologia", 6000),
    "resultados": Conhecido(
        ("resultadosdiscussao", "resultados"), "Resultados e Discussões", 20000
    ),
    "conclusoes": Conhecido(("conclusoes",), "Conclusões", 3000),
    "referencias": Conhecido(("bibliografia", "referencias"), "Referências", 8000),
    "atividades_realizadas": Conhecido(("atividadesrealizadas",), "Atividades realizadas", 5000),
    "comparacao_plano": Conhecido(
        ("comparacaooriginalexecutado",), "Comparação entre o plano original e o executado", 5000
    ),
    "outras_atividades": Conhecido(("outrasatividades",), "Outras atividades", 5000),
    "resultados_preliminares": Conhecido(
        ("resultadospreliminares",), "Resultados preliminares", 5000
    ),
    "justificativa": Conhecido(
        ("justificativaausencia", "observacao"), "Justificativa da Ausência", 1000
    ),
}
#: Campos de texto de cada formulário (fontes do SIGAA), na ordem da página.
CAMPOS_FORMULARIO = {
    "parcial": (
        "atividades_realizadas",
        "comparacao_plano",
        "outras_atividades",
        "resultados_preliminares",
    ),
    "final": (
        "resumo",
        "palavras_chave",
        "title",
        "abstract",
        "keywords",
        "introducao",
        "metodologia",
        "resultados",
        "conclusoes",
        "referencias",
    ),
    "cic": (
        "titulo",
        "resumo",
        "palavras_chave",
        "title",
        "abstract",
        "keywords",
        "introducao",
        "metodologia",
        "resultados",
        "conclusoes",
        "referencias",
    ),
    "justificativa": ("justificativa",),
}
_PREFIXOS_ID = re.compile(r"^(obj\.|txt-)")


def _ident(valor: str | None) -> str:
    """``form:txt-resultados-discussao`` / ``obj.resultadosDiscussao`` → ``resultadosdiscussao``."""
    if not valor:
        return ""
    ultimo = valor.rsplit(":", 1)[-1]
    ultimo = _PREFIXOS_ID.sub("", ultimo)
    return re.sub(r"[^a-z0-9]", "", ultimo.casefold())


def chave_por_ident(ident: str) -> str | None:
    for chave, c in CAMPOS.items():
        if ident in c.ids:
            return chave
    return None


def chave_por_rotulo(rotulo: str) -> str | None:
    alvo = normalizar(rotulo).rstrip(":* ").strip()
    for chave, c in CAMPOS.items():
        if alvo == normalizar(c.rotulo):
            return chave
    return None


# --------------------------------------------------------------------------- modelos


@dataclass
class CampoTexto:
    """Campo de texto (``textarea``) de um formulário de escrita."""

    chave: str  # nome usado em ``secoes`` (ex.: "introducao")
    rotulo: str
    limite: int | None
    obrigatorio: bool
    rico: bool  # editor de texto rico (o SIGAA guarda HTML)
    nome: str = field(repr=False)  # ``name`` do campo no formulário
    valor: str = field(repr=False)  # valor atual (bruto) no SIGAA
    conhecido: bool = True


@dataclass
class GrupoOpcoes:
    """Grupo de ``radio``/``checkbox`` com o mesmo ``name``."""

    nome: str
    tipo: str  # "radio" ou "checkbox"
    opcoes: list[tuple[str, str]]  # (valor, rótulo)
    marcados: list[str]
    desabilitado: bool = False


@dataclass
class Anexo:
    """Campo de arquivo do formulário (e o campo de descrição/título que o acompanha)."""

    tipo: str  # "video", "imagem", "pdf" ou "arquivo"
    nome: str  # ``name`` do input file
    descricao_nome: str | None = None  # ``name`` do campo "Título"/"Legenda"
    link_adicionar: Tag | None = field(default=None, repr=False)  # commandLink "Adicionar"


@dataclass
class Formulario:
    """Formulário de escrita lido da página (relatório, trabalho do CIC ou justificativa)."""

    tipo: str  # "parcial", "final", "cic" ou "justificativa"
    action: str
    multipart: bool
    form: Tag = field(repr=False)
    campos: list[CampoTexto] = field(default_factory=list)
    grupos: list[GrupoOpcoes] = field(default_factory=list)
    anexos: list[Anexo] = field(default_factory=list)
    info: dict[str, str] = field(default_factory=dict)  # pares rótulo: valor da página
    acoes: list[str] = field(default_factory=list)  # dispatch dos botões (Struts)
    desabilitados: set[str] = field(default_factory=set)
    desconhecidos: list[str] = field(default_factory=list)


@dataclass
class PlanoEnvio:
    """Plano de trabalho listado para envio de relatório ou submissão ao CIC."""

    id: str
    titulo: str | None = None
    projeto: str | None = None
    orientador: str | None = None
    cota: str | None = None
    modalidade: str | None = None
    status: str | None = None
    relatorio_submetido: bool | None = None


# --------------------------------------------------------------------------- texto


def texto_visivel(valor: str, rico: bool) -> str:
    """Texto como o usuário vê (sem HTML no editor rico)."""
    if not rico:
        return valor
    return html_lib.unescape(re.sub(r"<br\s*/?>", "\n", valor, flags=re.IGNORECASE)).strip()


def para_envio(texto: str, rico: bool) -> str:
    """Texto do usuário como o navegador enviaria: no editor rico (TinyMCE), HTML escapado
    com quebras de linha em ``<br />``."""
    texto = texto.replace("\r\n", "\n").strip()
    if not rico:
        return texto
    return html_lib.escape(texto, quote=False).replace("\n", "<br />")


def caracteres_sigaa(valor_enviado: str, rico: bool) -> int:
    """Caracteres contados pelo SIGAA (validadores das fontes): o texto chega no charset do
    SIGAA (fora dele, ``&#NNNN;``), sem ``\\r``, sem espaços nas pontas; no editor rico, sem
    as tags HTML e com as entidades decodificadas."""
    s = codificar(valor_enviado).decode(CHARSET_FORM)
    if rico:
        s = html_lib.unescape(re.sub(r"<[^>]*>", "", s))
    return len(s.replace("\r\n", "\n").strip())


def fora_do_charset(texto: str) -> list[str]:
    """Caracteres que o SIGAA receberá como ``&#NNNN;`` (contam vários caracteres)."""
    return sorted({c for c in texto if not c.encode(CHARSET_FORM, errors="ignore")})


def sha256_textos(dados: dict[str, Any]) -> str:
    corpo = "\x1f".join(f"{k}={v}" for k, v in sorted(dados.items()))
    return hashlib.sha256(corpo.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- parsers


def _rotulo_input(inp: Tag) -> str:
    """Rótulo de um radio/checkbox: ``label[for=id]`` (JSF) ou o texto logo após o input
    (Struts: ``<input ...>Pesquisa Científica``)."""
    soup = inp.find_parent("form") or inp
    if inp.get("id"):
        lab = soup.find("label", attrs={"for": inp["id"]})
        if lab is not None:
            return clean(lab.get_text(" "))
    partes = []
    for irmao in inp.next_siblings:
        if isinstance(irmao, NavigableString):
            partes.append(str(irmao))
            continue
        if isinstance(irmao, Tag) and irmao.name in {"input", "br", "label"}:
            if irmao.name == "label":
                partes.append(irmao.get_text(" "))
            break
        if isinstance(irmao, Tag):
            partes.append(irmao.get_text(" "))
    return clean(" ".join(partes))


def _limite(ta: Tag) -> int | None:
    """Limite de caracteres mostrado pela página: ``maxlength``, ``textCounter(this, 'x', N)``,
    ``length > N`` no ``onkeyup`` ou o contador ``.../<span id="...MaxCaracteres">N</span>``."""
    if (m := ta.get("maxlength")) and str(m).isdigit():
        return int(m)
    js = " ".join(ta.get(a) or "" for a in ("onkeyup", "onkeydown", "onchange"))
    if m := re.search(r"textCounter\([^,]+,[^,]+,\s*(\d+)\s*\)", js):
        return int(m.group(1))
    if m := re.search(r"length\s*>\s*(\d+)", js):
        return int(m.group(1))
    ident = ta.get("id") or ""
    if ident:
        span = ta.find_next(
            "span", id=re.compile(re.escape(ident.split(":")[-1]) + "MaxCaracteres$")
        )
        if span is not None and clean(span.get_text()).isdigit():
            return int(clean(span.get_text()))
    contador = ta.find_next_sibling(string=re.compile(r"^\s*/\s*\d+\s*$"))
    if contador is not None and (m := re.search(r"/\s*(\d+)", str(contador))):
        return int(m.group(1))
    return None


def _rotulo_textarea(ta: Tag) -> str:
    """Texto da linha anterior (``Título:``) ou da aba (``div#introducao-...``)."""
    tr = ta.find_parent("tr")
    anterior = tr.find_previous_sibling("tr") if tr is not None else None
    if anterior is not None:
        return clean(anterior.get_text(" "))
    th = tr.find("th") if tr is not None else None
    return clean(th.get_text(" ")) if th is not None else ""


def _pares_info(form: Tag) -> dict[str, str]:
    """Pares ``th``: ``td`` informativos (Orientador, Título do Plano, Projeto...). Ignora a
    identificação do estudante (Discente, Autor, CPF) e linhas com campos."""
    out: dict[str, str] = {}
    for tr in form.find_all("tr"):
        th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
        if th is None or td is None or td.find(["input", "textarea", "select"]):
            continue
        rot = clean(th.get_text(" ")).rstrip(":").strip()
        if not rot or re.match(r"(discente|autor|cpf|matr)", normalizar(rot)):
            continue
        if v := clean(td.get_text(" ")):
            out[rot] = v
    return out


def _grupos(form: Tag) -> tuple[list[GrupoOpcoes], set[str]]:
    grupos: dict[str, GrupoOpcoes] = {}
    desabilitados: set[str] = set()
    for inp in form.find_all("input"):
        typ = (inp.get("type") or "").lower()
        nome = inp.get("name")
        if not nome:
            continue
        if inp.has_attr("disabled"):
            desabilitados.add(nome)
        if typ not in {"radio", "checkbox"}:
            continue
        g = grupos.setdefault(nome, GrupoOpcoes(nome=nome, tipo=typ, opcoes=[], marcados=[]))
        valor = inp.get("value", "on")
        g.opcoes.append((valor, _rotulo_input(inp)))
        if inp.has_attr("checked"):
            g.marcados.append(valor)
        if inp.has_attr("disabled"):
            g.desabilitado = True
    return list(grupos.values()), desabilitados


def _campos_texto(form: Tag, tipo: str) -> tuple[list[CampoTexto], list[str]]:
    campos: list[CampoTexto] = []
    desconhecidos: list[str] = []
    for i, ta in enumerate(form.find_all("textarea"), start=1):
        nome = ta.get("name")
        if not nome:
            continue
        chave = chave_por_ident(_ident(ta.get("id"))) or chave_por_ident(_ident(nome))
        if chave is None:
            chave = chave_por_rotulo(_rotulo_textarea(ta))
        rico = "mceEditor" in (ta.get("class") or [])
        valor = jsf.texto_textarea(ta)
        if chave is None or chave not in CAMPOS_FORMULARIO[tipo]:
            rotulo = nome
            desconhecidos.append(f"texto '{nome}'")
            campos.append(
                CampoTexto(
                    chave=f"campo_{i}",
                    rotulo=rotulo,
                    limite=_limite(ta),
                    obrigatorio=False,
                    rico=rico,
                    nome=nome,
                    valor=valor,
                    conhecido=False,
                )
            )
            continue
        conhecido = CAMPOS[chave]
        campos.append(
            CampoTexto(
                chave=chave,
                rotulo=conhecido.rotulo,
                limite=_limite(ta) or conhecido.limite,
                obrigatorio=True,
                rico=rico,
                nome=nome,
                valor=valor,
            )
        )
    return campos, desconhecidos


def _tipo_grupo(g: GrupoOpcoes) -> str | None:
    """Papel do grupo: "tipo_pesquisa", "progresso", "ods" ou ``None`` (desconhecido)."""
    rotulos = normalizar(" ".join(r for _, r in g.opcoes))
    if g.tipo == "radio" and "cientifica" in rotulos:
        return "tipo_pesquisa"
    if g.tipo == "radio" and "andamento" in rotulos:
        return "progresso"
    if g.tipo == "checkbox" and ("objetivo" in normalizar(g.nome) or len(g.opcoes) >= 5):
        return "ods"
    return None


def _anexos(form: Tag) -> list[Anexo]:
    out = []
    for inp in form.find_all("input", attrs={"type": re.compile("^file$", re.IGNORECASE)}):
        nome = inp.get("name")
        if not nome:
            continue
        ident = inp.get("id") or nome
        sufixo = re.sub(r"^.*ufile", "", ident.rsplit(":", 1)[-1].casefold())
        tipo = (
            "video"
            if "video" in sufixo
            else "imagem"
            if "imag" in sufixo
            else "pdf"
            if "pdf" in sufixo
            else "arquivo"
        )
        descricao = None
        if sufixo:
            alvo = form.find(
                "input",
                id=re.compile(r"(^|:)descricao" + re.escape(sufixo) + r"$", re.IGNORECASE),
            )
            if alvo is not None:
                descricao = alvo.get("name")
        td = inp.find_parent("td")
        link = None
        if td is not None:
            link = next(
                (a for a in td.find_all("a") if "jsfcljs" in (a.get("onclick") or "")), None
            )
        out.append(Anexo(tipo=tipo, nome=nome, descricao_nome=descricao, link_adicionar=link))
    return out


def _form_com_textarea(soup: BeautifulSoup, padrao_action: str | None = None) -> Tag | None:
    for form in soup.find_all("form"):
        if padrao_action and padrao_action not in (form.get("action") or ""):
            continue
        if form.find("textarea") is not None:
            return form
    return None


def parse_formulario(html: str, tipo: str, base_url: str) -> Formulario | None:
    """Formulário de escrita (``tipo``: "parcial", "final", "cic" ou "justificativa"). ``None``
    se a página não tiver o formulário (o SIGAA voltou à lista/portal com mensagens)."""
    soup = soup_of(html)
    padrao = {"parcial": "relatorioBolsaParcial", "final": "relatorioBolsaFinal"}.get(tipo)
    form = _form_com_textarea(soup, padrao)
    if form is None:
        return None
    campos, desconhecidos = _campos_texto(form, tipo)
    grupos, desabilitados = _grupos(form)
    for g in grupos:
        if _tipo_grupo(g) is None:
            desconhecidos.append(f"opções '{g.nome}' ({', '.join(r for _, r in g.opcoes)})")
    acoes = []
    for b in form.find_all("input"):
        if m := re.search(r"submitMethod\(\s*'([^']+)'", b.get("onclick") or ""):
            acoes.append(m.group(1))
    return Formulario(
        tipo=tipo,
        action=urljoin(base_url, form.get("action") or base_url),
        multipart="multipart" in (form.get("enctype") or "").casefold(),
        form=form,
        campos=campos,
        grupos=grupos,
        anexos=_anexos(form),
        info=_pares_info(form),
        acoes=acoes,
        desabilitados=desabilitados,
        desconhecidos=desconhecidos,
    )


def mensagens(html: str) -> list[str]:
    return extract_messages(html)


def parse_planos_relatorio(html: str) -> tuple[list[tuple[PlanoEnvio, str]], list[str]]:
    """Relatórios Parciais/Finais > Enviar ("Meus Planos de Trabalho"): cada plano ocupa duas
    linhas (título | submetido? | seta; projeto | orientador | cota | modalidade).
    Devolve (plano, URL de ``popularEnvio``) e as mensagens (sem planos: "Ops! ...")."""
    soup = soup_of(html)
    out: list[tuple[PlanoEnvio, str]] = []
    for a in soup.find_all("a", href=re.compile(r"dispatch=popularEnvio")):
        href = a["href"]
        ids = parse_qs(urlparse(href).query).get("obj.planoTrabalho.id") or [""]
        tr = a.find_parent("tr")
        if tr is None:
            continue
        em = tr.find("em")
        titulo = clean(em.get_text(" ")) if em is not None else None
        if titulo and normalizar(titulo).startswith("titulo nao informado"):
            titulo = None
        tds = tr.find_all("td", recursive=False)
        submetido = None
        for td in tds:
            if td.get("rowspan") and not td.find("a"):
                submetido = leitura.sim_nao(clean(td.get_text(" ")))
        plano = PlanoEnvio(id=ids[0], titulo=titulo, relatorio_submetido=submetido)
        seg = tr.find_next_sibling("tr")
        if seg is not None:
            cel = [clean(td.get_text(" ")) for td in seg.find_all("td", recursive=False)]
            link = seg.find("a")
            plano.projeto = clean(link.get_text(" ")) if link is not None else None
            if len(cel) >= 4:
                plano.orientador, plano.cota, plano.modalidade = (
                    cel[1] or None,
                    cel[2] or None,
                    (cel[3] or None),
                )
        out.append((plano, href))
    return out, (mensagens(html) if not out else [])


@dataclass
class CongressoCIC:
    edicao: str | None = None
    periodo: str | None = None  # período do congresso
    periodo_submissao: str | None = None
    restricoes: list[str] = field(default_factory=list)


_PERIODO_RE = re.compile(r"(\d{2}/\d{2}/\d{4})\s*a\s*(\d{2}/\d{2}/\d{4})")


def _congresso(soup: BeautifulSoup) -> CongressoCIC:
    c = CongressoCIC()
    desc = soup.find("div", class_="descricaoOperacao")
    if desc is None:
        return c
    if (h3 := desc.find("h3")) is not None:
        c.edicao = clean(h3.get_text(" ")) or None
    for p in desc.find_all("p"):
        t = clean(p.get_text(" "))
        if (m := _PERIODO_RE.search(t)) is None:
            continue
        if "submiss" in normalizar(t):
            c.periodo_submissao = f"{m.group(1)} a {m.group(2)}"
        elif "congresso" in normalizar(t):
            c.periodo = f"{m.group(1)} a {m.group(2)}"
    c.restricoes = [clean(li.get_text(" ")) for li in desc.select("ul li") if clean(li.get_text())]
    return c


def parse_planos_cic(html: str) -> tuple[CongressoCIC, list[tuple[PlanoEnvio, Tag]], list[str]]:
    """Submeter Trabalho Completo: congresso ativo e planos (cada um com um ``form`` próprio e
    o botão-seta ``enviarTrabalho``, que só abre o formulário). Sem congresso ativo, o SIGAA
    volta ao portal com "Ops! ..."."""
    soup = soup_of(html)
    tabela = leitura.tabela_por_legenda(soup, "Planos de Trabalho")
    if tabela is None:
        return CongressoCIC(), [], leitura.vazio_ou_erro(soup, "submissão ao CIC")
    cab = leitura.cabecalhos(tabela)
    out: list[tuple[PlanoEnvio, Tag]] = []
    for grupo, tr in leitura.linhas_dados(tabela):
        form = tr.find("form")
        hidden = form.find("input", attrs={"name": "idPlano"}) if form is not None else None
        if form is None or hidden is None:
            continue
        linha = leitura.dict_linha(cab, tr)
        orientador = re.sub(r"^orientador\s*:\s*", "", grupo or "", flags=re.IGNORECASE)
        out.append(
            (
                PlanoEnvio(
                    id=hidden.get("value") or "",
                    projeto=leitura.valor(linha, "projeto"),
                    orientador=orientador or None,
                    modalidade=leitura.valor(linha, "modalidade"),
                    status=leitura.valor(linha, "status"),
                ),
                form,
            )
        )
    msgs = mensagens(html)
    if not out and not msgs:
        msgs = ["Nenhum plano de trabalho disponível para submissão ao CIC."]
    return _congresso(soup), out, msgs if not out else []


def submissao_abrir_plano_cic(form: Tag, base_url: str) -> jsf.FormSubmission:
    """POST do botão-seta (``input type=image``) de um plano: abre o formulário."""
    dados: dict[str, Any] = jsf.form_fields(form)
    botao = form.find("input", attrs={"type": re.compile("^image$", re.IGNORECASE)})
    if botao is None or not botao.get("name"):
        raise SigaaError("Botão para abrir o formulário do plano não encontrado (o SIGAA mudou?).")
    dados[f"{botao['name']}.x"] = "1"
    dados[f"{botao['name']}.y"] = "1"
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=dados)


# --------------------------------------------------------------------------- escolha de plano


def escolher_plano(planos: list[PlanoEnvio], chave: str) -> PlanoEnvio:
    """Plano pelo id, código do projeto (se único) ou parte do título (se único)."""
    alvo = normalizar(chave)
    for criterio in (
        lambda p: p.id == clean(chave),
        lambda p: normalizar(p.projeto) == alvo,
        lambda p: bool(alvo) and bool(p.titulo) and alvo in normalizar(p.titulo),
    ):
        achados = [p for p in planos if criterio(p)]
        if len(achados) == 1:
            return achados[0]
        if len(achados) > 1:
            raise SigaaError(
                f"'{chave}' corresponde a mais de um plano; use o id: {_descrever(achados)}."
            )
    raise SigaaError(f"Plano '{chave}' não encontrado. Disponíveis: {_descrever(planos)}.")


def _descrever(planos: list[PlanoEnvio]) -> str:
    if not planos:
        return "nenhum"
    partes = []
    for p in planos:
        extra = ", ".join(x for x in (p.projeto, p.titulo, p.modalidade, p.status) if x)
        partes.append(f"id {p.id} ({extra})")
    return "; ".join(partes)


# --------------------------------------------------------------------------- montagem do envio


def _grupo(form: Formulario, papel: str) -> GrupoOpcoes | None:
    return next((g for g in form.grupos if _tipo_grupo(g) == papel), None)


def _rotulo_marcado(g: GrupoOpcoes | None) -> str | None:
    if g is None or not g.marcados:
        return None
    return next((r for v, r in g.opcoes if v == g.marcados[0]), g.marcados[0])


def escolher_ods(g: GrupoOpcoes, pedidos: list[str]) -> tuple[list[str], list[str]]:
    """Valores das opções de ODS pedidas (valor, número no rótulo ou parte do rótulo)."""
    valores: list[str] = []
    problemas: list[str] = []
    for pedido in pedidos:
        alvo = normalizar(str(pedido))
        num = re.sub(r"^(ods|objetivo)\s*", "", alvo)
        achados = [v for v, r in g.opcoes if v == clean(str(pedido))]
        if not achados and num.isdigit():
            achados = [
                v
                for v, r in g.opcoes
                if re.match(rf"^(ods\s*|objetivo\s*)?0?{num}\b", normalizar(r))
            ] or [v for v, _ in g.opcoes if v == num]
        if not achados:
            achados = [v for v, r in g.opcoes if alvo and alvo in normalizar(r)]
        if len(achados) == 1:
            if achados[0] not in valores:
                valores.append(achados[0])
        elif achados:
            problemas.append(f"ODS '{pedido}' é ambíguo; use o número ou o texto completo.")
        else:
            opcoes = "; ".join(f"{v}: {r}" for v, r in g.opcoes)
            problemas.append(f"ODS '{pedido}' não encontrado. Opções: {opcoes}.")
    return valores, problemas


def _opcao_radio(g: GrupoOpcoes, palavra: str) -> str | None:
    return next((v for v, r in g.opcoes if palavra in normalizar(r)), None)


@dataclass
class Envio:
    """Resultado da montagem: dados do POST, prévia, problemas e o que entra no token."""

    dados: dict[str, Any]
    previa: dict[str, Any]
    problemas: list[str]
    parametros: dict[str, Any]


def montar_envio(
    form: Formulario,
    secoes: dict[str, str] | None,
    *,
    exigir_completo: bool,
    tipo_pesquisa: str | None = None,
    pesquisa_concluida: bool | None = None,
    objetivos_ods: list[str] | None = None,
) -> Envio:
    """Aplica os textos e as opções do usuário sobre o formulário atual.

    Campos não informados mantêm o valor que já está no SIGAA (rascunho ou texto copiado do
    relatório final). ``exigir_completo``: todos os campos obrigatórios preenchidos (envio
    definitivo). Campos pedidos que o formulário não tem, ou campos do formulário que o
    módulo não conhece, viram problemas (a confirmação é recusada)."""
    problemas: list[str] = []
    secoes = dict(secoes or {})
    por_chave = {c.chave: c for c in form.campos if c.conhecido}
    pedidos_norm: dict[str, str] = {}
    for k, v in secoes.items():
        chave = k if k in por_chave else chave_por_rotulo(k) or chave_por_ident(_ident(k))
        if chave is None or chave not in por_chave:
            disponiveis = ", ".join(por_chave) or "nenhum"
            problemas.append(f"Campo '{k}' não existe neste formulário. Campos: {disponiveis}.")
            continue
        if not isinstance(v, str):
            problemas.append(f"Campo '{k}': informe o texto (string).")
            continue
        pedidos_norm[chave] = v
    for d in form.desconhecidos:
        problemas.append(
            f"O formulário tem um campo que este servidor não conhece ({d}); por segurança a "
            "confirmação é recusada. Preencha pelo SIGAA."
        )

    dados: dict[str, Any] = {
        k: v for k, v in jsf.form_fields(form.form).items() if k not in form.desabilitados
    }
    campos_previa = []
    textos_finais: dict[str, str] = {}
    for c in form.campos:
        if c.chave in pedidos_norm:
            enviado = para_envio(pedidos_norm[c.chave], c.rico)
            exibido = pedidos_norm[c.chave].replace("\r\n", "\n").strip()
            origem = "informado"
        else:
            enviado = c.valor
            exibido = texto_visivel(c.valor, c.rico)
            origem = "mantido do SIGAA" if c.valor.strip() else "vazio"
        dados[c.nome] = enviado
        textos_finais[c.nome] = enviado
        n = caracteres_sigaa(enviado, c.rico)
        item: dict[str, Any] = {
            "chave": c.chave,
            "rotulo": c.rotulo,
            "texto": exibido,
            "caracteres": n,
            "limite": c.limite,
            "origem": origem,
        }
        if c.limite is not None and n > c.limite:
            item["excede_em"] = n - c.limite
            problemas.append(
                f"{c.rotulo}: {n} caracteres, acima do limite de {c.limite} do SIGAA "
                f"(excede em {n - c.limite})."
            )
        if especiais := fora_do_charset(exibido):
            item["caracteres_especiais"] = especiais
            if not c.rico:
                item["aviso"] = (
                    "Estes caracteres não existem no charset do SIGAA e viram &#NNNN; (cada um "
                    "conta vários caracteres); prefira aspas e travessões simples."
                )
        if exigir_completo and c.obrigatorio and n == 0:
            problemas.append(f"{c.rotulo}: campo obrigatório vazio.")
        campos_previa.append(item)

    opcoes: dict[str, Any] = {}
    tp = _grupo(form, "tipo_pesquisa")
    if tp is not None:
        if tipo_pesquisa:
            n = normalizar(tipo_pesquisa)
            palavra = "tecnolog" if "tecnolog" in n else "cientific" if "cientific" in n else None
            if palavra is None:
                problemas.append("tipo_pesquisa: use 'cientifica' ou 'tecnologica'.")
            elif (v := _opcao_radio(tp, palavra)) is not None:
                tp.marcados = [v]
        if tp.marcados:
            dados[tp.nome] = tp.marcados[0]
        opcoes["tipo_pesquisa"] = _rotulo_marcado(tp)
        if exigir_completo and not tp.marcados:
            problemas.append("Tipo de Pesquisa: informe tipo_pesquisa (cientifica/tecnologica).")
    elif tipo_pesquisa:
        problemas.append("Este formulário não tem o campo Tipo de Pesquisa.")
    pg = _grupo(form, "progresso")
    if pg is not None:
        if pesquisa_concluida is not None:
            if pg.desabilitado:
                problemas.append(
                    "Progresso da Pesquisa está bloqueado no SIGAA (já informado como "
                    "concluída); não informe pesquisa_concluida."
                )
            elif (
                v := _opcao_radio(pg, "conclu" if pesquisa_concluida else "andamento")
            ) is not None:
                pg.marcados = [v]
        if pg.marcados and not pg.desabilitado:
            dados[pg.nome] = pg.marcados[0]
        opcoes["progresso_pesquisa"] = _rotulo_marcado(pg)
        if exigir_completo and not pg.marcados:
            problemas.append("Progresso da Pesquisa: informe pesquisa_concluida (true/false).")
    elif pesquisa_concluida is not None:
        problemas.append("Este formulário não tem o campo Progresso da Pesquisa.")
    ods = _grupo(form, "ods")
    if ods is not None:
        if objetivos_ods is not None:
            valores, probs = escolher_ods(ods, objetivos_ods)
            problemas += probs
            ods.marcados = valores
        if ods.marcados:
            dados[ods.nome] = list(ods.marcados)
        else:
            dados.pop(ods.nome, None)
        opcoes["objetivos_ods"] = [r for v, r in ods.opcoes if v in ods.marcados]
        if exigir_completo and not ods.marcados:
            problemas.append(
                "Objetivos de Desenvolvimento Sustentável (ODS): informe ao menos um em "
                "objetivos_ods (veja as opções no formulário)."
            )
    elif objetivos_ods:
        problemas.append("Este formulário não tem o campo de Objetivos (ODS).")

    previa = {"campos": campos_previa, **({"opcoes": opcoes} if opcoes else {})}
    parametros = {
        "secoes": pedidos_norm,
        "conteudo_sha256": sha256_textos(textos_finais),
        "opcoes": {k: v for k, v in dados.items() if k in {g.nome for g in form.grupos}},
    }
    return Envio(dados=dados, previa=previa, problemas=problemas, parametros=parametros)


def descrever_formulario(form: Formulario) -> dict[str, Any]:
    """Formulário em JSON simples (para as ferramentas ``formulario_*``)."""
    campos = []
    for c in form.campos:
        texto = texto_visivel(c.valor, c.rico)
        campos.append(
            {
                "chave": c.chave,
                "rotulo": c.rotulo,
                "limite": c.limite,
                "obrigatorio": c.obrigatorio,
                "caracteres_atuais": caracteres_sigaa(c.valor, c.rico),
                "texto_atual": texto or None,
                **({"desconhecido": True} if not c.conhecido else {}),
            }
        )
    opcoes = {}
    for papel, g in ((p, _grupo(form, p)) for p in ("tipo_pesquisa", "progresso", "ods")):
        if g is None:
            continue
        opcoes[papel] = {
            "opcoes": [r for _, r in g.opcoes]
            if papel != "ods"
            else [{"valor": v, "rotulo": r} for v, r in g.opcoes],
            "marcado": [r for v, r in g.opcoes if v in g.marcados],
            **({"bloqueado": True} if g.desabilitado else {}),
        }
    return {
        "dados": form.info,
        "campos": campos,
        "opcoes": opcoes,
        "anexos_aceitos": [a.tipo for a in form.anexos],
        "campos_desconhecidos": form.desconhecidos,
    }


# --------------------------------------------------------------------------- relatório de IC


def normalizar_tipo(tipo: str) -> str:
    t = normalizar(tipo)
    if t.startswith("parcia"):
        return "parcial"
    if t.startswith("fina"):
        return "final"
    raise SigaaError(f"tipo '{tipo}' inválido: use 'parcial' ou 'final'.")


_PRAZO_RE = re.compile(r"prazo de envio que [ée] at[ée]\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)


async def abrir_planos_relatorio(
    nav: Navegador, tipo: str
) -> tuple[httpx.Response, list[tuple[PlanoEnvio, str]], list[str]]:
    r = await nav.get(URL_LISTAR_PLANOS[tipo])
    planos, msgs = parse_planos_relatorio(r.text)
    return r, planos, msgs


async def abrir_formulario_relatorio(
    nav: Navegador, tipo: str, plano: str
) -> tuple[PlanoEnvio, httpx.Response, Formulario]:
    """Lista os planos (Enviar) e abre o formulário do plano escolhido (GET popularEnvio)."""
    lista, planos, msgs = await abrir_planos_relatorio(nav, tipo)
    if not planos:
        raise SigaaError(
            f"Nenhum plano disponível para envio de relatório {tipo}: "
            + (" | ".join(msgs) or "o SIGAA não listou planos.")
        )
    escolhido = escolher_plano([p for p, _ in planos], plano)
    url = next(u for p, u in planos if p is escolhido)
    pagina = await nav.get(urljoin(str(lista.url), url))
    form = parse_formulario(pagina.text, tipo, str(pagina.url))
    if form is None:
        detalhe = (" | ".join(mensagens(pagina.text)) or "formulário não encontrado").rstrip(".")
        raise SigaaError(f"O SIGAA não abriu o formulário do relatório {tipo}: {detalhe}.")
    return escolhido, pagina, form


@ferramenta(SOMENTE_LEITURA)
async def formulario_relatorio_ic(plano: str | None = None, tipo: str = "parcial") -> Any:
    """Formulário de envio do relatório de Iniciação Científica (Pesquisa > Relatórios de
    Iniciação Científica > Relatórios Parciais/Finais > Enviar). Somente consulta.

    Sem ``plano``: lista os planos aceitos para envio (id, título, projeto, orientador, cota,
    modalidade, ``relatorio_submetido``) ou as mensagens do SIGAA (ex.: "Não foram
    encontrados planos de trabalho em andamento..."). Com ``plano``: abre o formulário e
    devolve os campos (``chave`` para ``enviar_relatorio_ic``, rótulo, limite de caracteres,
    obrigatoriedade, texto atual do rascunho), as opções (tipo de pesquisa, progresso, ODS),
    os anexos aceitos e o prazo de envio, quando a página informa.

    Args:
        plano: id do plano, código do projeto (se único) ou parte do título do plano.
        tipo: "parcial" ou "final".
    """
    tipo = normalizar_tipo(tipo)
    async with get_client().navegar() as nav:
        if not plano:
            _, planos, msgs = await abrir_planos_relatorio(nav, tipo)
            return {"tipo": tipo, "planos": to_dict([p for p, _ in planos]), "mensagens": msgs}
        escolhido, pagina, form = await abrir_formulario_relatorio(nav, tipo, plano)
    prazo = _PRAZO_RE.search(clean(soup_of(pagina.text).get_text(" ")))
    return {
        "tipo": tipo,
        "plano": to_dict(escolhido),
        **descrever_formulario(form),
        "acoes": {
            "rascunho": "gravar" in form.acoes,
            "enviar": "enviar" in form.acoes,
        },
        "prazo_envio": prazo.group(1) if prazo else None,
        "mensagens": mensagens(pagina.text),
    }


@ferramenta(ESCRITA)
async def enviar_relatorio_ic(
    plano: str,
    tipo: str,
    secoes: dict[str, str],
    arquivo: str | None = None,
    finalizar: bool = True,
    tipo_pesquisa: str | None = None,
    pesquisa_concluida: bool | None = None,
    objetivos_ods: list[str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Preenche e envia (ou grava como rascunho) o relatório parcial/final de Iniciação
    Científica de um plano (Pesquisa > Relatórios de IC > ... > Enviar) (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é feito: devolve uma prévia com TODOS os campos que serão
    enviados (texto completo, caracteres contados como o SIGAA x limite, origem: informado
    ou mantido do rascunho), opções, anexo e um token_confirmacao. Mostre a prévia ao
    usuário e só chame de novo com confirmar=true e o token_confirmacao da prévia após
    confirmação explícita. ``finalizar=true`` usa "Gravar e Enviar": o relatório vai
    OFICIALMENTE ao orientador e não pode mais ser editado; ``finalizar=false`` usa "Apenas
    Gravar (Rascunho)". Texto acima do limite, campo inexistente ou campo do formulário
    desconhecido impedem a confirmação. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com relatorios_ic(atualizar=true).

    Args:
        plano: id do plano (veja formulario_relatorio_ic), código do projeto (se único) ou
            parte do título do plano.
        tipo: "parcial" ou "final".
        secoes: textos por campo (chave de formulario_relatorio_ic, ex.: {"introducao":
            "...", "metodologia": "..."}); campos omitidos mantêm o texto atual do SIGAA.
            Parcial: atividades_realizadas, comparacao_plano, outras_atividades,
            resultados_preliminares. Final: resumo, palavras_chave, title, abstract,
            keywords, introducao, metodologia, resultados, conclusoes, referencias.
        arquivo: caminho de um anexo, só se o formulário tiver campo de arquivo.
        finalizar: true (padrão) = "Gravar e Enviar" ao orientador; false = rascunho.
        tipo_pesquisa: relatório final: "cientifica" ou "tecnologica".
        pesquisa_concluida: relatório final: true = concluída; false = em andamento.
        objetivos_ods: relatório final: ODS da Agenda 2030 (números, ex.: ["4", "9"], ou
            parte do texto); substitui a seleção atual.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    tipo = normalizar_tipo(tipo)
    if not isinstance(secoes, dict):
        raise SigaaError('secoes deve ser um objeto {"campo": "texto"}.')
    upload = preparar_upload(arquivo) if arquivo else None
    async with get_client().navegar() as nav:
        escolhido, pagina, form = await abrir_formulario_relatorio(nav, tipo, plano)
        envio = montar_envio(
            form,
            secoes,
            exigir_completo=finalizar,
            tipo_pesquisa=tipo_pesquisa,
            pesquisa_concluida=pesquisa_concluida,
            objetivos_ods=objetivos_ods,
        )
        problemas = list(envio.problemas)
        acao = "enviar" if finalizar else "gravar"
        if acao not in form.acoes:
            botao = "Gravar e Enviar" if finalizar else "Apenas Gravar (Rascunho)"
            problemas.append(
                f"O formulário não oferece o botão '{botao}' (o layout do SIGAA mudou?)."
            )
        files: dict[str, Any] | None = {} if form.multipart else None
        anexo_previa = None
        if upload is not None:
            alvo = form.anexos[0] if form.anexos else None
            if alvo is None:
                problemas.append(
                    "O formulário do relatório não tem campo de anexo; envie sem 'arquivo'."
                )
            else:
                files = {alvo.nome: (upload.nome, upload.conteudo, upload.mime)}
            anexo_previa = _anexo_previa(upload)
        envio.dados["dispatch"] = acao
        prazo = _PRAZO_RE.search(clean(soup_of(pagina.text).get_text(" ")))
        previa = {
            "relatorio": tipo,
            "acao": (
                "Gravar e Enviar (envio oficial ao orientador; o texto não poderá mais ser editado)"
                if finalizar
                else "Apenas Gravar (rascunho editável)"
            ),
            "plano": to_dict(escolhido),
            "dados": form.info,
            **envio.previa,
            "anexo": anexo_previa,
            "prazo_envio": prazo.group(1) if prazo else None,
        }
        sub = jsf.FormSubmission(url=form.action, data=envio.dados)

        async def executar() -> dict[str, Any]:
            resp = await nav.enviar(sub, files=files)
            res = resultado_operacao(resp.text)
            try:
                lista = await nav.get(leitura.URL_RELATORIOS[tipo])
                rels, _ = leitura.parse_relatorios(lista.text, tipo)
                res["relatorios_apos_envio"] = to_dict(rels)
            except (SigaaError, httpx.HTTPError):
                res["relatorios_apos_envio"] = None
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": tipo,
                "plano": escolhido.id,
                "acao": acao,
                **envio.parametros,
                "arquivo": str(upload.caminho) if upload else None,
                "sha256": upload.sha256 if upload else None,
            },
            executar=executar,
            aviso=AVISO_RELATORIO,
            consulta="relatorios_ic(atualizar=true)",
            cache_prefixo=CACHE,
            chave="enviado" if finalizar else "gravado",
            recusa="O SIGAA recusou o relatório",
        )


def _anexo_previa(upload: ArquivoUpload) -> dict[str, Any]:
    return {
        "arquivo": upload.nome,
        "tamanho_bytes": upload.tamanho,
        "mime": upload.mime,
        "sha256": upload.sha256,
    }


# --------------------------------------------------------------------------- trabalho no CIC


async def abrir_lista_cic(
    nav: Navegador,
) -> tuple[httpx.Response, CongressoCIC, list[tuple[PlanoEnvio, Tag]], list[str]]:
    r = await leitura.abrir_menu(nav, *MENU_SUBMETER_CIC)
    congresso, planos, msgs = parse_planos_cic(r.text)
    return r, congresso, planos, msgs


async def detalhar_titulos(nav: Navegador, planos: list[PlanoEnvio]) -> None:
    """Título de cada plano (detalhe do plano, GET ``wizard.do?dispatch=view``)."""
    for p in planos[:MAX_DETALHES]:
        if p.titulo or not p.id.isdigit():
            continue
        try:
            det = await nav.get(
                f"/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=view&obj.id={p.id}"
            )
        except (SigaaError, httpx.HTTPError):
            continue
        p.titulo = leitura.parse_detalhe_plano(det.text, leitura.PlanoIC()).titulo


def _confere_evento(congresso: CongressoCIC, evento: str | None) -> None:
    if not evento:
        return
    alvo = normalizar(evento)
    texto = normalizar(" ".join(x for x in (congresso.edicao, congresso.periodo) if x))
    numeros = re.sub(r"\D", " ", texto).split()
    if alvo not in texto and re.sub(r"\D", "", alvo) not in numeros:
        raise SigaaError(
            f"O congresso aberto para submissão é '{congresso.edicao}', não '{evento}'."
        )


def _fim_periodo(periodo: str | None) -> datetime | None:
    if periodo and (m := _PERIODO_RE.search(periodo)):
        return datetime.strptime(m.group(2), "%d/%m/%Y")
    return None


def parse_extra_cic(form: Formulario, html: str) -> dict[str, Any]:
    """Informações do formulário do CIC além dos campos: período de submissão, coautores,
    área de conhecimento, CPF exigido, arquivos já anexados e tamanho máximo do vídeo."""
    soup = soup_of(html)
    congresso = _congresso(soup)
    coautores = [clean(s.get_text(" ")) for s in form.form.select("ul#coAutores li span.nome")] or [
        clean(li.get_text(" ")) for li in form.form.select("ul#coAutores li")
    ]
    cpf = None
    for th in form.form.find_all("th"):
        if "cpf" in normalizar(th.get_text(" ")):
            tr = th.find_parent("tr")
            inp = (
                tr.find("input", attrs={"type": re.compile("^text$", re.IGNORECASE)})
                if tr
                else None
            )
            if inp is not None and not (inp.get("value") or "").strip():
                cpf = inp.get("name")
    area_select = None
    for sel in form.form.find_all("select"):
        tr = sel.find_parent("tr")
        if tr is not None and "area" in normalizar(tr.get_text(" ")):
            area_select = sel
    arquivos = []
    for t in form.form.find_all("table"):
        cap = t.find("caption")
        if cap is None or "arquivos ja adicionados" not in normalizar(cap.get_text(" ")):
            continue
        for tr in jsf.linhas_internas(t):
            tds = [clean(td.get_text(" ")) for td in tr.find_all("td", recursive=False)]
            if len(tds) >= 3 and tds[0]:
                arquivos.append({"nome": tds[0], "data": tds[1] or None, "tipo": tds[2] or None})
    tamanho = re.search(r"no m[áa]ximo\s*(\d+)\s*MB", soup.get_text(" "), re.IGNORECASE)
    return {
        "congresso": congresso,
        "coautores": coautores,
        "cpf_campo": cpf,
        "area_select": area_select,
        "arquivos_existentes": arquivos,
        "tamanho_maximo_video_mb": int(tamanho.group(1)) if tamanho else None,
    }


def _botao_submit(form: Tag, padrao: str) -> Tag | None:
    return jsf.botao_por_valor(form, padrao)


async def abrir_formulario_cic(
    nav: Navegador, plano: str, evento: str | None = None
) -> tuple[CongressoCIC, PlanoEnvio, httpx.Response, Formulario]:
    lista, congresso, planos, msgs = await abrir_lista_cic(nav)
    if not planos:
        raise SigaaError(
            "Nenhum plano disponível para submissão ao CIC: "
            + (" | ".join(msgs) or "o SIGAA não listou planos.")
        )
    _confere_evento(congresso, evento)
    so_planos = [p for p, _ in planos]
    try:
        escolhido = escolher_plano(so_planos, plano)
    except SigaaError:
        await detalhar_titulos(nav, so_planos)  # tenta pelo título do plano
        escolhido = escolher_plano(so_planos, plano)
    form_plano = next(f for p, f in planos if p is escolhido)
    pagina = await nav.enviar(submissao_abrir_plano_cic(form_plano, str(lista.url)))
    form = parse_formulario(pagina.text, "cic", str(pagina.url))
    if form is None:
        detalhe = (" | ".join(mensagens(pagina.text)) or "formulário não encontrado").rstrip(".")
        raise SigaaError(f"O SIGAA não abriu o formulário de submissão ao CIC: {detalhe}.")
    return congresso, escolhido, pagina, form


@ferramenta(SOMENTE_LEITURA)
async def formulario_trabalho_cic(evento: str | None = None, plano: str | None = None) -> Any:
    """Submissão de trabalho ao Congresso de Iniciação Científica (Pesquisa > Congresso de
    Iniciação Científica > Submeter Trabalho Completo). Somente consulta.

    Sem ``plano``: congresso aberto (edição, período, restrições) e os planos de trabalho
    que podem ser usados (id, projeto, título, orientador, modalidade, status), ou a
    mensagem do SIGAA (ex.: "Não há Congresso de Iniciação Científica ativo"). Com
    ``plano``: abre o formulário (o SIGAA o preenche com o relatório final) e devolve os
    campos (chave, rótulo, limite, texto atual), opções (tipo de pesquisa, progresso, ODS),
    coautores, arquivos já anexados e anexos aceitos (vídeo obrigatório e tamanho máximo).

    Args:
        evento: edição do congresso (ex.: "35º", "2026"); confere se é a aberta.
        plano: id do plano, código do projeto (se único) ou parte do título.
    """
    async with get_client().navegar() as nav:
        if not plano:
            _, congresso, planos, msgs = await abrir_lista_cic(nav)
            if planos:
                _confere_evento(congresso, evento)
            so_planos = [p for p, _ in planos]
            await detalhar_titulos(nav, so_planos)
            return {
                "congresso": to_dict(congresso) if planos else None,
                "planos": to_dict(so_planos),
                "mensagens": msgs,
            }
        congresso, escolhido, pagina, form = await abrir_formulario_cic(nav, plano, evento)
    extra = parse_extra_cic(form, pagina.text)
    return {
        "congresso": to_dict(extra["congresso"]),
        "plano": to_dict(escolhido),
        **descrever_formulario(form),
        "coautores": extra["coautores"],
        "arquivos_existentes": extra["arquivos_existentes"],
        "tamanho_maximo_video_mb": extra["tamanho_maximo_video_mb"],
        "cpf_exigido": extra["cpf_campo"] is not None,
        "area_a_escolher": [o for _, o in jsf.opcoes_select(extra["area_select"])]
        if extra["area_select"] is not None
        else None,
        "termo_imagem": TERMO_IMAGEM,
        "mensagens": mensagens(pagina.text),
    }


def _dados_cic(form: Formulario, envio: Envio) -> dict[str, Any]:
    dados = dict(envio.dados)
    botao = _botao_submit(form.form, r"Avan[çc]ar")
    if botao is not None:
        dados[botao["name"]] = botao.get("value", "")
    return dados


def _form_view_cic(html: str) -> Tag | None:
    """Página de conferência (``viewResumo``): termo de imagem + "Submeter Resumo"."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        if jsf.botao_por_valor(form, r"Submeter Resumo") is not None:
            return form
    return None


@ferramenta(ESCRITA)
async def submeter_trabalho_cic(
    plano: str,
    titulo: str,
    resumo: str,
    palavras_chave: str,
    secoes: dict[str, str] | None = None,
    autores: list[str] | None = None,
    arquivo: str | None = None,
    descricao_arquivo: str | None = None,
    tipo_pesquisa: str | None = None,
    pesquisa_concluida: bool | None = None,
    objetivos_ods: list[str] | None = None,
    aceitar_termo_imagem: bool = False,
    evento: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Submete o trabalho completo de um plano ao Congresso de Iniciação Científica (Pesquisa
    > Congresso de IC > Submeter Trabalho Completo) (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é feito: a prévia abre o formulário do plano (o SIGAA o
    preenche com o relatório final) e mostra TUDO o que será enviado: cada campo com texto
    completo, caracteres contados como o SIGAA x limite e origem (informado/mantido), opções,
    coautores, anexo (vídeo) e o termo de uso de imagem; devolve um token_confirmacao.
    Mostre a prévia ao usuário e só chame de novo com confirmar=true e o token_confirmacao
    da prévia após confirmação explícita. A submissão é OFICIAL (vai à comissão/orientador;
    um trabalho por autor por congresso). Texto acima do limite, campo inexistente ou campo
    desconhecido impedem a confirmação. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com trabalhos_cic(atualizar=true).

    Args:
        plano: id do plano (veja formulario_trabalho_cic), código do projeto (se único) ou
            parte do título do plano.
        titulo: título do trabalho (até 200 caracteres).
        resumo: resumo em português (até 1500).
        palavras_chave: palavras-chave (até 70).
        secoes: demais campos (title, abstract, keywords, introducao, metodologia,
            resultados, conclusoes, referencias); omitidos mantêm o texto atual do SIGAA.
        autores: coautores esperados (nomes). Incluir/remover coautores não é feito por
            aqui: se a lista não bater com a do formulário, a prévia aponta o problema.
        arquivo: vídeo de divulgação (MP4; obrigatório se ainda não houver vídeo anexado).
        descricao_arquivo: título do vídeo (obrigatório com ``arquivo``).
        tipo_pesquisa: "cientifica" ou "tecnologica".
        pesquisa_concluida: true = concluída; false = em andamento.
        objetivos_ods: ODS da Agenda 2030 (números ou parte do texto).
        aceitar_termo_imagem: true somente se o usuário leu e aceita o termo de autorização
            de uso de imagem, voz e vídeo (exigido pelo SIGAA).
        evento: edição do congresso esperada (ex.: "2026"); confere antes de enviar.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    if secoes is not None and not isinstance(secoes, dict):
        raise SigaaError('secoes deve ser um objeto {"campo": "texto"}.')
    upload = preparar_upload(arquivo) if arquivo else None
    textos = {
        **(secoes or {}),
        "titulo": titulo,
        "resumo": resumo,
        "palavras_chave": palavras_chave,
    }
    async with get_client().navegar() as nav:
        congresso, escolhido, pagina, form = await abrir_formulario_cic(nav, plano, evento)
        extra = parse_extra_cic(form, pagina.text)
        envio = montar_envio(
            form,
            textos,
            exigir_completo=True,
            tipo_pesquisa=tipo_pesquisa,
            pesquisa_concluida=pesquisa_concluida,
            objetivos_ods=objetivos_ods,
        )
        problemas = list(envio.problemas)
        if _botao_submit(form.form, r"Avan[çc]ar") is None:
            problemas.append("Botão 'Avançar >>' não encontrado (o layout do SIGAA mudou?).")
        if not aceitar_termo_imagem:
            problemas.append(
                "O SIGAA exige aceitar o termo de autorização de uso de imagem, voz e vídeo: "
                "mostre 'termo_imagem' ao usuário e, se ele aceitar, use "
                "aceitar_termo_imagem=true."
            )
        if extra["cpf_campo"] is not None:
            problemas.append(
                "O SIGAA pede o CPF do autor neste formulário; preencha a submissão pelo SIGAA."
            )
        if extra["area_select"] is not None:
            problemas.append(
                "A área de conhecimento do plano está indefinida e o SIGAA pede para escolher; "
                "faça a submissão pelo SIGAA."
            )
        coautores = extra["coautores"]
        if autores is not None:
            pedidos = {normalizar(a) for a in autores if clean(a)}
            atuais = {normalizar(a) for a in coautores}
            if pedidos != atuais:
                problemas.append(
                    "Os coautores informados não batem com os do formulário "
                    f"({', '.join(coautores) or 'nenhum'}). Incluir/remover coautores não é "
                    "feito por este servidor; ajuste pelo SIGAA ou informe a lista atual."
                )
        fim = _fim_periodo(congresso.periodo_submissao or extra["congresso"].periodo_submissao)
        if fim is not None and fim.date() < hoje_sigaa():
            problemas.append(
                "O período de submissão do congresso terminou em "
                f"{fim:%d/%m/%Y}; o SIGAA não aceitará o envio."
            )
        video = next((a for a in form.anexos if a.tipo == "video"), None)
        anexo_previa = None
        if upload is not None:
            anexo_previa = {**_anexo_previa(upload), "titulo": descricao_arquivo}
            if video is None or video.link_adicionar is None:
                problemas.append("O formulário não tem campo para anexar o vídeo.")
            if not upload.mime.startswith("video/"):
                problemas.append(
                    f"O anexo deve ser um vídeo (MP4); '{upload.nome}' é {upload.mime}."
                )
            limite_mb = extra["tamanho_maximo_video_mb"]
            if limite_mb and upload.tamanho > limite_mb * 1024 * 1024:
                problemas.append(
                    f"O vídeo tem {upload.tamanho / 1024 / 1024:.1f} MB; o máximo do SIGAA é "
                    f"{limite_mb} MB."
                )
            if not clean(descricao_arquivo):
                problemas.append("Informe descricao_arquivo (título do vídeo).")
        elif video is not None and not extra["arquivos_existentes"]:
            problemas.append(
                "O SIGAA exige um vídeo de divulgação (MP4) anexado: informe 'arquivo' e "
                "'descricao_arquivo'."
            )
        previa = {
            "congresso": to_dict(extra["congresso"]),
            "plano": to_dict(escolhido),
            "dados": form.info,
            **envio.previa,
            "coautores": coautores,
            "arquivos_ja_anexados": extra["arquivos_existentes"],
            "anexo": anexo_previa,
            "termo_imagem": TERMO_IMAGEM,
            "termo_aceito": aceitar_termo_imagem,
        }
        dados = _dados_cic(form, envio)

        async def executar() -> dict[str, Any]:
            try:
                form_atual = form
                dados_atuais = dados
                if upload is not None and video is not None and video.link_adicionar is not None:
                    acao = jsf.parse_jsfcljs(video.link_adicionar.get("onclick", ""))
                    up = dict(envio.dados)
                    if video.descricao_nome:
                        up[video.descricao_nome] = clean(descricao_arquivo)
                    up.update(acao.params if acao else {})
                    r = await nav.enviar(
                        jsf.FormSubmission(url=form.action, data=up),
                        files={video.nome: (upload.nome, upload.conteudo, upload.mime)},
                    )
                    novo = parse_formulario(r.text, "cic", str(r.url))
                    ok = resultado_operacao(r.text)
                    if novo is None or ok["confirmado"] is False:
                        raise SigaaError(
                            "O SIGAA não aceitou o vídeo; NADA foi submetido: "
                            + ("; ".join(ok["mensagens"]) or "resposta inesperada")
                        )
                    form_atual = novo
                    reenvio = montar_envio(
                        novo,
                        textos,
                        exigir_completo=True,
                        tipo_pesquisa=tipo_pesquisa,
                        pesquisa_concluida=pesquisa_concluida,
                        objetivos_ods=objetivos_ods,
                    )
                    if reenvio.problemas:  # a página mudou depois do anexo: não arrisca
                        raise SigaaError(
                            "O formulário voltou diferente depois de anexar o vídeo; NADA foi "
                            "submetido: " + " ".join(reenvio.problemas)
                        )
                    dados_atuais = _dados_cic(novo, reenvio)
                r = await nav.enviar(
                    jsf.FormSubmission(url=form_atual.action, data=dados_atuais), files={}
                )
                view = _form_view_cic(r.text)
                if view is None:
                    msgs = mensagens(r.text)
                    raise SigaaError(
                        "O SIGAA não aceitou os dados do trabalho; NADA foi submetido: "
                        + ("; ".join(msgs) or "a página de conferência não abriu")
                    )
            except httpx.HTTPError as e:
                raise SigaaError(
                    "Falha de comunicação antes da submissão final; NADA foi submetido "
                    f"({type(e).__name__})."
                ) from e
            dados_view = jsf.form_fields(view)
            termo = view.find("input", attrs={"type": re.compile("^checkbox$", re.IGNORECASE)})
            if termo is not None and termo.get("name"):
                dados_view[termo["name"]] = termo.get("value", "on")
            botao = jsf.botao_por_valor(view, r"Submeter Resumo")
            dados_view[botao["name"]] = botao.get("value", "")
            url = urljoin(str(r.url), view.get("action") or str(r.url))
            resp = await nav.enviar(jsf.FormSubmission(url=url, data=dados_view))
            res = resultado_operacao(resp.text)
            if res["confirmado"] is None and "comprovante" in normalizar(
                soup_of(resp.text).get_text(" ")
            ):
                res["confirmado"] = True
            try:
                lista = await nav.get(leitura.URL_TRABALHOS_CIC)
                trabalhos, _ = leitura.parse_trabalhos_cic(lista.text)
                alvo = normalizar(titulo)
                res["trabalho_registrado"] = next(
                    (to_dict(t) for t in trabalhos if normalizar(t.titulo) == alvo), None
                )
            except (SigaaError, httpx.HTTPError):
                res["trabalho_registrado"] = None
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "plano": escolhido.id,
                "evento": extra["congresso"].edicao or congresso.edicao,
                **envio.parametros,
                "autores": sorted(coautores),
                "arquivo": str(upload.caminho) if upload else None,
                "sha256": upload.sha256 if upload else None,
                "descricao_arquivo": descricao_arquivo if upload else None,
                "termo": aceitar_termo_imagem,
            },
            executar=executar,
            aviso=AVISO_CIC,
            consulta="trabalhos_cic(atualizar=true)",
            cache_prefixo=CACHE,
            chave="submetido",
            recusa="O SIGAA recusou a submissão",
        )


# --------------------------------------------------------------------------- justificativa


def _titulo_corresponde(trabalho: str, titulo: str | None, codigo: str | None = None) -> bool:
    a, b = normalizar(trabalho), normalizar(titulo)
    if not a or not b:
        return False
    return a == b or a in b or b in a or (codigo is not None and a == normalizar(codigo))


@ferramenta(ESCRITA)
async def justificar_ausencia_cic(
    trabalho: str,
    justificativa: str,
    arquivo: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Justifica a ausência do autor na apresentação do trabalho no Congresso de Iniciação
    Científica (Pesquisa > Congresso de IC > Justificar Ausência - Autor) (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é feito: a prévia abre o formulário (só disponível no período
    de justificativa do congresso) e mostra edição, título do trabalho, o texto completo da
    justificativa com caracteres x limite (1000) e o anexo; devolve um token_confirmacao.
    Mostre a prévia ao usuário e só chame de novo com confirmar=true e o token_confirmacao
    da prévia após confirmação explícita. A justificativa é registrada oficialmente para a
    comissão e só pode ser feita uma vez. Fora do período o SIGAA recusa (a mensagem vem em
    ``erro``). Se a resposta trouxer resultado_incerto, NÃO repita: confira no SIGAA (ou com
    trabalhos_cic(atualizar=true)).

    Args:
        trabalho: título (ou parte) ou código do trabalho, para conferir que o SIGAA abriu
            a justificativa do trabalho certo.
        justificativa: motivo da ausência (até 1000 caracteres).
        arquivo: comprovante (atestado, declaração...) em PDF ou imagem (opcional).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    upload = preparar_upload(arquivo) if arquivo else None
    async with get_client().navegar() as nav:
        pagina = await leitura.abrir_menu(nav, *MENU_JUSTIFICAR)
        form = parse_formulario(pagina.text, "justificativa", str(pagina.url))
        if form is None:
            detalhe = (" | ".join(mensagens(pagina.text)) or "formulário não encontrado").rstrip(
                "."
            )
            raise SigaaError(f"O SIGAA não abriu a justificativa de ausência: {detalhe}.")
        envio = montar_envio(form, {"justificativa": justificativa}, exigir_completo=True)
        problemas = list(envio.problemas)
        titulo = next((v for k, v in form.info.items() if "titulo" in normalizar(k)), None)
        edicao = next((v for k, v in form.info.items() if "edicao" in normalizar(k)), None)
        if not _titulo_corresponde(trabalho, titulo):
            codigo = None
            try:
                lista = await nav.get(leitura.URL_TRABALHOS_CIC)
                trabalhos, _ = leitura.parse_trabalhos_cic(lista.text)
                codigo = next(
                    (t.codigo for t in trabalhos if _titulo_corresponde(t.titulo, titulo)), None
                )
            except (SigaaError, httpx.HTTPError):
                codigo = None
            if not _titulo_corresponde(trabalho, titulo, codigo):
                problemas.append(
                    f"O SIGAA abriu a justificativa do trabalho '{titulo}', que não corresponde "
                    f"a '{trabalho}'."
                )
        botao = _botao_submit(form.form, r"^\s*Cadastrar")
        if botao is None:
            problemas.append("Botão 'Cadastrar' não encontrado (o layout do SIGAA mudou?).")
        files: dict[str, Any] | None = {} if form.multipart else None
        anexo_previa = None
        if upload is not None:
            anexo_previa = _anexo_previa(upload)
            if not form.anexos:
                problemas.append("O formulário de justificativa não tem campo de arquivo.")
            else:
                files = {form.anexos[0].nome: (upload.nome, upload.conteudo, upload.mime)}
        dados = dict(envio.dados)
        if botao is not None:
            dados[botao["name"]] = botao.get("value", "")
        previa = {
            "congresso": edicao,
            "trabalho": titulo,
            **envio.previa,
            "anexo": anexo_previa,
        }
        sub = jsf.FormSubmission(url=form.action, data=dados)

        async def executar() -> dict[str, Any]:
            resp = await nav.enviar(sub, files=files)
            return resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "trabalho": titulo,
                "congresso": edicao,
                **envio.parametros,
                "arquivo": str(upload.caminho) if upload else None,
                "sha256": upload.sha256 if upload else None,
            },
            executar=executar,
            aviso=AVISO_JUSTIFICATIVA,
            consulta="trabalhos_cic(atualizar=true)",
            cache_prefixo=CACHE,
            chave="justificado",
            recusa="O SIGAA recusou a justificativa",
        )
