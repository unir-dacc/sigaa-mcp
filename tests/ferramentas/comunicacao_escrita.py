"""Ferramentas da feature comunicacao_escrita."""

SOMENTE_LEITURA = {"formulario_manifestacao_ouvidoria"}
DOWNLOAD_LOCAL: set[str] = set()
ESCRITA = {
    "enviar_pergunta_coordenacao",
    "responder_esclarecimento_coordenacao",
    "responder_esclarecimento_ouvidoria",
    "abrir_manifestacao_ouvidoria",
}
