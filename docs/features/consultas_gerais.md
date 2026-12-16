# Feature: consultas_gerais

Módulo: `src/sigaa_mcp/features/consultas_gerais.py`. Mapeado em **15/12/2026** no SIGAA da
UNIR v4.19.16, portal do discente (beta), conta de graduação. Nenhum dado pessoal registrado
aqui (docentes e coordenadores aparecem nas páginas, mas os exemplos abaixo são fictícios).

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `consultar_componente(codigo_ou_nome, incluir_programa=True, atualizar=False)` | `SOMENTE_LEITURA` | Consultas Gerais > Consultar Componente Curricular → busca → "Detalhar Componente Curricular" + "Programa Atual do Componente" | 4–6 |
| `estrutura_curricular(curriculo=None, atualizar=False)` | `SOMENTE_LEITURA` | Consultar Estrutura Curricular (navegação de `integralizacao.buscar_estrutura`) | ~5 |
| `optativas_disponiveis(curriculo=None, verificar_oferta=False, periodo=None, atualizar=False)` | `SOMENTE_LEITURA` | Estrutura curricular + Consultar Minhas Notas (+ Consultar Turma, 1 busca por optativa disponível, até 20) | ~7 (+2+N) |
| `consultar_turmas_ofertadas(componente=None, periodo=None, docente=None, curso=None, horario=None, local=None, situacao=None, tipo=None, atualizar=False)` | `SOMENTE_LEITURA` | Consultas Gerais > Consultar Turma | 3 |
| `consultar_curso(nome=None, atualizar=False)` | `SOMENTE_LEITURA` | Consultas Gerais > Consultar Curso | 3 |
| `unidades_academicas(nome=None, tipo=None, somente_ativas=True, atualizar=False)` | `SOMENTE_LEITURA` | Consultas Gerais > Consultar Unidades Acadêmicas | 3 |

Todas só enviam **formulários de busca** (nada é solicitado nem alterado). Cache:
`consultas:<prefixo>:<argumentos normalizados>` (TTL padrão).

## Menu

Portal beta, `form#form`, todos `jsfcljs` localizados pelo texto:

```
Ensino > Consultas Gerais
├─ Consultar Curso                   → consultar_curso
├─ Consultar Componente Curricular   → consultar_componente
├─ Consultar Estrutura Curricular    → estrutura_curricular / optativas_disponiveis
├─ Consultar Turma                   → consultar_turmas_ofertadas
└─ Consultar Unidades Acadêmicas     → unidades_academicas
```

## Mensagens (descoberta geral)

As buscas sem resultado mostram a mensagem em `#painel-mensagens div.alert.alert-warning
div.conteudo ul > li` (ul **sem classe**), **no mesmo `<ul>`** do aviso global ("O sistema
será reiniciado às 22:00..."). `parsers.extract_messages` não lê esses itens (pula o
`div.alert` porque contém `li`, e o `ul` não tem classe `erros/info/warning`). O módulo usa
`consultas_gerais.mensagens()`, que acrescenta `#painel-mensagens li` sem os avisos globais.
Sugestão para o núcleo: incluir `#painel-mensagens li` em `_SELETOR_MENSAGENS` (o tipo vem
da classe do `div.alert`).

## Consultar Componente Curricular

`/sigaa/geral/componente_curricular/busca_geral.jsf`, `form#formBusca`:

| Campo | Tipo | Uso |
|---|---|---|
| `formBusca:checkNivel` + select `formBusca:j_id_jsp_*` | checkbox **marcado** + select (G = GRADUAÇÃO selecionado) | mantido |
| `formBusca:checkCodigo` + `input[type=text]` na mesma `tr` (`j_id_jsp_*`) | código | código (regex `^[A-Z]{2,6}\d{2,6}`) |
| `formBusca:checkNome` + `input` na mesma `tr` | nome da disciplina | demais termos (sem acento funciona) |
| `checkPreRequisito`, `checkCoRequisito`, `checkEquivalencia` (+ autocomplete), `checkPeriodoEquivalencia`, `checkUnidade`/`unidades`, `checkTipo`/`tipos`, `checkModalidade`/`modalidades` | filtros | não usados |
| `formBusca:checkRel` | relatório | nunca marcado |
| `formBusca:btnBuscar` / `btnCancelar` | submit | só "Buscar" |

Os campos de texto têm nome `j_id_jsp_*`: o módulo os acha pela `tr` do checkbox que os
habilita.

**Resultado** (POST para `/sigaa/graduacao/componente/lista.jsf`): `table.listagem`,
caption "Componentes Curriculares Encontrados (n)", cabeçalho Código | Nome | CH Total |
Tipo | Mod. Educação | Ativo | (ícones). As linhas ficam dentro de
`form#detalharComponenteCurricular` (aninhado na tabela). Ícones por linha:

- `a[title="Detalhar Componente Curricular"]` (`img view.gif`, parâmetro `id`);
- `a[title="Programa Atual do Componente"]` (`img report.png`, parâmetro `idComponente`),
  ausente se não houver programa.

Sem resultados: `ul.erros`/alerta "Não foram encontrados resultados para a busca com estes
parâmetros." (devolvido em `mensagens`). Nome ambíguo (vários resultados sem um nome igual
único): a ferramenta devolve só a lista e pede o código. Os dois cliques (detalhe e
programa) usam o ViewState da mesma página de resultado (o SIGAA aceita).

**Detalhe** (`/sigaa/graduacao/componente_graduacao/view.jsf`, h2 "Resumo do Componente
Curricular"): `table.visualizacao` (caption "Dados Gerais do Componente Curricular") com
`th`/`td`. **A página vem sem alguns acentos** ("Cdigo:", "Pr-Requisitos:",
"Equivalncias:", "Matriculvel On-Line:"): os rótulos são casados por regex tolerante e os de
`outros` são restaurados quando conhecidos.

- Requisitos/equivalências: expressão com `<ACRONYM title="CÓDIGO - Nome">CÓDIGO</ACRONYM>`,
  ex.: `( ( ABC0001 ) OU ( ABC0002 ) )`; "-" = nenhum.
- `table.subFormulario` caption "Cargas Horárias": `td.box` (rótulo + ícone de ajuda com
  `div.popUp`) e valor "80h"; "Total de Carga Horária do Componente" → `ch_total`.
- "Referências" (Tipo de Material, Descrição; grupos `tr.infoaltrem`) — não usado (vem do
  programa).
- "Outros componentes que têm esse componente como equivalente": `td` "CÓDIGO - Nome".
- "Histórico de Pré-Requisitos"/"Histórico de Equivalências" — não usados.
- `table#listaCurriculosComponente` (caption "Currículos"): `td.colCodigo` (código e
  ano.período), `td.colMatriz`, `td.colObg` (Sim/Não), `td.colPeriodo` (0 = sem período),
  `td.colAtivo`.

**Programa** (`/sigaa/graduacao/componente_programa/programa_relatorio.jsf`): mesma página de
"Visualizar Programa" da turma virtual; parseada por `plano_curso.parse_programa`
(ano-período, objetivos, conteúdo, referências `#listaIndicacoesBasicas/Complementares`).

## Consultar Estrutura Curricular

Veja `docs/features/integralizacao.md` (form `busca`, lista de estruturas, relatório).
`estrutura_curricular` agrupa os componentes do relatório pelas seções `tr.tituloRelatorio`
"Nº Nível" (= período sugerido), com "Componentes Optativos" e "Componentes Complementares"
à parte. `optativas_disponiveis` cruza os optativos com o relatório de notas (situação
`aprovado`, `em_andamento`, `sem_aprovacao`, `nao_cursado`) e devolve a CH optativa pendente
oficial do SIGAA.

## Consultar Turma

`/sigaa/ensino/turma/busca_turma.jsf`, `form#form` (nomes estáveis):

| Campo | Uso |
|---|---|
| `form:checkNivel` (marcado) + `form:selectNivelTurma` (G) | mantido |
| `form:checkAnoPeriodo` (marcado) + `form:inputAno`/`form:inputPeriodo` | vem com o período atual; `periodo` sobrescreve |
| `form:checkCodigo` + `form:inputCodDisciplina` | código exato (prefixo "ABC" **não** funciona) |
| `form:checkDisciplina` + `form:inputNomeDisciplina` | nome (parcial, sem acento ok) |
| `form:checkDocente` + `form:inputNomeDocente`, `form:checkHorario` + `form:inputHorario`, `form:checkLocal` + `form:inputLocal`, `form:checkCodigoTurma` + `form:inputCodTurma` | filtros de texto |
| `form:checkUnidade` + `form:selectUnidade` | não usado |
| `form:checkCurso` + `form:selectCurso` ("Ofertadas ao curso") | `curso`; **na UNIR não trouxe turmas** para o curso testado |
| `form:checkSituacao` + `form:selectSituacaoTurma` (A DEFINIR DOCENTE, ABERTA, AGUARDANDO HOMOLOGAÇÃO, CONSOLIDADA) | `situacao` |
| `form:checkTipo` + `form:selectTipoTurma` (TODAS, REGULAR, FÉRIAS, ENSINO INDIVIDUAL) | `tipo` |
| `form:checkModalidade`, `form:checkConvenio`, `form:checkRel`, `form:checkRelDep`, `form:checkOrdenacao` | nunca marcados |
| `form:buttonBuscar` | submit |

Exige ao menos um filtro entre componente, docente, curso, horário e local (sem isso a
busca traria todas as turmas da instituição).

**Resultado**: a mesma página com o formulário (permite nova busca com 1 POST) e
`table#lista-turmas.listagem` (caption "Turmas Encontradas (n)"), cabeçalho Ano Período |
(turma) | Docente(s) | Tipo | Modalidade | Situação | Horário | Local | Mat./Cap. | (menu).
`tr.destaque` = componente ("CÓDIGO - Nome <small>(GRADUAÇÃO)</small>"), seguida das turmas
(`tr.linhaPar/linhaImpar`): "Turma 01" (`a` com `PainelTurma.show(id)`, popup AJAX não
usado), docente "NOME (60h)" (vários separados por `<br>`), horário "24M12 (dd/mm/aaaa -
dd/mm/aaaa)", "19/45 alunos" (matriculados/capacidade; `vagas` = diferença, nunca negativa).
`tr#trOpcoes<id>` (oculta) tem links de processamento/visualizar turma — ignorada.

Sem resultados: `#painel-mensagens div.alert-warning ul li` "Nenhuma turma encontrada de
acordo com os critérios de busca informados." (veja "Mensagens").

## Consultar Curso

`/sigaa/geral/curso/busca_geral.jsf`, `form#busca`: `busca:niveis` (G), radio `paramBusca`
(`nome` | `todos`, marcado), `busca:param1` (nome), botão "Buscar" com nome `j_id_jsp_*`
(achado pelo `value`). Resultado: `table.listagem` "Lista de cursos encontrados": Curso |
Nível | Coordenador. Nome com menos de 3 letras: "O nome deve possuir no mínimo 3
caracteres". Sem nome: todos (~110 cursos de graduação).

## Consultar Unidades Acadêmicas

`/sigaa/geral/unidade/busca_geral.jsf`, `form#formBuscaUnidade`: radio `paramBusca`
(`nome` | `tipo`), `paramNome`, select `tipo` (Centro Acadêmico, Departamento, Escola,
Programa de Pós-Graduação, Coordenação de Curso...), checkbox `checkAtivo` (marcado, sem
`value` → "on") + radio `j_id_jsp_*` (`true`/`false`), `paramRelatorio` (nunca), botão
`btnBuscar`. A busca por nome compara sem acento (os nomes das unidades são cadastrados sem
acento). Resultado: `table.listagem` "Lista de Unidades Acadêmicas (n)": Código | Unidade |
Sigla | Tipo | Ativa (SIM/NÃO). Vazio: "Nenhuma unidade acadêmica encontrada de acordo com
os critérios de busca informados."

## Validação real (15/12/2026)

- Todas as ferramentas foram chamadas no SIGAA real (e2e e servidor MCP via stdio).
- `verificar_oferta` foi validado (2 + 1 POST por optativa; a página de resultado é
  reaproveitada para a busca seguinte).
- **Sem validação real**: componente com co-requisito; componente sem o ícone de programa
  (a conta só viu componentes com programa); programa servido como arquivo; filtros
  `situacao`/`tipo` combinados com resultados; `curso` com resultados (o filtro "Ofertadas
  ao curso" não retornou turmas na UNIR).
