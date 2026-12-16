# Inventário de funcionalidades do SIGAA (portal do discente)

Levantamento feito em **15/12/2026** navegando por todos os menus do portal do discente da UNIR
com uma conta de estudante de graduação. Versão: **SIGAA v4.19.16** (rodapé "SigBoss1 -
v4.19.16"), portal **beta** (`/sigaa/portais/discente/beta/discente.jsf`). Stack: JSF 1.2 +
RichFaces 3.3.3, Prototype.js. Status atualizado conforme as ferramentas existentes no código
(209 ferramentas; lista por área no [README](../README.md#ferramentas)). O mapeamento detalhado
de cada página está em [`docs/features/`](features/).

> Nenhum dado pessoal foi registrado aqui: só a **estrutura** (campos, colunas, mensagens).
> Ids `j_id_jsp_*` mudam por sessão/versão: localize links pelo texto visível.

## Legenda

**Tipo**: consulta · documento (HTML de impressão ou PDF com código de verificação) ·
download (binário) · escrita (altera dados no SIGAA).

**Status MCP**: ✅ existe (com o nome da ferramenta; inclui downloads e as leituras que mudam
estado de forma idempotente, `ler_mensagem` e `ler_pergunta_coordenacao`) · ✍️ escrita
existente, sempre com prévia + `token_confirmacao` + `confirmar=true` · ⬜ ainda não
implementado · ⛔ fora do escopo (o MCP não faz) · — não se aplica.

**Prioridade**: 1 = básico, comum a todo SIGAA e a qualquer estudante · 2 = útil e frequente ·
3 = específico · 4 = nichado.

## Decisões de escopo

- **15/12/2026**: passaram a ser escritas com prévia + confirmação, além de enviar tarefa,
  registrar AACC, renovar empréstimos e enviar mensagem na caixa postal: postar em fóruns
  (turma e curso), responder questionários, votar em enquetes, alterar nome do grupo,
  Gerenciar Perfil, preencher a Avaliação Institucional, inscrição em Atividades de Campo,
  serviços da biblioteca (cadastro, reservas, agendamento, DSI, ficha catalográfica,
  empréstimo entre bibliotecas, compra de livros e documento de quitação), alterar foto e
  avisar ausência do professor.
- **16/12/2026**: também passaram a ser escritas com prévia + confirmação:
  - **Ensino**: matrícula on-line (regular, suplementar e extraordinárias; férias e
    flexibilização de pré-requisito continuam **só consulta**), plano de matrículas,
    solicitação de turma específica/de férias/de pós-graduação, trancamento parcial e geral
    (este com segundo confirmador) e cancelamento, reposição de avaliação, validação de
    documentos para o registro do diploma e termo de autorização de produção acadêmica;
  - **Inscrições**: seleção de monitoria (e aceitar/recusar a convocação), editais de
    mobilidade e pré-cadastro de estágio; a inscrição em ações de extensão existe, mas na UNIR
    redireciona para o gov.br, então a ferramenta só consulta e explica;
  - **Assistência estudantil**: aderir ao Cadastro Único, solicitar/renovar bolsa auxílio,
    desbloqueio do RU, assinar a declaração/termo de bolsista e registrar interesse em bolsa;
  - **Pesquisa**: relatórios de IC, trabalho completo do CIC e justificativa de ausência;
  - **Comunicação**: pergunta e esclarecimento à coordenação e esclarecimento à Ouvidoria
    (nova manifestação: na UNIR redireciona ao Fala.BR, então a ferramenta devolve o link).
- **Continuam ⛔**: alterar dados pessoais e senha, senha de acesso por celular, compra de
  créditos do RU, dados bancários da monitoria, CAENE, Psicologia, mesário voluntário,
  comprovação de vacinação, auxílio financeiro/assinaturas no SIPAC, participação em
  comunidades virtuais, matrícula de férias e com flexibilização, inscrição em processo
  seletivo do mural de estágio, relatórios de extensão e de monitoria, treinamento CAPES e
  mensagem ao grupo da turma.

Ações acadêmicas oficiais só são confirmadas pelo próprio estudante, depois de ler a prévia;
o e2e nunca confirma escritas, e a execução real depende de autorização explícita do usuário
para aquela ação.

**Validação real**: várias ferramentas só foram vistas no estado vazio da conta usada, e só
`enviar_tarefa` e `enviar_mensagem` foram executadas no SIGAA real (com autorização do
usuário); as demais escritas foram validadas no real só até a prévia. O que ficou sem
validação está na seção "Sem validação real" de cada `docs/features/<nome>.md` e resumido no
[roadmap](roadmap.md#pendente).

## Observações gerais de navegação (valem para todas as áreas)

- **Sistemas vizinhos**: SIPAC (saldo do RU, compra de livros, auxílio financeiro) por GET em
  `/sigaa/entrarSistema.do?sistema=sipac&url=...`; a sessão segue o salto sem novo login
  (`302 → sipac.unir.br/sipac/logon.do?login=<LOGIN>&passaporte=true...` → página). Como essa
  URL leva o login, os loggers `httpx`/`httpcore` ficam em WARNING por padrão
  (`SIGAA_LOG_HTTP`). Caixa postal em `/cxpostal/` (outra aplicação, mesma sessão).
- **Menus do portal beta**: todos os itens são `<a href="#" onclick="jsfcljs(...)">` dentro de
  `form#form`, **exceto** alguns que são GET direto (marcados "GET" nas notas):
  Pesquisa (`/sigaa/pesquisa/...do`), Monitoria > Meus Projetos, Ver turmas anteriores,
  links do cabeçalho (`/sigaa/portal/discente/detalhar_indices`, `.../dados_pessoais`,
  `/sigaa/portais/discente/perfil.jsf`), Saldo do RU e Compras de Livro (saltam para o SIPAC).
- **Textos duplicados no menu** (o clique precisa considerar a seção, `li` do submenu):
  "Consultar" (Relatórios Parciais/Finais de IC), "Meus Planos de Trabalho"
  (Pesquisa/Extensão/Ações Associadas), "Consultar Projetos" (Pesquisa/Monitoria), "Meus
  Relatórios" (Extensão/Monitoria), "Visualizar Solicitações Enviadas" (Turma
  Específica/Férias), "Entrar em Contato" (Ouvidoria/CAENE). Os itens de Pesquisa são GET;
  então, entre os links `jsfcljs`, o primeiro "Consultar Projetos" já é o de Monitoria e o
  primeiro "Meus Planos de Trabalho" é o de Extensão. Ações Associadas usa a grafia
  "Certificados e Declaracões" (Extensão: "Declarações").
- **"Sem dados" no portal beta**: muitas funções, quando não há dados ou fora do período,
  **voltam ao portal** com `#painel-mensagens > div.alert.alert-danger` cujo conteúdo real é
  `div.conteudo > p <b>Ops!</b>` + `ul` **sem classe** `> li` (ex.: "Ops! Não há resultados
  liberados para consulta."). Algumas (Minhas Bolsas, Declaração de Bolsista, buscas sem
  resultado das Consultas Gerais) põem a mensagem como `li` **no mesmo `div.alert-warning`**
  do aviso global "O sistema será reiniciado às 22:00..."; só esse aviso deve ser ignorado.
  `parsers.extract_messages` trata todos esses casos.
- **Outras mensagens**: `ul.erros|info|warning|sucesso` nas páginas internas; "Nenhum item foi
  encontrado" em `p.empty-listing`/`p.vazio`; linha em vermelho de tabela vazia
  (`td[colspan] font color=red`); `td.erro` "Acesso Negado / Usuário Não Autorizado"; e a
  página de erro "Comportamento Inesperado!" (`#painel-erro`, ex.: Acervo dos Docentes), que
  vira mensagem de erro do próprio SIGAA. Circulação da biblioteca: `div` solto em vermelho
  ("Usuário não possui empréstimos ativos").
- **Páginas internas** (fora do portal) usam o layout clássico: `#conteudo`, título no
  breadcrumb "Portal do Discente > ...", legenda de ícones (`div.infoAltRem`: ": Visualizar :
  Emitir ..."), tabelas `table.listagem` (linhas `linhaPar`/`linhaImpar`; às vezes cabeçalho
  em `td` em vez de `th`), `table.formulario`, `table.visualizacao`, `table.subFormulario`.
- **Documentos** (índices, comprovantes, programa, atestado): página de impressão com "Emitido
  em dd/mm/aaaa hh:mm" e bloco de autenticação (número, data de emissão, código de
  verificação; verificação em `/sigaa/documentos/` ou `/sigaa/public`). Histórico e
  declaração de vínculo são **PDF** com o código no rodapé (extraído com `pypdf`).
- **Charset**: as páginas e os POSTs (inclusive AJAX) são ISO-8859-1; enviar UTF-8 corrompe
  acentos (`SIGAA_CHARSET`).
- **AJAX (A4J/RichFaces)**: autocompletes (`Richfaces.Suggestion`: destinatários da caixa
  postal, docente no relatório de CH, assuntos/autores da DSI, políticas de empréstimo) são
  POSTs com `AJAXREQUEST` e respondem XHTML parcial; os ids vêm do script da página.
- **Cabeçalho do portal beta** (sempre presente): IEPL, IEA, "CH. obrigatória pendente",
  "CH. optativa pendente", "CH. total do currículo" e % de integralização. O portal clássico
  (`GET /sigaa/portais/discente/discente.jsf`, sem trocar a preferência de layout) traz também
  "CH. Complementar Pendente".
- **Dados de terceiros**: participantes, linha do tempo, caixa postal, relatório de CH docente
  e lista de concluintes mostram nomes, matrículas e logins (em geral o CPF, inclusive em
  links `RedirectDocente?login=...` e `/shared/verFoto?...`): as ferramentas não os devolvem.
- JS da página usa Prototype.js (`Array.prototype.map` sobrescrito), relevante só para quem
  for inspecionar pelo navegador.

## Turma virtual (AVA)

Entrada: clique na turma em "Minhas turmas" (`jsfcljs` com `frontEndIdTurma`) ou, para
semestres anteriores, "Acessar Turma Virtual" em `GET /sigaa/portais/discente/turmas.jsf`;
navegação seguinte em `/sigaa/ava/index.jsf` pelo menu lateral (`div.itemMenu > a`, sempre
presente no HTML, mesmo recolhido). Todas as páginas abaixo são POST JSF no `formMenu`.

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Página principal | Turma > Principal | Tópicos de aula (título com datas, texto, arquivos, links, tarefas) e blocos laterais (Andamento das Aulas, Notícias, Enquete, Atividades, Avaliações, Mensagens dos Fóruns) | consulta | ✅ `turma_virtual`, `atividades_pendentes`, `turma_virtual_anterior` | 1 | `.topico-aula`, `.blocoDireita`; ver `mapeamento-sigaa.md` |
| Frequência | Alunos > Frequência | Mapa de frequências (Data, Situação) + totais e percentuais | consulta | ✅ `consultar_frequencia` | 1 | `table.listing`; texto com regra dos 75% |
| Tarefas (listar) | Atividades > Tarefas | "Tarefas Individuais"/"Tarefas Em Grupo": Título, Período de Entrega, Possui Nota, Envios + ícones; descrição logo abaixo da linha | consulta | ✅ `listar_tarefas`, `baixar_anexo_tarefa` (anexos do professor), `baixar_envio` | 1 | `/sigaa/ava/TarefaTurma/listar.jsf`; tabelas aninhadas (`jsf.linhas_internas`); a coluna "Envios" não é do aluno |
| Tarefas (enviar) | Atividades > Tarefas > ícone Enviar Tarefa | Formulário multipart de arquivo + comentário | escrita | ✍️ `enviar_tarefa` | 1 | `/sigaa/ava/TarefaTurma/enviarTarefa.jsf`; **envio real validado** (autorizado): "Operação realizada com sucesso!"; reenvio no prazo **substitui** o anterior; não há como cancelar |
| Arquivos | Materiais > Arquivos | Título, Descrição, Tópico de Aula + "Baixar Arquivo" | consulta + download | ✅ `listar_materiais`, `baixar_material` | 1 | `/sigaa/ava/ArquivoTurma/listar_discente.jsf`; download via `jsfcljs` ou `/sigaa/verArquivo?idArquivo=..&key=..` |
| Notícias | Turma > Notícias | Lista (título, data) e texto completo | consulta | ✅ `listar_noticias`, `noticias_recentes` | 1 | `/sigaa/ava/NoticiaTurma/listar.jsf` → `mostrar.jsf` (1 POST por notícia; limites de 15/5) |
| Plano de Curso | Turma > Plano de Curso | Metodologia, avaliação, atendimento, cronograma, avaliações, referências | consulta | ✅ `plano_de_curso` | 1 | `/sigaa/ava/PlanoCurso/visualizar.jsf` |
| Avaliações (datas) | Atividades > Avaliações | "Datas de Avaliações": Data, Hora, Descrição + Visualizar | consulta | ✅ `avaliacoes_turma` | 1 | `/sigaa/ava/DataAvaliacao/listar.jsf` |
| Ver Notas (por turma) | Alunos > Ver Notas | Notas por unidade/avaliação, pesos, média | consulta | ✅ `notas_da_turma` | 2 | Sem notas: "Ainda não foram lançadas notas." (volta com a página principal) |
| Visualizar Programa | Turma > Visualizar Programa | Componente, CH, Ementa, Objetivos, Conteúdo, Referências | documento | ✅ `programa_componente` | 2 | Página de impressão (`#relatorio-container`, `table.visualizacao`) |
| Fóruns (ler) | Turma > Fóruns | Fóruns, tópicos e mensagens | consulta | ✅ `foruns_turma`, `topicos_forum_turma`, `ler_topico_turma` | 2 | `/sigaa/ava/ForumTurma/lista.jsf`, `Foruns/view.jsf`, `Foruns/Mensagem/view.jsf`; nenhuma das 41 turmas da conta tinha fórum ("Nenhum fórum foi encontrado.") |
| Fóruns (postar) | Turma > Fóruns > tópico | Novo tópico/resposta | escrita | ✍️ `postar_topico_turma`, `responder_topico_turma` | 3 | `/sigaa/ava/Foruns/Mensagem/form.jsf` (modelado pelos JSPs públicos) |
| Questionários (ver) | Atividades > Questionários | Lista, prazos, situação | consulta | ✅ `listar_questionarios` | 2 | `/sigaa/ava/QuestionarioTurma/listarDiscente.jsf`; nunca abre um questionário |
| Questionários (responder) | idem > Responder | Instruções → "Acessar Questionário" → respostas → Enviar | escrita | ✍️ `responder_questionario` | 3 | Iniciar consome tentativa/cronômetro; fluxo modelado pelos fontes públicos |
| Participantes | Turma > Participantes | "Docentes (n)" e "Discentes (n)" | consulta | ✅ `participantes_turma` | 3 | `/sigaa/ava/participantes.jsf`; só nome/curso/departamento (sem matrícula, login, e-mail) |
| Conteúdo/Página web | Materiais > Conteúdo/Página web | Páginas de conteúdo do docente | consulta | ✅ `conteudos_turma` | 3 | `/sigaa/ava/ConteudoTurma/listar.jsf` |
| Referências | Materiais > Referências | Referências bibliográficas/links | consulta | ✅ `referencias_turma` | 3 | `/sigaa/ava/IndicacaoReferencia/listar.jsf` (bate com o JSP campo a campo) |
| Vídeos | Materiais > Vídeos | Vídeos (título, link) | consulta | ✅ `videos_turma` | 3 | `/sigaa/ava/VideoTurma/listar_discente.jsf` |
| Enquetes (ver) | Atividades > Enquetes | Enquetes e resultados | consulta | ✅ `listar_enquetes` | 3 | `/sigaa/ava/Enquete/listar.jsf` |
| Enquetes (votar) | idem | Votar | escrita | ✍️ `votar_enquete` | 3 | |
| Ver Grupo | Alunos > Ver Grupo | Nome do grupo, membros | consulta | ✅ `ver_grupo` | 3 | `/sigaa/ava/GrupoDiscentes/ver_grupo.jsf`; enviar mensagem ao grupo: ⛔ |
| Alterar nome do grupo | Alunos > Ver Grupo > Alterar | Novo nome (AJAX) | escrita | ✍️ `alterar_nome_grupo` | 4 | Só se o docente permitir (não visto na conta) |
| Situação dos Discentes | Estatística > Situação dos Discentes | "Estatísticas da Turma" (agregados) | consulta | ✅ `situacao_discentes_turma` | 4 | `/sigaa/ava/estatisticas.jsf`: **os números só existem numa imagem** (pizza Cewolf/JFreeChart, `/sigaa/cewolf?img=...`, expira em 5 s); percentuais medidos pelas cores (erro ≤ 0,2 p.p.) |
| Linha do Tempo | Estatística > Linha do Tempo | Ações na turma, filtro por datas | consulta | ✅ `linha_do_tempo_turma` | 4 | `/sigaa/ava/Relatorios/timeline.jsf`; descrições de correção trazem o nome do discente (removido) |
| Gerenciar Perfil | Turma > Gerenciar Perfil | Perfil do aluno na turma | consulta / escrita | ✅ `perfil_turma` / ✍️ `atualizar_perfil_turma` | 4 | `/sigaa/ava/PerfilUsuarioAva/form.jsf` |
| Trocar de Turma | botão no cabeçalho | Troca a turma aberta | navegação | — | — | Coberto por `Navegador.abrir_turma` |

## Ensino

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Minhas turmas do semestre | Portal > Minhas turmas | Código, componente, local, horário + datas | consulta | ✅ `listar_turmas` | 1 | `table.minhas-turmas` |
| Consultar Minhas Notas | Ensino > Consultar Minhas Notas | Notas de todos os períodos | consulta | ✅ `consultar_notas` | 1 | `table.tabelaRelatorio` por período |
| Consultar Índices Acadêmicos | Ensino > Consultar Índices Acadêmicos (ou "Detalhar índices", GET) | Sigla/Índice/Valor, estatísticas do curso | documento | ✅ `indices_academicos` | 1 | `/sigaa/graduacao/discente/relatorio_indices_discente.jsf`; geração lenta (10-20 s, `SIGAA_TIMEOUT_INDICES`) |
| Emitir Histórico | Ensino > Emitir Histórico / atalho | Histórico escolar | documento PDF | ✅ `baixar_historico` | 1 | PDF direto (`attachment`); código de verificação no rodapé |
| Emitir Atestado de Matrícula | Ensino > Emitir Atestado... / atalho | Atestado | documento | ✅ `baixar_atestado_matricula` | 1 | HTML imprimível ISO-8859-1 (`#relatorio-container`, `#autenticacao`) |
| Emitir Declaração de Vínculo | Ensino > Emitir Declaração de Vínculo / atalho | Declaração | documento PDF | ✅ `baixar_declaracao_vinculo` | 1 | PDF direto; código de verificação no rodapé |
| Calendário Acadêmico | Ensino > Calendário Acadêmico / atalho | Lista de calendários → visualização com prazos | consulta | ✅ `calendario_academico` | 1 | `/sigaa/administracao/calendario_academico/consulta.jsf` |
| Ver turmas anteriores | Portal > Ver turmas anteriores | "Todas as Turmas Virtuais (n)" por período + "Acessar Turma Virtual" | consulta | ✅ `listar_turmas_anteriores`, `turma_virtual_anterior` | 1 | GET `/sigaa/portais/discente/turmas.jsf`; base do `periodo` de todas as ferramentas por turma |
| Resumo de integralização | Cabeçalho do portal / portal clássico | CH pendentes, CH total, % integralizado | consulta | ✅ `integralizacao`, `componentes_pendentes` | 1 | Portal clássico GET `/sigaa/portais/discente/discente.jsf` (quadro "Integralizações"); pendentes = estrutura curricular × relatório de notas |
| **AACC – consultar registros** | Ensino > Registro de Atividades Curriculares Complementares | Lista agrupada; Data, Tipo, Observação, CH, Status; total aprovado | consulta | ✅ `listar_aacc`, `detalhar_aacc`, `baixar_comprovante_aacc`, `tipos_aacc` | 1 | Ver seção **AACC** abaixo |
| **AACC – registrar nova** | idem > "Cadastrar Novo Registro" | Upload de comprovante + tipo + observação | escrita | ✍️ `registrar_aacc` | 1 | Etapa 2 ("Próximo Passo >>") não validada no real |
| Ver Comprovante de Matrícula | Ensino > Matrícula On-Line > Ver Comprovante de Matrícula | Nº do comprovante, período, turmas, situação, horários | documento | ✅ `comprovante_matricula`, `baixar_comprovante_matricula` | 2 | `/sigaa/graduacao/matricula/comprovante_solicitacoes.jsf`; "Ver Resultado do Processamento" devolve a mesma página |
| Ver Resultado do Processamento | idem | Comprovante + relatório de cada turma | consulta | ✅ `resultado_processamento_matricula` | 2 | Relatório da turma em `/sigaa/relatorioProcessamento?idTurma=N` |
| Ver Orientações de Matrícula | idem > Ver Orientações de Matrícula | Solicitações analisadas + orientação geral | consulta | ✅ `orientacoes_matricula` | 2 | `/sigaa/graduacao/matricula/turmas_analisadas.jsf` |
| Meu Plano de Matrículas (ver / adicionar / remover) | idem > Meu Plano de Matrículas (+ Realizar Matrícula) | Turma, Componente, Situação, análise | consulta / escrita | ✅ `plano_matriculas` / ✍️ `adicionar_ao_plano`, `remover_do_plano` | 2 | `/sigaa/graduacao/matricula/plano_matricula/`: relatório (o "Cancelar" só sai da página); a edição é pela matrícula on-line, só no período (fora dele: "Ops! Não está no período oficial de matrículas on-line..."); sem prioridade entre itens. Execução só no FakeSigaa |
| Comprovante de matrícula em Férias / Suplementares | idem > Ver Comprovante ... Férias/Suplementares | Igual ao comprovante regular | documento | ✅ `comprovante_matricula_ferias`, `comprovante_matricula_suplementar` | 3 | Sem dados: "Ops! O discente selecionado não possui matrículas em componentes do período de férias vigente." |
| Consultar Turmas do Próx. Semestre | Ensino > Consultar Turmas do Próx. Semestre | Turmas solicitadas pela coordenação | consulta | ✅ `turmas_proximo_semestre` | 2 | Sem dados: "Ops! A coordenação de curso ainda não realizou nenhuma solicitação de turma para AAAA.P" |
| Consultar Componente Curricular | Ensino > Consultas Gerais > ... | Busca → detalhe (ementa, CH, requisitos) + programa | consulta | ✅ `consultar_componente` | 2 | `/sigaa/geral/componente_curricular/busca_geral.jsf` → `/sigaa/graduacao/componente_graduacao/view.jsf`, `componente_programa/programa_relatorio.jsf` |
| Consultar Estrutura Curricular | Ensino > Consultas Gerais > ... | Matriz curricular | consulta | ✅ `estrutura_curricular`, `optativas_disponiveis` | 2 | `/sigaa/geral/estrutura_curricular/busca_geral.jsf` → `/sigaa/graduacao/curriculo/lista.jsf` |
| Consultar Turma | Ensino > Consultas Gerais > Consultar Turma | Turmas ofertadas (filtros) | consulta | ✅ `consultar_turmas_ofertadas` | 3 | `/sigaa/ensino/turma/busca_turma.jsf`; busca sem resultado: `li` no `div.alert-warning` do aviso global |
| Consultar Curso | Ensino > Consultas Gerais > Consultar Curso | Cursos | consulta | ✅ `consultar_curso` | 4 | `/sigaa/geral/curso/busca_geral.jsf` |
| Consultar Unidades Acadêmicas | Ensino > Consultas Gerais > ... | Unidades | consulta | ✅ `unidades_academicas` | 4 | `/sigaa/geral/unidade/busca_geral.jsf` |
| Exibir Solicitações de Reposição de Avaliação | Ensino > Reposição de Avaliação > Exibir Solicitações | Data, Avaliação, Status | consulta | ✅ `andamento_solicitacoes` | 3 | Todas as solicitações abaixo vistas só vazias |
| Solicitar Reposição de Avaliação | Ensino > Reposição de Avaliação > Solicitar Reposição de Avaliação | Turmas com avaliações no prazo → formulário (justificativa + anexo) | consulta / escrita | ✅ `avaliacoes_para_reposicao` / ✍️ `solicitar_reposicao_avaliacao` | 3 | `/sigaa/graduacao/solicitacao_reposicao_prova/lista_turmas.jsf` → `form.jsf` (multipart, "Confirmar" grava e envia e-mail ao docente); lista e formulário vistos no real (só prévia); envio modelado pelo JSP |
| Exibir Andamento do Trancamento (Parcial / Suplementar) | Ensino > Trancamento Parcial > Exibir Andamento... | Solicitações e situação | consulta | ✅ `andamento_solicitacoes` | 3 | |
| Exibir Solicitações de Trancamento Geral | Ensino > Trancamento Geral > Exibir Solicitações | Lista | consulta | ✅ `andamento_solicitacoes` | 4 | |
| Trancar / Trancar em Período Suplementar / Iniciar Trancamento Geral (e cancelar) | Ensino > Trancamento Parcial de Matrícula > Trancar, Trancar Matrícula em Período Suplementar; Trancamento Geral > Iniciar Solicitação de Trancamento Geral | Turmas trancáveis + motivo → resumo → senha; condições + "Estou ciente" → senha | consulta / escrita | ✅ `turmas_trancaveis` / ✍️ `trancar_turmas`, `trancamento_geral` (2º confirmador), `cancelar_trancamento` | 3 | `/sigaa/ensino/trancamento_matricula/solicitacao.jsf` (vista fora do prazo: linhas `tr.desabilitado` "Prazo expirado", motivos 1-8); trancamento geral fora do prazo volta ao portal "Ops! O período oficial para Trancamento Geral estende-se de ..."; resumo/confirmação modelados pelas JSPs públicas ([trancamento.md](features/trancamento.md)) |
| Visualizar Solicitações de Turma Específica / de Férias | ... > Visualizar Solicitações Enviadas | Andamento | consulta | ✅ `andamento_solicitacoes` | 4 | Link escolhido dentro do `li` da seção (texto duplicado) |
| Solicitar Turma Específica / de Férias (e cancelar) | idem > Solicitar Turma Específica / Solicitar Turma de Férias | Busca do componente → "Selecionar Turma" → "Confirmar Solicitação" | consulta / escrita | ✅ `formulario_solicitacao_turma` / ✍️ `solicitar_turma`, `cancelar_solicitacao_turma` | 4 | `/sigaa/graduacao/solicitacao_ensino_individual/form.jsf`; fora do período volta ao portal ("Ops! O período oficial para Solicitação de Ensino Individualizado é de à", "...turma de férias não esta definido no calendário acadêmico"); telas internas modeladas pelas JSPs públicas ([solicitar_turmas.md](features/solicitar_turmas.md)) |
| Emitir Comprovante de Solicitações (Turma Específica / Férias) | idem | Comprovante | documento | ✅ `comprovante_solicitacoes_turmas`, `baixar_comprovante_solicitacoes` | 4 | Link escolhido dentro do `li` da seção (texto duplicado); sem dados volta ao portal: "Ops! O Discente não possui nenhuma solicitação de Específica pendente." (com dados: modelado) |
| Solicitar Matrícula em Turma de Pós-graduação | Ensino > Solicitar Matrícula em Turma de Pós-graduação > Solicitar Matrícula | Programas com matrícula aberta → turmas abertas → Adicionar → Confirmar seleção → senha | consulta / escrita | ✅ `formulario_solicitacao_turma` / ✍️ `solicitar_turma(tipo="pos_graduacao")` | 4 | `/sigaa/graduacao/matricula/pos/opcoes_programas_pos.jsf` e `turmas_abertas.jsf` vistos no real (checkbox `selecaoTurmas`); seleção/resumo modelados pelas JSPs públicas |
| Ver Comprovante (Turma de Pós-graduação) | idem | Comprovante | documento | ✅ `comprovante_solicitacao_pos_graduacao`, `baixar_comprovante_solicitacoes` | 4 | Sem dados volta ao portal com `div.alert-warning` "Você ainda não solicitou matrícula no semestre AAAA.P" (com dados: modelado) |
| Realizar Matrícula (regular) / em Período Suplementar | Ensino > Matrícula On-Line > Realizar Matrícula [em Período Suplementar] | Instruções → turmas do currículo → turmas selecionadas → resumo com senha | consulta / escrita | ✅ `turmas_para_matricula` / ✍️ `realizar_matricula` | 2 | Modelado pelos JSPs (`graduacao/matricula/`); fora do período: "Ops! Não está no período oficial de matrículas on-line..." / "Ops! Nenhum calendário acadêmico suplementar vigente..."; com turmas: **não validado no real** ([matricula_online.md](features/matricula_online.md)) |
| Realizar Matrícula Extraordinária (+ em Turma de Férias / Suplementar) | idem > Realizar Matrícula Extraordinária... | Busca de turmas com vagas → confirmação com senha (matrícula imediata) | consulta / escrita | ✅ `turmas_para_matricula` / ✍️ `realizar_matricula` (1 turma) | 3 | Fora do período: "Ops! Não está no período de matrícula extraordinária[, para turmas de férias]."; com turmas: não validado no real |
| Realizar Matrícula em Turma de Férias / com Flexibilização de Pré-requisito | idem | Lista de turmas (termo de férias; flex sem senha) | consulta | ✅ `turmas_para_matricula` (escrita ⛔) | 4 | "Remover Matrícula" da lista de férias grava direto: nunca clicado |
| Avaliação Institucional: Preencher (+ atalho) | Ensino > Avaliação Institucional > Preencher | Lista → questionário (Salvar/Finalizar) | consulta / escrita | ✅ `formulario_avaliacao_institucional` / ✍️ `preencher_avaliacao_institucional` | 4 | `/sigaa/avaliacao/calendario/lista.jsf` → `/sigaa/avaliacao/discente.jsf`; fora do período o `tbody` vem vazio **sem mensagem** |
| Avaliação Institucional: Rever a Avaliação Anterior | idem > Rever... | Lista + respostas dadas | consulta | ✅ `rever_avaliacao_anterior` | 4 | `lista_anterior.jsf` → `/sigaa/avaliacao/view_discente.jsf` (campos `disabled`) |
| Avaliação Institucional: Consultar o Resultado | idem > Consultar o Resultado | Resultados liberados | consulta | ✅ `resultado_avaliacao_institucional` | 4 | Sem dados: "Ops! Não há resultados liberados para consulta." |
| Observações sobre as minhas Turmas | Ensino > Avaliação Institucional > Observações... | — | consulta | ✅ `observacoes_turmas` | 4 | "Acesso Negado – Usuário Não Autorizado" (`td.erro`) para estudantes |
| Acompanhar Procedimentos após Defesa de TCC | Ensino > Acompanhar Procedimentos... | Fluxo pós-defesa | consulta | ✅ `procedimentos_pos_tcc` | 4 | Fora do período: "Ops! Não está no Período Oficial de Implantação do Fluxo..." |
| Produções Acadêmicas: Termo de Autorização | Ensino > Produções Acadêmicas > Termo de Autorização | "Produções Acadêmicas (n)" → "Assinar Termo de Autorização" (texto, fomento, Pública/Embargada, senha) | consulta / escrita | ✅ `producoes_academicas`, `termo_autorizacao_producao` / ✍️ `assinar_termo_autorizacao` | 4 | `/sigaa/biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsf` → `assinaTermoAutorizacaoPublicacaoAcademica.jsf`; conta sem produções: formulário modelado pelo JSP; "Alterar Termo" (embargo) e "Visualizar" (gera documento autenticado) não são usados |
| Atividades de Campo | Ensino > Atividades de Campo | Busca (filtros) e inscrição | consulta / escrita | ✅ `buscar_atividades_campo` / ✍️ `inscrever_atividade_campo` | 4 | `/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf`; nenhuma atividade cadastrada na UNIR (lista e inscrição modeladas) |
| Impressão de Diploma Digital | Ensino > Impressão de Diploma Digital | "Diploma Digital Válido" + Visualizar | documento | ✅ `diploma_digital`, `baixar_diploma_digital` | 4 | `/sigaa/diplomas/diploma_digital/lista.jsf`; vazio: "Nenhum diploma digital encontrado." |
| Alunos Aptos a Colar Grau | Ensino > Alunos Aptos a Colar Grau | Lista de concluintes | consulta | ✅ `aptos_colar_grau` | 4 | Fora do período: "Ops! ... Não está no período de divulgação da lista de concluintes..."; devolve só `na_lista`/total |
| Solicitar Validação de Documentos para Registro de Diploma | Ensino > Solicitar Validação de Documentos para Registro de Diploma | Documentos exigidos (PDF) → um arquivo por documento → "Submeter" | consulta / escrita | ✅ `documentos_validacao_diploma` / ✍️ `solicitar_validacao_documentos` | 4 | `/sigaa/diplomas/documentos_diploma/form_solicitacao_discente.jsf` (multipart; cada arquivo é enviado no `onchange`, só o "Submeter" grava); com solicitações anteriores: `solicitacoes.jsf` + "Cadastrar Nova Solicitação"; formulário visto no real (só prévia) |
| Regulamento da graduação | Atalho do portal | Link externo (PDF genérico da UFRN) | link externo | ✅ `links_uteis` | 4 | Só devolve a URL |

### AACC (Atividades Curriculares Complementares)

Menu: **Ensino > Registro de Atividades Curriculares Complementares** (`jsfcljs` no portal beta).
Detalhes e o fluxo da escrita em [`features/aacc.md`](features/aacc.md).

**1. Lista de registros** (resposta do POST; `form#form` aponta para
`/sigaa/graduacao/registro_atividade_autonoma/lista.jsf`, título "Registro da Atividade
Curricular Complementar"):

- Legenda de ações: "Cadastrar Novo Registro" (link `jsfcljs`), ícones "Visualizar Registro" e
  "Alterar Registro".
- Caption: "Registros de Atividades Curriculares Complementares do Discente (N)".
- `form#form` > `table.listagem`. Cabeçalho (`th`): **Data | Tipo | Observação / Descrição |
  CH | Status | (ícone) | (ícone)**.
- Linha de grupo: `td.subFormulario[colspan=7]` com o nome do grupo (ex.: "ATIVIDADES
  ACADÊMICO CIENTÍFICO-CULTURAIS - AACC").
- Linhas de dados `tr.linhaPar|linhaImpar`: **as 5 primeiras células são `th`** (não `td`):
  data `dd/mm/aaaa`; tipo; observação; CH ("10.0h"); status (ex.: "SUBMETIDO PARA ANÁLISE").
  6ª célula: `a[title="Detalhar Anotação"]` (`jsfcljs`, `img[src$=view.gif]`). 7ª célula:
  ação "Alterar" (vazia quando o status é "SUBMETIDO PARA ANÁLISE").
- `tfoot`: "Carga Horária Total Aprovada: Nh". Não há total exigido por categoria na página;
  a CH máxima de cada tipo aparece no select do formulário (ex.: "(10.0h)").

**2. Detalhar registro** (ícone "Detalhar Anotação"): `table.visualizacao` com `th`:
Matrícula, Nome (não devolvidos), Tipo da Atividade, Comprovante (link `jsfcljs` "Baixar
Arquivo"), Carga Horária Desenvolvida ("10,00 h"), Observações, Status.

**3. Formulário de novo registro** ("Cadastrar Novo Registro"):

- `form#form`, **`enctype="multipart/form-data"`**,
  `action=/sigaa/graduacao/registro_atividade_autonoma/form.jsf`.
- Campos obrigatórios: `form:arquivo` (`input type=file`, sem `accept` nem limite declarado),
  `form:tipoAtividadeAutonoma` (`select`, `0` = "-- SELECIONE --", sem AJAX) e
  `form:observacoes` (texto, `maxlength=80`). Não há campo de CH nem de data: a CH vem do tipo.
- Botões: `form:btnCancelar` e **`form:submeter` ("Próximo Passo >>")**, que leva a uma
  segunda etapa **nunca aberta no SIGAA real** (`registrar_aacc` a interpreta de forma
  tolerante e para se a tela for inesperada).
- Opções do select: rótulo `"<GRUPO>/<CATEGORIA> - <DESCRIÇÃO> (<CH>h)"`; os valores são ids
  internos que **variam por currículo** (ler sempre do HTML; `tipos_aacc`). No currículo
  mapeado: 22 opções em ACADÊMICA, CIENTÍFICA, CULTURAL e EXTENSÃO.

## Documentos

Itens que geram documento oficial com código de verificação (repetidos de outras áreas).

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Histórico acadêmico | Ensino > Emitir Histórico / atalho | Histórico completo | documento PDF | ✅ `baixar_historico` | 1 | Rodapé: "... acesse https://sigaa.unir.br/sigaa/public, informando a matrícula, data de emissão e o código de verificação"; nome do arquivo do servidor (com a matrícula) é descartado |
| Atestado de matrícula | Ensino > Emitir Atestado / atalho | Atestado do período | documento HTML | ✅ `baixar_atestado_matricula` | 1 | Salvo com `<meta charset>` e `<base href>` para abrir no navegador |
| Declaração de vínculo | Ensino > Emitir Declaração de Vínculo / atalho | Declaração | documento PDF | ✅ `baixar_declaracao_vinculo` | 1 | Como o histórico |
| Índices acadêmicos | Ensino > Consultar Índices Acadêmicos | ver Ensino | documento | ✅ `indices_academicos` | 1 | |
| Comprovante de matrícula | Ensino > Matrícula On-Line > Ver Comprovante | ver Ensino | documento | ✅ `baixar_comprovante_matricula` | 2 | |
| Programa do componente | Turma virtual > Visualizar Programa | ver Turma virtual | documento | ✅ `programa_componente` | 2 | |
| Declaração de Discente Prioritário | Bolsas > Cadastro Único > Declaração de Discente Prioritário | PDF direto | documento PDF | ✅ `baixar_declaracao_prioritario` | 3 | O POST devolve `application/pdf` (~5 KB) |
| Certificados/declarações de IC, Extensão, Monitoria, Ações Associadas | ver respectivas áreas | listas com "Emitir Declaração"/"Emitir Certificado" | documento | ✅ `baixar_certificado_ic`, `baixar_certificado_extensao`, `baixar_certificado_monitoria`, `baixar_certificado_acao_associada` | 3 | IC, CIC e extensão: emissão real conferida (PDF) |
| Documento de Quitação da biblioteca | Biblioteca > Verificar minha Situação | **Emitir encerra o vínculo com a biblioteca** | escrita | ✍️ `emitir_quitacao` | 4 | Exige também `confirmar_encerramento_vinculo=true`; consulta separada em `situacao_biblioteca` |

## Biblioteca

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Visualizar Empréstimos Ativos | Biblioteca > Empréstimos > Visualizar Empréstimos Ativos | Empréstimos em aberto (material, datas, prazo) | consulta | ✅ `emprestimos_ativos` | 2 | `/sigaa/biblioteca/circulacao/visualizaMeusEmprestimos.jsf`; vazio: `div` vermelho "Usuário não possui empréstimos ativos" |
| Renovar Meus Empréstimos | Biblioteca > Empréstimos > Renovar | Renováveis com seleção + "Renovar Empréstimos Selecionados" | escrita | ✍️ `renovar_emprestimos` | 2 | `/sigaa/biblioteca/circulacao/renovaMeusEmprestimos.jsf`; vazio: "Você não possui empréstimos ativos renováveis" |
| Pesquisar Material no Acervo | Biblioteca > Pesquisar Material no Acervo | Busca simples/multicampo/avançada/autoridades | consulta | ✅ `pesquisar_acervo` | 2 | `.../pesquisa_interna/buscaInternaAcervo.jsf` (aba Multi Campo); sem resultado: "Ops! Não foram encontrados resultados para a busca com estes parâmetros." |
| Meu Histórico de Empréstimos | Biblioteca > Empréstimos > Meu Histórico | Data Inicial/Final + "Emitir Histórico" | documento | ✅ `historico_emprestimos` | 3 | `/sigaa/biblioteca/circulacao/emiteHistoricoEmprestimos.jsf`; a página mostra dados cadastrais do usuário (não devolvidos) |
| Visualizar Minhas Reservas | Biblioteca > Reservas > Visualizar Minhas Reservas | Reservas | consulta | ✅ `minhas_reservas` | 3 | Vazio: volta ao portal "Ops! O discente não possui solitações de reserva de materiais." (grafia do SIGAA) |
| Solicitar Nova Reserva / Cancelar Reserva | Reservas de Materiais; ficha do título (`linkSolicitarReserva`); ícone "Cancelar Reserva" | Reserva por biblioteca | escrita | ✍️ `solicitar_reserva`, `cancelar_reserva` | 3 | |
| Verificar minha Situação | Biblioteca > Verificar minha Situação / Emitir Documento de Quitação | Situação nas bibliotecas, vínculos | consulta | ✅ `situacao_biblioteca` | 3 | `/sigaa/biblioteca/circulacao/verificaSituacaoUsuarioBiblioteca.jsf`; botão "Emitir Quitação" só via `emitir_quitacao` |
| Visualizar as Políticas de Empréstimo | Biblioteca > Informações ao Usuário > Políticas | Selects Biblioteca e Vínculo (AJAX) → prazos e quantidades | consulta | ✅ `politicas_emprestimo` | 3 | `.../circulacao/paginaMostraInformacoesPoliticasEmprestimos.jsf` |
| Visualizar meus Vínculos no Sistema | Biblioteca > Informações ao Usuário > Vínculos | Nível, Tipo, Status, Permite Empréstimos? | consulta | ✅ `vinculos_biblioteca` | 4 | `.../circulacao/paginaMostraInforamacoesVinculosUsuario.jsf` (grafia do SIGAA) |
| Agendamento de Empréstimo | Biblioteca > Empréstimos > Agendamento | "Meus Agendamentos" + Novo Agendamento | consulta / escrita | ✅ `meus_agendamentos` / ✍️ `agendar_emprestimo` | 4 | Na conta mapeada não havia "Novo Agendamento" (indisponível) |
| Cadastrar para Utilizar os Serviços | Biblioteca > Cadastrar... | Termo + senha da biblioteca | escrita | ✍️ `cadastrar_biblioteca` | 4 | Nunca aberto no real (o cadastro pode ser imediato) |
| Disseminação Seletiva da Informação (DSI) | Biblioteca > DSI > Cadastrar Interesse | Perfil de interesse (assuntos, autores por autocomplete) | consulta / escrita | ✅ `interesses_dsi` / ✍️ `cadastrar_interesse_dsi` | 4 | `/sigaa/biblioteca/disseminacao_seletiva_informacao/listaMeuPerfilDeInteresse.jsf` |
| Ficha Catalográfica | Serviços ao Usuário > Serviços Diretos > Ficha Catalográfica | Solicitações + formulário multipart | consulta / escrita | ✅ `minhas_fichas_catalograficas` / ✍️ `solicitar_ficha_catalografica` | 4 | Upload do trabalho (restrito por `uploads.py`) |
| Empréstimo entre Bibliotecas | Serviços ao Usuário > Serviços Diretos > Solicitar Empréstimo entre Bibliotecas | Solicitações + busca no acervo → "Selecionar" | consulta / escrita | ✅ `emprestimos_entre_bibliotecas` / ✍️ `solicitar_emprestimo_entre_bibliotecas` | 4 | `.../informacao_referencia/solicitacao_emprestimo/minhasSolicitacoes.jsf` |
| Compras de Livro (solicitar e acompanhar) | Biblioteca > Compras de Livro | Requisições no SIPAC + "Cadastrar Nova Requisição" | consulta / escrita | ✅ `solicitacoes_compra_livros` / ✍️ `solicitar_compra_livro` | 4 | GET `/sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true&...&url=listaReqBiblioteca.do%3Facao=474` (lista) e `manipulaReqBiblioteca.do%3Facao=480` (acompanhar) → SIPAC |
| Pesquisar Artigo no Acervo | Biblioteca > Pesquisar Artigo no Acervo | Busca (Título, Autor, Palavra-Chave) → Autor, Título, Palavras-chave + "Mostrar Detalhes" (A4J: periódico, volume, páginas, situação) | consulta | ✅ `pesquisar_artigos` | 3 | `form#formBuscaInternaArtigos` (`.../pesquisa_interna/buscaInternaAcervoArtigos.jsf`); sem resultado: "Ops! Não foram encontrados resultados..."; corta em 300 resultados |
| Biblioteca Digital / Repositório Institucional | Biblioteca > ... | Links externos | link externo | ✅ `links_uteis` | 4 | Biblioteca Digital: `sistemas.unir.br/autenticador-colecoes`; Repositório: `jsfcljs` cujo POST responde **302** para `http://www.ri.unir.br` (URL não está no HTML; devolvida como "conhecida") |
| Treinamento CAPES | Biblioteca > ... | Inscrição | escrita | ⛔ | — | |

## Pesquisa

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Certificados e Declarações de IC | Pesquisa > Certificados e Declarações > Iniciação Científica | Planos + Emitir Declaração/Certificado | consulta + documento | ✅ `certificados_ic`, `baixar_certificado_ic` | 3 | `/sigaa/pesquisa/declaracoesPesquisa/lista_declaracao_bolsista_plano_trabalho.jsf` |
| Congresso de IC: Certificados | Pesquisa > Congresso de IC > Certificados | Trabalhos por edição + Emitir | consulta + documento | ✅ `certificados_ic`, `baixar_certificado_ic` | 3 | `/sigaa/pesquisa/certificados_CIC/listar_autor_certificado.jsf` |
| Congresso de IC: Meus Trabalhos | Pesquisa > Congresso de IC > Meus Trabalhos | Código, Título, Participação, Status | consulta | ✅ `trabalhos_cic` | 3 | GET `/sigaa/pesquisa/resumoCongresso.do?dispatch=listarResumosAutor`; "Editar Trabalho" ⛔ |
| Projetos que Participo | Pesquisa > Projeto de Pesquisa > Projetos que Participo | Projeto, Função, CH, período, situação | consulta | ✅ `projetos_pesquisa(meus=true)` | 3 | `/sigaa/projetos/MembroProjeto/projetos_que_participo.jsf` |
| Meus Planos de Trabalho (IC) | Pesquisa > Plano de Trabalho > Meus Planos | Planos agrupados por orientador + detalhe | consulta | ✅ `meus_planos_ic` | 3 | GET `/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente` |
| Consultar Projetos de Pesquisa | Pesquisa > Projeto de Pesquisa > Consultar Projetos | Busca | consulta | ✅ `projetos_pesquisa(meus=false)` | 4 | GET `/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta&popular=true` |
| Relatórios de IC (Parciais/Finais): Consultar | Pesquisa > Relatórios de IC > ... > Consultar | Cota, Orientador, Submetido?, Parecer? | consulta | ✅ `relatorios_ic` | 4 | GET `relatorioBolsaFinal.do`/`relatorioBolsaParcial.do?dispatch=listarRelatorios`; parciais sem dados voltam ao portal com "Ops!" |
| Relatórios de IC (Parciais/Finais): Enviar | Pesquisa > Relatórios de IC > ... > Enviar | Planos → formulário (textos com limite; final: tipo/progresso da pesquisa e ODS) → "Apenas Gravar (Rascunho)" ou "Gravar e Enviar" (ao orientador) | consulta / escrita | ✅ `formulario_relatorio_ic` / ✍️ `enviar_relatorio_ic` | 4 | GET `relatorioBolsa{Parcial,Final}.do?dispatch=listarPlanos` → `popularEnvio`; POST `dispatch=gravar`/`enviar` (modelado pelos JSPs públicos; conta sem plano em andamento: "Ops! Não foram encontrados planos...") |
| CIC: Submeter Trabalho Completo | Pesquisa > Congresso de IC > Submeter Trabalho Completo | Planos → seta (abre o formulário preenchido com o relatório final) → vídeo MP4 → "Avançar >>" → termo de imagem → "Submeter Resumo" | consulta / escrita | ✅ `formulario_trabalho_cic` / ✍️ `submeter_trabalho_cic` | 4 | `/sigaa/pesquisa/congresso_iniciacao_cientifica/lista_plano_trabalho.jsf` (lista vista no real) → `submeter_trabalho_completo.jsf` → `view.jsf` (modelados pelos JSPs públicos) |
| CIC: Justificar Ausência - Autor | Pesquisa > Congresso de IC > Justificar Ausência - Autor | Justificativa (até 1000) + arquivo → "Cadastrar" | escrita | ✍️ `justificar_ausencia_cic` | 4 | `/sigaa/pesquisa/justificativa_ausencia_cic/formDiscente.jsf`; fora do período: "Ops! Não é permitido realizar justificativa de ausência fora do período..." |

## Extensão

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Minhas Ações como Membro da Equipe | Extensão > Minhas Ações como Membro da Equipe | Código, Título, Data Cadastro + Visualizar | consulta | ✅ `minhas_acoes_extensao` | 3 | `/sigaa/extensao/DiscenteExtensao/atividades_discente.jsf` |
| Certificados e Declarações | Extensão > Certificados e Declarações | 3 listas (equipe, público-alvo, discente de extensão) + Emitir | consulta + documento | ✅ `certificados_extensao`, `baixar_certificado_extensao` | 3 | `/sigaa/extensao/DocumentosAutenticados/lista.jsf`; **nunca** abrir "Visualizar Dados do Participante" (mostra CPF, endereço, contato) |
| Consultar Ações | Extensão > Consultar Ações | Busca | consulta | ✅ `acoes_extensao` | 4 | `/sigaa/extensao/Atividade/lista.jsf` |
| Meus Planos de Trabalho | Extensão > Meus Planos de Trabalho | Ação, Vínculo, Início, Fim, Situação | consulta | ✅ `planos_trabalho_extensao` | 4 | `/sigaa/extensao/PlanoTrabalho/planos_discente.jsf`; vazio: "Usuário atual não participa ou participou como discente de ações de extensão." |
| Meus Relatórios | Extensão > Meus Relatórios | Ação, Data Envio, Parecer | consulta (+ escrita ⛔) | ✅ `relatorios_extensao` | 4 | `/sigaa/extensao/RelatorioBolsistaExtensao/lista.jsf`; Cadastrar/Editar/Enviar/Cancelar ⛔ |
| Visualizar Resultados das Inscrições | Extensão > Visualizar Resultados das Inscrições | Resultado de seleções | consulta | ✅ `resultados_inscricoes_extensao` | 4 | Sem dados: "Ops! Você não participou de nenhum processo seletivo de extensão..." |
| Cursos e eventos com inscrição aberta (lista pública) | (público) `/sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf` | Título, Tipo, Inscrições até, Vagas | consulta | ✅ `acoes_com_inscricao_aberta` | 3 | GET sem formulário; cabeçalho em 2 linhas (Vagas com `colspan`) |
| Inscrição On-line em Ações de Extensão | Extensão > Inscrição On-line | Lista de períodos abertos > Inscrever-se > formulário (instituição, arquivo, questionário) > Confirmar Inscrição | escrita | ✍️ `inscrever_acao_extensao` | 3 | Na UNIR (16/12/2026) o menu leva ao login **gov.br** da Área de Inscritos: a prévia explica e não gera token; taxa/termos ou campo desconhecido também impedem. [inscricao_extensao.md](features/inscricao_extensao.md) |

## Monitoria e Ações Associadas

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Meus Projetos de Monitoria | Monitoria > Meus Projetos de Monitoria | Projetos + Visualizar Monitoria | consulta | ✅ `meus_projetos_monitoria` | 3 | GET `/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf`; Dados Bancários ⛔; Aceitar/Recusar ✍️ `responder_convocacao_monitoria` |
| Meus Relatórios (Monitoria) | Monitoria > Meus Relatórios | Lista de Projetos do Monitor | consulta (+ escrita ⛔) | ✅ `relatorios_monitoria` | 4 | `/sigaa/monitoria/RelatorioMonitor/lista.jsf` |
| Certificados de Projetos / do SID (EIPE) | Monitoria > Meus Certificados > ... | Projeto/participação + Emitir | consulta + documento | ✅ `certificados_monitoria`, `baixar_certificado_monitoria` | 3 | `/sigaa/monitoria/DocumentosAutenticados/lista_discentes.jsf`, `/sigaa/monitoria/ResumoSid/lista_participacoes.jsf` |
| Consultar Projetos (Monitoria/ensino) | Monitoria > Consultar Projetos | Busca | consulta | ✅ `projetos_monitoria` | 4 | `/sigaa/monitoria/ProjetoMonitoria/consultar_projeto.jsf`; nenhum projeto da UNIR na data |
| Visualizar Resultado da Seleção | Monitoria > Visualizar Resultado da Seleção | Resultado | consulta | ✅ `resultado_selecao_monitoria` | 4 | Sem dados: volta ao portal com alerta |
| Inscrever-se em Seleção de Monitoria | Monitoria > Inscrever-se | Busca de oportunidades (tipo MONITORIA) > Inscrever-se neste projeto > Inscrever-se na Seleção | consulta + escrita | ✅ `selecoes_monitoria_abertas` / ✍️ `inscrever_selecao_monitoria` | 3 | `/sigaa/graduacao/agregador_bolsa/busca.jsf` > `monitoria/DiscenteMonitoria/inscricao_discente.jsf`; sem seleções na UNIR em 16/12/2026. [inscricao_monitoria.md](features/inscricao_monitoria.md) |
| Aceitar ou Recusar Monitoria | Monitoria > Meus Projetos > ícone (só convocados) | Aceitar SIM/NÃO + justificativa | escrita | ✍️ `responder_convocacao_monitoria` | 3 | `aceitar_recusar_monitoria.jsp`; dados bancários fora do escopo |
| Ações Associadas: Consultar | Ações Associadas > Consultar Ações Associadas | Busca | consulta | ✅ `acoes_associadas` | 4 | `/sigaa/projetos/ProjetoBase/lista.jsf` |
| Ações Associadas: Meus Planos de Trabalho | Ações Associadas > Meus Planos de Trabalho | Ação, Vínculo, Início, Fim, Situação | consulta | ✅ `planos_acoes_associadas` | 4 | `/sigaa/projetos/PlanoTrabalho/planos_discente.jsf` |
| Ações Associadas: Certificados e Declarações | Ações Associadas > Certificados e Declaracões | Membro/Planos + Emitir | documento | ✅ `certificados_acoes_associadas`, `baixar_certificado_acao_associada` | 4 | `/sigaa/projetos/DeclaracaoCertificado/certificados_declaracoes_discente.jsf` |

## Bolsas

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Cadastro Único: Consultar Adesões | Bolsas > Cadastro Único > Consultar Adesões | Ano-Período, Data, Situação (+ parecer) | consulta | ✅ `cadastro_unico` | 3 | `/sigaa/sae/cadastro_unico/adesao/adesoes_discente.jsf` |
| Acompanhar Solicitação de Bolsa Auxílio | Bolsas > Solicitação de Bolsas > Acompanhar... | Períodos de divulgação + solicitações | consulta | ✅ `acompanhar_bolsa_auxilio` | 3 | `/sigaa/sae/BolsaAuxilio/acompanhamento.jsf` |
| Oportunidades de Bolsa (+ atalho) | Bolsas > Oportunidades de Bolsa | Busca por tipo (8 tipos) | consulta | ✅ `oportunidades_bolsa` | 3 | `/sigaa/graduacao/agregador_bolsa/busca.jsf` (1 POST por tipo) |
| Acompanhar Meus Registros de Interesse | Bolsas > Acompanhar Meus Registros de Interesse | Descrição, Tipo, Status | consulta | ✅ `registros_interesse` | 3 | `/sigaa/graduacao/agregador_bolsa/acompanhamento_interesse/lista.jsf` |
| Minhas Bolsas na Instituição | Bolsas > Minhas Bolsas na Instituição | Bolsas | consulta | ✅ `minhas_bolsas` | 3 | Sem dados: volta ao portal com `li` no `div.alert-warning` do aviso global ("Não foram encontradas bolsas remuneradas...") |
| Acompanhar Solicitação de Desbloqueio do RU | Bolsas > Solicitação de Bolsas > Acompanhar... RU | Solicitações e período | consulta | ✅ `acompanhar_desbloqueio_ru` | 4 | `/sigaa/sae/desbloqueioAcessoRU/acompanhar_solicitacao.jsf` |
| Declaração de Bolsista: Visualizar Assinaturas | Bolsas > Declaração de Bolsista > Visualizar Assinaturas | Assinaturas | consulta | ✅ `declaracao_bolsista` | 4 | Sem dados: como Minhas Bolsas |
| Declaração de Discente Prioritário | Bolsas > Cadastro Único > ... | PDF | documento PDF | ✅ `baixar_declaracao_prioritario` | 3 | ver Documentos |
| Cadastro Único: Aderir | Bolsas > Cadastro Único > Aderir | Termo + perfil + endereço da família + questionário socioeconômico + grupo familiar e documentos | escrita | ✅ `formulario_cadastro_unico` / ✍️ `aderir_cadastro_unico` | 3 | `/sigaa/sae/cadastro_unico/adesao/aprensentacao_programa.jsf` → ... → `grupo_familiar.jsf` ("Confirmar Inscrição"); o perfil é gravado já na 2ª etapa; ver `features/bolsas_escrita.md` |
| Declaração de Bolsista: Assinar Declaração | Bolsas > Declaração de Bolsista > Assinar Declaração | Termo (UNIR: "TERMO DE COMPROMISSO") + Confirme Seus Dados | escrita | ✍️ `assinar_declaracao_bolsista` | 4 | `/sigaa/sae/DeclaracaoNaoAcumuloBolsas/declaracao.jsf`; prévia com o texto (nome/matrícula/CPF omitidos) |
| Solicitação de Bolsa Auxílio | Bolsas > Solicitação de Bolsas > Solicitação de Bolsa Auxílio | Períodos de inscrição, tipo, termo → formulário do auxílio + documentos | escrita | ✅ `formulario_bolsa_auxilio` / ✍️ `solicitar_bolsa_auxilio` | 3 | `/sigaa/sae/BolsaAuxilio/solicitacao.jsf` → `form.jsf` ("Cadastrar" → comprovante) |
| Renovar Bolsa Auxílio | Bolsas > Solicitação de Bolsas > Renovar Bolsa Auxílio | Bolsas passíveis de renovação → formulário do auxílio | escrita | ✍️ `renovar_bolsa_auxilio` | 3 | `/sigaa/sae/BolsaAuxilio/renovar_bolsa.jsf`; **"Não Solicitar Renovação" (encerra a bolsa) nunca é clicado** |
| Solicitar Desbloqueio de Acesso ao RU | Bolsas > Solicitação de Bolsas > Solicitar Desbloqueio... | Período, datas, justificativa, anexos | escrita | ✍️ `solicitar_desbloqueio_ru` | 4 | `/sigaa/sae/desbloqueioAcessoRU/form.jsf` (multipart); fora do período volta ao portal com "Ops!" |
| Oportunidades de Bolsa: registrar interesse | Bolsas > Oportunidades de Bolsa > ícone "Cadastrar Interesse"/"Participar da Seleção" | Descrição pessoal, áreas, Lattes, qualificações | escrita | ✍️ `registrar_interesse_bolsa` | 4 | `/sigaa/graduacao/agregador_bolsa/inscricao_oportunidade.jsf` ("Inscrever-se") |

## Estágio

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Mural de Vagas (+ atalho) | Estágio > Mural de Vagas | Ofertas abertas + Visualizar Oferta | consulta | ✅ `vagas_estagio` | 3 | `/sigaa/estagio/oferta_estagio/lista.jsf`; vazio = só o `tfoot` (sem mensagem); "Inscrever-se em Processo Seletivo" ⛔ |
| Gerenciar Estágios | Estágio > Gerenciar Estágios | Estágios cadastrados | consulta | ✅ `meus_estagios` | 4 | Sem dados: "Ops! Você não possui Estágios Cadastrados." |
| Pré-cadastro de Estágio | Estágio > Pré-cadastro | Seletor de convênios ativos > formulário "Cadastro de Estágio" > Continuar > Confirmar | consulta + escrita | ✅ `formulario_pre_cadastro_estagio` / ✍️ `pre_cadastrar_estagio` | 3 | `/sigaa/estagio/convenio_estagio/lista.jsf` > `estagio/estagio/form.jsf` > `view.jsf`; nenhum convênio ativo na UNIR em 16/12/2026. [pre_cadastro_estagio.md](features/pre_cadastro_estagio.md) |

## Relações Internacionais

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Visualizar Inscrição/Processo de Mobilidade | Relações Internacionais > Mobilidade > Visualizar... | Busca → inscrições | consulta | ✅ `minha_mobilidade` | 4 | `/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf` |
| Editais de Mobilidade (lista) | ... > Editais de Mobilidade > Realizar Inscrição | Lista de editais | consulta | ✅ `editais_mobilidade` | 4 | `/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf`; o item de menu só abre a lista |
| Editais de Mobilidade: Realizar Inscrição | ícone "Realizar Inscrição" do edital | Formulário do edital (questionário e documentos) > Realizar Inscrição | consulta + escrita | ✅ `editais_mobilidade_abertos` / ✍️ `inscrever_edital_mobilidade` | 4 | `inscricao_mobilidade/form.jsf` (multipart); sem editais na UNIR em 16/12/2026. [inscricao_mobilidade.md](features/inscricao_mobilidade.md) |

## Outros / Comunicação

| Funcionalidade | Caminho no menu | O que mostra/faz (estrutura) | Tipo | Status MCP | Prioridade | Notas técnicas |
|---|---|---|---|:---:|:---:|---|
| Caixa Postal (ler) | Ícone de envelope no cabeçalho / "Caixa Postal" na turma virtual | Entrada/Saída: Assunto, Remetente, Anexo, Data; 20 por página | consulta | ✅ `listar_mensagens`, `ler_mensagem` | 2 | GET `/sigaa/abrirCaixaPostal.jsf` → `/cxpostal/caixa_postal.jsf` (`table.rich-table`); `/cxpostal/ver_mensagem.jsf`; **abrir uma mensagem a marca como lida**; o remetente da lista é um login de 11 dígitos (não devolvido) |
| Caixa Postal (enviar) | idem > Enviar Mensagem | Destinatários (autocomplete A4J), assunto, texto, cópia por e-mail | escrita | ✍️ `enviar_mensagem` (+ `buscar_destinatarios`, `perfil_usuario`) | 3 | `/cxpostal/envia_mensagem.jsf`; **envio real validado** (autorizado, 15/12/2026) |
| Fórum do curso (ler) | Portal > Fórum do curso / Outros > Coordenação de Curso > Fórum de Cursos | Tópicos ativos e mensagens | consulta | ✅ `forum_curso`, `ler_topico_curso` | 2 | `/sigaa/graduacao/ForumCurso/listar.jsf` → `mostrar.jsf`; o portal mostra os 6 últimos tópicos |
| Fórum do curso (postar/responder) | idem > Cadastrar novo tópico | Postar | escrita | ✍️ `postar_topico_curso`, `responder_topico_curso` | 3 | `/sigaa/graduacao/ForumCurso/novo.jsf` |
| Atendimento ao Aluno (perguntas à coordenação) | Outros > Coordenação de Curso > Atendimento ao Aluno | Perguntas anteriores e respostas + nova pergunta | consulta / escrita | ✅ `perguntas_coordenacao`, `ler_pergunta_coordenacao` (muda estado, idempotente) / ✍️ `enviar_pergunta_coordenacao`, `responder_esclarecimento_coordenacao` | 3 | `/sigaa/geral/atendimento_aluno/form.jsf`; resposta por GET AJAX `tela_aluno.jsf?id=N` (com vínculo de servidor, abrir grava "lida pelo atendente": por isso `ler_pergunta_coordenacao` não é consulta pura); `form#novaPergunta` (título < 110 caracteres); "Enviar" nunca clicado no real; o SIGAA padrão não tem pedido de esclarecimento aqui |
| Saldo do Cartão do Restaurante | Outros > Saldo do Cartão do Restaurante | Saldo e extrato do cartão do RU | consulta | ✅ `saldo_restaurante` | 3 | GET `/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf?voltar=/sigaa/verPortalDiscente` → SIPAC v5.22.7; sem cartão: "Você não possui um cartão do restaurante." |
| Dossiê Eletrônico do Aluno | Outros > Dossiê Eletrônico do Aluno | "Documentos Digitalizados do Discente" + Visualizar Arquivo | consulta + download | ✅ `documentos_dossie`, `baixar_documento_dossie` | 3 | `/sigaa/ensino/discente/lista_documentos.jsf` (form multipart nunca enviado); arquivo em `/sigaa/verArquivo?idArquivo=N&key=...` |
| Minhas Comunidades / Buscar Comunidades Virtuais | Outros > Ambientes Virtuais | Comunidades associadas / busca (Nome, Tipo) | consulta | ✅ `minhas_comunidades`, `buscar_comunidades` | 4 | `/sigaa/cv/visualizar_comunidades.jsf`, `/sigaa/cv/buscar_comunidade.jsf`; botões "Participar"/"Solicitar participação"/"Inativar" ⛔ |
| Acompanhar Manifestações (Ouvidoria) | Outros > Ouvidoria > Acompanhar Manifestações | Manifestações + detalhes/resposta + responder esclarecimento | consulta / escrita | ✅ `manifestacoes_ouvidoria`, `ler_manifestacao` / ✍️ `responder_esclarecimento_ouvidoria` | 4 | `/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf` (com dados: `table.listagem` aninhada por grupo, linhas de `th`); ícone `email_go.png` → `responder_esclarecimento.jsp` (modelado pelo JSP; conta sem manifestações) |
| Consultar Processos do Aluno | Outros > Consultar Processos do Aluno | Processos protocolados | consulta | ✅ `processos_aluno` | 4 | Sem dados: "Ops! Não existe nenhum processo..." |
| Consultar Defesas de Pós-graduação | Outros > Produções Intelectuais > Consultar Defesas | Busca de bancas | consulta | ✅ `defesas_pos_graduacao` | 4 | `/sigaa/stricto/banca_pos/consulta_defesas.jsf` (checkbox por filtro) |
| Acervo dos Docentes | Outros > Produções Intelectuais > Acervo dos Docentes | — | consulta | ✅ `acervo_docentes` | 4 | Hoje responde "Comportamento Inesperado!" (erro do próprio SIGAA); a ferramenta explica isso |
| Relatório de Carga Horária Docente | Outros > Relatório de Carga Horária Docente | Docente (autocomplete) + período → relatório por grupos | consulta | ✅ `carga_horaria_docente` | 4 | `/sigaa/extrator/lista_publica.jsf`; Orientações trazem matrícula + nome de estudantes: só o grupo de Aulas é detalhado |
| Avisar Ausência do Professor | Outros > Avisar Ausência do Professor | Disciplina, docente, data da aula, observação → "Notificar" (anônimo) | escrita | ✅ `turmas_ausencia` / ✍️ `avisar_ausencia_professor` | 4 | `/sigaa/ensino/aviso_falta/discente/form.jsf`; a página recarrega ao escolher a disciplina |
| Alterar foto do perfil | Cabeçalho > foto > Editar Perfil | Upload JPG/PNG + "Confirme Seus Dados" (senha, data de nascimento ou CPF) | escrita | ✅ `foto_perfil` / ✍️ `alterar_foto` | 4 | `/sigaa/portais/discente/perfil.jsf`; a variante pedida muda a cada carga |
| Links úteis (Abrir Chamado, Ouvidoria Fala.BR) | Ícones/atalhos do portal | Links externos | link externo | ✅ `links_uteis` | 4 | `sistemas.unir.br/sos`; `sistema.ouvidorias.gov.br` |
| Dados pessoais | Cabeçalho > Dados pessoais | "Atualizar dados pessoais de discente" | consulta / escrita | ⛔ | — | Dados sensíveis; GET `/sigaa/portal/discente/dados_pessoais` → `/sigaa/graduacao/discente/dados_discente.jsf` |
| Alterar senha, Criar senha de acesso por Celular | Cabeçalho / Outros | Conta | escrita | ⛔ | — | |
| Ouvidoria > Entrar em Contato (nova manifestação) | Outros > Ouvidoria > Entrar em Contato | Na UNIR: `redirectManual()` → `window.open` do Fala.BR; formulário interno (`form#formManifestacao`) em outras instalações | escrita | ✅ `formulario_manifestacao_ouvidoria` / ✍️ `abrir_manifestacao_ouvidoria` | 4 | Externo: devolve o link oficial, nada é enviado; formulário interno modelado pelo JSP (não visto) |
| CAENE (Solicitar Apoio/Contato), Psicologia (Inscrições/Confirmar Presença), Mesário Voluntário, Comprovar Vacinação, Compra de Créditos (RU), Auxílio Financeiro/Assinatura no SIPAC | Outros > ... | Formulários de envio/inscrição ou sistemas externos | escrita | ⛔ | — | Psicologia hoje: "No momento não possui Processo de Inscrição..." |

## Resumo

Contagem das 167 linhas das tabelas acima pela coluna "Status MCP" (cada linha = uma
funcionalidade ou grupo; linhas mistas, como "✅ consulta / ✍️ escrita", contam nos dois
status; a tabela Documentos repete alguns itens de outras áreas). Ações ⛔ citadas só nas
notas técnicas de uma linha (ex.: dados bancários da monitoria) não entram na contagem.

| Status | Linhas |
|---|---:|
| ✅ existe (consulta/download) | 143 |
| ✍️ escrita existente | 48 |
| ⬜ não implementado | 0 |
| ⛔ fora do escopo | 5 |
| — não se aplica | 1 |

No código: **209 ferramentas** (137 de consulta, 18 de download local ou leitura que muda
estado de forma idempotente e 54 de escrita), listadas por área no
[README](../README.md#ferramentas).

## Módulos

Todos os itens do inventário estão implementados em `src/sigaa_mcp/features/<nome>.py`, com o
mapeamento em `docs/features/<nome>.md` (índice em
[mapeamento-sigaa.md](mapeamento-sigaa.md#índice-das-demais-páginas)):

- **Consulta (por prioridade)**: 1 — `tarefas`, `noticias`, `materiais`, `documentos`,
  `calendario`, `turmas_anteriores`, `aacc`, `plano_curso`, `integralizacao`; 2 —
  `caixa_postal`, `foruns`, `questionarios`, `notas_turma`, `matricula`, `consultas_gerais`,
  `biblioteca`; 3 — `materiais_extras`, `participantes`, `grupo_perfil_turma`,
  `biblioteca_conta`, `biblioteca_solicitacoes`, `biblioteca_artigos`,
  `solicitacoes_academicas`, `bolsas`, `pesquisa_ic`, `extensao`, `monitoria`, `estagio`,
  `atendimento_coordenacao`, `restaurante`, `dossie`; 4 — `estatisticas_turma`,
  `avaliacao_institucional`, `atividades_campo`, `ausencia_professor`, `foto_perfil`,
  `diploma`, `acoes_associadas`, `mobilidade`, `comunidades`, `ouvidoria`,
  `buscas_institucionais`, `links_externos`, `comprovantes_solicitacoes`.
- **Escrita (decisão de 15/12/2026)**, dentro dos próprios módulos: `tarefas`, `aacc`,
  `caixa_postal`, `foruns`, `questionarios`, `grupo_perfil_turma`, `avaliacao_institucional`,
  `atividades_campo`, `ausencia_professor`, `foto_perfil`, `biblioteca`, `biblioteca_conta`,
  `biblioteca_solicitacoes`.
- **Escrita (decisões de 16/12/2026)**, em módulos próprios: `matricula_online`,
  `plano_matriculas_escrita`, `solicitar_turmas`, `trancamento`, `reposicao_avaliacao`,
  `validacao_diploma`, `termo_autorizacao`, `inscricao_extensao`, `inscricao_monitoria`,
  `inscricao_mobilidade`, `pre_cadastro_estagio`, `bolsas_escrita`, `pesquisa_ic_escrita`,
  `comunicacao_escrita`.

Pendências (validação real das telas vistas só vazias ou modeladas e das escritas nunca
executadas): [roadmap.md](roadmap.md#pendente).
