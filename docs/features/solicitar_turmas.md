# Feature: solicitar_turmas

Módulo: `src/sigaa_mcp/features/solicitar_turmas.py` (helpers em
`features/_formularios_ensino.py`). Mapeado em **16/12/2026** no SIGAA da UNIR v4.19.16
(portal do discente beta), conta de graduação **fora do período** de turma específica/férias
e com programas de pós-graduação em matrícula, e nas JSPs/beans públicos do SIGAA
(`andersonbr/kiiuedyfpfdmdlodkd`: `SolicitacaoEnsinoIndividualMBean`,
`MatriculaTurmaPosMbean`, `graduacao/solicitacao_ensino_individual/*.jsp`,
`graduacao/matricula/pos/*.jsp`). Nenhum dado pessoal registrado aqui.

Decisão do usuário (16/12/2026): o MCP deve permitir solicitar turma específica, de férias e
de pós-graduação.

| Ferramenta | Anotação | Origem |
|---|---|---|
| `formulario_solicitacao_turma(tipo, componente=None, programa=None, atualizar=False)` | `SOMENTE_LEITURA` | Solicitar Turma Específica / de Férias (busca do componente); Solicitar Matrícula em Turma de Pós-graduação (programas e turmas abertas) |
| `solicitar_turma(tipo, componente, programa=None, turma=None, justificativa=None, data_nascimento=None, cpf=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem → Confirmar Solicitação |
| `cancelar_solicitacao_turma(tipo, componente, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Visualizar Solicitações Enviadas > ícone "Cancelar Solicitação" (específica/férias) |

`tipo`: `especifica`, `ferias` ou `pos_graduacao` (aceita "Turma Específica", "férias",
"pós-graduação"...). Conferência: `andamento_solicitacoes(tipos=["turma_especifica"|
"turma_ferias"], atualizar=true)` (feito automaticamente após confirmar, em `conferencia`) e
`comprovante_solicitacao_pos_graduacao(atualizar=true)`. Cache `solicitar_turmas:`.

## Abrir as telas não grava nada (conferido nas fontes)

- "Solicitar Turma Específica" (`iniciarEnsinoIndividualizado`) e "Solicitar Turma de Férias"
  (`iniciarFerias`): conferem período/vínculo/integralização (75% para turma específica) e
  encaminham para `form.jsp`;
- "Buscar" (`buscarComponente`) e o ícone "Selecionar Turma"
  (`selecionarComponenteSolicitacao`): só consultam e montam a tela de confirmação;
- pós: "Solicitar Matrícula" (`iniciarSolicitacaoMatriculaPos`) e o clique no programa
  (`selecionarPrograma`) só listam; "Adicionar Turmas" (`selecionarTurmas`) e "Confirmar
  seleção" (`submeterSolicitacoes`) mexem só na seleção da sessão e validam.

Gravam: "Confirmar Solicitação" (`submeterSolicitacao` / `confirmarSubmissaoSolicitacao`) e o
ícone "Cancelar Solicitação" de `lista.jsp` (`cancelarSolicitacao`, direto).

## Turma específica / de férias (`/sigaa/graduacao/solicitacao_ensino_individual/`)

No real, fora do período, os dois itens voltam ao portal com "Ops! O período oficial para
Solicitação de Ensino Individualizado é de à" (datas vazias no calendário) e "Ops! O período
para solicitação de turma de férias não esta definido no calendário acadêmico".

- **`form.jsf`**: `#ajuda.descricaoOperacao` (regras), `form#formBusca` com rádios
  `paramBusca` (`codigo`/`nome`), `formBusca:codigo` (maxlength 7), `formBusca:nome` (mín. 3
  letras) e "Buscar". Turma específica: só componentes **obrigatórios** do currículo
  (ou equivalentes, "Cumpre ..."); férias: qualquer componente (exceto bloco);
- resultado: `table.listagem` caption "Componentes Curriculares Encontrados" (`Código | Nome
  ("NOME - 60h") | Ativo | ícone`), dentro de `form#selecionarTurma` (aninhado em `tbody`),
  ícone `input[type=image][title="Selecionar Turma"]` (desabilitado se inativo);
- **`confirma_solicitacao.jsf`**: "Por favor, confirme com calma os dados", tabela "Dados
  Gerais do Componente Curricular" (`th` Código/Nome/Tipo/CH/pré e co-requisitos/ementa) e
  "Confirmar Solicitação" | "<< Voltar" | "Cancelar". A versão pública **não pede
  justificativa nem horário** (a sugestão de horário está desligada). Turma específica com
  turma individual já aberta vai para `matricula_extraordinaria_individual.jsp` (outro fluxo:
  nada enviado);
- **`concluido.jsf`**: "Solicitação cadastrada com sucesso!", `Nº Solicitação`, componente,
  data e situação;
- **`lista.jsf`** (Visualizar Solicitações Enviadas): `Componente | Data Solicitação |
  Situação` e, se pendente, `<form>` com `input[name=id]` + ícone "Cancelar Solicitação"
  (`confirm()` no navegador); sucesso: "A solicitação de turma de ... foi cancelada com
  sucesso!".

**Fluxo de `solicitar_turma`** (específica/férias): a prévia só abre a tela (o período é
conferido pelo SIGAA) e exige o **código** do componente (nome → use
`formulario_solicitacao_turma(tipo, componente=nome)`). `executar` busca pelo código,
seleciona o componente **ativo com o código exato**, confere o código na tela de confirmação
e clica "Confirmar Solicitação". Campo desconhecido na confirmação = nada enviado; campo de
justificativa (se existir) recebe `justificativa` (`justificativa_enviada` no retorno).

## Matrícula em turma de pós-graduação (`/sigaa/graduacao/matricula/pos/`)

- **`opcoes_programas_pos.jsf`** (visto no real): "Lista de Programas com Matrículas Abertas"
  com links `a.linkTurma` (`jsfcljs` com `idUnidade`; nome + ícone); vazio: "Nenhum programa
  no período de matrícula localizado.";
- **`turmas_abertas.jsf`** (visto no real): `table#lista-turmas-extra` "Turmas Abertas
  Encontradas": linhas `tr.periodo` (programa), `tr.disciplina` ("CÓDIGO - NOME") e
  `tr#turma_<id>TR` com `input[type=checkbox][name=selecaoTurmas][value=<id>]` (marcado e
  desabilitado = já está na solicitação; ausente = não pode matricular) e `Turma | Docente(s)
  | Tipo | Horário | Local | Capacidade`; "Adicionar Turmas" (`form:botaoAdiiconarTurmas`,
  grafia do SIGAA, ou `form:cmdTurmas` imagem);
- **`turmas_selecionadas.jsf`** (fontes): `Turma | Comp. Curricular (colspan 2) | CH | Ações`
  e, no topo, "Confirmar seleção" (`formBotoesSuperiores:linkSubmissao`);
- **`resumo_solicitacoes.jsf`** (fontes): `form#formConfirmacaoMatricula` com `Turma |
  Componente Curricular | Local | Horário`, `confirma_senha.jsp` e `btnConfirmar`; sucesso:
  `div.alert-success` "Solicitação de Matrícula N° 00012".

**Fluxo** (pós): a prévia escolhe o programa (trecho do nome) e a turma do componente
(código/nome; `turma` se houver mais de uma) e lista as turmas já solicitadas;
`executar` adiciona a turma, confere a seleção, "Confirmar seleção", confere que o resumo
tem exatamente as turmas já solicitadas + a nova, preenche a senha e confirma.

O cancelamento da solicitação de pós (remover a turma e reenviar) **não** é feito pelo MCP.

## Sem validação real

- Execução de qualquer escrita (só as prévias foram validadas no real; a execução, só no
  `FakeSigaa` com páginas modeladas pelas JSPs);
- telas de turma específica/férias dentro do período (busca, confirmação, conclusão, lista
  com solicitações e cancelamento), presença de justificativa/horário na UNIR;
- pós: "Adicionar Turmas", turmas selecionadas, resumo, variantes de "Confirme Seus Dados" e
  mensagem de sucesso.
