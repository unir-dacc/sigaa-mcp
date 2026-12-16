"""Utilitários compartilhados pelos testes e2e (SIGAA real).

Regra: e2e NUNCA executa ação de escrita no SIGAA. Testes de ferramentas de escrita só
exercitam a prévia (``confirmar=False``) e usam ``proibir_envio`` como garantia extra::

    pytestmark = [..., pytest.mark.usefixtures("proibir_envio")]

``proibir_envio`` faz qualquer ``Navegador.enviar`` (submissão de formulário montado, usada
pelas ações de escrita) falhar o teste. Cliques JSF de leitura (``clicar``/``clicar_link``)
continuam funcionando. Consultas que precisem enviar um formulário de busca (somente leitura)
não devem usar este fixture.
"""

from __future__ import annotations

import pytest

from sigaa_mcp.client import Navegador


@pytest.fixture
def proibir_envio(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Faz ``Navegador.enviar`` falhar; devolve a lista de URLs que alguém tentou enviar."""
    tentativas: list[str] = []

    async def proibido(self, sub, files=None, **kwargs):
        tentativas.append(sub.url)
        raise AssertionError(f"e2e nunca pode submeter formulários de escrita: {sub.url}")

    monkeypatch.setattr(Navegador, "enviar", proibido)
    return tentativas
