"""Fóruns da turma virtual (Turma > Fóruns) e o Fórum do curso (portal do discente).

Mapeamento em ``docs/features/foruns.md``. Páginas:

* turma: ``/sigaa/ava/ForumTurma/lista.jsf`` (lista de fóruns, ``table.listing``) →
  ``/sigaa/ava/Foruns/view.jsf`` (dados do fórum em ``table.formAva`` + tópicos em
  ``table.listing``) → ``/sigaa/ava/Foruns/Mensagem/view.jsf`` (tópico em ``table.formAva`` +
  respostas em ``span[id*=comConteudo]``; paginação num ``<form>`` aninhado);
* curso: portal → "Ver todos os tópicos" → ``/sigaa/graduacao/ForumCurso/listar.jsf``
  (``table.listagem``, paginação por ``<select>``) → ``/sigaa/graduacao/ForumCurso/mostrar.jsf``
  (mensagens em ``table.formulario``: ``tr.bg-claro`` + linha seguinte com o texto).

Leitura e **escrita** (novo tópico / resposta). Toda escrita exige ``confirmar=True``; sem ele
só há prévia. Autores saem só com o nome exibido (matrícula e e-mail são removidos).
"""

from __future__ import annotations

import html as html_lib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, cached, erro, get_client, invalidar_cache, mcp
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, clean_multiline, extract_messages, soup_of

#: Horário de Rondônia (UTC-4), usado nas datas do SIGAA da UNIR.
FUSO_SIGAA = timezone(timedelta(hours=-4))
LIMITE_PADRAO = 30
LIMITE_MAXIMO = 100
#: Páginas de mensagens lidas por tópico (cada página = 1 requisição).
MAX_PAGINAS_MENSAGENS = 10
#: Páginas da lista de tópicos do fórum do curso lidas por consulta.
MAX_PAGINAS_CURSO = 3
#: Limite do campo "Título" do SIGAA (``maxlength`` do novo tópico do fórum do curso).
TAMANHO_MAX_TITULO = 100
TAMANHO_MAX_TEXTO = 20000

_DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_EMAIL_RE = re.compile(r"\S+@\S+")
_MATRICULA_FIM_RE = re.compile(r"\s+-\s+[\d,\s]*$")
_NUMERO_RE = re.compile(r"^#\s*(\d+)$")
_REGISTROS_RE = re.compile(r"(\d+)\s+Registro\(s\)\s+Encontrado", re.IGNORECASE)
_PAGINA_RE = re.compile(r"P[áa]gina\s+(\d+)\s*/\s*(\d+)", re.IGNORECASE)

AVISO_PUBLICO = (
    "A mensagem fica PÚBLICA para {publico} (com o seu nome) e o sigaa-mcp não consegue "
    "apagá-la depois. NADA foi publicado. Mostre esta prévia ao usuário e peça confirmação "
    "explícita; só então chame {ferramenta} de novo com confirmar=true."
)


# --------------------------------------------------------------------------- modelos


@dataclass
class Forum:
    """Linha de 'Turma > Fóruns' (ou cabeçalho do fórum aberto)."""

    numero: int
    titulo: str
    descricao: str | None = None
    tipo: str | None = None
    autor: str | None = None
    topicos: int | None = None
    mensagens: int | None = None
    ultima_mensagem: str | None = None  # ISO 8601
    criado_em: str | None = None  # ISO 8601
    inicio: str | None = None
    fim: str | None = None
    aula: str | None = None
    compartilhado: bool = False


@dataclass
class TopicoForum:
    numero: int
    titulo: str
    autor: str | None = None
    respostas: int | None = None
    ultima_postagem: str | None = None  # ISO 8601
    autor_ultima_postagem: str | None = None


@dataclass
class Mensagem:
    autor: str | None
    data: str | None  # ISO 8601 (horário de Rondônia, -04:00)
    texto: str
    titulo: str | None = None
    anexo: bool = False


@dataclass
class ListaForuns:
    foruns: list[tuple[Forum, Tag | None]] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class PaginaForum:
    """Fórum aberto: dados, tópicos e se o SIGAA oferece "Cadastrar tópico"."""

    forum: Forum
    topicos: list[tuple[TopicoForum, Tag | None]] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)
    permite_novo_topico: bool = False


@dataclass
class PaginaMensagens:
    """Uma página de mensagens de um tópico (turma ou curso)."""

    titulo: str | None
    mensagens: list[Mensagem] = field(default_factory=list)
    pagina: int | None = None
    total_paginas: int | None = None
    total_registros: int | None = None
    tem_proxima: bool = False
    sem_conteudo: bool = False  # respostas listadas só com título (ordem "lista")
    permite_responder: bool = False
    avisos: list[str] = field(default_factory=list)


@dataclass
class ListaTopicosCurso:
    nome: str | None = None
    descricao: str | None = None
    topicos: list[tuple[TopicoForum, Tag | None]] = field(default_factory=list)
    total: int | None = None
    paginas: list[str] = field(default_factory=list)  # valores do <select> de páginas
    pagina_atual: str | None = None
    mensagens: list[str] = field(default_factory=list)


def publico(obj: Any) -> Any:
    """Dataclass/lista -> dict JSON (sem Tags do BeautifulSoup)."""
    if isinstance(obj, list):
        return [publico(o) for o in obj]
    if isinstance(obj, tuple):
        return publico(obj[0])
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    return obj


# --------------------------------------------------------------------------- utilitários puros


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _norm(s: str | None) -> str:
    return _sem_acento(clean(s)).casefold()


def _int(s: str | None) -> int | None:
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


def _vazio(s: str | None) -> str | None:
    s = clean(s)
    return None if s in {"", "-", "--", "----"} else s


def data_iso(texto: str | None) -> str | None:
    """'dd/mm/aaaa[ hh:mm[:ss]]' -> ISO 8601 com o fuso do SIGAA (só a data se não houver hora)."""
    m = _DATA_RE.search(texto or "")
    if not m:
        return None
    d, mes, a, h, mi, s = m.groups()
    try:
        if h is None:
            return datetime(int(a), int(mes), int(d)).date().isoformat()
        dt = datetime(int(a), int(mes), int(d), int(h), int(mi), int(s or 0), tzinfo=FUSO_SIGAA)
    except ValueError:
        return None
    return dt.isoformat(timespec="seconds" if s else "minutes")


def nome_autor(texto: str | None) -> str | None:
    """Só o nome exibido: remove 'Postado por:'/'por', matrícula(s) e e-mail."""
    t = clean(texto)
    t = re.sub(r"^(postado\s+por:?|por)\s+", "", t, flags=re.IGNORECASE)
    t = _EMAIL_RE.sub("", t)
    t = _MATRICULA_FIM_RE.sub("", t)
    t = re.sub(r"\b\d{6,}\b", "", t)
    t = clean(t).strip(" -,")
    return t or None


def texto_para_html(texto: str) -> str:
    """Texto simples -> HTML do editor da turma virtual (escapa e preserva quebras de linha)."""
    paragrafos = [p for p in re.split(r"\n\s*\n", texto.strip()) if p.strip()]
    return "".join(
        "<p>" + html_lib.escape(p.strip()).replace("\n", "<br />") + "</p>" for p in paragrafos
    )


def _sem_avisos_globais(mensagens: list[str]) -> list[str]:
    """Remove avisos que aparecem em toda página (ex.: reinício do sistema às 22:00)."""
    return [m for m in mensagens if "será reiniciado" not in m.casefold()]


def _mensagens_pagina(soup: BeautifulSoup) -> list[str]:
    return _sem_avisos_globais(extract_messages(soup))


def _cabecalho(tabela: Tag) -> list[str]:
    ths = tabela.select("thead th") or (
        tabela.find("tr").find_all("th") if tabela.find("tr") else []
    )
    return [_norm(th.get_text(" ")) for th in ths]


def _coluna(cab: list[str], *prefixos: str) -> int | None:
    for p in prefixos:
        for i, c in enumerate(cab):
            if c.startswith(p):
                return i
    return None


def _celula(tds: list[Tag], i: int | None) -> Tag | None:
    return tds[i] if i is not None and i < len(tds) else None


def _texto(td: Tag | None) -> str | None:
    return _vazio(td.get_text(" ")) if td is not None else None


def _link_jsf(no: Tag | None) -> Tag | None:
    if no is None:
        return None
    return next((a for a in no.find_all("a", onclick=True) if "jsfcljs" in a["onclick"]), None)


def _pares_th_td(tabela: Tag) -> dict[str, Tag]:
    """``<tr><th>Rótulo:</th><td>valor</td></tr>`` -> {rótulo normalizado sem ':': td}."""
    out: dict[str, Tag] = {}
    for tr in tabela.find_all("tr"):
        th, td = tr.find("th"), tr.find("td")
        if th is not None and td is not None:
            out.setdefault(_norm(th.get_text(" ")).rstrip(":").strip(), td)
    return out


def _texto_mensagem(td: Tag) -> tuple[str, bool]:
    """Texto de uma célula de mensagem, sem links de anexo; devolve (texto, tem_anexo)."""
    copia = BeautifulSoup(str(td), "html.parser")
    anexo = False
    for a in copia.find_all("a"):
        if "idArquivo" in (a.get("onclick") or "") or "anexo" in _norm(a.get_text(" ")):
            anexo = True
            a.decompose()
    raiz = copia.find(td.name) or copia
    return clean_multiline(raiz), anexo


def escolher(itens: list[tuple[Any, Any]], alvo: str, rotulo: str, dica: str) -> tuple[Any, Any]:
    """Escolhe pelo número ('#2'), título exato ou trecho único do título.

    ``itens``: pares (objeto com ``numero``/``titulo``, extra). Ambíguo ou ausente lança
    ``SigaaError`` listando as opções numeradas.
    """
    a = clean(alvo)
    if not a:
        raise SigaaError(f"Informe o título (ou '#número') do {rotulo}.")
    if m := _NUMERO_RE.match(a):
        n = int(m.group(1))
        for item in itens:
            if item[0].numero == n:
                return item
        raise SigaaError(f"Não há {rotulo} #{n}. Opções: {_opcoes(itens)}")
    alvo_n = _norm(a)
    exatos = [i for i in itens if _norm(i[0].titulo) == alvo_n]
    candidatos = exatos or [i for i in itens if alvo_n in _norm(i[0].titulo)]
    if len(candidatos) == 1:
        return candidatos[0]
    if not candidatos:
        raise SigaaError(
            f"{rotulo.capitalize()} '{alvo}' não encontrado. Opções: {_opcoes(itens) or '(nenhum)'}"
            f". {dica}"
        )
    raise SigaaError(
        f"{rotulo.capitalize()} '{alvo}' é ambíguo; use o número (ex.: '#"
        f"{candidatos[0][0].numero}'). Opções: {_opcoes(candidatos)}"
    )


def _opcoes(itens: list[tuple[Any, Any]], maximo: int = 25) -> str:
    partes = []
    for obj, _ in itens[:maximo]:
        extra = ", ".join(
            x for x in (getattr(obj, "autor", None), getattr(obj, "ultima_postagem", None)) if x
        )
        partes.append(f"#{obj.numero} '{obj.titulo}'" + (f" ({extra})" if extra else ""))
    if len(itens) > maximo:
        partes.append(f"... (+{len(itens) - maximo})")
    return "; ".join(partes)


def _limite(limite: int) -> int:
    try:
        n = int(limite)
    except (TypeError, ValueError):
        n = LIMITE_PADRAO
    return max(1, min(n, LIMITE_MAXIMO))


# --------------------------------------------------------------------------- parsers: turma


def parse_lista_foruns(html: str) -> ListaForuns:
    """'Turma > Fóruns' (``/sigaa/ava/ForumTurma/lista.jsf``)."""
    soup = soup_of(html)
    legendas = [lg for lg in soup.find_all("legend") if _norm(lg.get_text(" ")) == "foruns"]
    fieldset = legendas[0].find_parent("fieldset") if legendas else None
    if fieldset is None:
        raise SigaaError("Página de fóruns da turma não reconhecida (o SIGAA mudou?).")
    lista = ListaForuns(mensagens=_mensagens_pagina(soup))
    tabelas = fieldset.select("table.listing")
    if not tabelas:
        vazio = fieldset.select_one("p.empty-listing")
        if vazio is None:
            raise SigaaError("Lista de fóruns sem tabela nem mensagem (o SIGAA mudou?).")
        if (t := clean(vazio.get_text(" "))) not in lista.mensagens:
            lista.mensagens.append(t)
        return lista
    for tabela in tabelas:
        fs = tabela.find_parent("fieldset")
        leg = _norm(fs.legend.get_text(" ")) if fs is not None and fs.legend else ""
        compartilhado = "compartilhad" in leg
        cab = _cabecalho(tabela)
        i_tit = _coluna(cab, "titulo", "forum", "nome")
        i_tit = 0 if i_tit is None else i_tit
        cols = {
            "tipo": _coluna(cab, "tipo"),
            "topicos": _coluna(cab, "topicos"),
            "mensagens": _coluna(cab, "mensagens", "respostas"),
            "ultima": _coluna(cab, "ultima"),
            "autor": _coluna(cab, "autor"),
            "criado": _coluna(cab, "criado"),
            "inicio": _coluna(cab, "inicio"),
            "fim": _coluna(cab, "fim"),
        }
        corpo = tabela.find("tbody") or tabela
        for tr in corpo.find_all("tr", recursive=False):
            tds = tr.find_all("td", recursive=False)
            td_tit = _celula(tds, i_tit)
            if td_tit is None:
                continue
            link = _link_jsf(td_tit)
            titulo = clean(link.get_text(" ")) if link else clean(td_tit.get_text(" "))
            if not titulo:
                continue
            aula = None
            copia = BeautifulSoup(str(td_tit), "html.parser")
            if (b := copia.find("b", string=re.compile("Aula", re.IGNORECASE))) is not None:
                if (i_el := b.find_next_sibling("i")) is not None:
                    aula = _vazio(i_el.get_text(" "))
                    i_el.decompose()
                b.decompose()
            for a in copia.find_all("a"):
                a.decompose()
            ultima = _celula(tds, cols["ultima"])
            lista.foruns.append(
                (
                    Forum(
                        numero=len(lista.foruns) + 1,
                        titulo=titulo,
                        descricao=_vazio(copia.get_text(" ")),
                        tipo=_texto(_celula(tds, cols["tipo"])),
                        autor=nome_autor(_texto(_celula(tds, cols["autor"]))),
                        topicos=_int(_texto(_celula(tds, cols["topicos"]))),
                        mensagens=_int(_texto(_celula(tds, cols["mensagens"]))),
                        ultima_mensagem=data_iso(_texto(ultima)),
                        criado_em=data_iso(_texto(_celula(tds, cols["criado"]))),
                        inicio=data_iso(_texto(_celula(tds, cols["inicio"]))),
                        fim=data_iso(_texto(_celula(tds, cols["fim"]))),
                        aula=aula,
                        compartilhado=compartilhado,
                    ),
                    link,
                )
            )
    return lista


def _ultima(td: Tag | None) -> tuple[str | None, str | None]:
    """Célula 'Última Mensagem': 'NOME<br/>dd/mm/aaaa hh:mm:ss' -> (autor, data ISO)."""
    if td is None:
        return None, None
    linhas = clean_multiline(td).split("\n")
    data = data_iso(" ".join(linhas))
    nomes = [ln for ln in linhas if not _DATA_RE.search(ln)]
    return (nome_autor(nomes[0]) if nomes else None), data


def _parse_tabela_topicos(tabela: Tag) -> list[tuple[TopicoForum, Tag | None]]:
    cab = _cabecalho(tabela)
    i_tit = _coluna(cab, "titulo", "topico", "mensagem", "assunto")
    i_tit = 0 if i_tit is None else i_tit
    i_autor = _coluna(cab, "autor")
    i_resp = _coluna(cab, "respostas")
    i_ult = _coluna(cab, "ultima")
    itens: list[tuple[TopicoForum, Tag | None]] = []
    corpo = tabela.find("tbody") or tabela
    for tr in corpo.find_all("tr", recursive=False):
        tds = tr.find_all("td", recursive=False)
        td_tit = _celula(tds, i_tit)
        if td_tit is None:
            continue
        link = _link_jsf(td_tit)
        titulo = clean((link or td_tit).get_text(" "))
        if not titulo:
            continue
        autor_ult, data_ult = _ultima(_celula(tds, i_ult))
        itens.append(
            (
                TopicoForum(
                    numero=len(itens) + 1,
                    titulo=titulo,
                    autor=nome_autor(_texto(_celula(tds, i_autor))),
                    respostas=_int(_texto(_celula(tds, i_resp))),
                    ultima_postagem=data_ult,
                    autor_ultima_postagem=autor_ult,
                ),
                link,
            )
        )
    return itens


def parse_forum(html: str, numero: int = 1) -> PaginaForum:
    """Fórum aberto (``/sigaa/ava/Foruns/view.jsf``): dados + tópicos."""
    soup = soup_of(html)
    tab = soup.select_one("table.formAva")
    if tab is None:
        raise SigaaError("Página do fórum não reconhecida (o SIGAA mudou?).")
    campos = _pares_th_td(tab)

    def v(*chaves: str) -> str | None:
        for c in chaves:
            if c in campos:
                return _vazio(clean_multiline(campos[c]).replace("\n", " "))
        return None

    forum = Forum(
        numero=numero,
        titulo=v("titulo") or "",
        descricao=_vazio(clean_multiline(campos["descricao"])) if "descricao" in campos else None,
        tipo=v("tipo"),
        autor=nome_autor(v("autor(a)", "autor")),
        criado_em=data_iso(v("criado em")),
        inicio=data_iso(v("inicio")),
        fim=data_iso(v("fim")),
        aula=v("topico de aula"),
    )
    pagina = PaginaForum(forum=forum, mensagens=_mensagens_pagina(soup))
    tabela = next((t for t in soup.select("table.listing") if t is not tab), None)
    if tabela is not None:
        pagina.topicos = _parse_tabela_topicos(tabela)
    elif (vazio := soup.select_one("p.empty-listing")) is not None and (
        t := clean(vazio.get_text(" "))
    ) not in pagina.mensagens:
        pagina.mensagens.append(t)
    forum.topicos = len(pagina.topicos)
    pagina.permite_novo_topico = botao_novo_topico(soup) is not None
    return pagina


def botao_novo_topico(soup: BeautifulSoup) -> Tag | None:
    """Botão "Cadastrar <Tópico>" do fórum da turma (``*:cmdNovoTopico``)."""
    for inp in soup.find_all("input", attrs={"type": "submit"}):
        nome = inp.get("name") or ""
        valor = _norm(inp.get("value"))
        if nome.endswith("cmdNovoTopico") or (
            valor.startswith("cadastrar") and "forum" not in valor
        ):
            return inp
    return None


def botao_responder(soup: BeautifulSoup) -> Tag | None:
    """Botão "Responder <Tópico>" do tópico da turma (``*:cmdResponderNoTopico``)."""
    for inp in soup.find_all("input", attrs={"type": "submit"}):
        if (inp.get("name") or "").endswith("cmdResponderNoTopico") or _norm(
            inp.get("value")
        ).startswith("responder"):
            return inp
    return None


def _soup_formulario(html: str) -> BeautifulSoup:
    """Soup para montar POSTs: ``html.parser`` mantém ``<form>`` aninhado dentro do externo
    (o lxml fecha o externo e perde o ViewState), como o navegador faz ao enviar."""
    return BeautifulSoup(html, "html.parser")


def parse_topico_turma(html: str) -> PaginaMensagens:
    """Tópico do fórum da turma (``/sigaa/ava/Foruns/Mensagem/view.jsf``)."""
    soup = _soup_formulario(html)
    tab = soup.select_one("table.formAva")
    if tab is None:
        raise SigaaError("Página do tópico não reconhecida (o SIGAA mudou?).")
    campos = _pares_th_td(tab)
    titulo = _vazio(campos["assunto"].get_text(" ")) if "assunto" in campos else None
    pagina = PaginaMensagens(titulo=titulo, avisos=_mensagens_pagina(soup))
    if "mensagem" in campos:
        texto, anexo = _texto_mensagem(campos["mensagem"])
        autor = campos.get("autor(a)") or campos.get("autor")
        criado = campos.get("criado em")
        pagina.mensagens.append(
            Mensagem(
                autor=nome_autor(autor.get_text(" ")) if autor else None,
                data=data_iso(criado.get_text(" ")) if criado else None,
                texto=texto,
                titulo=titulo,
                anexo=anexo or ("arquivo" in campos and campos["arquivo"].find("a") is not None),
            )
        )
    for span in soup.find_all("span", id=re.compile(r"comConteudo")):
        b = span.find("b")
        tit = _vazio(b.get_text(" ")) if b else None
        autor = None
        td_info = b.find_parent("td") if b else None
        if td_info is not None:
            m = re.search(r"\bpor\s+(.+)$", clean(td_info.get_text(" ")))
            autor = nome_autor(m.group(1)) if m else None
        data = next((d for i in span.find_all("i") if (d := data_iso(i.get_text(" ")))), None)
        corpo = span.find("td", class_="conteudoMensagemForum")
        texto, anexo = _texto_mensagem(corpo) if corpo is not None else ("", False)
        pagina.mensagens.append(
            Mensagem(autor=autor, data=data, texto=texto, titulo=tit, anexo=anexo)
        )
    for span in soup.find_all("span", id=re.compile(r"semConteudo")):
        linha = clean(span.get_text(" "))
        if not linha:
            continue
        pagina.sem_conteudo = True
        m = re.match(r"(?P<tit>.*?)\s+por\s+(?P<autor>.+?)\s+em\s+(?P<data>\S+\s+\S+)$", linha)
        pagina.mensagens.append(
            Mensagem(
                autor=nome_autor(m.group("autor")) if m else None,
                data=data_iso(m.group("data")) if m else None,
                texto="",
                titulo=m.group("tit") if m else linha,
            )
        )
    for div in soup.select("div.descricaoOperacao"):
        t = clean(div.get_text(" "))
        if "visualizar a discuss" in _norm(t):
            pagina.avisos.append(t)
    texto_total = soup.get_text(" ")
    if m := _REGISTROS_RE.search(texto_total):
        pagina.total_registros = int(m.group(1))
    pagina.tem_proxima = _botao_avancar(soup) is not None
    pagina.permite_responder = botao_responder(soup) is not None
    return pagina


def _botao_avancar(soup: BeautifulSoup) -> Tag | None:
    return soup.find("input", attrs={"type": "image", "title": re.compile(r"^Avan[çc]ar$")})


# --------------------------------------------------------------------------- parsers: curso


def parse_lista_topicos_curso(html: str) -> ListaTopicosCurso:
    """'Fórum do curso' > "Ver todos os tópicos" (``/sigaa/graduacao/ForumCurso/listar.jsf``)."""
    soup = soup_of(html)
    lista = ListaTopicosCurso(mensagens=_mensagens_pagina(soup))
    h2 = soup.find("h2")
    if h2 is not None and ">" in h2.get_text():
        lista.nome = _vazio(h2.get_text(" ").split(">")[-1])
    if (desc := soup.select_one("div.descricaoOperacao p")) is not None:
        lista.descricao = _vazio(desc.get_text(" "))
    tabela = None
    for t in soup.select("table.listagem"):
        cap = t.find("caption")
        if cap is not None and "topico" in _norm(cap.get_text(" ")):
            tabela = t
            break
    if tabela is None:
        texto = _norm(soup.get_text(" "))
        if "forum" in texto and ("nenhum" in texto or "nao ha" in texto):
            return lista
        raise SigaaError("Lista de tópicos do fórum do curso não reconhecida (o SIGAA mudou?).")
    lista.topicos = _parse_tabela_topicos(tabela)
    # autor da coluna 'Autor' (td.nomeUsuario) e data da coluna 'Última postagem'
    if m := _REGISTROS_RE.search(soup.get_text(" ")):
        lista.total = int(m.group(1))
    if (sel := _select_paginas(soup)) is not None:
        lista.paginas = [o.get("value", "") for o in sel.find_all("option")]
        atual = sel.find("option", selected=True)
        lista.pagina_atual = atual.get("value") if atual else None
    return lista


def _select_paginas(soup: BeautifulSoup) -> Tag | None:
    for sel in soup.find_all("select"):
        if "submit" in (sel.get("onchange") or "") and any(
            _norm(o.get_text()).startswith("pag") for o in sel.find_all("option")
        ):
            return sel
    return None


def parse_topico_curso(html: str) -> PaginaMensagens:
    """Tópico do fórum do curso (``/sigaa/graduacao/ForumCurso/mostrar.jsf``)."""
    soup = soup_of(html)
    titulo = None
    for h in soup.select("div.page-header h1, h2"):
        t = clean(h.get_text(" "))
        if m := re.search(r"Discuss[ãa]o sobre\s+(.+)$", t):
            titulo = m.group(1)
            break
    pagina = PaginaMensagens(titulo=titulo, avisos=_mensagens_pagina(soup))
    tabela = None
    for t in soup.select("table.formulario"):
        if t.find("tr", class_="bg-claro") is not None:
            tabela = t
            break
    if tabela is None:
        if "nao possui mensagens" in _norm(soup.get_text(" ")):
            pagina.avisos.append("Não possui mensagens.")
            return pagina
        if titulo is None:
            raise SigaaError("Página do tópico do fórum do curso não reconhecida (o SIGAA mudou?).")
    else:
        for tr in tabela.find_all("tr", class_="bg-claro"):
            tds = tr.find_all("td", recursive=False)
            data = data_iso(tds[0].get_text(" ")) if tds else None
            autor = nome_autor(tds[1].get_text(" ")) if len(tds) > 1 else None
            corpo = tr.find_next_sibling("tr")
            texto, anexo = "", False
            if corpo is not None and "bg-claro" not in (corpo.get("class") or []):
                tds_c = corpo.find_all("td", recursive=False)
                if tds_c:
                    texto, anexo = _texto_mensagem(tds_c[-1])
            pagina.mensagens.append(Mensagem(autor=autor, data=data, texto=texto, anexo=anexo))
    if m := _PAGINA_RE.search(soup.get_text(" ")):
        pagina.pagina, pagina.total_paginas = int(m.group(1)), int(m.group(2))
    pagina.tem_proxima = _link_pagina(soup, "pageNext") is not None
    pagina.permite_responder = formulario_resposta_curso(soup) is not None
    return pagina


def _link_pagina(soup: BeautifulSoup, sufixo: str) -> Tag | None:
    for a in soup.find_all("a", id=True, onclick=True):
        if a["id"].endswith(":" + sufixo) and "jsfcljs" in a["onclick"]:
            return a
    return None


def formulario_resposta_curso(soup: BeautifulSoup) -> tuple[Tag, str, Tag] | None:
    """(form, nome do textarea, botão 'Postar Mensagem') do tópico do fórum do curso."""
    for ta in soup.find_all("textarea"):
        nome = ta.get("name") or ""
        form = ta.find_parent("form")
        if form is None or not nome.endswith(":mensagem"):
            continue
        botao = next(
            (
                b
                for b in form.find_all("input", attrs={"type": "submit"})
                if (b.get("name") or "").endswith("postarmensagens")
                or _norm(b.get("value")).startswith("postar")
            ),
            None,
        )
        if botao is not None:
            return form, nome, botao
    return None


def formulario_novo_topico(soup: BeautifulSoup) -> dict[str, Any] | None:
    """Formulário de novo tópico/resposta (turma: ``form:assunto``/``form:mensagem``/
    ``form:btnSalvar``; curso: ``form:titulo``/``form:descricao``/``form:cadTopicos``)."""
    for form in soup.find_all("form"):
        ta = form.find("textarea")
        if ta is None or not ta.get("name"):
            continue
        titulo = None
        for inp in form.find_all("input", attrs={"type": "text"}):
            n = inp.get("name") or ""
            if n.endswith((":assunto", ":titulo")):
                titulo = inp
                break
        submits = form.find_all("input", attrs={"type": "submit"})
        botao = next(
            (b for b in submits if (b.get("name") or "").endswith((":btnSalvar", ":cadTopicos"))),
            None,
        ) or next(
            (
                b
                for b in submits
                if not any(x in _norm(b.get("value")) for x in ("voltar", "cancelar"))
            ),
            None,
        )
        if titulo is None or botao is None:
            continue
        arquivo = form.find("input", attrs={"type": "file"})
        return {
            "form": form,
            "campo_titulo": titulo["name"],
            "titulo_atual": titulo.get("value") or "",
            "campo_texto": ta["name"],
            "botao": (botao["name"], botao.get("value", "")),
            "campo_arquivo": arquivo.get("name") if arquivo else None,
            "multipart": "multipart" in (form.get("enctype") or "").lower(),
        }
    return None


def interpretar_resultado(html: str) -> dict[str, Any]:
    """Resultado de um POST de escrita: ``confirmado`` True (sucesso), False (erro) ou None."""
    soup = soup_of(html)
    erros = [t for li in soup.select("ul.erros li") if (t := clean(li.get_text(" ")))]
    msgs = _mensagens_pagina(soup)
    if any("sucesso" in m.casefold() for m in msgs):
        return {"confirmado": True, "mensagens": msgs}
    if erros:
        return {"confirmado": False, "mensagens": erros}
    return {"confirmado": None, "mensagens": msgs}


# --------------------------------------------------------------------------- envio de formulários


def submissao(form: Tag, base_url: str, extra: dict[str, str] | None = None) -> jsf.FormSubmission:
    """POST de um ``<form>`` com os campos padrão + ``extra`` (ex.: o botão clicado)."""
    data = jsf.form_fields(form)
    data.update(extra or {})
    return jsf.FormSubmission(url=urljoin(base_url, form.get("action") or base_url), data=data)


def _form_externo(el: Tag) -> Tag:
    forms = el.find_parents("form")
    if not forms:
        raise SigaaError("Elemento fora de formulário (o SIGAA mudou?).")
    return forms[-1]


async def _clicar_botao(nav: Navegador, pagina: httpx.Response, botao: Tag) -> httpx.Response:
    form = _form_externo(botao)
    extra = {botao["name"]: botao.get("value", "")}
    if (botao.get("type") or "").lower() == "image":
        extra = {f"{botao['name']}.x": "1", f"{botao['name']}.y": "1"}
    return await nav.enviar(submissao(form, str(pagina.url), extra))


async def _enviar_formulario(
    nav: Navegador, pagina: httpx.Response, dados: dict[str, Any], titulo: str, texto: str
) -> httpx.Response:
    """Preenche e envia o formulário de novo tópico/resposta (multipart como o navegador)."""
    sub = submissao(
        dados["form"],
        str(pagina.url),
        {
            dados["campo_titulo"]: titulo,
            dados["campo_texto"]: texto,
            dados["botao"][0]: (dados["botao"][1]),
        },
    )
    if not dados["multipart"]:
        return await nav.enviar(sub)
    files: dict[str, Any] = {k: (None, v) for k, v in sub.data.items()}
    if dados["campo_arquivo"]:
        files[dados["campo_arquivo"]] = ("", b"", "application/octet-stream")
    return await nav.enviar(jsf.FormSubmission(url=sub.url, data={}), files=files)


# --------------------------------------------------------------------------- navegação: turma


async def _lista_turma(nav: Navegador, turma: str) -> tuple[httpx.Response, ListaForuns]:
    pagina = await nav.abrir_turma(turma)
    resp = await nav.clicar(pagina, "Fóruns")
    return resp, parse_lista_foruns(resp.text)


async def _abrir_forum(
    nav: Navegador, turma: str, forum: str
) -> tuple[Forum, httpx.Response, PaginaForum]:
    resp, lista = await _lista_turma(nav, turma)
    if not lista.foruns:
        raise SigaaError(f"A turma {turma} não tem fóruns. " + " ".join(lista.mensagens))
    item, link = escolher(lista.foruns, forum, "fórum", "Veja foruns_turma.")
    if link is None:
        raise SigaaError(f"O fórum '{item.titulo}' não tem link de acesso.")
    view = await nav.clicar_link(resp, link)
    pagina = parse_forum(view.text, item.numero)
    pagina.forum.numero = item.numero
    pagina.forum.compartilhado = item.compartilhado
    if not pagina.forum.titulo:
        pagina.forum.titulo = item.titulo
    return item, view, pagina


async def _abrir_topico_turma(
    nav: Navegador, turma: str, forum: str, topico: str
) -> tuple[PaginaForum, TopicoForum, httpx.Response]:
    _, view, pagina = await _abrir_forum(nav, turma, forum)
    if not pagina.topicos:
        raise SigaaError(f"O fórum '{pagina.forum.titulo}' não tem tópicos.")
    item, link = escolher(pagina.topicos, topico, "tópico", "Veja topicos_forum_turma.")
    if link is None:
        raise SigaaError(f"O tópico '{item.titulo}' não tem link de acesso.")
    return pagina, item, await nav.clicar_link(view, link)


async def _com_conteudo(nav: Navegador, resp: httpx.Response) -> httpx.Response:
    """Se as respostas vierem só com título (ordem "lista"), troca a ordem para uma que mostra
    o texto (a de mensagens mais antigas primeiro). É só preferência de exibição."""
    soup = _soup_formulario(resp.text)
    sel = next(
        (s for s in soup.find_all("select") if (s.get("name") or "").endswith(":ordem")), None
    )
    if sel is None:
        return resp
    opcoes = sel.find_all("option")
    alvo = next((o for o in opcoes if "antig" in _norm(o.get_text())), None)
    if alvo is None or alvo.has_attr("selected"):
        return resp
    sub = submissao(_form_externo(sel), str(resp.url), {sel["name"]: alvo.get("value", "")})
    return await nav.enviar(sub)


async def _ler_mensagens_turma(
    nav: Navegador, resp: httpx.Response, limite: int
) -> tuple[PaginaMensagens, list[Mensagem], bool]:
    pagina = parse_topico_turma(resp.text)
    if pagina.sem_conteudo:
        resp = await _com_conteudo(nav, resp)
        pagina = parse_topico_turma(resp.text)
    mensagens = list(pagina.mensagens)
    lidas = 1
    while len(mensagens) < limite and pagina.tem_proxima and lidas < MAX_PAGINAS_MENSAGENS:
        botao = _botao_avancar(_soup_formulario(resp.text))
        if botao is None:
            break
        resp = await _clicar_botao(nav, resp, botao)
        pagina_n = parse_topico_turma(resp.text)
        novas = [m for m in pagina_n.mensagens[1:] if m not in mensagens]
        if not novas:
            break
        mensagens.extend(novas)
        pagina, lidas = pagina_n, lidas + 1
    truncado = len(mensagens) > limite or pagina.tem_proxima
    return pagina, mensagens[:limite], truncado


# --------------------------------------------------------------------------- navegação: curso


async def _lista_curso(
    nav: Navegador, todas_paginas: bool = True
) -> tuple[ListaTopicosCurso, list[tuple[TopicoForum, Tag | None, httpx.Response]]]:
    portal = await nav.portal()
    try:
        resp = await nav.clicar(portal, "Ver todos os tópicos")
    except SigaaError as e:
        raise SigaaError(
            "Fórum do curso não encontrado no portal do discente (o SIGAA mudou?)."
        ) from e
    lista = parse_lista_topicos_curso(resp.text)
    itens = [(t, a, resp) for t, a in lista.topicos]
    paginas = [p for p in lista.paginas if p != lista.pagina_atual]
    for valor in paginas[: MAX_PAGINAS_CURSO - 1] if todas_paginas else []:
        sel = _select_paginas(soup_of(resp.text))
        if sel is None:
            break
        resp = await nav.enviar(submissao(_form_externo(sel), str(resp.url), {sel["name"]: valor}))
        outra = parse_lista_topicos_curso(resp.text)
        for t, a in outra.topicos:
            t.numero = len(itens) + 1
            itens.append((t, a, resp))
    lista.topicos = [(t, a) for t, a, _ in itens]
    return lista, itens


async def _abrir_topico_curso(nav: Navegador, topico: str) -> tuple[TopicoForum, httpx.Response]:
    lista, itens = await _lista_curso(nav)
    if not itens:
        raise SigaaError("O fórum do curso não tem tópicos. " + " ".join(lista.mensagens))
    pares = [(t, (a, r)) for t, a, r in itens]
    item, (link, origem) = escolher(pares, topico, "tópico", "Veja forum_curso.")
    if link is None:
        raise SigaaError(f"O tópico '{item.titulo}' não tem link de acesso.")
    return item, await nav.clicar_link(origem, link)


async def _ler_mensagens_curso(
    nav: Navegador, resp: httpx.Response, limite: int
) -> tuple[PaginaMensagens, list[Mensagem], bool]:
    pagina = parse_topico_curso(resp.text)
    mensagens = list(pagina.mensagens)
    lidas = 1
    while len(mensagens) < limite and pagina.tem_proxima and lidas < MAX_PAGINAS_MENSAGENS:
        link = _link_pagina(soup_of(resp.text), "pageNext")
        if link is None:
            break
        resp = await nav.clicar_link(resp, link)
        pagina = parse_topico_curso(resp.text)
        mensagens.extend(pagina.mensagens)
        lidas += 1
    truncado = len(mensagens) > limite or pagina.tem_proxima
    return pagina, mensagens[:limite], truncado


def _contem_texto(mensagens: list[Mensagem], texto: str) -> bool:
    alvo = _norm(texto)[:60]
    return any(alvo and alvo in _norm(m.texto) for m in mensagens)


# --------------------------------------------------------------------------- ferramentas: leitura


@mcp.tool(annotations=SOMENTE_LEITURA)
async def foruns_turma(turma: str, atualizar: bool = False) -> Any:
    """Fóruns da turma virtual (menu Turma > Fóruns do SIGAA).

    Para cada fórum: número, título, descrição, tipo, autor, nº de tópicos (e de mensagens e
    data da última mensagem quando o SIGAA mostra), datas de criação/início/fim (ISO 8601) e
    se é compartilhado com outras turmas. Turma sem fóruns devolve lista vazia com a mensagem
    do SIGAA. Use topicos_forum_turma para ver os tópicos de um fórum.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma do semestre; veja listar_turmas.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:

        async def f():
            async with get_client().navegar() as nav:
                _, lista = await _lista_turma(nav, turma)
            return {
                "turma": turma,
                "foruns": publico(lista.foruns),
                "mensagens": lista.mensagens,
            }

        return await cached(f"foruns:turma:{turma.strip().casefold()}", f, atualizar)
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def topicos_forum_turma(turma: str, forum: str, atualizar: bool = False) -> Any:
    """Tópicos de um fórum da turma virtual (Turma > Fóruns > fórum).

    Devolve os dados do fórum e, para cada tópico: número, título, autor, nº de respostas,
    data (ISO 8601) e autor da última postagem. Use ler_topico_turma para ler as mensagens.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        forum: título exato, trecho único do título ou '#número' (veja foruns_turma).
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:

        async def f():
            async with get_client().navegar() as nav:
                _, _, pagina = await _abrir_forum(nav, turma, forum)
            return {
                "turma": turma,
                "forum": publico(pagina.forum),
                "topicos": publico(pagina.topicos),
                "pode_criar_topico": pagina.permite_novo_topico,
                "mensagens": pagina.mensagens,
            }

        chave = f"foruns:topicos:{turma.strip().casefold()}:{clean(forum).casefold()}"
        return await cached(chave, f, atualizar)
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def ler_topico_turma(turma: str, forum: str, topico: str, limite: int = LIMITE_PADRAO) -> Any:
    """Mensagens de um tópico de fórum da turma virtual, da mais antiga para a mais nova:
    autor (nome exibido), data (ISO 8601), título e texto. A primeira é a que abriu o tópico.

    Lê no máximo `limite` mensagens (padrão 30, máximo 100); `truncado`=true indica que há
    mais mensagens no SIGAA.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        forum: título exato, trecho único ou '#número' do fórum (veja foruns_turma).
        topico: título exato, trecho único ou '#número' do tópico (veja topicos_forum_turma).
        limite: máximo de mensagens devolvidas (1 a 100).
    """
    try:
        n = _limite(limite)
        async with get_client().navegar() as nav:
            pf, item, resp = await _abrir_topico_turma(nav, turma, forum, topico)
            pagina, mensagens, truncado = await _ler_mensagens_turma(nav, resp, n)
        return {
            "turma": turma,
            "forum": pf.forum.titulo,
            "topico": pagina.titulo or item.titulo,
            "total": pagina.total_registros,
            "mensagens": publico(mensagens),
            "truncado": truncado,
            "pode_responder": pagina.permite_responder,
            "avisos": pagina.avisos,
        }
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def forum_curso(atualizar: bool = False) -> Any:
    """Tópicos ativos do Fórum do curso (portal do discente > Fórum do curso > Ver todos os
    tópicos), do mais recentemente movimentado para o mais antigo.

    Para cada tópico: número, título, autor (nome exibido), nº de respostas e data da última
    postagem (ISO 8601). Lê até 3 páginas da lista. Use ler_topico_curso para as mensagens.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:

        async def f():
            async with get_client().navegar() as nav:
                lista, itens = await _lista_curso(nav)
            out = {
                "forum": lista.nome,
                "descricao": lista.descricao,
                "total": lista.total,
                "topicos": publico([t for t, _, _ in itens]),
                "mensagens": lista.mensagens,
            }
            if lista.total and lista.total > len(itens):
                out["mensagens"] = [
                    *lista.mensagens,
                    f"Mostrando {len(itens)} de {lista.total} tópicos (os mais recentes).",
                ]
            return out

        return await cached("foruns:curso", f, atualizar)
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def ler_topico_curso(topico: str, limite: int = LIMITE_PADRAO) -> Any:
    """Mensagens de um tópico do Fórum do curso, da mais antiga para a mais nova: autor
    (nome exibido), data (ISO 8601) e texto. A primeira é a que abriu o tópico.

    Lê no máximo `limite` mensagens (padrão 30, máximo 100); `truncado`=true indica que há
    mais mensagens no SIGAA.

    Args:
        topico: título exato, trecho único ou '#número' do tópico (veja forum_curso).
        limite: máximo de mensagens devolvidas (1 a 100).
    """
    try:
        n = _limite(limite)
        async with get_client().navegar() as nav:
            item, resp = await _abrir_topico_curso(nav, topico)
            pagina, mensagens, truncado = await _ler_mensagens_curso(nav, resp, n)
        return {
            "topico": pagina.titulo or item.titulo,
            "paginas": pagina.total_paginas,
            "mensagens": publico(mensagens),
            "truncado": truncado,
            "pode_responder": pagina.permite_responder,
            "avisos": pagina.avisos,
        }
    except SigaaError as e:
        return erro(e)


# --------------------------------------------------------------------------- ferramentas: escrita


def _validar(titulo: str | None, texto: str) -> list[str]:
    problemas = []
    if titulo is not None:
        if not clean(titulo):
            problemas.append("O título está vazio.")
        elif len(clean(titulo)) > TAMANHO_MAX_TITULO:
            problemas.append(f"O título passa de {TAMANHO_MAX_TITULO} caracteres.")
    if not (texto or "").strip():
        problemas.append("O texto está vazio.")
    elif len(texto) > TAMANHO_MAX_TEXTO:
        problemas.append(f"O texto passa de {TAMANHO_MAX_TEXTO} caracteres.")
    return problemas


def _previa(
    destino: dict[str, Any], titulo: str | None, texto: str, publico_: str, ferramenta: str
) -> dict[str, Any]:
    return {
        "publicado": False,
        "previa": {**destino, "titulo": clean(titulo) if titulo else None, "texto": texto},
        "aviso": AVISO_PUBLICO.format(publico=publico_, ferramenta=ferramenta),
    }


def _resultado(
    resp: httpx.Response, previa: dict[str, Any], visivel: bool | None, onde: str
) -> dict[str, Any]:
    res = interpretar_resultado(resp.text)
    if res["confirmado"] is False:
        return {
            "erro": "O SIGAA recusou a mensagem: " + "; ".join(res["mensagens"]),
            "publicado": False,
            "previa": previa,
        }
    out: dict[str, Any] = {
        "publicado": True,
        "confirmado_pelo_sigaa": res["confirmado"],
        "visivel": visivel,
        "mensagens": res["mensagens"],
        "previa": previa,
    }
    if not visivel:
        out["aviso"] = (
            f"Não foi possível conferir a mensagem publicada; confira com {onde} antes de "
            "tentar de novo (para não duplicar)."
        )
    return out


@mcp.tool(annotations=ESCRITA)
async def postar_topico_turma(
    turma: str, forum: str, titulo: str, texto: str, confirmar: bool = False
) -> Any:
    """Cria um novo tópico num fórum da turma virtual (AÇÃO DE ESCRITA, mensagem pública).

    Sem confirmar=true NADA é publicado: devolve uma prévia (turma, fórum, título, texto e se
    o fórum aceita novos tópicos). Mostre a prévia ao usuário e só chame de novo com
    confirmar=true depois que ele confirmar explicitamente; nunca confirme por conta própria.
    A mensagem fica visível para toda a turma e não pode ser apagada por esta ferramenta.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        forum: título exato, trecho único ou '#número' do fórum (veja foruns_turma).
        titulo: título (assunto) do novo tópico, até 100 caracteres.
        texto: texto da mensagem (texto simples; quebras de linha são mantidas).
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        problemas = _validar(titulo, texto)
        async with get_client().navegar() as nav:
            _, view, pf = await _abrir_forum(nav, turma, forum)
            destino = {
                "onde": "fórum da turma",
                "turma": turma,
                "forum": pf.forum.titulo,
                "aceita_novos_topicos": pf.permite_novo_topico,
            }
            if not pf.permite_novo_topico:
                problemas.append(
                    "Este fórum não aceita novos tópicos de estudantes (ou está fora do período)."
                )
            if not confirmar:
                out = _previa(destino, titulo, texto, "toda a turma", "postar_topico_turma")
                out["problemas"] = problemas
                return out
            previa = _previa(destino, titulo, texto, "", "")["previa"]
            if problemas:
                return {"erro": " ".join(problemas), "publicado": False, "previa": previa}
            botao = botao_novo_topico(soup_of(view.text))
            assert botao is not None
            form_resp = await _clicar_botao(nav, view, botao)
            dados = formulario_novo_topico(soup_of(form_resp.text))
            if dados is None:
                msgs = "; ".join(_mensagens_pagina(soup_of(form_resp.text)))
                raise SigaaError(
                    "O SIGAA não abriu o formulário de novo tópico" + (f": {msgs}" if msgs else ".")
                )
            resp = await _enviar_formulario(
                nav, form_resp, dados, clean(titulo), texto_para_html(texto)
            )
            visivel = None
            if interpretar_resultado(resp.text)["confirmado"] is not False:
                visivel = await _topico_visivel_turma(nav, resp, turma, forum, titulo)
        invalidar_cache("foruns:")
        return _resultado(resp, previa, visivel, "topicos_forum_turma(atualizar=true)")
    except SigaaError as e:
        return erro(e)


async def _topico_visivel_turma(
    nav: Navegador, resp: httpx.Response, turma: str, forum: str, titulo: str
) -> bool | None:
    alvo = _norm(titulo)
    try:
        pagina = parse_forum(resp.text)
    except SigaaError:
        try:
            _, _, pagina = await _abrir_forum(nav, turma, forum)
        except SigaaError:
            return None
    return any(_norm(t.titulo) == alvo for t, _ in pagina.topicos)


@mcp.tool(annotations=ESCRITA)
async def responder_topico_turma(
    turma: str, forum: str, topico: str, texto: str, confirmar: bool = False
) -> Any:
    """Responde a um tópico de fórum da turma virtual (AÇÃO DE ESCRITA, mensagem pública).

    Sem confirmar=true NADA é publicado: devolve uma prévia (turma, fórum, tópico, texto e se
    o tópico aceita respostas). Mostre a prévia ao usuário e só chame de novo com
    confirmar=true depois que ele confirmar explicitamente; nunca confirme por conta própria.
    A resposta fica visível para toda a turma e não pode ser apagada por esta ferramenta.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        forum: título exato, trecho único ou '#número' do fórum (veja foruns_turma).
        topico: título exato, trecho único ou '#número' do tópico (veja topicos_forum_turma).
        texto: texto da resposta (texto simples; quebras de linha são mantidas).
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        problemas = _validar(None, texto)
        async with get_client().navegar() as nav:
            pf, item, resp_topico = await _abrir_topico_turma(nav, turma, forum, topico)
            pagina = parse_topico_turma(resp_topico.text)
            titulo_topico = pagina.titulo or item.titulo
            destino = {
                "onde": "fórum da turma",
                "turma": turma,
                "forum": pf.forum.titulo,
                "topico": titulo_topico,
                "aceita_respostas": pagina.permite_responder,
            }
            if not pagina.permite_responder:
                problemas.append(
                    "Este tópico não aceita respostas de estudantes (ou está fora do período)."
                )
            if not confirmar:
                out = _previa(destino, None, texto, "toda a turma", "responder_topico_turma")
                out["problemas"] = problemas
                return out
            previa = _previa(destino, None, texto, "", "")["previa"]
            if problemas:
                return {"erro": " ".join(problemas), "publicado": False, "previa": previa}
            botao = botao_responder(_soup_formulario(resp_topico.text))
            assert botao is not None
            form_resp = await _clicar_botao(nav, resp_topico, botao)
            dados = formulario_novo_topico(soup_of(form_resp.text))
            if dados is None:
                msgs = "; ".join(_mensagens_pagina(soup_of(form_resp.text)))
                raise SigaaError(
                    "O SIGAA não abriu o formulário de resposta" + (f": {msgs}" if msgs else ".")
                )
            assunto = dados["titulo_atual"] or f"Re: {titulo_topico}"
            resp = await _enviar_formulario(nav, form_resp, dados, assunto, texto_para_html(texto))
            visivel = None
            if interpretar_resultado(resp.text)["confirmado"] is not False:
                try:
                    _, mensagens, _ = await _ler_mensagens_turma(nav, resp, LIMITE_MAXIMO)
                    visivel = _contem_texto(mensagens, texto)
                except SigaaError:
                    visivel = None
        invalidar_cache("foruns:")
        return _resultado(resp, previa, visivel, "ler_topico_turma")
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=ESCRITA)
async def postar_topico_curso(titulo: str, texto: str, confirmar: bool = False) -> Any:
    """Cria um novo tópico no Fórum do curso (AÇÃO DE ESCRITA, mensagem pública para todos os
    alunos do curso e a coordenação).

    Sem confirmar=true NADA é publicado: devolve uma prévia (fórum, título e texto). Mostre a
    prévia ao usuário e só chame de novo com confirmar=true depois que ele confirmar
    explicitamente; nunca confirme por conta própria. O tópico não pode ser apagado por esta
    ferramenta.

    Args:
        titulo: título do tópico, até 100 caracteres.
        texto: conteúdo da mensagem (texto simples).
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        problemas = _validar(titulo, texto)
        destino = {"onde": "fórum do curso"}
        publico_ = "todos os alunos do curso e a coordenação"
        if not confirmar:
            out = _previa(destino, titulo, texto, publico_, "postar_topico_curso")
            out["problemas"] = problemas
            return out
        previa = _previa(destino, titulo, texto, "", "")["previa"]
        if problemas:
            return {"erro": " ".join(problemas), "publicado": False, "previa": previa}
        async with get_client().navegar() as nav:
            portal = await nav.portal()
            form_resp = await nav.clicar(portal, "Cadastrar novo tópico")
            dados = formulario_novo_topico(soup_of(form_resp.text))
            if dados is None:
                msgs = "; ".join(_mensagens_pagina(soup_of(form_resp.text)))
                raise SigaaError(
                    "O SIGAA não abriu o formulário de novo tópico" + (f": {msgs}" if msgs else ".")
                )
            resp = await _enviar_formulario(nav, form_resp, dados, clean(titulo), texto.strip())
            visivel = None
            if interpretar_resultado(resp.text)["confirmado"] is not False:
                visivel = await _topico_visivel_curso(nav, resp, titulo)
        invalidar_cache("foruns:")
        return _resultado(resp, previa, visivel, "forum_curso(atualizar=true)")
    except SigaaError as e:
        return erro(e)


async def _topico_visivel_curso(nav: Navegador, resp: httpx.Response, titulo: str) -> bool | None:
    alvo = _norm(titulo)
    try:
        topicos = parse_lista_topicos_curso(resp.text).topicos
    except SigaaError:
        try:
            lista, _ = await _lista_curso(nav, todas_paginas=False)
        except SigaaError:
            return None
        topicos = lista.topicos
    return any(_norm(t.titulo) == alvo for t, _ in topicos)


@mcp.tool(annotations=ESCRITA)
async def responder_topico_curso(topico: str, texto: str, confirmar: bool = False) -> Any:
    """Responde a um tópico do Fórum do curso (AÇÃO DE ESCRITA, mensagem pública para todos
    os alunos do curso e a coordenação).

    Sem confirmar=true NADA é publicado: devolve uma prévia (tópico e texto). Mostre a prévia
    ao usuário e só chame de novo com confirmar=true depois que ele confirmar explicitamente;
    nunca confirme por conta própria. A resposta não pode ser apagada por esta ferramenta.

    Args:
        topico: título exato, trecho único ou '#número' do tópico (veja forum_curso).
        texto: texto da resposta (texto simples).
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        problemas = _validar(None, texto)
        async with get_client().navegar() as nav:
            item, resp_topico = await _abrir_topico_curso(nav, topico)
            soup = soup_of(resp_topico.text)
            pagina = parse_topico_curso(resp_topico.text)
            form = formulario_resposta_curso(soup)
            destino = {
                "onde": "fórum do curso",
                "topico": pagina.titulo or item.titulo,
                "aceita_respostas": form is not None,
            }
            if form is None:
                problemas.append("O SIGAA não oferece o campo de resposta neste tópico.")
            publico_ = "todos os alunos do curso e a coordenação"
            if not confirmar:
                out = _previa(destino, None, texto, publico_, "responder_topico_curso")
                out["problemas"] = problemas
                return out
            previa = _previa(destino, None, texto, "", "")["previa"]
            if problemas:
                return {"erro": " ".join(problemas), "publicado": False, "previa": previa}
            assert form is not None
            tag, campo, botao = form
            sub = submissao(
                tag,
                str(resp_topico.url),
                {campo: texto.strip(), botao["name"]: botao.get("value", "")},
            )
            resp = await nav.enviar(sub)
            visivel = None
            if interpretar_resultado(resp.text)["confirmado"] is not False:
                visivel = await _resposta_visivel_curso(nav, resp, texto)
        invalidar_cache("foruns:")
        return _resultado(resp, previa, visivel, "ler_topico_curso")
    except SigaaError as e:
        return erro(e)


async def _resposta_visivel_curso(nav: Navegador, resp: httpx.Response, texto: str) -> bool | None:
    try:
        pagina = parse_topico_curso(resp.text)
    except SigaaError:
        return None
    if _contem_texto(pagina.mensagens, texto):
        return True
    ultima = _link_pagina(soup_of(resp.text), "pageLast")
    if ultima is None:
        return False if pagina.mensagens else None
    try:
        pagina = parse_topico_curso((await nav.clicar_link(resp, ultima)).text)
    except SigaaError:
        return None
    return _contem_texto(pagina.mensagens, texto)
