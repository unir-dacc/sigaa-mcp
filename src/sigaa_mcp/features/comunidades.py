"""Comunidades virtuais (Outros > Ambientes Virtuais): as do estudante e a busca (só
listagem).

Origem (mapeamento em ``docs/features/comunidades.md``):

* "Minhas Comunidades" (``/sigaa/cv/visualizar_comunidades.jsf``): "Todas as Comunidades
  Virtuais que você está associado"; sem comunidades, só o texto explicativo e o atalho
  "Buscar Comunidades Virtuais" (nenhuma tabela nem mensagem);
* "Buscar Comunidades Virtuais" (``/sigaa/cv/buscar_comunidade.jsf``): ``form#formulario``
  (Nome da comunidade, Tipo: TODAS/MODERADA/PÚBLICA/RESTRITO A GRUPO, botão "Buscar") e o
  resultado "Comunidades localizadas" (``table.listagem``: Nome, Tipo, Criada em, Criada por
  + botões-imagem), paginado de 6 em 6 ("Pag. N" + "N Registro(s) Encontrado(s)").

Somente leitura: só a busca (formulário de consulta) e a troca de página são enviadas. Os
botões "Participar", "Solicitar participação", "Visualizar comunidade" e o link "Inativar
Comunidade Virtual" nunca são acionados. "Criada por" (nome de terceiro) não é devolvido.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import SOMENTE_LEITURA, cached, ferramenta, get_client
from sigaa_mcp.client import Navegador, SigaaClient, SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, soup_of

from . import _outros

MENU_MINHAS = "Minhas Comunidades"
MENU_BUSCAR = "Buscar Comunidades Virtuais"
TIPOS = ("TODAS", "MODERADA", "PÚBLICA", "RESTRITO A GRUPO")
_REGISTROS = re.compile(r"(\d+)\s*Registro\(s\)\s*Encontrado", re.IGNORECASE)
_PAGINA = re.compile(r"^Pag\.?\s*(\d+)$", re.IGNORECASE)


@dataclass
class Comunidade:
    nome: str
    tipo: str | None = None
    criada_em: str | None = None


# --------------------------------------------------------------------------- parsers


def parse_comunidades(html: str) -> tuple[list[Comunidade], list[str]]:
    """Comunidades das ``table.listagem`` da página (Minhas Comunidades ou resultado da
    busca), sem a coluna "Criada por", e mensagens do SIGAA."""
    soup = soup_of(html)
    msgs = _outros.mensagens(soup)
    if _outros.eh_portal(soup):
        return [], msgs
    linhas, vazias = _outros.linhas_listagem(soup)
    out = []
    for ln in linhas:
        nome = _outros.atalho(ln.campos, r"^nome", r"^comunidade", r"^titulo")
        if not nome:
            continue
        out.append(
            Comunidade(
                nome=nome,
                tipo=_outros.atalho(ln.campos, r"^tipo"),
                criada_em=_outros.atalho(ln.campos, r"^criad[oa] em", r"^data"),
            )
        )
    return out, msgs + [v for v in vazias if v not in msgs]


def eh_minhas_comunidades(html: str) -> bool:
    """Página "Todas as Comunidades Virtuais que você está associado"?"""
    return "comunidades virtuais que voce" in _outros.norm(_outros.texto_titulo(soup_of(html)))


def paginacao(html: str) -> dict[str, int | None]:
    """``{"pagina", "total_paginas", "total"}`` do resultado da busca ("Pag. N" no
    ``select`` e "N Registro(s) Encontrado(s)")."""
    soup = soup_of(html)
    total = None
    if m := _REGISTROS.search(clean(soup.get_text(" "))):
        total = int(m.group(1))
    sel = _select_pagina(soup)
    if sel is None:
        return {"pagina": 1, "total_paginas": 1 if total else None, "total": total}
    opcoes = sel.find_all("option")
    atual = sel.find("option", selected=True) or (opcoes[0] if opcoes else None)
    m = _PAGINA.match(clean(atual.get_text(" "))) if atual is not None else None
    return {
        "pagina": int(m.group(1)) if m else 1,
        "total_paginas": len(opcoes),
        "total": total,
    }


def _select_pagina(soup: BeautifulSoup | Tag) -> Tag | None:
    for sel in soup.find_all("select"):
        if any(_PAGINA.match(clean(o.get_text(" "))) for o in sel.find_all("option")):
            return sel
    return None


def _form_busca(soup: BeautifulSoup) -> tuple[Tag, str, str | None, str]:
    """Formulário de busca: (form, campo do nome, campo do tipo, botão "Buscar")."""
    for form in soup.find_all("form"):
        nome = form.find("input", id=re.compile(r"nomeComunidade$"))
        botao = form.find("input", attrs={"type": "submit", "value": re.compile("^Buscar$")})
        if nome is not None and botao is not None:
            tipo = next(
                (
                    s
                    for s in form.find_all("select")
                    if {_outros.norm(o.get_text(" ")) for o in s.find_all("option")}
                    >= {"todas", "publica"}
                ),
                None,
            )
            return form, nome["name"], tipo.get("name") if tipo else None, botao["name"]
    raise SigaaError("Formulário de busca de comunidades não encontrado (o layout mudou?).")


def submissao_busca(html: str, url: str, termo: str, tipo: str | None) -> jsf.FormSubmission:
    """POST do botão "Buscar" com o nome e o tipo (valor da opção pelo texto)."""
    soup = soup_of(html)
    form, campo_nome, campo_tipo, botao = _form_busca(soup)
    dados = jsf.form_fields(form)
    dados[campo_nome] = termo
    if tipo and campo_tipo:
        sel = form.find("select", attrs={"name": campo_tipo})
        alvo = _outros.norm(tipo)
        opcao = next(
            (o for o in sel.find_all("option") if _outros.norm(o.get_text(" ")) == alvo), None
        )
        if opcao is None:
            raise SigaaError(f"Tipo '{tipo}' inválido. Use: {', '.join(TIPOS)}.")
        dados[campo_tipo] = opcao.get("value", "")
    dados[botao] = "Buscar"
    return jsf.FormSubmission(url=urljoin(url, form.get("action") or url), data=dados)


def submissao_pagina(html: str, url: str, pagina: int) -> jsf.FormSubmission:
    """POST da troca de página (``select`` "Pag. N" com ``onchange="submit()"``)."""
    soup = soup_of(html)
    sel = _select_pagina(soup)
    if sel is None:
        raise SigaaError("O resultado não tem outras páginas.")
    opcoes = sel.find_all("option")
    if not 1 <= pagina <= len(opcoes):
        raise SigaaError(f"Página {pagina} inexistente: o resultado tem {len(opcoes)} página(s).")
    form = sel.find_parent("form")
    dados = jsf.form_fields(form)  # ignora os botões-imagem (Participar, Visualizar...)
    dados[sel["name"]] = opcoes[pagina - 1].get("value", str(pagina - 1))
    return jsf.FormSubmission(url=urljoin(url, form.get("action") or url), data=dados)


# --------------------------------------------------------------------------- navegação


async def minhas(client: SigaaClient) -> dict[str, Any]:
    async with client.navegar() as nav:
        pagina = await nav.clicar(await nav.portal(), MENU_MINHAS)
    coms, msgs = parse_comunidades(pagina.text)
    if not coms and not msgs and not eh_minhas_comunidades(pagina.text):
        raise SigaaError("Página de comunidades não reconhecida (o layout do SIGAA mudou?).")
    return {
        "total": len(coms),
        "comunidades": to_dict(coms),
        "mensagens": msgs,
        "observacao": (
            "O estudante não está associado a nenhuma comunidade virtual."
            if not coms
            else "Comunidades virtuais às quais o estudante está associado."
        ),
    }


async def _buscar(nav: Navegador, termo: str, tipo: str | None, pagina: int) -> httpx.Response:
    form = await nav.clicar(await nav.portal(), MENU_BUSCAR)
    resp = await nav.enviar(submissao_busca(form.text, str(form.url), termo, tipo))
    if pagina > 1:
        resp = await nav.enviar(submissao_pagina(resp.text, str(resp.url), pagina))
    return resp


async def buscar(
    client: SigaaClient, termo: str, tipo: str | None = None, pagina: int = 1
) -> dict[str, Any]:
    termo = clean(termo)
    if not termo:
        raise SigaaError("Informe um termo (parte do nome da comunidade).")
    if pagina < 1:
        raise SigaaError("A página começa em 1.")
    async with client.navegar() as nav:
        resp = await _buscar(nav, termo, tipo, pagina)
    coms, msgs = parse_comunidades(resp.text)
    pag = paginacao(resp.text) if coms else {"pagina": 1, "total_paginas": 0, "total": 0}
    return {
        "termo": termo,
        "tipo": tipo or "TODAS",
        **pag,
        "comunidades": to_dict(coms),
        "mensagens": msgs,
        "observacao": (
            "Nenhuma comunidade encontrada com esse termo (comunidades privadas não aparecem "
            "na busca)."
            if not coms
            else "O SIGAA mostra 6 comunidades por página; use 'pagina' para ver as demais."
        ),
    }


# --------------------------------------------------------------------------- ferramentas


@ferramenta(SOMENTE_LEITURA)
async def minhas_comunidades(atualizar: bool = False) -> Any:
    """Comunidades virtuais às quais o estudante está associado (Outros > Ambientes
    Virtuais > Minhas Comunidades): nome, tipo e data de criação. Lista vazia = nenhuma.

    Args:
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await minhas(get_client())

    return await cached("comunidades:minhas", f, atualizar)


@ferramenta(SOMENTE_LEITURA)
async def buscar_comunidades(
    termo: str, tipo: str | None = None, pagina: int = 1, atualizar: bool = False
) -> Any:
    """Busca comunidades virtuais pelo nome (Outros > Ambientes Virtuais > Buscar
    Comunidades Virtuais): nome, tipo e data de criação, com o total de registros e de
    páginas (o SIGAA mostra 6 por página). Só lista: não entra em nenhuma comunidade.

    Args:
        termo: parte do nome da comunidade.
        tipo: TODAS (padrão), MODERADA, PÚBLICA ou RESTRITO A GRUPO.
        pagina: página do resultado (1 = primeira).
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return await buscar(get_client(), termo, tipo, pagina)

    chave = f"comunidades:busca:{_outros.norm(termo)}:{_outros.norm(tipo or 'todas')}:{pagina}"
    return await cached(chave, f, atualizar)
