"""Cliente HTTP do SIGAA: sessão, login e navegação JSF.

Toda a navegação é sequencial (o JSF guarda estado no servidor por sessão), por isso as
operações públicas são protegidas por um ``asyncio.Lock``.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import time
import unicodedata
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlencode, urljoin

import httpx

from . import jsf, parsers
from .erros import LoginError, SigaaError, TurmaNaoEncontrada
from .models import TurmaAnterior

__all__ = [
    "LoginError",
    "Navegador",
    "SigaaClient",
    "SigaaError",
    "TurmaNaoEncontrada",
]

log = logging.getLogger(__name__)

PORTAL_DISCENTE = "/sigaa/portais/discente/beta/discente.jsf"
TURMAS_ANTERIORES = "/sigaa/portais/discente/turmas.jsf"
TELA_LOGIN = "/sigaa/verTelaLogin.do"
USER_AGENT = "sigaa-mcp/0.1 (+https://github.com/unir-dacc/sigaa-mcp)"

SESSAO_EXPIRADA = "Sessão do SIGAA expirou durante a navegação; tente novamente."


def _timeout(timeout: float | None) -> Any:
    return httpx.USE_CLIENT_DEFAULT if timeout is None else timeout


#: Timeout (s) dos POSTs com arquivo (upload): o SIGAA pode demorar a gravar o anexo, e um
#: timeout no meio do envio deixa o resultado incerto (``SIGAA_TIMEOUT_UPLOAD``).
TIMEOUT_UPLOAD = float(os.environ.get("SIGAA_TIMEOUT_UPLOAD", "120"))
#: Timeout (s) das requisições POST feitas durante uma ação de escrita
#: (``app.acao_escrita``), maior que o padrão pelo mesmo motivo (``SIGAA_TIMEOUT_ESCRITA``).
TIMEOUT_ESCRITA = float(os.environ.get("SIGAA_TIMEOUT_ESCRITA", "90"))
#: Verdadeiro enquanto ``app.acao_escrita`` executa a escrita (ajusta o timeout dos POSTs).
EM_ESCRITA: contextvars.ContextVar[bool] = contextvars.ContextVar("em_escrita", default=False)


def timeout_post(timeout: float | None, com_arquivo: bool) -> float | None:
    """Timeout de um POST: o pedido explicitamente; senão o de upload (com arquivo) ou o de
    escrita (dentro de ``acao_escrita``); senão ``None`` (padrão do cliente)."""
    if timeout is not None:
        return timeout
    candidatos = [TIMEOUT_UPLOAD] if com_arquivo else []
    if EM_ESCRITA.get():
        candidatos.append(TIMEOUT_ESCRITA)
    return max(candidatos) if candidatos else None


def eh_html(r: httpx.Response) -> bool:
    """A resposta é uma página HTML? (sem ``content-type``, assume que sim)."""
    ct = r.headers.get("content-type", "").casefold()
    return not ct or "html" in ct


#: Charset em que o SIGAA lê os formulários. As páginas são servidas em ISO-8859-1 e o
#: servidor decodifica os POSTs (inclusive AJAX) assim: em 15/12/2026, "JOÃO" enviado em
#: UTF-8 voltou como "JOÃ\x83O". O navegador envia no charset da página; fazemos o mesmo.
CHARSET_FORM = os.environ.get("SIGAA_CHARSET", "iso-8859-1")


def codificar(valor: str) -> bytes:
    """Texto no charset do SIGAA; caracteres fora dele viram ``&#NNNN;`` (como o navegador)."""
    return str(valor).encode(CHARSET_FORM, errors="xmlcharrefreplace")


#: Valor de campo de formulário: texto ou lista de textos (chave repetida, ex.: checkboxes de
#: múltipla escolha com o mesmo ``name``).
ValorCampo = str | list[str] | tuple[str, ...]


def pares_formulario(data: Mapping[str, ValorCampo]) -> list[tuple[str, str]]:
    """``{"k": "v", "c": ["1", "2"]}`` -> ``[("k", "v"), ("c", "1"), ("c", "2")]``."""
    pares: list[tuple[str, str]] = []
    for k, v in data.items():
        if isinstance(v, list | tuple):
            pares.extend((k, str(x)) for x in v)
        else:
            pares.append((k, v))
    return pares


def corpo_urlencoded(data: Mapping[str, ValorCampo]) -> bytes:
    return urlencode(
        pares_formulario(data), encoding=CHARSET_FORM, errors="xmlcharrefreplace"
    ).encode("ascii")


def _nome_arquivo_ascii(nome: str) -> str:
    """O httpx sempre codifica o nome do arquivo em UTF-8, que o SIGAA leria errado: tira
    os acentos ("Relatório.pdf" -> "Relatorio.pdf")."""
    sem = unicodedata.normalize("NFKD", nome)
    return (
        "".join(c for c in sem if not unicodedata.combining(c))
        .encode("ascii", "replace")
        .decode("ascii")
        .replace("?", "_")
    )


def partes_multipart(
    data: Mapping[str, ValorCampo], files: dict[str, Any]
) -> list[tuple[str, Any]]:
    """Campos de texto (no charset do SIGAA; listas viram chaves repetidas) + arquivos, na
    ordem do formulário."""
    partes: list[tuple[str, Any]] = [(k, (None, codificar(v))) for k, v in pares_formulario(data)]
    for k, v in files.items():
        if isinstance(v, tuple) and v and isinstance(v[0], str):
            v = (_nome_arquivo_ascii(v[0]), *v[1:])
        elif isinstance(v, tuple) and v and v[0] is None and isinstance(v[1], str):
            v = (None, codificar(v[1]), *v[2:])
        partes.append((k, v))
    return partes


class SigaaClient:
    def __init__(
        self,
        usuario: str,
        senha: str,
        base_url: str = "https://sigaa.unir.br",
        intervalo: float = 1.0,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._usuario = usuario
        self._senha = senha
        self._intervalo = intervalo
        self._ultimo_request = 0.0
        self._lock = asyncio.Lock()
        self._logado = False
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"},
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ HTTP básico

    async def _throttle(self) -> None:
        espera = self._intervalo - (time.monotonic() - self._ultimo_request)
        if espera > 0:
            await asyncio.sleep(espera)
        self._ultimo_request = time.monotonic()

    async def _get(self, url: str, timeout: float | None = None) -> httpx.Response:
        await self._throttle()
        log.debug("GET %s", url)
        r = await self._http.get(url, timeout=_timeout(timeout))
        r.raise_for_status()
        return r

    async def _post(
        self,
        url: str,
        data: Mapping[str, ValorCampo],
        files: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        await self._throttle()
        log.debug("POST %s (%d campos, %d arquivos)", url, len(data), len(files or {}))
        timeout = timeout_post(timeout, bool(files))
        if files is None:
            r = await self._http.post(
                url,
                content=corpo_urlencoded(data),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=_timeout(timeout),
            )
        else:
            r = await self._http.post(
                url, files=partes_multipart(data, files), timeout=_timeout(timeout)
            )
        r.raise_for_status()
        return r

    # ------------------------------------------------------------------ login

    async def _login(self) -> None:
        if not self._usuario or not self._senha:
            raise LoginError("Defina SIGAA_USUARIO e SIGAA_SENHA nas variáveis de ambiente.")
        r = await self._get(TELA_LOGIN)
        soup = parsers.soup_of(r.text)
        form = soup.find("form", attrs={"name": "loginForm"})
        if form is None:
            raise LoginError("Formulário de login não encontrado (o SIGAA mudou?).")
        data = jsf.form_fields(form)
        data.update(
            {
                "user.login": self._usuario,
                "user.senha": self._senha,
                "width": "1920",
                "height": "1080",
            }
        )
        action = form.get("action") or "/sigaa/logar.do"
        url = urljoin(str(r.url), action)
        if "dispatch=" not in url:
            url += ("&" if "?" in url else "?") + "dispatch=logOn"
        r = await self._post(url, data)
        if parsers.is_login_page(r.text) or not parsers.is_logged_in(r.text):
            erro = parsers.login_error(r.text)
            if erro:
                raise LoginError(f"Falha no login: {erro}")
            # Algumas contas caem numa tela intermediária (avisos, vínculos). Tentamos o portal.
            portal = await self._get(PORTAL_DISCENTE)
            if not parsers.is_logged_in(portal.text):
                raise LoginError(
                    "Login não confirmado. Verifique usuário/senha ou se há alguma tela "
                    "pendente no SIGAA (termo de uso, questionário, troca de senha)."
                )
        self._logado = True
        log.info("Login no SIGAA realizado")

    async def _ensure_login(self) -> None:
        if not self._logado:
            await self._login()

    @staticmethod
    def _sessao_perdida(r: httpx.Response) -> bool:
        """Tela de login ou "sessão expirou". Só lê o corpo de páginas HTML (um PDF ou
        outro binário nunca é a tela de login, e decodificá-lo seria caro)."""
        if "verTelaLogin" in str(r.url):
            return True
        if not eh_html(r):
            return False
        txt = r.text
        baixo = txt.lower()
        return parsers.is_login_page(txt) or "sessão expirou" in baixo or "sessao expirou" in baixo

    # ------------------------------------------------------------------ navegação

    async def _portal(self) -> httpx.Response:
        """Abre o portal do discente, refazendo login se a sessão caiu."""
        await self._ensure_login()
        r = await self._get(PORTAL_DISCENTE)
        if self._sessao_perdida(r) or not parsers.is_logged_in(r.text):
            self._logado = False
            await self._login()
            r = await self._get(PORTAL_DISCENTE)
        return r

    async def _get_pagina(self, url: str, timeout: float | None = None) -> httpx.Response:
        """GET com login garantido; se a sessão caiu, refaz o login e tenta uma vez mais
        (seguro: um GET não depende do ViewState de páginas anteriores)."""
        await self._ensure_login()
        r = await self._get(url, timeout)
        if self._sessao_perdida(r):
            self._logado = False
            await self._login()
            r = await self._get(url, timeout)
            if self._sessao_perdida(r):
                self._logado = False
                raise SigaaError(SESSAO_EXPIRADA)
        return r

    async def _submit(
        self,
        sub: jsf.FormSubmission,
        files: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        r = await self._post(sub.url, sub.data, files, timeout)
        if self._sessao_perdida(r):
            self._logado = False
            raise SigaaError(SESSAO_EXPIRADA)
        return r

    async def _clicar(
        self, r: httpx.Response, texto: str, *, exact: bool = True, timeout: float | None = None
    ) -> httpx.Response:
        soup = parsers.soup_of(r.text)
        try:
            sub = jsf.submission_for_link(soup, texto, str(r.url), exact=exact)
        except jsf.JsfError as e:
            raise SigaaError(str(e)) from e
        return await self._submit(sub, timeout=timeout)

    async def _clicar_link(
        self, pagina: httpx.Response, link: Any, timeout: float | None = None
    ) -> httpx.Response:
        acao = jsf.parse_jsfcljs(link.get("onclick", ""))
        if acao is None:
            raise SigaaError("Link em formato não suportado (sem jsfcljs).")
        try:
            sub = jsf.build_submission(parsers.soup_of(pagina.text), acao, str(pagina.url))
        except jsf.JsfError as e:
            raise SigaaError(str(e)) from e
        return await self._submit(sub, timeout=timeout)

    @staticmethod
    def _conferir_turma(pagina: httpx.Response, codigo: str | None, periodo: str | None) -> None:
        """Confere no cabeçalho da turma virtual se o SIGAA abriu a turma pedida."""
        cab = parsers.cabecalho_turma_virtual(pagina.text)
        if cab["codigo"] and codigo and cab["codigo"].casefold() != codigo.casefold():
            raise SigaaError(
                f"O SIGAA abriu outra turma ({cab['codigo']}) em vez de {codigo}; tente de novo."
            )
        if cab["periodo"] and periodo and cab["periodo"] != periodo:
            raise SigaaError(
                f"O SIGAA abriu a turma de {cab['periodo']} em vez de {periodo}; tente de novo."
            )

    async def _abrir_turma_anterior(
        self, turma: str, periodo: str | None = None
    ) -> tuple[TurmaAnterior, httpx.Response]:
        """Abre uma turma pela lista "Ver turmas anteriores" (todas as turmas já cursadas,
        inclusive as atuais): GET da lista + POST JSF do link da linha."""
        lista = await self._get_pagina(TURMAS_ANTERIORES)
        linhas = parsers.linhas_turmas_anteriores(lista.text)
        if not linhas:
            parsers.parse_turmas_anteriores(lista.text)  # erro de layout (ou lista vazia)
        alvo, link = parsers.escolher_turma_anterior(linhas, turma, periodo)
        if link is None:
            raise SigaaError(
                f"A turma {alvo.codigo} ({alvo.periodo}) não tem link de acesso à turma virtual."
            )
        pagina = await self._clicar_link(lista, link)
        self._conferir_turma(pagina, alvo.codigo, alvo.periodo)
        return alvo, pagina

    async def _abrir_turma(self, turma: str, periodo: str | None = None) -> httpx.Response:
        """Turma virtual pelo código/nome. Procura primeiro em "Minhas turmas" do portal
        (semestre atual); se não achar, ou se ``periodo`` for de outro semestre, usa a
        lista "Ver turmas anteriores"."""
        per = None
        if periodo and periodo.strip():
            per = parsers.normalizar_periodo(periodo)
            if per is None:
                raise SigaaError(f"Período inválido: '{periodo}'. Use o formato AAAA.S.")
        portal = await self._portal()
        link = parsers.find_turma_link(portal.text, turma)
        if link is not None:
            tr = link.find_parent("tr")
            per_portal = parsers.periodo_da_linha(tr) if tr is not None else None
            if per is None or per_portal == per:
                acao = jsf.parse_jsfcljs(link.get("onclick", ""))
                if acao is None:
                    raise SigaaError("Link da turma em formato não suportado.")
                sub = jsf.build_submission(parsers.soup_of(portal.text), acao, str(portal.url))
                pagina = await self._submit(sub)
                codigo = parsers.clean(tr.find("td").get_text(" ")) if tr and tr.find("td") else ""
                self._conferir_turma(pagina, codigo if codigo else None, per_portal)
                return pagina
        try:
            return (await self._abrir_turma_anterior(turma, per))[1]
        except TurmaNaoEncontrada as e:
            if per is not None:
                raise
            atuais = ", ".join(
                f"{t.codigo} {t.nome}" for t in parsers.parse_turmas_portal(portal.text)
            )
            raise TurmaNaoEncontrada(
                f"Turma '{turma}' não encontrada nas turmas atuais ({atuais or 'nenhuma'}) "
                "nem nas anteriores. Use listar_turmas ou listar_turmas_anteriores para ver "
                "códigos e períodos."
            ) from e

    # ------------------------------------------------------------------ API pública (HTML)

    async def html_portal(self) -> str:
        async with self._lock:
            return (await self._portal()).text

    async def html_relatorio_notas(self) -> str:
        async with self._lock:
            portal = await self._portal()
            return (await self._clicar(portal, "Consultar Minhas Notas")).text

    async def html_turma(self, turma: str, periodo: str | None = None) -> str:
        async with self._lock:
            return (await self._abrir_turma(turma, periodo)).text

    async def html_turma_menu(self, turma: str, item_menu: str, periodo: str | None = None) -> str:
        """Abre a turma virtual e clica num item do menu lateral (ex.: 'Frequência')."""
        async with self._lock:
            pagina = await self._abrir_turma(turma, periodo)
            return (await self._clicar(pagina, item_menu)).text

    # ------------------------------------------------------------------ API para features

    @asynccontextmanager
    async def navegar(self) -> AsyncIterator[Navegador]:
        """Sessão de navegação exclusiva (segura o lock) para fluxos com vários passos.

        Exemplo (em ``features/<nome>.py``)::

            async with client.navegar() as nav:
                pagina = await nav.abrir_turma("DIN00059")
                tarefas = await nav.clicar(pagina, "Tarefas")
        """
        async with self._lock:
            yield Navegador(self)


class Navegador:
    """Passos de navegação JSF reutilizáveis. Obtido via ``SigaaClient.navegar()``.

    Todos os métodos devolvem ``httpx.Response`` (use ``.text`` para o HTML e ``.url`` como
    base para o próximo clique). ``timeout`` (segundos) vale só para aquela requisição
    (padrão: o do cliente, 30 s). Sessão perdida vira ``SigaaError`` (exceto em ``get``,
    que refaz o login e repete).
    """

    def __init__(self, client: SigaaClient) -> None:
        self._c = client

    async def portal(self) -> httpx.Response:
        """Portal do discente (faz login/re-login se preciso)."""
        return await self._c._portal()

    async def abrir_turma(self, turma: str, periodo: str | None = None) -> httpx.Response:
        """Página principal da turma virtual (por código ou nome).

        Sem ``periodo``: turma do semestre atual ("Minhas turmas"); se não estiver lá,
        procura em "Ver turmas anteriores". Com ``periodo`` (ex.: "2025.1"): abre a turma
        daquele período. Confere código/período no cabeçalho da turma aberta.
        """
        return await self._c._abrir_turma(turma, periodo)

    async def abrir_turma_anterior(
        self, turma: str, periodo: str | None = None
    ) -> tuple[TurmaAnterior, httpx.Response]:
        """Abre a turma sempre pela lista "Ver turmas anteriores"; devolve a linha escolhida
        (código, nome, período...) e a página da turma virtual."""
        return await self._c._abrir_turma_anterior(turma, periodo)

    async def clicar(
        self,
        pagina: httpx.Response,
        texto: str,
        *,
        exact: bool = True,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Clica num link JSF (``jsfcljs``) da página pelo texto visível."""
        return await self._c._clicar(pagina, texto, exact=exact, timeout=timeout)

    async def clicar_link(
        self, pagina: httpx.Response, link: Any, *, timeout: float | None = None
    ) -> httpx.Response:
        """Clica num ``<a>`` (Tag do BeautifulSoup) já localizado na página."""
        return await self._c._clicar_link(pagina, link, timeout)

    async def enviar(
        self,
        sub: jsf.FormSubmission,
        files: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Envia um formulário montado (``jsf.build_submission`` / ``jsf.form_fields``).
        ``files`` no formato do httpx: ``{"campo": (nome, bytes, mime)}``."""
        return await self._c._submit(sub, files, timeout)

    async def get(self, url: str, *, timeout: float | None = None) -> httpx.Response:
        """GET relativo à base do SIGAA (ex.: ``/sigaa/portais/discente/turmas.jsf``).
        Garante o login e, se a sessão tiver caído, refaz o login e repete o GET."""
        return await self._c._get_pagina(url, timeout)
