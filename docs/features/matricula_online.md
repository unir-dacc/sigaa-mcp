# Matrícula on-line (escrita)

Módulo `src/sigaa_mcp/features/matricula_online.py`. Decisão do usuário (16/12/2026): o MCP
deve permitir fazer a matrícula do estudante. Mapeado em **16/12/2026** no SIGAA da UNIR
**fora de todos os períodos de matrícula**: a tela com turmas e a confirmação **não foram
vistas no real**. O fluxo foi modelado pelas fontes públicas do SIGAA (repositório
`andersonbr/kiiuedyfpfdmdlodkd`: JSPs de `sigaa.war/graduacao/matricula/` e os beans
`MatriculaGraduacaoMBean`, `MatriculaGraduacaoSuplementarMBean`, `MatriculaExtraordinariaMBean`,
`ConfirmacaoMatriculaFeriasMBean`, `MatriculaFlexibilizacaoPreRequisitoMBean`). A leitura dos
comprovantes, orientações, plano e resultado fica em [matricula.md](matricula.md).

| Ferramenta | Categoria | O que faz |
|---|---|---|
| `turmas_para_matricula(tipo="regular", componente=None, atualizar=False)` | `SOMENTE_LEITURA` | Abre a tela de seleção do tipo pedido e lista turmas oferecidas, selecionadas/matriculadas, indeferidas, regras, pendências e mensagens |
| `realizar_matricula(turmas, tipo="regular", remover=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Prévia (sem nada no SIGAA) e, com token, adiciona/remove na seleção, revisa o resumo e confirma com a senha; confere o comprovante |

Tipos (itens do submenu "Matrícula On-Line", clicados pelo texto exato):

| `tipo` | Item do menu | Ação JSF (menu_discente.jsp) | Fluxo | `realizar_matricula` |
|---|---|---|---|---|
| `regular` | Realizar Matrícula | `matriculaGraduacao.telaInstrucoes` | solicitação | ✅ |
| `suplementar` | Realizar Matrícula em Período Suplementar | `matriculaGraduacaoSuplementar.telaInstrucoes` | solicitação | ✅ |
| `extraordinaria` | Realizar Matrícula Extraordinária | `matriculaExtraordinaria.iniciar` | extraordinária | ✅ (1 turma) |
| `extraordinaria_ferias` | Realizar Matrícula Extraordinária em Turma de Férias | `matriculaExtraordinaria.iniciarFerias` | extraordinária | ✅ (1 turma) |
| `extraordinaria_suplementar` | Realizar Matrícula Extraordinária em Turma Suplementar | `matriculaExtraordinariaSuplementar.iniciar` | extraordinária | ✅ (1 turma) |
| `ferias` | Realizar Matrícula em Turma de Férias | `confirmacaoMatriculaFeriasBean.iniciar` | férias | ⛔ só consulta |
| `flexibilizacao` | Realizar Matrícula com Flexibilização de Pré-requisito | `matriculaFlexPreReq.iniciarDiscente` | flex | ⛔ só consulta |

## O que grava e o que não grava (pelas fontes)

Abrir as telas é só leitura: os métodos do menu (`telaInstrucoes`, `iniciar`, `iniciarFerias`,
`iniciarDiscente`) só validam o calendário, limpam o bean da sessão (`clear()`) e preparam o
movimento (`prepareMovimento`); nenhum chama `execute(...)`.

Fluxo de **solicitação** (regular/suplementar), `MatriculaGraduacaoMBean`:

| Passo | Ação | Grava? |
|---|---|---|
| Instruções: botão "Iniciar seleção de turmas" | `iniciarSolicitacaoMatricula` / `iniciaSolicitacaorMatriculaSuplementar` | Só executa `CONCORDAR_REGULAMENTO` se a caixa de ciência do regulamento for marcada. **O sigaa-mcp nunca marca**: se a caixa existir, a ferramenta para e devolve a pendência |
| "Adicionar turmas selecionadas" (`selecaoTurmas`) | `selecionarTurmas` → `adicionarTurma` | Não: valida e acrescenta à lista `turmas` do bean da sessão |
| "Remover turma" / "Remover Turma Matriculada" | `removerTurma` / `removerTurmaMatriculada` | Não: tira da lista da sessão (as já submetidas vão para `matriculasDesistencia`, aplicadas só na confirmação) |
| "Confirmar matrículas" (link do topo) | `submeterSolicitacoes` | Não: valida e abre o resumo com "Confirme Seus Dados" |
| Resumo: botão "Confirmar Matrículas" + senha | `confirmarSubmissaoSolicitacao` | **Sim** (`MovimentoSolicitacaoMatricula`, `SUBMETER_NOVAS`) |

Fluxo **extraordinário**: busca ("Buscar", só leitura) → "Selecionar turma"
(`selecionarTurma`, só abre a confirmação) → senha + "Confirmar Matrícula" (`confirmar`:
**grava e matricula na hora**, por ordem de chegada; sem processamento; desistir só por
trancamento; faltas anteriores contam).

**Férias**: a lista tem "Solicitar Matrícula" (`iniciarConfirmacao`, abre o termo) e "Remover
Matrícula" (`removerSolicitacao`: **grava direto, sem confirmação de senha**); a confirmação
(`confirmarMatricula`) exige aceitar o "Termo de Matrícula em Turmas de Férias" + senha.
**Flexibilização**: seleção por botão-imagem e "Confirmar Matrícula" **sem senha**. Os dois
ficaram só na consulta (`planejar` devolve problema); nenhum desses links/botões é clicado.

Na consulta e na prévia, os únicos POSTs de formulário são "Iniciar seleção de turmas" e
"Buscar" (`eh_envio_de_navegacao` confere: sem `selecaoTurmas`, senha, ciência do regulamento
ou botão de confirmar). Os cliques JSF são o item do menu e "Ver as turmas da estr.
curricular".

## Telas (estrutura dos JSPs)

Todas com `h2` "Portal do Discente > Matrícula On-Line AAAA.P > <operação>" (o período sai
daí) e `div.descricaoOperacao` (regras; devolvidas em `regras`, passadas por `anonimizar`).

- **Fora do período** (real, 16/12/2026): volta ao portal com `#painel-mensagens
  .alert-danger` "Ops! ...". Mensagens vistas:
  - regular: "Não está no período oficial de matrículas on-line. Período de Renovação de
    Matrícula: das 00:01 do dia 23/07/2026 até 26/07/2026 Período de Redimensionamento de
    matrícula: ...";
  - suplementar: "Nenhum calendário acadêmico suplementar vigente foi encontrado para o
    calendário acadêmico regular vigente 2026.2";
  - férias: "Não está no período oficial de matrículas em turma de férias.";
  - extraordinária (e suplementar): "Não está no período de matrícula extraordinária.";
  - extraordinária de férias: "Não está no período de matrícula extraordinária, para turmas
    de férias.";
  - flexibilização: "Não está no período oficial de matrículas on-line. A solicitação de
    flexibilização de pré-requisito só pode ser realizada durante o período de matrícula ou
    rematrícula."
- **Instruções** (`instrucoes/instrucoes_regular.jsp`): `form#form`, `input[type=submit]
  name=form:btnIniciarSolicit value="Iniciar seleção de turmas"`; opcional
  `form:checkConcordancia` (ciência do novo regulamento) → `pendencias`. Também podem
  aparecer: aviso de atualização de dados pessoais (redireciona para outro formulário) e
  avaliação institucional pendente (erro): vão em `pendencias`/`mensagens`.
- **Turmas do currículo** (`turmas_curriculo.jsp`): `form#formSelecionarTurmas`,
  `table#lista-turmas-curriculo.listagem`, `thead`: `th[colspan=3]` | Turma | Docente(s) |
  Horário | Local. Linhas: `tr.periodo` (nível), `tr.disciplina` (ícone
  `matricula_permitida.png`/`matricula_negada.png` com o motivo em `ufrn:help` > `li`; link
  "* CÓDIGO - NOME"; `em` "(OBRIGATÓRIA)"), e a turma (`tr.linhaPar|linhaImpar`, id
  `cc_<idComp>t_<turma>s_<nível>TR`) com `input[type=checkbox name=selecaoTurmas
  value=<idTurma>]` só quando pode matricular; reserva para o curso em `ufrn:help`
  (`matricula_tem_reservas.png`); observação da turma em `strong` antes dos docentes.
  `tfoot`: link `jsfcljs` "Adicionar turmas selecionadas". Turmas não permitidas não têm id
  (só o motivo).
- **Turmas selecionadas** (`turmas_selecionadas.jsp` + `include/turmas_escolhidas.jsp`):
  `form#formBotoesSuperiores` com links "Ver as turmas da estr. curricular", "Ver
  equivalentes...", "Buscar turmas abertas", "Sair sem salvar" e "Confirmar matrículas"
  (`title`); `div.box-secao` com `h3` "Turmas selecionadas": `table.listagem` Turma | Comp.
  Curricular (colspan 2: código + nome/"Docente(s):"/"Observações:") | CH | Ações (link
  `title="Remover turma"` com `idTurma`), `tfoot` "Total: N horas"; tabela "Matrículas
  Indeferidas"; tabela "Turmas já Matriculadas" (`title="Remover Turma Matriculada"`, só para
  ingressantes); "Quadro de horários": linhas M1..N4, `span#<dia>_<idHorário>` com "---"
  preenchidos por JavaScript (`elem.innerHTML = '<span ...><acronym>CÓDIGO</acronym></span>'`).
  O parser transforma o quadro em horários ("2M1 2M2") das turmas escolhidas.
- **Resumo** (`resumo_solicitacoes.jsp`): `form#formConfirmacaoMatricula`, tabela Turma |
  Componente Curricular ("CÓDIGO - Nome (60h )") | Local | Horário com a caixa
  `confirma_senha.jsp` aninhada (`table.confirmacao`, "Confirme Seus Dados":
  `inputHiddenOpcaoExibir`, `apenasSenha`, às vezes Data de Nascimento/CPF, e
  `input[type=password]` "Senha"), botões "Confirmar Matrículas" e "Cancelar". Sucesso: mesma
  página com `div.alert-success` "Confirmação da solicitação de matrícula" + "Solicitação de
  Matrícula N° ...".
- **Extraordinária** (`extraordinaria/matricula_extraordinaria.jsp`): `form#form` com
  `checkCodigo`/`txtCodigo`, `checkNome`/`txtNome`, horário, docente, unidade e "Buscar";
  resultado `table#lista-turmas-extra` (Turma | Docente(s) | Tipo | Horário | Local |
  Capacidade | Vagas | ícone "Selecionar turma" com `idTurma`; blocos usam radio).
  Confirmação (`extraordinaria/confirmacao.jsp`): tabela "Turmas Selecionadas (n)"
  (Componente Curricular | Turma | Local), `confirma_senha.jsp`, botão "Confirmar Matrícula".
- **Férias** (`ferias/turmas_ferias.jsp`): caption "Turmas de Férias Abertas para período
  ..."; unidade em `tr.periodo`; turma em `tr.disciplina` ("CÓDIGO - Nome - Turma ...",
  "(Matrícula solicitada)").
- **Flexibilização** (`flexibilizacao_pre_requisito/solicitacao_turma.jsp`): caption "Lista de
  turmas para solicitação de matrícula com flexibilização de pré-requisito"; coluna
  "Pré-Requisito(s) Flexibilizado(s)"; seleção por `input[type=image]`.

O parser de turmas é um só (`parse_turmas_oferecidas`): acha tabelas com coluna "Turma" e
"Docente"/"Horário" (sem coluna "Componente"), lê o cabeçalho dinamicamente, usa linhas de
componente/nível como agrupamento e pega o id da turma do checkbox, do `idTurma` do
`jsfcljs`, de `PainelTurma.show(N)` ou do `tr#turma_NTR`.

## `realizar_matricula`

Prévia (nenhum POST de seleção/confirmação): abre a tela como a consulta, resolve as turmas
pedidas ("DIN00047-T01", "DIN00047 01", "DIN00047" se houver uma turma só, ou o id) e as
remoções e valida localmente: turma exibida e selecionável (senão, os impedimentos da tela),
um componente por vez, componente já selecionado (exige remover no mesmo pedido), choque de
horário (códigos "35T12" das turmas novas × quadro de horários/horário das que ficam),
remoção só do que a tela deixa remover; extraordinária: exatamente 1 turma e nada de
remover. A prévia traz as turmas solicitadas (componente, turma, horário, docente, local,
vagas), as que permanecem, as removidas, a CH total (só quando não há turma nova: a tela de
seleção não mostra a CH das turmas novas), os choques, avisos e mensagens, e o aviso forte de
ato oficial. `parametros` do token: tipo + ids das turmas novas + ids das removidas.

Execução (`executar`, só com token válido), solicitação:
1. POST "Adicionar turmas selecionadas" com `selecaoTurmas=<ids>` (sessão);
2. "Remover turma" de cada remoção (sessão);
3. confere que a seleção no SIGAA é exatamente a da prévia (senão: recusa, nada gravado);
4. "Confirmar matrículas" → resumo; confere as turmas listadas;
5. "Confirme Seus Dados": só a senha (a do login, `SIGAA_SENHA`, lida do cliente, nunca
   devolvida). **Qualquer outro campo** (Data de Nascimento, CPF, termo...) → recusa com os
   rótulos dos campos, sem enviar;
6. POST "Confirmar Matrículas" (o único que grava) → `resultado_operacao` + número da
   solicitação;
7. lê o comprovante (`Ver Comprovante de Matrícula`, ou o de férias/suplementar) e devolve
   `comprovante`: turmas, `adicionadas`, `removidas` (em relação à seleção antes) e
   `esperadas_ausentes`. Falha ao ler vira aviso, nunca exceção.

Se algo falha nos passos 1-5, a seleção alterada fica só na sessão do SIGAA (não é gravada);
a próxima abertura de "Realizar Matrícula" a recarrega do banco (`telaInstrucoes` →
`clear()`). Timeout/5xx no passo 6 → `resultado_incerto` (conferir com
`comprovante_matricula(atualizar=true)`). O cache com prefixo `matricula` (consultas desta
feature e de `matricula.py`) é invalidado após executar.

## O que ficou sem validação real

Tudo o que depende do período de matrícula aberto (em 16/12/2026 todos os tipos davam
"Ops!"):

- HTML real das telas de instruções, currículo, turmas selecionadas, resumo e confirmação
  (modelados pelos JSPs; ids `j_id_jsp_*` e forms sem id vêm do JSF e não são fixados);
- a renderização de `ufrn:help` (motivo de "não é permitida a matrícula") e do quadro de
  horários; o formato de `descricaoHorario` ("35T12 (dd/mm/aaaa - dd/mm/aaaa)") e do
  número da solicitação;
- se a confirmação de matrícula alterna Data de Nascimento/CPF como a da foto do perfil (aqui
  isso aborta a confirmação; não há nova tentativa automática);
- mensagens de sucesso/erro reais de cada passo (adicionar com choque/pré-requisito, remover
  co-requisito, submeter abaixo do mínimo de créditos, senha errada);
- matrícula extraordinária: busca com resultado, "Selecionar turma", turmas de bloco (radio:
  não suportado), mensagem de sucesso;
- turmas fora da estrutura curricular ("Buscar turmas abertas", "Ver equivalentes"): não
  suportadas na escrita (a turma precisa aparecer na tela do currículo);
- férias e flexibilização: só a consulta (layout modelado); a escrita não foi implementada;
- conferência do comprovante logo após confirmar (o comprovante de uma solicitação recém
  submetida pode mostrar situação "SUBMETIDA"/"EM ESPERA").

O e2e (`tests/e2e/test_matricula_online.py`) roda a consulta de todos os tipos e a prévia, com
`proibir_envio` + uma lista de permissões que só libera os POSTs de navegação e os cliques de
leitura; a execução confirmada só roda contra o `FakeSigaa`.
