# Feature: trancamento

Módulo: `src/sigaa_mcp/features/trancamento.py` (helpers em `features/_formularios_ensino.py`).
Mapeado em **16/12/2026** no SIGAA da UNIR v4.19.16 (portal do discente beta), conta de
graduação **fora do período de trancamento** (prazo 23/07 a 05/09/2026), e nas JSPs/beans
públicos do SIGAA (`andersonbr/kiiuedyfpfdmdlodkd`: `TrancamentoMatriculaMBean`,
`TrancamentoProgramaMBean`, `ensino/trancamento_matricula/*.jsp`,
`ensino/trancamento_programa/*.jsp`). Nenhum dado pessoal registrado aqui.

Decisão do usuário (16/12/2026): o MCP deve permitir trancamento parcial e geral.

| Ferramenta | Anotação | Origem |
|---|---|---|
| `turmas_trancaveis(suplementar=False, atualizar=False)` | `SOMENTE_LEITURA` | Trancamento Parcial de Matrícula > Trancar / Trancar Matrícula em Período Suplementar |
| `trancar_turmas(turmas, motivo, justificativa=None, suplementar=False, data_nascimento=None, cpf=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem → resumo → Confirmar Solicitação |
| `trancamento_geral(motivo=None, justificativa=None, data_nascimento=None, cpf=None, confirmar=False, confirmar_trancamento_geral=False, token_confirmacao=None)` | `ESCRITA` (2 confirmadores) | Trancamento Geral > Iniciar Solicitação de Trancamento Geral |
| `cancelar_trancamento(tipo="parcial", turma=None, data_nascimento=None, cpf=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Exibir Andamento... / Exibir Solicitações de Trancamento Geral > ícone "Cancelar Solicitação" |

Conferência: `andamento_solicitacoes(tipos=[...], atualizar=true)` (feature
`solicitacoes_academicas`); depois de executar, as ferramentas já abrem a lista de andamento
no mesmo navegador e devolvem `conferencia`. Cache `trancamento:` (e `solicitacoes:` é
invalidado após cada escrita).

## Abrir as telas não grava nada (conferido nas fontes)

- "Trancar" (`trancamentoMatricula.popularSolicitacao`) e "Trancar Matrícula em Período
  Suplementar" (`popularSolicitacaoSuplementar`): validam vínculo/calendário, carregam as
  matrículas e encaminham para `solicitacao.jsp` (`prepareMovimento` só prepara a sessão);
- "Iniciar Solicitação de Trancamento Geral" (`trancamentoPrograma.iniciarTrancamentoRegular`):
  valida prazo, limite de trancamentos, empréstimos na biblioteca e encaminha para
  `instrucoes.jsp`;
- "Exibir Andamento..." (`iniciarMeusTrancamentos`) e "Exibir Solicitações de Trancamento
  Geral" (`exibirMinhasSolicitacoes`): só listam.

Os passos intermediários também não gravam: "Solicitar Trancamento >>"
(`resumirSolicitacao`: validações e resumo), "Continuar >>" (`iniciarSolicitacao`: exige
"Estou ciente") e o ícone "Cancelar Solicitação" do trancamento parcial
(`resumirCancelamentoSolicitacao`: resumo). Gravam: "Confirmar Solicitação"
(`cadastrarSolicitacao`/`confirmarSolicitacao`), "Cancelar Solicitação" do resumo do
cancelamento (`gravarCancelamentoSolicitacao`) e o ícone "Cancelar Solicitação" da lista do
trancamento geral (`cancelarSolicitacao`, **direto, sem tela de confirmação**).

## Trancamento parcial (`/sigaa/ensino/trancamento_matricula/`)

**`solicitacao.jsf`** (visto no real, fora do prazo): `div.descricaoOperacao` (co-requisitos
trancados automaticamente; análise pelo orientador/coordenador; "só é trancada depois de
passar **7** dias corridos após a solicitação... É possível cancelar a solicitação até o fim
destes 7 dias"), aviso "O período oficial para trancamento da matrícula estende-se de
DD/MM/AAAA a DD/MM/AAAA." e `form#j_id_jsp_*` com `table.listagem` caption "Selecione as
matrículas que deseja trancar": cabeçalho `| Ano-Período | Componente Curricular (colspan 2) |
Turma | Status | Período Letivo | Data Limite de Trancamento`. Cada matrícula tem:

- linha com `input[type=checkbox][name=matriculas][value=<id>]` (só se dentro do prazo, com
  status MATRICULADO e sem solicitação); fora do prazo: `tr.desabilitado` com `title` "Não é
  permitido trancar este componente. Prazo expirado."; já solicitada: fundo laranja e `<i>`
  "Trancamento realizado em dd/mm/aaaa às HH:MM";
- linha `tr.esconder#tr_justificativa_<id>` com os rádios `motivo<id>` (UNIR: 1 DIFICULDADES
  DE ACOMPANHAMENTO DA DISCIPLINA, 2 SEMESTRE COM CARGA HORÁRIA EXCESSIVA, 3 NÃO GOSTOU DA
  METODOLOGIA DO PROFESSOR, 4 INCOMPATIBILIDADE DE HORÁRIO COM TRABALHO, ESTÁGIO OU BOLSA, 6
  OUTROS, 8 PERDEU O INTERESSE PELA DISCIPLINA) e `input[type=text][name=txtMotivo<id>]`
  ("Especifique o motivo", exibido para OUTROS).

Botões: `...:cmdButtonSolicitarTrancamento` "Solicitar Trancamento >>" e "Cancelar". Sem
calendário suplementar o SIGAA volta ao portal: "Ops! Não foi possível identificar o calendário
acadêmico vigente para iniciar esta operação".

**`resumo_solicitacao.jsf`** (fontes): `table.listagem` caption "Disciplinas com Trancamento
Solicitado" (linha em negrito `Componente | Turma` + linha "Motivo: ..."), co-requisitos e
subunidades de bloco **acrescentados pelo SIGAA** (aviso "As seguintes matrículas também
serão trancadas..."), `confirma_senha.jsp` e "Confirmar Solicitação". Sucesso: a mesma página
com "Trancamento(s) solicitado(s) com sucesso!" e o link do comprovante.

**Fluxo de `trancar_turmas`**: prévia = só a tela inicial (turmas por código/nome, motivo
pelo texto/valor, `justificativa` obrigatória e só aceita com "OUTROS"); `executar` envia
`matriculas` (repetido), `motivo<id>`, `txtMotivo<id>` e o botão, confere que o resumo lista
**exatamente** as turmas da prévia (co-requisito/subunidade a mais = nada enviado), preenche
a confirmação e clica "Confirmar Solicitação".

**Cancelamento** (`meus_trancamentos.jsf`): `table.listagem` "Solicitações de Trancamento
Realizadas" (`Ano.Periodo | Componente | Turma | Status | Data Solicitação | Data Visto
Coordenador`), linha "Motivo do Trancamento: ..." e, se `podeCancelar` no período, um
`<form>` por linha com `input[name=id]` e `input[type=image][title="Cancelar Solicitação"]`
→ `resumo_cancelamento.jsf` ("Solicitações de Trancamento que Serão Canceladas" + senha +
`gravarCancelamentoSolicitacao` "Cancelar Solicitação"). Sucesso: volta ao portal com
"Solicitação de trancamento de matrícula cancelado com sucesso!". Co-requisitos cancelados
junto = nada enviado.

## Trancamento geral (`/sigaa/ensino/trancamento_programa/`)

No real (fora do prazo) o SIGAA volta ao portal: "Ops! O período oficial para Trancamento
Geral estende-se de 23/07/2026 a 05/09/2026.". Pelas fontes:

- **`instrucoes.jsf`**: `div.descricaoOperacao` com as condições (limite de 4 períodos,
  período do calendário, pendências na biblioteca, "somente será efetivada depois de passados
  N dias corridos" ou "será confirmado ao final desta operação", regime de observação) e
  `form#form` com `h:selectBooleanCheckbox` `form:estaCienteGradPosteri` ("Estou ciente das
  condições acima...") + "Continuar >>";
- **`solicitacao.jsf`**: `table.formulario` "Confirme a Suspensão" com Ano-Período,
  `confirma_senha.jsp` e "Confirmar Solicitação"; para stricto também "Início do
  Trancamento"/"Número de Meses" (campos desconhecidos → nada enviado). A versão pública
  **não pede motivo**; o script da página cita um `motivoCombo` (outra versão): se existir,
  `motivo` é obrigatório e enviado (select pelo texto; rádios pelo rótulo) e `justificativa`
  vai no campo "observação/outro motivo";
- sucesso: `lista_trancamentos.jsf` com "Operação realizada com sucesso" e a lista
  "Solicitações Cadastradas" (`Data de Cadastro | Ano-Período | Status` + ícones
  "Visualizar Solicitação"/"Cancelar Solicitação").

`trancamento_geral` exige `confirmar_trancamento_geral=true` (sem ele a prévia vem com
problema e sem token, como `emitir_quitacao`) e mostra `ATENCAO` em destaque + as condições
do SIGAA. O retorno informa `motivo_enviado`/`justificativa_enviada`.

## Confirme Seus Dados

`confirma_senha.jsp` (`table.subFormulario.confirmacao`): sempre a senha e, conforme
`inputHiddenOpcaoExibir`, data de nascimento ou CPF. A senha é a do login (`SIGAA_SENHA`, lida
pelo servidor, nunca devolvida); data de nascimento/CPF vêm dos parâmetros opcionais e só
entram no HMAC do token. Se a variante pedir um dado não informado, o passo intermediário é
reenviado (até 3 vezes) buscando a variante só com senha; senão, nada é confirmado.

## Sem validação real

- Execução de qualquer escrita (só a prévia foi validada no real; a execução, só no
  `FakeSigaa` com páginas modeladas pelas JSPs);
- telas dentro do prazo: checkbox `matriculas`, resumo, mensagens de recusa/sucesso,
  comprovante; trancamento em período suplementar (sem calendário suplementar na conta);
- trancamento geral: instruções e formulário de confirmação reais da UNIR (nomenclatura
  "Trancamento Geral" no menu x "Suspensão de Programa" nas fontes), presença de motivo;
- listas de andamento com dados e os ícones de cancelamento (conta sem solicitações).
