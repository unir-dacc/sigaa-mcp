# Plano de matrículas: adicionar e remover (escrita)

Módulo `src/sigaa_mcp/features/plano_matriculas_escrita.py`. Decisão do usuário (16/12/2026):
o MCP deve permitir gerenciar o plano de matrículas. Mapeado em **16/12/2026** no SIGAA da
UNIR v4.19.16 (portal do discente, graduação), **fora do período de matrícula**, e nos JSPs
públicos do SIGAA (repositório `andersonbr/kiiuedyfpfdmdlodkd`: `plano.jsp`,
`PlanoMatriculaMBean.java`, `MatriculaGraduacaoMBean.java`, `instrucoes_regular.jsp`,
`turmas_curriculo.jsp`, `turmas_equivalentes_curriculo.jsp`, `turmas_selecionadas.jsp`,
`include/turmas_escolhidas.jsp`, `cabecalho_botoes_superiores.jsp`,
`resumo_solicitacoes.jsp`, `WEB-INF/jsp/include/confirma_senha.jsp`).

| Ferramenta | Categoria | Origem |
|---|---|---|
| `adicionar_ao_plano(turma_ou_componente, data_nascimento=None, cpf=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Ensino > Matrícula On-Line > Realizar Matrícula (seleção de turmas + "Confirmar matrículas") |
| `remover_do_plano(item, data_nascimento=None, cpf=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem ("Remover turma" + "Confirmar matrículas") |

A leitura do plano continua em `matricula.plano_matriculas` (`docs/features/matricula.md`).

## O que o plano realmente oferece

**"Meu Plano de Matrículas" é só um relatório.** No real e no JSP (`plano.jsp`) a página tem
a tabela `table.listagem` "Plano de Matrícula" (seções `td.subFormulario`: Solicitações de
Matrícula, Solicitações de Matrícula na Rematrícula, Solicitações de Ensino Individual,
Matrículas em Turmas de Férias, Matrículas sem Solicitação pelo Discente) e **um único botão**:

```html
<input type="submit" name="j_id_jsp_..:cancelarOp" value="Cancelar"
 onclick="return confirm('Deseja cancelar a operação? Todos os dados digitados serão perdidos!');">
```

Ele chama `planoMatriculaBean.cancelar` = `SigaaAbstractController.cancelar()`: `resetBean()`,
`removeOperacaoAtiva()` e redireciona ao portal. **Não remove item nenhum** (as linhas não
têm ação). Por isso não existe "o Cancelar da linha": a remoção real de um item é a remoção
da turma na matrícula on-line.

Os itens do plano são as solicitações de matrícula (`SolicitacaoMatriculaDao.
findValidasByDiscenteAnoPeriodo`), que só mudam pela matrícula on-line, durante o período:

> "Até a data final do período de matrícula on-line, é permitida a alteração das turmas
> selecionadas, adicionando outras turmas ou removendo aquelas previamente escolhidas."
> (`resumo_solicitacoes.jsp`)

**Prioridade/ordem:** não existe na matrícula de graduação (nenhum campo de prioridade em
`MatriculaGraduacaoMBean` nem nos JSPs); o processamento classifica pelos critérios do
regulamento (nivelado, pré-concluinte, ...). Por isso não há `alterar_prioridade_plano`.

## Fluxo usado

1. Portal > "Realizar Matrícula" (`jsfcljs`, `matriculaGraduacao.telaInstrucoes`: só limpa a
   sessão e valida o período).
   - **Fora do período (visto no real):** volta ao portal com
     `#painel-mensagens .alert-danger` "Ops! Não está no período oficial de matrículas
     on-line.`<br/>`Período de Renovação de Matrícula: das 00:01 do dia 23/07/2026 até
     26/07/2026`<br/>`Período de Redimensionamento de matrícula: das 00:01 do dia 30/07/2026
     até as 23:59 do dia 02/08/2026" (lido por `extract_messages`).
   - **No período (JSP):** `instrucoes_regular.jsp`, `form#form` com `span.periodo` ("dd/mm/aaaa
     a dd/mm/aaaa"), o checkbox `form:checkConcordancia` (ciência do regulamento, quando
     exigida; **marcá-lo grava** `CONCORDAR_REGULAMENTO`, então o servidor recusa e pede que o
     estudante faça isso no SIGAA) e o botão `form:btnIniciarSolicit` "Iniciar seleção de
     turmas". Também pode redirecionar para a atualização obrigatória de dados pessoais
     (vira "fora do período" sem mensagem, com explicação).
2. "Iniciar seleção de turmas" (`iniciarSolicitacaoMatricula`): sem turmas na sessão abre a
   lista do currículo; com turmas já submetidas, "Turmas selecionadas".
3. Adicionar: `table#lista-turmas-curriculo` (`tr.disciplina` "* CÓDIGO - Nome" + linhas com
   `input[name=selecaoTurmas][value=<id da turma>]`, "Turma NN", docentes, horário, local) e o
   link `jsfcljs` "Adicionar turmas selecionadas" (`selecionarTurmas`). Se a turma não estiver
   no currículo, tenta "Ver equivalentes a estr. curricular" (mesma tabela, outro form).
   Erros de validação (pré/co-requisito, choque de horário, créditos) voltam em `ul.erros`.
4. Remover: "Turmas selecionadas" (`include/turmas_escolhidas.jsp`): por linha, links
   `title="Ver detalhes da turma"` (código da turma), `title="Ver detalhes do componente
   curricular"` (código) e `<b>` (nome), e o `jsfcljs` `title="Remover turma"` com
   `idTurma`; em "Turmas já Matriculadas" (rematrícula), `title="Remover Turma Matriculada"`
   (desistência). "Remover Todas as Turmas" nunca é usado. O SIGAA remove junto
   co-requisitos e subunidades do mesmo bloco: o servidor compara a seleção antes/depois e,
   se sair mais de uma turma, **não confirma** e lista as outras.
5. Nada disso grava: só a seleção da sessão. Grava apenas "Confirmar matrículas"
   (`submeterSolicitacoes` → `resumo_solicitacoes.jsp`) + "Confirme Seus Dados"
   (`table.confirmacao`: senha e, conforme `confirmaSenha`, data de nascimento ou CPF) +
   `formConfirmacaoMatricula:btnConfirmar` "Confirmar Matrículas"
   (`confirmarSubmissaoSolicitacao`). Sucesso: `div.alert-success` "Confirmação da
   solicitação de matrícula" + "Solicitação de Matrícula N° ...". Dados errados: "Dados
   Incorretos, a operação não foi realizada.". Se pedir um dado não informado, o servidor usa
   o "Cancelar" do resumo (volta à seleção, nada grava) e reabre o resumo (até 3 vezes).
6. Depois de gravar, relê "Meu Plano de Matrículas" na mesma sessão e devolve
   `plano_depois` e `diferenca` (`adicionados`, `removidos`, `alterados`).

Falhas antes do POST final viram erro "NADA foi gravado no SIGAA: ..."; timeout/falha no POST
final vira `resultado_incerto` (conferir com `plano_matriculas(atualizar=true)`).

## Prévia

Só lê: "Meu Plano de Matrículas" + o clique em "Realizar Matrícula" (`proibir_envio` no e2e).
Devolve o item/turma pedida, `periodo_matricula` (aberto, período, início, fim, mensagens do
SIGAA), `plano_atual` (com `indice`), `plano_depois` simulado e `avisos` (processamento da
matrícula, ausência de prioridade, desistência quando o item já está MATRICULADO, remoção de
co-requisitos, dados extras de confirmação). Problemas (token `None`): fora do período, ciência
do regulamento pendente, componente já no plano (adicionar), item de seção que a matrícula
on-line não altera (Ensino Individual, Férias), item já indeferido/cancelado, senha ausente no
servidor, data/CPF inválidos.

Identificação do item (`remover_do_plano`): índice (1..n, igual ao da prévia), código com ou
sem turma ("DIN00001", "DIN00001 turma 01", "DIN00001-01") ou trecho do nome. Ambíguo →
erro com as opções; plano vazio → erro; nome inexistente → erro com os itens; código que não
está no plano exibido → prévia com aviso (o plano mostra só o período do calendário atual) e
busca na seleção da matrícula on-line ao confirmar.

`adicionar_ao_plano` não resolve a turma na prévia (a lista de turmas só aparece depois de
"Iniciar seleção de turmas", um envio de formulário): se o componente tiver mais de uma
turma e nenhuma for informada, a execução para antes de gravar e lista as turmas
(horário, docentes, local) para uma nova prévia.

## O que ficou sem validação real

Fora do período de matrícula nada além do "fora do período" pôde ser visto. **Execução nunca
foi feita no SIGAA real** (só no `FakeSigaa`, com páginas modeladas pelos JSPs):

- instruções da matrícula on-line (datas em `span.periodo`, `h2` "Matrícula On-Line AAAA.P",
  checkbox de ciência do regulamento) e a tela de atualização obrigatória de dados;
- telas "Turmas selecionadas", lista do currículo/equivalentes, mensagens de validação e o
  resumo com "Confirme Seus Dados" (nomes reais dos campos, variantes data/CPF);
- a mensagem de sucesso e o número da solicitação;
- "Turmas já Matriculadas" / desistência durante a rematrícula;
- se o plano exibido durante a matrícula mostra o período da matrícula (o plano usa o
  calendário vigente; na renovação pode ser outro período, e a diferença fica vazia);
- "Buscar turmas abertas" (turmas fora do currículo/equivalentes) não é usado.
