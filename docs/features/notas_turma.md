# Notas da turma (Ver Notas)

Módulo: `src/sigaa_mcp/features/notas_turma.py`. Ferramenta:

- `notas_da_turma(turma, periodo=None, atualizar=False)` (somente leitura)

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (2 turmas do semestre, sem notas, e 21
turmas de 2025.1–2026.1, todas com notas). Ids `j_id_jsp_*` e `aval_<n>` abaixo são só
exemplos: mudam por versão/página/turma e **nunca** são fixados no código.

## Caminho

- Semestre atual: portal → turma (`frontEndIdTurma`) → menu lateral *Alunos > Ver Notas*
  (`formMenu`, link de texto `Ver Notas`; POST em `/sigaa/ava/index.jsf`).
- Turmas anteriores (`periodo` informado): `GET /sigaa/portais/discente/turmas.jsf` → link
  "Acessar Turma Virtual" da linha (escolhida com `turmas_anteriores.escolher_turma`) →
  *Ver Notas*. O mesmo relatório.

## Sem notas

O SIGAA devolve a **página principal da turma** (tópicos de aula etc.) com o aviso em
`#painel-erros ul.warning li`: "Ainda não foram lançadas notas." (junto, às vezes, de avisos
gerais como o de manutenção). A ferramenta devolve `notas_lancadas=false`, `unidades=[]` e as
mensagens. Sem a tabela e sem esse aviso → `SigaaError` (layout mudou).

## Relatório de notas

Página de relatório (layout de impressão, sem menu da turma):

- `#relatorio-cabecalho` com link "Turma Virtual" e `span.dataAtual` "Emitido em dd/mm/aaaa hh:mm".
- `#relatorio`:
  - `input#tipoUnid1..3` (hidden) com o método de cálculo da unidade: `P` = Média Ponderada,
    `A` = Média Aritmética, `S` = Soma das Notas (rótulos tirados do tooltip do próprio SIGAA,
    função JS `tooltipAval`). Sempre 3 inputs, mesmo com 2 unidades.
  - `h3`: `CODIGO - Nome da Disciplina (80h) - Turma: 01 (2026.1)` → `disciplina` (código, nome,
    carga horária, turma, período). Usado para conferir se o SIGAA abriu a turma pedida.
  - `div.notas > table.tabelaRelatorio` (caption "Alunos Matriculados"):
    - `thead`, 1ª linha: `Matrícula`, `Nome`, `Unid. 1` (colspan = nº de colunas da unidade),
      `Unid. 2`, ..., `Reposição`, `Resultado`, `Faltas`, `Sit.`.
    - `thead`, 2ª linha `tr#trAval` (**só existe se alguma unidade tem avaliações**): para cada
      avaliação `th#aval_<id>` com a abreviação, seguido de 4 `input` hidden
      `abrevAval_<id>`, `denAval_<id>` (nome), `notaAval_<id>` (nota máxima; vazio em média
      ponderada) e `pesoAval_<id>`; ao fim de cada unidade `th#unid` "Nota". As últimas 4
      células são vazias.
    - Sem avaliações: só a 1ª linha, cada `Unid. N` com colspan 1 (só a nota da unidade).
    - `tbody`: **uma** linha `tr.linhaPar` (a do próprio estudante): matrícula, nome e uma célula
      por coluna expandida do cabeçalho. Notas com vírgula (`7,5`), vazio quando não lançada;
      `Faltas` inteiro; `Sit.` sigla (`APR`, `REP`, `REPF`, `MATR`...).

O parser expande os `colspan` da 1ª linha, alinha com a 2ª linha e com as células do aluno;
contagens diferentes → `SigaaError`. Se houver mais de uma linha no `tbody` (outra instituição
ou visão de docente), usa só a `tr.alunoSelecionado` ou recusa: nunca lê dados de terceiros.
Matrícula e nome **não** são devolvidos.

## Retorno

`turma`, `periodo`, `notas_lancadas`, `disciplina`, `unidades[]` (`numero`, `nota`, `metodo`,
`avaliacoes[]` com `abreviacao`, `nome`, `nota`, `nota_maxima`, `peso` — peso só em média
ponderada), `reposicao`, `resultado`, `faltas`, `situacao`, `situacao_descricao`,
`media_parcial` (média aritmética das unidades já lançadas, **calculada pelo sigaa-mcp**: o
SIGAA não mostra média parcial), `observacao` (explica a media_parcial) e `mensagens`.

## Validação real

- Parser rodado nos 4 relatórios salvos (soma com 5+1 avaliações; ponderada com 3+4
  avaliações e pesos; duas turmas sem avaliações cadastradas) e nas páginas "sem notas" das
  duas turmas atuais.
- E2E (`tests/e2e/test_notas_turma.py`): turma atual (sem notas) e uma turma anterior via
  `periodo` (com notas), asserções só de formato.
