"""Partes comuns das ferramentas de inscrição (extensão, monitoria, mobilidade, estágio).

Não registra ferramentas (módulos com ``_`` não são carregados por ``features.carregar``).

* Questionário padrão do SIGAA (``/geral/questionario/_formulario_respostas.jsp``), usado na
  inscrição em cursos/eventos de extensão e em editais de mobilidade: ``rich:dataTable``
  ``...:dataTableQuestionario`` com uma linha por pergunta (``<b>N. texto</b>``, ``span.required``
  nas obrigatórias) e o campo conforme o tipo: ``respostaVf`` (rádio Verdadeiro/Falso),
  ``respostaDissertativa`` (textarea), ``respostaNumerica`` (texto), ``unicaEscolha`` (rádios),
  ``multiplaEscolha`` (checkboxes) ou ``input[type=file]`` (pergunta do tipo arquivo).
* Resolução das respostas do usuário (por número ou trecho da pergunta; alternativas pelo
  texto), com a lista de problemas (obrigatória sem resposta, pergunta inexistente...).
* Campos visíveis que o servidor não sabe preencher: a inscrição não é confirmada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, Tag

from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, normalizar
from sigaa_mcp.uploads import ArquivoUpload

#: Tipos de pergunta (nomes devolvidos ao modelo).
VF = "verdadeiro_falso"
DISSERTATIVA = "dissertativa"
NUMERICA = "numerica"
UNICA = "unica_escolha"
MULTIPLA = "multipla_escolha"
ARQUIVO = "arquivo"
DESCONHECIDO = "desconhecido"

_SUFIXOS = (
    (re.compile(r"respostaVf$"), VF),
    (re.compile(r"respostaDissertativa$"), DISSERTATIVA),
    (re.compile(r"respostaNumerica$"), NUMERICA),
    (re.compile(r"unicaEscolha$"), UNICA),
    (re.compile(r"multiplaEscolha$"), MULTIPLA),
)
_NUMERO_RE = re.compile(r"^\s*(\d+)\s*[.)-]\s*")
_SIM = {"verdadeiro", "v", "true", "sim", "s", "1"}
_NAO = {"falso", "f", "false", "nao", "n", "0"}
_TIPOS_IGNORADOS = {"hidden", "submit", "button", "image", "reset"}


class CamposDesconhecidos(SigaaError):
    """A etapa final pede algo que o servidor não preenche (nada foi enviado)."""

    def __init__(self, campos: list[str], html: str = "") -> None:
        self.campos = campos
        self.html = html
        super().__init__(
            "A etapa final pede campos ou termos que este servidor não preenche nem aceita "
            "pelo usuário: " + "; ".join(campos) + ". NADA foi enviado; conclua diretamente no "
            "SIGAA."
        )


@dataclass
class Alternativa:
    rotulo: str
    valor: str


@dataclass
class Pergunta:
    """Uma pergunta do questionário de inscrição (``campo`` = ``name`` no formulário)."""

    numero: int
    texto: str
    tipo: str
    obrigatoria: bool = False
    campo: str | None = None
    alternativas: list[Alternativa] = field(default_factory=list)

    def resumo(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "numero": self.numero,
            "pergunta": self.texto,
            "tipo": self.tipo,
            "obrigatoria": self.obrigatoria,
        }
        if self.alternativas:
            out["alternativas"] = [a.rotulo for a in self.alternativas]
        return out


# --------------------------------------------------------------------------- utilitários


def resumo_arquivo(up: ArquivoUpload) -> dict[str, Any]:
    """Nome, tamanho e SHA-256 resumido (16 primeiros dígitos) de um anexo."""
    return {"nome": up.nome, "tamanho_bytes": up.tamanho, "sha256": up.sha256[:16]}


def senha_configurada(nav: Navegador) -> str:
    """Senha do login (``SIGAA_SENHA``) para telas de "Confirme sua senha"; nunca exibida.

    Mesma abordagem de ``foto_perfil``: o núcleo não expõe a senha."""
    cliente = getattr(nav, "_c", None)
    return str(getattr(cliente, "_senha", "") or "")


def rotulo_campo(soup: BeautifulSoup | Tag, el: Tag) -> str:
    """Rótulo visível de um campo: ``label[for]``, ``th`` da linha, ``title`` ou o nome."""
    if el.get("id"):
        lab = soup.find("label", attrs={"for": el["id"]})
        if lab is not None and clean(lab.get_text(" ")):
            return clean(lab.get_text(" ")).rstrip(":")
    if el.get("title"):
        return clean(el["title"])
    tr = el.find_parent("tr")
    if tr is not None:
        th = tr.find("th")
        if th is not None and clean(th.get_text(" ")):
            return clean(th.get_text(" ")).rstrip(":").strip()
        texto = clean(tr.get_text(" "))
        if texto:
            return texto[:120]
    return el.get("name") or el.name


def campos_visiveis(form: Tag) -> list[Tag]:
    """Campos que o usuário veria e poderia preencher (sem hidden/botões/desabilitados)."""
    out = []
    for el in form.find_all(["input", "select", "textarea"]):
        tipo = (el.get("type") or "text").lower() if el.name == "input" else el.name
        if tipo in _TIPOS_IGNORADOS or not el.get("name"):
            continue
        if el.has_attr("disabled") or el.has_attr("readonly"):
            continue
        out.append(el)
    return out


def desconhecidos(form: Tag, conhecidos: set[str], soup: BeautifulSoup | Tag) -> list[str]:
    """Rótulos dos campos visíveis cujo ``name`` não está em ``conhecidos``."""
    rotulos = [
        rotulo_campo(soup, el) for el in campos_visiveis(form) if el["name"] not in conhecidos
    ]
    return list(dict.fromkeys(rotulos))


def pares_formulario(raiz: Tag, excluir: re.Pattern[str] | None = None) -> dict[str, str]:
    """Pares ``th`` -> ``td`` das linhas (dados exibidos na tela), sem campos de formulário e
    sem rótulos que casem com ``excluir`` (dados pessoais)."""
    out: dict[str, str] = {}
    for tr in raiz.find_all("tr"):
        th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
        if th is None or td is None or td.find(["input", "select", "textarea", "table"]):
            continue
        rot = clean(th.get_text(" ")).rstrip(":").strip()
        val = clean(td.get_text(" "))
        if not rot or not val or rot in out:
            continue
        if excluir is not None and excluir.search(normalizar(rot)):
            continue
        out[rot] = val
    return out


def escolher(itens: list[Any], alvo: str, *, rotulo, ident=None, nome: str = "item") -> Any:
    """Item por id (``ident``), índice (1, 2, ...) ou trecho único do rótulo."""
    texto = clean(alvo)
    if not texto:
        raise SigaaError(f"Informe o {nome} (id, número na lista ou trecho do título).")
    if not itens:
        raise SigaaError(f"{nome.capitalize()} '{alvo}' não encontrado: a lista está vazia.")
    if ident is not None:
        por_id = [i for i in itens if ident(i) and str(ident(i)) == texto]
        if len(por_id) == 1:
            return por_id[0]
    if texto.isdigit() and 1 <= int(texto) <= len(itens):
        return itens[int(texto) - 1]
    n = normalizar(texto)
    exatos = [i for i in itens if normalizar(rotulo(i)) == n]
    achados = exatos or [i for i in itens if n and n in normalizar(rotulo(i))]
    if len(achados) == 1:
        return achados[0]
    nomes = "; ".join(f"'{rotulo(i)}'" for i in (achados or itens)[:10])
    if not achados:
        raise SigaaError(f"{nome.capitalize()} '{alvo}' não encontrado. Opções: {nomes}.")
    raise SigaaError(f"{nome.capitalize()} '{alvo}' é ambíguo: {nomes}. Seja mais específico.")


# --------------------------------------------------------------------------- questionário


def _tabela_questionario(raiz: Tag) -> Tag | None:
    return raiz.find("table", id=re.compile(r"dataTableQuestionario$"))


def _linhas_diretas(tabela: Tag) -> list[Tag]:
    return [tr for tr in tabela.find_all("tr") if tr.find_parent("table") is tabela]


def _alternativas(raiz: Tag, inputs: list[Tag]) -> list[Alternativa]:
    out = []
    for inp in inputs:
        lab = raiz.find("label", attrs={"for": inp.get("id")}) if inp.get("id") else None
        rot = clean(lab.get_text(" ")) if lab is not None else clean(inp.get("value"))
        out.append(Alternativa(rotulo=rot, valor=inp.get("value", "on")))
    return out


def parse_questionario(raiz: BeautifulSoup | Tag) -> list[Pergunta]:
    """Perguntas do questionário de inscrição (vazio se a página não tiver questionário)."""
    tabela = _tabela_questionario(raiz)
    if tabela is None:
        return []
    perguntas: list[Pergunta] = []
    for tr in _linhas_diretas(tabela):
        b = tr.find("b")
        if b is None:
            continue
        bruto = clean(b.get_text(" "))
        m = _NUMERO_RE.match(bruto)
        numero = int(m.group(1)) if m else len(perguntas) + 1
        texto = bruto[m.end() :] if m else bruto
        p = Pergunta(numero=numero, texto=texto, tipo=DESCONHECIDO)
        p.obrigatoria = tr.select_one("span.required") is not None
        campos = [
            el
            for el in tr.find_all(["input", "textarea", "select"])
            if el.get("name") and (el.get("type") or "").lower() not in _TIPOS_IGNORADOS
        ]
        arquivo = next((el for el in campos if (el.get("type") or "").lower() == "file"), None)
        for el in campos:
            tipo = next((t for rx, t in _SUFIXOS if rx.search(el["name"])), None)
            if tipo is not None:
                p.tipo, p.campo = tipo, el["name"]
                break
        if p.tipo == DESCONHECIDO and arquivo is not None:
            p.tipo, p.campo = ARQUIVO, arquivo["name"]
        elif p.tipo == DESCONHECIDO and campos:  # layout diferente: pelo tipo do campo
            el = campos[0]
            tipo_el = (el.get("type") or "text").lower() if el.name == "input" else el.name
            p.tipo = {"radio": UNICA, "checkbox": MULTIPLA, "textarea": DISSERTATIVA}.get(
                tipo_el, DISSERTATIVA if tipo_el == "text" else DESCONHECIDO
            )
            p.campo = el["name"]
        if p.tipo in {VF, UNICA, MULTIPLA}:
            inputs = [el for el in campos if el["name"] == p.campo]
            p.alternativas = _alternativas(tr, inputs)
        perguntas.append(p)
    return perguntas


def nomes_questionario(perguntas: list[Pergunta]) -> set[str]:
    return {p.campo for p in perguntas if p.campo}


def _achar_pergunta(perguntas: list[Pergunta], chave: str) -> Pergunta:
    k = clean(str(chave))
    if k.isdigit():
        for p in perguntas:
            if p.numero == int(k):
                return p
    n = normalizar(k)
    exatas = [p for p in perguntas if normalizar(p.texto) == n]
    achadas = exatas or [p for p in perguntas if n and n in normalizar(p.texto)]
    if len(achadas) == 1:
        return achadas[0]
    lista = "; ".join(f"{p.numero}. {p.texto}" for p in perguntas) or "nenhuma"
    if not achadas:
        raise SigaaError(f"Pergunta '{chave}' não existe no questionário (perguntas: {lista}).")
    raise SigaaError(f"Pergunta '{chave}' é ambígua; use o número (perguntas: {lista}).")


def _alternativa(p: Pergunta, valor: str) -> Alternativa:
    alvo = normalizar(valor)
    exatas = [a for a in p.alternativas if normalizar(a.rotulo) == alvo]
    if len(exatas) == 1:
        return exatas[0]
    if alvo.isdigit() and 1 <= int(alvo) <= len(p.alternativas):
        return p.alternativas[int(alvo) - 1]
    for criterio in (lambda t: t.startswith(alvo), lambda t: alvo in t):
        achadas = [a for a in p.alternativas if alvo and criterio(normalizar(a.rotulo))]
        if len(achadas) == 1:
            return achadas[0]
        if len(achadas) > 1:
            break
    opcoes = "; ".join(a.rotulo for a in p.alternativas)
    raise SigaaError(
        f"Resposta '{valor}' não corresponde a uma única alternativa da pergunta {p.numero} "
        f"({opcoes})."
    )


@dataclass
class RespostasResolvidas:
    """Respostas prontas para o POST (``dados``/``arquivos``) e para a prévia."""

    dados: dict[str, Any] = field(default_factory=dict)
    arquivos: dict[str, tuple[str, bytes, str]] = field(default_factory=dict)
    previa: list[dict[str, Any]] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)
    #: forma canônica (amarrada ao token de confirmação)
    parametros: dict[str, Any] = field(default_factory=dict)


def _lista(valor: Any) -> list[str]:
    if isinstance(valor, list | tuple | set):
        return [clean(str(v)) for v in valor if clean(str(v))]
    return [v for v in (clean(x) for x in str(valor).split(";")) if v]


def resolver_respostas(
    perguntas: list[Pergunta],
    respostas: dict[str, Any] | None,
    documentos: dict[str, ArquivoUpload] | None = None,
) -> RespostasResolvidas:
    """Casa ``respostas`` (número ou trecho da pergunta -> valor) e ``documentos`` (pergunta
    do tipo arquivo -> arquivo validado) com o questionário."""
    out = RespostasResolvidas()
    escolhidas: dict[int, Any] = {}
    anexos: dict[int, ArquivoUpload] = {}
    for chave, valor in (respostas or {}).items():
        try:
            p = _achar_pergunta(perguntas, chave)
        except SigaaError as e:
            out.problemas.append(str(e))
            continue
        if p.tipo == ARQUIVO:
            out.problemas.append(
                f"A pergunta {p.numero} pede um arquivo: informe-o em 'documentos', não em "
                "'respostas'."
            )
            continue
        escolhidas[p.numero] = valor
    for chave, up in (documentos or {}).items():
        try:
            p = _achar_pergunta(perguntas, chave)
        except SigaaError as e:
            out.problemas.append(str(e))
            continue
        if p.tipo != ARQUIVO:
            out.problemas.append(f"A pergunta {p.numero} não é do tipo arquivo ('{p.texto}').")
            continue
        anexos[p.numero] = up
    for p in perguntas:
        item: dict[str, Any] = {"numero": p.numero, "pergunta": p.texto, "tipo": p.tipo}
        if p.tipo == ARQUIVO:
            up = anexos.get(p.numero)
            if up is None:
                if p.obrigatoria:
                    out.problemas.append(f"A pergunta {p.numero} ('{p.texto}') exige um arquivo.")
                item["arquivo"] = None
            else:
                out.arquivos[p.campo] = (up.nome, up.conteudo, up.mime)
                item["arquivo"] = resumo_arquivo(up)
                out.parametros[str(p.numero)] = {"arquivo": str(up.caminho), "sha256": up.sha256}
            out.previa.append(item)
            continue
        valor = escolhidas.get(p.numero)
        vazio = valor is None or (not isinstance(valor, list | tuple) and not clean(str(valor)))
        if vazio:
            if p.obrigatoria:
                out.problemas.append(f"Responda a pergunta {p.numero} ('{p.texto}'): obrigatória.")
            item["resposta"] = None
            out.previa.append(item)
            continue
        try:
            if p.tipo == DESCONHECIDO or p.campo is None:
                raise SigaaError(
                    f"A pergunta {p.numero} tem um tipo de campo que este servidor não preenche."
                )
            if p.tipo == VF:
                v = normalizar(str(valor))
                if v not in _SIM | _NAO:
                    raise SigaaError(
                        f"A pergunta {p.numero} é de verdadeiro/falso; responda 'verdadeiro' "
                        "ou 'falso'."
                    )
                marcado = "true" if v in _SIM else "false"
                out.dados[p.campo] = marcado
                item["resposta"] = "Verdadeiro" if marcado == "true" else "Falso"
            elif p.tipo == NUMERICA:
                v = clean(str(valor))
                if not re.fullmatch(r"-?\d+", v):
                    raise SigaaError(f"A pergunta {p.numero} pede um número inteiro.")
                out.dados[p.campo] = v
                item["resposta"] = v
            elif p.tipo == DISSERTATIVA:
                v = str(valor).strip()
                out.dados[p.campo] = v
                item["resposta"] = v
            elif p.tipo == UNICA:
                a = _alternativa(p, str(valor))
                out.dados[p.campo] = a.valor
                item["resposta"] = a.rotulo
            else:  # MULTIPLA
                alts = [_alternativa(p, v) for v in _lista(valor)]
                out.dados[p.campo] = [a.valor for a in alts]
                item["resposta"] = [a.rotulo for a in alts]
        except SigaaError as e:
            out.problemas.append(str(e))
            item["resposta"] = None
        if item.get("resposta") is not None:
            out.parametros[str(p.numero)] = item["resposta"]
        out.previa.append(item)
    return out
