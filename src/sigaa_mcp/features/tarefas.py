"""Tarefas da turma virtual (menu Atividades > Tarefas): listar e enviar resposta.

Mapeamento da página em ``docs/features/tarefas.md``. O envio é uma ação de **escrita**:
sem ``confirmar=True`` a ferramenta só devolve uma prévia.
"""

from __future__ import annotations

import copy
import mimetypes
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from sigaa_mcp import jsf
from sigaa_mcp.app import ESCRITA, SOMENTE_LEITURA, cached, erro, get_client, invalidar_cache, mcp
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.models import Link, to_dict
from sigaa_mcp.parsers import clean, clean_multiline, extract_messages, soup_of

#: Horário de Rondônia (UTC-4, sem horário de verão), usado nos prazos do SIGAA da UNIR.
FUSO_SIGAA = timezone(timedelta(hours=-4))

_DATA_HORA_RE = re.compile(
    r"(\d{2}/\d{2}/\d{4})\s*(?:às|as|a)?\s*(\d{1,2})h(\d{1,2})", re.IGNORECASE
)
_TAMANHO_RE = re.compile(r"Tamanho\s+m[áa]ximo\s*:?\s*([\d.,]+)\s*(KB|MB|GB)", re.IGNORECASE)
_EXTENSOES_RE = re.compile(
    r"(?:Extens(?:ões|oes|ão|ao)|Formatos?|Tipos? de arquivo)\s*(?:permitid\w*|aceit\w*)?\s*:"
    r"\s*([A-Za-z0-9.,;/ ]+)",
    re.IGNORECASE,
)
_UNIDADES = {"KB": 1024, "MB": 1024**2, "GB": 1024**3}


# --------------------------------------------------------------------------- modelos


@dataclass
class Tarefa:
    titulo: str
    tipo: str  # "individual" ou "grupo"
    descricao: str | None = None
    inicio: str | None = None  # "dd/mm/aaaa hh:mm" (horário de Rondônia)
    fim: str | None = None
    aberta: bool | None = None  # pelo período exibido; o SIGAA confirma ao abrir o envio
    enviada: bool = False  # há resposta enviada (ícone "Visualizar Tarefa Enviada/Corrigida")
    corrigida: bool = False  # ícone "Tarefa Corrigida"
    possui_nota: bool | None = None
    envios: int | None = None  # coluna "Envios" do SIGAA
    anexos: list[Link] = field(default_factory=list)
    nota: str | None = None
    comentario_professor: str | None = None
    resposta: dict[str, str] | None = None  # campos da tela "Resposta enviada"


@dataclass
class FormularioEnvio:
    """Tela "Responder tarefa" (``/sigaa/ava/TarefaTurma/enviarTarefa.jsf``)."""

    form_id: str
    action: str
    campo_arquivo: str
    campo_comentario: str | None
    botao_enviar: tuple[str, str] | None
    tamanho_maximo: int | None = None  # bytes
    extensoes: list[str] | None = None
    periodo: str | None = None


# --------------------------------------------------------------------------- parsers (puros)


def _data_hora(texto: str) -> list[datetime]:
    out = []
    for d, h, m in _DATA_HORA_RE.findall(texto):
        try:
            dia = datetime.strptime(d, "%d/%m/%Y")
        except ValueError:
            continue
        out.append(dia.replace(hour=int(h), minute=int(m), tzinfo=FUSO_SIGAA))
    return out


def _fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%d/%m/%Y %H:%M") if dt else None


def _cabecalho(tabela: Tag) -> list[str]:
    return [clean(th.get_text(" ")) for th in tabela.select("thead th")]


def _iter_tarefas(soup: BeautifulSoup, agora: datetime | None = None) -> list[tuple[Tarefa, Tag]]:
    """Tarefas da página com a linha principal (``<tr>``) de cada uma (para achar os links)."""
    agora = agora or datetime.now(FUSO_SIGAA)
    itens: list[tuple[Tarefa, Tag]] = []
    for tabela in soup.select("table.listing"):
        fs = tabela.find_parent("fieldset")
        legenda = clean(fs.legend.get_text()) if fs and fs.legend else ""
        if "tarefa" not in legenda.casefold():
            continue
        tipo = "grupo" if "grupo" in legenda.casefold() else "individual"
        cab = _cabecalho(tabela)
        corpo = tabela.find("tbody") or tabela
        for tr in corpo.find_all("tr", recursive=False):
            if not tr.find("td", attrs={"rowspan": True}, recursive=False):
                continue  # linha de descrição (vem logo depois da principal)
            tds = tr.find_all("td", recursive=False)
            col = {
                nome: clean(td.get_text(" ")) for nome, td in zip(cab, tds, strict=False) if nome
            }
            titulo = col.get("Título") or clean(tr.select_one("td.first").get_text(" "))
            periodo = next((v for k, v in col.items() if k.startswith("Período")), "")
            datas = _data_hora(periodo)
            inicio = datas[0] if datas else None
            fim = datas[1] if len(datas) > 1 else None
            possui = col.get("Possui Nota")
            envios = col.get("Envios")
            t = Tarefa(
                titulo=titulo,
                tipo=tipo,
                inicio=_fmt(inicio),
                fim=_fmt(fim),
                aberta=(inicio <= agora <= fim) if inicio and fim else None,
                enviada=tr.find("a", title=re.compile(r"^Visualizar", re.IGNORECASE)) is not None,
                corrigida=tr.find("img", src=re.compile(r"accept\.png")) is not None,
                possui_nota=(possui.casefold() == "sim") if possui else None,
                envios=int(envios) if envios and envios.isdigit() else None,
            )
            desc = tr.find_next_sibling("tr")
            if desc is not None and not desc.find("td", attrs={"rowspan": True}):
                cel = copy.copy(desc.find("td"))
                for a in cel.find_all("a", href=re.compile(r"verProducao|verArquivo")):
                    t.anexos.append(Link(texto=clean(a.get_text(" ")), url=a.get("href")))
                    a.decompose()
                t.descricao = clean_multiline(cel) or None
            itens.append((t, tr))
    return itens


def parse_tarefas(html: str, agora: datetime | None = None) -> list[Tarefa]:
    """Lista de tarefas (individuais e em grupo) da página Atividades > Tarefas."""
    soup = soup_of(html)
    itens = _iter_tarefas(soup, agora)
    if not itens and not soup.select_one(".empty-listing"):
        legendas = {clean(lg.get_text()) for lg in soup.find_all("legend")}
        if "Tarefas" not in legendas:
            raise SigaaError("Página de tarefas não reconhecida (o layout do SIGAA mudou?).")
    return [t for t, _ in itens]


def parse_resposta(html: str) -> dict[str, str]:
    """Tela "Resposta enviada" (ícone Visualizar Tarefa Enviada/Corrigida): rótulo -> valor."""
    soup = soup_of(html)
    campos: dict[str, str] = {}
    for li in soup.select("ul.form > li"):
        label, campo = li.find("label"), li.select_one(".campo")
        if label is None or campo is None:
            continue
        chave = clean(label.get_text(" ")).rstrip(":").strip()
        if chave and chave not in campos:
            campos[chave] = clean_multiline(campo)
    return campos


def _nota_e_comentario(resposta: dict[str, str]) -> tuple[str | None, str | None]:
    nota = next((v for k, v in resposta.items() if "nota" in k.casefold()), None)
    coment = next(
        (
            v
            for k, v in resposta.items()
            if any(p in k.casefold() for p in ("professor", "correção", "parecer", "docente"))
        ),
        None,
    )
    return nota or None, coment or None


def parse_formulario_envio(html: str) -> FormularioEnvio | None:
    """Formulário multipart de "Responder tarefa"; ``None`` se o SIGAA não o exibiu."""
    soup = soup_of(html)
    for inp in soup.find_all("input", attrs={"type": "file"}):
        form = inp.find_parent("form")
        if form is None or "multipart" not in (form.get("enctype") or "").lower():
            continue
        if form.select_one("fieldset.responderTarefa") is None and "Responder tarefa" not in (
            form.get_text(" ")
        ):
            continue
        ta = form.find("textarea")
        botao = form.find(
            "input", attrs={"type": "submit", "value": re.compile("^Enviar$", re.IGNORECASE)}
        )
        # limites ficam na dica ao lado do campo (não no enunciado da tarefa)
        texto = clean((inp.find_parent("li") or inp.parent).get_text(" "))
        tamanho = None
        if m := _TAMANHO_RE.search(texto):
            tamanho = int(float(m.group(1).replace(",", ".")) * _UNIDADES[m.group(2).upper()])
        extensoes = None
        if m := _EXTENSOES_RE.search(texto):
            extensoes = [
                e.strip(" .").lower() for e in re.split(r"[,;/ ]+", m.group(1)) if e.strip(" .")
            ] or None
        periodo = None
        for li in form.select("ul.form li"):
            lb = li.find("label")
            if lb and clean(lb.get_text()).startswith("Período"):
                periodo = (
                    clean(li.select_one(".campo").get_text(" "))
                    if li.select_one(".campo")
                    else None
                )
        return FormularioEnvio(
            form_id=form.get("id") or form.get("name"),
            action=form.get("action") or "",
            campo_arquivo=inp["name"],
            campo_comentario=ta.get("name") if ta else None,
            botao_enviar=(botao["name"], botao.get("value", "Enviar")) if botao else None,
            tamanho_maximo=tamanho,
            extensoes=extensoes,
            periodo=periodo,
        )
    return None


def _mensagens(html: str | BeautifulSoup, classe: str) -> list[str]:
    soup = soup_of(html) if isinstance(html, str) else html
    return [t for li in soup.select(f"ul.{classe} li") if (t := clean(li.get_text(" ")))]


def interpretar_resultado_envio(html: str) -> dict[str, Any]:
    """Resultado do POST de envio: ``confirmado`` True (sucesso), False (erro) ou None."""
    soup = soup_of(html)
    erros = _mensagens(soup, "erros")
    msgs = extract_messages(soup)
    if any("sucesso" in m.casefold() for m in msgs):
        return {"confirmado": True, "mensagens": msgs}
    if erros:
        return {"confirmado": False, "mensagens": erros}
    return {"confirmado": None, "mensagens": msgs}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def escolher_tarefa(itens: list[tuple[Tarefa, Tag]], alvo: str) -> tuple[Tarefa, Tag]:
    """Match exato (sem caixa/espaços) ou parcial único pelo título; senão ``SigaaError``."""
    a = _norm(alvo)
    if not a:
        raise SigaaError("Informe o título (ou parte do título) da tarefa.")
    exatos = [i for i in itens if _norm(i[0].titulo) == a]
    candidatos = exatos or [i for i in itens if a in _norm(i[0].titulo)]
    if len(candidatos) == 1:
        return candidatos[0]
    opcoes = "; ".join(f"'{t.titulo}' ({t.tipo})" for t, _ in (candidatos or itens))
    if not candidatos:
        raise SigaaError(
            f"Tarefa '{alvo}' não encontrada. Tarefas da turma: {opcoes or '(nenhuma)'}"
        )
    raise SigaaError(f"Tarefa '{alvo}' é ambígua; especifique uma destas: {opcoes}")


# --------------------------------------------------------------------------- navegação


async def _abrir_lista(nav: Navegador, turma: str) -> httpx.Response:
    pagina = await nav.abrir_turma(turma)
    return await nav.clicar(pagina, "Tarefas")


async def dados_tarefas(client: Any, turma: str) -> dict[str, Any]:
    """Lista de tarefas; abre a tela da resposta só das tarefas corrigidas (nota/comentário)."""
    async with client.navegar() as nav:
        lista = await _abrir_lista(nav, turma)
        soup = soup_of(lista.text)
        parse_tarefas(lista.text)  # valida o layout
        itens = _iter_tarefas(soup)
        for t, tr in itens:
            if not t.corrigida:
                continue
            link = tr.find("a", title=re.compile(r"^Visualizar", re.IGNORECASE))
            if link is None:
                continue
            t.resposta = parse_resposta((await nav.clicar_link(lista, link)).text) or None
            if t.resposta:
                t.nota, t.comentario_professor = _nota_e_comentario(t.resposta)
    return {
        "turma": turma,
        "tarefas": to_dict([t for t, _ in itens]),
        "mensagens": extract_messages(soup),
    }


def _montar_envio(
    pagina: httpx.Response, form: FormularioEnvio, comentario: str | None
) -> jsf.FormSubmission:
    tag = jsf.find_form(soup_of(pagina.text), form.form_id)
    data = jsf.form_fields(tag)
    if form.campo_comentario:
        data[form.campo_comentario] = comentario or ""
    if form.botao_enviar:
        data[form.botao_enviar[0]] = form.botao_enviar[1]
    return jsf.FormSubmission(url=urljoin(str(pagina.url), form.action), data=data)


def _tamanho_legivel(n: int) -> str:
    for un in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{n} {un}" if un == "bytes" else f"{n:.1f} {un}"
        n /= 1024
    return str(n)


def _problemas(previa: dict[str, Any], form: FormularioEnvio | None, caminho: Path) -> list[str]:
    probs = []
    if form is None:
        msg = "; ".join(previa.get("mensagens_sigaa") or []) or "formulário de envio indisponível"
        probs.append(f"A tarefa não está aberta para envio no SIGAA: {msg}")
        return probs
    tam = caminho.stat().st_size
    if tam == 0:
        probs.append("O arquivo está vazio.")
    if form.tamanho_maximo and tam > form.tamanho_maximo:
        probs.append(
            f"Arquivo de {_tamanho_legivel(tam)} excede o limite do SIGAA "
            f"({_tamanho_legivel(form.tamanho_maximo)})."
        )
    if form.extensoes and caminho.suffix.lower().lstrip(".") not in form.extensoes:
        probs.append(f"Extensão não aceita; o SIGAA permite: {', '.join(form.extensoes)}.")
    return probs


# --------------------------------------------------------------------------- ferramentas MCP


@mcp.tool(annotations=SOMENTE_LEITURA)
async def listar_tarefas(turma: str, atualizar: bool = False) -> Any:
    """Tarefas da turma virtual (menu Atividades > Tarefas do SIGAA).

    Para cada tarefa: título, tipo (individual/grupo), descrição/enunciado, anexos do
    professor, período de entrega (inicio/fim, horário de Rondônia), se está aberta agora,
    se o estudante já enviou resposta, se foi corrigida e, quando corrigida, nota e
    comentário do professor.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        atualizar: ignora o cache e consulta o SIGAA de novo.
    """
    try:

        async def f():
            return await dados_tarefas(get_client(), turma)

        return await cached(f"tarefas:{turma.casefold()}", f, atualizar)
    except SigaaError as e:
        return erro(e)


@mcp.tool(annotations=ESCRITA)
async def enviar_tarefa(
    turma: str,
    tarefa: str,
    arquivo: str,
    comentario: str | None = None,
    confirmar: bool = False,
) -> Any:
    """Envia um arquivo local como resposta de uma tarefa da turma virtual (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (turma, tarefa, prazo, se está
    aberta, se já há envio anterior que será substituído, nome/tamanho do arquivo e
    problemas encontrados). Você DEVE mostrar essa prévia ao usuário e só chamar de novo com
    confirmar=true depois que ele confirmar explicitamente o envio. Nunca confirme por conta
    própria. Com confirmar=true, valida (arquivo, prazo, limite de tamanho), envia e
    devolve a mensagem do SIGAA.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        tarefa: título da tarefa (exato ou trecho único; veja listar_tarefas).
        arquivo: caminho do arquivo local a enviar.
        comentario: comentário opcional visível ao professor.
        confirmar: true somente após confirmação explícita do usuário.
    """
    try:
        caminho = Path(arquivo).expanduser()
        if not caminho.is_file():
            return {"erro": f"Arquivo não encontrado: {caminho}"}
        tamanho = caminho.stat().st_size
        async with get_client().navegar() as nav:
            lista = await _abrir_lista(nav, turma)
            t, tr = escolher_tarefa(_iter_tarefas(soup_of(lista.text)), tarefa)
            link = tr.find("a", title=re.compile(r"^Enviar", re.IGNORECASE))
            if link is None:
                raise SigaaError(f"A tarefa '{t.titulo}' não tem opção de envio no SIGAA.")
            pagina = await nav.clicar_link(lista, link)
            form = parse_formulario_envio(pagina.text)
            previa: dict[str, Any] = {
                "turma": turma,
                "tarefa": t.titulo,
                "tipo": t.tipo,
                "inicio": t.inicio,
                "fim": t.fim,
                "aberta": form is not None,
                "ja_enviada": t.enviada,
                "substitui_envio_anterior": t.enviada,
                "arquivo": caminho.name,
                "caminho": str(caminho),
                "tamanho": _tamanho_legivel(tamanho),
                "tamanho_bytes": tamanho,
                "tamanho_maximo": _tamanho_legivel(form.tamanho_maximo)
                if form and form.tamanho_maximo
                else None,
                "comentario": comentario,
            }
            if form is None:
                previa["mensagens_sigaa"] = _mensagens(pagina.text, "erros")
            problemas = _problemas(previa, form, caminho)
            if not confirmar:
                aviso = (
                    "NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
                    "explícita; só então chame enviar_tarefa de novo com confirmar=true."
                )
                if t.enviada:
                    aviso += " Já existe uma resposta enviada: o novo envio a substituirá."
                return {"enviado": False, "previa": previa, "problemas": problemas, "aviso": aviso}
            if problemas:
                return {"erro": " ".join(problemas), "enviado": False, "previa": previa}
            assert form is not None
            sub = _montar_envio(pagina, form, comentario)
            mime = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
            files = {form.campo_arquivo: (caminho.name, caminho.read_bytes(), mime)}
            resp = await nav.enviar(sub, files=files)
        invalidar_cache("tarefas:")
        res = interpretar_resultado_envio(resp.text)
        if res["confirmado"] is False:
            return {
                "erro": "O SIGAA recusou o envio: " + "; ".join(res["mensagens"]),
                "enviado": False,
                "previa": previa,
            }
        out = {"enviado": True, "confirmado_pelo_sigaa": res["confirmado"], "previa": previa}
        out["mensagens"] = res["mensagens"]
        if not res["confirmado"]:
            out["aviso"] = (
                "O SIGAA não exibiu mensagem de sucesso; confira com "
                "listar_tarefas(atualizar=true) se a tarefa aparece como enviada."
            )
        return out
    except SigaaError as e:
        return erro(e)
