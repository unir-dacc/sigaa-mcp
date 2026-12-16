# Inventário de funcionalidades do SIGAA (portal do discente)

Levantamento feito em **15/12/2026** navegando por todos os menus do portal do discente da UNIR
com uma conta de estudante de graduação (somente leitura: nenhum formulário foi enviado).
Versão: **SIGAA v4.19.16** (rodapé "SigBoss1 - v4.19.16"), portal **beta**
(`/sigaa/portais/discente/beta/discente.jsf`). Stack: JSF 1.2 + RichFaces 3.3.3, Prototype.js.

> Nenhum dado pessoal foi registrado aqui: só a **estrutura** (campos, colunas, mensagens).
> Ids `j_id_jsp_*` mudam por sessão/versão: localize links pelo texto visível.

## Legenda

**Tipo**: consulta · documento (HTML de impressão ou PDF com código de verificação) ·
download (binário) · escrita (altera dados no SIGAA).

**Status MCP**: ✅ já existe (`listar_turmas`, `consultar_notas`, `consultar_frequencia`,
`turma_virtual`, `atividades_pendentes`) · 🔄 em andamento nesta onda · 🟡 parcial ·
⬜ não faz · ⛔ fora do escopo (escrita sensível/irreversível).

> **Decisão de escopo (15/12/2026):** passam a ser implementadas como ações de escrita com
> prévia + `confirmar=true`: postar em fóruns (turma e curso), responder questionários, votar
> em enquetes, alterar nome do grupo, Gerenciar Perfil, preencher Avaliação Institucional,
> inscrição em Atividades de Campo, serviços da biblioteca (cadastro, reservas, agendamento,
> DSI, ficha catalográfica, empréstimo entre bibliotecas, compra de livros, documento de
> quitação), alterar foto e avisar ausência do professor. Os demais ⛔ continuam fora do escopo.


**Prioridade**: 1 = básico, comum a todo SIGAA e a qualquer estudante · 2 = útil e frequente ·
3 = específico · 4 = nichado.

## Observações gerais de navegação (valem para todas as áreas)

- **Sistemas vizinhos**: SIPAC (saldo do RU, compra de livros, auxílio financeiro) por GET em
  `/sigaa/entrarSistema.do?sistema=sipac&url=...` (a sessão segue o salto sem novo login);
  caixa postal em `/cxpostal/`.
- **Menus do portal beta**: todos os itens são `<a href="#" onclick="jsfcljs(...)">` dentro de
  `form#form`, **exceto** alguns que são GET direto (marcados "GET" nas notas):
  Pesquisa (`/sigaa/pesquisa/...do`), Monitoria > Meus Projetos, Ver turmas anteriores,
  links do cabeçalho (`/sigaa/portal/discente/detalhar_indices`, `.../dados_pessoais`,
  `/sigaa/portais/discente/perfil.jsf`) e os que saltam para o SIPAC
  (`/sigaa/entrarSistema.do?...`).
- **Textos duplicados no menu** (o clique precisa considerar a seção): "Consultar" (Relatórios
  Parciais/Finais de IC), "Meus Planos de Trabalho" (Pesquisa/Extensão/Ações Associadas),
  "Consultar Projetos" (Pesquisa/Monitoria), "Meus Relatórios" (Extensão/Monitoria),
  "Visualizar Solicitações Enviadas" (Turma Específica/Férias), "Entrar em Contato"
  (Ouvidoria/CAENE). Os itens de Pesquisa são GET; então, entre os links `jsfcljs`, o primeiro
  "Consultar Projetos" já é o de Monitoria e o primeiro "Meus Planos de Trabalho" é o de Extensão.
- **"Sem dados" no portal beta**: muitas funções, quando não há dados ou fora do período,
  **voltam ao portal** com `#painel-mensagens > div.alert.alert-danger` ("Ops! ...").
  Ex.: "Ops! Não há resultados liberados para consulta." O aviso de manutenção aparece como
  `div.alert.alert-warning` e deve ser ignorado. Páginas internas usam `ul.info`/`ul.erros` ou
  texto dentro da `table.listagem` ("Nenhum item foi encontrado").
- **Páginas internas** (fora do portal) usam o layout clássico: `#conteudo`, título no
  breadcrumb "Portal do Discente > ...", legenda de ícones (": Visualizar : Emitir ..."),
  tabelas `table.listagem` (linhas `linhaPar`/`linhaImpar`), `table.formulario`,
  `table.visualizacao`, `table.subFormulario`.
- **Documentos** (índices, comprovantes, programa): página de impressão com "Emitido em
  dd/mm/aaaa hh:mm" e bloco "Para verificar a autenticidade deste documento acesse
  /sigaa/documentos/ informando o número do documento, a data de emissão e o código de
  verificação".
- **Cabeçalho do portal beta** (sempre presente): IEPL, IEA, "CH. obrigatória pendente",
  "CH. optativa pendente", "CH. total do currículo" e % de integralização.
- JS da página usa Prototype.js (`Array.prototype.map` sobrescrito) — relevante só para quem
  for inspecionar pelo navegador.

## Turma virtual (AVA)

Entrada: clique na turma em "Minhas turmas" (`jsfcljs` com `frontEndIdTurma`); navegação
seguinte em `/sigaa/ava/index.jsf` pelo menu lateral (`div.itemMenu > a`, sempre presente no
HTML, mesmo recolhido). Todas as páginas abaixo são POST JSF no `formMenu`.

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Página principal | Turma > Principal | Tópicos de aula (título com datas, texto, arquivos, links, tarefas) e blocos laterais (Andamento das Aulas, Notícias, Enquete, Atividades, Avaliações, Mensagens dos Fóruns) | consulta | ✅ `turma_virtual` | 1 | `.topico-aula`, `.blocoDireita`; ver `mapeamento-sigaa.md` |
| Frequência | Alunos > Frequência | Mapa de frequências (Data, Situação) + totais e percentuais | consulta | ✅ `consultar_frequencia` | 1 | `table.listing`; texto com regra dos 75% |
| Tarefas (listar) | Atividades > Tarefas | Seções "Tarefas Individuais" e "Tarefas Em Grupo"; colunas Título, Período de Entrega ("de dd/mm/aaaa às hhhmm a dd/mm/aaaa às hhhmm"), Possui Nota, Envios + ícones (Enviar Tarefa, Visualizar Tarefa Enviada/Corrigida, Tarefa Corrigida); descrição/observações da tarefa logo abaixo da linha | consulta | 🔄 | 1 | `table#tarefas` e `table.listing`; descrição em linhas seguintes |
| Tarefas (enviar) | Atividades > Tarefas > ícone Enviar Tarefa | Formulário de envio de arquivo/texto | escrita | 🔄 | 1 | ESCRITA com `confirmar` |
| Arquivos | Materiais > Arquivos | Lista de todos os arquivos publicados: Título, Descrição, Tópico de Aula + "Baixar Arquivo"; link "Baixar todos os arquivos" | consulta + download | 🔄 (materiais) | 1 | `table.listing`; download via `jsfcljs` que devolve binário |
| Notícias | Turma > Notícias | Lista de notícias (título, data) e texto completo | consulta | 🔄 | 1 | Vazio nesta turma: "Nenhum item foi encontrado" |
| Plano de Curso | Turma > Plano de Curso | Metodologia, Procedimentos de Avaliação (fórmula da média), Horário de atendimento, Programa, **Cronograma de Aulas** (Início, Fim, Descrição), **Avaliações** (Data, Descrição), Referências Básicas/Complementares (Tipo de material, Descrição) | consulta | ⬜ | 1 | `table.listagem`, `#listaTopicosAula`, `#listaAvaliacoes`; seções com `h3`/`caption` |
| Avaliações (datas) | Atividades > Avaliações | "Datas de Avaliações": Data, Hora, Descrição + ícone Visualizar | consulta | 🟡 (bloco lateral em `atividades_pendentes`) | 1 | `table.listing`; lista completa, não só as próximas |
| Ver Notas (por turma) | Alunos > Ver Notas | Notas por unidade/avaliação da turma | consulta | 🟡 via `consultar_notas` | 2 | Sem notas: "Ainda não foram lançadas notas." (página volta com o conteúdo da principal) |
| Visualizar Programa | Turma > Visualizar Programa | Documento: Componente, CH, Unidade, Tipo, Ementa, Modalidade, Objetivos, Conteúdo, Referências | documento | ⬜ | 2 | Página de impressão (`table.visualizacao`, `table.programaRelatorio`, `#listaIndicacoesBasicas` rich-table) |
| Fóruns (ler) | Turma > Fóruns | Lista de fóruns da turma, tópicos e mensagens | consulta | ⬜ | 2 | Vazio nesta turma: "Nenhum fórum foi encontrado." |
| Fóruns (postar) | Turma > Fóruns > tópico | Novo tópico/resposta | escrita | ⛔ | — | |
| Questionários (ver) | Atividades > Questionários | Lista de questionários, prazos, situação | consulta | ⬜ | 2 | Vazio: "Nenhum item foi encontrado." |
| Questionários (responder) | idem | Responder questionário | escrita | ⛔ | — | |
| Participantes | Turma > Participantes | "Docentes (n)" (nome, departamento, formação, e-mail) e "Discentes (n)" (nome, curso, matrícula) | consulta | ⬜ | 3 | Dados de terceiros: expor só docentes/contagem |
| Conteúdo/Página web | Materiais > Conteúdo/Página web | Páginas de conteúdo criadas pelo docente | consulta | ⬜ | 3 | Vazio nesta turma |
| Referências | Materiais > Referências | Referências bibliográficas/links indicados | consulta | ⬜ | 3 | Vazio nesta turma |
| Vídeos | Materiais > Vídeos | Vídeos indicados (título, link) | consulta | ⬜ | 3 | Vazio nesta turma |
| Enquetes (ver) | Atividades > Enquetes | Enquetes e resultados | consulta | ⬜ | 3 | Vazio nesta turma |
| Enquetes (votar) | idem | Votar | escrita | ⛔ | — | |
| Ver Grupo | Alunos > Ver Grupo | Nome do grupo, nº de participantes, membros; botão "Alterar" (nome do grupo) | consulta (+ escrita) | ⬜ (consulta) / ⛔ (alterar) | 3 | `formAva`; também permite enviar mensagem ao grupo (⛔) |
| Situação dos Discentes | Estatística > Situação dos Discentes | "Estatísticas da Turma" (agregados) | consulta | ⬜ | 4 | Vazio nesta turma |
| Linha do Tempo | Estatística > Linha do Tempo | Registros de atividades da turma com filtro por período | consulta | ⬜ | 4 | `formAva` com 2 campos de data + "Filtrar" |
| Gerenciar Perfil | Turma > Gerenciar Perfil | Perfil do aluno na turma | escrita | ⛔ | — | |
| Trocar de Turma | botão no cabeçalho | Troca a turma aberta | navegação | — | — | Já coberto por `abrir_turma` |

## Ensino

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Minhas turmas do semestre | Portal > Minhas turmas | Código, componente, local, horário + datas, eventos | consulta | ✅ `listar_turmas` | 1 | `table.minhas-turmas` |
| Consultar Minhas Notas | Ensino > Consultar Minhas Notas | Notas de todos os períodos | consulta | ✅ `consultar_notas` | 1 | `table.tabelaRelatorio` por período |
| Consultar Índices Acadêmicos | Ensino > Consultar Índices Acadêmicos (ou "Detalhar índices" no cabeçalho, GET) | Tabela Sigla/Índice/Valor (MC, IRA, MCN, IECH, IEPL, IEA, IEAN, IECHP), estatísticas do curso (média, desvio, maior/menor, percentil), descrição dos índices | documento | 🔄 (documentos) | 1 | `/sigaa/graduacao/discente/relatorio_indices_discente.jsf`; GET `/sigaa/portal/discente/detalhar_indices` redireciona para lá; tem código de verificação |
| Emitir Histórico | Ensino > Emitir Histórico / atalho "Histórico acadêmico" | Histórico escolar | documento PDF | 🔄 (documentos) | 1 | Não emitido neste levantamento (gera documento) |
| Emitir Atestado de Matrícula (+ Período Suplementar) | Ensino > Emitir Atestado... / atalho | Atestado | documento | 🔄 (documentos) | 1 | idem |
| Emitir Declaração de Vínculo | Ensino > Emitir Declaração de Vínculo / atalho | Declaração | documento | 🔄 (documentos) | 1 | idem |
| Calendário Acadêmico | Ensino > Calendário Acadêmico / atalho | "Lista de Calendários": uma linha `tr.secao` por período ("Calendário 2027.1"...) seguida de "CALENDÁRIO GERAL" (link) | consulta | 🔄 `calendario_academico` | 1 | `table.listagem` (~185 linhas); o calendário em si abre em outra página/PDF |
| Ver turmas anteriores | Portal > Ver turmas anteriores | "Todas as Turmas Virtuais (n)": linha de período seguida de Disciplina (código - nome), Turma, CH Total, Horário + "Acessar Turma Virtual" | consulta | 🔄 `turmas_anteriores` | 1 | GET `/sigaa/portais/discente/turmas.jsf`; `table.listagem` |
| Resumo de integralização | Cabeçalho do portal beta | CH obrigatória pendente, CH optativa pendente, CH total do currículo, % integralizado, IEPL, IEA | consulta | ⬜ | 1 | Já vem no HTML do portal (zero navegação extra) |
| **AACC – consultar registros** | Ensino > Registro de Atividades Curriculares Complementares | Lista de registros agrupada por grupo de atividade; Data, Tipo, Observação/Descrição, CH, Status; "Carga Horária Total Aprovada" | consulta | ⬜ | 1 | Ver seção **AACC** abaixo |
| **AACC – registrar nova** | idem > "Cadastrar Novo Registro" | Upload de comprovante + tipo + observação | escrita | ⬜ (ESCRITA com prévia + `confirmar`) | 1 | Ver seção **AACC** abaixo |
| Ver Comprovante de Matrícula | Ensino > Matrícula On-Line > Ver Comprovante de Matrícula | Documento: nº do comprovante, período, dados do discente (Matrícula, Discente, Curso, Status, Tipo), "Turmas selecionadas" (Componente, Turma, Local, Situação) + horários | documento | ⬜ | 2 | Página de impressão; `table.visualizacao`, `table.listagem`, `table.formulario` (grade de horários). "Ver Resultado do Processamento" devolve a mesma página |
| Ver Orientações de Matrícula | Ensino > Matrícula On-Line > Ver Orientações de Matrícula | "Solicitações de matrícula analisadas": Componente, Situação, Submetida em, Analisada em, Analisada por + "Orientação geral de matrícula" | consulta | ⬜ | 2 | `table.listagem` |
| Meu Plano de Matrículas (ver) | Ensino > Matrícula On-Line > Meu Plano de Matrículas | Dados do discente + Turma, Componente, Cadastrada em, Situação, Analisada em, Analisada por | consulta | ⬜ | 2 | `table.listagem`; editar o plano é ⛔ |
| Comprovante de matrícula em Férias / Suplementares | Ensino > Matrícula On-Line > Ver Comprovante ... Férias/Suplementares | Igual ao comprovante regular | documento | ⬜ | 3 | Sem dados: volta ao portal com "Ops! O discente selecionado não possui matrículas em componentes do período de férias vigente." |
| Consultar Turmas do Próx. Semestre | Ensino > Consultar Turmas do Próx. Semestre | Turmas solicitadas pela coordenação para o próximo período | consulta | ⬜ | 2 | Sem dados: "Ops! A coordenação de curso ainda não realizou nenhuma solicitação de turma para AAAA.P" |
| Consultar Componente Curricular | Ensino > Consultas Gerais > Consultar Componente Curricular | Busca (Nível, Código, Nome, Pré/Co-requisito, Equivalência, Unidade, Tipo, Modalidade) → ementa, CH, pré-requisitos | consulta | ⬜ | 2 | `form#formBusca` com checkboxes que habilitam cada filtro |
| Consultar Estrutura Curricular | Ensino > Consultas Gerais > Consultar Estrutura Curricular | Busca por Curso (select)/Código → matriz curricular (componentes por semestre, obrigatórios/optativos, CH exigidas) | consulta | ⬜ | 2 | `form#busca` |
| Consultar Turma | Ensino > Consultas Gerais > Consultar Turma | Busca (Nível, Ano-Período, Unidade, Código do componente/turma, Local, Horário, Nome, Docente, Ofertadas ao curso, Situação, Tipo) → turmas ofertadas | consulta | ⬜ | 3 | `form#form` |
| Consultar Curso | Ensino > Consultas Gerais > Consultar Curso | Busca (Nível, Nome do curso) → cursos | consulta | ⬜ | 4 | `form#busca` |
| Consultar Unidades Acadêmicas | Ensino > Consultas Gerais > Consultar Unidades Acadêmicas | Busca (Nome, Tipo, Ativa) | consulta | ⬜ | 4 | `form#formBuscaUnidade` |
| Exibir Solicitações de Reposição de Avaliação | Ensino > Reposição de Avaliação > Exibir Solicitações | Data da Solicitação, Discente, Curso, Avaliação, Data da Avaliação, Status | consulta | ⬜ | 3 | `table.listagem` |
| Solicitar Reposição de Avaliação | Ensino > Reposição de Avaliação > Solicitar | Solicitação | escrita | ⛔ | — | |
| Exibir Andamento do Trancamento (Parcial / Suplementar) | Ensino > Trancamento Parcial > Exibir Andamento... | Solicitações de trancamento e situação | consulta | ⬜ | 3 | Sem dados: volta ao portal com alerta |
| Exibir Solicitações de Trancamento Geral | Ensino > Trancamento Geral > Exibir Solicitações | Dados do discente + lista | consulta | ⬜ | 4 | Sem dados: "Nenhuma Solicitação de Trancamento Geral cadastrada..." |
| Trancar / Iniciar Trancamento Geral | Ensino > Trancamento ... | Solicitação de trancamento | escrita | ⛔ | — | |
| Visualizar Solicitações de Turma Específica / de Férias | Ensino > Solicitar Turmas Específicas / Solicitações de Turma de Férias > Visualizar Solicitações Enviadas | Andamento das solicitações | consulta | ⬜ | 4 | Página com texto explicativo; vazio para esta conta |
| Solicitar Turma Específica / de Férias, Emitir Comprovante de Solicitações | idem | Solicitação / comprovante | escrita / documento | ⛔ / ⬜ (comprovante) | 4 | |
| Solicitar Matrícula em Turma de Pós-graduação / Ver Comprovante | Ensino > Solicitar Matrícula em Turma de Pós-graduação | Solicitação / comprovante | escrita / documento | ⛔ / ⬜ (comprovante) | 4 | Comprovante sem dados volta ao portal |
| Matrícula On-Line (regular, férias, suplementar, extraordinária, flexibilização) | Ensino > Matrícula On-Line > Realizar ... | Matrícula | escrita | ⛔ | — | |
| Avaliação Institucional: Rever a Avaliação Anterior | Ensino > Avaliação Institucional > Rever... | Lista: Ano-Período, Formulário, Ensino a Distância, Período de Resposta + ícone "Rever" | consulta | ⬜ | 4 | `table.formulario` |
| Avaliação Institucional: Consultar o Resultado | idem > Consultar o Resultado | Resultados liberados | consulta | ⬜ | 4 | Sem dados: "Ops! Não há resultados liberados para consulta." |
| Avaliação Institucional: Preencher (+ atalho) | idem > Preencher | Questionário | escrita | ⛔ | — | |
| Observações sobre as minhas Turmas | Ensino > Avaliação Institucional > Observações... | — | consulta | ⬜ | 4 | "Acesso Negado – Usuário Não Autorizado" para esta conta |
| Acompanhar Procedimentos após Defesa de TCC | Ensino > Acompanhar Procedimentos após Defesa de TCC | Fluxo pós-defesa | consulta | ⬜ | 4 | Fora do período: "Ops! Não está no Período Oficial de Implantação do Fluxo..." |
| Produções Acadêmicas: Termo de Autorização | Ensino > Produções Acadêmicas > Termo de Autorização | "Produções Acadêmicas (n)" com emissão do termo | consulta / escrita | ⬜ (lista, 4) / ⛔ (assinar) | 4 | `form#formListaTermosAutorizacaoPublicacoes` |
| Atividades de Campo | Ensino > Atividades de Campo | Busca de atividades de campo disponíveis (filtros) e inscrição | consulta / escrita | ⬜ (busca, 4) / ⛔ (inscrição) | 4 | `form#formulario`, "Buscar" |
| Impressão de Diploma Digital | Ensino > Impressão de Diploma Digital | "Diploma Digital Válido" (lista + Visualizar) | documento | ⬜ | 4 | Vazio: "Nenhum diploma digital encontrado." |
| Alunos Aptos a Colar Grau | Ensino > Alunos Aptos a Colar Grau | Lista de concluintes | consulta | ⬜ | 4 | Fora do período: "Ops! ... Não está no período de divulgação da lista de concluintes..." |
| Solicitar Validação de Documentos para Registro de Diploma | Ensino > Solicitar Validação... | Solicitação | escrita | ⛔ | — | |
| Regulamento da graduação | Atalho do portal | Link externo (PDF genérico em sistemas.ufrn.br) | link externo | ⬜ | 4 | Só devolver a URL |

### AACC (Atividades Curriculares Complementares)

Menu: **Ensino > Registro de Atividades Curriculares Complementares** (`jsfcljs` no portal beta).

**1. Lista de registros** (resposta do POST; URL base
`/sigaa/graduacao/registro_atividade_autonoma/lista.jsf`, título "Registro da Atividade
Curricular Complementar"):

- Texto: "Abaixo estão listadas as suas solicitações de registro de atividades curriculares
  complementares."
- Legenda de ações: "Cadastrar Novo Registro" (link `jsfcljs`), ícones "Visualizar Registro" e
  "Alterar Registro".
- Caption/cabeçalho: "Registros de Atividades Curriculares Complementares do Discente (N)".
- `form#form` > `table.listagem`. Cabeçalho (`th`): **Data | Tipo | Observação / Descrição |
  CH | Status | (ícone) | (ícone)**.
- Linha de grupo: `td.subFormulario[colspan=7]` com o nome do grupo (ex.: "ATIVIDADES
  ACADÊMICO CIENTÍFICO-CULTURAIS - AACC").
- Linhas de dados `tr.linhaPar|linhaImpar`: **as 5 primeiras células são `th`** (não `td`):
  data `dd/mm/aaaa`; tipo (ex.: "ACADÊMICA - PARTICIPAÇÃO EM CURSOS ..."); observação; CH
  ("10.0h"); status (ex.: "SUBMETIDO PARA ANÁLISE"). 6ª célula: `a[title="Detalhar Anotação"]`
  (`jsfcljs`, id `form:detalhar…`, `img[src$=view.gif]`). 7ª célula: ação "Alterar"
  (vazia quando o status é "SUBMETIDO PARA ANÁLISE"; aparece presumivelmente quando o
  coordenador devolve para adequação).
- `tfoot`: "Carga Horária Total Aprovada: Nh".
- Status vistos: "SUBMETIDO PARA ANÁLISE". Pelo texto do formulário a solicitação pode ser
  **aceita**, **retornada para adequação** ou **rejeitada** (validação pelo coordenador).
- **Não há** na página total exigido/pendente por categoria; só a CH aprovada total. A CH
  máxima de cada tipo aparece no select do formulário (ex.: "(10.0h)"). O total exigido do
  currículo deve vir do histórico/estrutura curricular.

**2. Detalhar registro** (ícone "Detalhar Anotação"): `table.visualizacao` com `th`:
Matrícula, Nome, Tipo da Atividade Curricular Complementar, Comprovante da Atividade (link
`jsfcljs` "Baixar Arquivo" com o nome do arquivo enviado), Carga Horária Desenvolvida
("10,00 h"), Observações, Status.

**3. Formulário de novo registro** ("Cadastrar Novo Registro"; só visualizado, **não
enviado**):

- Instruções: "Utilize este formulário para solicitar validação de atividades autônomas. A
  solicitação será enviada ao seu coordenador para validação e poderá ser aceita, retornada
  para adequação ou rejeitada." / "Selecione um arquivo que comprove a atividade realizada.
  Por exemplo: bilhete, ingresso, declaração, certificado de curso, etc."
- `form#form`, `name=form`, **`enctype="multipart/form-data"`**, `method=post`,
  `action=/sigaa/graduacao/registro_atividade_autonoma/form.jsf`.
- `table.formulario` com `td.subFormulario` "Dados do Discente" (Matrícula, Nome, Curso,
  Currículo — só leitura, `th.rotulo`) e "Dados da Atividade Curricular Complementar".
- Campos (todos `th.required`, ou seja, obrigatórios):

  | Rótulo | Campo | Tipo | Observações |
  |---|---|---|---|
  | Comprovante da Atividade | `form:arquivo` | `input type=file` | sem `accept` nem limite declarado no HTML; limite de tamanho/extensão só validado no servidor (não testado) |
  | Tipo da Atividade Curricular Complementar | `form:tipoAtividadeAutonoma` | `select` | `0` = "-- SELECIONE --"; sem `onchange` (não há AJAX) |
  | Observação / Descrição | `form:observacoes` | `input type=text` | `maxlength=80` |

- Ocultos: `form=form`, `javax.faces.ViewState`.
- Botões: `form:btnCancelar` ("Cancelar", submit) e **`form:submeter` ("Próximo Passo >>",
  submit)**. Não há campo de carga horária nem de data: a CH vem do tipo escolhido.
- Fluxo: **mais de uma etapa** ("Próximo Passo >>" leva a uma tela seguinte — presumivelmente
  de confirmação com os dados e o botão final de cadastro; não foi aberta para não enviar o
  arquivo). Depois do cadastro o registro aparece na lista como "SUBMETIDO PARA ANÁLISE" e
  aguarda o coordenador do curso.
- Opções do select nesta conta (currículo de Ciência da Computação; os valores numéricos são
  ids internos e **variam por currículo** — ler sempre do HTML): rótulo no formato
  `"<GRUPO>/<CATEGORIA> - <DESCRIÇÃO> (<CH>h)"`, grupo "ATIVIDADES ACADÊMICO
  CIENTÍFICO-CULTURAIS - AACC", categorias ACADÊMICA (monitoria 50h; disciplinas em outros
  cursos 80h; comissão organizadora 10h; competições 20h; cursos a distância 20h;
  cursos/minicursos 10h; grupos de estudo 10h; oficinas/palestras 10h; maratona de
  programação 20h; representação discente 10h), CIENTÍFICA (pôster 10h; apresentação oral
  20h; pesquisa com produto publicado 40h; pesquisa com relatório final 20h; ouvinte em
  eventos 10h; publicação de resumo 10h), CULTURAL (eventos culturais 5h; lançamento de
  livros 5h), EXTENSÃO (ouvinte em cursos de extensão 10h; eventos complementares 15h;
  projetos de extensão 10h; organização de eventos 10h). Total: 22 opções.

## Documentos

Itens que geram documento oficial com código de verificação. Os de prioridade 1 estão em
andamento no módulo `documentos`.

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Histórico acadêmico | Ensino > Emitir Histórico / atalho | Histórico completo | documento PDF | 🔄 | 1 | |
| Atestado de matrícula | Ensino > Emitir Atestado / atalho | Atestado do período | documento | 🔄 | 1 | |
| Declaração de vínculo | Ensino > Emitir Declaração de Vínculo / atalho | Declaração | documento | 🔄 | 1 | |
| Índices acadêmicos | Ensino > Consultar Índices Acadêmicos | ver Ensino | documento | 🔄 | 1 | |
| Comprovante de matrícula | Ensino > Matrícula On-Line > Ver Comprovante | ver Ensino | documento | ⬜ | 2 | |
| Programa do componente | Turma virtual > Visualizar Programa | ver Turma virtual | documento | ⬜ | 2 | |
| Declaração de Discente Prioritário | Bolsas > Cadastro Único > Declaração de Discente Prioritário | PDF direto | documento PDF | ⬜ | 3 | O POST devolve `application/pdf` (~5 KB) |
| Certificados/declarações de IC, Extensão, Monitoria, Ações Associadas | ver respectivas áreas | listas com "Emitir Declaração"/"Emitir Certificado" | documento | ⬜ | 3 | |
| Documento de Quitação da biblioteca | Biblioteca > Verificar minha Situação | **Emitir encerra o vínculo com a biblioteca** | escrita | ⛔ | — | Só a consulta da situação é ⬜ |

## Biblioteca

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Visualizar Empréstimos Ativos | Biblioteca > Empréstimos > Visualizar Empréstimos Ativos | Empréstimos em aberto (material, datas, prazo) | consulta | ⬜ | 2 | Vazio: "Usuário não possui empréstimos ativos" |
| Renovar Meus Empréstimos | Biblioteca > Empréstimos > Renovar | Lista de empréstimos renováveis com seleção + "Renovar Empréstimos Selecionados" | escrita leve | ⬜ (ESCRITA com `confirmar`) | 2 | Vazio: "Você não possui empréstimos ativos renováveis" |
| Pesquisar Material no Acervo | Biblioteca > Pesquisar Material no Acervo | Busca simples/multicampo/avançada/autoridades (Título, Autor, Assunto, Editora, Ano, Biblioteca, Coleção, Tipo de Material, Ordenação, Registros por página) | consulta | ⬜ | 2 | `form#formBuscaInternaSimples`, `#formBuscaInternaMultiCampo`, `#formBuscaInternaAvancada`, `#formBuscaInternaSimplesAutoridades` |
| Meu Histórico de Empréstimos | Biblioteca > Empréstimos > Meu Histórico | Formulário com Data Inicial/Final + "Emitir Histórico" (sem período = todos) | documento | ⬜ | 3 | A página mostra dados cadastrais do usuário (`table.tabelaRelatorio`) — não expor |
| Visualizar Minhas Reservas | Biblioteca > Reservas > Visualizar Minhas Reservas | Reservas | consulta | ⬜ | 3 | Vazio: volta ao portal "Ops! O discente não possui solicitações de reserva de materiais." |
| Verificar minha Situação | Biblioteca > Verificar minha Situação / Emitir Documento de Quitação | Situação nas bibliotecas, vínculos ativos/inativos | consulta | ⬜ | 3 | Botão "Emitir Quitação" é ⛔ |
| Visualizar as Políticas de Empréstimo | Biblioteca > Informações ao Usuário > Políticas | Selects Biblioteca e Vínculo → prazos e quantidades | consulta | ⬜ | 3 | `form#formVisualizarPoliticaPolitica` |
| Pesquisar Artigo no Acervo | Biblioteca > Pesquisar Artigo no Acervo | Busca (Título, Autor, Palavra-Chave) | consulta | ⬜ | 3 | `form#formBuscaInternaArtigos` |
| Visualizar meus Vínculos no Sistema | Biblioteca > Informações ao Usuário > Vínculos | Matrícula, Nível, Tipo, Status, Permite Empréstimos? | consulta | ⬜ | 4 | |
| Agendamento de Empréstimo | Biblioteca > Empréstimos > Agendamento | "Meus Agendamentos" (Solicitado/Confirmado...) + solicitar | consulta / escrita | ⬜ (ver, 4) / ⛔ | 4 | |
| Acompanhar Solicitações de Compra de Livros | Biblioteca > Compras de Livro > Acompanhar | "Lista de Materiais Informacionais Atendidos" com filtro (Tipo de Material, Biblioteca de Destino) | consulta | ⬜ | 4 | GET `/sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true&url=manipulaReqBiblioteca.do%3Facao=480` → SIPAC |
| Biblioteca Digital / Repositório Institucional | Biblioteca > ... | Links externos | link externo | ⬜ | 4 | Biblioteca Digital: `sistemas.unir.br/autenticador-colecoes`; Repositório: `jsfcljs` para site externo (timeout no teste) |
| Cadastrar para Utilizar os Serviços, Solicitar Nova Reserva, Cadastrar Interesse (DSI), Ficha Catalográfica, Empréstimo entre Bibliotecas, Treinamento CAPES, Solicitar Compra de Livros | Biblioteca > ... | Cadastros e solicitações | escrita | ⛔ | — | Não abertos (cadastro pode ser imediato) |

## Pesquisa

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Certificados e Declarações de IC | Pesquisa > Certificados e Declarações > Iniciação Científica | "Lista dos meus Planos de trabalho": Código, Plano de Trabalho, Orientador, Tipo de Bolsa, Período do Discente + Emitir Declaração/Certificado | consulta + documento | ⬜ | 3 | `table.listagem` |
| Congresso de IC: Certificados | Pesquisa > Congresso de IC > Certificados | "Trabalhos de Congressos de Iniciação Científica (n)": Código, Título, Minha Participação, Status, agrupados por edição | consulta + documento | ⬜ | 3 | `table#lista-solicitacoes.listagem` |
| Congresso de IC: Meus Trabalhos | Pesquisa > Congresso de IC > Meus Trabalhos | Código, Título, Minha Participação, Data de Envio, Status, Painel Nº (agrupado por edição do CIC) + Visualizar/Editar | consulta | ⬜ | 3 | GET `/sigaa/pesquisa/resumoCongresso.do?dispatch=listarResumosAutor`; `table.listagem` |
| Projetos que Participo | Pesquisa > Projeto de Pesquisa > Projetos que Participo | Projeto, Categoria, Função, CH, Início, Fim, Situação + Emitir Declaração | consulta | ⬜ | 3 | `table.listagem` |
| Meus Planos de Trabalho (IC) | Pesquisa > Plano de Trabalho > Meus Planos de Trabalho | Projeto de Pesquisa, Discente Ativo, Modalidade da Bolsa, Status, agrupado por orientador + Visualizar Plano | consulta | ⬜ | 3 | GET `/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente`; `table.listagem` |
| Consultar Projetos de Pesquisa | Pesquisa > Projeto de Pesquisa > Consultar Projetos | Busca (Tipo, Código, Ano, Pesquisador, Centro/Unidade, Título, Objetivos...) | consulta | ⬜ | 4 | GET `/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta&popular=true` |
| Relatórios de IC (Parciais/Finais): Consultar | Pesquisa > Relatórios de IC > ... > Consultar | Finais: Cota, Orientador, Última modificação em, Submetido?, Parecer Emitido? + Visualizar Relatório | consulta | ⬜ | 4 | GET `/sigaa/pesquisa/relatorioBolsaFinal.do?dispatch=listarRelatorios` e `relatorioBolsaParcial.do?dispatch=listarRelatorios` (sem dados: volta ao portal "Ops! Não foram encontrados relatórios parciais...") |
| Relatórios de IC: Enviar; CIC: Submeter Trabalho, Justificar Ausência | Pesquisa > ... | Envio/submissão | escrita | ⛔ | — | |

## Extensão

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Minhas Ações como Membro da Equipe | Extensão > Minhas Ações como Membro da Equipe | Código, Título, Data Cadastro + Visualizar Ação | consulta | ⬜ | 3 | `table.listagem` |
| Certificados e Declarações | Extensão > Certificados e Declarações | 3 listas: membro de equipe organizadora (Membro, Projeto, Categoria, Função, Início, Fim), público-alvo (Participante, Categoria, Participação, Data do Cadastro, Frequência), discente de extensão + Emitir | consulta + documento | ⬜ | 3 | Duas `table.listagem` grandes |
| Consultar Ações | Extensão > Consultar Ações | Busca (Título, Ano, Código, períodos, Edital, Tipo, Área CNPq, Unidade...) | consulta | ⬜ | 4 | `form#formBuscaAtividade` |
| Meus Planos de Trabalho | Extensão > Meus Planos de Trabalho | Ação de Extensão, Vínculo, Início, Fim, Situação | consulta | ⬜ | 4 | Vazio: "Usuário atual não participa ou participou como discente de ações de extensão." |
| Meus Relatórios | Extensão > Meus Relatórios | Ação, Data Envio, Parecer + Cadastrar/Editar/Enviar/Cancelar/Ver | consulta (+ escrita ⛔) | ⬜ | 4 | Vazio para esta conta |
| Visualizar Resultados das Inscrições | Extensão > Visualizar Resultados das Inscrições | Resultado de seleções | consulta | ⬜ | 4 | Sem dados: volta ao portal "Ops! Você não participou de nenhum processo seletivo de extensão..." |
| Inscrição On-line em Ações de Extensão | Extensão > Inscrição On-line | Inscrição | escrita | ⛔ | — | |

## Monitoria e Ações Associadas

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Meus Projetos de Monitoria | Monitoria > Meus Projetos de Monitoria | Projetos em que é monitor + Visualizar Projeto/Monitoria (Cadastrar Dados Bancários e Aceitar/Recusar Monitoria são ⛔) | consulta | ⬜ | 3 | GET `/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf`; vazio: "Você não participa de projetos de monitoria." |
| Meus Relatórios (Monitoria) | Monitoria > Meus Relatórios | "Lista de Projetos do Monitor" + Cadastrar Relatório Final/Desligamento, Alterar/Enviar, Visualizar | consulta (+ escrita ⛔) | ⬜ | 4 | Vazio para esta conta |
| Certificados de Projetos (Monitoria) | Monitoria > Meus Certificados > Certificados de Projetos | Projeto, Tipo, Vínculo, Situação, Início, Fim + Emitir | consulta + documento | ⬜ | 3 | Vazio: "Usuário atual não possui certificados pendentes de impressão." |
| Certificados do SID / EIPE | Monitoria > Meus Certificados > Certificados do SID | Participou, Apresentou, Discente, Curso + Emitir Certificado | documento | ⬜ | 4 | Vazio para esta conta |
| Consultar Projetos (Monitoria/ensino) | Monitoria > Consultar Projetos | Busca (Título, Tipo de Projeto, Servidor, Edital, Ano, Situação, Unidade, Componente) | consulta | ⬜ | 4 | `form#formBusca` |
| Visualizar Resultado da Seleção | Monitoria > Visualizar Resultado da Seleção | Resultado | consulta | ⬜ | 4 | Sem dados: volta ao portal com alerta |
| Inscrever-se em Seleção de Monitoria | Monitoria > Inscrever-se | Inscrição | escrita | ⛔ | — | |
| Ações Associadas: Consultar | Ações Associadas > Consultar Ações Associadas | Busca (Título, Ano, Período, Edital, Área CNPq, Unidade, Coordenador, Situação, Financiamento) | consulta | ⬜ | 4 | `form#form` |
| Ações Associadas: Meus Planos de Trabalho | Ações Associadas > Meus Planos de Trabalho | Ação, Vínculo, Início, Fim, Situação | consulta | ⬜ | 4 | Vazio para esta conta |
| Ações Associadas: Certificados e Declarações | Ações Associadas > Certificados e Declaracões | Membro do Projeto (Projeto, Função) e Planos de Trabalho (Ação, Vínculo, Início, Fim, Situação) + Emitir | documento | ⬜ | 4 | `#form:dtAvaliacoes` |

## Bolsas

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Cadastro Único: Consultar Adesões | Bolsas > Cadastro Único > Consultar Adesões | "Minhas Adesões (n)": Ano-Período, Data da adesão, Situação (+ parecer) + Detalhes, Editar Documentação | consulta | ⬜ | 3 | `table.listagem` |
| Acompanhar Solicitação de Bolsa Auxílio | Bolsas > Solicitação de Bolsas > Acompanhar Solicitação de Bolsa Auxílio | "Períodos de divulgação do resultado" + "Solicitações Encontradas" (Ano/Período, Tipo da Bolsa, Data, Situação) + ver parecer/enviar documentos | consulta | ⬜ | 3 | `table.formulario` |
| Oportunidades de Bolsa (+ atalho "Consultar bolsas") | Bolsas > Oportunidades de Bolsa | Busca (Tipo de bolsa, Ano, filtros) → vagas de monitoria, tutoria, extensão, pesquisa... | consulta | ⬜ | 3 | `form#busca` |
| Acompanhar Meus Registros de Interesse | Bolsas > Acompanhar Meus Registros de Interesse | Descrição, Tipo da Bolsa, Status + Visualizar Detalhes | consulta | ⬜ | 3 | `table.listagem` |
| Minhas Bolsas na Instituição | Bolsas > Minhas Bolsas na Instituição | Bolsas ativas/históricas | consulta | ⬜ | 3 | Para esta conta voltou ao portal sem alerta legível |
| Acompanhar Solicitação de Desbloqueio do RU | Bolsas > Solicitação de Bolsas > Acompanhar... RU | Ano-Período, Nome, Data de Cadastro, Status, Período de Desbloqueio + Justificativa/Baixar Arquivo | consulta | ⬜ | 4 | Vazio: "Não foi encontrado nenhuma solicitação para o calendário atual." |
| Declaração de Bolsista: Visualizar Assinaturas | Bolsas > Declaração de Bolsista > Visualizar Assinaturas | Assinaturas | consulta | ⬜ | 4 | Voltou ao portal sem alerta |
| Declaração de Discente Prioritário | Bolsas > Cadastro Único > ... | PDF | documento PDF | ⬜ | 3 | ver Documentos |
| Aderir ao Cadastro Único, Assinar Declaração, Solicitar/Renovar Bolsa Auxílio, Solicitar Desbloqueio do RU | Bolsas > ... | Solicitações | escrita | ⛔ | — | |

## Estágio

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Mural de Vagas (+ atalho "Vagas de estágio") | Estágio > Mural de Vagas | Ofertas de estágio abertas para o curso | consulta | ⬜ | 3 | Vazio para o curso nesta data (só o texto explicativo) |
| Gerenciar Estágios | Estágio > Gerenciar Estágios | Estágios cadastrados (consulta) | consulta | ⬜ | 4 | Sem dados: volta ao portal "Ops! Você não possui Estágios Cadastrados." |
| Pré-cadastro de Estágio | Estágio > Pré-cadastro | Cadastro | escrita | ⛔ | — | |

## Relações Internacionais

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Visualizar Inscrição/Processo de Mobilidade | Relações Internacionais > Mobilidade > Visualizar... | Busca (Programa, Tipo de Mobilidade, Status da Inscrição...) → inscrições | consulta | ⬜ | 4 | `form#busca` |
| Editais de Mobilidade: Realizar Inscrição | Relações Internacionais > Mobilidade > Editais > Realizar Inscrição | Inscrição | escrita | ⛔ | — | |

## Outros / Comunicação

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Caixa Postal (ler) | Ícone de envelope no cabeçalho (portal beta) / "Caixa Postal" na turma virtual | Caixa de Entrada: Assunto, Remetente, Anexo, Data; paginação ("Pag. N", "N Registro(s) Encontrado(s)") | consulta | ⬜ | 2 | GET `/sigaa/abrirCaixaPostal.jsf` → `/cxpostal/caixa_postal.jsf` (outra aplicação); `table.rich-table`; **abrir uma mensagem a marca como lida** |
| Fórum do curso (ler) | Portal > Fórum do curso / Outros > Coordenação de Curso > Fórum de Cursos | "Lista dos tópicos ativos": Título, Autor, Respostas, Última postagem + busca por título; mensagens do tópico | consulta | ⬜ | 2 | `table.listagem` em `form#listagem`; o portal mostra os 6 últimos tópicos |
| Fórum do curso (postar/seguir) | idem > Cadastrar novo tópico | Postar | escrita | ⛔ | — | |
| Atendimento ao Aluno (perguntas à coordenação) | Outros > Coordenação de Curso > Atendimento ao Aluno | Perguntas anteriores e respostas + formulário de nova pergunta (título, texto, "Enviar") | consulta / escrita | ⬜ (ler, 3) / ⛔ (enviar) | 3 | `form#novaPergunta` |
| Saldo do Cartão do Restaurante | Outros > Saldo do Cartão do Restaurante | Saldo e operações do cartão do RU (refeição, compra de créditos por GRU/presencial, transferência) | consulta | ⬜ | 3 | GET `/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf?voltar=/sigaa/verPortalDiscente` → `sipac.unir.br/sipac/restaurante/vendas/saldo_cartao.jsf`; a sessão httpx segue o salto sem novo login. Sem cartão: "Você não possui um cartão do restaurante." |
| Dossiê Eletrônico do Aluno | Outros > Dossiê Eletrônico do Aluno | "Documentos Digitalizados do Discente": Documento, Tipo + Visualizar Arquivo | consulta + download | ⬜ | 3 | `table.listagem` |
| Minhas Comunidades / Buscar Comunidades Virtuais | Outros > Ambientes Virtuais | Comunidades associadas / busca (Nome, Tipo) | consulta | ⬜ | 4 | |
| Acompanhar Manifestações (Ouvidoria) | Outros > Ouvidoria > Acompanhar Manifestações | "Manifestações Encontradas (n)" + detalhes/resposta | consulta | ⬜ | 4 | Vazio para esta conta |
| Consultar Processos do Aluno | Outros > Consultar Processos do Aluno | Processos protocolados | consulta | ⬜ | 4 | Sem dados: volta ao portal "Ops! Não existe nenhum processo..." |
| Consultar Defesas de Pós-graduação | Outros > Produções Intelectuais > Consultar Defesas | Busca de bancas (Programa, tipo, nível, data...) | consulta | ⬜ | 4 | `form#formulario` |
| Acervo dos Docentes | Outros > Produções Intelectuais > Acervo dos Docentes | — | consulta | ⬜ | 4 | Página "Comportamento Inesperado!" (erro do SIGAA) |
| Relatório de Carga Horária Docente | Outros > Relatório de Carga Horária Docente | Busca (Docente, Período) → relatório | consulta | ⬜ | 4 | `form#form` |
| Dados pessoais | Cabeçalho > Dados pessoais | Formulário "Atualizar dados pessoais de discente" (documentos, endereço, contato, dados bancários, socioeconômicos) | consulta / escrita | ⛔ | — | Dados sensíveis; GET `/sigaa/portal/discente/dados_pessoais` → `/sigaa/graduacao/discente/dados_discente.jsf` |
| Alterar senha, Alterar foto/perfil, Criar senha de acesso por Celular | Cabeçalho / Outros | Conta | escrita | ⛔ | — | |
| Avisar Ausência do Professor, Ouvidoria (Entrar em Contato), CAENE (Solicitar Apoio/Contato), Psicologia (Inscrições/Confirmar Presença), Mesário Voluntário, Comprovar Vacinação, Compra de Créditos (RU), Auxílio Financeiro/Assinatura no SIPAC, Abrir Chamado | Outros > ... | Formulários de envio/inscrição ou sistemas externos | escrita | ⛔ | — | Psicologia hoje: "No momento não possui Processo de Inscrição..."; Abrir Chamado abre `sistemas.unir.br/sos` |

## Resumo

Contagem das 142 linhas das tabelas acima (cada linha = uma funcionalidade ou grupo; linhas
mistas, como "⬜ consulta / ⛔ escrita", contam nos dois status; a tabela Documentos repete
alguns itens de Ensino/Turma virtual).

| Status | Linhas |
|---|---:|
| ✅ já existe | 4 |
| 🔄 em andamento | 14 |
| 🟡 parcial | 2 |
| ⬜ não faz | 100 |
| ⛔ fora do escopo | 28 |

| Prioridade das linhas ⬜ | Linhas |
|---|---:|
| 1 | 4 (Plano de Curso, resumo de integralização, AACC consultar, AACC registrar) |
| 2 | 16 |
| 3 | 36 |
| 4 | 44 |

## Fila de implementação

Itens ⬜ agrupados em módulos (`features/<nome>.py`), ordenados por prioridade. Itens já em
andamento nesta onda: `tarefas` (listar + enviar), `noticias`, `materiais` (listar/baixar
arquivos), `documentos` (índices, histórico, atestado, declaração de vínculo),
`calendario_academico`, `turmas_anteriores` — **em andamento**, não repetidos abaixo.

### Prioridade 1

1. **`aacc`** — (a) consultar ACCs registradas: lista agrupada (data, tipo, categoria,
   observação, CH, status), detalhe de cada registro e "Carga Horária Total Aprovada"; somar
   horas por grupo/categoria e por status. (b) `registrar_acc(arquivo, tipo, observacao,
   confirmar=False)`: ESCRITA em duas etapas ("Próximo Passo >>" + confirmação), com prévia
   (lista de tipos válidos lidos do select, CH do tipo) e só envia com `confirmar=True`.
2. **`plano_curso`** — Plano de Curso da turma: metodologia, critérios/fórmula de avaliação,
   horário de atendimento, cronograma de aulas (início, fim, descrição), datas de avaliações
   (Plano de Curso + Atividades > Avaliações) e referências.
3. **`integralizacao`** — resumo do cabeçalho do portal: CH obrigatória/optativa pendente, CH
   total do currículo, % integralizado (complementa `documentos`/índices; sem navegação extra).

### Prioridade 2

4. **`caixa_postal`** — listar mensagens da Caixa de Entrada (assunto, remetente, anexo,
   data); ler uma mensagem avisando que ela será marcada como lida.
5. **`forum_curso`** — ler o fórum do curso: tópicos ativos (título, autor, respostas, última
   postagem) e mensagens de um tópico. Somente leitura.
6. **`foruns_turma`** — fóruns da turma virtual: lista de fóruns, tópicos e mensagens.
7. **`questionarios`** — listar questionários da turma (título, prazo, situação), sem responder.
8. **`notas_turma`** — Ver Notas por turma (avaliações e pesos detalhados), com fallback para
   a mensagem "Ainda não foram lançadas notas."
9. **`programa_componente`** — Visualizar Programa: ementa, objetivos, conteúdo, CH,
   referências do componente.
10. **`matricula`** (somente consulta) — comprovante de matrícula (nº, turmas, situação,
    horários), orientações/análises da matrícula, plano de matrículas e resultado do
    processamento; comprovantes de férias/suplementar com mensagem de "sem dados".
11. **`turmas_proximo_semestre`** — turmas solicitadas pela coordenação para o próximo
    período (trata a mensagem "ainda não realizou nenhuma solicitação").
12. **`consultas_gerais`** — consultar componente curricular (ementa, pré/co-requisitos,
    equivalências) e estrutura curricular do curso (matriz, CH exigidas); depois turmas
    ofertadas (Consultar Turma).
13. **`biblioteca_emprestimos`** — empréstimos ativos (material, datas, prazo) e
    `renovar_emprestimos(ids, confirmar=False)` como ESCRITA leve com prévia.
14. **`biblioteca_acervo`** — pesquisa simples no acervo (título/autor/assunto, biblioteca) com
    disponibilidade dos exemplares.

### Prioridade 3

15. **`materiais_extras`** — Conteúdo/Página web, Referências e Vídeos da turma virtual.
16. **`enquetes`** — ver enquetes e resultados (sem votar).
17. **`participantes`** — docentes da turma (nome, departamento, e-mail) e contagem de
    discentes; Ver Grupo (membros do grupo do aluno). Cuidar de dados de terceiros.
18. **`biblioteca_conta`** — histórico de empréstimos, reservas, situação nas bibliotecas
    (sem emitir quitação), políticas de empréstimo, pesquisa de artigos.
19. **`solicitacoes_academicas`** (consulta) — andamento de trancamentos, solicitações de
    reposição de avaliação, turmas específicas/férias.
20. **`bolsas`** — Cadastro Único (adesões), acompanhamento de bolsa auxílio, oportunidades de
    bolsa, registros de interesse, minhas bolsas, declaração de discente prioritário (PDF).
21. **`pesquisa_ic`** — planos de trabalho de IC, projetos que participa, trabalhos do CIC e
    certificados/declarações de IC/CIC.
22. **`extensao`** — minhas ações como membro de equipe, certificados e declarações de
    extensão.
23. **`monitoria`** — meus projetos de monitoria e certificados de monitoria.
24. **`estagio`** — mural de vagas de estágio do curso.
25. **`atendimento_coordenacao`** — ler perguntas/respostas do Atendimento ao Aluno (sem
    enviar).
26. **`restaurante`** — saldo do cartão do RU (salta para o SIPAC; exige mapear o fluxo
    `entrarSistema.do`).
27. **`dossie`** — listar e baixar documentos do Dossiê Eletrônico do Aluno.

### Prioridade 4

28. **`estatisticas_turma`** — Situação dos Discentes e Linha do Tempo da turma virtual.
29. **`avaliacao_institucional`** (consulta) — avaliações anteriores e resultados liberados.
30. **`diploma`** — diploma digital, alunos aptos a colar grau, procedimentos pós-defesa de
    TCC (todos dependentes de período).
31. **`acoes_associadas`** — planos de trabalho e certificados de Ações Associadas.
32. **`mobilidade`** — inscrições em mobilidade (Relações Internacionais).
33. **`comunidades`** — comunidades virtuais do usuário.
34. **`ouvidoria`** — acompanhar manifestações; consultar processos do aluno.
35. **`buscas_institucionais`** — consultar cursos, unidades, ações de extensão, projetos de
    pesquisa/monitoria, defesas de pós-graduação, relatório de CH docente, atividades de campo,
    acervo dos docentes (hoje com erro), produções acadêmicas (lista de termos).
36. **`links_externos`** — regulamento da graduação, Biblioteca Digital, Repositório
    Institucional (só devolver URLs).
