"""Ferramentas da feature biblioteca_conta (situação, cadastro, reservas, agendamento, quitação)."""

SOMENTE_LEITURA = {
    "situacao_biblioteca",
    "minhas_reservas",
    "meus_agendamentos",
    "politicas_emprestimo",
    "vinculos_biblioteca",
}
ESCRITA = {
    "cadastrar_biblioteca",
    "solicitar_reserva",
    "cancelar_reserva",
    "agendar_emprestimo",
    "emitir_quitacao",
}
