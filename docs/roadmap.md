# Roadmap

Estado em 16/12/2026: **192 ferramentas** (132 de consulta, 17 de download local e 43 de
escrita). A lista por área está no [README](../README.md#ferramentas) e o status de cada
funcionalidade do portal, no [inventário](inventario-sigaa.md).

## Concluído

### Núcleo

- [x] Mapeamento do portal do discente e da turma virtual; inventário de todos os menus
- [x] Login, sessão, re-login automático, limite de taxa, navegação sequencial (lock)
- [x] Navegação JSF genérica (`jsfcljs` + ViewState) e `Navegador` (turmas de outros
      semestres via `periodo`, timeout por requisição)
- [x] `@ferramenta` em todas as ferramentas (erros centralizados, sem stack trace para o
      cliente; teste que percorre todas com o SIGAA lento/fora do ar)
- [x] Mensagens do SIGAA no núcleo (`extract_messages`: "Ops!" real do portal beta,
      `p.vazio`, linha vermelha, "Acesso Negado", "Comportamento Inesperado!", avisos
      globais ignorados) e helpers de datas/períodos/links-ícone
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
      categoria) e e2e (SIGAA real, só formato); pre-commit e CI no GitHub Actions
- [x] Transporte HTTP (Streamable HTTP, só localhost sem `--permitir-rede`); guia para
      qualquer cliente MCP ([clientes.md](clientes.md))

### Funcionalidades (consulta)

- [x] Turma virtual: página principal, frequência, notas da turma, tarefas, materiais
      (arquivos, conteúdo, referências, vídeos), notícias, plano de curso, programa,
      avaliações, fóruns, questionários, enquetes, participantes, grupo, perfil, situação
      dos discentes, linha do tempo; turmas anteriores
- [x] Ensino: notas, índices, histórico, atestado, declaração de vínculo, calendário,
      integralização e componentes pendentes, matrícula (comprovantes, orientações,
      processamento, plano, próximo semestre), andamento e comprovantes de
      solicitações (turma específica/férias, turma de pós-graduação), avaliação
      institucional, atividades de campo, consultas gerais (componente, estrutura, optativas,
      turmas, cursos, unidades), diploma, aptos a colar grau, pós-TCC, produções acadêmicas
- [x] AACC: listar, detalhar, comprovante, tipos
- [x] Biblioteca: empréstimos, histórico, acervo (materiais e artigos), situação,
      reservas, agendamentos,
      políticas, vínculos, DSI, fichas catalográficas, empréstimo entre bibliotecas, compras
- [x] Caixa postal (listar, ler, destinatários, perfil), fórum do curso
- [x] Pesquisa (IC, CIC, projetos, relatórios, certificados), extensão, monitoria, ações
      associadas (com download de certificados)
- [x] Bolsas, RU (saldo via SIPAC), estágio, mobilidade
- [x] Atendimento à coordenação, ouvidoria, processos, dossiê, comunidades, defesas de
      pós-graduação, acervo dos docentes, CH docente, links úteis

### Ações de escrita (decididas em 15/12/2026)

Todas com prévia + `token_confirmacao` + `confirmar=true` e testes de integração cobrindo a
prévia, a recusa sem token, os problemas, o envio confirmado e o timeout.

- [x] Tarefas: `enviar_tarefa` (**validado no SIGAA real** com autorização do usuário)
- [x] AACC: `registrar_aacc`
- [x] Fóruns: postar tópico e responder (turma e curso)
- [x] Caixa postal: `enviar_mensagem`
- [x] Questionários: `responder_questionario`; enquetes: `votar_enquete`
- [x] Turma: `alterar_nome_grupo`, `atualizar_perfil_turma`
- [x] Avaliação Institucional: `preencher_avaliacao_institucional`
- [x] Atividades de Campo: `inscrever_atividade_campo`
- [x] Biblioteca: renovação, cadastro, reservas (solicitar/cancelar), agendamento, DSI,
      ficha catalográfica, empréstimo entre bibliotecas, compra de livros, documento de
      quitação (com confirmação extra de encerramento do vínculo)
- [x] `alterar_foto`, `avisar_ausencia_professor`
- [x] Plano de matrículas (decidido em 16/12/2026): `adicionar_ao_plano`, `remover_do_plano`
      (pela matrícula on-line; o SIGAA de graduação não tem prioridade entre os itens)

### Ações de escrita: solicitações de Ensino (decididas em 16/12/2026)

- [x] Reposição de avaliação: `avaliacoes_para_reposicao` (consulta) e
      `solicitar_reposicao_avaliacao` (justificativa + comprovante opcional)
- [x] Validação de documentos para registro de diploma: `documentos_validacao_diploma`
      (consulta) e `solicitar_validacao_documentos` (um PDF por documento exigido)
- [x] Termo de autorização de produção acadêmica: `termo_autorizacao_producao` (texto e
      opções) e `assinar_termo_autorizacao` (Pública/Embargada; senha do login vem do servidor)
- [x] Comunicação (decidida em 16/12/2026): `enviar_pergunta_coordenacao`,
      `responder_esclarecimento_coordenacao`, `abrir_manifestacao_ouvidoria` (na UNIR devolve
      o link do Fala.BR sem enviar), `responder_esclarecimento_ouvidoria`
- [x] Matrícula on-line (decidida em 16/12/2026): `turmas_para_matricula` e
      `realizar_matricula` (regular, suplementar e extraordinárias; férias e flexibilização só
      consulta)
- [x] Pesquisa/IC (decidido em 16/12/2026): `enviar_relatorio_ic` (rascunho ou envio ao
      orientador), `submeter_trabalho_cic`, `justificar_ausencia_cic`
- [x] Ensino (decidido em 16/12/2026): `solicitar_turma` (turma específica, de férias e de
      pós-graduação), `cancelar_solicitacao_turma`, `trancar_turmas` (parcial/suplementar),
      `trancamento_geral` (com `confirmar_trancamento_geral`) e `cancelar_trancamento`, com as
      consultas `formulario_solicitacao_turma` e `turmas_trancaveis`

### Ações de escrita (decididas em 16/12/2026)

- [x] Extensão: `acoes_com_inscricao_aberta` + `inscrever_acao_extensao` (na UNIR a inscrição
      exige login gov.br: prévia sem token)
- [x] Monitoria: `selecoes_monitoria_abertas` + `inscrever_selecao_monitoria`,
      `responder_convocacao_monitoria` (aceitar/recusar; dados bancários fora do escopo)
- [x] Mobilidade: `editais_mobilidade_abertos` + `inscrever_edital_mobilidade` (questionário
      e documentos)
- [x] Estágio: `formulario_pre_cadastro_estagio` + `pre_cadastrar_estagio` (autocompletar de
      orientador/setor, supervisor, conferência)

### Ações de escrita da assistência estudantil (decididas em 16/12/2026)

- [x] `aderir_cadastro_unico` (com `formulario_cadastro_unico`), `solicitar_bolsa_auxilio`
      (com `formulario_bolsa_auxilio`), `renovar_bolsa_auxilio`, `solicitar_desbloqueio_ru`,
      `assinar_declaracao_bolsista` e `registrar_interesse_bolsa`; compra de créditos do RU
      continua fora do escopo

## Pendente

### (a) Validação real das escritas

Só `enviar_tarefa` (reenvio de tarefa, 15/12/2026) e `enviar_mensagem` (mensagem real com busca de destinatário, 15/12/2026) foram executadas no SIGAA real. As demais foram validadas no real **só na
prévia**; a execução (`confirmar=true`) foi testada contra o `FakeSigaa`, com páginas
modeladas pelos JSPs públicos do SIGAA. Cada validação depende de **autorização explícita do
usuário para aquela ação** e, em vários casos, de haver dados na conta ou período aberto:

- [ ] `registrar_aacc`: tela da etapa 2 ("Próximo Passo >>"), botão final, mensagem de
      sucesso, limites do arquivo, registro aparecendo como "SUBMETIDO PARA ANÁLISE"
- [ ] `votar_enquete` e `responder_questionario`: nenhuma turma da conta tinha enquete ou
      questionário (listagens com itens, formulário, "uma questão por vez", resposta do envio)
- [ ] Fóruns (`postar_topico_*`, `responder_topico_*`): mensagem de sucesso e página de
      retorno; fóruns da turma nunca vistos com dados (nenhuma turma da conta tem fórum)
- [ ] `renovar_emprestimos`: tabela, checkboxes e confirmação (conta sem empréstimos)
- [ ] `alterar_foto`: resposta do "Gravar perfil", erros de "Confirme Seus Dados", limites do
      servidor
- [ ] `avisar_ausencia_professor`: resposta do "Notificar", caso sem turmas, opção "Outro
      professor"
- [ ] Comunicação (`comunicacao_escrita`): resposta do "Enviar" da pergunta à coordenação e
      conferência na lista; formulário interno da Ouvidoria (na UNIR é o Fala.BR);
      "Responder Pedido de Esclarecimento" da Ouvidoria (conta sem manifestações)
- [ ] `alterar_nome_grupo` (o docente não permitia na conta) e `atualizar_perfil_turma`
      (resposta AJAX/página após "Cadastrar"; perfil existente)
- [ ] `preencher_avaliacao_institucional`: lista com avaliação disponível, tela
      intermediária, tipo dos campos de múltipla escolha, Salvar/Finalizar (só no período)
- [ ] `inscrever_atividade_campo`: lista com atividades, tela "Visualizar" e inscrição (a UNIR
      não tinha atividades cadastradas)
- [ ] `adicionar_ao_plano`/`remover_do_plano`: instruções da matrícula on-line, "Turmas
      selecionadas", lista do currículo/equivalentes, "Confirme Seus Dados" e sucesso (só
      no período de matrícula; fora dele só a mensagem foi vista)
- [ ] Biblioteca (`biblioteca_conta`): termo/formulário de cadastro, confirmação da reserva
      (e tela de volumes), cancelamento, formulário de agendamento (AJAX), documento de
      quitação
- [ ] `realizar_matricula` / `turmas_para_matricula`: tudo modelado pelos JSPs públicos (em
      16/12/2026 todos os tipos estavam fora do período). No próximo período: HTML real das
      instruções, turmas do currículo (motivos de impedimento, reservas), turmas
      selecionadas (quadro de horários), resumo/"Confirme Seus Dados" (alterna CPF/data?),
      mensagens de sucesso/erro, busca e confirmação da extraordinária; depois, escrita de
      férias (termo) e flexibilização, e turmas fora do currículo ("Buscar turmas abertas")
- [ ] Inscrições de 16/12/2026 (todas validadas no real só até a prévia/estado vazio):
      `inscrever_acao_extensao` (lista interna, formulário, questionário e resposta: a UNIR
      exige gov.br), `inscrever_selecao_monitoria`/`responder_convocacao_monitoria` (sem
      seleções nem convocação na conta), `inscrever_edital_mobilidade` (sem editais),
      `pre_cadastrar_estagio` (sem convênios ativos; formulário, autocompletar, supervisor e
      conferência só modelados pelos JSPs)
- [ ] Biblioteca (`biblioteca_solicitacoes`): inclusão no perfil DSI, envio multipart da
      ficha, tela após "Selecionar" do empréstimo entre bibliotecas, passos 2+ do assistente
      do SIPAC
- [ ] `solicitar_reposicao_avaliacao`: resposta do "Confirmar" (redirecionamento para
      "Exibir Solicitações" com a mensagem de sucesso, modelado pelo JSP), lista com a
      solicitação nova, recusas (solicitação ativa, férias, arquivo grande)
- [ ] `solicitar_validacao_documentos`: resposta de cada upload (`onchange="submit()"`), do
      "Submeter" e a lista "Solicitações Encontradas" com dados (conta sem solicitações)
- [ ] `assinar_termo_autorizacao` e `termo_autorizacao_producao`: lista com produções,
      formulário real (texto do termo, select de fomento, radio Pública/Embargada,
      "Confirme Sua Senha"), recarga ao escolher "Embargada", mensagens de sucesso/embargo
      (conta sem produções acadêmicas: tudo modelado pelos JSPs)
- [ ] Pesquisa/IC (`pesquisa_ic_escrita`): formulários de relatório parcial/final (conta
      sem plano em andamento), formulário do CIC e as etapas vídeo → "Avançar" → termo →
      "Submeter Resumo" (não aberto no real: o botão-seta chama-se "Enviar Trabalho
      Completo"), justificativa (fora do período); mensagens de sucesso
- [ ] Trancamento (`trancamento`): tela "Trancar" dentro do prazo (checkbox `matriculas`),
      resumo com co-requisitos, "Confirme Seus Dados", mensagens de sucesso/recusa; período
      suplementar; instruções e confirmação do trancamento geral na UNIR (motivo?); listas de
      andamento com dados e cancelamentos (conta fora do prazo e sem solicitações)
- [ ] Solicitações de turma (`solicitar_turmas`): busca/seleção/confirmação de turma
      específica e de férias dentro do período (campo de justificativa?), conclusão e
      cancelamento; pós-graduação: "Adicionar Turmas", "Confirmar seleção", resumo com senha
- [ ] Bolsas (`bolsas_escrita`): etapas 2+ da adesão ao Cadastro Único (perfil, endereço,
      questionário real da PRAE, grupo familiar e documentos), 2ª etapa da bolsa auxílio
      ("Continuar", anexos, comprovante), renovação (conta sem bolsa renovável), formulário
      do desbloqueio do RU (período não definido), resposta do "Confirmar" do termo de
      bolsista e formulário de registro de interesse; só as telas iniciais foram vistas

### (b) Autenticação no modo HTTP

- [ ] OAuth no transporte HTTP, para uso remoto seguro (ChatGPT e clientes web); hoje o
      modo HTTP só escuta em localhost

### (c) Distribuição

- [ ] Publicação no PyPI (`uvx sigaa-mcp`)

### (d) Consolidar helpers duplicados no núcleo

Concluído (12/2026): os helpers das ondas paralelas foram para `jsf.py`/`parsers.py`/
`downloads.py`, com testes, e os usos foram trocados (nomes locais mantidos como aliases).
Lista para features novas no CLAUDE.md; o que ficou local, e por quê, em
`docs/arquitetura.md` ("Helpers do núcleo x cópias locais").

- [x] link de menu dentro da seção: `jsf.link_na_secao` (seção ou caminho de seções,
      `exact=False`, links GET) no lugar de `_consultas_portal`/`solicitacoes_academicas`
      `.link_na_secao`, `pesquisa_ic.link_menu`, `monitoria.link_no_menu` e
      `extensao.link_menu_extensao`
- [x] leitura de tabelas: `parsers.ler_tabela`/`cabecalho_tabela`/`linhas_proprias`/
      `indice_coluna`, `COLUNAS_PESSOAIS`, `anonimizar` e `valor_ou_none` em `_outros`,
      `_consultas_portal`, `bolsas`, `monitoria`, `extensao`, `solicitacoes_academicas`,
      `matricula` e `foruns` (`_coluna`); os leitores com formato próprio continuam locais
- [x] A4J (RichFaces): `jsf.a4j_submission`/`a4j_parametros`/`a4j_form`/`viewstate`,
      `parsers.soup_ajax` e `parsers.linhas_sugestao` (sugestões de `caixa_postal`,
      `biblioteca_solicitacoes` e `buscas_institucionais`)
- [x] "voltou ao portal": `parsers.eh_portal(html, marcas)`/`breadcrumb`; ações proibidas:
      `jsf.ACOES_PROIBIDAS`/`acoes_proibidas(*extras)`/`eh_acao_proibida`
- [x] texto (`parsers.normalizar`/`sem_acento`), formulários (`jsf.form_fields` como o
      navegador, `botao_por_valor`, `opcoes_select`, `opcao_por_texto`), downloads
      (`downloads.html_autonomo`, `downloads.texto_pdf`) e `tests/escrita.sem_token`
- [ ] opcional: migrar para `parsers.ler_tabela` os leitores de tabela que ainda têm
      cabeçalho próprio (`consultas_gerais`, `questionarios`, `plano_curso`, `restaurante`,
      `tarefas`, `biblioteca*`...) quando houver HTML real com dados para revalidar

### (e) Consultas vistas só no estado vazio ou modeladas

Formato com dados inferido do cabeçalho real, dos JSPs públicos ou de manuais de outras
instituições; conferir quando houver dados (salvar com `sigaa-debug` e ajustar as fixtures):

- [ ] Turma virtual: Conteúdo/Página web e Vídeos com itens; fóruns da turma; questionários e
      enquetes com itens; tipos de evento da linha do tempo além de tópicos/arquivos/tarefas
- [ ] Biblioteca: empréstimos ativos, reservas e agendamentos com itens; situação com
      pendências; listas de DSI, fichas, empréstimo entre bibliotecas e compras com dados
- [ ] Matrícula: comprovantes de férias/suplementar, turmas do próximo semestre, orientação
      negativa, telas durante o período de matrícula
- [ ] Solicitações acadêmicas (trancamentos, reposição, turma específica/férias) com dados;
      comprovantes de solicitações (turma específica/férias, pós-graduação) com dados
      (layout modelado pelo comprovante de matrícula)
- [ ] Avaliação institucional: resultado liberado
- [ ] Pesquisa: "Projetos que Participo" e relatórios parciais com dados; "Emitir
      Declaração" de IC
- [ ] Extensão: planos, relatórios, resultados de inscrições e certificado de discente de
      extensão
- [ ] Monitoria e ações associadas: tudo com dados (a conta não participa; a UNIR não tinha
      projetos de monitoria cadastrados)
- [ ] Bolsas: minhas bolsas, declaração de bolsista, bolsa auxílio e desbloqueio do RU com
      dados; Cadastro Único sem adesão
- [ ] RU: página com cartão (saldo e extrato)
- [ ] Estágio: mural com ofertas e estágios do estudante
- [ ] Diploma digital, lista de aptos divulgada, fluxo pós-TCC em período, produções
      acadêmicas com itens; mobilidade com editais/inscrições
- [ ] Atendimento à coordenação, ouvidoria e processos com dados; comunidades do usuário;
      dossiê vazio; acervo dos docentes quando o SIGAA corrigir o erro
- [ ] Consultas gerais: componente com co-requisito, sem programa ou com programa em arquivo;
      filtro "Ofertadas ao curso" com resultados
- [ ] Repositório Institucional: o destino (`http://www.ri.unir.br`, via 302) é fixo no
      código; atualizar se a UNIR mudar

## Ideias (sem compromisso)

- Datas ISO 8601 em todas as ferramentas e prazos calculados ("vence em 2 dias")
- Senha no keyring do sistema operacional
- Recursos MCP (`resources`) para materiais e histórico; prompts MCP prontos ("resumo da
  semana", "risco de reprovação por falta")
- Avaliar com estudantes a utilidade das ferramentas; comparar scraping vs. eventual API
  oficial da DTI; documentar como adaptar para outras instituições que usam o SIGAA
