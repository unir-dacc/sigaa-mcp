# Estatísticas da turma: Situação dos Discentes e Linha do Tempo (turma virtual)

Módulo: `src/sigaa_mcp/features/estatisticas_turma.py`. Ferramentas (somente leitura, aceitam
`periodo` para turmas de semestres anteriores):

- `situacao_discentes_turma(turma, periodo=None, atualizar=False)`
- `linha_do_tempo_turma(turma, periodo=None, inicio=None, fim=None, limite=50, atualizar=False)`

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (turma atual e turmas de 2025.1/2025.2), com
conferência no fonte público do SIGAA (`ava/estatisticas.jsp`,
`br/ufrn/sigaa/ava/jsf/EstatisticasTurma.java`, `ava/Relatorios/timeline.jsp`,
`TimelineTurmaMBean.java`).

## Privacidade

- Situação dos Discentes: só percentuais agregados por situação (a página não tem nomes).
- Linha do Tempo: cada caixa traz nome, foto (`/shared/verFoto?...`) e link da página
  pública (`RedirectDocente?login=...`) de quem fez a ação: **nada disso é devolvido**. Em
  correções ("Tarefa corrigida") e remoção de respostas, o SIGAA anexa o nome do discente à
  descrição ("Trabalho - FULANO ..."): o trecho após o último " - " é removido e os detalhes
  dessas caixas também não são devolvidos.

## Situação dos Discentes (`/sigaa/ava/estatisticas.jsf`)

Caminho: turma → *Estatística > Situação dos Discentes*.

- `form` (id `j_id_jsp_*`) > `fieldset > legend` "Estatísticas da Turma" > `center > img`
  com `src="/sigaa/cewolf;jsessionid=...?img=<id>&width=650&height=400&iehack=.png"`.
  **Os números só existem na imagem** (gráfico de pizza Cewolf/JFreeChart, PNG RGBA
  650x400). O GET da imagem precisa vir logo depois da página (o produtor expira em 5 s).
- Pelo fonte (`EstatisticasTurma.produceDataset`), o dataset tem sempre as 9 situações, nesta
  ordem: APROVADO, REPROVADO (+ REPROVADO_PERIODO), REPROVADO POR FALTAS, REPROVADO POR
  MÉDIA E POR FALTAS, APROVADO POR NOTA, REPROVADO POR NOTA, REPROVADO POR NOTA E FALTAS,
  TRANCADO, MATRICULADO; os rótulos mostram o percentual com 1 casa.
- Cores = sequência padrão do JFreeChart pela ordem do dataset: (255,85,85), (85,85,255),
  (85,255,85), (255,255,85), (255,85,255), (85,255,255), (255,175,175), (128,128,128),
  (192,0,0). Fundo da área do gráfico (192,192,192); legenda abaixo em fundo branco; fundo do
  gráfico #D3E1F1. O cinza do TRANCADO é o mesmo da borda da área, do contorno das fatias,
  da sombra da pizza (deslocada para baixo/direita) e da sombra dos rótulos.
- Medição (sem dependências: PNG decodificado com `zlib`): acha a área do gráfico (fundo
  cinza), ajusta um círculo às bordas esquerda/direita das fatias (sem o cinza; escolhe o
  candidato com mais pontos no círculo e refina), percorre 3 circunferências (50/65/80% do
  raio) e conta a cor de cada ponto. Bordas serrilhadas e trechos cinzas finos (contorno)
  são divididos entre as fatias vizinhas.
- Precisão conferida em 3 gráficos reais (rótulos lidos na imagem): erro máximo de 0,2 ponto
  percentual (74,1/3,7/11,1/11,1 → 74,0/3,6/11,2/11,1; 88,4/2,3/7,0/2,3 →
  88,3/2,4/6,9/2,4; turma em andamento com fatia cinza: TRANCADO 6,3/MATRICULADO 93,8 →
  6,3/93,7). O retorno diz `aproximado: true`.
- A pizza começa às 12h na primeira situação **não nula** e segue em sentido horário.
- Retorno: `{turma, situacoes: [{situacao, percentual}] (as 9, na ordem acima), aproximado,
  observacao, mensagens}`. Sem pizza na imagem (turma sem matrículas): `situacoes: []` e a
  mensagem "O gráfico da turma não tem dados para mostrar.".

## Linha do Tempo (`/sigaa/ava/Relatorios/timeline.jsf`)

Caminho: turma → *Estatística > Linha do Tempo* → filtro de datas → "Filtrar".

- `fieldset > legend` "Linha do Tempo da Turma Virtual" e `form#formAva` com
  `table.formulario` "Filtrar por Datas": `input#formAva:Inicio` e `input#formAva:Fim`
  (dd/mm/aaaa, `t:inputCalendar`; o padrão é a data de hoje nos dois) e o botão
  `input[type=submit][value=" Filtrar "]` (nome `formAva:j_id_jsp_*`, lido da página). O POST
  vai para o `action` do form (é uma consulta; nada muda no SIGAA).
- Sem registros: `span` vermelho "Nenhum registro encontrado.". Início > fim: o SIGAA
  responde "Período Inválido: A data inicial deve ser anterior à data final." (validamos antes).
- Com registros: `div#timeline > div#timeline_col1` (caixas `div.box-conversation.box-left`,
  data em `span.dataEsq`) e `div#timeline_col2` (`box-right`, `span.dataDir`). O bean
  distribui os registros **alternadamente** (1º à esquerda, 2º à direita...), do mais
  recente ao mais antigo: o parser intercala as colunas para recuperar a ordem.
- Caixa: `span.img-student > img` (foto), `span.description-student > strong > a` (nome e
  página pública), `p > span[style="font-weight:600;"]` com o tipo ("Novo Tópico de Aula
  cadastrado:", "Nova Aula Extra cadastrada:", "Tópico de Aula removido:", "Aula Extra
  removida:", "Nova Tarefa cadastrada:", "Tarefa alterada:", "Tarefa corrigida:"...) seguido
  da descrição (cortada em 35 caracteres pelo SIGAA, com "..."), `p` "Data: dd/mm/aa H:mm"
  (ano com 2 dígitos, hora sem zero à esquerda) e `div.content` com os detalhes (HTML,
  só se publicado). Só aparecem ações dos **docentes** da turma (o bean filtra pelas pessoas
  dos docentes).
- Intervalo padrão: de 1º de janeiro do ano do período da turma (do argumento `periodo` ou
  do cabeçalho da turma) até hoje. `inicio`/`fim` aceitam dd/mm/aaaa ou aaaa-mm-dd.
- Retorno: `{turma, inicio, fim, total, por_tipo: {tipo: n}, eventos: [{data (ISO com
  -04:00), tipo, descricao, detalhes (até 300 caracteres)}], mensagens}`; `limite` (1 a 200,
  padrão 50) corta os eventos mais recentes, `total`/`por_tipo` contam todos.

## Testes

- `tests/features/test_estatisticas_turma.py`: decodificador PNG (RGB, RGBA, cinza, paleta e
  os 5 filtros), pizzas sintéticas desenhadas como as do JFreeChart (borda, sombra,
  contorno, rótulo com sombra, legenda; casos com fatia cinza grande e 100% MATRICULADO),
  HTML sintético da Linha do Tempo (sem nomes no retorno), POST do filtro e ferramentas.
- `tests/e2e/test_estatisticas_turma.py`: só formato (percentuais somando ~100, datas ISO,
  ordem decrescente, ausência de `verFoto`/`login=`).

## Sem validação real

- Tipos de evento vistos no real: Novo/alterado/removido de Tópico de Aula, Aula Extra,
  Arquivo e Tarefa, e "Tarefa corrigida". Outros (questionário, fórum, "Resposta ...
  removida") vêm só do fonte; o tratamento de nome de discente nesses casos segue o fonte.
- Gráfico com fatia TRANCADO grande (30%+) ou turma sem matrículas: só com imagens
  sintéticas (TRANCADO de 2,3% e 6,3% foi conferido no real).
