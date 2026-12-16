"""Ferramentas da feature bolsas_escrita (solicitações da assistência estudantil)."""

SOMENTE_LEITURA = {"formulario_cadastro_unico", "formulario_bolsa_auxilio"}
DOWNLOAD_LOCAL: set[str] = set()
ESCRITA = {
    "aderir_cadastro_unico",
    "solicitar_bolsa_auxilio",
    "renovar_bolsa_auxilio",
    "solicitar_desbloqueio_ru",
    "assinar_declaracao_bolsista",
    "registrar_interesse_bolsa",
}
