"""Ferramentas da feature atendimento_coordenacao."""

SOMENTE_LEITURA = {"perguntas_coordenacao"}
DOWNLOAD_LOCAL = {
    # muda estado de forma idempotente (como ler_mensagem): abrir a resposta grava "lida
    # pelo atendente" quando o usuário também é servidor (AtendimentoAlunoMBean)
    "ler_pergunta_coordenacao",
}
