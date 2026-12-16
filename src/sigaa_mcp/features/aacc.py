"""AACC (Atividades Acadêmico-Científico-Culturais): consultar, baixar comprovante e registrar.

Origem: portal do discente, menu *Ensino > Registro de Atividades Curriculares
Complementares* (``/sigaa/graduacao/registro_atividade_autonoma/lista.jsf``). Mapeamento em
``docs/features/aacc.md``.

Registrar uma AACC é uma ação de **escrita** (a solicitação vai para análise da coordenação):
sem ``confirmar=True`` a ferramenta só devolve uma prévia.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    DOWNLOAD_LOCAL,
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    ferramenta,
    get_client,
    mensagem_erro,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.downloads import (
    eh_pagina,
    mime_de,
    nome_arquivo,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, data_iso, extract_messages, normalizar, soup_of
from sigaa_mcp.uploads import preparar_upload

MENU_ACC = "Registro de Atividades Curriculares Complementares"
LINK_CADASTRAR = "Cadastrar Novo Registro"
#: Limite do campo ``form:observacoes`` (``maxlength`` do HTML; usado se o HTML não informar).
MAX_OBSERVACAO = 80

_CH_RE = re.compile(r"([\d]+(?:[.,]\d+)?)\s*h", re.IGNORECASE)
_CH_FINAL_RE = re.compile(r"\(\s*([\d]+(?:[.,]\d+)?)\s*h\s*\)\s*$", re.IGNORECASE)
_DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_SEP_CATEGORIA_RE = re.compile(r"\s*-\s*")
#: Rótulos do detalhe com dados pessoais (não devolvidos).
_ROTULOS_PESSOAIS = ("matrícula", "matricula", "nome", "cpf", "e-mail", "email")
#: Botões aceitos como confirmação final na 2ª etapa (nunca Cancelar/Voltar).
_BOTAO_FINAL_RE = re.compile(r"\b(confirmar|cadastrar|submeter|enviar)\b", re.IGNORECASE)
_BOTAO_PROIBIDO_RE = re.compile(r"cancelar|voltar|<<|alterar|excluir|remover", re.IGNORECASE)


# --------------------------------------------------------------------------- modelos


@dataclass
class RegistroAcc:
    """Linha da lista de registros de AACC."""

    indice: int  # posição na lista (1, 2, ...), usada para detalhar/baixar
    data: str | None  # ISO (aaaa-mm-dd)
    data_original: str | None  # como no SIGAA (dd/mm/aaaa)
    grupo: str | None  # ex.: "ATIVIDADES ACADÊMICO CIENTÍFICO-CULTURAIS - AACC"
    categoria: str | None  # ex.: "ACADÊMICA"
    descricao: str | None  # tipo da atividade sem a categoria
    observacao: str | None
    carga_horaria: float | None  # horas
    status: str | None  # ex.: "SUBMETIDO PARA ANÁLISE"
    pode_alterar: bool = False  # o SIGAA exibe a ação "Alterar" (ex.: devolvido para adequação)


@dataclass
class ListaAcc:
    registros: list[RegistroAcc] = field(default_factory=list)
    total_registros: int = 0
    carga_horaria_total_aprovada: float | None = None
    # {status: {"registros": n, "carga_horaria": h}}
    por_status: dict[str, dict[str, float]] = field(default_factory=dict)
    # {categoria: {"registros": n, "carga_horaria": h}}
    por_categoria: dict[str, dict[str, float]] = field(default_factory=dict)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class DetalheAcc:
    tipo: str | None = None  # rótulo completo do tipo, como no SIGAA
    grupo: str | None = None
    categoria: str | None = None
    descricao: str | None = None
    carga_horaria_maxima_tipo: float | None = None  # "(10.0h)" do tipo
    comprovante: str | None = None  # nome do arquivo enviado
    carga_horaria: float | None = None  # "Carga Horária Desenvolvida"
    observacao: str | None = None
    status: str | None = None
    outros: dict[str, str] = field(default_factory=dict)  # rótulos não previstos


@dataclass
class TipoAcc:
    """Opção do select ``form:tipoAtividadeAutonoma`` (ids variam por currículo)."""

    id: str
    grupo: str | None
    categoria: str | None
    descricao: str
    carga_horaria: float | None  # teto de horas do tipo
    rotulo: str


@dataclass
class FormularioAcc:
    """Formulário "Cadastrar Novo Registro" (multipart)."""

    form_id: str
    action: str
    campo_arquivo: str
    campo_tipo: str
    campo_observacao: str
    max_observacao: int
    botao_proximo: tuple[str, str]
    tipos: list[TipoAcc] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers (puros)


def _numero(texto: str | None) -> float | None:
    if not texto:
        return None
    m = _CH_RE.search(texto)
    if not m:
        try:
            return float(texto.replace(",", ".").strip())
        except ValueError:
            return None
    return float(m.group(1).replace(",", "."))


#: "GRUPO/CATEGORIA - ...": a "/" do grupo é seguida de uma categoria em maiúsculas e "-" e
#: nunca vem logo depois de "E"/"OU" (descrições têm "E/OU", às vezes cortadas em "E/").
_GRUPO_RE = re.compile(r"^(.+?)(?<![\s,(]E)(?<![\s,(]OU)/(?=\s*[A-ZÀ-Ý][A-ZÀ-Ý ]*?\s*-)")


def dividir_tipo(texto: str) -> tuple[str | None, str | None, str, float | None]:
    """'GRUPO/CATEGORIA - DESCRIÇÃO (10.0h)' -> (grupo, categoria, descrição, 10.0).

    Também aceita só 'CATEGORIA - DESCRIÇÃO' (coluna Tipo da lista, sem grupo nem CH)."""
    texto = clean(texto)
    ch = None
    if m := _CH_FINAL_RE.search(texto):
        ch = float(m.group(1).replace(",", "."))
        texto = texto[: m.start()].strip()
    grupo = None
    # "GRUPO/CATEGORIA - ...": só separa na "/" seguida de uma categoria ("ACADÊMICA -");
    # descrições também têm "/" (ex.: "OFICINAS E/OU PALESTRAS")
    if m := _GRUPO_RE.match(texto):
        grupo, texto = m.group(1).strip(), texto[m.end() :].strip()
    partes = _SEP_CATEGORIA_RE.split(texto, maxsplit=1)
    if len(partes) == 2 and partes[0] and partes[1]:
        categoria, descricao = partes[0].strip(), partes[1].strip()
    else:
        categoria, descricao = None, texto
    return grupo or None, categoria, descricao.rstrip(" ,").strip(), ch


def _tabela_lista(soup: BeautifulSoup) -> Tag | None:
    form = soup.find("form", id="form") or soup
    for t in form.select("table.listagem"):
        cab = " ".join(clean(th.get_text(" ")) for th in t.select("thead th")).casefold()
        if "tipo" in cab and "status" in cab:
            return t
    return None


def _colunas(tabela: Tag) -> dict[str, int]:
    """Índice de cada coluna pelo cabeçalho (lido dinamicamente)."""
    cols: dict[str, int] = {}
    for i, th in enumerate(tabela.select("thead th")):
        t = clean(th.get_text(" ")).casefold()
        for chave, prefixo in (
            ("data", "data"),
            ("tipo", "tipo"),
            ("observacao", "observa"),
            ("ch", "ch"),
            ("status", "status"),
        ):
            if t.startswith(prefixo) and chave not in cols:
                cols[chave] = i
    return cols


def _eh_pagina_aacc(soup: BeautifulSoup) -> bool:
    texto = soup.get_text(" ")
    return (
        "Atividade Curricular Complementar" in texto
        or "Atividades Curriculares Complementares" in texto
    )


def _iter_registros(soup: BeautifulSoup) -> list[tuple[RegistroAcc, Tag]]:
    tabela = _tabela_lista(soup)
    if tabela is None:
        return []
    cols = _colunas(tabela)
    if not {"data", "tipo", "status"} <= set(cols):
        raise SigaaError("Lista de AACC em formato inesperado (o SIGAA mudou?).")
    grupo: str | None = None
    itens: list[tuple[RegistroAcc, Tag]] = []
    for tr in (tabela.find("tbody") or tabela).find_all("tr", recursive=False):
        sub = tr.find("td", class_="subFormulario", recursive=False)
        if sub is not None:
            grupo = clean(sub.get_text(" ")) or None
            continue
        classes = tr.get("class") or []
        if not any(c in ("linhaPar", "linhaImpar") for c in classes):
            continue
        celulas = tr.find_all(["th", "td"], recursive=False)
        textos = [clean(c.get_text(" ")) for c in celulas]

        def val(chave: str, textos: list[str] = textos) -> str | None:
            i = cols.get(chave)
            return (textos[i] or None) if i is not None and i < len(textos) else None

        data = val("data")
        _, categoria, descricao, _ = dividir_tipo(val("tipo") or "")
        alterar = any(
            "alterar" in ((a.get("title") or "") + a.get_text(" ")).casefold()
            for a in tr.find_all("a")
        )
        reg = RegistroAcc(
            indice=len(itens) + 1,
            data=data_iso(data) if data and _DATA_RE.match(data) else None,
            data_original=data,
            grupo=grupo,
            categoria=categoria,
            descricao=descricao or None,
            observacao=val("observacao"),
            carga_horaria=_numero(val("ch")),
            status=val("status"),
            pode_alterar=alterar,
        )
        itens.append((reg, tr))
    return itens


def _total_aprovado(soup: BeautifulSoup) -> float | None:
    for node in soup.find_all(string=re.compile(r"Carga Hor[áa]ria Total Aprovada", re.IGNORECASE)):
        tr = node.find_parent("tr")
        if tr is None:
            continue
        resto = clean(tr.get_text(" ")).split(":", 1)[-1]
        return _numero(resto)
    return None


def _somar(registros: Iterable[RegistroAcc], chave: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for r in registros:
        nome = getattr(r, chave) or "(sem informação)"
        d = out.setdefault(nome, {"registros": 0, "carga_horaria": 0.0})
        d["registros"] += 1
        d["carga_horaria"] = round(d["carga_horaria"] + (r.carga_horaria or 0.0), 2)
    return out


def parse_lista(html: str) -> ListaAcc:
    """Lista de registros de AACC, total aprovado e somas por status/categoria."""
    soup = soup_of(html)
    itens = _iter_registros(soup)
    if not itens and _tabela_lista(soup) is None and not _eh_pagina_aacc(soup):
        raise SigaaError("Página de AACC não reconhecida (o layout do SIGAA mudou?).")
    regs = [r for r, _ in itens]
    return ListaAcc(
        registros=regs,
        total_registros=len(regs),
        carga_horaria_total_aprovada=_total_aprovado(soup),
        por_status=_somar(regs, "status"),
        por_categoria=_somar(regs, "categoria"),
        mensagens=extract_messages(soup),
    )


def parse_detalhe(html: str) -> DetalheAcc:
    """Tela "Detalhes do Registro da Atividade" (``table.visualizacao``), sem dados pessoais."""
    soup = soup_of(html)
    tabela = soup.select_one("table.visualizacao")
    if tabela is None:
        msgs = extract_messages(soup)
        raise SigaaError(
            "Detalhe da AACC não encontrado"
            + (f": {' '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
        )
    d = DetalheAcc()
    for tr in tabela.find_all("tr"):
        th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = clean(th.get_text(" ")).rstrip(":").strip()
        valor = clean(td.get_text(" "))
        r = rotulo.casefold()
        if any(r == p or r.startswith(p + " ") for p in _ROTULOS_PESSOAIS):
            continue
        if r.startswith("tipo"):
            d.tipo = valor or None
            d.grupo, d.categoria, desc, d.carga_horaria_maxima_tipo = dividir_tipo(valor)
            d.descricao = desc or None
        elif r.startswith("comprovante"):
            d.comprovante = valor or None
        elif r.startswith("carga"):
            d.carga_horaria = _numero(valor)
        elif r.startswith("observa"):
            d.observacao = valor or None
        elif r.startswith("status"):
            d.status = valor or None
        elif rotulo:
            d.outros[rotulo] = valor
    return d


def link_comprovante(html: str) -> Tag | None:
    """Link ``jsfcljs`` "Baixar arquivo" do detalhe (devolve o comprovante)."""
    soup = soup_of(html)
    tabela = soup.select_one("table.visualizacao") or soup
    for a in tabela.find_all("a"):
        if "jsfcljs" not in (a.get("onclick") or ""):
            continue
        titulo = (a.get("title") or "").casefold()
        tr = a.find_parent("tr")
        th = tr.find("th") if tr else None
        if "baixar" in titulo or (th and "comprovante" in th.get_text().casefold()):
            return a
    return None


def parse_formulario(html: str) -> FormularioAcc:
    """Formulário multipart "Cadastrar Novo Registro" e as opções de tipo de AACC."""
    soup = soup_of(html)
    for inp in soup.find_all("input", attrs={"type": "file"}):
        form = inp.find_parent("form")
        if form is None or "multipart" not in (form.get("enctype") or "").lower():
            continue
        sel = form.find("select", attrs={"name": re.compile("tipo", re.IGNORECASE)}) or form.find(
            "select"
        )
        obs = form.find("input", attrs={"name": re.compile("observ", re.IGNORECASE)})
        proximo = next(
            (
                b
                for b in form.find_all("input", attrs={"type": "submit"})
                if b.get("name") and "próximo" in (b.get("value") or "").casefold()
            ),
            None,
        )
        if sel is None or obs is None or proximo is None:
            break
        tipos = []
        for opt in sel.find_all("option"):
            valor = (opt.get("value") or "").strip()
            rotulo = clean(opt.get_text(" "))
            if not valor or valor == "0" or rotulo.startswith("--"):
                continue
            grupo, categoria, descricao, ch = dividir_tipo(rotulo)
            tipos.append(TipoAcc(valor, grupo, categoria, descricao, ch, rotulo))
        maxlen = obs.get("maxlength")
        return FormularioAcc(
            form_id=form.get("id") or form.get("name"),
            action=form.get("action") or "",
            campo_arquivo=inp["name"],
            campo_tipo=sel["name"],
            campo_observacao=obs["name"],
            max_observacao=int(maxlen) if maxlen and maxlen.isdigit() else MAX_OBSERVACAO,
            botao_proximo=(proximo["name"], proximo.get("value", "")),
            tipos=tipos,
        )
    msgs = extract_messages(soup)
    raise SigaaError(
        "Formulário de novo registro de AACC não encontrado"
        + (f": {' '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
    )


def _mensagens_erro(soup: BeautifulSoup) -> list[str]:
    return [
        t
        for li in soup.select("#painel-erros ul.erros li, ul.erros li")
        if (t := clean(li.get_text(" ")))
    ]


def _rotulos_pagina(soup: BeautifulSoup) -> dict[str, str]:
    """Pares rótulo/valor visíveis (para mostrar a 2ª etapa sem dados pessoais)."""
    out: dict[str, str] = {}
    for tr in soup.select("table.visualizacao tr, table.formulario tr"):
        th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
        if th is None or td is None:
            continue
        rotulo = clean(th.get_text(" ")).rstrip(":").strip()
        r = rotulo.casefold()
        if not rotulo or any(r == p or r.startswith(p + " ") for p in _ROTULOS_PESSOAIS):
            continue
        out.setdefault(rotulo, clean(td.get_text(" "))[:200])
    return out


def _botoes(form: Tag) -> list[tuple[str, str, Tag]]:
    """(nome, texto, tag) de cada botão/link de ação do formulário."""
    out = []
    for b in form.find_all("input"):
        if (b.get("type") or "").lower() in ("submit", "button", "image") and b.get("name"):
            out.append((b["name"], clean(b.get("value") or b.get("alt") or ""), b))
    for b in form.find_all("button"):
        if b.get("name"):
            out.append((b["name"], clean(b.get_text(" ") or b.get("value") or ""), b))
    for a in form.find_all("a"):
        if "jsfcljs" in (a.get("onclick") or ""):
            out.append(("", clean(a.get_text(" ") or a.get("title") or ""), a))
    return out


def interpretar_etapa2(html: str) -> dict[str, Any]:
    """Interpreta a resposta de "Próximo Passo >>".

    ``situacao``:
      * ``"erro"``: o SIGAA recusou (mensagens de validação) ou voltou ao formulário;
      * ``"sucesso"``: o registro já foi cadastrado (sem tela de confirmação);
      * ``"confirmacao"``: tela com exatamente um botão final (Confirmar/Cadastrar/...);
      * ``"inesperada"``: qualquer outra coisa (não prosseguir).
    """
    soup = soup_of(html)
    erros = _mensagens_erro(soup)
    msgs = extract_messages(soup)
    rotulos = _rotulos_pagina(soup)
    base = {"mensagens": erros or msgs, "rotulos": rotulos}
    if erros:
        return {"situacao": "erro", **base}
    if soup.find("input", attrs={"type": "file"}) is not None:
        return {
            "situacao": "erro",
            **base,
            "mensagens": msgs or ["O SIGAA voltou ao formulário sem mensagem de erro."],
        }
    if any("sucesso" in m.casefold() for m in msgs):
        return {"situacao": "sucesso", **base}
    candidatos = []
    todos = []
    for form in soup.find_all("form"):
        for nome, texto, tag in _botoes(form):
            todos.append(texto)
            if _BOTAO_PROIBIDO_RE.search(texto) or not _BOTAO_FINAL_RE.search(texto):
                continue
            candidatos.append((form, nome, texto, tag))
    base["botoes"] = [t for t in todos if t]
    if len(candidatos) != 1:
        return {"situacao": "inesperada", **base}
    form, nome, texto, tag = candidatos[0]
    # campos que o usuário precisaria preencher (senha, declaração, etc.): não suportado
    extras = [
        i.get("name") or i.get("id") or i.get("type")
        for i in form.find_all(["input", "select", "textarea"])
        if (i.name != "input" or (i.get("type") or "text").lower() not in _TIPOS_OCULTOS)
    ]
    if extras:
        return {"situacao": "inesperada", **base, "campos_extras": extras}
    return {"situacao": "confirmacao", **base, "form": form, "botao": (nome, texto, tag)}


_TIPOS_OCULTOS = {"hidden", "submit", "button", "image", "reset"}


# --------------------------------------------------------------------------- escolha


_norm = normalizar

#: Prefixo mínimo (caracteres normalizados) para casar descrições cortadas pelo SIGAA.
MIN_PREFIXO_TIPO = 40
_FIM_CORTADO_RE = re.compile(r"[\s,;/-]+$")


def _descricao_comparavel(texto: str | None) -> str:
    """Descrição normalizada sem o "rabo" de um corte (", E/", " -", ",")."""
    return _FIM_CORTADO_RE.sub("", _norm(texto))


def _mesmo_tipo(registro: RegistroAcc, tipo: TipoAcc) -> bool:
    """A descrição da lista e a do select são cortadas pelo SIGAA (~200 caracteres do
    rótulo, às vezes no meio de "E/OU"): iguais, ou uma é prefixo longo da outra. Se as duas
    categorias forem conhecidas, também precisam ser iguais."""
    if registro.categoria and tipo.categoria and _norm(registro.categoria) != _norm(tipo.categoria):
        return False
    a, b = _descricao_comparavel(registro.descricao), _descricao_comparavel(tipo.descricao)
    if not a or not b:
        return False
    if a == b:
        return True
    curto, longo = sorted((a, b), key=len)
    return len(curto) >= MIN_PREFIXO_TIPO and longo.startswith(curto)


def escolher_registro(
    itens: list[tuple[RegistroAcc, Tag]], registro: str | int
) -> tuple[RegistroAcc, Tag]:
    """Registro pelo índice (1, 2, ... de ``listar_aacc``) ou por trecho único de
    data/tipo/observação/status."""
    if not itens:
        raise SigaaError("Não há registros de AACC.")
    alvo = str(registro).strip()
    if alvo.isdigit():
        n = int(alvo)
        if 1 <= n <= len(itens):
            return itens[n - 1]
        raise SigaaError(
            f"Índice {n} inválido: há {len(itens)} registro(s) de AACC (1 a {len(itens)})."
        )
    a = _norm(alvo)
    if not a:
        raise SigaaError("Informe o índice ou um trecho do registro de AACC.")

    def texto(r: RegistroAcc) -> str:
        return _norm(
            " ".join(
                x or ""
                for x in (r.data_original, r.data, r.categoria, r.descricao, r.observacao, r.status)
            )
        )

    candidatos = [i for i in itens if a in texto(i[0])]
    if len(candidatos) == 1:
        return candidatos[0]

    def resumo(r: RegistroAcc) -> str:
        desc = (r.descricao or "")[:50]
        return f"{r.indice}) {r.data_original} {r.categoria or ''} - {desc} [{r.observacao or ''}]"

    if not candidatos:
        opcoes = "; ".join(resumo(r) for r, _ in itens)
        raise SigaaError(f"Registro '{registro}' não encontrado. Registros: {opcoes}")
    opcoes = "; ".join(resumo(r) for r, _ in candidatos)
    raise SigaaError(f"Registro '{registro}' é ambíguo; use o índice. Correspondências: {opcoes}")


def escolher_tipo(tipos: list[TipoAcc], tipo: str) -> TipoAcc:
    """Tipo pelo id interno, pela descrição/rótulo exato ou por trecho único."""
    alvo = (tipo or "").strip()
    if not alvo:
        raise SigaaError("Informe o tipo da AACC (descrição ou trecho; veja tipos_aacc).")
    if alvo.isdigit():
        for t in tipos:
            if t.id == alvo:
                return t
    a = _norm(alvo)
    exatos = [
        t
        for t in tipos
        if a in (_norm(t.descricao), _norm(t.rotulo), _norm(f"{t.categoria} - {t.descricao}"))
    ]
    if len(exatos) == 1:
        return exatos[0]
    candidatos = exatos or [t for t in tipos if a in _norm(t.rotulo)]
    if len(candidatos) == 1:
        return candidatos[0]

    def resumo(t: TipoAcc) -> str:
        ch = f" ({t.carga_horaria:g}h)" if t.carga_horaria is not None else ""
        return f"[{t.id}] {t.categoria or ''} - {t.descricao}{ch}"

    if not candidatos:
        opcoes = "; ".join(resumo(t) for t in tipos) or "(nenhum)"
        raise SigaaError(f"Tipo de AACC '{tipo}' não encontrado. Tipos disponíveis: {opcoes}")
    opcoes = "; ".join(resumo(t) for t in candidatos)
    raise SigaaError(
        f"Tipo de AACC '{tipo}' é ambíguo; especifique um trecho maior ou o id. Opções: {opcoes}"
    )


# --------------------------------------------------------------------------- arquivos locais


def _tamanho_legivel(n: float) -> str:
    for un in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{int(n)} {un}" if un == "bytes" else f"{n:.1f} {un}"
        n /= 1024
    return str(n)


# --------------------------------------------------------------------------- navegação


async def _abrir_lista(nav: Navegador) -> httpx.Response:
    portal = await nav.portal()
    return await nav.clicar(portal, MENU_ACC)


def _link_detalhe(tr: Tag) -> Tag | None:
    return tr.find("a", title=re.compile(r"Detalhar", re.IGNORECASE)) or next(
        (a for a in tr.find_all("a") if "jsfcljs" in (a.get("onclick") or "")), None
    )


async def _abrir_detalhe(nav: Navegador, registro: str | int) -> tuple[RegistroAcc, httpx.Response]:
    lista = await _abrir_lista(nav)
    reg, tr = escolher_registro(_iter_registros(soup_of(lista.text)), registro)
    link = _link_detalhe(tr)
    if link is None:
        raise SigaaError(f"O registro {reg.indice} não tem a opção 'Detalhar' no SIGAA.")
    return reg, await nav.clicar_link(lista, link)


async def dados_lista(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        lista = await _abrir_lista(nav)
    return to_dict(parse_lista(lista.text))


async def dados_tipos(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        lista = await _abrir_lista(nav)
        form = await nav.clicar(lista, LINK_CADASTRAR, exact=False)
    f = parse_formulario(form.text)
    return {
        "tipos": to_dict(f.tipos),
        "total": len(f.tipos),
        "max_observacao": f.max_observacao,
        "mensagens": extract_messages(form.text),
    }


async def _baixar_comprovante(
    nav: Navegador, pagina: httpx.Response, reg: RegistroAcc
) -> tuple[DetalheAcc, httpx.Response]:
    """Do detalhe aberto (``pagina``), clica em "Baixar arquivo" e devolve o comprovante."""
    detalhe = parse_detalhe(pagina.text)
    link = link_comprovante(pagina.text)
    if link is None:
        raise SigaaError(f"O registro {reg.indice} não tem comprovante para baixar.")
    resp = await nav.clicar_link(pagina, link)
    if eh_pagina(resp):
        msgs = extract_messages(resp.text)
        raise SigaaError(
            "O SIGAA não devolveu o comprovante"
            + (f": {' '.join(msgs)}" if msgs else " (devolveu uma página HTML).")
        )
    return detalhe, resp


def _submissao_botao(
    pagina: httpx.Response, form: Tag, nome: str, tag: Tag
) -> tuple[jsf.FormSubmission, dict[str, Any] | None]:
    """POST do botão final da 2ª etapa (multipart se o formulário for multipart)."""
    if tag.name == "a":
        acao = jsf.parse_jsfcljs(tag.get("onclick", ""))
        if acao is None:
            raise SigaaError("Botão de confirmação em formato não suportado.")
        sub = jsf.build_submission(soup_of(pagina.text), acao, str(pagina.url))
    else:
        data = jsf.form_fields(form)
        data[nome] = tag.get("value", "")
        url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
        sub = jsf.FormSubmission(url=url, data=data)
    if "multipart" in (form.get("enctype") or "").lower():
        return jsf.FormSubmission(url=sub.url, data={}), {k: (None, v) for k, v in sub.data.items()}
    return sub, None


#: Máximo de comprovantes baixados na verificação de duplicidade (2 requisições cada).
MAX_COMPROVANTES_VERIFICADOS = 10


async def _comprovantes_iguais(
    nav: Navegador, tipo: TipoAcc, sha256: str
) -> tuple[list[int], list[str]]:
    """Baixa (sem salvar) os comprovantes dos registros do mesmo tipo e compara o SHA-256
    com o do arquivo novo. Devolve (índices iguais, observações sobre o que não deu)."""
    lista = await _abrir_lista(nav)
    itens = [(r, tr) for r, tr in _iter_registros(soup_of(lista.text)) if _mesmo_tipo(r, tipo)]
    iguais: list[int] = []
    notas: list[str] = []
    if len(itens) > MAX_COMPROVANTES_VERIFICADOS:
        notas.append(
            f"Só os {MAX_COMPROVANTES_VERIFICADOS} primeiros de {len(itens)} registros do "
            "mesmo tipo foram comparados."
        )
    for reg, tr in itens[:MAX_COMPROVANTES_VERIFICADOS]:
        link = _link_detalhe(tr)
        try:
            if link is None:
                raise SigaaError("sem a opção 'Detalhar'")
            det = await nav.clicar_link(lista, link)
            _, resp = await _baixar_comprovante(nav, det, reg)
        except (SigaaError, httpx.HTTPError) as e:
            notas.append(f"Registro {reg.indice}: comprovante não comparado ({mensagem_erro(e)}).")
            continue
        if hashlib.sha256(resp.content).hexdigest() == sha256:
            iguais.append(reg.indice)
    return iguais, notas


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def listar_aacc(atualizar: bool = False) -> Any:
    """Registros de AACC (Atividades Acadêmico-Científico-Culturais; no SIGAA: "Registro de Atividades Curriculares Complementares") do estudante.

    Origem: SIGAA, menu Ensino > Registro de Atividades Curriculares Complementares.
    Devolve cada registro (indice, data ISO e original, grupo, categoria, descrição do
    tipo, observação, carga horária em horas, status como "SUBMETIDO PARA ANÁLISE"), a
    carga horária total aprovada e somas de registros/horas por status e por categoria.
    O total exigido pelo currículo não aparece nesta página do SIGAA.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached("aacc:lista", lambda: dados_lista(get_client()), atualizar)


@ferramenta(SOMENTE_LEITURA)
async def detalhar_aacc(registro: str) -> Any:
    """Detalhe de um registro de AACC: tipo completo (grupo/categoria/descrição e teto de
    horas), nome do comprovante enviado, carga horária desenvolvida, observação e status.

    Args:
        registro: índice do registro em listar_aacc (1, 2, ...) ou trecho único da
            data, tipo, observação ou status.
    """

    async def f():
        async with get_client().navegar() as nav:
            reg, det = await _abrir_detalhe(nav, registro)
        return {"indice": reg.indice, "data": reg.data, **to_dict(parse_detalhe(det.text))}

    return await cached(f"aacc:detalhe:{_norm(str(registro))}", f)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_comprovante_aacc(registro: str, pasta: str | None = None) -> Any:
    """Baixa o comprovante (arquivo) enviado num registro de AACC e salva no disco local.

    Salva em ``pasta`` ou, se omitida, em SIGAA_DOWNLOAD_DIR/aacc (padrão
    ~/Downloads/sigaa/aacc); nunca sobrescreve: acrescenta " (1)", " (2)"... ao nome.
    Devolve caminho, tamanho em bytes e tipo MIME.

    Args:
        registro: índice do registro em listar_aacc (1, 2, ...) ou trecho único.
        pasta: pasta de destino (opcional).
    """
    async with get_client().navegar() as nav:
        reg, det = await _abrir_detalhe(nav, registro)
        detalhe, resp = await _baixar_comprovante(nav, det, reg)
    nome = nome_arquivo(detalhe.comprovante, resp)
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "aacc"), nome, resp.content)
    return {
        "registro": reg.indice,
        "arquivo": caminho.name,
        "caminho": str(caminho.resolve()),
        "tamanho": len(resp.content),
        "mime": mime_de(resp),
    }


@ferramenta(SOMENTE_LEITURA)
async def tipos_aacc(atualizar: bool = False) -> Any:
    """Tipos de AACC aceitos pelo currículo do estudante (para registrar_aacc).

    Abre o formulário "Cadastrar Novo Registro" do SIGAA SEM enviar nada e devolve cada
    opção: id interno (varia por currículo), grupo, categoria (ex.: ACADÊMICA, CIENTÍFICA,
    CULTURAL, EXTENSÃO), descrição e carga_horaria (teto de horas do tipo).

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached("aacc:tipos", lambda: dados_tipos(get_client()), atualizar)


def _problemas(
    tamanho: int, observacao: str, max_obs: int, lista: ListaAcc, tipo: TipoAcc
) -> tuple[list[str], list[str]]:
    probs, avisos = [], []
    if tamanho == 0:
        probs.append("O arquivo está vazio.")
    if not observacao.strip():
        probs.append("A observação/descrição é obrigatória no SIGAA.")
    if len(observacao) > max_obs:
        probs.append(
            f"A observação tem {len(observacao)} caracteres; o SIGAA aceita no máximo {max_obs}."
        )
    iguais = [
        r.indice
        for r in lista.registros
        if _mesmo_tipo(r, tipo) and _norm(r.observacao or "") == _norm(observacao)
    ]
    if iguais:
        avisos.append(
            "Já existe registro com o mesmo tipo e a mesma observação (índice "
            + ", ".join(map(str, iguais))
            + "); confira se não é duplicado."
        )
    return probs, avisos


def _aviso_teto(tipo: TipoAcc) -> str:
    teto = f"{tipo.carga_horaria:g} h" if tipo.carga_horaria is not None else "não informado"
    return (
        f"Teto de horas deste tipo: {teto}. O SIGAA registra a atividade pelo teto do tipo; "
        "a coordenação pode reduzir a carga horária na análise."
    )


@ferramenta(ESCRITA)
async def registrar_aacc(
    tipo: str,
    arquivo: str,
    observacao: str,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
    verificar_comprovantes_duplicados: bool = False,
) -> Any:
    """Registra uma nova AACC com comprovante (AÇÃO DE ESCRITA: solicita validação à
    coordenação do curso).

    Sem confirmar=true NADA é enviado: devolve uma prévia (tipo escolhido com teto de horas,
    nome/tamanho do arquivo, observação, problemas e avisos) e um token_confirmacao. Você
    DEVE mostrar a prévia ao usuário e só chamar de novo com confirmar=true e o
    token_confirmacao da prévia depois que ele confirmar explicitamente. Nunca confirme por
    conta própria. Depois de enviada, a solicitação vai para análise da coordenação e não
    pode ser desfeita por esta ferramenta. Com confirmar=true, envia o formulário, confirma
    a etapa final do SIGAA e verifica se o registro novo aparece na lista. Se a resposta
    trouxer resultado_incerto, NÃO repita: confira com listar_aacc(atualizar=true). Por
    segurança, arquivos ocultos, chaves/credenciais e pastas de configuração são recusados.

    Args:
        tipo: tipo da AACC: id, descrição ou trecho único dela (veja tipos_aacc).
        arquivo: caminho do arquivo local do comprovante (certificado, declaração...).
        observacao: observação/descrição da atividade (obrigatória, até 80 caracteres).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
        verificar_comprovantes_duplicados: só na prévia: baixa (sem salvar) os comprovantes
            dos registros do mesmo tipo (até 10; cerca de 2 requisições cada) e avisa se o
            MESMO arquivo (SHA-256) já foi usado. Comprovantes que o SIGAA não deixa baixar
            não entram na comparação.
    """
    upload = preparar_upload(arquivo)
    observacao = clean(observacao)
    async with get_client().navegar() as nav:
        lista_resp = await _abrir_lista(nav)
        antes = parse_lista(lista_resp.text)
        pagina = await nav.clicar(lista_resp, LINK_CADASTRAR, exact=False)
        form = parse_formulario(pagina.text)
        escolhido = escolher_tipo(form.tipos, tipo)
        problemas, avisos = _problemas(
            upload.tamanho, observacao, form.max_observacao, antes, escolhido
        )
        previa = {
            "tipo": to_dict(escolhido),
            "teto_horas_tipo": escolhido.carga_horaria,
            "arquivo": upload.nome,
            "caminho": str(upload.caminho),
            "tamanho": _tamanho_legivel(upload.tamanho),
            "tamanho_bytes": upload.tamanho,
            "sha256": upload.sha256,
            "observacao": observacao,
            "max_observacao": form.max_observacao,
            "registros_atuais": antes.total_registros,
        }
        avisos.append(_aviso_teto(escolhido))
        if verificar_comprovantes_duplicados and not confirmar:
            iguais, notas = await _comprovantes_iguais(nav, escolhido, upload.sha256)
            previa["comprovantes_verificados"] = True
            if iguais:
                avisos.append(
                    "O MESMO arquivo (SHA-256 idêntico) já foi usado como comprovante no(s) "
                    f"registro(s) {', '.join(map(str, iguais))}; confira se não é duplicado."
                )
            avisos.extend(notas)

        async def executar() -> dict[str, Any]:
            tag = jsf.find_form(soup_of(pagina.text), form.form_id)
            data = jsf.form_fields(tag)
            data[form.campo_tipo] = escolhido.id
            data[form.campo_observacao] = observacao
            data[form.botao_proximo[0]] = form.botao_proximo[1]
            sub = jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)
            files = {form.campo_arquivo: (upload.nome, upload.conteudo, upload.mime)}
            etapa2 = await nav.enviar(sub, files=files)
            res = interpretar_etapa2(etapa2.text)
            if res["situacao"] == "erro":
                return {"confirmado": False, "mensagens": res["mensagens"]}
            if res["situacao"] == "inesperada":
                return {
                    "erro": (
                        "A etapa seguinte do SIGAA veio num formato não reconhecido; o "
                        "registro NÃO foi confirmado. Conclua pelo SIGAA no navegador se "
                        "quiser (ou relate o problema)."
                    ),
                    "mensagens_sigaa": res["mensagens"],
                    "rotulos_sigaa": res["rotulos"],
                    "botoes_sigaa": res.get("botoes", []),
                    "campos_extras": res.get("campos_extras", []),
                }
            mensagens = res["mensagens"]
            if res["situacao"] == "confirmacao":
                f2, botao = res["form"], res["botao"]
                sub2, files2 = _submissao_botao(etapa2, f2, botao[0], botao[2])
                final = await nav.enviar(sub2, files=files2)
                soup_final = soup_of(final.text)
                if erros := _mensagens_erro(soup_final):
                    return {"confirmado": False, "mensagens": erros}
                mensagens = extract_messages(soup_final)
            verificacao = await _verificar_registro(nav, antes, escolhido, observacao)
            ok = verificacao["verificado_na_lista"] or any(
                "sucesso" in m.casefold() for m in mensagens
            )
            return {"confirmado": True if ok else None, "mensagens": mensagens, **verificacao}

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": escolhido.id,
                "arquivo": str(upload.caminho),
                "sha256": upload.sha256,
                "observacao": observacao,
            },
            executar=executar,
            aviso=(
                "NADA foi enviado. Mostre esta prévia ao usuário (inclusive os avisos) e peça "
                "confirmação explícita; só então chame registrar_aacc de novo com "
                "confirmar=true. Depois de enviada, a solicitação vai para análise da "
                "coordenação do curso e não pode ser desfeita por esta ferramenta."
            ),
            consulta="listar_aacc(atualizar=true)",
            cache_prefixo="aacc:",
            chave="enviado",
            recusa="O SIGAA recusou o registro",
            extras={"avisos": avisos},
        )


async def _verificar_registro(
    nav: Navegador, antes: ListaAcc, tipo: TipoAcc, observacao: str
) -> dict[str, Any]:
    """Depois do envio: o registro novo aparece na lista? (falha aqui não desfaz o envio)."""

    def iguais(lista: ListaAcc) -> list[RegistroAcc]:
        return [
            r
            for r in lista.registros
            if _mesmo_tipo(r, tipo) and _norm(r.observacao or "") == _norm(observacao)
        ]

    try:
        depois = parse_lista((await _abrir_lista(nav)).text)
    except (SigaaError, httpx.HTTPError) as e:
        return {
            "verificado_na_lista": None,
            "registro": None,
            "aviso": f"Enviado, mas não foi possível conferir na lista ({mensagem_erro(e)}); "
            "confira com listar_aacc(atualizar=true) antes de enviar de novo.",
        }
    novos = sorted(iguais(depois), key=lambda r: (r.data or "", r.indice))
    verificado = depois.total_registros > antes.total_registros and len(novos) > len(iguais(antes))
    out: dict[str, Any] = {
        "verificado_na_lista": verificado,
        "registro": to_dict(novos[-1]) if verificado else None,
    }
    if not verificado:
        out["aviso"] = (
            "O registro novo não foi identificado na lista; confira com "
            "listar_aacc(atualizar=true) antes de enviar de novo."
        )
    return out
