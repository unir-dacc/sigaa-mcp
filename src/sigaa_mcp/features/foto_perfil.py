"""Foto do perfil do SIGAA: consultar o formulário e trocar a foto (AÇÃO DE ESCRITA).

Origem: cabeçalho do portal do discente (menu da foto > "Alterar"), que é um GET para
``/sigaa/portais/discente/perfil.jsf`` ("Editar Perfil"). O formulário é multipart e grava o
perfil inteiro (foto, descrição pessoal, áreas de interesse, Lattes e assinatura); para gravar,
o SIGAA exige "Confirme Seus Dados", que **varia a cada carga da página**
(``inputHiddenOpcaoExibir``): 1 = data de nascimento + senha, 2 = só senha, 3 = CPF + senha.

Data de nascimento/CPF vêm do usuário (opcionais); a senha é a mesma do login, lida da
configuração do servidor (``SIGAA_SENHA``) e nunca exibida. Se a variante pedir um dado que o
usuário não informou, a página é recarregada (GET, no máximo ``TENTATIVAS``). Mapeamento em
``docs/features/foto_perfil.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.parsers import clean, extract_messages, resultado_operacao, soup_of
from sigaa_mcp.uploads import preparar_upload

PERFIL_URL = "/sigaa/portais/discente/perfil.jsf"
#: Formatos aceitos pelo sigaa-mcp (o formulário do SIGAA não declara ``accept``).
FORMATOS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}
MIME = {"JPEG": "image/jpeg", "PNG": "image/png"}
#: Limite local de segurança (o formulário do SIGAA não declara limite de tamanho).
TAMANHO_MAXIMO_LOCAL = 5 * 1024 * 1024
#: Cargas (GET) da página para obter uma variante de confirmação que dê para preencher.
TENTATIVAS = 3
#: Tipo de dado de confirmação -> parâmetro da ferramenta (a senha vem do servidor).
PARAMETRO = {"data_nascimento": "data_nascimento (dd/mm/aaaa)", "cpf": "cpf"}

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
class CampoConfirmacao:
    """Campo de "Confirme Seus Dados"."""

    rotulo: str  # ex.: "Data de Nascimento"
    nome: str  # name do input
    tipo: str  # "senha", "data_nascimento", "cpf" ou "outro" (não suportado)


@dataclass
class FormularioFoto:
    """Formulário "Editar Perfil" (multipart), com o que ele declara sobre a foto."""

    form_id: str
    action: str
    campo_arquivo: str
    confirmacao: list[CampoConfirmacao]
    botao_gravar: tuple[str, str] | None
    radio_arquivo: tuple[str, str] | None  # (nome, valor) da opção "Enviando um arquivo"
    tem_foto: bool | None
    formatos_declarados: list[str] | None  # atributo ``accept`` do campo de arquivo
    tamanho_maximo: int | None  # bytes, se o formulário disser
    dimensao_minima_recomendada: tuple[int, int] | None  # "menores que 70x70 ... desfocadas"
    dimensao_exibicao: tuple[int, int] | None  # largura x altura da foto no perfil
    visibilidade: str | None = None  # texto do SIGAA sobre quem vê a foto

    @property
    def confirmacao_exigida(self) -> list[str]:
        """Rótulos pedidos em "Confirme Seus Dados" nesta carga da página."""
        return [c.rotulo for c in self.confirmacao]

    def campo(self, tipo: str) -> str | None:
        return next((c.nome for c in self.confirmacao if c.tipo == tipo), None)


def _tipo_confirmacao(rotulo: str, inp: Tag) -> str:
    r = f"{rotulo} {inp.get('name')} {inp.get('id')}".casefold()
    if (inp.get("type") or "").lower() == "password":
        return "senha"
    if "nascimento" in r:
        return "data_nascimento"
    if "cpf" in r:
        return "cpf"
    return "outro"


def _campos_confirmacao(form: Tag) -> list[CampoConfirmacao]:
    """Linhas (``th`` + ``input`` visível) da caixa "Confirme Seus Dados"."""
    senha = form.find("input", attrs={"type": "password"})
    caixa = form.select_one("table.confirmacao") or (
        senha.find_parent("table") if senha is not None else None
    )
    if caixa is None:
        return []
    out = []
    for tr in caixa.find_all("tr"):
        th = tr.find("th")
        inp = next(
            (
                i
                for i in tr.find_all("input")
                if (i.get("type") or "text").lower() not in ("hidden", "submit", "button")
            ),
            None,
        )
        if th is None or inp is None or not inp.get("name"):
            continue
        rotulo = clean(th.get_text(" ")).rstrip(": ").strip()
        out.append(CampoConfirmacao(rotulo, inp["name"], _tipo_confirmacao(rotulo, inp)))
    return out


# --------------------------------------------------------------------------- parsers (puros)


def _inteiro(v: Any) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def parse_formulario_foto(html: str) -> FormularioFoto:
    """Formulário "Editar Perfil" com o campo de arquivo da foto; ``SigaaError`` se ausente."""
    soup = soup_of(html)
    for inp in soup.find_all("input", attrs={"type": "file"}):
        form = inp.find_parent("form")
        if form is None or "multipart" not in (form.get("enctype") or "").lower():
            continue
        if "foto" not in f"{inp.get('name')} {inp.get('id')}".casefold():
            continue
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
        desc = soup.select_one("div.descricaoOperacao")
        visibilidade = None
        if desc is not None:
            frases = [clean(p.get_text(" ")) for p in desc.find_all("p")]
            visibilidade = " ".join(f for f in frases if f and not f.endswith(",")) or None
        return FormularioFoto(
            form_id=form.get("id") or form.get("name") or "",
            action=form.get("action") or "",
            campo_arquivo=inp["name"],
            confirmacao=_campos_confirmacao(form),
            botao_gravar=(botao["name"], botao.get("value", "")) if botao is not None else None,
            radio_arquivo=(radio["name"], radio.get("value") or "on") if radio else None,
            tem_foto=tem_foto,
            formatos_declarados=formatos,
            tamanho_maximo=tamanho,
            dimensao_minima_recomendada=dim_min,
            dimensao_exibicao=(larg, alt) if larg and alt else None,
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


def normalizar_cpf(texto: str | None) -> str | None:
    """CPF com dígitos verificadores válidos -> '000.000.000-00' (formato do campo do SIGAA,
    ``maxlength=14``); senão ``None``."""
    d = re.sub(r"\D", "", texto or "")
    if len(d) != 11 or d == d[0] * 11:
        return None
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(d[n]):
            return None
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


NORMALIZAR = {"data_nascimento": normalizar_data, "cpf": normalizar_cpf}


def valores_confirmacao(
    f: FormularioFoto, dados: dict[str, str | None], senha: str
) -> tuple[dict[str, str], list[str]]:
    """({name: valor} para "Confirme Seus Dados", problemas). ``dados``: valores informados
    pelo usuário por tipo (``data_nascimento``, ``cpf``); a senha vem do servidor."""
    valores: dict[str, str] = {}
    probs: list[str] = []
    for c in f.confirmacao:
        if c.tipo == "senha":
            if not senha:
                probs.append("Senha do SIGAA não configurada no servidor (SIGAA_SENHA).")
            valores[c.nome] = senha
        elif c.tipo in NORMALIZAR:
            bruto = dados.get(c.tipo)
            valor = NORMALIZAR[c.tipo](bruto)
            if not bruto:
                probs.append(
                    f"O SIGAA pediu '{c.rotulo}' para confirmar a alteração: informe "
                    f"{PARAMETRO[c.tipo]}."
                )
            elif valor is None:
                probs.append(f"{c.tipo} inválido(a); confira o valor informado.")
            else:
                valores[c.nome] = valor
        else:
            probs.append(
                f"O SIGAA pediu '{c.rotulo}' para confirmar, um dado que o sigaa-mcp não sabe "
                "preencher; tente de novo (o SIGAA alterna o dado pedido)."
            )
    return valores, probs


def satisfaz(f: FormularioFoto, dados: dict[str, str | None]) -> bool:
    """A variante de confirmação desta carga pode ser preenchida com os dados informados?"""
    return all(
        c.tipo == "senha" or (c.tipo in NORMALIZAR and dados.get(c.tipo)) for c in f.confirmacao
    )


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


def campos_envio(form: Tag, f: FormularioFoto, confirmacao: dict[str, str]) -> dict[str, str]:
    """Campos de texto do POST "Gravar perfil": os valores atuais do perfil (reenviados sem
    alteração) + opção "arquivo", "Confirme Seus Dados" (``{name: valor}``) e o botão."""
    data = jsf.form_fields(form)
    for ta in form.find_all("textarea"):
        if ta.get("name"):
            data[ta["name"]] = _texto_textarea(ta)
    if f.radio_arquivo:
        data[f.radio_arquivo[0]] = f.radio_arquivo[1]
    data.update(confirmacao)
    if f.botao_gravar:
        data[f.botao_gravar[0]] = f.botao_gravar[1]
    return data


def problemas_foto(
    f: FormularioFoto, nome: str, conteudo: bytes, img: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """(problemas do arquivo/formulário que impedem o envio, avisos que não impedem). A
    confirmação de dados é conferida por ``valores_confirmacao``."""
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


async def _abrir_perfil_preenchivel(
    nav: Navegador, dados: dict[str, str | None]
) -> tuple[httpx.Response, FormularioFoto]:
    """Carrega "Editar Perfil" até a variante de "Confirme Seus Dados" poder ser preenchida
    com os dados informados (no máximo ``TENTATIVAS`` GETs; senão, a última carga)."""
    for _ in range(TENTATIVAS):
        pagina = await _abrir_perfil(nav)
        f = parse_formulario_foto(pagina.text)
        if satisfaz(f, dados):
            break
    return pagina, f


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
    (dados que o SIGAA pediu nesta carga para gravar; ele alterna entre senha, data de
    nascimento + senha e CPF + senha) e visibilidade (aviso do SIGAA: a foto aparece para
    professores e colegas). Não altera nada.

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
    arquivo: str,
    data_nascimento: str | None = None,
    cpf: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Troca a foto do perfil do SIGAA por uma imagem local JPG ou PNG (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é alterado: devolve uma prévia (arquivo, tamanho, formato,
    dimensões, se substitui uma foto existente, dados de confirmação pedidos, problemas e
    avisos). A foto fica visível para professores e colegas no SIGAA (turmas virtuais).
    A prévia traz um token_confirmacao: mostre a prévia ao usuário e só chame de novo com os
    mesmos parâmetros, confirmar=true e esse token depois que ele confirmar explicitamente.
    Nunca confirme por conta própria. Por segurança, arquivos ocultos, de credenciais ou de
    pastas de sistema/configuração não são enviados.

    Para gravar, o SIGAA pede "Confirme Seus Dados" e alterna o dado pedido: só a senha, data
    de nascimento + senha ou CPF + senha. A senha é a do login, já configurada no servidor
    (nunca é pedida nem exibida); data de nascimento e CPF são opcionais e só usados se o
    SIGAA pedir (o servidor recarrega o formulário, no máximo 3 vezes, buscando uma variante
    que dê para preencher). Os demais campos do perfil (descrição, áreas de interesse,
    Lattes, assinatura) são reenviados sem alteração.

    Args:
        arquivo: caminho da imagem local (.jpg, .jpeg ou .png).
        data_nascimento: data de nascimento do estudante (dd/mm/aaaa), se o SIGAA pedir.
        cpf: CPF do estudante (com ou sem pontuação), se o SIGAA pedir.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido na prévia (obrigatório para confirmar).
    """
    up = preparar_upload(arquivo)  # recusa segredos/ocultos; lê e calcula o SHA-256
    caminho, conteudo = up.caminho, up.conteudo
    img = info_imagem(conteudo)
    dados = {"data_nascimento": data_nascimento, "cpf": cpf}
    async with get_client().navegar() as nav:
        pagina, f = await _abrir_perfil_preenchivel(nav, dados)
        problemas, avisos = problemas_foto(f, caminho.name, conteudo, img)
        confirmacao, probs_conf = valores_confirmacao(f, dados, _senha_configurada(nav))
        problemas += probs_conf
        dims = f"{img['largura']}x{img['altura']}" if img["largura"] and img["altura"] else None
        previa: dict[str, Any] = {
            "arquivo": caminho.name,
            "caminho": str(caminho),
            "tamanho": tamanho_legivel(len(conteudo)),
            "tamanho_bytes": len(conteudo),
            "formato": img["formato"],
            "dimensoes": dims,
            "substitui_foto_atual": f.tem_foto,
            # só rótulos/nomes: data de nascimento, CPF e senha nunca são ecoados
            "confirmacao_pedida_pelo_sigaa": f.confirmacao_exigida,
            "dados_informados": [k for k, v in dados.items() if v],
            "senha": "a do login, configurada no servidor (não exibida)"
            if f.campo("senha")
            else None,
            "outros_campos_do_perfil": "reenviados sem alteração",
            "visibilidade": f.visibilidade
            or "A foto do perfil aparece para professores e colegas no SIGAA.",
            "avisos": avisos,
        }
        aviso = (
            "NADA foi alterado. A nova foto ficará visível para professores e colegas no "
            "SIGAA. Mostre esta prévia ao usuário e peça confirmação explícita."
        )
        if f.tem_foto:
            aviso += " A foto atual será substituída."

        async def executar() -> dict[str, Any]:
            form = jsf.find_form(soup_of(pagina.text), f.form_id)
            campos = campos_envio(form, f, confirmacao)
            sub = jsf.FormSubmission(url=urljoin(str(pagina.url), f.action), data=campos)
            mime = MIME.get(img["formato"] or "", "application/octet-stream")
            files = {f.campo_arquivo: (caminho.name, conteudo, mime)}
            return resultado_operacao((await nav.enviar(sub, files=files)).text)

        return await acao_escrita(
            previa=previa,
            problemas=problemas,
            confirmar=confirmar,
            token=token_confirmacao,
            # só entram no HMAC do token; data de nascimento e CPF nunca são devolvidos
            parametros={
                "arquivo": str(caminho),
                "sha256": up.sha256,
                "data_nascimento": normalizar_data(data_nascimento) or data_nascimento,
                "cpf": normalizar_cpf(cpf) or cpf,
            },
            executar=executar,
            aviso=aviso,
            consulta="foto_perfil(atualizar=true)",
            cache_prefixo="foto_perfil:",
            chave="alterado",
            recusa="O SIGAA recusou a alteração da foto",
        )
