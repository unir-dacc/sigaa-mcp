# Feature: solicitacoes_academicas

Módulo: `src/sigaa_mcp/features/solicitacoes_academicas.py`. Mapeado em **15/12/2026** no
SIGAA da UNIR v4.19.16, portal do discente (beta), conta de graduação **sem nenhuma
solicitação** (todas as páginas foram vistas só no estado vazio). Nenhum dado pessoal
registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `andamento_solicitacoes(tipos=None, atualizar=False)` | `SOMENTE_LEITURA` | 6 itens de consulta do menu Ensino (abaixo) | até 12 |

Somente consulta: só cliques `jsfcljs` nos itens "Exibir..."/"Visualizar..." (nenhum
formulário é enviado; o e2e usa `proibir_envio`). Cache `solicitacoes:<tipos>`.

## ⛔ Nunca clicar

Solicitar Turma Específica / de Férias, Emitir Comprovante de Solicitações, Iniciar
Solicitação de Trancamento Geral, Solicitar Reposição de Avaliação, Trancar, e os ícones
"Cancelar Solicitação" das listas. O módulo só conhece os 6 links abaixo e recusa qualquer
texto com "solicitar/trancar/iniciar/cancelar/remover/excluir".

Desde 16/12/2026 essas ações existem como **escritas com prévia + confirmação** em outros
módulos: turma específica/de férias/de pós-graduação em
[solicitar_turmas.md](solicitar_turmas.md), trancamento parcial/geral e cancelamento em
[trancamento.md](trancamento.md), reposição de avaliação em
[reposicao_avaliacao.md](reposicao_avaliacao.md); os comprovantes ficam em
[comprovantes_solicitacoes.md](comprovantes_solicitacoes.md). Este módulo de consulta continua
sem clicar nesses itens.

## Menu e tipos

Os itens ficam em submenus `<li><a href="#">Seção</a><ul>...</ul></li>` do menu Ensino.
"Visualizar Solicitações Enviadas" aparece **duas vezes** (Turma Específica e Férias): o link
é escolhido dentro do `li` da seção (`link_na_secao`).

| `tipo` | Seção | Link |
|---|---|---|
| `trancamento_parcial` | Trancamento Parcial de Matrícula | Exibir Andamento do Trancamento Parcial |
| `trancamento_periodo_suplementar` | Trancamento Parcial de Matrícula | Exibir Andamento do Trancamento em Período Suplementar |
| `trancamento_geral` | Trancamento Geral | Exibir Solicitações de Trancamento Geral |
| `reposicao_avaliacao` | Reposição de Avaliação | Exibir Solicitações |
| `turma_especifica` | Solicitar Turmas Específicas | Visualizar Solicitações Enviadas |
| `turma_ferias` | Solicitações de Turma de Férias | Visualizar Solicitações Enviadas |

## Páginas (estado vazio, real)

- **Trancamento parcial / período suplementar**: voltam ao **portal** com
  `#painel-mensagens div.alert-danger` "Ops!" e `ul > li` (sem classe):
  "Você não realizou nenhuma solicitação de trancamento." / "Não foi possível identificar o
  calendário acadêmico vigente para iniciar esta operação". Como a resposta é o portal, o
  módulo a usa para o próximo clique (economiza um GET).
- **Trancamento geral** (h2 "Portal do Discente > Solicitações de Trancamento Geral"): alerta
  "Ops! Nenhuma Solicitação de Trancamento Geral cadastrada para o Discente informado.",
  `table.visualizacao.bg-claro` com Matrícula/Discente/Curso/Status/Tipo (**ignorada**: dados
  pessoais) e uma `table.listagem` com a linha "Nenhuma Solicitação de Trancamento Geral
  Cadastrada.".
- **Reposição de avaliação** (h2 "... > Reposição de Avaliação > Exibir Solicitações"):
  texto explicativo e `form#form table.listagem` caption "Lista de Solicitações", cabeçalho
  `th`: Data da Solicitação | Discente | Curso | Avaliação | Data da Avaliação | Status |
  (2 colunas de ícones). Vazio: `tr > td[colspan=8] > i` "Nenhum Solicitação Cadastrada.".
  O texto diz que só é possível cancelar com status CADASTRADA.
- **Turma específica / de férias** (`/sigaa/graduacao/solicitacao_ensino_individual/lista.jsf`,
  h2 "Portal do Discente > Solicitações de Turma Específica|de Férias"): texto com o
  significado das situações (Pendente, Cancelada, Solicitação Negada, Atendida - Turma
  criada, Turma Negada, Turma Solicitada), legenda `div.infoAltRem` "Cancelar Solicitação" e,
  vazio, `div[style*=italic]` "Você não realizou nenhuma solicitação de [de] Férias|Específica
  neste período." (só o período atual).

## Parser

`parse_solicitacoes(html)`: se a resposta é o portal (tem os links do menu), devolve só as
mensagens. Senão lê todas as `table.listagem` com o cabeçalho dinâmico (`thead` `th`/`td`,
`colspan` expandido): cada linha com 2+ células vira `Solicitacao` com `campos` (rótulo do
SIGAA → texto), sem colunas pessoais (Discente, Aluno, Nome, Matrícula, CPF, E-mail) nem
células vazias (ícones); atalhos `data` (1ª coluna "Data..."), `situacao` ("Situação"/
"Status") e `parecer` ("Parecer", "Justificativa", "Observação", "Motivo", "Resposta").
Linha única com `colspan` vira mensagem. Mensagens: `extract_messages` + `#painel-mensagens
li` (sem avisos globais) + `div` em itálico com "não/nenhum".

Um link ausente ou erro numa das páginas vira `erro` só daquele grupo; os demais continuam.

## Sem validação real

A conta não tinha solicitações: o formato das listas **com dados** (colunas de trancamento
parcial/geral e de turma específica/férias) não foi visto. O parser é genérico (cabeçalhos
dinâmicos); os testes usam o cabeçalho real da reposição de avaliação e cabeçalhos
plausíveis para os demais. Se uma página com dados usar outra estrutura (ex.:
`table.visualizacao` em vez de `listagem`) e não houver mensagem, o grupo vem com `erro`
("sem lista nem mensagem reconhecível") em vez de uma lista vazia silenciosa.
