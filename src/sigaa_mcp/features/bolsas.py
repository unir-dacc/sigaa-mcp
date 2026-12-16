"""Bolsas e assistência estudantil do discente (somente consulta).

Origem: menu *Bolsas* do portal do discente (mapeamento em ``docs/features/bolsas.md``):

* Cadastro Único > "Consultar Adesões" (``table.listagem`` "Minhas Adesões (n)") e
  "Declaração de Discente Prioritário" (PDF direto);
* Declaração de Bolsista > "Visualizar Assinaturas";
* "Oportunidades de Bolsa" (formulário de busca ``form#busca`` por tipo de bolsa);
* "Acompanhar Meus Registros de Interesse";
* "Minhas Bolsas na Instituição";
* Solicitação de Bolsas > "Acompanhar Solicitação de Bolsa Auxílio" e "Acompanhar
  Solicitação de Desbloqueio do RU".

Somente leitura: "Aderir", "Assinar Declaração", "Solicitação de Bolsa Auxílio",
"Solicitar Desbloqueio...", "Renovar Bolsa Auxílio", "Cadastrar Interesse" e "Enviar
Mensagem" nunca são clicados (``_ACOES`` recusa esses textos). Sem dados, várias dessas
consultas voltam ao portal com o aviso no ``#painel-mensagens`` (lista sem classe, que o
``extract_messages`` do núcleo não lê: veja ``mensagens``). Nome e matrícula do estudante e o
questionário socioeconômico do Cadastro Único não são devolvidos.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import DOWNLOAD_LOCAL, SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.downloads import eh_pdf, mime_de, pasta_destino, salvar_sem_sobrescrever
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of

# --------------------------------------------------------------------------- menu

CONSULTAR_ADESOES = "Consultar Adesões"
DECLARACAO_PRIORITARIO = "Declaração de Discente Prioritário"
VISUALIZAR_ASSINATURAS = "Visualizar Assinaturas"
OPORTUNIDADES = "Oportunidades de Bolsa"
REGISTROS_INTERESSE = "Acompanhar Meus Registros de Interesse"
MINHAS_BOLSAS = "Minhas Bolsas na Instituição"
BOLSA_AUXILIO = "Acompanhar Solicitação de Bolsa Auxílio"
DESBLOQUEIO_RU = "Acompanhar Solicitação de Desbloqueio do RU"

#: Itens de menu/links que alteram algo no SIGAA: nunca clicados por este módulo.
_ACOES = re.compile(
    r"^\s*(aderir|assinar|solicita[çcr]|renovar|cadastrar|enviar|participar)", re.IGNORECASE
)
#: Avisos do sistema que aparecem em toda página.
_GLOBAL_RE = re.compile(r"ser[áa] reiniciado|manuten[çc][ãa]o programada", re.IGNORECASE)
#: Colunas com dados pessoais do próprio estudante (não devolvidas).
_COLUNAS_PESSOAIS = re.compile(r"^(nome do discente|discente|aluno|matricula|cpf|e-?mail)\b")

#: Tipos de bolsa do formulário "Oportunidades de Bolsa" (chave -> texto da opção).
TIPOS_OPORTUNIDADE: dict[str, str] = {
    "monitoria": "MONITORIA",
    "extensao": "EXTENSÃO",
    "pesquisa": "PESQUISA",
    "apoio_tecnico": "APOIO TÉCNICO",
    "acoes_integradas": "AÇÕES INTEGRADAS",
    "tutoria": "TUTORIA",
}

# --------------------------------------------------------------------------- modelos


@dataclass
class Adesao:
    """Uma adesão ao Cadastro Único (Consultar Adesões)."""

    ano_periodo: str | None = None
    data_adesao: str | None = None
    situacao: str | None = None
    parecer: str | None = None
    #: data de validade citada no parecer ("este parecer é válido até: dd/mm/aaaa").
    valido_ate: str | None = None
    #: valores de colunas que o SIGAA exibe sem título (ex.: "SIM").
    outros: list[str] = field(default_factory=list)


@dataclass
class Oportunidade:
    tipo: str
    titulo: str
    responsavel: str | None = None
    vagas_remuneradas: int | None = None
    unidade: str | None = None  # sigla exibida
    unidade_nome: str | None = None  # nome completo (dica do SIGAA)
    #: o SIGAA não mostra o período na lista (só em "Detalhes do projeto").
    periodo: str | None = None


@dataclass
class ResultadoOportunidades:
    tipo: str
    total_encontrado: int = 0
    oportunidades: list[Oportunidade] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class RegistroInteresse:
    descricao: str
    tipo_bolsa: str | None = None
    status: str | None = None


@dataclass
class Tabela:
    """Tabela de listagem lida pelo cabeçalho (rótulo do SIGAA -> texto)."""

    titulo: str | None
    linhas: list[dict[str, str]] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class DocumentoBaixado:
    documento: str
    caminho: str
    tamanho: int
    mime: str


# --------------------------------------------------------------------------- parsers


def _norm(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", clean(texto))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


def _soup(html: str | BeautifulSoup) -> BeautifulSoup:
    return soup_of(html) if isinstance(html, str) else html


def mensagens(html: str | BeautifulSoup) -> list[str]:
    """Mensagens do SIGAA, inclusive a lista sem classe dos alertas do portal beta
    ("Não foram encontradas bolsas remuneradas...", "Ops! ..."), sem avisos globais."""
    soup = _soup(html)
    out = list(extract_messages(soup))
    for li in soup.select("#painel-mensagens li"):
        t = clean(li.get_text(" "))
        if t and t not in out and not _GLOBAL_RE.search(t):
            out.append(t)
    return out


def eh_portal(html: str | BeautifulSoup) -> bool:
    """A resposta é o próprio portal (o SIGAA volta para ele quando não há dados)?"""
    return jsf.find_link(_soup(html), CONSULTAR_ADESOES) is not None


def _cabecalho(tabela: Tag) -> list[str]:
    tr = tabela.select_one("thead tr")
    if tr is None:
        tr = next((t for t in tabela.find_all("tr") if t.find("th", recursive=False)), None)
    cab: list[str] = []
    for c in tr.find_all(["th", "td"], recursive=False) if tr is not None else []:
        rotulo = clean(c.get_text(" ")).rstrip("*").strip()
        cab += [rotulo] * int(c.get("colspan") or 1)
    return cab


def _linhas_dados(tabela: Tag) -> list[Tag]:
    """``tr`` da própria tabela (sem as de tabelas aninhadas) fora do cabeçalho."""
    out = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("table") is not tabela or tr.find_parent("thead") is not None:
            continue
        if tr.find("th", recursive=False) is not None and not tr.find("td", recursive=False):
            continue
        out.append(tr)
    return out


def _titulo(tabela: Tag) -> str | None:
    cap = tabela.find("caption")
    return (clean(cap.get_text(" ")) or None) if cap is not None else None


def parse_tabela(tabela: Tag) -> Tabela:
    """Linhas pelo cabeçalho (colunas sem rótulo, vazias e pessoais ficam de fora); linha
    única com ``colspan`` ("Não foi encontrada nenhuma...") vira mensagem."""
    cab = _cabecalho(tabela)
    res = Tabela(titulo=_titulo(tabela))
    for tr in _linhas_dados(tabela):
        tds = tr.find_all("td", recursive=False)
        if len(tds) == 1 and int(tds[0].get("colspan") or 1) > 1:
            if (t := clean(tds[0].get_text(" "))) and t not in res.mensagens:
                res.mensagens.append(t)
            continue
        linha: dict[str, str] = {}
        for rotulo, td in zip(cab, tds, strict=False):
            valor = clean(td.get_text(" "))
            if rotulo and valor and not _COLUNAS_PESSOAIS.match(_norm(rotulo)):
                linha.setdefault(rotulo, valor)
        if linha:
            res.linhas.append(linha)
    return res


def parse_tabelas(html: str | BeautifulSoup) -> list[Tabela]:
    """Todas as ``table.listagem`` e as ``table.formulario`` com cabeçalho da página."""
    soup = _soup(html)
    out = []
    for tabela in soup.select("table.listagem, table.formulario"):
        if "formulario" in (tabela.get("class") or []) and tabela.find("thead") is None:
            continue  # formulário de busca/edição, não lista
        out.append(parse_tabela(tabela))
    return out


@dataclass
class Consulta:
    """Resultado genérico de uma consulta do menu Bolsas."""

    tabelas: list[Tabela] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)
    voltou_ao_portal: bool = False


def parse_consulta(html: str, rotulo: str) -> Consulta:
    """Página interna (tabelas + mensagens) ou volta ao portal (só mensagens).

    Página interna sem tabela nem mensagem = layout desconhecido (``SigaaError``).
    """
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return Consulta(mensagens=msgs, voltou_ao_portal=True)
    tabelas = parse_tabelas(soup)
    for t in tabelas:
        msgs += [m for m in t.mensagens if m not in msgs]
    if not tabelas and not msgs:
        raise SigaaError(
            f"Página '{rotulo}' sem lista nem mensagem reconhecível (o layout do SIGAA mudou?)."
        )
    return Consulta(tabelas=tabelas, mensagens=msgs)


def _tabela(consulta: Consulta, padrao: str) -> Tabela | None:
    rx = re.compile(padrao, re.IGNORECASE)
    return next((t for t in consulta.tabelas if rx.search(_norm(t.titulo))), None)


_PERIODO_RE = re.compile(r"^\d{4}\s*[.\-/]\s*\d$")
_DATA_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_VALIDO_RE = re.compile(r"v[áa]lido at[ée]\s*:?\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)


def parse_adesoes(html: str) -> tuple[list[Adesao], list[str]]:
    """'Cadastro Único > Consultar Adesões': ``table.listagem`` "Minhas Adesões (n)".

    O cabeçalho real não corresponde às células (há uma coluna sem título entre
    Ano-Período e Data), então cada linha é lida pelo conteúdo: período, data, situação
    (célula após a data) e parecer (texto seguinte). O link "Detalhes" (questionário
    socioeconômico) não é seguido.
    """
    soup = soup_of(html)
    msgs = mensagens(soup)
    if eh_portal(soup):
        return [], msgs
    tabela = next(
        (t for t in soup.select("table.listagem") if "ades" in _norm(_titulo(t))),
        soup.select_one("table.listagem"),
    )
    if tabela is None:
        if msgs:
            return [], msgs
        raise SigaaError("Lista de adesões ao Cadastro Único não encontrada (layout mudou?).")
    out: list[Adesao] = []
    for tr in _linhas_dados(tabela):
        tds = tr.find_all("td", recursive=False)
        textos = [t for td in tds if (t := clean(td.get_text(" ")))]
        if len(tds) == 1 or not textos:
            if textos and textos[0] not in msgs:
                msgs.append(textos[0])
            continue
        a = Adesao()
        i_data = next((i for i, t in enumerate(textos) if _DATA_RE.match(t)), None)
        i_per = next((i for i, t in enumerate(textos) if _PERIODO_RE.match(t)), None)
        if i_per is not None:
            a.ano_periodo = textos[i_per]
        if i_data is not None:
            a.data_adesao = textos[i_data]
            resto = textos[i_data + 1 :]
            a.situacao = resto[0] if resto else None
            a.parecer = " ".join(resto[1:]) or None
            inicio = (i_per + 1) if i_per is not None else 0
            a.outros = textos[inicio:i_data]
        else:
            a.outros = [t for i, t in enumerate(textos) if i != i_per]
        if a.parecer and (m := _VALIDO_RE.search(a.parecer)):
            a.valido_ate = m.group(1)
        out.append(a)
    if not out and not msgs:
        raise SigaaError("Lista de adesões ao Cadastro Único em formato desconhecido.")
    return out, msgs


_CAPTION_TOTAL_RE = re.compile(r"\((\d+)\)")
_RESPONSAVEL_RE = re.compile(r"^(?P<nome>.+?)\s*:\s*(?:(?P<vagas>\d+)\s*vaga)?", re.IGNORECASE)


def _inteiro(texto: str | None) -> int | None:
    m = re.search(r"\d+", texto or "")
    return int(m.group(0)) if m else None


def parse_oportunidades(html: str, tipo: str) -> ResultadoOportunidades:
    """Resultado da busca de "Oportunidades de Bolsa" (``table.listagem`` "Oportunidades
    encontradas(n)").

    Duas formas reais: Pesquisa agrupa por responsável numa linha ``td.responsavelBolsa``
    ("NOME: N vaga(s) remunerada(s)") seguida das bolsas (Descrição, Unidade); Extensão traz
    as colunas Descrição, Vagas Remuneradas, Responsável e Unidade. Sem resultado: "Nenhum
    registro localizado." no ``#painel-mensagens`` ou só o formulário de novo.
    """
    soup = soup_of(html)
    res = ResultadoOportunidades(tipo=tipo, mensagens=mensagens(soup))
    tabela = next(
        (t for t in soup.select("table.listagem") if "oportunidade" in _norm(_titulo(t))),
        None,
    )
    if tabela is None:
        if soup.find("form", id="busca") is None and not res.mensagens:
            raise SigaaError("Resultado da busca de oportunidades em formato desconhecido.")
        return res
    if m := _CAPTION_TOTAL_RE.search(_titulo(tabela) or ""):
        res.total_encontrado = int(m.group(1))
    cab = [_norm(c) for c in _cabecalho(tabela)]
    responsavel: str | None = None
    vagas: int | None = None
    for tr in _linhas_dados(tabela):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        if len(tds) == 1 or "responsavelBolsa" in (tds[0].get("class") or []):
            texto = clean(tds[0].get_text(" "))
            if mr := _RESPONSAVEL_RE.match(texto):
                responsavel = clean(mr.group("nome"))
                vagas = int(mr.group("vagas")) if mr.group("vagas") else None
            continue
        op = Oportunidade(tipo=tipo, titulo="", responsavel=responsavel, vagas_remuneradas=vagas)
        for rotulo, td in zip(cab, tds, strict=False):
            valor = clean(td.get_text(" "))
            if rotulo.startswith("descri"):
                op.titulo = valor
            elif rotulo.startswith("vaga"):
                op.vagas_remuneradas = _inteiro(valor)
            elif rotulo.startswith(("responsavel", "orientador")):
                op.responsavel = valor or op.responsavel
            elif rotulo.startswith("unidade"):
                op.unidade = valor or None
                span = td.find(attrs={"title": True})
                op.unidade_nome = clean(span["title"]) if span is not None else None
            elif rotulo.startswith(("periodo", "vigencia")):
                op.periodo = valor or None
        if op.titulo:
            res.oportunidades.append(op)
    if not res.total_encontrado:
        res.total_encontrado = len(res.oportunidades)
    return res


def parse_registros_interesse(html: str) -> tuple[list[RegistroInteresse], list[str]]:
    """'Acompanhar Meus Registros de Interesse': ``table.listagem`` "Lista de Inscrições"
    (Descrição, Tipo da Bolsa, Status)."""
    consulta = parse_consulta(html, REGISTROS_INTERESSE)
    out = []
    for t in consulta.tabelas:
        for linha in t.linhas:
            campos = {_norm(k): v for k, v in linha.items()}
            descricao = next((v for k, v in campos.items() if k.startswith("descri")), None)
            if not descricao:
                continue
            status = next((v for k, v in campos.items() if k.startswith("status")), None)
            out.append(
                RegistroInteresse(
                    descricao=descricao,
                    tipo_bolsa=next((v for k, v in campos.items() if k.startswith("tipo")), None),
                    # "FINALIZADO (<font>VOCÊ FOI SELECIONADO)</font>" -> sem espaço após "("
                    status=re.sub(r"\(\s+", "(", status) if status else None,
                )
            )
    return out, consulta.mensagens


# --------------------------------------------------------------------------- navegação


async def _clicar_menu(nav: Navegador, portal: httpx.Response, texto: str) -> httpx.Response:
    if _ACOES.search(texto):  # defesa extra: este módulo só consulta
        raise SigaaError(f"Link de ação recusado: {texto}")
    link = jsf.find_link(soup_of(portal.text), texto)
    if link is None:
        raise SigaaError(f"Link '{texto}' não encontrado no menu Bolsas do portal.")
    return await nav.clicar_link(portal, link)


async def html_item(client: SigaaClient, texto: str) -> str:
    """Portal -> item do menu Bolsas (um GET e um POST JSF)."""
    async with client.navegar() as nav:
        portal = await nav.portal()
        return (await _clicar_menu(nav, portal, texto)).text


def _valor_opcao(form: Tag, campo: str, texto: str) -> str:
    sel = form.find("select", attrs={"name": campo})
    if sel is None:
        raise SigaaError("Campo 'Tipo de bolsa' não encontrado (o layout do SIGAA mudou?).")
    for opt in sel.find_all("option"):
        if _norm(opt.get_text(" ")) == _norm(texto):
            return opt.get("value", "")
    raise SigaaError(f"Tipo de bolsa '{texto}' não está entre as opções do SIGAA.")


def montar_busca(pagina: httpx.Response, tipo: str, ano: int | None, so_meu_curso: bool):
    """Submissão do ``form#busca`` (Buscar) para um tipo de bolsa: consulta, não altera nada."""
    soup = soup_of(pagina.text)
    form = soup.find("form", id="busca")
    if form is None:
        raise SigaaError("Formulário de busca de oportunidades não encontrado (layout mudou?).")
    data = jsf.form_fields(form)
    data["busca:tipo"] = _valor_opcao(form, "busca:tipo", TIPOS_OPORTUNIDADE[tipo])
    if ano is not None:
        data["busca:buscaAnoAtividade"] = str(ano)
    if so_meu_curso:
        data["busca:voltadaCursoCheck"] = "on"
    data["busca:btaoBuscar"] = "Buscar"
    url = urljoin(str(pagina.url), form.get("action") or str(pagina.url))
    return jsf.FormSubmission(url=url, data=data)


def _tipos_validos(tipo: str | None) -> list[str]:
    if tipo is None or not tipo.strip():
        return list(TIPOS_OPORTUNIDADE)
    chave = re.sub(r"[\s-]+", "_", _norm(tipo))
    por_texto = {_norm(v).replace(" ", "_"): k for k, v in TIPOS_OPORTUNIDADE.items()}
    chave = por_texto.get(chave, chave)
    if chave not in TIPOS_OPORTUNIDADE:
        raise SigaaError(
            f"Tipo de bolsa desconhecido: '{tipo}'. Use: {', '.join(TIPOS_OPORTUNIDADE)}."
        )
    return [chave]


async def buscar_oportunidades(
    client: SigaaClient,
    tipos: list[str],
    ano: int | None = None,
    so_meu_curso: bool = False,
) -> list[ResultadoOportunidades]:
    """Portal -> "Oportunidades de Bolsa" -> uma busca por tipo (a página de resultado
    traz o formulário de novo e serve para a busca seguinte)."""
    out = []
    async with client.navegar() as nav:
        portal = await nav.portal()
        pagina = await _clicar_menu(nav, portal, OPORTUNIDADES)
        for tipo in tipos:
            resp = await nav.enviar(montar_busca(pagina, tipo, ano, so_meu_curso))
            out.append(parse_oportunidades(resp.text, tipo))
            if soup_of(resp.text).find("form", id="busca") is not None:
                pagina = resp
    return out


def _filtrar(ops: list[Oportunidade], filtro: str | None, so_com_vagas: bool):
    alvo = _norm(filtro) if filtro else ""
    for op in ops:
        if so_com_vagas and not op.vagas_remuneradas:
            continue
        partes = [op.titulo, op.responsavel, op.unidade, op.unidade_nome]
        texto = _norm(" ".join(p for p in partes if p))
        if alvo and alvo not in texto:
            continue
        yield op


async def baixar_prioritario(client: SigaaClient, pasta: str | None = None) -> DocumentoBaixado:
    """Cadastro Único > "Declaração de Discente Prioritário": o POST devolve o PDF direto.
    Salva em ``pasta`` (ou ``DOWNLOAD_DIR/documentos``) sem sobrescrever."""
    async with client.navegar() as nav:
        portal = await nav.portal()
        r = await _clicar_menu(nav, portal, DECLARACAO_PRIORITARIO)
    if not eh_pdf(r.content):
        msgs = mensagens(r.text) if r.content.lstrip()[:1] == b"<" else []
        if msgs:
            raise SigaaError("O SIGAA não emitiu a declaração de prioritário: " + " | ".join(msgs))
        raise SigaaError(
            "O SIGAA não devolveu o PDF da declaração de discente prioritário "
            "(a declaração só é emitida para quem tem adesão validada ao Cadastro Único)."
        )
    nome = f"declaracao_prioritario_{date.today():%Y-%m-%d}.pdf"
    caminho = salvar_sem_sobrescrever(pasta_destino(pasta, "documentos"), nome, r.content)
    return DocumentoBaixado(
        documento="declaracao_prioritario",
        caminho=str(caminho),
        tamanho=len(r.content),
        mime=mime_de(r),
    )


# --------------------------------------------------------------------------- ferramentas


def _sem_dados(itens: list, msgs: list[str], vazio: str) -> dict[str, Any]:
    """``observacao`` explicando a lista vazia (as mensagens do SIGAA dizem o motivo)."""
    if itens:
        return {}
    return {"observacao": vazio + (" Veja 'mensagens' (texto do SIGAA)." if msgs else "")}


@ferramenta(SOMENTE_LEITURA)
async def cadastro_unico(atualizar: bool = False) -> Any:
    """Adesões do estudante ao Cadastro Único da assistência estudantil (Bolsas > Cadastro
    Único > Consultar Adesões).

    Retorna ``adesoes`` (``ano_periodo``, ``data_adesao``, ``situacao`` como VALIDADO ou
    INDEFERIDO, ``parecer`` do serviço social, ``valido_ate`` quando o parecer cita a
    validade e ``outros``: valores de colunas sem título no SIGAA) e ``mensagens``. Não
    abre o questionário socioeconômico nem adere a nada.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        adesoes, msgs = parse_adesoes(await html_item(get_client(), CONSULTAR_ADESOES))
        return {
            "adesoes": to_dict(adesoes),
            "mensagens": msgs,
            **_sem_dados(adesoes, msgs, "Nenhuma adesão ao Cadastro Único encontrada."),
        }

    return await cached("bolsas:cadastro_unico", f, atualizar)


def _resumo_consulta(consulta: Consulta, chave: str, vazio: str) -> dict[str, Any]:
    linhas = [linha for t in consulta.tabelas for linha in t.linhas]
    msgs = consulta.mensagens
    return {chave: linhas, "mensagens": msgs, **_sem_dados(linhas, msgs, vazio)}


@ferramenta(SOMENTE_LEITURA)
async def minhas_bolsas(atualizar: bool = False) -> Any:
    """Bolsas remuneradas pela instituição do vínculo atual (Bolsas > Minhas Bolsas na
    Instituição).

    Retorna ``bolsas`` (cada uma com as colunas exibidas pelo SIGAA) e ``mensagens``; sem
    bolsa, o SIGAA informa "Não foram encontradas bolsas remuneradas pela instituição para
    este vínculo." e a lista vem vazia.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await html_item(get_client(), MINHAS_BOLSAS)
        return _resumo_consulta(parse_consulta(html, MINHAS_BOLSAS), "bolsas", "Nenhuma bolsa.")

    return await cached("bolsas:minhas", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def oportunidades_bolsa(
    tipo: str | None = None,
    ano: int | None = None,
    filtro: str | None = None,
    so_com_vagas: bool = False,
    so_meu_curso: bool = False,
    limite: int = 30,
    atualizar: bool = False,
) -> Any:
    """Vagas de bolsa abertas na UNIR (Bolsas > Oportunidades de Bolsa), por tipo.

    Para cada tipo retorna ``total_encontrado`` e ``oportunidades`` (``titulo``,
    ``responsavel``, ``vagas_remuneradas``, ``unidade`` e ``unidade_nome``; o SIGAA não
    mostra o período na lista, então ``periodo`` costuma vir nulo) e ``mensagens`` (ex.:
    "Nenhum registro localizado."). Só consulta: não cadastra interesse nem envia
    mensagens. Sem ``tipo``, faz uma busca para cada um dos 6 tipos (8 requisições).

    Args:
        tipo: monitoria, extensao, pesquisa, apoio_tecnico, acoes_integradas ou tutoria.
            Padrão: todos.
        ano: ano das atividades (padrão do SIGAA: o ano atual).
        filtro: texto procurado no título, responsável ou unidade (sem diferenciar
            acentos/maiúsculas).
        so_com_vagas: só oportunidades com vagas remuneradas (> 0).
        so_meu_curso: só vagas correlatas ao perfil do curso do estudante (filtro do SIGAA).
        limite: máximo de oportunidades devolvidas por tipo (as listas passam de 300).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    tipos = _tipos_validos(tipo)
    limite = max(1, limite)

    async def f():
        return to_dict(await buscar_oportunidades(get_client(), tipos, ano, so_meu_curso))

    chave = f"bolsas:oportunidades:{','.join(tipos)}:{ano}:{so_meu_curso}"
    brutos = await cached(chave, f, atualizar)
    resultado = []
    for r in brutos:
        ops = [Oportunidade(**o) for o in r["oportunidades"]]
        filtradas = list(_filtrar(ops, filtro, so_com_vagas))
        resultado.append(
            {
                "tipo": r["tipo"],
                "total_encontrado": r["total_encontrado"],
                "total_filtrado": len(filtradas),
                "oportunidades": to_dict(filtradas[:limite]),
                "mensagens": r["mensagens"],
            }
        )
    out: dict[str, Any] = {"tipos": resultado}
    if any(r["total_filtrado"] > limite for r in resultado):
        out["observacao"] = (
            f"Listas cortadas em {limite} por tipo; use 'filtro', 'so_com_vagas' ou 'limite'."
        )
    return out


@ferramenta(SOMENTE_LEITURA)
async def registros_interesse(atualizar: bool = False) -> Any:
    """Bolsas em que o estudante registrou interesse e o andamento de cada uma (Bolsas >
    Acompanhar Meus Registros de Interesse).

    Retorna ``registros`` (``descricao`` do projeto, ``tipo_bolsa`` e ``status``, ex.:
    "FINALIZADO (VOCÊ FOI SELECIONADO)") e ``mensagens``.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await html_item(get_client(), REGISTROS_INTERESSE)
        regs, msgs = parse_registros_interesse(html)
        return {
            "registros": to_dict(regs),
            "mensagens": msgs,
            **_sem_dados(regs, msgs, "Nenhum registro de interesse."),
        }

    return await cached("bolsas:interesse", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def acompanhar_bolsa_auxilio(atualizar: bool = False) -> Any:
    """Solicitações de bolsa/auxílio da assistência estudantil e os períodos de divulgação
    dos resultados (Bolsas > Solicitação de Bolsas > Acompanhar Solicitação de Bolsa
    Auxílio).

    Retorna ``periodos_resultado`` (tipo da bolsa, data do resultado, município, discentes
    permitidos), ``solicitacoes`` (ano/período, tipo, data e situação, como exibidos pelo
    SIGAA) e ``mensagens`` (ex.: "Não foi encontrada nenhuma bolsa / solicitação."). Não
    solicita, não envia documentos nem pede recurso.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        consulta = parse_consulta(await html_item(get_client(), BOLSA_AUXILIO), BOLSA_AUXILIO)
        periodos = _tabela(consulta, r"periodos? de divulga|resultado")
        solic = _tabela(consulta, r"solicita")
        return {
            "periodos_resultado": periodos.linhas if periodos else [],
            "solicitacoes": solic.linhas if solic else [],
            "mensagens": consulta.mensagens,
        }

    return await cached("bolsas:auxilio", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def acompanhar_desbloqueio_ru(atualizar: bool = False) -> Any:
    """Solicitações de desbloqueio de acesso ao Restaurante Universitário no calendário
    atual (Bolsas > Solicitação de Bolsas > Acompanhar Solicitação de Desbloqueio do RU).

    Retorna ``solicitacoes`` (Ano-Período, data de cadastro, status e período de desbloqueio,
    como exibidos pelo SIGAA) e ``mensagens`` (ex.: "Não foi encontrado nenhuma solicitação
    para o calendário atual."). Não solicita desbloqueio.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await html_item(get_client(), DESBLOQUEIO_RU)
        consulta = parse_consulta(html, DESBLOQUEIO_RU)
        return _resumo_consulta(consulta, "solicitacoes", "Nenhuma solicitação.")

    return await cached("bolsas:desbloqueio_ru", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def declaracao_bolsista(atualizar: bool = False) -> Any:
    """Declarações de bolsista (não acúmulo de bolsas) já assinadas pelo estudante (Bolsas >
    Declaração de Bolsista > Visualizar Assinaturas).

    Retorna ``assinaturas`` (colunas exibidas pelo SIGAA) e ``mensagens`` (ex.: "Caro
    discente, você não preencheu nenhuma declaração de não acúmulo de bolsas ainda."). Só
    consulta: não assina declaração.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        html = await html_item(get_client(), VISUALIZAR_ASSINATURAS)
        consulta = parse_consulta(html, VISUALIZAR_ASSINATURAS)
        return _resumo_consulta(consulta, "assinaturas", "Nenhuma declaração assinada.")

    return await cached("bolsas:declaracao_bolsista", f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_declaracao_prioritario(pasta: str | None = None) -> Any:
    """Emite a Declaração de Discente Prioritário da assistência estudantil (Bolsas >
    Cadastro Único > Declaração de Discente Prioritário) e salva o PDF localmente.

    Emitir a declaração não gera solicitação no SIGAA. Retorna caminho, tamanho (bytes) e
    mime. O arquivo é salvo como ``declaracao_prioritario_AAAA-MM-DD.pdf`` sem sobrescrever
    outros (acrescenta (1), (2)...).

    Args:
        pasta: pasta de destino. Padrão: ``$SIGAA_DOWNLOAD_DIR/documentos``.
    """
    return to_dict(await baixar_prioritario(get_client(), pasta))
