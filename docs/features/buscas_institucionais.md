# Feature: buscas_institucionais

Módulo: `src/sigaa_mcp/features/buscas_institucionais.py`. Mapeado em **15/12/2026** no SIGAA
da UNIR v4.19.16, portal do discente (beta). Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `defesas_pos_graduacao(termo, tipo, nivel, programa, docente, data_inicio, data_fim, limite=30, atualizar)` | `SOMENTE_LEITURA` | Outros > Produções Intelectuais > Consultar Defesas de Pós-graduação | 3 |
| `acervo_docentes(termo=None, limite=30, atualizar)` | `SOMENTE_LEITURA` | Outros > Produções Intelectuais > Acervo dos Docentes | 2 (+1) |
| `carga_horaria_docente(docente, ano, mes_inicio, mes_fim, atualizar)` | `SOMENTE_LEITURA` | Outros > Relatório de Carga Horária Docente | 5 (3 se ambíguo) |

Só formulários de **busca/relatório** são enviados. Cache `buscas:*`.

Outras buscas do inventário **não** estão aqui para não duplicar: cursos e unidades já estão
em `consultas_gerais`; atividades de campo em `atividades_campo`; ações de extensão,
projetos de pesquisa/monitoria e ações associadas estavam sendo mapeados por outras
features (extensão, pesquisa, monitoria, ações associadas).

## Consultar Defesas de Pós-graduação

`/sigaa/stricto/banca_pos/consulta_defesas.jsf`, h2 "Portal do Discente > Consulta Bancas de
Defesas", `form#formulario`. Cada filtro tem um checkbox:

| Filtro | Checkbox | Campo |
|---|---|---|
| Programa | `checkPrograma` | `programa` (select, ~50 programas, inclusive "(INATIVA)") |
| Tipo da banca | `checkTipoBanca` | radio `tipoBanca` 1 = Qualificação, 2 = Defesa |
| Nível | `checkNivelEnsino` | radio `nivelEnsino` D = DOUTORADO, E = MESTRADO |
| Data início / fim | `checDataInicio` / `checDataFim` | `dtInicio` / `dtFim` (dd/mm/aaaa; o onchange do fim marca o checkbox do início) |
| Docente / Discente / Título | `checkDocente` / `checkDiscente` / `checkTituloTrabalho` | texto (maxlength 60) |
| Videoconferência | `checkVideoConferencia` | radio true/false |
| Ordenar por | — | radio `ordenacao` 1 Discente, 2 Data da Banca, 3 Ano-Período de Ingresso |

Botões `buscar` ("Buscar") e `cancelar`. Os rótulos dos radios vêm de `label[for]`; a
ferramenta nunca usa o filtro Discente e ordena por data. Sem filtros, busca os próximos 30
dias (1º/11 a 31/12/2026 trouxe 163 bancas).

Resultado: `table.listagem` caption "Resultado da Busca (N)", `thead` com 2 linhas
("Matrícula | Nome(colspan 2) | ..." e " | Tipo | Título do Trabalho | Data | | "). Corpo
agrupado por programa (`td.subFormulario[colspan=6]`); cada banca = 2 `tr` com a mesma classe
(`linhaPar`/`linhaImpar`): 1ª com `td[style*=bold]` matrícula, nome + "(NÍVEL)" e nível; 2ª
com tipo (QUALIFICAÇÃO/DEFESA), título, data e o ícone "Visualizar" (`jsfcljs` com
`idBancaPos`). **Matrícula e nome do discente são descartados**; só o nível é lido da 1ª
linha. Um mesmo discente pode ter mais de uma linha de trabalho (qualificação e defesa).

**Ordenado por "Data da Banca"** (o que a ferramenta usa), o layout muda: não há coluna
Data; dentro de cada programa surgem linhas `td.subFormulario` "Bancas do dia dd/mm/aaaa",
que **só se repetem quando a data muda** (um programa novo pode herdar a data anterior); a
linha do discente não tem a coluna de nível (só "NOME (NÍVEL)"). O agrupamento continua por
programa, então a ferramenta reordena o resultado cronologicamente.

## Acervo dos Docentes

O clique devolve a página de erro do SIGAA (`#painel-erro #mensagem-erro h3`
"Comportamento Inesperado!", "A Diretoria de Tecnologia da Informação já foi notificada...").
A ferramenta devolve `erro` explicando que a falha é do próprio SIGAA.

**Sem validação real**: se a página voltar a funcionar, lê `table.listagem` com cabeçalho
dinâmico e filtra por `termo`; se houver formulário com um campo de texto e botão
Buscar/Pesquisar/Consultar/Filtrar, envia a busca com o termo.

## Relatório de Carga Horária Docente

`/sigaa/extrator/lista_publica.jsf`, h2 "... > Relatório de Carga Horária Docente",
`form#form`: `nomeDocente` (autocomplete RichFaces `form:sbDocente`, `minChars` 1),
`sbDocente_selection` (oculto), `selectMesInicio`/`inputAnoInicio` e
`selectMesFinal`/`inputAnoFinal`, botões `btnGerar` ("Emitir Relatório") e `btnCancelar`.

Fluxo (ids do suggestionbox lidos do script `new Richfaces.Suggestion(...)`):

1. sugestão (AJAX): campos + `nomeDocente=<consulta sem acento>`, `inputvalue`,
   `AJAXREQUEST=form:orientadorDocente`, `ajaxSingle=form:sbDocente`,
   `form:sbDocente=form:sbDocente` → XHTML com `table#form:sbDocente:suggest`,
   `tr.richfaces_suggestionEntry` (td oculto com o nome, SIAPE, nome). O SIAPE não é
   devolvido. Sem resultado e com 2+ palavras, tenta `%palavra1%palavra2`.
2. seleção (AJAX `onselect`): `nomeDocente=<nome>`, `sbDocente_selection=<índice>` e o
   parâmetro `form:sbDocente:j_id_jsp_*` do onselect.
3. "Emitir Relatório" com o período.

Resultado: `div#grupos > div.aba` (`h3`: Carga Horária de Aulas / de Atividades Auxiliares
ao Ensino / de Orientações Acadêmicas / de Projetos Internos / de Atividades
Administrativas) `> div.tab` (`label` "1.5 - Aulas em Cursos de Graduação"...) com
`table.listagem` (Descrição | Período | CH Semanal | CH Total) ou `th[colspan=6]` "Nenhuma
carga horária encontrada"; os subgrupos de Auxiliar ao Ensino vêm sem tabela.

**Privacidade**: as descrições de **Orientações** são "<matrícula> - <nome do estudante>";
projetos e cargos também identificam pessoas. Por isso só o grupo de **Aulas** é detalhado
(componente/turma, período, CH); nos outros grupos saem apenas `quantidade` e `ch_total` por
subgrupo. Nome ambíguo → `docente_encontrado: false` + `candidatos` (só nomes).
