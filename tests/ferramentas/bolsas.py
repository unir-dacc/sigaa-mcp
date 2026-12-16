"""Ferramentas da feature bolsas (consultas + download da declaração de prioritário)."""

SOMENTE_LEITURA = {
    "cadastro_unico",
    "minhas_bolsas",
    "oportunidades_bolsa",
    "registros_interesse",
    "acompanhar_bolsa_auxilio",
    "acompanhar_desbloqueio_ru",
    "declaracao_bolsista",
}
DOWNLOAD_LOCAL = {"baixar_declaracao_prioritario"}
ESCRITA: set[str] = set()
