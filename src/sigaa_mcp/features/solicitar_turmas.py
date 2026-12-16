"""Solicitações de turma: turma específica (ensino individual), turma de férias e matrícula em
turma de pós-graduação (AÇÕES DE ESCRITA), com a consulta do formulário e o cancelamento.

Origem: menu *Ensino* do portal do discente (mapeamento em
``docs/features/solicitar_turmas.md``):

* Solicitar Turmas Específicas > "Solicitar Turma Específica" e Solicitações de Turma de
  Férias > "Solicitar Turma de Férias" (``/sigaa/graduacao/solicitacao_ensino_individual/``):
  busca do componente por código/nome ("Buscar", só consulta) -> ícone "Selecionar Turma"
  (tela "confirme com calma os dados", só consulta) -> "Confirmar Solicitação" (grava);
  "Visualizar Solicitações Enviadas": ícone "Cancelar Solicitação" (grava direto);
* Solicitar Matrícula em Turma de Pós-graduação > "Solicitar Matrícula"
  (``/sigaa/graduacao/matricula/pos/``): programas com matrícula aberta -> turmas abertas
  (checkbox ``selecaoTurmas``) -> "Adicionar Turmas" -> "Confirmar seleção" -> "Confirme
  Seus Dados" (senha) + "Confirmar Solicitação" (grava).

Abrir as telas iniciais e escolher o programa só consultam (fontes públicas do SIGAA:
``iniciarEnsinoIndividualizado``, ``iniciarFerias``, ``iniciarSolicitacaoMatriculaPos`` e
``selecionarPrograma`` só validam e encaminham). Toda escrita passa por
``app.acao_escrita`` (prévia + token); os passos intermediários ficam dentro de
``executar`` e interrompem sem confirmar se o SIGAA mostrar algo diferente da prévia
(outro componente, turmas a mais, campo desconhecido). A senha da confirmação é a do login
(servidor) e nunca é exibida; nome/matrícula do estudante exibidos nas telas não são
devolvidos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf, parsers
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, acao_escrita, cached, ferramenta, get_client
from sigaa_mcp.app import invalidar_cache as _invalidar
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features import _formularios_ensino as fe
from sigaa_mcp.features import solicitacoes_academicas as sa
from sigaa_mcp.parsers import (
    cabecalho_tabela,
    clean,
    extract_messages,
    indice_coluna,
    linhas_proprias,
    normalizar,
    resultado_operacao,
    soup_of,
    valor_ou_none,
)


@dataclass(frozen=True)
class TipoSolicitacao:
    chave: str
    descricao: str
    secoes: tuple[str, ...]  # submenu do menu Ensino (variações de instalação)
    links: tuple[str, ...]  # item que abre a solicitação
    andamento: str | None  # chave em solicitacoes_academicas


TIPOS: dict[str, TipoSolicitacao] = {
    t.chave: t
    for t in (
        TipoSolicitacao(
            "especifica",
            "Turma específica (ensino individual)",
            ("Solicitar Turmas Específicas", "Solicitações de Ensino Individual"),
            ("Solicitar Turma Específica", "Solicitar Ensino Individual"),
            "turma_especifica",
        ),
        TipoSolicitacao(
            "ferias",
            "Turma de férias",
            ("Solicitações de Turma de Férias",),
            ("Solicitar Turma de Férias",),
            "turma_ferias",
        ),
        TipoSolicitacao(
            "pos_graduacao",
            "Matrícula em turma de pós-graduação",
            ("Solicitar Matrícula em Turma de Pós-graduação",),
            ("Solicitar Matrícula",),
            None,
        ),
    )
}
_SINONIMOS = {
    "especifica": "especifica",
    "turma especifica": "especifica",
    "turmas especificas": "especifica",
    "ensino individual": "especifica",
    "ferias": "ferias",
    "turma de ferias": "ferias",
    "pos": "pos_graduacao",
    "pos graduacao": "pos_graduacao",
    "turma de pos graduacao": "pos_graduacao",
}
CACHE = "solicitar_turmas:"

AVISO = (
    "É uma solicitação OFICIAL registrada no SIGAA e analisada pela chefia do departamento/"
    "coordenação (não garante a turma). Para turma específica, se a solicitação for aceita a "
    "matrícula na turma é feita automaticamente."
)
AVISO_POS = (
    "É uma solicitação OFICIAL de matrícula em turma de pós-graduação, sujeita à aprovação da "
    "coordenação do seu curso e da coordenação do programa; você só fica matriculado depois "
    "dessa análise."
)


def normalizar_tipo(tipo: str | None) -> str:
    t = normalizar(re.sub(r"[_-]", " ", tipo or ""))
    chave = _SINONIMOS.get(t)
    if chave is None:
        raise SigaaError(f"Tipo inválido: '{tipo}'. Use especifica, ferias ou pos_graduacao.")
    return chave


# --------------------------------------------------------------------------- modelos


@dataclass
class FormularioBusca:
    """Tela "Solicitação de Turma ..." (busca do componente) ou o portal com a mensagem."""

    aberto: bool
    titulo: str | None = None
    regras: list[str] = field(default_factory=list)
    campos: list[str] = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


@dataclass
class ComponenteEncontrado:
    codigo: str | None
    nome: str | None
    carga_horaria: str | None = None
    ativo: bool | None = None
    cumpre: str | None = None  # equivalência: "Cumpre COD - NOME"
    selecionavel: bool = False
    _botao: Tag | None = field(default=None, repr=False)

    def publico(self) -> dict[str, Any]:
        return {
            "codigo": self.codigo,
            "nome": self.nome,
            "carga_horaria": self.carga_horaria,
            "ativo": self.ativo,
            "cumpre": self.cumpre,
            "selecionavel": self.selecionavel,
        }


@dataclass
class TurmaPos:
    programa: str | None
    codigo: str | None  # do componente
    componente: str | None
    turma: str | None
    docentes: str | None = None
    tipo: str | None = None
    horario: str | None = None
    local: str | None = None
    capacidade: str | None = None
    selecionavel: bool = False
    ja_selecionada: bool = False
    id_turma: str | None = field(default=None, repr=False)

    def publico(self) -> dict[str, Any]:
        return {
            k: getattr(self, k)
            for k in (
                "programa",
                "codigo",
                "componente",
                "turma",
                "docentes",
                "tipo",
                "horario",
                "local",
                "capacidade",
                "selecionavel",
                "ja_selecionada",
            )
        }


# --------------------------------------------------------------------------- parsers


def _instrucoes(soup: BeautifulSoup) -> list[str]:
    out: list[str] = []
    for div in soup.select("#ajuda, div.descricaoOperacao"):
        for no in div.find_all(["p", "li"]) or [div]:
            t = clean(no.get_text(" "))
            if t and t not in out:
                out.append(t)
    return out


def _titulo(soup: BeautifulSoup) -> str | None:
    h2 = parsers.breadcrumb(soup)
    if h2 is None:
        return None
    return valor_ou_none(clean(h2.get_text(" ")).split(">")[-1])


def form_busca(soup: BeautifulSoup) -> Tag | None:
    inp = soup.find("input", attrs={"name": "paramBusca"})
    return inp.find_parent("form") if inp is not None else None


def parse_formulario_busca(html: str) -> FormularioBusca:
    """Tela de busca do componente (turma específica/férias). Portal = indisponível."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    form = form_busca(soup)
    if form is None:
        if parsers.eh_portal(soup) or msgs:
            return FormularioBusca(aberto=False, mensagens=msgs)
        raise SigaaError("Tela de solicitação de turma não reconhecida (o layout do SIGAA mudou?).")
    campos = []
    for r in form.find_all("input", attrs={"name": "paramBusca"}):
        rot = fe.rotulo_campo(soup, r).rstrip(":")
        campos.append(f"busca por {rot.lower()}" if rot else str(r.get("value")))
    return FormularioBusca(
        aberto=True, titulo=_titulo(soup), regras=_instrucoes(soup), campos=campos, mensagens=msgs
    )


def _tabela_por_legenda(soup: BeautifulSoup, *legendas: str) -> Tag | None:
    alvos = [normalizar(x) for x in legendas]
    for t in soup.select("table.listagem"):
        cap = t.find("caption")
        if cap is not None and any(a in normalizar(cap.get_text(" ")) for a in alvos):
            return t
    return None


def parse_componentes_encontrados(html: str) -> tuple[list[ComponenteEncontrado], list[str]]:
    """Resultado de "Buscar": "Componentes Curriculares Encontrados" (código, "NOME - 60h",
    Ativo e o ícone "Selecionar Turma"; linha "Cumpre ..." = equivalência da anterior)."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela_por_legenda(soup, "componentes curriculares encontrados")
    if tabela is None:
        return [], msgs
    cab = cabecalho_tabela(tabela)
    i_cod = indice_coluna(cab, "codigo", padrao=0)
    i_nome = indice_coluna(cab, "nome", padrao=1)
    i_ativo = indice_coluna(cab, "ativo")
    out: list[ComponenteEncontrado] = []
    for tr in linhas_proprias(tabela):
        cels = tr.find_all("td", recursive=False)
        if len(cels) == 1:
            t = clean(cels[0].get_text(" "))
            if out and t.lower().startswith("cumpre"):
                out[-1].cumpre = t
            continue
        if len(cels) <= max(i_cod, i_nome):
            continue
        nome_ch = clean(cels[i_nome].get_text(" "))
        m = re.match(r"^(.*?)\s*-\s*(\d+)\s*h\.?$", nome_ch)
        nome, ch = (m.group(1), f"{m.group(2)}h") if m else (nome_ch, None)
        ativo_txt = normalizar(cels[i_ativo].get_text(" ")) if i_ativo is not None else ""
        ativo = True if ativo_txt == "sim" else False if ativo_txt in {"nao", "não"} else None
        botao = fe.botao_submit(tr, r"selecionar")
        out.append(
            ComponenteEncontrado(
                codigo=valor_ou_none(cels[i_cod].get_text(" ")),
                nome=valor_ou_none(nome),
                carga_horaria=ch,
                ativo=ativo,
                selecionavel=botao is not None and not botao.has_attr("disabled"),
                _botao=botao,
            )
        )
    return out, msgs


@dataclass
class ConfirmaSolicitacao:
    codigo: str | None
    nome: str | None
    dados: dict[str, str]
    form: Tag
    botao: Tag


def parse_confirma_solicitacao(html: str) -> ConfirmaSolicitacao | None:
    """Tela "confirme com calma os dados" (Dados Gerais do Componente Curricular)."""
    soup = soup_of(html)
    botao = fe.botao_submit(soup, r"^confirmar solicita")
    if botao is None:
        return None
    form = fe.form_do_botao(soup, botao)
    if form is None:
        return None
    dados: dict[str, str] = {}
    for th in form.find_all("th"):
        td = th.find_next_sibling("td")
        rot = clean(th.get_text(" ")).rstrip(":").strip()
        if td is not None and rot and (v := valor_ou_none(td.get_text(" "))):
            dados.setdefault(rot, v)
    cod = next((v for k, v in dados.items() if normalizar(k) == "codigo"), None)
    nome = next((v for k, v in dados.items() if normalizar(k) == "nome"), None)
    return ConfirmaSolicitacao(codigo=cod, nome=nome, dados=dados, form=form, botao=botao)


def numero_solicitacao(html: str) -> str | None:
    """ "Nº Solicitação:" (turma específica/férias) ou "Solicitação de Matrícula N° 00012"."""
    texto = clean(soup_of(html).get_text(" "))
    m = re.search(r"N[º°o]\.?\s*(?:Solicita[çc][ãa]o\s*:?\s*)?(\d+)", texto, re.IGNORECASE)
    return m.group(1) if m else None


def parse_programas_pos(html: str) -> tuple[list[tuple[str, Tag]], list[str]]:
    """ "Lista de Programas com Matrículas Abertas": (nome, link) sem repetir o ícone."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = _tabela_por_legenda(soup, "programas com matriculas abertas")
    if tabela is None:
        if parsers.eh_portal(soup) or msgs:
            return [], msgs
        raise SigaaError("Lista de programas de pós-graduação não reconhecida (o SIGAA mudou?).")
    out: list[tuple[str, Tag]] = []
    for a in tabela.find_all("a", onclick=re.compile("jsfcljs")):
        nome = clean(a.get_text(" "))
        if nome and nome not in [n for n, _ in out]:
            out.append((nome, a))
    if not out:
        vazio = clean(tabela.get_text(" ").replace(clean(tabela.find("caption").get_text()), ""))
        if vazio and vazio not in msgs:
            msgs.append(vazio)
    return out, msgs


def parse_turmas_pos(html: str) -> tuple[list[TurmaPos], list[str]]:
    """ "Turmas Abertas Encontradas" de um programa (linhas de programa, componente e turma)."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = soup.find("table", id="lista-turmas-extra") or _tabela_por_legenda(
        soup, "turmas abertas"
    )
    if tabela is None:
        return [], msgs
    cab = cabecalho_tabela(tabela)
    idx = {
        k: indice_coluna(cab, *p)
        for k, p in {
            "turma": ("turma",),
            "docentes": ("docente",),
            "tipo": ("tipo",),
            "horario": ("horario",),
            "local": ("local",),
            "capacidade": ("capacidade",),
        }.items()
    }
    programa = codigo = componente = None
    out: list[TurmaPos] = []
    for tr in linhas_proprias(tabela):
        classes = tr.get("class") or []
        cels = tr.find_all("td", recursive=False)
        if "periodo" in classes:
            programa = valor_ou_none(tr.get_text(" "))
            continue
        if "disciplina" in classes:
            desc = clean(tr.get_text(" "))
            codigo = fe.codigo_componente(desc)
            componente = valor_ou_none(re.sub(rf"^\s*{re.escape(codigo or '')}\s*-\s*", "", desc))
            continue
        chk = tr.find("input", attrs={"type": "checkbox", "name": "selecaoTurmas"})
        if len(cels) < 4:
            continue

        def cel(k: str, cels: list[Tag] = cels) -> str | None:
            i = idx[k]
            return valor_ou_none(cels[i].get_text(" ")) if i is not None and i < len(cels) else None

        turma = cel("turma")
        out.append(
            TurmaPos(
                programa=programa,
                codigo=codigo,
                componente=componente,
                turma=re.sub(r"^turma\s+", "", turma or "", flags=re.IGNORECASE) or None,
                docentes=cel("docentes"),
                tipo=cel("tipo"),
                horario=cel("horario"),
                local=cel("local"),
                capacidade=cel("capacidade"),
                selecionavel=chk is not None and not chk.has_attr("disabled"),
                ja_selecionada=chk is not None and chk.has_attr("checked"),
                id_turma=chk.get("value") if chk is not None else None,
            )
        )
    return out, msgs


def turmas_listadas(html: str) -> list[tuple[str | None, str | None]]:
    """(código do componente, turma) das tabelas de turmas selecionadas/resumo."""
    soup = soup_of(html)
    out = []
    for tabela in soup.select("table.listagem"):
        cab = cabecalho_tabela(tabela)
        i_turma = indice_coluna(cab, "turma")
        i_comp = indice_coluna(cab, "comp")
        if i_turma is None or i_comp is None:
            continue
        for tr in linhas_proprias(tabela):
            cels = tr.find_all("td", recursive=False)
            if len(cels) <= max(i_turma, i_comp):
                continue
            cod = fe.codigo_componente(cels[i_comp].get_text(" "))
            if cod:
                out.append((cod, valor_ou_none(cels[i_turma].get_text(" "))))
    return out


# --------------------------------------------------------------------------- navegação


async def abrir_solicitacao(nav: Navegador, tipo: str) -> httpx.Response:
    """Portal -> item "Solicitar ..." do tipo (só abre a tela; o SIGAA confere o período)."""
    info = TIPOS[tipo]
    portal = await nav.portal()
    for secao in info.secoes:
        for texto in info.links:
            if (a := jsf.link_na_secao(portal.text, secao, texto, somente_jsf=True)) is not None:
                return await nav.clicar_link(portal, a)
    raise SigaaError(
        f"Item '{info.secoes[0]} > {info.links[0]}' não encontrado no menu Ensino (a opção não "
        "existe para este vínculo ou o SIGAA mudou)."
    )


def escolher_programa(
    programas: list[tuple[str, Tag]], texto: str
) -> tuple[tuple[str, Tag] | None, str | None]:
    alvo = normalizar(texto)
    nomes = "; ".join(n for n, _ in programas) or "nenhum"
    for criterio in (
        lambda n: normalizar(n) == alvo,
        lambda n: alvo in normalizar(n),
    ):
        achados = [p for p in programas if alvo and criterio(p[0])]
        if len(achados) == 1:
            return achados[0], None
        if len(achados) > 1:
            return None, f"Programa '{texto}' ambíguo; programas com matrícula aberta: {nomes}."
    return None, f"Programa '{texto}' sem matrícula aberta. Programas: {nomes}."


async def abrir_programa(
    nav: Navegador, programa: str
) -> tuple[httpx.Response | None, list[TurmaPos], list[str], str | None, list[str]]:
    """(página de turmas, turmas, mensagens, programa escolhido, problemas)."""
    pagina = await abrir_solicitacao(nav, "pos_graduacao")
    programas, msgs = parse_programas_pos(pagina.text)
    escolhido, prob = escolher_programa(programas, programa)
    if escolhido is None:
        return None, [], msgs, None, [prob or "Programa não encontrado."]
    turmas_pag = await nav.clicar_link(pagina, escolhido[1])
    turmas, msgs2 = parse_turmas_pos(turmas_pag.text)
    return turmas_pag, turmas, msgs2, escolhido[0], []


def filtrar_turmas_pos(turmas: list[TurmaPos], componente: str | None) -> list[TurmaPos]:
    if not componente:
        return turmas
    alvo = normalizar(componente)
    return [
        t
        for t in turmas
        if normalizar(t.codigo) == alvo or (alvo and alvo in normalizar(t.componente))
    ]


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def formulario_solicitacao_turma(
    tipo: str,
    componente: str | None = None,
    programa: str | None = None,
    atualizar: bool = False,
) -> Any:
    """Consulta o formulário de solicitação de turma do SIGAA (não solicita nada).

    tipo "especifica"/"ferias" (Ensino > Solicitar Turmas Específicas / Solicitações de
    Turma de Férias): disponivel (fora do período o SIGAA recusa e as mensagens explicam,
    ex.: "O período oficial para Solicitação de Ensino Individualizado é de ..."), regras
    exibidas, campos (busca por código ou nome) e, com componente, o resultado da busca do
    SIGAA (codigo, nome, carga_horaria, ativo, cumpre = equivalência, selecionavel). Turma
    específica: só componentes obrigatórios do currículo.

    tipo "pos_graduacao" (Ensino > Solicitar Matrícula em Turma de Pós-graduação): programas
    com matrícula aberta e, com programa, as turmas abertas (componente, turma, docentes,
    horário, local, capacidade, selecionavel), filtradas por componente.

    Args:
        tipo: "especifica", "ferias" ou "pos_graduacao".
        componente: código (ex.: DIN00059) ou parte do nome para buscar.
        programa: nome (ou trecho) do programa de pós-graduação (só pos_graduacao).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    chave = normalizar_tipo(tipo)

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            if chave == "pos_graduacao":
                return await _formulario_pos(nav, componente, programa)
            return await _formulario_busca(nav, chave, componente)

    ck = f"{CACHE}form:{chave}:{normalizar(componente)}:{normalizar(programa)}"
    return await cached(ck, f, atualizar)


async def _formulario_busca(nav: Navegador, tipo: str, componente: str | None) -> dict[str, Any]:
    pagina = await abrir_solicitacao(nav, tipo)
    form = parse_formulario_busca(pagina.text)
    out: dict[str, Any] = {
        "tipo": tipo,
        "descricao": TIPOS[tipo].descricao,
        "disponivel": form.aberto,
        "titulo": form.titulo,
        "regras": form.regras,
        "campos": form.campos,
        "campos_da_solicitacao": "componente (código); o SIGAA não pede justificativa nem "
        "horário nesta versão (se pedir, solicitar_turma recusa sem enviar)",
        "mensagens": form.mensagens,
    }
    if form.aberto and componente:
        encontrados, msgs, _ = await _buscar(nav, pagina, componente)
        out["componentes_encontrados"] = [c.publico() for c in encontrados]
        out["mensagens_busca"] = msgs
    return out


async def _buscar(
    nav: Navegador, pagina: httpx.Response, componente: str
) -> tuple[list[ComponenteEncontrado], list[str], httpx.Response]:
    """ "Buscar" (consulta: lista componentes; nada é gravado). Devolve também a página do
    resultado (os ícones "Selecionar Turma" são clicados a partir dela)."""
    soup = soup_of(pagina.text)
    form = form_busca(soup)
    botao = fe.botao_submit(form, r"^buscar$") if form is not None else None
    if form is None or botao is None:
        raise SigaaError("Formulário de busca de componente não encontrado (o SIGAA mudou?).")
    codigo = fe.parece_codigo(componente)
    campo = next(
        (
            i
            for i in form.find_all("input", attrs={"type": "text"})
            if (i.get("id") or i.get("name") or "").endswith("codigo" if codigo else "nome")
        ),
        None,
    )
    if campo is None:
        raise SigaaError("Campo de busca não encontrado no formulário (o SIGAA mudou?).")
    extra = {
        "paramBusca": "codigo" if codigo else "nome",
        campo["name"]: codigo or componente.upper(),
    }
    resp = await nav.enviar(fe.submissao_botao(soup, botao, str(pagina.url), extra, form=form))
    encontrados, msgs = parse_componentes_encontrados(resp.text)
    return encontrados, msgs, resp


async def _formulario_pos(
    nav: Navegador, componente: str | None, programa: str | None
) -> dict[str, Any]:
    pagina = await abrir_solicitacao(nav, "pos_graduacao")
    programas, msgs = parse_programas_pos(pagina.text)
    soup = soup_of(pagina.text)
    out: dict[str, Any] = {
        "tipo": "pos_graduacao",
        "descricao": TIPOS["pos_graduacao"].descricao,
        "disponivel": bool(programas),
        "regras": _instrucoes(soup),
        "programas": [n for n, _ in programas],
        "mensagens": msgs,
    }
    if programa and programas:
        escolhido, prob = escolher_programa(programas, programa)
        if escolhido is None:
            out["problema"] = prob
            return out
        r = await nav.clicar_link(pagina, escolhido[1])
        turmas, msgs2 = parse_turmas_pos(r.text)
        out["programa"] = escolhido[0]
        out["turmas"] = [t.publico() for t in filtrar_turmas_pos(turmas, componente)]
        out["mensagens_programa"] = msgs2
    return out


@ferramenta(ESCRITA)
async def solicitar_turma(
    tipo: str,
    componente: str,
    programa: str | None = None,
    turma: str | None = None,
    justificativa: str | None = None,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Solicita turma específica, turma de férias ou matrícula em turma de pós-graduação
    (AÇÃO DE ESCRITA, solicitação oficial analisada pela coordenação/departamento). Sem
    confirmar=true NADA é feito: devolve uma prévia e um token_confirmacao. Mostre a prévia
    ao usuário e só chame de novo com os MESMOS parâmetros, confirmar=true e o token após
    confirmação explícita. Se a resposta trouxer resultado_incerto, NÃO repita: confira com
    andamento_solicitacoes(atualizar=true) (específica/férias) ou
    comprovante_solicitacao_pos_graduacao(atualizar=true).

    Antes, consulte formulario_solicitacao_turma (período, regras, código do componente e,
    na pós, programas e turmas). Se o SIGAA mostrar outro componente, turmas a mais ou um
    campo desconhecido, nada é enviado.

    Args:
        tipo: "especifica", "ferias" ou "pos_graduacao".
        componente: CÓDIGO do componente (ex.: DIN00059); na pós, código ou nome.
        programa: programa de pós-graduação (obrigatório em pos_graduacao).
        turma: código da turma na pós (ex.: "01"), se o componente tiver mais de uma.
        justificativa: enviada só se o formulário do SIGAA tiver esse campo (a versão
            conhecida não tem; nesse caso a resposta traz justificativa_enviada=false).
        data_nascimento: dd/mm/aaaa, só se o SIGAA pedir na confirmação (pós; opcional).
        cpf: só se o SIGAA pedir na confirmação (pós; opcional).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    chave = normalizar_tipo(tipo)
    if chave == "pos_graduacao":
        return await _solicitar_pos(
            componente, programa, turma, data_nascimento, cpf, confirmar, token_confirmacao
        )
    return await _solicitar_individual(
        chave, componente, justificativa, confirmar, token_confirmacao
    )


async def _solicitar_individual(
    tipo: str,
    componente: str,
    justificativa: str | None,
    confirmar: bool,
    token: str | None,
) -> dict[str, Any]:
    info = TIPOS[tipo]
    codigo = fe.parece_codigo(componente)
    async with get_client().navegar() as nav:
        pagina = await abrir_solicitacao(nav, tipo)
        form = parse_formulario_busca(pagina.text)
        problemas: list[str] = []
        if not form.aberto:
            problemas.append(
                f"O SIGAA não abriu a solicitação de {info.descricao.lower()}: "
                + ("; ".join(form.mensagens) or "motivo não informado.")
            )
        if codigo is None:
            problemas.append(
                f"Informe o CÓDIGO do componente (ex.: DIN00059), não '{componente}'. Para achar o "
                f"código use formulario_solicitacao_turma(tipo='{tipo}', componente='...')."
            )
        previa = {
            "tipo": info.descricao,
            "componente": codigo or componente,
            "justificativa": justificativa,
            "observacao_justificativa": "enviada só se o formulário do SIGAA tiver esse campo"
            if justificativa
            else None,
            "regras_do_sigaa": form.regras,
            "mensagens_do_sigaa": form.mensagens,
            "como_sera_feito": "o servidor busca o código no SIGAA, seleciona o componente "
            "ATIVO com esse código exato e confere os dados antes de confirmar; outro "
            "componente/tela diferente = nada enviado.",
            "aviso": AVISO,
        }

        async def executar() -> dict[str, Any]:
            assert codigo is not None
            try:
                encontrados, msgs, res_pag = await _buscar(nav, pagina, codigo)
                alvo = next(
                    (c for c in encontrados if normalizar(c.codigo) == normalizar(codigo)), None
                )
                if alvo is None or not alvo.selecionavel or alvo._botao is None:
                    motivo = (
                        f"o componente {codigo} não está disponível para seleção (inativo?)"
                        if alvo
                        else f"a busca do SIGAA não encontrou o componente {codigo}"
                    )
                    return fe.nada_enviado(motivo + ".", msgs)
                soup = soup_of(res_pag.text)
                sel = await nav.enviar(fe.submissao_botao(soup, alvo._botao, str(res_pag.url)))
            except httpx.HTTPError as e:
                raise SigaaError(
                    "O SIGAA não respondeu ao preparar a solicitação; nada foi registrado."
                ) from e
            conf = parse_confirma_solicitacao(sel.text)
            if conf is None:
                msgs = extract_messages(sel.text)
                return fe.nada_enviado(
                    "o SIGAA não mostrou a confirmação da solicitação (outra tela, ex.: matrícula "
                    "extraordinária em turma específica já existente)"
                    + (f": {'; '.join(msgs)}" if msgs else "."),
                    msgs,
                )
            if normalizar(conf.codigo) != normalizar(codigo):
                return fe.nada_enviado(
                    f"o SIGAA mostrou o componente {conf.codigo}, diferente do pedido ({codigo})."
                )
            soup_c = soup_of(sel.text)
            extra: dict[str, Any] = {}
            enviada = False
            desconhecidos = []
            for c in fe.campos_visiveis(conf.form):
                rot = fe.rotulo_campo(soup_c, c)
                if re.search(r"justificativa|motivo", f"{c.get('name')} {rot}", re.IGNORECASE):
                    if justificativa:
                        extra[c["name"]] = justificativa
                        enviada = True
                else:
                    desconhecidos.append(rot)
            if desconhecidos:
                return fe.nada_enviado(
                    "a confirmação pede campos que o sigaa-mcp não conhece ("
                    + "; ".join(desconhecidos)
                    + "); faça esta solicitação diretamente no SIGAA."
                )
            sub = fe.submissao_botao(soup_c, conf.botao, str(sel.url), extra, form=conf.form)
            resp = await nav.enviar(sub)  # "Confirmar Solicitação": GRAVA
            _invalidar("solicitacoes:")
            _invalidar("comprovantes_solicitacoes:")
            res: dict[str, Any] = dict(resultado_operacao(resp.text))
            res["numero_solicitacao"] = numero_solicitacao(resp.text)
            res["componente_confirmado"] = {"codigo": conf.codigo, "nome": conf.nome}
            res["justificativa_enviada"] = enviada
            if res.get("confirmado") and info.andamento:
                res["conferencia"] = await fe.conferir_andamento(nav, info.andamento)
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token,
            parametros={
                "tipo": tipo,
                "componente": codigo or componente,
                "justificativa": justificativa,
            },
            executar=executar,
            aviso="NADA foi feito. " + AVISO + " Mostre esta prévia ao usuário e peça confirmação "
            "explícita; só então chame solicitar_turma de novo com confirmar=true.",
            consulta=f'andamento_solicitacoes(tipos=["{info.andamento}"], atualizar=true)',
            cache_prefixo=CACHE,
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação",
        )


def escolher_turma_pos(
    turmas: list[TurmaPos], componente: str, turma: str | None
) -> tuple[TurmaPos | None, str | None]:
    cands = filtrar_turmas_pos(turmas, componente)
    if turma:
        alvo = normalizar(re.sub(r"^turma\s+", "", turma, flags=re.IGNORECASE))
        cands = [t for t in cands if normalizar(t.turma) == alvo]
    lista = "; ".join(f"{t.codigo} {t.componente} turma {t.turma}" for t in turmas) or "nenhuma"
    if not cands:
        return None, f"Nenhuma turma aberta de '{componente}' no programa. Turmas: {lista}."
    if len(cands) > 1:
        return None, (
            "Mais de uma turma corresponde; informe 'turma' (e o código do componente). "
            + "; ".join(f"{t.codigo} turma {t.turma} ({t.horario})" for t in cands)
        )
    t = cands[0]
    if t.ja_selecionada:
        return None, f"A turma {t.codigo} {t.turma} já está na sua solicitação deste período."
    if not t.selecionavel:
        return None, (
            f"O SIGAA não permite selecionar {t.codigo} turma {t.turma} (já matriculado ou "
            "solicitação negada nesse componente/equivalente)."
        )
    return t, None


async def _solicitar_pos(
    componente: str,
    programa: str | None,
    turma: str | None,
    data_nascimento: str | None,
    cpf: str | None,
    confirmar: bool,
    token: str | None,
) -> dict[str, Any]:
    dados = fe.dados_confirmacao(data_nascimento, cpf)
    problemas = fe.problemas_dados(data_nascimento, cpf)
    if not programa:
        problemas.append(
            "Informe o programa de pós-graduação (veja formulario_solicitacao_turma("
            "tipo='pos_graduacao'))."
        )
    async with get_client().navegar() as nav:
        pagina = None
        turmas: list[TurmaPos] = []
        msgs: list[str] = []
        nome_programa = None
        if programa:
            pagina, turmas, msgs, nome_programa, probs = await abrir_programa(nav, programa)
            problemas += probs
        alvo = None
        if pagina is not None:
            alvo, prob = escolher_turma_pos(turmas, componente, turma)
            if prob:
                problemas.append(prob)
        ja = [t for t in turmas if t.ja_selecionada]
        previa = {
            "tipo": TIPOS["pos_graduacao"].descricao,
            "programa": nome_programa or programa,
            "turma": alvo.publico() if alvo else None,
            "turmas_ja_solicitadas_neste_programa": [t.publico() for t in ja],
            "mensagens_do_sigaa": msgs,
            "confirmacao": fe.nota_confirmacao(),
            "aviso": AVISO_POS,
        }
        esperado = {
            (normalizar(t.codigo), normalizar(t.turma)) for t in [*ja, *([alvo] if alvo else [])]
        }

        async def executar() -> dict[str, Any]:
            assert alvo is not None and pagina is not None
            soup = soup_of(pagina.text)
            link = soup.find("a", id=re.compile(r"botaoAd\w*Turmas$")) or jsf.find_link(
                soup, "Adicionar Turmas"
            )
            acao = jsf.parse_jsfcljs(link.get("onclick", "")) if link is not None else None
            if acao is None:
                return fe.nada_enviado("botão 'Adicionar Turmas' não encontrado.")
            sub = jsf.build_submission(soup, acao, str(pagina.url))
            sub.data["selecaoTurmas"] = [alvo.id_turma]
            try:
                selecionadas = await nav.enviar(sub)  # adiciona à seleção (não grava)
                listadas = {
                    (normalizar(c), normalizar(t)) for c, t in turmas_listadas(selecionadas.text)
                }
                if (normalizar(alvo.codigo), normalizar(alvo.turma)) not in listadas:
                    m = extract_messages(selecionadas.text)
                    return fe.nada_enviado(
                        "o SIGAA não adicionou a turma à seleção"
                        + (f": {'; '.join(m)}" if m else "."),
                        m,
                    )
                link2 = next(
                    (
                        a
                        for a in soup_of(selecionadas.text).find_all(
                            "a", onclick=re.compile("jsfcljs")
                        )
                        if "confirmar selecao" in normalizar(a.get_text(" "))
                    ),
                    None,
                )
                if link2 is None:
                    return fe.nada_enviado("opção 'Confirmar seleção' não encontrada.")
                resumo = await nav.clicar_link(selecionadas, link2)  # valida (não grava)
            except httpx.HTTPError as e:
                raise SigaaError(
                    "O SIGAA não respondeu ao preparar a solicitação; nada foi registrado."
                ) from e
            no_resumo = {(normalizar(c), normalizar(t)) for c, t in turmas_listadas(resumo.text)}
            if fe.botao_submit(soup_of(resumo.text), r"^confirmar solicita") is None:
                m = extract_messages(resumo.text)
                return fe.nada_enviado(
                    "o SIGAA não aceitou a seleção" + (f": {'; '.join(m)}" if m else "."), m
                )
            if no_resumo != esperado:
                return fe.nada_enviado(
                    "o resumo do SIGAA lista turmas diferentes da prévia; faça esta solicitação "
                    "diretamente no SIGAA."
                )
            soup_r = soup_of(resumo.text)
            botao = fe.botao_submit(soup_r, r"^confirmar solicita")
            form = fe.form_do_botao(soup_r, botao)
            conf = fe.confirmacao_do_form(form)
            outros = [fe.rotulo_campo(soup_r, c) for c in fe.campos_visiveis(form)]
            if outros:
                return fe.nada_enviado(
                    "a confirmação pede campos desconhecidos (" + "; ".join(outros) + ")."
                )
            valores, probs = fe.preencher_confirmacao(conf, dados, fe.senha_servidor(nav))
            if probs:
                return fe.nada_enviado(" ".join(probs))
            resp = await nav.enviar(
                fe.submissao_botao(soup_r, botao, str(resumo.url), valores, form=form)
            )
            _invalidar("comprovantes_solicitacoes:")
            res: dict[str, Any] = dict(resultado_operacao(resp.text))
            res["numero_solicitacao"] = numero_solicitacao(resp.text)
            if res.get("confirmado") is None and res["numero_solicitacao"]:
                res["confirmado"] = True
            return res

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token,
            parametros={
                "tipo": "pos_graduacao",
                "programa": nome_programa or programa,
                "turma": f"{alvo.id_turma}:{alvo.codigo}:{alvo.turma}" if alvo else componente,
                "ja": sorted(f"{t.codigo}:{t.turma}" for t in ja),
                **fe.parametros_confirmacao(data_nascimento, cpf),
            },
            executar=executar,
            aviso="NADA foi feito. " + AVISO_POS + " Mostre esta prévia ao usuário e peça "
            "confirmação explícita; só então chame solicitar_turma de novo com confirmar=true.",
            consulta="comprovante_solicitacao_pos_graduacao(atualizar=true)",
            cache_prefixo=CACHE,
            chave="solicitado",
            recusa="O SIGAA recusou a solicitação de matrícula",
        )


# --------------------------------------------------------------------------- cancelamento


@dataclass
class SolicitacaoEnviada:
    componente: str
    codigo: str | None
    data: str | None
    situacao: str | None
    cancelavel: bool
    _botao: Tag | None = field(default=None, repr=False)

    def publico(self) -> dict[str, Any]:
        return {
            "componente": self.componente,
            "codigo": self.codigo,
            "data": self.data,
            "situacao": self.situacao,
            "cancelavel": self.cancelavel,
        }


def parse_solicitacoes_enviadas(html: str) -> tuple[list[SolicitacaoEnviada], list[str]]:
    """ "Solicitações de Turma ... Realizadas" (Componente, Data, Situação, ícone Cancelar)."""
    soup = soup_of(html)
    msgs = sa.mensagens(soup)
    out: list[SolicitacaoEnviada] = []
    for tabela in soup.select("table.listagem"):
        cab = cabecalho_tabela(tabela)
        i_comp = indice_coluna(cab, "componente")
        if i_comp is None:
            continue
        i_data = indice_coluna(cab, "data")
        i_sit = indice_coluna(cab, "situa", "status")
        for tr in linhas_proprias(tabela):
            cels = tr.find_all("td", recursive=False)
            if len(cels) <= i_comp or len(cels) < 2:
                continue
            comp = clean(cels[i_comp].get_text(" "))
            botao = fe.botao_submit(tr, r"cancelar solicita")
            out.append(
                SolicitacaoEnviada(
                    componente=comp,
                    codigo=fe.codigo_componente(comp),
                    data=valor_ou_none(cels[i_data].get_text(" ")) if i_data is not None else None,
                    situacao=valor_ou_none(cels[i_sit].get_text(" "))
                    if i_sit is not None
                    else None,
                    cancelavel=botao is not None,
                    _botao=botao,
                )
            )
    return out, msgs


@ferramenta(ESCRITA)
async def cancelar_solicitacao_turma(
    tipo: str,
    componente: str,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Cancela uma solicitação PENDENTE de turma específica ou de férias (AÇÃO DE ESCRITA),
    pelo ícone "Cancelar Solicitação" de "Visualizar Solicitações Enviadas" (o SIGAA só
    oferece no período de solicitação). Sem confirmar=true NADA é feito: devolve uma prévia e
    um token_confirmacao. Mostre a prévia ao usuário e só chame de novo com os MESMOS
    parâmetros, confirmar=true e o token após confirmação explícita. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com andamento_solicitacoes(atualizar=true).
    Solicitações de matrícula em turma de pós-graduação não são canceladas por aqui.

    Args:
        tipo: "especifica" ou "ferias".
        componente: código (ex.: DIN00059) ou nome do componente da solicitação.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    chave = normalizar_tipo(tipo)
    if chave == "pos_graduacao":
        raise SigaaError(
            "O cancelamento de solicitação de matrícula em turma de pós-graduação não é feito "
            "pelo sigaa-mcp (no SIGAA ele exige remover a turma e reenviar a solicitação)."
        )
    info = TIPOS[chave]
    tipo_sa = sa.POR_CHAVE[info.andamento or ""]
    async with get_client().navegar() as nav:
        portal = await nav.portal()
        link = sa.link_na_secao(portal.text, tipo_sa.secao, tipo_sa.link)
        if link is None:
            raise SigaaError(f"Link '{tipo_sa.secao} > {tipo_sa.link}' não encontrado no portal.")
        pagina = await nav.clicar_link(portal, link)
        sols, msgs = parse_solicitacoes_enviadas(pagina.text)
        alvo_n = normalizar(componente)
        cands = [
            s
            for s in sols
            if normalizar(s.codigo) == alvo_n or (alvo_n and alvo_n in normalizar(s.componente))
        ]
        problemas: list[str] = []
        alvo = None
        lista = "; ".join(f"{s.componente} ({s.situacao})" for s in sols) or "nenhuma"
        canc = [s for s in cands if s.cancelavel]
        if len(canc) == 1:
            alvo = canc[0]
        elif not canc:
            problemas.append(
                f"Nenhuma solicitação cancelável de '{componente}'. Solicitações: {lista}."
                + (f" Mensagens do SIGAA: {'; '.join(msgs)}" if msgs else "")
            )
        else:
            problemas.append(f"'{componente}' corresponde a várias solicitações: {lista}.")
        previa = {
            "tipo": info.descricao,
            "solicitacao": alvo.publico() if alvo else None,
            "efeito": "A solicitação será CANCELADA no SIGAA (não volta a ficar pendente).",
        }

        async def executar() -> dict[str, Any]:
            assert alvo is not None and alvo._botao is not None
            sub = fe.submissao_botao(soup_of(pagina.text), alvo._botao, str(pagina.url))
            resp = await nav.enviar(sub)  # o ícone grava direto
            _invalidar("solicitacoes:")
            _invalidar("comprovantes_solicitacoes:")
            return resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "tipo": chave,
                "solicitacao": f"{alvo.codigo}:{alvo.data}:{alvo.componente}" if alvo else None,
            },
            executar=executar,
            aviso="NADA foi feito. Mostre esta prévia ao usuário e peça confirmação explícita; "
            "só então chame cancelar_solicitacao_turma de novo com confirmar=true.",
            consulta=f'andamento_solicitacoes(tipos=["{info.andamento}"], atualizar=true)',
            cache_prefixo=CACHE,
            chave="cancelado",
            recusa="O SIGAA recusou o cancelamento",
        )
