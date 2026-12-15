"""Ferramenta de desenvolvimento: salva o HTML real de páginas do SIGAA em ``dumps/``.

Use para ajustar parsers quando o layout mudar. ``dumps/`` está no .gitignore porque o HTML
contém dados pessoais: NUNCA versione esses arquivos. Para criar fixtures de teste, anonimize
manualmente (nome, matrícula, CPF, e-mail, ids de sessão) antes de copiar para ``tests/``.

Uso:
    uv run sigaa-debug portal
    uv run sigaa-debug notas
    uv run sigaa-debug turma DIN00059
    uv run sigaa-debug menu DIN00059 "Frequência"
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from .client import SigaaClient


async def _run(args: argparse.Namespace) -> Path:
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
    )
    try:
        if args.pagina == "portal":
            html = await c.html_portal()
        elif args.pagina == "notas":
            html = await c.html_relatorio_notas()
        elif args.pagina == "turma":
            html = await c.html_turma(args.turma)
        else:
            html = await c.html_turma_menu(args.turma, args.item)
    finally:
        await c.aclose()
    out = Path("dumps")
    out.mkdir(exist_ok=True)
    nome = "_".join(x for x in [args.pagina, args.turma, args.item] if x).replace(" ", "-")
    path = out / f"{nome}.html"
    path.write_text(html, encoding="utf-8")
    return path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("pagina", choices=["portal", "notas", "turma", "menu"])
    p.add_argument("turma", nargs="?")
    p.add_argument("item", nargs="?")
    args = p.parse_args()
    print(f"Salvo em {asyncio.run(_run(args))}")


if __name__ == "__main__":
    main()
