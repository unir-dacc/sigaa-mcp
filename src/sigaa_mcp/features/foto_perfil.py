"""Foto do perfil do SIGAA: consultar o formulário e trocar a foto (AÇÃO DE ESCRITA).

Origem: cabeçalho do portal do discente (menu da foto > "Alterar"), que é um GET para
``/sigaa/portais/discente/perfil.jsf`` ("Editar Perfil"). O formulário é multipart e grava o
perfil inteiro (foto, descrição pessoal, áreas de interesse, Lattes e assinatura); para gravar,
o SIGAA exige confirmar **data de nascimento** e **senha** ("Confirme Seus Dados").

A data de nascimento é informada pelo usuário; a senha é a mesma do login, lida da
configuração do servidor (``SIGAA_SENHA``) e nunca exibida. Mapeamento em
``docs/features/foto_perfil.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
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
    erro,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, extract_messages, resultado_operacao, soup_of

PERFIL_URL = "/sigaa/portais/discente/perfil.jsf"
#: Formatos aceitos pelo sigaa-mcp (o formulário do SIGAA não declara ``accept``).
FORMATOS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}
MIME = {"JPEG": "image/jpeg", "PNG": "image/png"}
#: Limite local de segurança (o formulário do SIGAA não declara limite de tamanho).
TAMANHO_MAXIMO_LOCAL = 5 * 1024 * 1024

_DIMENSAO_RE = re.compile(r"menores que\s*(\d+)\s*x\s*(\d+)", re.IGNORECASE)
_TAMANHO_RE = re.compile(
    r"(?:tamanho m[áa]ximo|m[áa]ximo de|at[ée])\s*(?:de\s*)?([\d.,]+)\s*(KB|MB|GB|bytes)",
    re.IGNORECASE,
)
_UNIDADES = {"BYTES": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}
_SEM_FOTO_RE = re.compile(r"no_picture|avatar_no_picture|sem_foto", re.IGNORECASE)
_BOTAO_GRAVAR_RE = re.compile(r"gravar|salvar|alterar", re.IGNORECASE)
_DATA_BR_RE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATA_ISO_RE = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")


# --------------------------------------------------------------------------- modelos


@dataclass
class FormularioFoto:
    """Formulário "Editar Perfil" (multipart), com o que ele declara sobre a foto."""

    form_id: str
    action: str
    campo_arquivo: str
    campo_data_nascimento: str | None
    campo_senha: str | None
    botao_gravar: tuple[str, str] | None
    radio_arquivo: tuple[str, str] | None  # (nome, valor) da opção "Enviando um arquivo"
    tem_foto: bool | None
    formatos_declarados: list[str] | None  # atributo ``accept`` do campo de arquivo
    tamanho_maximo: int | None  # bytes, se o formulário disser
    dimensao_minima_recomendada: tuple[int, int] | None  # "menores que 70x70 ... desfocadas"
    dimensao_exibicao: tuple[int, int] | None  # largura x altura da foto no perfil
    confirmacao_exigida: list[str] = field(default_factory=list)  # rótulos de "Confirme..."
    visibilidade: str | None = None  # texto do SIGAA sobre quem vê a foto


# --------------------------------------------------------------------------- parsers (puros)


def _inteiro(v: Any) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _rotulo(inp: Tag) -> str:
    """Rótulo de um campo: ``title``, ``<label for>`` ou o ``th`` da mesma linha."""
    if t := (inp.get("title") or "").strip():
        return clean(t)
    tr = inp.find_parent("tr")
    th = tr.find("th") if tr is not None else None
    return clean(th.get_text(" ")).rstrip(": ").strip() if th is not None else ""


def parse_formulario_foto(html: str) -> FormularioFoto:
    """Formulário "Editar Perfil" com o campo de arquivo da foto; ``SigaaError`` se ausente."""
    soup = soup_of(html)
    for inp in soup.find_all("input", attrs={"type": "file"}):
        form = inp.find_parent("form")
        if form is None or "multipart" not in (form.get("enctype") or "").lower():
            continue
        if "foto" not in f"{inp.get('name')} {inp.get('id')}".casefold():
            continue
        senha = form.find("input", attrs={"type": "password"})
        data = next(
            (
                i
                for i in form.find_all("input")
                if (i.get("type") or "text").lower() == "text"
                and "nascimento" in _rotulo(i).casefold()
            ),
            None,
        )
        botao = next(
            (
                b
                for b in form.find_all("input", attrs={"type": "submit"})
                if b.get("name") and _BOTAO_GRAVAR_RE.search(b.get("value") or "")
            ),
            None,
        )
        radio = next(
            (
                r
                for r in form.find_all("input", attrs={"type": "radio"})
                if "arquivo" in (r.get("id") or "").casefold()
            ),
            None,
        )
        img = form.find("img", id=re.compile("foto", re.IGNORECASE)) or form.find(
            "img", class_=re.compile("foto", re.IGNORECASE)
        )
        tem_foto = None if img is None else not _SEM_FOTO_RE.search(img.get("src") or "")
        texto = clean(form.get_text(" "))
        dim_min = None
        if m := _DIMENSAO_RE.search(texto):
            dim_min = (int(m.group(1)), int(m.group(2)))
        tamanho = None
        if m := _TAMANHO_RE.search(texto):
            num = float(m.group(1).replace(".", "").replace(",", "."))
            tamanho = int(num * _UNIDADES[m.group(2).upper()])
        larg, alt = (_inteiro(img.get("width")), _inteiro(img.get("height"))) if img else (0, 0)
        accept = (inp.get("accept") or "").strip()
        formatos = [
            f.strip().lower().lstrip(".").removeprefix("image/")
            for f in accept.split(",")
            if f.strip()
        ] or None
        confirmacao = []
        caixa = form.select_one("table.confirmacao") or (
            senha.find_parent("table") if senha else None
        )
        if caixa is not None:
            confirmacao = [
                t for th in caixa.find_all("th") if (t := clean(th.get_text(" ")).rstrip(": "))
            ]
        desc = soup.select_one("div.descricaoOperacao")
        visibilidade = None
        if desc is not None:
            frases = [clean(p.get_text(" ")) for p in desc.find_all("p")]
            visibilidade = " ".join(f for f in frases if f and not f.endswith(",")) or None
        return FormularioFoto(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            campo_arquivo=inp["name"],
            campo_data_nascimento=data.get("name") if data is not None else None,
            campo_senha=senha.get("name") if senha is not None else None,
            botao_gravar=(botao["name"], botao.get("value", "")) if botao is not None else None,
            radio_arquivo=(radio["name"], radio.get("value") or "on") if radio else None,
            tem_foto=tem_foto,
            formatos_declarados=formatos,
            tamanho_maximo=tamanho,
            dimensao_minima_recomendada=dim_min,
            dimensao_exibicao=(larg, alt) if larg and alt else None,
            confirmacao_exigida=confirmacao,
            visibilidade=visibilidade,
        )
    msgs = extract_messages(soup)
    raise SigaaError(
        "Formulário de alteração da foto do perfil não encontrado"
        + (f": {' '.join(msgs)}" if msgs else " (o layout do SIGAA mudou?).")
    )


def info_imagem(conteudo: bytes) -> dict[str, Any]:
    """Formato real (pelos bytes iniciais) e dimensões de uma imagem PNG ou JPEG.

    ``{"formato": "PNG"|"JPEG"|None, "largura": int|None, "altura": int|None}``. Lê só o
    cabeçalho (sem dependências externas).
    """
    out: dict[str, Any] = {"formato": None, "largura": None, "altura": None}
    if conteudo.startswith(b"\x89PNG\r\n\x1a\n"):
        out["formato"] = "PNG"
        if len(conteudo) >= 24 and conteudo[12:16] == b"IHDR":
            out["largura"] = int.from_bytes(conteudo[16:20], "big")
            out["altura"] = int.from_bytes(conteudo[20:24], "big")
        return out
    if conteudo.startswith(b"\xff\xd8"):
        out["formato"] = "JPEG"
        i = 2
        n = len(conteudo)
        while i + 4 <= n:
            if conteudo[i] != 0xFF:
                i += 1
                continue
            marcador = conteudo[i + 1]
            if marcador == 0xFF:  # preenchimento
                i += 1
                continue
            if marcador in (0xD8, 0x01) or 0xD0 <= marcador <= 0xD7:
                i += 2
                continue
            tamanho = int.from_bytes(conteudo[i + 2 : i + 4], "big")
            # SOF0..SOF15, exceto DHT (C4), JPG (C8) e DAC (CC)
            if 0xC0 <= marcador <= 0xCF and marcador not in (0xC4, 0xC8, 0xCC):
                if i + 9 <= n:
                    out["altura"] = int.from_bytes(conteudo[i + 5 : i + 7], "big")
                    out["largura"] = int.from_bytes(conteudo[i + 7 : i + 9], "big")
                return out
            if marcador == 0xDA or tamanho < 2:  # início dos dados sem SOF: desiste
                return out
            i += 2 + tamanho
    return out


def normalizar_data(texto: str | None) -> str | None:
    """'dd/mm/aaaa' ou 'aaaa-mm-dd' -> 'dd/mm/aaaa' (data válida); senão ``None``."""
    if not texto:
        return None
    if m := _DATA_BR_RE.match(texto):
        d, mes, a = m.groups()
    elif m := _DATA_ISO_RE.match(texto):
        a, mes, d = m.groups()
    else:
        return None
    try:
        return datetime(int(a), int(mes), int(d)).strftime("%d/%m/%Y")
    except ValueError:
        return None


def tamanho_legivel(n: float) -> str:
    for un in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{int(n)} {un}" if un == "bytes" else f"{n:.1f} {un}"
        n /= 1024
    return str(n)


def _texto_textarea(ta: Tag) -> str:
    """Valor de um ``<textarea>`` como o navegador envia (sem a 1ª quebra de linha)."""
    t = ta.get_text()
    if t.startswith("\r\n"):
        return t[2:]
    return t.removeprefix("\n")


def campos_envio(form: Tag, f: FormularioFoto, data_nascimento: str, senha: str) -> dict[str, str]:
    """Campos de texto do POST "Gravar perfil": os valores atuais do perfil (reenviados sem
    alteração) + opção "arquivo", confirmação (data de nascimento e senha) e o botão."""
    data = jsf.form_fields(form)
    for ta in form.find_all("textarea"):
        if ta.get("name"):
            data[ta["name"]] = _texto_textarea(ta)
    if f.radio_arquivo:
        data[f.radio_arquivo[0]] = f.radio_arquivo[1]
    if f.campo_data_nascimento:
        data[f.campo_data_nascimento] = data_nascimento
    if f.campo_senha:
        data[f.campo_senha] = senha
    if f.botao_gravar:
        data[f.botao_gravar[0]] = f.botao_gravar[1]
    return data


def problemas_foto(
    f: FormularioFoto, nome: str, conteudo: bytes, img: dict[str, Any], data_nascimento: str | None
) -> tuple[list[str], list[str]]:
    """(problemas que impedem o envio, avisos que não impedem)."""
    probs: list[str] = []
    avisos: list[str] = []
    ext = Path(nome).suffix.lower().lstrip(".")
    aceitos = f.formatos_declarados or sorted(FORMATOS)
    if ext not in FORMATOS or (f.formatos_declarados and ext not in f.formatos_declarados):
        probs.append(f"Extensão '.{ext}' não aceita; use: {', '.join(aceitos)}.")
    if not conteudo:
        probs.append("O arquivo está vazio.")
    elif img["formato"] is None:
        probs.append("O conteúdo do arquivo não é uma imagem PNG ou JPEG válida.")
    elif ext in FORMATOS and FORMATOS[ext] != img["formato"]:
        probs.append(
            f"O arquivo tem extensão .{ext}, mas o conteúdo é {img['formato']}; "
            "renomeie com a extensão correta."
        )
    limite = f.tamanho_maximo or TAMANHO_MAXIMO_LOCAL
    if len(conteudo) > limite:
        origem = "do SIGAA" if f.tamanho_maximo else "de segurança do sigaa-mcp"
        probs.append(
            f"Arquivo de {tamanho_legivel(len(conteudo))} excede o limite {origem} "
            f"({tamanho_legivel(limite)})."
        )
    if f.campo_senha or f.campo_data_nascimento:
        if not data_nascimento:
            probs.append(
                "O SIGAA exige confirmar a data de nascimento para gravar o perfil: informe "
                "data_nascimento (dd/mm/aaaa)."
            )
        elif normalizar_data(data_nascimento) is None:
            probs.append("data_nascimento inválida; use dd/mm/aaaa.")
    if f.botao_gravar is None:
        probs.append("Botão 'Gravar perfil' não encontrado no formulário (o SIGAA mudou?).")
    if f.dimensao_minima_recomendada and img["largura"] and img["altura"]:
        lmin, amin = f.dimensao_minima_recomendada
        if img["largura"] < lmin or img["altura"] < amin:
            avisos.append(
                f"Imagem de {img['largura']}x{img['altura']}: o SIGAA avisa que imagens "
                f"menores que {lmin}x{amin} podem ficar desfocadas."
            )
    if f.dimensao_exibicao and img["largura"] and img["altura"]:
        le, ae = f.dimensao_exibicao
        if abs(img["largura"] / img["altura"] - le / ae) > 0.25:
            avisos.append(
                f"O SIGAA exibe a foto em {le}x{ae} (retrato); imagens com outra proporção "
                "podem aparecer distorcidas."
            )
    return probs, avisos


# --------------------------------------------------------------------------- navegação


async def _abrir_perfil(nav: Navegador) -> httpx.Response:
    return await nav.get(PERFIL_URL)


def _senha_configurada(nav: Navegador) -> str:
    """Senha do login (``SIGAA_SENHA``), exigida pelo SIGAA para gravar o perfil.

    O núcleo não expõe a senha; lida do cliente da sessão. Nunca vai para prévia/log."""
    cliente = getattr(nav, "_c", None)
    return str(getattr(cliente, "_senha", "") or "")


def _dimensao(par: tuple[int, int] | None) -> str | None:
    return f"{par[0]}x{par[1]}" if par else None


def resumo_formulario(f: FormularioFoto, html: str | BeautifulSoup) -> dict[str, Any]:
    limite = f.tamanho_maximo
    return {
        "tem_foto": f.tem_foto,
        "formatos_aceitos": f.formatos_declarados or sorted(FORMATOS),
        "formatos_declarados_pelo_sigaa": f.formatos_declarados,
        "tamanho_maximo": tamanho_legivel(limite) if limite else None,
        "tamanho_maximo_local": tamanho_legivel(TAMANHO_MAXIMO_LOCAL),
        "dimensao_minima_recomendada": _dimensao(f.dimensao_minima_recomendada),
        "dimensao_exibicao": _dimensao(f.dimensao_exibicao),
        "confirmacao_exigida": f.confirmacao_exigida,
        "visibilidade": f.visibilidade,
        "mensagens": extract_messages(html),
    }


# --------------------------------------------------------------------------- ferramentas MCP


@ferramenta(SOMENTE_LEITURA)
async def foto_perfil(atualizar: bool = False) -> Any:
    """Situação da foto do perfil do SIGAA e o que o formulário de troca aceita.

    Origem: cabeçalho do portal do discente > foto > "Alterar" (página "Editar Perfil").
    Devolve: tem_foto (se já há foto), formatos_aceitos (jpg/png), tamanho_maximo declarado
    pelo SIGAA (null se não declara) e o limite local, dimensao_minima_recomendada (o SIGAA
    avisa que imagens menores ficam desfocadas), dimensao_exibicao, confirmacao_exigida
    (dados que o SIGAA pede para gravar: data de nascimento e senha) e visibilidade (aviso do
    SIGAA: a foto aparece para professores e colegas). Não altera nada.

    Args:
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """

    async def f() -> dict[str, Any]:
        async with get_client().navegar() as nav:
            pagina = await _abrir_perfil(nav)
        return resumo_formulario(parse_formulario_foto(pagina.text), pagina.text)

    return await cached("foto_perfil:", f, atualizar)


@ferramenta(ESCRITA)
async def alterar_foto(
    arquivo: str, data_nascimento: str | None = None, confirmar: bool = False
) -> Any:
    """Troca a foto do perfil do SIGAA por uma imagem local JPG ou PNG (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é alterado: devolve uma prévia (arquivo, tamanho, formato,
    dimensões, se substitui uma foto existente, problemas e avisos). A foto fica visível para
    professores e colegas no SIGAA (turmas virtuais). Mostre a prévia ao usuário e só chame
    de novo com confirmar=true depois que ele confirmar explicitamente. Nunca confirme por
    conta própria.

    O SIGAA exige confirmar a data de nascimento e a senha para gravar o perfil: a data vem
    do usuário (data_nascimento) e a senha é a do login, já configurada no servidor (nunca é
    pedida nem exibida). Os demais campos do perfil (descrição, áreas de interesse, Lattes,
    assinatura) são reenviados sem alteração.

    Args:
        arquivo: caminho da imagem local (.jpg, .jpeg ou .png).
        data_nascimento: data de nascimento do estudante (dd/mm/aaaa), exigida pelo SIGAA
            para confirmar a alteração. Pode ficar vazia na prévia.
        confirmar: true somente após confirmação explícita do usuário.
    """
    caminho = Path(arquivo).expanduser()
    if not caminho.is_file():
        return erro(f"Arquivo não encontrado: {caminho}")
    conteudo = caminho.read_bytes()
    img = info_imagem(conteudo)
    async with get_client().navegar() as nav:
        pagina = await _abrir_perfil(nav)
        f = parse_formulario_foto(pagina.text)
        problemas, avisos = problemas_foto(f, caminho.name, conteudo, img, data_nascimento)
        senha = _senha_configurada(nav)
        if f.campo_senha and not senha:
            problemas.append("Senha do SIGAA não configurada no servidor (SIGAA_SENHA).")
        dims = f"{img['largura']}x{img['altura']}" if img["largura"] and img["altura"] else None
        previa: dict[str, Any] = {
            "arquivo": caminho.name,
            "caminho": str(caminho),
            "tamanho": tamanho_legivel(len(conteudo)),
            "tamanho_bytes": len(conteudo),
            "formato": img["formato"],
            "dimensoes": dims,
            "substitui_foto_atual": f.tem_foto,
            "data_nascimento": "informada" if data_nascimento else "não informada",
            "senha": "a do login, configurada no servidor (não exibida)" if f.campo_senha else None,
            "outros_campos_do_perfil": "reenviados sem alteração",
            "visibilidade": f.visibilidade
            or "A foto do perfil aparece para professores e colegas no SIGAA.",
            "avisos": avisos,
        }
        aviso = (
            "NADA foi alterado. A nova foto ficará visível para professores e colegas no "
            "SIGAA. Mostre esta prévia ao usuário e peça confirmação explícita; só então "
            "chame alterar_foto de novo com confirmar=true."
        )
        if f.tem_foto:
            aviso += " A foto atual será substituída."

        async def executar() -> dict[str, Any]:
            form = jsf.find_form(soup_of(pagina.text), f.form_id)
            dados = campos_envio(form, f, normalizar_data(data_nascimento) or "", senha)
            sub = jsf.FormSubmission(url=urljoin(str(pagina.url), f.action), data=dados)
            mime = MIME.get(img["formato"] or "", "application/octet-stream")
            files = {f.campo_arquivo: (caminho.name, conteudo, mime)}
            return resultado_operacao((await nav.enviar(sub, files=files)).text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            executar=executar,
            aviso=aviso,
            cache_prefixo="foto_perfil:",
            chave="alterado",
            recusa="O SIGAA recusou a alteração da foto",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; confira com "
                "foto_perfil(atualizar=true) se a foto foi trocada."
            ),
        )
