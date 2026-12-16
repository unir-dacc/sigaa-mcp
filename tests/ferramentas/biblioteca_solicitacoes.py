"""Ferramentas da feature biblioteca_solicitacoes (DSI, ficha, EEB, compra de livros)."""

SOMENTE_LEITURA = {
    "interesses_dsi",
    "minhas_fichas_catalograficas",
    "emprestimos_entre_bibliotecas",
    "solicitacoes_compra_livros",
}
DOWNLOAD_LOCAL: set[str] = set()
ESCRITA = {
    "cadastrar_interesse_dsi",
    "solicitar_ficha_catalografica",
    "solicitar_emprestimo_entre_bibliotecas",
    "solicitar_compra_livro",
}
