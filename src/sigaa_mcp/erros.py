"""Exceções do sigaa-mcp (módulo sem dependências, para parsers e cliente usarem).

Também exportadas por ``sigaa_mcp.client`` (``from sigaa_mcp.client import SigaaError``).
"""

from __future__ import annotations


class SigaaError(RuntimeError):
    """Erro de alto nível exibido ao usuário (vira ``{"erro": "..."}`` nas ferramentas)."""


class LoginError(SigaaError):
    """Falha de login (credenciais ausentes/erradas ou tela pendente no SIGAA)."""


class TurmaNaoEncontrada(SigaaError):
    """A turma pedida não está na lista consultada (não confundir com turma ambígua)."""
