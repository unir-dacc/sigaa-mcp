"""Nome do grupo (Alunos > Ver Grupo) e perfil do aluno na turma (Turma > Gerenciar Perfil).

Mapeamento em ``docs/features/grupo_perfil_turma.md``. Ambas são ações de ESCRITA com prévia
+ ``confirmar`` (``app.acao_escrita``).

* **Alterar nome do grupo** (``/sigaa/ava/GrupoDiscentes/ver_grupo.jsf``): diálogo
  ``div#formAva:panelGrupo`` ("ALTERAR NOME DO GRUPO") com ``input#formAva:nome``
  (``maxlength=55``) e o botão "Alterar", que é AJAX (``A4J.AJAX.Submit('formAva', ...)``,
  ``reRender="grupo"``). O ``onblur`` do campo copia o valor para o oculto
  ``formAva:idNomeGrupo``; enviamos os dois. O SIGAA **não confere no servidor** se o docente
  permite a alteração (o método ``alterar`` do bean só grava): quem decide é a página, que
  mostra o ícone ``a[title="Alterar Nome do Grupo"]`` só quando é permitido. Por isso,
  sem esse ícone, recusamos. Não há mensagem de sucesso: a resposta AJAX traz o painel
  ``formAva:grupo`` re-renderizado, de onde lemos o nome novo.
* **Gerenciar Perfil** (``/sigaa/ava/PerfilUsuarioAva/form.jsf``): ``legend`` "Gerenciar seu
  perfil para esta turma", um único campo ``textarea[id$=":perfil"]`` (obrigatório, editor
  TinyMCE = HTML), três ocultos (id do perfil — ``0`` = ainda não cadastrado —, da turma e da
  pessoa, nunca devolvidos) e o botão "Cadastrar" (o mesmo para criar e alterar). Sucesso:
  "Operação realizada com sucesso!" e volta para a página principal da turma. Foto e Lattes
  NÃO são editados aqui (o modal "Perfil do Discente" mostra este texto como "Descrição").
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from sigaa_mcp import jsf
from sigaa_mcp.app import (
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    chave_turma,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.features.caixa_postal import a4j_submission, texto_para_html
from sigaa_mcp.features.participantes import Grupo, parse_grupo
from sigaa_mcp.parsers import (
    clean,
    clean_multiline,
    extract_messages,
    mensagens_por_tipo,
    resultado_operacao,
    soup_of,
)

#: ``maxlength`` do campo "Nome" do diálogo de alteração do grupo.
MAX_NOME_GRUPO = 55


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip().casefold()


def _soup_ajax(texto: str) -> BeautifulSoup:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return soup_of(texto)


# --------------------------------------------------------------------------- grupo


@dataclass
class FormularioNomeGrupo:
    campo_nome: str  # name do input "Nome" do diálogo
    campo_oculto: str | None  # name do oculto idNomeGrupo (recebe o mesmo valor)
    onclick: str  # A4J.AJAX.Submit(...) do botão "Alterar"


def parse_formulario_nome_grupo(html: str) -> FormularioNomeGrupo | None:
    """Diálogo "ALTERAR NOME DO GRUPO" (existe na página mesmo quando não é permitido)."""
    soup = soup_of(html)
    painel = soup.find(id=re.compile(r"panelGrupo$"))
    if painel is None:
        return None
    nome = painel.find("input", id=re.compile(r"(^|:)nome$"))
    botao = next(
        (
            b
            for b in painel.find_all("input")
            if _norm(b.get("value")) == "alterar" and "A4J.AJAX.Submit" in (b.get("onclick") or "")
        ),
        None,
    )
    if nome is None or not nome.get("name") or botao is None:
        return None
    oculto = soup.find("input", id=re.compile(r"idNomeGrupo$"))
    return FormularioNomeGrupo(
        campo_nome=nome["name"],
        campo_oculto=oculto.get("name") if oculto is not None else None,
        onclick=botao["onclick"],
    )


def nome_grupo_na_resposta(xml: str) -> str | None:
    """Nome do grupo no painel ``formAva:grupo`` re-renderizado pela resposta AJAX."""
    painel = _soup_ajax(xml).find(id=re.compile(r"(^|:)grupo$"))
    if painel is None:
        return None
    for tr in painel.find_all("tr"):
        th, td = tr.find("th"), tr.find("td")
        if th is not None and td is not None and "nome do grupo" in _norm(th.get_text(" ")):
            return clean(td.get_text(" ")) or None
    return None


def interpretar_alteracao_nome(xml: str, novo_nome: str) -> dict[str, Any]:
    erros = mensagens_por_tipo(_soup_ajax(xml))["erros"]
    if erros:
        return {"confirmado": False, "mensagens": erros}
    atual = nome_grupo_na_resposta(xml)
    if atual is not None and _norm(atual) == _norm(novo_nome):
        return {"confirmado": True, "mensagens": [f"Nome do grupo alterado para '{atual}'."]}
    if atual is not None:
        return {
            "confirmado": False,
            "mensagens": [f"O SIGAA manteve o nome '{atual}' (a alteração não foi aceita)."],
        }
    return {"confirmado": None, "mensagens": extract_messages(_soup_ajax(xml))}


def problemas_nome_grupo(
    grupo: Grupo | None, form: FormularioNomeGrupo | None, novo_nome: str
) -> list[str]:
    problemas = []
    if grupo is None:
        problemas.append("Você não está em nenhum grupo nesta turma.")
        return problemas
    if not grupo.pode_alterar_nome:
        problemas.append(
            "O docente não permitiu que os alunos alterem o nome do grupo nesta turma "
            "(o SIGAA não mostra a opção 'Alterar Nome do Grupo')."
        )
    if form is None:
        problemas.append("Formulário de alteração do nome do grupo não encontrado.")
    nome = novo_nome.strip()
    if not nome:
        problemas.append("Informe o novo nome do grupo.")
    elif len(nome) > MAX_NOME_GRUPO:
        problemas.append(f"O nome do grupo pode ter no máximo {MAX_NOME_GRUPO} caracteres.")
    elif _norm(nome) == _norm(grupo.nome):
        problemas.append("O novo nome é igual ao nome atual do grupo.")
    return problemas


# --------------------------------------------------------------------------- perfil na turma


@dataclass
class FormularioPerfil:
    form_id: str
    action: str
    campo_perfil: str
    perfil_html: str
    botao: tuple[str, str]  # (name, value) do submit "Cadastrar"
    ja_cadastrado: bool | None


def _html_para_texto(fragmento: str) -> str:
    return clean_multiline(soup_of(f"<div>{fragmento}</div>").div) if fragmento.strip() else ""


def parse_formulario_perfil(html: str) -> FormularioPerfil | None:
    """Turma > Gerenciar Perfil; ``None`` se o formulário não apareceu (ex.: sem vínculo)."""
    soup = soup_of(html)
    area = soup.find("textarea", id=re.compile(r"(^|:)perfil$"))
    form = area.find_parent("form") if area is not None else None
    if form is None or not area.get("name"):
        return None
    botao = next(
        (
            (b["name"], b.get("value", ""))
            for b in form.find_all("input", type="submit")
            if b.get("name") and _norm(b.get("value")) in {"cadastrar", "salvar", "alterar"}
        ),
        None,
    )
    if botao is None:
        return None
    # ocultos numéricos na ordem do JSP: id do perfil (0 = novo), id da turma, id da pessoa
    numericos = [
        i.get("value", "")
        for i in form.find_all("input", type="hidden")
        if re.fullmatch(r"\d+", i.get("value", "") or "")
    ]
    return FormularioPerfil(
        form_id=form.get("id") or form.get("name") or "",
        action=form.get("action") or "",
        campo_perfil=area["name"],
        perfil_html=area.get_text(),
        botao=botao,
        ja_cadastrado=(numericos[0] != "0") if numericos else None,
    )


def montar_perfil(pagina: httpx.Response, form: FormularioPerfil, html: str):
    tag = jsf.find_form(soup_of(pagina.text), form.form_id)
    data = jsf.form_fields(tag)
    data[form.campo_perfil] = html
    data[form.botao[0]] = form.botao[1]
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)


def problemas_perfil(form: FormularioPerfil | None, perfil: str) -> list[str]:
    if form is None:
        return ["O SIGAA não exibiu o formulário 'Gerenciar Perfil' desta turma."]
    if not perfil.strip():
        return ["O perfil é obrigatório: informe o texto."]
    if _norm(perfil) == _norm(_html_para_texto(form.perfil_html)):
        return ["O texto informado é igual ao perfil atual."]
    return []


# --------------------------------------------------------------------------- navegação


async def _abrir(nav: Navegador, turma: str, item: str) -> httpx.Response:
    return await nav.clicar(await nav.abrir_turma(turma), item)


async def dados_perfil(client: Any, turma: str) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await _abrir(nav, turma, "Gerenciar Perfil")
    form = parse_formulario_perfil(pagina.text)
    msgs = extract_messages(pagina.text)
    if form is None:
        return {
            "turma": turma,
            "disponivel": False,
            "mensagens": msgs,
            "aviso": "O SIGAA não exibiu o formulário de perfil desta turma.",
        }
    return {
        "turma": turma,
        "disponivel": True,
        "ja_cadastrado": form.ja_cadastrado,
        "perfil": _html_para_texto(form.perfil_html) or None,
        "campos_editaveis": [
            {
                "campo": "perfil",
                "descricao": "Texto do seu perfil nesta turma (obrigatório; editor de texto "
                "do SIGAA). É o que colegas e docentes veem como 'Descrição' no seu perfil.",
            }
        ],
        "nao_editavel_aqui": ["foto", "Lattes", "dados pessoais"],
        "mensagens": msgs,
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(ESCRITA)
async def alterar_nome_grupo(
    turma: str, novo_nome: str, confirmar: bool = False, token_confirmacao: str | None = None
) -> Any:
    """Altera o nome do seu grupo de estudos na turma (Alunos > Ver Grupo) (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é alterado: devolve uma prévia (nome atual, novo nome, membros)
    e os problemas encontrados (ex.: sem grupo, docente não permite alterar o nome, nome com
    mais de 55 caracteres), com um token_confirmacao. Mostre a prévia ao usuário e só chame
    de novo com os mesmos parâmetros, confirmar=true e esse token após confirmação explícita.
    O novo nome vale para todos os membros.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma do semestre atual.
        novo_nome: novo nome do grupo (até 55 caracteres).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido na prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        pagina = await _abrir(nav, turma, "Ver Grupo")
        grupo = parse_grupo(pagina.text)
        form = parse_formulario_nome_grupo(pagina.text)
        previa: dict[str, Any] = {
            "turma": turma,
            "nome_atual": grupo.nome if grupo else None,
            "novo_nome": novo_nome.strip(),
            "membros": [m.nome for m in grupo.membros] if grupo else [],
            "pode_alterar_nome": grupo.pode_alterar_nome if grupo else False,
        }

        async def executar() -> dict[str, Any]:
            assert form is not None
            sub = a4j_submission(soup_of(pagina.text), form.onclick, str(pagina.url))
            if sub is None:
                raise SigaaError("Botão 'Alterar' em formato não suportado.")
            sub.data[form.campo_nome] = novo_nome.strip()
            if form.campo_oculto:
                sub.data[form.campo_oculto] = novo_nome.strip()
            resp = await nav.enviar(sub)
            return interpretar_alteracao_nome(resp.text, novo_nome.strip())

        return await acao_escrita(
            previa=previa,
            problemas=problemas_nome_grupo(grupo, form, novo_nome),
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turma": turma,
                "grupo": grupo.nome if grupo else None,
                "novo_nome": novo_nome.strip(),
            },
            executar=executar,
            aviso=(
                "NADA foi alterado. Mostre esta prévia ao usuário e peça confirmação "
                "explícita. O novo nome vale para todos os membros do grupo."
            ),
            consulta="ver_grupo(turma, atualizar=true)",
            cache_prefixo="grupo:",
            chave="alterado",
            recusa="O SIGAA não alterou o nome do grupo",
        )


@ferramenta(SOMENTE_LEITURA)
async def perfil_turma(turma: str, atualizar: bool = False) -> Any:
    """Seu perfil na turma virtual (Turma > Gerenciar Perfil), sem alterar nada.

    Retorna o texto atual do perfil (vazio se nunca cadastrado), se já foi cadastrado e os
    campos que podem ser editados com atualizar_perfil_turma (só o texto do perfil; foto e
    Lattes não são editados nesta página).

    Args:
        turma: código (ex.: DIN00059) ou nome da turma do semestre atual.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    return await cached(
        chave_turma("perfil_turma", turma), lambda: dados_perfil(get_client(), turma), atualizar
    )


@ferramenta(ESCRITA)
async def atualizar_perfil_turma(
    turma: str, perfil: str, confirmar: bool = False, token_confirmacao: str | None = None
) -> Any:
    """Cadastra ou substitui o texto do seu perfil na turma (Turma > Gerenciar Perfil)
    (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é alterado: devolve uma prévia (perfil atual, novo texto), os
    problemas encontrados e um token_confirmacao. Mostre a prévia ao usuário e só chame de
    novo com os mesmos parâmetros, confirmar=true e esse token após confirmação explícita. O texto novo SUBSTITUI o atual por inteiro e fica visível
    para docentes e colegas da turma. Parágrafos separados por linha em branco são mantidos.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma do semestre atual.
        perfil: texto completo do perfil (texto simples; obrigatório).
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido na prévia (obrigatório para confirmar).
    """
    async with get_client().navegar() as nav:
        pagina = await _abrir(nav, turma, "Gerenciar Perfil")
        form = parse_formulario_perfil(pagina.text)
        previa: dict[str, Any] = {
            "turma": turma,
            "ja_cadastrado": form.ja_cadastrado if form else None,
            "perfil_atual": (_html_para_texto(form.perfil_html) or None) if form else None,
            "perfil_novo": perfil.strip(),
            "substitui_perfil_atual": bool(form and form.perfil_html.strip()),
        }
        if form is None:
            previa["mensagens_sigaa"] = extract_messages(pagina.text)

        async def executar() -> dict[str, Any]:
            assert form is not None
            resp = await nav.enviar(montar_perfil(pagina, form, texto_para_html(perfil)))
            return resultado_operacao(resp.text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas_perfil(form, perfil),
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={"turma": turma, "perfil": perfil.strip()},
            executar=executar,
            aviso=(
                "NADA foi alterado. Mostre esta prévia ao usuário e peça confirmação "
                "explícita. O texto novo substitui o perfil atual e fica visível para a turma."
            ),
            consulta="perfil_turma(turma, atualizar=true)",
            cache_prefixo="perfil_turma:",
            chave="atualizado",
            recusa="O SIGAA recusou o perfil",
        )
