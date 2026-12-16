# Feature: mobilidade

Módulo: `src/sigaa_mcp/features/mobilidade.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação **sem editais no ano e sem
inscrições** (páginas vistas só no estado vazio). Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `editais_mobilidade(ano=None, tipo=None, atualizar=False)` | `SOMENTE_LEITURA` | Relações Internacionais > Mobilidade > Editais de Mobilidade > Realizar Inscrição (só a lista) | 2 (+1 com filtros) |
| `minha_mobilidade(ano=None, tipo=None, status=None, atualizar=False)` | `SOMENTE_LEITURA` | ... > Visualizar Inscrição/Processo de Mobilidade | 3 a 4 |

Cache `mobilidade:*`. Os links são procurados dentro do `li` da seção "Editais de
Mobilidade" (`_consultas_portal.link_na_secao`).

## ⛔ Nunca clicar

O ícone "Realizar Inscrição" (`seta.gif`) de cada edital. O item de menu de mesmo nome só
**abre a lista** de editais (nada é criado); apenas o formulário de busca é enviado.

Desde 16/12/2026 a inscrição em edital existe como **escrita com prévia + confirmação** em
outro módulo (`inscrever_edital_mobilidade`: [inscricao_mobilidade.md](inscricao_mobilidade.md));
este módulo de consulta continua sem clicar no ícone.

## Páginas

- **Lista de editais** (`/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf`, h2
  "Portal do Discente > Realizar Inscrição"): texto "Na listagem inicial abaixo são exibidos
  todos os editais de seleção do ano atual...". `form#formListaEditais` (caption "Filtrar
  Editais de Moblidade"): `checkPrograma` + `nivelTurma` (select vazio), `checkTipo` +
  `tipoMobilidade` (1 = MOBILIDADE INTERNACIONAL - ESTUDANTES DESTA IES, 2 = MOBILIDADE
  NACIONAL - ...), `chkAno` (marcado) + `filtroAno` (ano atual), botões `buscarEdital`
  ("Buscar") e `CancelarBusca`. Os selects/ano têm `A4J.AJAX.Submit` em onchange/onfocus
  (ignorado: o POST normal funciona). Segundo form (`j_id_jsp_*`) com a legenda
  "Visualizar Edital"/"Realizar Inscrição" e a tabela. Sem editais: "Ops! Não foram
  encontrados resultados para a busca com estes parâmetros.".
- **Visualizar Inscrição/Processo** (`/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf`):
  `form#busca` com checkboxes `filtrarPrograma`/`filtrarTipo`/`filtrarStatus`/`filtrarAno` e
  campos `programa` (select vazio), `tipo` (1/2), `status` (INSCRIÇÃO SUBMETIDA, DEFERIDA,
  INDEFERIDA, CANCELADA, CANDIDATO ELIMINADO, CANDIDATO SELECIONADO), `filtroAno`; botões
  `buscarInscricoes` e `CancelarBusca`. Sem filtro marcado: "Ops! Selecione uma das opções
  para a busca." — por isso, sem filtros, a ferramenta consulta cada tipo de mobilidade
  (usando o ViewState da resposta anterior). Sem inscrições: "Ops! Não foram encontrados
  resultados para a busca com estes parâmetros.".

A escolha de opção aceita texto parcial ("nacional" casa só com "MOBILIDADE NACIONAL", por
palavra inteira, não com "INTERNACIONAL").

## Sem validação real (formato presumido)

- Tabelas de editais e de inscrições com dados: lidas como `table.listagem` com cabeçalho
  dinâmico; colunas de ícones (sem rótulo) e pessoais (Discente, Matrícula...) ficam de
  fora. Ao juntar os dois tipos, cada inscrição ganha "Tipo de Mobilidade" se a coluna não
  existir.
- Visualizar Edital (detalhe) não é aberto.
