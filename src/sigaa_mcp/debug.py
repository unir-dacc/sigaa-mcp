"""Ferramenta de desenvolvimento: salva o HTML real de páginas do SIGAA em ``dumps/``.

Use para mapear páginas novas e ajustar parsers. ``dumps/`` está no .gitignore porque o HTML
contém dados pessoais: NUNCA versione esses arquivos. Fixtures de teste devem ser sintéticas
(copie a estrutura, troque o conteúdo).

Uso:
    sigaa-debug portal
    sigaa-debug notas
    sigaa-debug turma DIN00059
    sigaa-debug menu DIN00059 "Frequência"
    # sequência de cliques (links jsfcljs, pelo texto visível) a partir do portal:
    sigaa-debug caminho "Calendário Acadêmico"
    # ... ou a partir de uma turma:
    sigaa-debug caminho --turma DIN00059 "Tarefas"
    # GET direto de uma URL do SIGAA:
    sigaa-debug get /sigaa/portais/discente/turmas.jsf

Somente leitura: não use para clicar em botões que enviam/alteram dados.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
from pathlib import Path

from .client import SigaaClient


async def _run(args: argparse.Namespace) -> Path:
    c = SigaaClient(
        usuario=os.environ["SIGAA_USUARIO"],
        senha=os.environ["SIGAA_SENHA"],
        base_url=os.environ.get("SIGAA_URL", "https://sigaa.unir.br"),
    )
    try:
        if args.cmd == "portal":
            html, nome = await c.html_portal(), "portal"
        elif args.cmd == "notas":
            html, nome = await c.html_relatorio_notas(), "notas"
        elif args.cmd == "turma":
            html, nome = await c.html_turma(args.turma), f"turma_{args.turma}"
        elif args.cmd == "menu":
            html = await c.html_turma_menu(args.turma, args.item)
            nome = f"menu_{args.turma}_{args.item}"
        elif args.cmd == "get":
            async with c.navegar() as nav:
                await nav.portal()
                html = (await nav.get(args.url)).text
            nome = "get_" + args.url.strip("/").replace("/", "_")
        else:  # caminho
            async with c.navegar() as nav:
                pagina = await (nav.abrir_turma(args.turma) if args.turma else nav.portal())
                for texto in args.cliques:
                    pagina = await nav.clicar(pagina, texto, exact=not args.parcial)
                html = pagina.text
            nome = "caminho_" + "_".join(([args.turma] if args.turma else []) + args.cliques)
    finally:
        await c.aclose()
    out = Path(args.saida)
    out.mkdir(parents=True, exist_ok=True)
    path = out / (re.sub(r"[^\w.-]+", "-", nome)[:120] + ".html")
    path.write_text(html, encoding="utf-8")
    return path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--saida", default="dumps", help="pasta de saída (padrão: dumps/)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("portal")
    sub.add_parser("notas")
    sub.add_parser("turma").add_argument("turma")
    m = sub.add_parser("menu")
    m.add_argument("turma")
    m.add_argument("item")
    sub.add_parser("get").add_argument("url")
    c = sub.add_parser("caminho")
    c.add_argument("--turma")
    c.add_argument("--parcial", action="store_true", help="casa o texto do link parcialmente")
    c.add_argument("cliques", nargs="+")
    args = p.parse_args()
    print(f"Salvo em {asyncio.run(_run(args))}")


if __name__ == "__main__":
    main()
