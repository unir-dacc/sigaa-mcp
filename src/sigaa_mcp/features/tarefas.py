"""Tarefas da turma virtual (menu Atividades > Tarefas): listar, enviar resposta e baixar o
arquivo que o próprio estudante enviou.

Mapeamento da página em ``docs/features/tarefas.md``. O envio é uma ação de **escrita**:
sem ``confirmar=True`` a ferramenta só devolve uma prévia.
"""

from __future__ import annotations

import copy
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
    DOWNLOAD_LOCAL,
    ESCRITA,
    SOMENTE_LEITURA,
    acao_escrita,
    cached,
    chave_turma,
    ferramenta,
    get_client,
)
from sigaa_mcp.client import Navegador, SigaaError
from sigaa_mcp.downloads import (
    eh_pagina,
    mime_de,
    nome_arquivo,
    pasta_destino,
    salvar_sem_sobrescrever,
)
from sigaa_mcp.models import Link, to_dict
from sigaa_mcp.parsers import (
    FUSO_SIGAA,
    cabecalho_turma_virtual,
    clean,
    clean_multiline,
    datas_hora,
    extract_messages,
    formatar_data_hora,
    mensagens_por_tipo,
    resultado_operacao,
    soup_of,
)
from sigaa_mcp.uploads import preparar_upload

#: Mantido por compatibilidade: o resultado do envio é interpretado pelo núcleo.
interpretar_resultado_envio = resultado_operacao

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
    arquivo_enviado: str | None = None  # só com listar_tarefas(com_arquivo_enviado=true)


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
        # só linhas desta tabela, sem tabelas aninhadas (``table#tarefas`` envolve tudo)
        for tr in jsf.linhas_internas(tabela):
            if tr.find_parent("table") is not tabela:
                continue
            if not tr.find("td", attrs={"rowspan": True}, recursive=False):
                continue  # linha de descrição (vem logo depois da principal)
            tds = tr.find_all("td", recursive=False)
            col = {
                nome: clean(td.get_text(" ")) for nome, td in zip(cab, tds, strict=False) if nome
            }
            titulo = col.get("Título") or clean(tr.select_one("td.first").get_text(" "))
            periodo = next((v for k, v in col.items() if k.startswith("Período")), "")
            datas = datas_hora(periodo)
            inicio = datas[0] if datas else None
            fim = datas[1] if len(datas) > 1 else None
            possui = col.get("Possui Nota")
            envios = col.get("Envios")
            t = Tarefa(
                titulo=titulo,
                tipo=tipo,
                inicio=formatar_data_hora(inicio),
                fim=formatar_data_hora(fim),
                aberta=(inicio <= agora <= fim) if inicio and fim else None,
                enviada=jsf.find_link_por_titulo(tr, r"^Visualizar") is not None,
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


def parse_envio(html: str) -> dict[str, str | None]:
    """Tela "Resposta enviada": nome e URL do arquivo enviado pelo estudante (link
    ``a[title="Baixar Arquivo Enviado"]`` -> ``/sigaa/verProducao?idProducao=...&key=...``,
    texto = nome do arquivo) e o comentário enviado junto (campo "Comentários")."""
    soup = soup_of(html)
    link = jsf.find_link_por_titulo(soup, r"^Baixar Arquivo Enviado")
    if link is None:  # sem o title: o link do campo "Arquivo"
        for li in soup.select("ul.form > li"):
            label = li.find("label")
            if label and clean(label.get_text(" ")).rstrip(":").strip().casefold() == "arquivo":
                link = li.find("a", href=re.compile(r"verProducao|verArquivo"))
                break
    resposta = parse_resposta(html)
    comentario = next(
        (v for k, v in resposta.items() if k.casefold() in {"comentários", "comentario"}), None
    )
    href = (link.get("href") or "").strip() if link is not None else ""
    return {
        "arquivo": (clean(link.get_text(" ")) or None) if link is not None else None,
        "url": href if href and href != "#" else None,
        "comentario": comentario or None,
    }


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


async def _abrir_lista(nav: Navegador, turma: str, periodo: str | None = None) -> httpx.Response:
    pagina = await nav.abrir_turma(turma, periodo)
    return await nav.clicar(pagina, "Tarefas")


async def dados_tarefas(
    client: Any, turma: str, periodo: str | None = None, com_arquivo_enviado: bool = False
) -> dict[str, Any]:
    """Lista de tarefas; abre a tela da resposta das tarefas corrigidas (nota/comentário) e,
    com ``com_arquivo_enviado``, também das enviadas (nome do arquivo; 1 requisição cada)."""
    async with client.navegar() as nav:
        lista = await _abrir_lista(nav, turma, periodo)
        soup = soup_of(lista.text)
        parse_tarefas(lista.text)  # valida o layout
        itens = _iter_tarefas(soup)  # linhas internas: cada link é o da própria tarefa
        for t, tr in itens:
            if not (t.corrigida or (com_arquivo_enviado and t.enviada)):
                continue
            link = jsf.find_link_por_titulo(tr, r"^Visualizar")
            if link is None:
                continue
            html = (await nav.clicar_link(lista, link)).text
            t.resposta = parse_resposta(html) or None
            if t.resposta:
                t.nota, t.comentario_professor = _nota_e_comentario(t.resposta)
            if com_arquivo_enviado:
                t.arquivo_enviado = parse_envio(html)["arquivo"]
    return {
        "turma": turma,
        "tarefas": to_dict([t for t, _ in itens]),
        "mensagens": extract_messages(soup),
    }


async def baixar_arquivo_enviado(
    client: Any,
    turma: str,
    tarefa: str,
    pasta: str | None = None,
    periodo: str | None = None,
) -> dict[str, Any]:
    """Lista de Tarefas -> "Visualizar Tarefa Enviada/Corrigida" da linha da tarefa ->
    "Baixar Arquivo Enviado" (GET ``/sigaa/verProducao``). Salva sem sobrescrever."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        codigo = cabecalho_turma_virtual(pagina.text)["codigo"] or turma
        lista = await nav.clicar(pagina, "Tarefas")
        itens = _iter_tarefas(soup_of(lista.text))  # só linhas internas (tabelas aninhadas)
        if not itens:
            parse_tarefas(lista.text)  # layout desconhecido => SigaaError
            raise SigaaError(f"A turma {codigo} não tem tarefas.")
        t, tr = escolher_tarefa(itens, tarefa)
        link = jsf.find_link_por_titulo(tr, r"^Visualizar") if t.enviada else None
        if link is None:
            enviadas = "; ".join(f"'{x.titulo}'" for x, _ in itens if x.enviada) or "nenhuma"
            raise SigaaError(
                f"Você não enviou resposta para a tarefa '{t.titulo}'. Tarefas com envio: "
                f"{enviadas}."
            )
        resposta = await nav.clicar_link(lista, link)
        envio = parse_envio(resposta.text)
        if not envio["url"]:
            msgs = extract_messages(resposta.text)
            raise SigaaError(
                f"O SIGAA não mostrou o arquivo enviado na tarefa '{t.titulo}'"
                + (f": {' '.join(msgs)}" if msgs else " (o layout mudou?).")
            )
        arq = await nav.get(envio["url"], timeout=120)
    if eh_pagina(arq):
        msgs = extract_messages(arq.text)
        raise SigaaError(
            "O SIGAA não devolveu o arquivo"
            + (f": {' '.join(msgs)}" if msgs else " (devolveu uma página HTML).")
        )
    destino = pasta_destino(pasta, codigo, "envios")
    caminho = salvar_sem_sobrescrever(destino, nome_arquivo(envio["arquivo"], arq), arq.content)
    return {
        "turma": codigo,
        "tarefa": t.titulo,
        "arquivo": envio["arquivo"] or caminho.name,
        "caminho": str(caminho.resolve()),
        "tamanho": len(arq.content),
        "mime": mime_de(arq),
        "comentario": envio["comentario"],
        "corrigida": t.corrigida,
    }


async def baixar_anexos_tarefa(
    client: Any,
    turma: str,
    tarefa: str,
    indice_anexo: int | None = 0,
    pasta: str | None = None,
    periodo: str | None = None,
) -> dict[str, Any]:
    """Lista de Tarefas -> anexo(s) do professor na descrição da tarefa (GET
    ``/sigaa/verProducao?idArquivo=...&key=...``, que só funciona na sessão autenticada).
    ``indice_anexo=None`` baixa todos. Salva sem sobrescrever."""
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        codigo = cabecalho_turma_virtual(pagina.text)["codigo"] or turma
        lista = await nav.clicar(pagina, "Tarefas")
        itens = _iter_tarefas(soup_of(lista.text))
        if not itens:
            parse_tarefas(lista.text)  # layout desconhecido => SigaaError
            raise SigaaError(f"A turma {codigo} não tem tarefas.")
        t, _ = escolher_tarefa(itens, tarefa)
        if not t.anexos:
            com = "; ".join(f"'{x.titulo}'" for x, _ in itens if x.anexos) or "nenhuma"
            raise SigaaError(
                f"A tarefa '{t.titulo}' não tem anexo do professor. Tarefas com anexo: {com}."
            )
        if indice_anexo is None:
            escolhidos = list(enumerate(t.anexos))
        else:
            if not 0 <= indice_anexo < len(t.anexos):
                raise SigaaError(
                    f"A tarefa '{t.titulo}' tem {len(t.anexos)} anexo(s); use indice_anexo "
                    f"de 0 a {len(t.anexos) - 1} (ou vazio para baixar todos)."
                )
            escolhidos = [(indice_anexo, t.anexos[indice_anexo])]
        baixados = []
        for i, anexo in escolhidos:
            if not anexo.url:
                raise SigaaError(f"O anexo {i} da tarefa '{t.titulo}' não tem link.")
            baixados.append((i, anexo, await nav.get(anexo.url, timeout=120)))
    destino = pasta_destino(pasta, codigo, "tarefas")
    arquivos = []
    for i, anexo, arq in baixados:
        if eh_pagina(arq):
            msgs = extract_messages(arq.text)
            raise SigaaError(
                f"O SIGAA não devolveu o anexo {i} da tarefa '{t.titulo}'"
                + (f": {' '.join(msgs)}" if msgs else " (devolveu uma página HTML).")
            )
        # o texto do link costuma ser genérico ("Baixar arquivo"): o nome vem do
        # Content-Disposition quando houver
        texto = anexo.texto if anexo.texto and "baixar" not in anexo.texto.casefold() else None
        caminho = salvar_sem_sobrescrever(destino, nome_arquivo(texto, arq), arq.content)
        arquivos.append(
            {
                "indice": i,
                "arquivo": caminho.name,
                "caminho": str(caminho.resolve()),
                "tamanho": len(arq.content),
                "mime": mime_de(arq),
            }
        )
    return {
        "turma": codigo,
        "tarefa": t.titulo,
        "total_anexos": len(t.anexos),
        "arquivos": arquivos,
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


@ferramenta(SOMENTE_LEITURA)
async def listar_tarefas(
    turma: str,
    periodo: str | None = None,
    atualizar: bool = False,
    com_arquivo_enviado: bool = False,
) -> Any:
    """Tarefas da turma virtual (menu Atividades > Tarefas do SIGAA).

    Para cada tarefa: título, tipo (individual/grupo), descrição/enunciado, anexos do
    professor, período de entrega (inicio/fim, horário de Rondônia), se está aberta agora,
    se o estudante já enviou resposta, se foi corrigida e, quando corrigida, nota e
    comentário do professor. Para baixar os anexos do professor (enunciado), use
    baixar_anexo_tarefa; para baixar o arquivo enviado, use baixar_envio.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores. Vazio =
            semestre atual (ou a única turma com esse código em "Ver turmas anteriores").
        atualizar: ignora o cache e consulta o SIGAA de novo.
        com_arquivo_enviado: se true, abre a resposta de cada tarefa enviada e preenche
            arquivo_enviado com o nome do arquivo que o estudante enviou. Custa 1 requisição
            ao SIGAA por tarefa enviada (mais lento); use só quando precisar dos nomes.
    """

    async def f():
        return await dados_tarefas(get_client(), turma, periodo, com_arquivo_enviado)

    chave = chave_turma("tarefas", turma, periodo) + (":arquivos" if com_arquivo_enviado else "")
    return await cached(chave, f, atualizar)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_envio(
    turma: str, tarefa: str, pasta: str | None = None, periodo: str | None = None
) -> Any:
    """Baixa para o computador local o arquivo que o PRÓPRIO estudante enviou como resposta
    de uma tarefa (tela "Visualizar Tarefa Enviada/Corrigida" > "Baixar Arquivo Enviado").
    Não altera o SIGAA.

    Devolve turma, tarefa, arquivo (nome no SIGAA), caminho salvo, tamanho em bytes, tipo
    MIME, comentario (o comentário enviado junto, se houver) e corrigida. Nunca
    sobrescreve: se já existir um arquivo com o mesmo nome, salva como 'nome (1).ext'.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        tarefa: título da tarefa (exato ou trecho único; veja listar_tarefas, campo
            enviada=true). Tarefa sem envio gera erro com as tarefas que têm envio.
        pasta: pasta de destino. Padrão: SIGAA_DOWNLOAD_DIR/<código da turma>/envios
            (~/Downloads/sigaa/<código>/envios).
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
    """
    return await baixar_arquivo_enviado(get_client(), turma, tarefa, pasta, periodo)


@ferramenta(DOWNLOAD_LOCAL)
async def baixar_anexo_tarefa(
    turma: str,
    tarefa: str,
    indice_anexo: int | None = 0,
    pasta: str | None = None,
    periodo: str | None = None,
) -> Any:
    """Baixa para o computador local o(s) arquivo(s) que o PROFESSOR anexou a uma tarefa
    (enunciado, lista de exercícios, modelo), os mesmos que listar_tarefas mostra em
    anexos. O link do SIGAA só funciona na sessão autenticada; esta ferramenta usa a sessão
    do servidor. Não altera o SIGAA.

    Devolve turma, tarefa, total_anexos e arquivos (indice, arquivo, caminho, tamanho em
    bytes, mime). Nunca sobrescreve: se já existir, salva como 'nome (1).ext'.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        tarefa: título da tarefa (exato ou trecho único; veja listar_tarefas).
        indice_anexo: posição do anexo em anexos (0 = primeiro). Vazio (null) baixa todos.
        pasta: pasta de destino. Padrão: SIGAA_DOWNLOAD_DIR/<código da turma>/tarefas
            (~/Downloads/sigaa/<código>/tarefas).
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
    """
    return await baixar_anexos_tarefa(get_client(), turma, tarefa, indice_anexo, pasta, periodo)


@ferramenta(ESCRITA)
async def enviar_tarefa(
    turma: str,
    tarefa: str,
    arquivo: str,
    comentario: str | None = None,
    confirmar: bool = False,
    token_confirmacao: str | None = None,
) -> Any:
    """Envia um arquivo local como resposta de uma tarefa da turma virtual (AÇÃO DE ESCRITA).

    Sem confirmar=true NADA é enviado: devolve uma prévia (turma, tarefa, prazo, se está
    aberta, se já há envio anterior que será substituído, nome/tamanho do arquivo e
    problemas encontrados) e um token_confirmacao. Você DEVE mostrar essa prévia ao usuário
    e só chamar de novo com confirmar=true e o token_confirmacao da prévia depois que ele
    confirmar explicitamente o envio. Nunca confirme por conta própria. Com confirmar=true,
    valida (arquivo, prazo, limite de tamanho), envia e devolve a mensagem do SIGAA. Se a
    resposta trouxer resultado_incerto, NÃO repita: confira com listar_tarefas. Por
    segurança, arquivos ocultos, chaves/credenciais e pastas de configuração são recusados.

    Args:
        turma: código (ex.: DIN00059) ou nome da turma.
        tarefa: título da tarefa (exato ou trecho único; veja listar_tarefas).
        arquivo: caminho do arquivo local a enviar.
        comentario: comentário opcional visível ao professor.
        confirmar: true somente após confirmação explícita do usuário.
        token_confirmacao: o token devolvido pela prévia (obrigatório para confirmar).
    """
    upload = preparar_upload(arquivo)
    caminho, tamanho = upload.caminho, upload.tamanho
    async with get_client().navegar() as nav:
        lista = await _abrir_lista(nav, turma)
        t, tr = escolher_tarefa(_iter_tarefas(soup_of(lista.text)), tarefa)
        link = jsf.find_link_por_titulo(tr, r"^Enviar")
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
            previa["mensagens_sigaa"] = mensagens_por_tipo(pagina.text)["erros"]
        aviso = (
            "NADA foi enviado. Mostre esta prévia ao usuário e peça confirmação "
            "explícita; só então chame enviar_tarefa de novo com confirmar=true."
        )
        if t.enviada:
            aviso += " Já existe uma resposta enviada: o novo envio a substituirá."

        async def executar() -> dict[str, Any]:
            assert form is not None  # sem formulário há "problemas" e nada é executado
            sub = _montar_envio(pagina, form, comentario)
            files = {form.campo_arquivo: (upload.nome, upload.conteudo, upload.mime)}
            return resultado_operacao((await nav.enviar(sub, files=files)).text)

        return await acao_escrita(
            previa=previa,
            problemas=_problemas(previa, form, caminho),
            confirmar=confirmar,
            token=token_confirmacao,
            parametros={
                "turma": turma,
                "tarefa": t.titulo,
                "arquivo": str(caminho),
                "sha256": upload.sha256,
                "comentario": comentario,
            },
            executar=executar,
            aviso=aviso,
            consulta="listar_tarefas(atualizar=true)",
            cache_prefixo="tarefas:",
            chave="enviado",
            recusa="O SIGAA recusou o envio",
            sem_confirmacao=(
                "O SIGAA não exibiu mensagem de sucesso; confira com "
                "listar_tarefas(atualizar=true) se a tarefa aparece como enviada."
            ),
        )
