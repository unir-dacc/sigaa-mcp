"""Inscrição em editais de mobilidade acadêmica (Relações Internacionais) no SIGAA.

Origem (mapeamento em ``docs/features/inscricao_mobilidade.md``): Relações Internacionais >
Mobilidade > Editais de Mobilidade > "Realizar Inscrição" abre a lista de editais
(``inscricaoMobilidadeMBean.iniciaInscricao``, a mesma lida por ``mobilidade``); o ícone
"Realizar Inscrição" do edital (``selecionarEdital``) valida vagas, período e inscrição
anterior e só abre o formulário (``inscricao_mobilidade/form.jsf``: dados do edital,
orientações e, se houver, o questionário do edital, inclusive perguntas do tipo arquivo); o
botão "Realizar Inscrição" desse formulário (``realizarInscricao``) é o ÚNICO passo que grava
(inscrição com status SUBMETIDA).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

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
from sigaa_mcp.features import mobilidade
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    FUSO_SIGAA,
    anonimizar,
    clean,
    extract_messages,
    formatar_data_hora,
    intervalo_data_hora,
    normalizar,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import ArquivoUpload, preparar_upload

CACHE = "mobilidade:inscricao:"
_BOTAO_RE = re.compile(r"^\s*realizar\s+inscri", re.IGNORECASE)

AVISO_COMPROMISSO = (
    "A inscrição no edital de mobilidade é um compromisso registrado no SIGAA (status "
    "SUBMETIDA, analisada pela comissão do edital) e NÃO pode ser desfeita por este servidor "
    "MCP: desistência ou alteração têm de ser feitas no próprio SIGAA ou com a área de "
    "Relações Internacionais."
)


@dataclass
class EditalMobilidade:
    numero: int
    titulo: str
    id: str | None = None
    programa: str | None = None
    tipo: str | None = None
    periodo_inscricoes: str | None = None
    inicio_inscricoes: str | None = None  # "dd/mm/aaaa hh:mm"
    fim_inscricoes: str | None = None
    status: str | None = None
    inscricoes_abertas: bool | None = None  # pelo período exibido
    aceita_inscricao: bool = False  # o SIGAA mostra o ícone "Realizar Inscrição"


@dataclass
class LinhaEdital:
    edital: EditalMobilidade
    link_inscricao: Tag | None = None


@dataclass
class FormularioEdital:
    form: Tag
    botao: Tag
    dados: dict[str, str]
    arquivos_do_edital: list[str]
    orientacoes: str | None
    perguntas: list[fi.Pergunta] = field(default_factory=list)
    desconhecidos: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- parsers


def _cabecalho(tabela: Tag) -> list[str]:
    """Cabeçalho da lista: ``thead > tr > td > strong`` (não ``th``) ou ``th``."""
    thead = tabela.find("thead")
    tr = (thead or tabela).find("tr") if thead is not None else None
    if tr is None:
        return []
    return [normalizar(c.get_text(" ")) for c in tr.find_all(["td", "th"], recursive=False)]


def parse_editais(html: str, agora: datetime | None = None) -> tuple[list[LinhaEdital], list[str]]:
    """Lista "Lista de Editais de Mobilidade" (com os ícones da inscrição)."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if t.find("caption") and "editais" in normalizar(t.find("caption").get_text())
        ),
        None,
    )
    if tabela is None:
        if not msgs and soup.find("form", id="formListaEditais") is None:
            raise SigaaError("Lista de editais de mobilidade não reconhecida (layout mudou?).")
        return [], msgs
    cab = _cabecalho(tabela)
    agora = agora or datetime.now(FUSO_SIGAA)
    out: list[LinhaEdital] = []
    for tr in tabela.find_all("tr"):
        if tr.find_parent("thead") is not None or tr.find_parent("table") is not tabela:
            continue
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 3:
            continue
        campos: dict[str, str] = {}
        for rot, td in zip(cab, tds, strict=False):
            if rot:
                campos[rot] = clean(td.get_text(" "))

        def campo(prefixo: str, campos: dict[str, str] = campos) -> str | None:
            return next((v for k, v in campos.items() if k.startswith(prefixo)), None) or None

        titulo = campo("titulo") or campo("edital")
        if not titulo:
            continue
        inscrever = jsf.find_link_por_titulo(tr, r"realizar inscri", somente_jsf=True)
        visualizar = jsf.find_link_por_titulo(tr, r"visualizar", somente_jsf=True)
        acao = jsf.parse_jsfcljs((inscrever or visualizar or tr).get("onclick") or "")
        periodo = campo("periodo")
        ini, fim = intervalo_data_hora(periodo)
        e = EditalMobilidade(
            numero=len(out) + 1,
            titulo=titulo,
            id=acao.params.get("id") if acao else None,
            programa=campo("programa"),
            tipo=campo("tipo"),
            periodo_inscricoes=periodo,
            inicio_inscricoes=formatar_data_hora(ini),
            fim_inscricoes=formatar_data_hora(fim),
            status=campo("status"),
            inscricoes_abertas=(ini <= agora <= fim) if ini and fim else None,
            aceita_inscricao=inscrever is not None,
        )
        out.append(LinhaEdital(edital=e, link_inscricao=inscrever))
    for c in soup.find_all("center"):
        t = clean(c.get_text(" "))
        if re.search(r"nenhum resultado", t, re.IGNORECASE) and t not in msgs:
            msgs.append(t)
    return out, msgs


def parse_formulario(html: str) -> FormularioEdital | None:
    """Formulário "Realizar Inscrição" do edital (``None`` se a página não for ele)."""
    soup: BeautifulSoup = soup_of(html)
    for form in soup.find_all("form"):
        botao = jsf.botao_por_valor(form, _BOTAO_RE)
        if botao is None or form.get("id") == "formListaEditais":
            continue
        tabela_arq = form.find("table", id=re.compile(r"tbEquipe$"))
        arquivos = []
        if tabela_arq is not None:
            for tr in tabela_arq.find_all("tr"):
                td = tr.find("td")
                if td is not None and clean(td.get_text(" ")):
                    arquivos.append(clean(td.get_text(" ")))
        texto = form.find("td", class_="texto")
        perguntas = fi.parse_questionario(form)
        return FormularioEdital(
            form=form,
            botao=botao,
            dados=fi.pares_formulario(form),
            arquivos_do_edital=arquivos,
            orientacoes=clean(texto.get_text(" ")) or None if texto is not None else None,
            perguntas=perguntas,
            desconhecidos=fi.desconhecidos(form, fi.nomes_questionario(perguntas), soup),
        )
    return None


# --------------------------------------------------------------------------- navegação


async def abrir_lista(nav: Navegador) -> httpx.Response:
    """Menu "Realizar Inscrição" (só abre a lista de editais do ano)."""
    return await mobilidade._abrir(nav, mobilidade.LINK_EDITAIS)


async def _clicar_edital(nav: Navegador, lista: httpx.Response, link: Tag) -> httpx.Response:
    """Ícone "Realizar Inscrição" (``selecionarEdital``): só valida e abre o formulário."""
    return await nav.clicar_link(lista, link)


async def _enviar_inscricao(
    nav: Navegador, sub: jsf.FormSubmission, files: dict[str, Any]
) -> httpx.Response:
    """POST do botão "Realizar Inscrição" do formulário (ESCRITA). Só com token válido."""
    return await nav.enviar(sub, files=files)


async def buscar_editais(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        lista = await abrir_lista(nav)
    linhas, msgs = parse_editais(lista.text)
    return {"editais": to_dict([li.edital for li in linhas]), "mensagens": msgs}


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def editais_mobilidade_abertos(
    incluir_fechados: bool = False, atualizar: bool = False
) -> Any:
    """Editais de mobilidade com inscrição aberta (Relações Internacionais > Mobilidade >
    Editais de Mobilidade > Realizar Inscrição; só a lista). Só consulta.

    Para cada edital: numero, id, titulo, programa, tipo, periodo_inscricoes (inicio/fim
    "dd/mm/aaaa hh:mm"), status, inscricoes_abertas (pelo período exibido) e aceita_inscricao
    (o SIGAA mostra o ícone "Realizar Inscrição"). O questionário/documentos exigidos aparecem
    na prévia de inscrever_edital_mobilidade.

    Args:
        incluir_fechados: true para listar também os editais fora do período de inscrição.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    dados = await cached(CACHE + "editais", lambda: buscar_editais(get_client()), atualizar)
    editais = dados["editais"]
    if not incluir_fechados:
        editais = [e for e in editais if e["inscricoes_abertas"] is not False]
    return {
        "total": len(editais),
        "total_listado_pelo_sigaa": len(dados["editais"]),
        "editais": editais,
        "mensagens": dados["mensagens"],
    }


async def _nada() -> dict[str, Any]:  # pragma: no cover - nunca chamado com problemas
    raise SigaaError("NADA foi enviado: há problemas que impedem a inscrição.")


async def _verificar(edital: EditalMobilidade) -> dict[str, Any]:
    try:
        res = await mobilidade.buscar_inscricoes(get_client())
    except (SigaaError, httpx.HTTPError) as e:
        return {"inscricao_encontrada": None, "detalhe": mensagem_erro(e)}
    alvo = normalizar(edital.titulo)
    for item in res.itens:
        if any(alvo == normalizar(v) or alvo in normalizar(v) for v in item.values()):
            return {"inscricao_encontrada": True, "inscricao": item}
    return {"inscricao_encontrada": None, "mensagens": res.mensagens}


@ferramenta(ESCRITA)
async def inscrever_edital_mobilidade(
    edital: str,
    respostas: dict[str, Any] | None = None,
    documentos: dict[str, str] | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Inscreve o estudante num edital de mobilidade acadêmica (Relações Internacionais >
    Mobilidade > Editais de Mobilidade > Realizar Inscrição). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia com exatamente o que será enviado
    (edital, programa, período, vagas, orientações, respostas do questionário do edital e
    documentos com nome/tamanho/SHA-256 resumido, e o aviso de que a inscrição é um
    compromisso que este servidor não desfaz), os problemas (fora do período, sem vagas, já
    inscrito, pergunta obrigatória sem resposta, campo desconhecido...) e um
    token_confirmacao. Mostre a prévia ao usuário e só chame de novo com confirmar=true e o
    token_confirmacao da prévia após confirmação explícita dele. Se a resposta trouxer
    resultado_incerto, NÃO repita: confira com minha_mobilidade(atualizar=true).

    Args:
        edital: id, número na lista (editais_mobilidade_abertos) ou trecho único do título.
        respostas: respostas do questionário do edital: {número ou trecho da pergunta:
            resposta}; alternativas pelo texto (lista para múltipla escolha),
            "verdadeiro"/"falso", número ou texto livre.
        documentos: arquivos locais para as perguntas do tipo arquivo do questionário:
            {número ou trecho da pergunta: caminho do arquivo}.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    docs: dict[str, ArquivoUpload] = {
        str(k): preparar_upload(v) for k, v in (documentos or {}).items()
    }
    consulta = "minha_mobilidade(atualizar=true)"
    async with get_client().navegar() as nav:
        lista = await abrir_lista(nav)
        linhas, msgs = parse_editais(lista.text)
        if not linhas:
            raise SigaaError(
                "Nenhum edital de mobilidade listado: " + ("; ".join(msgs) or "lista vazia.")
            )
        linha = fi.escolher(
            linhas, edital, rotulo=lambda li: li.edital.titulo, ident=lambda li: li.edital.id,
            nome="edital",
        )  # fmt: skip
        e = linha.edital
        previa: dict[str, Any] = {
            "edital": e.titulo,
            "id": e.id,
            "programa": e.programa,
            "tipo": e.tipo,
            "periodo_inscricoes": e.periodo_inscricoes,
            "compromisso": AVISO_COMPROMISSO,
        }
        problemas: list[str] = []
        if e.inscricoes_abertas is False:
            problemas.append(f"O edital '{e.titulo}' está fora do período de inscrições.")
        tela: httpx.Response | None = None
        form: FormularioEdital | None = None
        resolvidas = fi.RespostasResolvidas()
        if linha.link_inscricao is None:
            problemas.append(f"O SIGAA não mostra 'Realizar Inscrição' para '{e.titulo}'.")
        elif not problemas:
            tela = await _clicar_edital(nav, lista, linha.link_inscricao)
            form = parse_formulario(tela.text)
            if form is None:
                problemas.extend(
                    extract_messages(tela.text)
                    or ["O SIGAA não abriu o formulário de inscrição (layout mudou?)."]
                )
        if form is not None:
            resolvidas = fi.resolver_respostas(form.perguntas, respostas, docs)
            problemas.extend(resolvidas.problemas)
            if docs and not any(p.tipo == fi.ARQUIVO for p in form.perguntas):
                problemas.append("O formulário deste edital não pede documentos (arquivos).")
            if form.desconhecidos:
                problemas.append(
                    "O formulário pede campos que este servidor não preenche: "
                    + "; ".join(form.desconhecidos)
                    + ". Faça a inscrição diretamente no SIGAA."
                )
            previa |= {
                "dados_do_edital": form.dados,
                "arquivos_do_edital": form.arquivos_do_edital or None,
                "orientacoes": form.orientacoes,
                "questionario": resolvidas.previa or None,
            }
        elif docs:
            previa["documentos"] = {k: fi.resumo_arquivo(u) for k, u in docs.items()}

        async def executar() -> dict[str, Any]:
            assert form is not None and tela is not None
            data: dict[str, Any] = jsf.form_fields(form.form)
            data.update(resolvidas.dados)
            data[form.botao["name"]] = form.botao.get("value", "Realizar Inscrição")
            files: dict[str, Any] = dict(resolvidas.arquivos)
            for inp in form.form.find_all("input", attrs={"type": "file"}):
                if inp.get("name") and inp["name"] not in files:
                    files[inp["name"]] = ("", b"", "application/octet-stream")
            url = urljoin(str(tela.url), form.form.get("action") or str(tela.url))
            resp = await _enviar_inscricao(nav, jsf.FormSubmission(url, data), files)
            out = resultado_operacao(resp.text)
            out["mensagens"] = [anonimizar(m) for m in out["mensagens"]]
            return out

        resultado = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "edital": e.id or e.titulo,
                "titulo": e.titulo,
                "respostas": resolvidas.parametros,
            },
            executar=executar if form is not None else _nada,
            aviso=(
                "NADA foi feito. Mostre esta prévia ao usuário (inclusive o compromisso) e peça "
                "confirmação explícita; só então chame inscrever_edital_mobilidade de novo com "
                "confirmar=true."
            ),
            consulta=consulta,
            cache_prefixo="mobilidade:",
            chave="inscrito",
            recusa="O SIGAA recusou a inscrição",
            sem_confirmacao=(
                f"O SIGAA não exibiu mensagem de sucesso; confira com {consulta} antes de tentar "
                "de novo."
            ),
        )
    if resultado.get("inscrito") is True:
        resultado["verificacao"] = await _verificar(e)
    return resultado
