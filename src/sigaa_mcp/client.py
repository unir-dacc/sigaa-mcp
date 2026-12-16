"""Cliente HTTP do SIGAA: sessão, login e navegação JSF.

Toda a navegação é sequencial (o JSF guarda estado no servidor por sessão), por isso as
operações públicas são protegidas por um ``asyncio.Lock``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urljoin

import httpx

from . import jsf, parsers

log = logging.getLogger(__name__)

PORTAL_DISCENTE = "/sigaa/portais/discente/beta/discente.jsf"
TELA_LOGIN = "/sigaa/verTelaLogin.do"
USER_AGENT = "sigaa-mcp/0.1 (+https://github.com/unir-dacc/sigaa-mcp)"


class SigaaError(RuntimeError):
    """Erro de alto nível exibido ao usuário."""


class LoginError(SigaaError):
    pass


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

    async def _get(self, url: str) -> httpx.Response:
        await self._throttle()
        log.debug("GET %s", url)
        r = await self._http.get(url)
        r.raise_for_status()
        return r

    async def _post(
        self, url: str, data: dict[str, str], files: dict[str, Any] | None = None
    ) -> httpx.Response:
        await self._throttle()
        log.debug("POST %s (%d campos, %d arquivos)", url, len(data), len(files or {}))
        r = await self._http.post(url, data=data, files=files)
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
        txt = r.text
        return (
            parsers.is_login_page(txt)
            or "sessão expirou" in txt.lower()
            or "sessao expirou" in txt.lower()
            or "verTelaLogin" in str(r.url)
        )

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

    async def _submit(
        self, sub: jsf.FormSubmission, files: dict[str, Any] | None = None
    ) -> httpx.Response:
        r = await self._post(sub.url, sub.data, files)
        if self._sessao_perdida(r):
            self._logado = False
            raise SigaaError("Sessão do SIGAA expirou durante a navegação; tente novamente.")
        return r

    async def _clicar(self, r: httpx.Response, texto: str, *, exact: bool = True) -> httpx.Response:
        soup = parsers.soup_of(r.text)
        try:
            sub = jsf.submission_for_link(soup, texto, str(r.url), exact=exact)
        except jsf.JsfError as e:
            raise SigaaError(str(e)) from e
        return await self._submit(sub)

    async def _abrir_turma(self, turma: str) -> httpx.Response:
        portal = await self._portal()
        link = parsers.find_turma_link(portal.text, turma)
        if link is None:
            disponiveis = ", ".join(
                f"{t.codigo} {t.nome}" for t in parsers.parse_turmas_portal(portal.text)
            )
            raise SigaaError(
                f"Turma '{turma}' não encontrada (ou ambígua). Turmas atuais: {disponiveis}"
            )
        acao = jsf.parse_jsfcljs(link.get("onclick", ""))
        if acao is None:
            raise SigaaError("Link da turma em formato não suportado.")
        sub = jsf.build_submission(parsers.soup_of(portal.text), acao, str(portal.url))
        return await self._submit(sub)

    # ------------------------------------------------------------------ API pública (HTML)

    async def html_portal(self) -> str:
        async with self._lock:
            return (await self._portal()).text

    async def html_relatorio_notas(self) -> str:
        async with self._lock:
            portal = await self._portal()
            return (await self._clicar(portal, "Consultar Minhas Notas")).text

    async def html_turma(self, turma: str) -> str:
        async with self._lock:
            return (await self._abrir_turma(turma)).text

    async def html_turma_menu(self, turma: str, item_menu: str) -> str:
        """Abre a turma virtual e clica num item do menu lateral (ex.: 'Frequência')."""
        async with self._lock:
            pagina = await self._abrir_turma(turma)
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
    base para o próximo clique).
    """

    def __init__(self, client: SigaaClient) -> None:
        self._c = client

    async def portal(self) -> httpx.Response:
        """Portal do discente (faz login/re-login se preciso)."""
        return await self._c._portal()

    async def abrir_turma(self, turma: str) -> httpx.Response:
        """Página principal da turma virtual (por código ou nome)."""
        return await self._c._abrir_turma(turma)

    async def clicar(
        self, pagina: httpx.Response, texto: str, *, exact: bool = True
    ) -> httpx.Response:
        """Clica num link JSF (``jsfcljs``) da página pelo texto visível."""
        return await self._c._clicar(pagina, texto, exact=exact)

    async def clicar_link(self, pagina: httpx.Response, link: Any) -> httpx.Response:
        """Clica num ``<a>`` (Tag do BeautifulSoup) já localizado na página."""
        acao = jsf.parse_jsfcljs(link.get("onclick", ""))
        if acao is None:
            raise SigaaError("Link em formato não suportado (sem jsfcljs).")
        sub = jsf.build_submission(parsers.soup_of(pagina.text), acao, str(pagina.url))
        return await self._c._submit(sub)

    async def enviar(
        self, sub: jsf.FormSubmission, files: dict[str, Any] | None = None
    ) -> httpx.Response:
        """Envia um formulário montado (``jsf.build_submission`` / ``jsf.form_fields``).
        ``files`` no formato do httpx: ``{"campo": (nome, bytes, mime)}``."""
        return await self._c._submit(sub, files)

    async def get(self, url: str) -> httpx.Response:
        """GET relativo à base do SIGAA (ex.: ``/sigaa/portais/discente/turmas.jsf``)."""
        return await self._c._get(url)
