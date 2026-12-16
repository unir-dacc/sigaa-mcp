"""Inscrição em seleção de monitoria e resposta à convocação (aceitar/recusar) no SIGAA.

Origem (mapeamento em ``docs/features/inscricao_monitoria.md``):

* Monitoria > "Inscrever-se em Seleção de Monitoria" abre a busca de oportunidades de bolsa
  (``agregadorBolsas.iniciarBuscar``, ``form#busca``); a busca com tipo MONITORIA (somente
  leitura) lista as provas seletivas, cada uma com o ícone "Inscrever-se neste projeto"
  (``discenteMonitoria.iniciarInscricaoDiscente``: valida e só abre a tela de confirmação) >
  botão "Inscrever-se na Seleção" (``realizarInscricaoDiscente``: ÚNICO passo que grava; o
  SIGAA envia e-mail de confirmação e volta ao portal).
* Monitoria > Meus Projetos de Monitoria > ícone "Aceitar ou Recusar Monitoria" (só para
  convocados; ``iniciarAceitarOuRecusarMonitoria`` só abre o formulário) > "Confirmar"
  (``aceitarOuRecusarMonitoria``: grava).

Dados bancários (exibidos na tela de inscrição e exigidos de bolsistas) NUNCA são lidos para o
retorno nem alterados aqui.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
from sigaa_mcp.features import bolsas, monitoria
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import (
    anonimizar,
    clean,
    extract_messages,
    normalizar,
    resultado_operacao,
    soup_of,
)

CACHE = "monitoria:inscricao:"
CAMINHO_INSCRICAO = ("Monitoria", "Inscrever-se em Seleção de Monitoria")

AVISO_INSCRICAO = (
    "A inscrição na seleção é um compromisso registrado no SIGAA (o coordenador do projeto é "
    "avisado e você recebe e-mail com a data da prova) e NÃO pode ser desfeita por este "
    "servidor MCP: uma desistência tem de ser tratada no SIGAA ou com o coordenador."
)
AVISO_ACEITE = (
    "Aceitar a monitoria registra que você ASSUME a vaga (com as obrigações do projeto e, se "
    "bolsista, o uso dos dados bancários já cadastrados no SIGAA); recusar libera a vaga para "
    "o próximo classificado. A resposta NÃO pode ser desfeita por este servidor MCP."
)

#: Rótulos da tela de inscrição/aceite que nunca vão para o retorno (dados pessoais).
_PESSOAIS = re.compile(
    r"^(banco|agencia|conta|operacao|discente|matricula|cpf|e-?mail|telefone|qualifica|"
    r"curriculo|nome)"
)
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")


# --------------------------------------------------------------------------- modelos


@dataclass
class SelecaoMonitoria:
    """Prova seletiva de monitoria aberta (busca "Oportunidades" com tipo MONITORIA)."""

    numero: int
    projeto: str
    id_selecao: str | None = None  # parâmetro "id" do ícone "Inscrever-se neste projeto"
    id_projeto: str | None = None
    unidade: str | None = None
    vagas_remuneradas: int | None = None
    vagas_voluntarias: int | None = None
    responsavel: str | None = None
    aceita_inscricao: bool = False


@dataclass
class LinhaSelecao:
    selecao: SelecaoMonitoria
    link_inscricao: Tag | None = None


@dataclass
class TelaInscricao:
    form: Tag
    botao: Tag
    dados: dict[str, str]
    requisitos: list[dict[str, str]]
    campos: dict[str, Tag]  # email, telefone, qualificacoes, lattes
    desconhecidos: list[str]


@dataclass
class TelaAceite:
    form: Tag
    botao: Tag
    dados: dict[str, str]
    select: Tag
    justificativa: Tag | None
    desconhecidos: list[str]


# --------------------------------------------------------------------------- parsers


def _inteiro(texto: str | None) -> int | None:
    m = re.search(r"\d+", texto or "")
    return int(m.group(0)) if m else None


def _param(link: Tag | None, nome: str) -> str | None:
    acao = jsf.parse_jsfcljs(link.get("onclick") or "") if link is not None else None
    return acao.params.get(nome) if acao else None


def parse_selecoes(html: str) -> tuple[list[LinhaSelecao], list[str]]:
    """Resultado da busca com tipo MONITORIA: ``table.listagem`` "Oportunidades
    encontradas(n)" agrupada por unidade (``td.responsavelBolsa``). Sem resultado: "Ops!
    Nenhum registro localizado."."""
    soup = soup_of(html)
    msgs = extract_messages(soup)
    tabela = next(
        (
            t
            for t in soup.select("table.listagem")
            if t.find("caption") and "oportunidade" in normalizar(t.find("caption").get_text())
        ),
        None,
    )
    if tabela is None:
        if soup.find("form", id="busca") is None and not msgs:
            raise SigaaError("Busca de seleções de monitoria não reconhecida (layout mudou?).")
        return [], msgs
    cab = [normalizar(th.get_text(" ")) for th in (tabela.find("thead") or tabela).find_all("th")]
    out: list[LinhaSelecao] = []
    unidade: str | None = None
    for tr in jsf.linhas_internas(tabela):
        tds = tr.find_all("td", recursive=False)
        if not tds or tr.find("th") is not None:
            continue
        if len(tds) == 1 or "responsavelBolsa" in (tds[0].get("class") or []):
            unidade = clean(tds[0].get_text(" ")) or None
            continue
        campos: dict[str, str] = {}
        for rot, td in zip(cab, tds, strict=False):
            if rot:
                campos[rot] = clean(td.get_text(" "))
        projeto = next((v for k, v in campos.items() if k.startswith("descri")), "")
        if not projeto:
            continue
        inscrever = jsf.find_link_por_titulo(tr, r"inscrever", somente_jsf=True)
        detalhes = jsf.find_link_por_titulo(tr, r"detalhes", somente_jsf=True)
        s = SelecaoMonitoria(
            numero=len(out) + 1,
            projeto=projeto,
            id_selecao=_param(inscrever, "id"),
            id_projeto=_param(detalhes, "id"),
            unidade=unidade,
            vagas_remuneradas=_inteiro(
                next((v for k, v in campos.items() if "remunerad" in k and "nao" not in k), None)
            ),
            vagas_voluntarias=_inteiro(
                next((v for k, v in campos.items() if "volunt" in k or "nao remun" in k), None)
            ),
            responsavel=next(
                (v for k, v in campos.items() if k.startswith(("responsavel", "orientador"))),
                None,
            )
            or None,
            aceita_inscricao=inscrever is not None,
        )
        out.append(LinhaSelecao(selecao=s, link_inscricao=inscrever))
    return out, msgs


def _form_do_botao(soup: BeautifulSoup, padrao: str) -> tuple[Tag, Tag] | None:
    for form in soup.find_all("form"):
        if (b := jsf.botao_por_valor(form, padrao)) is not None:
            return form, b
    return None


def parse_tela_inscricao(html: str) -> TelaInscricao | None:
    """Tela "Inscrição para seleção de Projeto de Ensino" (``None`` se não for ela)."""
    soup = soup_of(html)
    achado = _form_do_botao(soup, r"inscrever-se na sele")
    if achado is None:
        return None
    form, botao = achado
    campos: dict[str, Tag] = {}
    for chave, sufixo in (
        ("email", "email_dados_aluno"),
        ("telefone", "telefone_dados_aluno"),
        ("qualificacoes", "qualificacoes_dados_aluno"),
        ("lattes", "lattes_dados_aluno"),
    ):
        el = form.find(["input", "textarea"], attrs={"name": re.compile(rf"{sufixo}$")})
        if el is not None:
            campos[chave] = el
    requisitos = []
    tab = form.find("table", id=re.compile(r"dtComponentesProva$"))
    if tab is not None:
        cab = [clean(th.get_text(" ")) for th in tab.find_all("th")]
        for tr in tab.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if tds and not tr.find("th"):
                requisitos.append(
                    {c: clean(td.get_text(" ")) for c, td in zip(cab, tds, strict=False) if c}
                )
    conhecidos = {el["name"] for el in campos.values()}
    return TelaInscricao(
        form=form,
        botao=botao,
        dados=fi.pares_formulario(form, excluir=_PESSOAIS),
        requisitos=requisitos,
        campos=campos,
        desconhecidos=fi.desconhecidos(form, conhecidos, soup),
    )


def parse_tela_aceite(html: str) -> TelaAceite | None:
    """Tela "Aceitar ou recusar monitoria" (``None`` se não for ela)."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        sel = form.find("select", attrs={"name": re.compile(r"SelectOneMenuAceita$")})
        botao = jsf.botao_por_valor(form, r"^confirmar$")
        if sel is None or botao is None:
            continue
        just = form.find("textarea", attrs={"name": re.compile(r"justificativa$")})
        conhecidos = {sel["name"]} | ({just["name"]} if just is not None else set())
        return TelaAceite(
            form=form,
            botao=botao,
            dados=fi.pares_formulario(form, excluir=_PESSOAIS),
            select=sel,
            justificativa=just,
            desconhecidos=fi.desconhecidos(form, conhecidos, soup),
        )
    return None


# --------------------------------------------------------------------------- navegação


async def _buscar(nav: Navegador) -> tuple[httpx.Response, list[LinhaSelecao], list[str]]:
    """Menu "Inscrever-se em Seleção de Monitoria" + busca tipo MONITORIA (só leitura)."""
    portal = await nav.portal()
    a = jsf.link_na_secao(portal.text, CAMINHO_INSCRICAO[:-1], CAMINHO_INSCRICAO[-1])
    if a is None:
        raise SigaaError("Item 'Inscrever-se em Seleção de Monitoria' não encontrado no portal.")
    pagina = await nav.clicar_link(portal, a)
    if soup_of(pagina.text).find("form", id="busca") is None:
        msgs = extract_messages(pagina.text)
        raise SigaaError("; ".join(msgs) or "O SIGAA não abriu a busca de seleções de monitoria.")
    resp = await nav.enviar(bolsas.montar_busca(pagina, "monitoria", None, False))
    linhas, msgs = parse_selecoes(resp.text)
    return resp, linhas, msgs


async def _clicar(nav: Navegador, pagina: httpx.Response, link: Tag) -> httpx.Response:
    """Ícones que só abrem telas ("Inscrever-se neste projeto", "Aceitar ou recusar")."""
    return await nav.clicar_link(pagina, link)


async def _enviar(nav: Navegador, sub: jsf.FormSubmission) -> httpx.Response:
    """POST de escrita (inscrição ou aceite). Só com ``confirmar=True`` e token válido."""
    return await nav.enviar(sub)


def icone(tr: Tag, padrao: str, legenda: dict[str, str]) -> Tag | None:
    """Link-ícone da linha pelo rótulo (``title``/``alt`` ou legenda). Ao contrário de
    ``monitoria.link_icone``, aceita o ícone de escrita "Aceitar ou Recusar Monitoria"."""
    rx = re.compile(padrao, re.IGNORECASE)
    for a in tr.find_all("a"):
        if rx.search(monitoria.rotulo_icone(a, legenda)):
            return a
    return None


def _submissao(tela: httpx.Response, form: Tag, data: dict[str, Any]) -> jsf.FormSubmission:
    return jsf.FormSubmission(urljoin(str(tela.url), form.get("action") or str(tela.url)), data)


def _resultado(resp: httpx.Response) -> dict[str, Any]:
    out = resultado_operacao(resp.text)
    out["mensagens"] = [anonimizar(m) for m in out["mensagens"]]  # e-mail de confirmação
    return out


async def buscar_selecoes(client: Any) -> dict[str, Any]:
    async with client.navegar() as nav:
        _, linhas, msgs = await _buscar(nav)
    return {"selecoes": to_dict([li.selecao for li in linhas]), "mensagens": msgs}


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def selecoes_monitoria_abertas(termo: str | None = None, atualizar: bool = False) -> Any:
    """Seleções de monitoria com inscrição aberta (Monitoria > Inscrever-se em Seleção de
    Monitoria; busca com tipo MONITORIA). Só consulta: não inscreve.

    Para cada seleção: numero, projeto (descrição), id_selecao, unidade, vagas_remuneradas,
    vagas_voluntarias, responsavel e aceita_inscricao (o SIGAA mostra "Inscrever-se neste
    projeto"). Requisitos (componentes cursados), data da prova e outras informações aparecem
    na prévia de inscrever_selecao_monitoria. Sem seleções: mensagens do SIGAA ("Nenhum
    registro localizado.").

    Args:
        termo: trecho do projeto, unidade ou responsável para filtrar.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """
    dados = await cached(CACHE + "selecoes", lambda: buscar_selecoes(get_client()), atualizar)
    selecoes = dados["selecoes"]
    if termo and clean(termo):
        alvo = normalizar(termo)
        selecoes = [
            s
            for s in selecoes
            if alvo
            in normalizar(
                " ".join(str(s.get(k) or "") for k in ("projeto", "unidade", "responsavel"))
            )
        ]
    return {"total": len(selecoes), "selecoes": selecoes, "mensagens": dados["mensagens"]}


def _so_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


async def _nada() -> dict[str, Any]:  # pragma: no cover - nunca chamado com problemas
    raise SigaaError("NADA foi enviado: há problemas que impedem a operação.")


@ferramenta(ESCRITA)
async def inscrever_selecao_monitoria(
    projeto: str,
    email: str | None = None,
    telefone: str | None = None,
    qualificacoes: str | None = None,
    lattes: str | None = None,
    componente: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Inscreve o estudante na seleção (prova seletiva) de um projeto de monitoria (Monitoria >
    Inscrever-se em Seleção de Monitoria > "Inscrever-se neste projeto"). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia com exatamente o que será enviado
    (projeto, prova, data da prova, vagas, requisitos, e-mail, telefone, qualificações, Lattes
    e o aviso de compromisso), os problemas (requisitos não cumpridos, já inscrito, campos
    faltando...) e um token_confirmacao. Mostre a prévia ao usuário e só chame de novo com
    confirmar=true e o token_confirmacao da prévia após confirmação explícita dele. Dados
    bancários não são lidos nem alterados. Se a resposta trouxer resultado_incerto, NÃO repita:
    confira com resultado_selecao_monitoria(atualizar=true).

    Args:
        projeto: id_selecao, número (selecoes_monitoria_abertas) ou trecho único do projeto.
        email: e-mail de contato exigido pelo SIGAA na inscrição.
        telefone: telefone de contato (só dígitos; o SIGAA limita o tamanho do campo).
        qualificacoes: texto de qualificações (obrigatório no SIGAA).
        lattes: endereço do Currículo Lattes (opcional).
        componente: trecho do componente curricular, para desempatar seleções do mesmo
            projeto (conferido na lista de requisitos da prova).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    consulta = "resultado_selecao_monitoria(atualizar=true)"
    async with get_client().navegar() as nav:
        lista, linhas, msgs = await _buscar(nav)
        candidatas = linhas
        if componente and clean(componente):
            alvo = normalizar(componente)
            filtradas = [li for li in linhas if alvo in normalizar(li.selecao.projeto)]
            candidatas = filtradas or linhas
        if not candidatas:
            raise SigaaError(
                "Nenhuma seleção de monitoria aberta: " + ("; ".join(msgs) or "lista vazia.")
            )
        linha = fi.escolher(
            candidatas, projeto, rotulo=lambda li: li.selecao.projeto,
            ident=lambda li: li.selecao.id_selecao, nome="projeto",
        )  # fmt: skip
        s = linha.selecao
        previa: dict[str, Any] = {
            "projeto": s.projeto,
            "id_selecao": s.id_selecao,
            "unidade": s.unidade,
            "vagas_remuneradas": s.vagas_remuneradas,
            "vagas_voluntarias": s.vagas_voluntarias,
            "compromisso": AVISO_INSCRICAO,
        }
        problemas: list[str] = []
        tela: httpx.Response | None = None
        t: TelaInscricao | None = None
        if linha.link_inscricao is None:
            problemas.append(f"O SIGAA não mostra 'Inscrever-se neste projeto' para '{s.projeto}'.")
        else:
            tela = await _clicar(nav, lista, linha.link_inscricao)
            t = parse_tela_inscricao(tela.text)
            if t is None:
                problemas.extend(
                    [anonimizar(m) for m in extract_messages(tela.text)]
                    or ["O SIGAA não abriu a tela de inscrição (layout mudou?)."]
                )
        valores: dict[str, str | None] = {}
        if t is not None:
            prefill = {k: clean(el.get("value") or el.get_text()) for k, el in t.campos.items()}
            valores = {
                "email": clean(email) or prefill.get("email") or None,
                "telefone": _so_digitos(telefone) or _so_digitos(prefill.get("telefone")) or None,
                "qualificacoes": (qualificacoes or "").strip() or prefill.get("qualificacoes"),
                "lattes": clean(lattes) or prefill.get("lattes") or None,
            }
            for chave, rotulo in (
                ("email", "email"),
                ("telefone", "telefone"),
                ("qualificacoes", "qualificacoes"),
            ):
                if chave in t.campos and not valores[chave]:
                    problemas.append(f"Informe '{rotulo}' (campo obrigatório da inscrição).")
            if valores["email"] and not _EMAIL_RE.match(valores["email"]):
                problemas.append(f"E-mail inválido: '{valores['email']}'.")
            if valores["telefone"] and (tel := t.campos.get("telefone")) is not None:
                maximo = int(tel.get("maxlength")) if str(tel.get("maxlength", "")).isdigit() else 0
                if maximo and len(valores["telefone"]) > maximo:
                    problemas.append(
                        f"O campo Telefone do SIGAA aceita no máximo {maximo} dígitos; informe "
                        "o número sem DDD/país ou abreviado."
                    )
            if valores["lattes"] and not re.match(r"^https?://", valores["lattes"]):
                problemas.append("Currículo Lattes deve ser um endereço http(s)://.")
            if componente and clean(componente) and t.requisitos:
                alvo = normalizar(componente)
                if not any(alvo in normalizar(" ".join(r.values())) for r in t.requisitos):
                    problemas.append(
                        f"O componente '{componente}' não está nos requisitos desta seleção."
                    )
            if t.desconhecidos:
                problemas.append(
                    "A tela de inscrição pede campos que este servidor não preenche: "
                    + "; ".join(t.desconhecidos)
                    + ". Faça a inscrição diretamente no SIGAA."
                )
            previa |= {
                "dados_da_prova": t.dados,
                "requisitos": t.requisitos,
                "email": valores["email"],
                "telefone": valores["telefone"],
                "qualificacoes": valores["qualificacoes"],
                "lattes": valores["lattes"],
                "dados_bancarios": "os já cadastrados no SIGAA (não exibidos nem alterados aqui)",
            }

        async def executar() -> dict[str, Any]:
            assert t is not None and tela is not None
            data: dict[str, Any] = jsf.form_fields(t.form)
            for chave, el in t.campos.items():
                data[el["name"]] = valores.get(chave) or ""
            data[t.botao["name"]] = t.botao.get("value", "Inscrever-se na Seleção")
            return _resultado(await _enviar(nav, _submissao(tela, t.form, data)))

        resultado = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={"selecao": s.id_selecao or s.projeto, "projeto": s.projeto, **valores},
            executar=executar if t is not None else _nada,
            aviso=(
                "NADA foi feito. Mostre esta prévia ao usuário (inclusive o compromisso) e peça "
                "confirmação explícita; só então chame inscrever_selecao_monitoria de novo com "
                "confirmar=true."
            ),
            consulta=consulta,
            cache_prefixo="monitoria:",
            chave="inscrito",
            recusa="O SIGAA recusou a inscrição",
            sem_confirmacao=(
                f"O SIGAA não exibiu mensagem de sucesso; confira com {consulta} antes de tentar "
                "de novo."
            ),
        )
    if resultado.get("inscrito") is True:
        resultado["verificacao"] = await _verificar_inscricao(s)
    return resultado


async def _verificar_inscricao(s: SelecaoMonitoria) -> dict[str, Any]:
    """Confere em "Visualizar Resultado da Seleção" se o projeto aparece."""
    try:
        res = await monitoria.buscar_resultado_selecao(get_client())
    except (SigaaError, httpx.HTTPError) as e:
        return {"aparece_nas_selecoes": None, "detalhe": mensagem_erro(e)}
    alvo = normalizar(s.projeto)
    achou = any(
        alvo in normalizar(r["projeto"]) or normalizar(r["projeto"]) in alvo
        for r in res.get("selecoes", [])
        if r.get("projeto")
    )
    return {"aparece_nas_selecoes": achou or None, "mensagens": res.get("mensagens", [])}


@ferramenta(ESCRITA)
async def responder_convocacao_monitoria(
    projeto: str,
    aceitar: bool,
    justificativa: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Aceita ou recusa a convocação para monitoria (Monitoria > Meus Projetos de Monitoria >
    "Aceitar ou Recusar Monitoria"; só existe para quem foi convocado). AÇÃO DE ESCRITA.

    Sem confirmar=true NADA é feito: devolve uma prévia (projeto, prova, classificação,
    vínculo, a resposta escolhida, a justificativa e o aviso de que a resposta não pode ser
    desfeita por este servidor), os problemas e um token_confirmacao. Mostre a prévia ao
    usuário e só chame de novo com confirmar=true e o token_confirmacao da prévia após
    confirmação explícita dele. Dados bancários não são tratados aqui (se o SIGAA exigir, a
    prévia traz a mensagem dele). Se a resposta trouxer resultado_incerto, NÃO repita: confira
    com meus_projetos_monitoria(atualizar=true).

    Args:
        projeto: número na lista (meus_projetos_monitoria) ou trecho único do título.
        aceitar: true para aceitar a monitoria, false para recusar.
        justificativa: texto da justificativa (obrigatório para recusar).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    consulta = "meus_projetos_monitoria(atualizar=true)"
    async with get_client().navegar() as nav:
        lista = await monitoria.html_meus_projetos(nav)
        itens, msgs = monitoria.parse_meus_projetos(lista.text)
        if not itens:
            raise SigaaError("; ".join(msgs) or "Você não participa de projetos de monitoria.")
        p, tr = fi.escolher(itens, projeto, rotulo=lambda it: it[0].projeto or "", nome="projeto")
        legenda = monitoria.rotulos_legenda(lista.text)
        link = icone(tr, r"aceitar ou recusar", legenda)
        previa: dict[str, Any] = {
            "projeto": p.projeto,
            "vinculo": p.vinculo,
            "situacao": p.situacao,
            "data_convocacao": p.data_convocacao,
            "resposta": "ACEITAR a monitoria" if aceitar else "RECUSAR a monitoria",
            "justificativa": (justificativa or "").strip() or None,
            "compromisso": AVISO_ACEITE,
        }
        problemas: list[str] = []
        tela: httpx.Response | None = None
        t: TelaAceite | None = None
        if link is None:
            problemas.append(
                f"O SIGAA não mostra 'Aceitar ou Recusar Monitoria' para '{p.projeto}' (só "
                "aparece para quem foi convocado)."
            )
        else:
            tela = await _clicar(nav, lista, link)
            t = parse_tela_aceite(tela.text)
            if t is None:
                problemas.extend(
                    [anonimizar(m) for m in extract_messages(tela.text)]
                    or ["O SIGAA não abriu a tela de aceite (layout mudou?)."]
                )
        valor_select: str | None = None
        if t is not None:
            opcoes = {
                normalizar(o.get_text(" ")): o.get("value") for o in t.select.find_all("option")
            }
            valor_select = opcoes.get("sim" if aceitar else "nao") or (
                "TRUE" if aceitar else "FALSE"
            )
            if not aceitar and not previa["justificativa"]:
                problemas.append("Para recusar, informe a justificativa (obrigatória no SIGAA).")
            if t.desconhecidos:
                problemas.append(
                    "A tela pede campos que este servidor não preenche: "
                    + "; ".join(t.desconhecidos)
                    + ". Responda diretamente no SIGAA."
                )
            previa["dados_da_convocacao"] = t.dados

        async def executar() -> dict[str, Any]:
            assert t is not None and tela is not None
            data: dict[str, Any] = jsf.form_fields(t.form)
            data[t.select["name"]] = valor_select
            if t.justificativa is not None:
                data[t.justificativa["name"]] = previa["justificativa"] or ""
            data[t.botao["name"]] = t.botao.get("value", "Confirmar")
            return _resultado(await _enviar(nav, _submissao(tela, t.form, data)))

        resultado = await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "projeto": p.projeto,
                "aceitar": bool(aceitar),
                "justificativa": previa["justificativa"],
            },
            executar=executar if t is not None else _nada,
            aviso=(
                "NADA foi feito. Mostre esta prévia ao usuário (inclusive o aviso) e peça "
                "confirmação explícita; só então chame responder_convocacao_monitoria de novo "
                "com confirmar=true."
            ),
            consulta=consulta,
            cache_prefixo="monitoria:",
            chave="respondido",
            recusa="O SIGAA recusou a resposta",
        )
    if resultado.get("respondido") is True:
        resultado["verificacao"] = await _verificar_projeto(p.projeto or "")
    return resultado


async def _verificar_projeto(titulo: str) -> dict[str, Any]:
    try:
        res = await monitoria.buscar_meus_projetos(get_client(), detalhar=False)
    except (SigaaError, httpx.HTTPError) as e:
        return {"situacao": None, "detalhe": mensagem_erro(e)}
    for proj in res.get("projetos", []):
        if normalizar(proj.get("projeto")) == normalizar(titulo):
            return {"situacao": proj.get("situacao")}
    return {"situacao": None, "detalhe": "O projeto não apareceu em Meus Projetos."}
