"""Biblioteca (menu Biblioteca do portal do discente): empréstimos, histórico, acervo e renovação.

Mapeamento das páginas em ``docs/features/biblioteca.md``. Só a renovação é **escrita**: sem
``confirmar=True`` a ferramenta devolve apenas uma prévia. Nunca clique em "Cadastrar para
Utilizar os Serviços", "Emitir Documento de Quitação" (encerra o vínculo com a biblioteca),
reservas ou agendamentos: este módulo não tem código para nenhuma dessas ações.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, cached, erro, get_client, invalidar_cache, mcp
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

#: Horário de Rondônia (UTC-4, sem horário de verão), usado nos prazos do SIGAA da UNIR.
FUSO_SIGAA = timezone(timedelta(hours=-4))

MENU_ATIVOS = "Visualizar Empréstimos Ativos"
MENU_RENOVAR = "Renovar Meus Empréstimos"
MENU_HISTORICO = "Meu Histórico de Empréstimos"
MENU_ACERVO = "Pesquisar Material no Acervo"

#: Caminho do formulário de renovação: nenhum POST para cá sem ``confirmar=True``.
URL_RENOVAR = "/biblioteca/circulacao/renovaMeusEmprestimos.jsf"

#: Rótulos da busca multicampo ("Pesquisar Material no Acervo" > aba Multi Campo).
CAMPOS_BUSCA = {
    "titulo": "Título",
    "autor": "Autor",
    "assunto": "Assunto",
    "editora": "Editora",
    "local": "Local de Publicação",
}
#: Detalhar exemplares abre uma página por título: limite para não sobrecarregar o SIGAA.
MAX_DETALHES_EXEMPLARES = 5

_DATA_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?")
_ANO_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2})\b")
_TOTAL_RE = re.compile(r"de\s+(\d+)\s*\)?\s*$")


# --------------------------------------------------------------------------- modelos


@dataclass
class Emprestimo:
    """Um empréstimo (ativo, renovável ou do histórico). Datas em ISO, horário de Rondônia."""

    material: str | None = None  # "Autor Título" como o SIGAA exibe
    codigo: str | None = None  # código de barras do exemplar
    biblioteca: str | None = None
    localizacao: str | None = None  # número de chamada
    tipo: str | None = None  # tipo do empréstimo (ex.: NORMAL)
    data_emprestimo: str | None = None
    prazo_devolucao: str | None = None
    data_renovacao: str | None = None
    data_devolucao: str | None = None
    renovacoes: int | None = None  # renovações já feitas
    renovacoes_permitidas: int | None = None
    em_aberto: bool | None = None
    atrasado: bool | None = None  # em aberto e com prazo vencido
    devolvido_com_atraso: bool | None = None
    renovavel: bool | None = None  # só na tela de renovação
    situacao: str | None = None
    outros: dict[str, str] | None = None  # colunas não reconhecidas (rótulo -> valor)


@dataclass
class ExemplaresBiblioteca:
    biblioteca: str
    total: int = 0
    disponiveis: int = 0
    consulta_local: int = 0  # exemplares só para consulta local (não saem por empréstimo)
    situacoes: dict[str, int] = field(default_factory=dict)  # ex.: {"Emprestado": 2}


@dataclass
class TituloAcervo:
    titulo: str
    autor: str | None = None
    edicao: str | None = None
    editora: str | None = None
    ano: str | None = None
    quantidade: int | None = None  # coluna "Qtd." (materiais ativos)
    id_titulo: str | None = None  # id público do catálogo
    exemplares: list[ExemplaresBiblioteca] | None = None


@dataclass
class ItemRenovacao:
    """Linha da tela "Renovar Empréstimos" com o checkbox correspondente (uso interno)."""

    emprestimo: Emprestimo
    checkbox: tuple[str, str] | None  # (name, value) do checkbox; None = não renovável


# --------------------------------------------------------------------------- utilitários


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def data_iso(texto: str | None) -> str | None:
    """'21/11/2023 23:59' -> '2023-11-21T23:59'; '21/11/2023' -> '2023-11-21'."""
    if not texto or not (m := _DATA_RE.search(texto)):
        return None
    d, mes, a, h, mi = m.groups()
    try:
        dt = datetime(int(a), int(mes), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M") if h else dt.strftime("%Y-%m-%d")


def _dt(iso: str | None) -> datetime | None:
    if not iso:
        return None
    dt = datetime.fromisoformat(iso)
    if len(iso) == 10:  # só a data: o prazo vale até o fim do dia
        dt = dt.replace(hour=23, minute=59)
    return dt.replace(tzinfo=FUSO_SIGAA)


def _vermelho(td: Tag) -> bool:
    return any(
        "red" in (n.get("style") or "").replace(" ", "").lower() for n in [td, *td.find_all(True)]
    )


def mensagens_pagina(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA: ``ul.erros/info`` e os alertas do portal beta (``Ops! ...``).

    O aviso de manutenção (``.alert-warning``) é ignorado.
    """
    soup = soup_of(html) if isinstance(html, str) else html
    msgs = extract_messages(soup)
    for div in soup.select("#painel-mensagens .alert"):
        if "alert-warning" in (div.get("class") or []):
            continue
        t = clean(div.get_text(" ")).replace("×", "").replace("Fechar", "").strip()
        if t and t not in msgs:
            msgs.append(t)
    return msgs


def _avisos_vazio(form: Tag) -> list[str]:
    """Textos soltos tipo "Usuário não possui empréstimos ativos" (``div`` em vermelho)."""
    out = []
    for div in form.find_all("div"):
        t = clean(div.get_text(" "))
        if t and len(t) < 200 and t not in out and re.search(r"n[ãa]o possui", t, re.IGNORECASE):
            out.append(t)
    return out


def _cabecalhos(tabela: Tag) -> list[str]:
    thead = tabela.find("thead")
    linha = (thead.find_all("tr") if thead else [])[-1:] or [tabela.find("tr")]
    if not linha or linha[0] is None:
        return []
    return [clean(c.get_text(" ")) for c in linha[0].find_all(["th", "td"], recursive=False)]


def _linhas(tabela: Tag) -> list[Tag]:
    """``tr`` da tabela (sem as de tabelas aninhadas, sem cabeçalho/rodapé)."""
    return [
        tr
        for tr in tabela.find_all("tr")
        if tr.find_parent("table") is tabela and tr.find_parent(["thead", "tfoot"]) is None
    ]


# Material como aparece nas linhas de descrição: "CODIGO - Autor Título - Biblioteca X ."
_MATERIAL_RE = re.compile(r"^(?P<codigo>[A-Z]?\d[\w.]*)\s+-\s+(?P<resto>.+)$")


def _descricao_material(texto: str) -> dict[str, str | None]:
    """Separa código, material, biblioteca e localização da descrição do exemplar."""
    texto = clean(texto)
    localizacao = None
    if m := re.search(r"Localiza[çc][ãa]o\s*:\s*(.+)$", texto, re.IGNORECASE):
        localizacao = m.group(1).strip() or None
        texto = texto[: m.start()].strip()
    codigo = biblioteca = None
    if m := _MATERIAL_RE.match(texto):
        codigo, texto = m.group("codigo"), m.group("resto")
    texto = texto.rstrip(" .")
    if " - " in texto:
        antes, depois = texto.rsplit(" - ", 1)
        if re.search(r"biblioteca|bib\b|p[óo]lo|setorial|central", depois, re.IGNORECASE):
            texto, biblioteca = antes.strip(), depois.strip(" .")
    return {
        "codigo": codigo,
        "material": texto or None,
        "biblioteca": biblioteca,
        "localizacao": localizacao,
    }


def _renovacoes(texto: str) -> tuple[int | None, int | None]:
    nums = [int(n) for n in re.findall(r"\d+", texto)]
    if not nums:
        return None, None
    return nums[0], (nums[1] if len(nums) > 1 else None)


def _aplicar_coluna(e: Emprestimo, rotulo: str, valor: str, td: Tag) -> bool:
    """Preenche o campo correspondente ao cabeçalho; ``False`` se a coluna não é conhecida."""
    r = _norm(rotulo)
    v = valor or None
    if not r:
        return True
    if "renova" in r and "data" not in r:
        e.renovacoes, e.renovacoes_permitidas = _renovacoes(valor)
        if "permitid" in r or "máx" in r or "max" in r:  # coluna só com o limite
            e.renovacoes, e.renovacoes_permitidas = None, e.renovacoes
    elif "renova" in r:
        e.data_renovacao = data_iso(valor)
    elif "prazo" in r or "devolver" in r or ("devolu" in r and "previst" in r):
        e.prazo_devolucao = data_iso(valor)
        if e.prazo_devolucao and _vermelho(td):
            e.atrasado = True
    elif "devolu" in r:
        e.data_devolucao = data_iso(valor)
        if e.data_devolucao and _vermelho(td):
            e.devolvido_com_atraso = True
    elif "empr" in r and ("data" in r or r.startswith("empr")) and "tipo" not in r:
        e.data_emprestimo = data_iso(valor)
    elif "aberto" in r:
        e.em_aberto = _norm(valor) in {"sim", "s"} if v else None
    elif "tipo" in r:
        e.tipo = v
    elif "biblioteca" in r:
        e.biblioteca = v
    elif "localiza" in r:
        e.localizacao = v
    elif "código" in r or "codigo" in r or "barras" in r or r in {"exemplar", "registro"}:
        e.codigo = v
    elif any(k in r for k in ("material", "título", "titulo", "obra", "descri", "autor")):
        d = _descricao_material(valor)
        e.material = d["material"]
        e.codigo = e.codigo or d["codigo"]
        e.biblioteca = e.biblioteca or d["biblioteca"]
        e.localizacao = e.localizacao or d["localizacao"]
    elif "situa" in r or "status" in r:
        e.situacao = v
    else:
        return False
    return True


def _completar(e: Emprestimo, agora: datetime) -> None:
    prazo = _dt(e.prazo_devolucao)
    if prazo is not None:
        aberto = e.em_aberto if e.em_aberto is not None else e.data_devolucao is None
        if aberto:
            e.atrasado = bool(e.atrasado) or prazo < agora
        else:
            e.atrasado = False
            dev = _dt(e.data_devolucao)
            if dev is not None and e.devolvido_com_atraso is None:
                e.devolvido_com_atraso = dev > prazo


def _tabela_emprestimos(soup: BeautifulSoup | Tag) -> Tag | None:
    """Tabela cujo cabeçalho fala de prazo/empréstimo (``listagem`` ou ``tabelaRelatorio*``)."""
    for tabela in soup.find_all("table"):
        cab = " ".join(_norm(c) for c in _cabecalhos(tabela))
        if ("prazo" in cab or "devolu" in cab) and ("empr" in cab or "material" in cab):
            return tabela
    return None


def _iter_emprestimos(tabela: Tag, agora: datetime | None = None) -> list[tuple[Emprestimo, Tag]]:
    """Empréstimos da tabela com a linha principal (``tr``) de cada um.

    Linhas com uma única célula (``colspan``) logo após a principal trazem a descrição do
    material ("CODIGO - Autor Título - Biblioteca ." + "Localização: ...").
    """
    agora = agora or datetime.now(FUSO_SIGAA)
    cab = _cabecalhos(tabela)
    itens: list[tuple[Emprestimo, Tag]] = []
    for tr in _linhas(tabela):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        texto = clean(tr.get_text(" "))
        if len(tds) == 1:
            if itens and texto and itens[-1][0].material is None:
                e = itens[-1][0]
                d = _descricao_material(tds[0].get_text(" "))
                e.material = d["material"]
                e.codigo = e.codigo or d["codigo"]
                e.biblioteca = e.biblioteca or d["biblioteca"]
                e.localizacao = e.localizacao or d["localizacao"]
            continue
        if not texto and tr.find("input") is None:
            continue
        e = Emprestimo()
        outros: dict[str, str] = {}
        for rotulo, td in zip(cab, tds, strict=False):
            valor = clean(td.get_text(" "))
            if not _aplicar_coluna(e, rotulo, valor, td) and valor:
                outros[rotulo] = valor
        e.outros = outros or None
        itens.append((e, tr))
    for e, _ in itens:
        _completar(e, agora)
    return itens


# --------------------------------------------------------------------------- parsers (puros)


def _form_por_acao(soup: BeautifulSoup, trecho: str) -> Tag | None:
    return soup.find("form", action=re.compile(re.escape(trecho)))


def parse_emprestimos_ativos(html: str, agora: datetime | None = None) -> dict[str, Any]:
    """Página "Visualizar Meus Empréstimos em Aberto" (``visualizaMeusEmprestimos.jsf``).

    Sem empréstimos/sem vínculo: lista vazia + mensagens do SIGAA. Página desconhecida e sem
    mensagem: ``SigaaError``.
    """
    soup = soup_of(html)
    form = _form_por_acao(soup, "visualizaMeusEmprestimos")
    msgs = mensagens_pagina(soup)
    if form is None:
        if msgs:
            return {"emprestimos": [], "mensagens": msgs}
        raise SigaaError("Página de empréstimos ativos não reconhecida (o layout do SIGAA mudou?).")
    tabela = _tabela_emprestimos(form)
    itens = _iter_emprestimos(tabela, agora) if tabela is not None else []
    msgs += [m for m in _avisos_vazio(form) if m not in msgs]
    if tabela is None and not msgs:
        raise SigaaError("Tabela de empréstimos ativos não encontrada (o layout do SIGAA mudou?).")
    for e, _ in itens:
        if e.em_aberto is None:
            e.em_aberto = True
    return {"emprestimos": [e for e, _ in itens], "mensagens": msgs}


def parse_historico(html: str, agora: datetime | None = None) -> dict[str, Any]:
    """Relatório "Histórico de Empréstimos de um Usuário" (``historicoEmprestimos.jsf``).

    O quadro de dados cadastrais do topo (matrícula, nome, e-mail, endereço) é ignorado.
    """
    soup = soup_of(html)
    msgs = mensagens_pagina(soup)
    tabela = _tabela_emprestimos(soup)
    if tabela is None:
        if msgs:
            return {"emprestimos": [], "total": 0, "mensagens": msgs}
        if re.search(r"hist[óo]rico de empr[ée]stimos", soup.get_text(" "), re.IGNORECASE):
            return {"emprestimos": [], "total": 0, "mensagens": ["Nenhum empréstimo encontrado."]}
        raise SigaaError("Histórico de empréstimos não reconhecido (o layout do SIGAA mudou?).")
    itens = [e for e, _ in _iter_emprestimos(tabela, agora)]
    total = len(itens)
    if (pe := tabela.find("tfoot")) and (m := re.search(r"(\d+)", pe.get_text(" "))):
        total = int(m.group(1))
    return {"emprestimos": itens, "total": total, "mensagens": msgs}


def parse_renovaveis(html: str, agora: datetime | None = None) -> dict[str, Any]:
    """Tela "Renovar Empréstimos" (``renovaMeusEmprestimos.jsf``): itens + checkbox de cada um."""
    soup = soup_of(html)
    form = _form_por_acao(soup, URL_RENOVAR) or soup.find(
        "form", id="formularioRenovamaMeusEmprestimos"
    )
    msgs = mensagens_pagina(soup)
    if form is None:
        if msgs:
            return {"itens": [], "mensagens": msgs, "form": None}
        raise SigaaError("Tela de renovação não reconhecida (o layout do SIGAA mudou?).")
    msgs += [m for m in _avisos_vazio(form) if m not in msgs]
    tabela = _tabela_emprestimos(form)
    itens: list[ItemRenovacao] = []
    if tabela is not None:
        for e, tr in _iter_emprestimos(tabela, agora):
            cb = tr.find("input", attrs={"type": "checkbox"})
            ok = cb is not None and cb.get("name") and not cb.has_attr("disabled")
            e.renovavel = bool(ok)
            if e.em_aberto is None:
                e.em_aberto = True
            itens.append(ItemRenovacao(e, (cb["name"], cb.get("value") or "on") if ok else None))
    elif not msgs:
        raise SigaaError("Tabela de empréstimos renováveis não encontrada (layout mudou?).")
    return {"itens": itens, "mensagens": msgs, "form": form}


def parse_resultados_acervo(html: str) -> dict[str, Any]:
    """Resultado da busca no acervo (``buscaInternaAcervo.jsf``, ``table#listagem``)."""
    soup = soup_of(html)
    msgs = mensagens_pagina(soup)
    form = soup.find("form", id="formBuscaInternaAcervoBibliotecaResultado")
    tabela = (form or soup).find("table", id="listagem")
    if tabela is None:
        if msgs or soup.find("form", id="formBuscaInternaMultiCampo"):
            return {"titulos": [], "total": 0, "mensagens": msgs}
        raise SigaaError("Resultado da busca no acervo não reconhecido (layout mudou?).")
    cab = [_norm(c) for c in _cabecalhos(tabela)]
    titulos: list[TituloAcervo] = []
    for tr in _linhas(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 4:
            continue
        col: dict[str, Tag] = {c: td for c, td in zip(cab, tds, strict=False) if c}
        texto = {c: clean(td.get_text(" ")) for c, td in col.items()}
        titulo = (texto.get("título") or texto.get("titulo") or "").rstrip(" /:;")
        if not titulo:
            continue
        ano_txt = texto.get("ano", "")
        anos = _ANO_RE.findall(ano_txt)
        editora = clean(_ANO_RE.sub("", ano_txt)).strip(" .,;:") or None
        qtd = next((v for k, v in texto.items() if k.startswith("qtd")), "")
        link = tr.find("a", onclick=re.compile(r"idTitulo"))
        acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link else None
        titulos.append(
            TituloAcervo(
                titulo=titulo,
                autor=texto.get("autor") or None,
                edicao=texto.get("edição") or texto.get("edicao") or None,
                editora=editora,
                ano=anos[-1] if anos else None,
                quantidade=int(qtd) if qtd.isdigit() else None,
                id_titulo=acao.params.get("idTitulo") if acao else None,
            )
        )
    total = len(titulos)
    if tabela.caption and (m := _TOTAL_RE.search(clean(tabela.caption.get_text(" ")))):
        total = int(m.group(1))
    return {"titulos": titulos, "total": total, "mensagens": msgs}


def parse_exemplares(html: str) -> list[ExemplaresBiblioteca]:
    """Página de detalhes do título (``paginaDetalhesMateriaisInterna.jsf``): exemplares por
    biblioteca (linhas ``tr.biblioteca`` seguidas das linhas de cada exemplar)."""
    soup = soup_of(html)
    form = soup.find("form", id="formDetalhesMateriaisInterno") or soup
    tabela = None
    for t in form.find_all("table"):
        cab = [_norm(c) for c in _cabecalhos(t)]
        if any(c.startswith("situa") for c in cab) and any("localiza" in c for c in cab):
            tabela = t
            break
    if tabela is None:
        for th in form.find_all("th"):
            if _norm(th.get_text(" ")).startswith("situa") and (t := th.find_parent("table")):
                tabela = t
    if tabela is None:
        return []
    cab: list[str] = []
    for thead in tabela.find_all("thead"):
        ths = [_norm(th.get_text(" ")) for th in thead.find_all("th")]
        if any("localiza" in c for c in ths):
            cab = ths
    out: list[ExemplaresBiblioteca] = []
    atual: ExemplaresBiblioteca | None = None
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead"):
            continue
        if "biblioteca" in (tr.get("class") or []):
            atual = ExemplaresBiblioteca(biblioteca=clean(tr.find("td").get_text(" ")))
            out.append(atual)
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 3 or atual is None:
            continue
        col = {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False)}
        situacao = next((v for k, v in col.items() if k.startswith("situa")), "")
        if not situacao:
            continue
        atual.total += 1
        atual.situacoes[situacao] = atual.situacoes.get(situacao, 0) + 1
        if _norm(situacao).startswith("dispon"):
            atual.disponiveis += 1
        status = " ".join(_norm(v) for k, v in col.items() if k in ("status", "coleção"))
        if "consulta local" in status:
            atual.consulta_local += 1
    return out


def interpretar_resultado_renovacao(html: str) -> dict[str, Any]:
    """Resposta do POST de renovação: ``confirmado`` True (sucesso), False (erro) ou None."""
    soup = soup_of(html)
    erros = [clean(li.get_text(" ")) for li in soup.select("ul.erros li")]
    erros += [
        clean(d.get_text(" ")).replace("×", "").replace("Fechar", "").strip()
        for d in soup.select("#painel-mensagens .alert-danger")
    ]
    msgs = mensagens_pagina(soup)
    texto = _norm(soup.get_text(" "))
    if erros:
        return {"confirmado": False, "mensagens": [e for e in erros if e]}
    if any(re.search(r"sucesso|renovad", m, re.IGNORECASE) for m in msgs) or (
        "comprovante" in texto and "renova" in texto
    ):
        return {"confirmado": True, "mensagens": msgs}
    return {"confirmado": None, "mensagens": msgs}


def escolher_itens(
    itens: list[ItemRenovacao], alvos: list[str]
) -> tuple[list[ItemRenovacao], list[str]]:
    """Casa cada alvo com um item pelo código (exato) ou por trecho único do material.

    ``["todos"]`` seleciona todos os renováveis. Devolve (selecionados, problemas).
    """
    if [_norm(a) for a in alvos] in (["todos"], ["*"]):
        return [i for i in itens if i.emprestimo.renovavel], []
    selecionados: list[ItemRenovacao] = []
    problemas: list[str] = []
    for alvo in alvos:
        a = _norm(alvo)
        if not a:
            continue
        exatos = [i for i in itens if i.emprestimo.codigo and _norm(i.emprestimo.codigo) == a]
        cand = exatos or [i for i in itens if a in _norm(i.emprestimo.material or "")]
        if len(cand) != 1:
            opcoes = "; ".join(
                f"{i.emprestimo.codigo or '?'} ({i.emprestimo.material})" for i in (cand or itens)
            )
            motivo = "é ambíguo" if cand else "não foi encontrado"
            problemas.append(f"Item '{alvo}' {motivo}. Opções: {opcoes or '(nenhuma)'}")
            continue
        if cand[0] not in selecionados:
            selecionados.append(cand[0])
    return selecionados, problemas


def montar_renovacao(
    form: Tag, selecionados: list[ItemRenovacao], base_url: str
) -> jsf.FormSubmission:
    """POST "Renovar Empréstimos Selecionados" com os checkboxes escolhidos marcados."""
    data = jsf.form_fields(form)
    for cb in form.find_all("input", attrs={"type": "checkbox"}):
        if cb.get("name"):
            data.pop(cb["name"], None)  # desmarca tudo; marca só o que foi pedido
    for item in selecionados:
        assert item.checkbox is not None
        nome, valor = item.checkbox
        data[nome] = valor
    url = urljoin(base_url, form.get("action") or base_url)
    botao = form.find(
        "input", attrs={"type": "submit", "value": re.compile(r"renovar", re.IGNORECASE)}
    )
    if botao is not None and botao.get("name"):
        data[botao["name"]] = botao.get("value", "")
        return jsf.FormSubmission(url=url, data=data)
    link = None
    for a in form.find_all("a"):
        if "jsfcljs" in (a.get("onclick") or "") and re.search(
            r"renovar", a.get_text(" ") + (a.get("title") or ""), re.IGNORECASE
        ):
            link = a
            break
    acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link else None
    if acao is None:
        raise SigaaError("Botão 'Renovar Empréstimos Selecionados' não encontrado na página.")
    data.update(acao.params)
    return jsf.FormSubmission(url=url, data=data)


# --------------------------------------------------------------------------- navegação


async def _abrir(nav: Navegador, menu: str) -> httpx.Response:
    return await nav.clicar(await nav.portal(), menu)


async def dados_ativos(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        html = (await _abrir(nav, MENU_ATIVOS)).text
    res = parse_emprestimos_ativos(html)
    return {
        "emprestimos": to_dict(res["emprestimos"]),
        "total": len(res["emprestimos"]),
        "mensagens": res["mensagens"],
    }


def _form_historico(soup: BeautifulSoup) -> Tag | None:
    return _form_por_acao(soup, "emiteHistoricoEmprestimos")


async def dados_historico(client: Any, limite: int) -> dict[str, Any]:
    """Abre "Meu Histórico de Empréstimos" e emite o relatório sem período (= todos)."""
    async with client.navegar() as nav:
        pagina = await _abrir(nav, MENU_HISTORICO)
        soup = soup_of(pagina.text)
        form = _form_historico(soup)
        if form is None:
            res = parse_historico(pagina.text)  # sem vínculo: mensagens do SIGAA
        else:
            data = jsf.form_fields(form)
            for inp in form.find_all("input", attrs={"type": "text"}):
                data[inp["name"]] = ""  # Data Inicial/Final vazias = todo o histórico
            botao = form.find(
                "input", attrs={"type": "submit", "value": re.compile(r"emitir", re.IGNORECASE)}
            )
            if botao is None:
                raise SigaaError("Botão 'Emitir Histórico' não encontrado (layout mudou?).")
            data[botao["name"]] = botao.get("value", "")
            url = urljoin(str(pagina.url), form.get("action") or "")
            resp = await nav.enviar(jsf.FormSubmission(url=url, data=data))
            res = parse_historico(resp.text)
    itens = res["emprestimos"]
    return {
        "emprestimos": to_dict(itens[: max(limite, 0)]),
        "total": res["total"],
        "mostrando": min(len(itens), max(limite, 0)),
        "mensagens": res["mensagens"],
    }


def montar_busca_acervo(
    pagina: httpx.Response, termo: str, campo: str, por_pagina: int
) -> jsf.FormSubmission:
    """Busca "Multi Campo" com um único campo marcado (rótulos lidos da página)."""
    soup = soup_of(pagina.text)
    form = soup.find("form", id="formBuscaInternaMultiCampo")
    if form is None:  # sem acesso à biblioteca: o portal volta com "Ops! ..."
        msgs = mensagens_pagina(soup)
        raise SigaaError(
            "; ".join(msgs) or "Formulário de busca no acervo não encontrado (layout mudou?)."
        )
    data = jsf.form_fields(form)
    rotulo = _norm(CAMPOS_BUSCA[campo])
    preenchido = False
    for tr in form.find_all("tr"):
        th = tr.find("th")
        if th is None:
            continue
        r = _norm(th.get_text(" ")).rstrip(":").strip()
        if r == rotulo:
            texto = tr.find("input", attrs={"type": "text"})
            cb = tr.find("input", attrs={"type": "checkbox"})
            if texto is None or cb is None:
                break
            data[texto["name"]] = termo
            data[cb["name"]] = "on"
            preenchido = True
        elif r.startswith("registros por p") and (sel := tr.find("select")):
            valores = [o.get("value") for o in sel.find_all("option")]
            if str(por_pagina) in valores:
                data[sel["name"]] = str(por_pagina)
    if not preenchido:
        raise SigaaError(f"Campo '{CAMPOS_BUSCA[campo]}' não encontrado no formulário de busca.")
    botao = form.find(
        "input", attrs={"type": "submit", "value": re.compile(r"^Pesquisar$", re.IGNORECASE)}
    )
    if botao is None:
        raise SigaaError("Botão 'Pesquisar' não encontrado no formulário de busca.")
    data[botao["name"]] = botao.get("value", "")
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.get("action") or ""), data=data)


async def dados_acervo(
    client: Any, termo: str, campo: str, limite: int, exemplares: bool
) -> dict[str, Any]:
    por_pagina = next((n for n in (25, 50, 100) if limite <= n), 100)
    async with client.navegar() as nav:
        pagina = await _abrir(nav, MENU_ACERVO)
        soup = soup_of(pagina.text)
        if soup.find("form", id="formBuscaInternaMultiCampo") is None and (
            msgs := mensagens_pagina(soup)
        ):
            return {
                "termo": termo,
                "campo": campo,
                "titulos": [],
                "total_encontrado": 0,
                "mostrando": 0,
                "mensagens": msgs,
            }
        resp = await nav.enviar(montar_busca_acervo(pagina, termo, campo, por_pagina))
        res = parse_resultados_acervo(resp.text)
        titulos: list[TituloAcervo] = res["titulos"][:limite]
        if exemplares and titulos:
            soup = soup_of(resp.text)
            for t in titulos[:MAX_DETALHES_EXEMPLARES]:
                if not t.id_titulo:
                    continue
                link = soup.find(
                    "a", onclick=re.compile(rf"'idTitulo'\s*:\s*'{re.escape(t.id_titulo)}'")
                )
                if link is not None:
                    t.exemplares = parse_exemplares((await nav.clicar_link(resp, link)).text)
    out: dict[str, Any] = {
        "termo": termo,
        "campo": campo,
        "titulos": to_dict(titulos),
        "total_encontrado": res["total"],
        "mostrando": len(titulos),
        "mensagens": res["mensagens"],
    }
    if exemplares and len(titulos) > MAX_DETALHES_EXEMPLARES:
        out["aviso"] = (
            f"Exemplares detalhados só para os {MAX_DETALHES_EXEMPLARES} primeiros títulos; "
            "refine a busca para ver a disponibilidade de outros."
        )
    return out


def _erro_http(e: httpx.HTTPError) -> dict[str, str]:
    """Falha de rede/HTTP vira erro legível (sem stack trace)."""
    if isinstance(e, httpx.HTTPStatusError):
        return {"erro": f"O SIGAA respondeu com erro HTTP {e.response.status_code}."}
    return {"erro": f"Falha de comunicação com o SIGAA ({type(e).__name__})."}


# --------------------------------------------------------------------------- ferramentas MCP


@mcp.tool(annotations=SOMENTE_LEITURA)
async def emprestimos_ativos(atualizar: bool = False) -> Any:
    """Empréstimos em aberto na biblioteca (Biblioteca > Empréstimos > Visualizar Empréstimos
    Ativos do SIGAA).

    Para cada empréstimo: material (autor e título), código do exemplar, biblioteca, data do
    empréstimo e prazo de devolução (ISO, horário de Rondônia), renovações feitas/permitidas
    (quando o SIGAA mostra) e se está atrasado. Sem empréstimos (ou sem cadastro na
    biblioteca) devolve lista vazia e a mensagem do SIGAA em "mensagens".

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:
        return await cached("biblioteca:ativos", lambda: dados_ativos(get_client()), atualizar)
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def historico_emprestimos(limite: int = 50, atualizar: bool = False) -> Any:
    """Histórico de empréstimos da biblioteca (Biblioteca > Empréstimos > Meu Histórico de
    Empréstimos), do mais recente para o mais antigo, de todo o período.

    Para cada empréstimo: material (autor e título), código, biblioteca, localização, tipo,
    datas de empréstimo/renovação/devolução e prazo (ISO), se está em aberto, se está
    atrasado e se foi devolvido com atraso. "total" é o total de empréstimos do relatório.

    Args:
        limite: máximo de empréstimos devolvidos (padrão 50).
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:
        dados = await cached(
            "biblioteca:historico", lambda: dados_historico(get_client(), 10_000), atualizar
        )
        itens = dados["emprestimos"][: max(limite, 0)]
        return {**dados, "emprestimos": itens, "mostrando": len(itens)}
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)


@mcp.tool(annotations=SOMENTE_LEITURA)
async def pesquisar_acervo(
    termo: str, campo: str = "titulo", limite: int = 20, exemplares: bool = False
) -> Any:
    """Pesquisa no acervo das bibliotecas da UNIR (Biblioteca > Pesquisar Material no Acervo).

    Para cada título: título, autor, edição, editora, ano e quantidade de materiais ativos.
    Com exemplares=true também abre a ficha dos primeiros títulos (até 5) e devolve, por
    biblioteca, o total de exemplares, quantos estão disponíveis e a contagem por situação
    (Disponível, Emprestado...). Só consulta: não faz reservas.

    Args:
        termo: texto a buscar (ex.: "algoritmos", "Cormen").
        campo: onde buscar: "titulo" (padrão), "autor", "assunto", "editora" ou "local".
        limite: máximo de títulos devolvidos (1 a 100; padrão 20).
        exemplares: true para incluir a disponibilidade por biblioteca (mais lento).
    """
    campo = _norm(campo).replace("í", "i")
    if campo not in CAMPOS_BUSCA:
        return {"erro": f"Campo inválido: use um de {', '.join(CAMPOS_BUSCA)}."}
    termo = clean(termo)
    if len(termo) < 2:
        return {"erro": "Informe um termo de busca com pelo menos 2 caracteres."}
    limite = min(max(limite, 1), 100)
    try:
        chave = f"biblioteca:acervo:{campo}:{termo.casefold()}:{limite}:{exemplares}"
        return await cached(
            chave, lambda: dados_acervo(get_client(), termo, campo, limite, exemplares)
        )
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        return _erro_http(e)


def _resumo(item: ItemRenovacao) -> dict[str, Any]:
    e = item.emprestimo
    novo = None
    for rot, val in (e.outros or {}).items():
        if re.search(r"nov[oa]", rot, re.IGNORECASE):
            novo = data_iso(val) or val
    return {
        "codigo": e.codigo,
        "material": e.material,
        "biblioteca": e.biblioteca,
        "prazo_atual": e.prazo_devolucao,
        "nova_data": novo,
        "renovacoes": e.renovacoes,
        "renovacoes_permitidas": e.renovacoes_permitidas,
        "renovavel": e.renovavel,
        "atrasado": e.atrasado,
    }


@mcp.tool(annotations=ESCRITA)
async def renovar_emprestimos(itens: list[str], confirmar: bool = False) -> Any:
    """Renova empréstimos da biblioteca (Biblioteca > Empréstimos > Renovar Meus Empréstimos).
    AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é renovado: devolve uma prévia com os itens selecionados (prazo
    atual, nova data se o SIGAA mostrar, se é renovável) e os problemas encontrados. Mostre a
    prévia ao usuário e só chame de novo com confirmar=true depois que ele confirmar
    explicitamente. Nunca confirme por conta própria. Com confirmar=true, marca os itens,
    clica em "Renovar Empréstimos Selecionados" e devolve a mensagem do SIGAA.

    Args:
        itens: códigos dos exemplares (veja emprestimos_ativos) ou trechos únicos do título;
            ["todos"] seleciona todos os renováveis.
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        if not itens or not any(clean(i) for i in itens):
            return {"erro": "Informe os itens a renovar (código do exemplar ou trecho do título)."}
        async with get_client().navegar() as nav:
            pagina = await _abrir(nav, MENU_RENOVAR)
            res = parse_renovaveis(pagina.text)
            todos: list[ItemRenovacao] = res["itens"]
            if not todos:
                return {
                    "renovado": False,
                    "itens": [],
                    "mensagens": res["mensagens"],
                    "aviso": "Não há empréstimos renováveis no SIGAA; nada foi feito.",
                }
            selecionados, problemas = escolher_itens(todos, itens)
            for s in selecionados:
                if not s.emprestimo.renovavel:
                    problemas.append(
                        f"O item {s.emprestimo.codigo or s.emprestimo.material} não pode ser "
                        "renovado agora (sem opção de seleção no SIGAA)."
                    )
            if not selecionados and not problemas:
                problemas.append("Nenhum item selecionado.")
            previa = {
                "selecionados": [_resumo(s) for s in selecionados],
                "disponiveis": [_resumo(i) for i in todos],
                "mensagens_sigaa": res["mensagens"],
            }
            if not confirmar:
                return {
                    "renovado": False,
                    "previa": previa,
                    "problemas": problemas,
                    "aviso": (
                        "NADA foi renovado. Mostre esta prévia ao usuário e peça confirmação "
                        "explícita; só então chame renovar_emprestimos de novo com "
                        "confirmar=true."
                    ),
                }
            if problemas:
                return {"erro": " ".join(problemas), "renovado": False, "previa": previa}
            sub = montar_renovacao(res["form"], selecionados, str(pagina.url))
            resp = await nav.enviar(sub)
        invalidar_cache("biblioteca:")
        if soup_of(resp.text).find("input", attrs={"type": "password"}):
            return {
                "erro": "O SIGAA pediu confirmação de senha para renovar; esta etapa não é "
                "suportada. Confira em emprestimos_ativos(atualizar=true) se algo mudou.",
                "renovado": False,
                "previa": previa,
            }
        r = interpretar_resultado_renovacao(resp.text)
        if r["confirmado"] is False:
            return {
                "erro": "O SIGAA recusou a renovação: " + "; ".join(r["mensagens"]),
                "renovado": False,
                "previa": previa,
            }
        out: dict[str, Any] = {
            "renovado": True,
            "confirmado_pelo_sigaa": r["confirmado"],
            "mensagens": r["mensagens"],
            "previa": previa,
        }
        if (tabela := _tabela_emprestimos(soup_of(resp.text))) is not None:
            out["emprestimos"] = to_dict([e for e, _ in _iter_emprestimos(tabela)])
        if not r["confirmado"]:
            out["aviso"] = (
                "O SIGAA não exibiu mensagem de sucesso; confira os prazos com "
                "emprestimos_ativos(atualizar=true)."
            )
        return out
    except SigaaError as e:
        return erro(e)
    except httpx.HTTPError as e:
        out = _erro_http(e)
        if confirmar:
            out["aviso"] = (
                "Não foi possível confirmar se a renovação ocorreu; confira com "
                "emprestimos_ativos(atualizar=true) antes de tentar de novo."
            )
        return out
