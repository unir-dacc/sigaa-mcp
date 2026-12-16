# Roadmap

Estado em 16/12/2026: **209 ferramentas** (137 de consulta, 18 de download local ou leitura
que muda estado de forma idempotente e 54 de escrita). A lista por área está no
[README](../README.md#ferramentas); o status de cada funcionalidade do portal e as decisões de
escopo, no [inventário](inventario-sigaa.md#decisões-de-escopo).

## Concluído

### Núcleo

- [x] Mapeamento do portal do discente e da turma virtual; inventário de todos os menus
- [x] Login, sessão, re-login automático, limite de taxa, navegação sequencial (lock)
- [x] Navegação JSF genérica (`jsfcljs` + ViewState) e `Navegador` (turmas de outros
      semestres via `periodo`, timeout por requisição)
- [x] `@ferramenta` em todas as ferramentas (erros centralizados, sem stack trace para o
      cliente; teste que percorre todas com o SIGAA lento/fora do ar)
- [x] Mensagens do SIGAA no núcleo (`extract_messages`: "Ops!" do portal beta, `p.vazio`,
      linha vermelha, "Acesso Negado", "Comportamento Inesperado!", avisos globais ignorados)
      e helpers de datas, períodos, tabelas (`ler_tabela`), menus (`link_na_secao`),
      formulários, A4J/RichFaces e privacidade (`COLUNAS_PESSOAIS`, `anonimizar`); o que ficou
      local, e por quê, está em `docs/arquitetura.md`
- [x] `downloads.py` (nomes seguros, nunca sobrescreve) e código de verificação dos PDFs
      (histórico, declaração de vínculo) via `pypdf`
- [x] Segurança das escritas (`app.acao_escrita`): prévia, `token_confirmacao` de uso único
      amarrado à ferramenta e aos parâmetros, `resultado_incerto` em timeout durante o envio,
      timeouts maiores para escrita/upload
- [x] Uploads restritos (`uploads.py`, `SIGAA_UPLOAD_DIRS`, `SIGAA_UPLOAD_MAX`; token amarrado
      ao SHA-256 do arquivo)
- [x] Privacidade: retornos sem matrícula/CPF/e-mail/login; logs do httpx em WARNING (URLs do
      SIPAC levam o login)
- [x] Charset ISO-8859-1 nos formulários (`SIGAA_CHARSET`)
- [x] Testes: unitários, integração (`FakeSigaa`), protocolo MCP (stdio e HTTP, anotações por
      categoria) e e2e (SIGAA real, só formato, escritas só até a prévia); pre-commit e CI
- [x] Transporte HTTP (Streamable HTTP, só localhost sem `--permitir-rede`); guia para
      qualquer cliente MCP ([clientes.md](clientes.md))

### Consultas e downloads

- [x] Turma virtual: página principal, frequência, notas, tarefas, materiais (arquivos,
      conteúdo, referências, vídeos), notícias, plano de curso, programa, avaliações, fóruns,
      questionários, enquetes, participantes, grupo, perfil, situação dos discentes, linha do
      tempo; turmas anteriores
- [x] Ensino: notas, índices, histórico, atestado, declaração de vínculo, calendário,
      integralização e componentes pendentes, matrícula (comprovantes, orientações,
      processamento, plano, próximo semestre, turmas para matrícula), andamento e comprovantes
      de solicitações, turmas trancáveis, avaliações para reposição, avaliação institucional,
      atividades de campo, consultas gerais, diploma, aptos a colar grau, pós-TCC, produções
      acadêmicas, documentos para validação do diploma
- [x] AACC: listar, detalhar, comprovante, tipos
- [x] Biblioteca: empréstimos, histórico, acervo (materiais e artigos), situação, reservas,
      agendamentos, políticas, vínculos, DSI, fichas catalográficas, empréstimo entre
      bibliotecas, compras
- [x] Caixa postal (listar, ler, destinatários, perfil), fórum do curso
- [x] Pesquisa (IC, CIC, projetos, relatórios, certificados), extensão, monitoria, ações
      associadas (com download de certificados)
- [x] Bolsas, RU (saldo via SIPAC), estágio, mobilidade
- [x] Atendimento à coordenação (resposta via `tela_aluno.jsf`, anotada como leitura que muda
      estado), ouvidoria (tabela aninhada), processos, dossiê, comunidades, defesas de
      pós-graduação, acervo dos docentes, CH docente, links úteis

### Escritas (prévia + `token_confirmacao` + `confirmar=true`)

Todas com testes de integração cobrindo a prévia, a recusa sem token, os problemas, o envio
confirmado e o timeout (`resultado_incerto`).

- [x] **Turma virtual** (15/12): `enviar_tarefa`, fóruns da turma e do curso,
      `responder_questionario`, `votar_enquete`, `alterar_nome_grupo`,
      `atualizar_perfil_turma`
- [x] **Ensino** (15/12): `registrar_aacc`, `preencher_avaliacao_institucional`,
      `inscrever_atividade_campo`, `avisar_ausencia_professor`, `alterar_foto`
- [x] **Ensino** (16/12): `realizar_matricula` (regular, suplementar e extraordinárias; férias
      e flexibilização só consulta), `adicionar_ao_plano`/`remover_do_plano`,
      `solicitar_turma`/`cancelar_solicitacao_turma` (específica, férias, pós-graduação),
      `trancar_turmas`, `trancamento_geral` (com `confirmar_trancamento_geral`),
      `cancelar_trancamento`, `solicitar_reposicao_avaliacao`,
      `solicitar_validacao_documentos`, `assinar_termo_autorizacao`
- [x] **Biblioteca** (15/12): renovação, cadastro, reservas (solicitar/cancelar),
      agendamento, DSI, ficha catalográfica, empréstimo entre bibliotecas, compra de livros,
      `emitir_quitacao` (com `confirmar_encerramento_vinculo`)
- [x] **Comunicação**: `enviar_mensagem` (15/12); `enviar_pergunta_coordenacao`,
      `responder_esclarecimento_coordenacao`, `abrir_manifestacao_ouvidoria` (na UNIR devolve
      o link do Fala.BR) e `responder_esclarecimento_ouvidoria` (16/12)
- [x] **Inscrições** (16/12): `inscrever_acao_extensao` (na UNIR exige gov.br: prévia sem
      token), `inscrever_selecao_monitoria`, `responder_convocacao_monitoria`,
      `inscrever_edital_mobilidade`, `pre_cadastrar_estagio`
- [x] **Bolsas e RU** (16/12): `aderir_cadastro_unico`, `solicitar_bolsa_auxilio`,
      `renovar_bolsa_auxilio`, `solicitar_desbloqueio_ru`, `assinar_declaracao_bolsista`,
      `registrar_interesse_bolsa`
- [x] **Pesquisa** (16/12): `enviar_relatorio_ic`, `submeter_trabalho_cic`,
      `justificar_ausencia_cic`

## Pendente

### (a) Validação real das escritas

Executadas no SIGAA real (com autorização do usuário): só `enviar_tarefa` e `enviar_mensagem`
(15/12/2026). As demais foram validadas no real **só até a prévia**; a execução foi testada
contra o `FakeSigaa`, muitas vezes com páginas modeladas pelos JSPs públicos do SIGAA. O e2e
nunca confirma escritas: cada validação depende de **autorização explícita do usuário para
aquela ação** e, em vários casos, de período aberto ou de dados na conta. Detalhes na seção
"Sem validação real" de cada `docs/features/<nome>.md`.

- [ ] `aacc`: etapa 2 ("Próximo Passo >>") e mensagem de sucesso
- [ ] `questionarios` e `foruns`: turmas com questionário/enquete/fórum (nenhuma na conta) e a
      resposta de cada envio
- [ ] `grupo_perfil_turma`: nome do grupo (docente não permitia) e resposta do "Cadastrar"
- [ ] `avaliacao_institucional`, `atividades_campo`: só no período / com atividades cadastradas
- [ ] `ausencia_professor`, `foto_perfil`: resposta do "Notificar" e do "Gravar perfil"
      ("Confirme Seus Dados")
- [ ] `biblioteca`, `biblioteca_conta`, `biblioteca_solicitacoes`: renovação (conta sem
      empréstimos), cadastro, reserva/cancelamento, agendamento, quitação, DSI, envio da
      ficha, empréstimo entre bibliotecas, passos 2+ da compra no SIPAC
- [ ] `matricula_online`, `plano_matriculas_escrita`: todas as telas do período de matrícula
      (instruções, turmas, resumo, "Confirme Seus Dados", sucesso; extraordinária)
- [ ] `solicitar_turmas`, `trancamento`: telas dentro do período (seleção, resumo, senha,
      sucesso) e cancelamentos
- [ ] `reposicao_avaliacao`, `validacao_diploma`, `termo_autorizacao`: resposta do envio e
      listas com dados (conta sem avaliações perdidas, solicitações ou produções)
- [ ] `inscricao_monitoria`, `inscricao_mobilidade`, `pre_cadastro_estagio`,
      `inscricao_extensao`: formulários com seleções/editais/convênios abertos (nenhum na
      UNIR em 16/12/2026; extensão exige gov.br)
- [ ] `bolsas_escrita`: etapas 2+ do Cadastro Único e da bolsa auxílio, renovação,
      desbloqueio do RU, termo de bolsista e registro de interesse
- [ ] `pesquisa_ic_escrita`: relatórios (conta sem plano em andamento), etapas do CIC,
      justificativa (fora do período)
- [ ] `comunicacao_escrita`: resposta do "Enviar" da pergunta à coordenação; esclarecimento
      da Ouvidoria (conta sem manifestações)

### (b) Consultas vistas só no estado vazio ou modeladas

Formato com dados inferido do cabeçalho real, dos JSPs públicos ou de manuais de outras
instituições; conferir quando houver dados (salvar com `sigaa-debug` e ajustar as fixtures):

- [ ] Turma virtual: conteúdo/vídeos com itens, fóruns, questionários e enquetes; tipos de
      evento da linha do tempo além de tópicos/arquivos/tarefas
- [ ] Biblioteca: empréstimos, reservas, agendamentos, pendências, DSI, fichas, empréstimo
      entre bibliotecas e compras com dados
- [ ] Matrícula e solicitações: comprovantes de férias/suplementar, próximo semestre,
      orientação negativa, trancamentos/reposição/turmas com dados e seus comprovantes
- [ ] Avaliação institucional (resultado liberado); pesquisa ("Projetos que Participo",
      relatórios parciais, declaração de IC); extensão (planos, relatórios, resultados);
      monitoria e ações associadas com dados
- [ ] Bolsas com dados; RU com cartão; estágio com ofertas; diploma, aptos, pós-TCC,
      produções e mobilidade com dados
- [ ] Coordenação (lista de perguntas e `tela_aluno.jsf`), ouvidoria (tabela aninhada) e
      processos com dados; comunidades do usuário; acervo dos docentes quando o SIGAA corrigir
- [ ] Consultas gerais: componente com co-requisito ou programa em arquivo; "Ofertadas ao
      curso" com resultados; destino fixo do Repositório Institucional (`http://www.ri.unir.br`)

### (c) Autenticação no modo HTTP

- [ ] OAuth no transporte HTTP, para uso remoto seguro (ChatGPT e clientes web); hoje o modo
      HTTP só escuta em localhost

### (d) Distribuição

- [ ] Publicação no PyPI (`uvx sigaa-mcp`)

### (e) Consolidação opcional de helpers (sugerida pelos módulos)

- [ ] "Confirme Seus Dados" no núcleo (hoje `foto_perfil.valores_confirmacao`, reusado por
      `_formularios_ensino`, `_formulario_inscricao`, `bolsas_escrita` e
      `plano_matriculas_escrita`)
- [ ] senha do login fornecida pelo `Navegador` (hoje cada módulo lê a do cliente:
      `foto_perfil`, `matricula_online`, `termo_autorizacao`, `biblioteca_conta`,
      `plano_matriculas_escrita`, `_formulario_inscricao`)
- [ ] leitor genérico de formulários (campos visíveis/desconhecidos, submissão por botão e
      `input type=image`, `form` aninhado em `tbody`: `_formularios_ensino`,
      `_formulario_inscricao`)
- [ ] autocompletar `suggestionbox` (A4J) genérico (`caixa_postal`,
      `biblioteca_solicitacoes`, `buscas_institucionais`, `pre_cadastro_estagio`)
- [ ] `acao_escrita` invalidando vários prefixos de cache
- [ ] `FakeSigaa` decodificando POST multipart e chaves repetidas; `questionarios` usando as
      listas de valores do `FormSubmission` no lugar do `CamposRepetidos` local
- [ ] anotação `MUDA_ESTADO` (leitura que muda estado de forma idempotente) no `app.py`
      (hoje local em `atendimento_coordenacao`)
- [ ] migrar para `parsers.ler_tabela` os leitores com cabeçalho próprio (`consultas_gerais`,
      `questionarios`, `plano_curso`, `restaurante`, `tarefas`, `biblioteca*`) quando houver
      HTML real com dados

## Ideias (sem compromisso)

- Datas ISO 8601 em todas as ferramentas e prazos calculados ("vence em 2 dias")
- Senha no keyring do sistema operacional
- Recursos MCP (`resources`) para materiais e histórico; prompts MCP prontos ("resumo da
  semana", "risco de reprovação por falta")
- Avaliar com estudantes a utilidade das ferramentas; comparar scraping vs. eventual API
  oficial da DTI; documentar como adaptar para outras instituições que usam o SIGAA
