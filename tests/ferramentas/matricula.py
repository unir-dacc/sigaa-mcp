"""Ferramentas da feature matricula (somente leitura + download local do comprovante)."""

SOMENTE_LEITURA = {
    "comprovante_matricula",
    "comprovante_matricula_ferias",
    "comprovante_matricula_suplementar",
    "orientacoes_matricula",
    "resultado_processamento_matricula",
    "plano_matriculas",
    "turmas_proximo_semestre",
}
DOWNLOAD_LOCAL = {"baixar_comprovante_matricula"}
ESCRITA: set[str] = set()
#: aceita ``periodo`` (opcional): confere o período do comprovante exibido pelo SIGAA.
COM_PERIODO = {"comprovante_matricula"}
