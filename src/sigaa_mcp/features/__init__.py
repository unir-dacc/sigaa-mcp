"""Funcionalidades do SIGAA, uma por módulo.

Cada módulo ``features/<nome>.py`` registra suas ferramentas com ``@ferramenta`` (de
``sigaa_mcp.app``) e é importado automaticamente por ``carregar()``. Módulos que começam
com ``_`` são ignorados. Veja o CLAUDE.md, seção "Como adicionar uma feature".
"""

from __future__ import annotations

import importlib
import pkgutil


def carregar() -> list[str]:
    nomes = []
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        importlib.import_module(f"{__name__}.{info.name}")
        nomes.append(info.name)
    return nomes
