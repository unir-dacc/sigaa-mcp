"""Ferramentas da feature acoes_associadas (somente leitura + download de certificados)."""

SOMENTE_LEITURA = {
    "acoes_associadas",
    "planos_acoes_associadas",
    "certificados_acoes_associadas",
}
DOWNLOAD_LOCAL = {"baixar_certificado_acao_associada"}
ESCRITA: set[str] = set()
