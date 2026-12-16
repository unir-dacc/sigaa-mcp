# Mapeamento do SIGAA da UNIR

Levantamento feito em **15/12/2026** no portal do discente, com uma conta de estudante de
graduação. Versão: **SIGAA v4.19.16** (rodapé: "SigBoss1 - v4.19.16"). Stack: JSF 1.2,
RichFaces/Ajax4jsf **3.3.3.Final**, jQuery UI.

> Nenhum dado pessoal foi registrado aqui. Ids `j_id_jsp_*` são apenas exemplos: eles mudam.

## Login

| Item | Valor |
|---|---|
| Tela | `GET /sigaa/verTelaLogin.do` |
| Formulário | `form[name=loginForm]`, `method=post`, `action=/sigaa/logar.do;jsessionid=…?dispatch=logOn` |
| Campos | `user.login` (text), `user.senha` (password) |
| Ocultos | `width`, `height`, `urlRedirect`, `subsistemaRedirect`, `acao`, `acessibilidade` |
| Captcha | não havia |
| Logout | `GET /sigaa/logar.do?dispatch=logOff` |

## Portal do discente (beta)

URL: `/sigaa/portais/discente/beta/discente.jsf`

- Um único formulário: `form#form` com ocultos `form`, `subsistema`, `javax.faces.ViewState`.
- Menu superior: Ensino, Pesquisa, Extensão, Monitoria, Ações Associadas, Biblioteca, Bolsas,
  Estágio, Relações Internacionais, Outros. Todos os itens são `<a href="#" onclick="jsfcljs(…)">`.
- Itens de **Ensino** relevantes: *Consultar Minhas Notas*, *Emitir Histórico*,
  *Emitir Atestado de Matrícula*, *Calendário Acadêmico*, *Consultar Turma*,
  *Observações sobre as minhas Turmas*.
- Atalhos: Histórico acadêmico, Declaração de vínculo, Atestado de matrícula, Avaliação
  institucional.
- **Minhas turmas**: tabela com uma linha de período (`2026.2`) seguida das turmas. Colunas:
  `td.small` (código), nome (link), local, `td.text-center.small` (horário + datas), eventos.
  O link da turma chama `jsfcljs` com `frontEndIdTurma` (id opaco) e é envolto em
  `prevenirDuploClique()`.
- `Ver turmas anteriores` → `/sigaa/portais/discente/turmas.jsf` (GET simples).
- Fórum do curso (tópicos com link JSF).

## Relatório de notas ("Consultar Minhas Notas")

POST JSF a partir do portal. Título: *Relatório de Notas do Aluno(a)*.

- Uma `table.tabelaRelatorio` por período, com `<caption>` = período (`2026.2`, `2026.1`, …).
- `thead th`: Código, Disciplina, Unidade. 1, Unidade. 2, Unidade. 3, Recuperação,
  Resultado, Faltas, Situação. (O parser lê o cabeçalho dinamicamente, então o número de
  unidades pode variar.)
- Linhas `tr.linha.linhaPar|linhaImpar`; notas em `td.nota`, situação em `td.situacao`.
- Valores vazios aparecem como `""` ou `"--"`.

## Turma virtual (AVA)

Após o clique na turma o POST retorna a turma virtual; navegações seguintes vão para
`/sigaa/ava/index.jsf`.

Formulários: `formMenu`, `formAcessarMenu`, `formAcoesTurma`, `formAva`, `formTurma`, …

**Menu lateral** (`div.itemMenu > a`, agrupado por cabeçalhos `itemMenuHeaderTurma`,
`…Alunos`, `…Materiais`, `…Atividades`, `…Relatorios`):

- Turma: Principal, Gerenciar Perfil, Plano de Curso, Participantes, Visualizar Programa,
  Fóruns, Notícias
- Alunos: Frequência, Ver Grupo, Ver Notas
- Materiais: Conteúdo/Página web, Referências, Vídeos, Arquivos
- Atividades: Avaliações, Enquetes, Tarefas, Questionários
- Estatística: Situação dos Discentes, Linha do Tempo

Os itens ficam ocultos (menu recolhido), mas estão no HTML e podem ser "clicados" pelo
`onclick`.

**Página principal**:

- Tópicos de aula: `.topico-aula` > `.titulo` ("Assunto (dd/mm/aaaa - dd/mm/aaaa)") e
  `.conteudotopico` (texto, arquivos, links externos, tarefas com "Inicia em … e finaliza em …").
- Blocos laterais `.blocoDireita` com `.headerBloco`: *Andamento das Aulas*, *Notícias*,
  *Enquete*, *Atividades* (itens "dd/mm Nova tarefa: …"), *Avaliações* ("dd/mm hh:mm" + nome),
  *Mensagens dos Fóruns*. Itens usam `.item`, `.data`, `.descricao`, `.descricao-item`.
- Cabeçalho com nome do aluno, unidade, semestre atual, código e nome da turma.

**Ver Notas** (por turma): quando não há notas, a página mostra a mensagem
"Ainda não foram lançadas notas."; com notas, o relatório por avaliação e pesos é lido por
`notas_da_turma` ([notas_turma.md](features/notas_turma.md)). O relatório geral de todos os
períodos é o de "Consultar Minhas Notas" (`consultar_notas`).

**Frequência** ("Mapa de Frequências"):

- `#conteudo table.listing`, colunas *Data* e *Situação* (`Presente` ou `N Falta(s)`).
- Texto após a tabela:
  - `Presenças Registradas: N`
  - `Número de Aulas com Registro de Frequência: N`
  - `Porcentagem de Frequência em relação as Aulas com Registro de Frequência: N%`
  - `Número de Aulas definidas pela CH do Componente: N`
  - `Porcentagem de Frequência em relação a CH: N%`
- Regra exibida: aprovação exige ≥ 75% de presença.

## Índice das demais páginas

Este arquivo cobre o núcleo (login, portal, notas, turma virtual, frequência). Cada
funcionalidade tem o seu mapeamento (caminho no menu, formulários, seletores, mensagens e o
que ficou sem validação real) em [`docs/features/`](features/); o status de tudo o que o
portal oferece está no [inventário](inventario-sigaa.md). URLs abaixo são as páginas de
resposta/`action` vistas em 15/12/2026 (a maioria é alcançada por POST `jsfcljs` a partir do
portal ou do menu da turma, não por GET direto; "GET" indica acesso direto).

### Turma virtual

| Área | Documento | Páginas |
|---|---|---|
| Turmas anteriores | [turmas_anteriores.md](features/turmas_anteriores.md) | GET `/sigaa/portais/discente/turmas.jsf` |
| Tarefas | [tarefas.md](features/tarefas.md) | `/sigaa/ava/TarefaTurma/listar.jsf`, `/sigaa/ava/TarefaTurma/enviarTarefa.jsf`, arquivo enviado em `/sigaa/verProducao?idArquivo=...` |
| Materiais | [materiais.md](features/materiais.md) | `/sigaa/ava/index.jsf` (tópicos), `/sigaa/ava/ArquivoTurma/listar_discente.jsf`, `/sigaa/verArquivo?idArquivo=...&key=...` |
| Conteúdo, referências, vídeos | [materiais_extras.md](features/materiais_extras.md) | `/sigaa/ava/ConteudoTurma/listar.jsf`, `/sigaa/ava/IndicacaoReferencia/listar.jsf`, `/sigaa/ava/VideoTurma/listar_discente.jsf` |
| Notícias | [noticias.md](features/noticias.md) | `/sigaa/ava/NoticiaTurma/listar.jsf`, `/sigaa/ava/NoticiaTurma/mostrar.jsf` |
| Notas da turma | [notas_turma.md](features/notas_turma.md) | menu *Alunos > Ver Notas* (`/sigaa/ava/index.jsf`) |
| Plano de curso, programa, avaliações | [plano_curso.md](features/plano_curso.md) | `/sigaa/ava/PlanoCurso/visualizar.jsf`, programa (`#relatorio-container`), `/sigaa/ava/DataAvaliacao/listar.jsf` |
| Fóruns (turma e curso) | [foruns.md](features/foruns.md) | `/sigaa/ava/ForumTurma/lista.jsf`, `/sigaa/ava/Foruns/view.jsf`, `/sigaa/ava/Foruns/Mensagem/view.jsf`, `.../Mensagem/form.jsf`; `/sigaa/graduacao/ForumCurso/listar.jsf`, `mostrar.jsf`, `novo.jsf` |
| Questionários e enquetes | [questionarios.md](features/questionarios.md) | `/sigaa/ava/QuestionarioTurma/listarDiscente.jsf`, `/sigaa/ava/Enquete/listar.jsf` |
| Participantes e grupo | [participantes.md](features/participantes.md) | `/sigaa/ava/participantes.jsf`, `/sigaa/ava/GrupoDiscentes/ver_grupo.jsf` |
| Nome do grupo e perfil | [grupo_perfil_turma.md](features/grupo_perfil_turma.md) | `/sigaa/ava/GrupoDiscentes/ver_grupo.jsf`, `/sigaa/ava/PerfilUsuarioAva/form.jsf` |
| Estatísticas | [estatisticas_turma.md](features/estatisticas_turma.md) | `/sigaa/ava/estatisticas.jsf` (números só na imagem `/sigaa/cewolf?img=...`), `/sigaa/ava/Relatorios/timeline.jsf` |

### Ensino, documentos e matrícula

| Área | Documento | Páginas |
|---|---|---|
| Documentos | [documentos.md](features/documentos.md) | índices em `/sigaa/graduacao/discente/relatorio_indices_discente.jsf` (GET `/sigaa/portal/discente/detalhar_indices`); histórico e declaração = PDF direto; atestado = HTML de impressão; verificação em `/sigaa/public` |
| Calendário | [calendario.md](features/calendario.md) | `/sigaa/administracao/calendario_academico/consulta.jsf` |
| Integralização | [integralizacao.md](features/integralizacao.md) | GET `/sigaa/portais/discente/discente.jsf` (portal clássico, quadro "Integralizações"); `/sigaa/geral/estrutura_curricular/busca_geral.jsf` → `/sigaa/graduacao/curriculo/lista.jsf` |
| AACC | [aacc.md](features/aacc.md) | `/sigaa/graduacao/registro_atividade_autonoma/lista.jsf`, `.../form.jsf` (multipart) |
| Plano de matrículas (escrita) | [plano_matriculas_escrita.md](features/plano_matriculas_escrita.md) | Portal > "Realizar Matrícula" → `/sigaa/graduacao/matricula/instrucoes/instrucoes_regular.jsf` → `turmas_curriculo.jsf` / `turmas_selecionadas.jsf` → `resumo_solicitacoes.jsf` (modelado pelos JSPs; fora do período volta ao portal com "Ops!") |
| Matrícula (consulta) | [matricula.md](features/matricula.md) | `/sigaa/graduacao/matricula/comprovante_solicitacoes.jsf`, `/sigaa/relatorioProcessamento?idTurma=N`, `/sigaa/graduacao/matricula/turmas_analisadas.jsf`, `/sigaa/graduacao/matricula/plano_matricula/` |
| Matrícula on-line (escrita) | [matricula_online.md](features/matricula_online.md) | `/sigaa/graduacao/matricula/instrucoes/instrucoes_regular.jsf`, `turmas_curriculo.jsf`, `turmas_selecionadas.jsf`, `resumo_solicitacoes.jsf` (e `suplementar/`), `extraordinaria/matricula_extraordinaria.jsf`, `extraordinaria/confirmacao.jsf` (modelados pelos JSPs; fora do período voltam ao portal com "Ops!") |
| Solicitações acadêmicas | [solicitacoes_academicas.md](features/solicitacoes_academicas.md) | `/sigaa/graduacao/solicitacao_ensino_individual/lista.jsf` e as listas de trancamento/reposição |
| Solicitar turmas (escrita) | [solicitar_turmas.md](features/solicitar_turmas.md) | `/sigaa/graduacao/solicitacao_ensino_individual/form.jsf`, `confirma_solicitacao.jsf`, `lista.jsf`; `/sigaa/graduacao/matricula/pos/opcoes_programas_pos.jsf`, `turmas_abertas.jsf`, `turmas_selecionadas.jsf`, `resumo_solicitacoes.jsf` |
| Trancamento (escrita) | [trancamento.md](features/trancamento.md) | `/sigaa/ensino/trancamento_matricula/solicitacao.jsf`, `resumo_solicitacao.jsf`, `meus_trancamentos.jsf`, `resumo_cancelamento.jsf`; `/sigaa/ensino/trancamento_programa/instrucoes.jsf`, `solicitacao.jsf`, `lista_trancamentos.jsf` |
| Comprovantes de solicitações | [comprovantes_solicitacoes.md](features/comprovantes_solicitacoes.md) | Itens "Emitir Comprovante de Solicitações" (turma específica/férias) e "Ver Comprovante de Solicitação de Matrícula" (pós-graduação); sem dados, voltam ao portal com a mensagem |
| Consultas gerais | [consultas_gerais.md](features/consultas_gerais.md) | `/sigaa/geral/componente_curricular/busca_geral.jsf`, `/sigaa/graduacao/componente_graduacao/view.jsf`, `/sigaa/graduacao/componente_programa/programa_relatorio.jsf`, `/sigaa/ensino/turma/busca_turma.jsf`, `/sigaa/geral/curso/busca_geral.jsf`, `/sigaa/geral/unidade/busca_geral.jsf` |
| Avaliação institucional | [avaliacao_institucional.md](features/avaliacao_institucional.md) | `/sigaa/avaliacao/calendario/lista.jsf`, `lista_anterior.jsf`, `/sigaa/avaliacao/discente.jsf`, `/sigaa/avaliacao/view_discente.jsf` |
| Atividades de campo | [atividades_campo.md](features/atividades_campo.md) | `/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf` |
| Ausência do professor | [ausencia_professor.md](features/ausencia_professor.md) | `/sigaa/ensino/aviso_falta/discente/form.jsf` |
| Diploma, colação, pós-TCC, produções | [diploma.md](features/diploma.md) | `/sigaa/diplomas/diploma_digital/lista.jsf`, `/sigaa/biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsf` |
| Reposição de avaliação (solicitar) | [reposicao_avaliacao.md](features/reposicao_avaliacao.md) | `/sigaa/graduacao/solicitacao_reposicao_prova/lista_turmas.jsf`, `.../form.jsf` (multipart) |
| Validação de documentos para diploma | [validacao_diploma.md](features/validacao_diploma.md) | `/sigaa/diplomas/documentos_diploma/form_solicitacao_discente.jsf` (multipart), `.../solicitacoes.jsf` |
| Termo de autorização (assinar) | [termo_autorizacao.md](features/termo_autorizacao.md) | `/sigaa/biblioteca/publicacoes_academicas/assinaTermoAutorizacaoPublicacaoAcademica.jsf` |

### Biblioteca

| Área | Documento | Páginas |
|---|---|---|
| Empréstimos, renovação, acervo | [biblioteca.md](features/biblioteca.md) | `/sigaa/biblioteca/circulacao/visualizaMeusEmprestimos.jsf`, `renovaMeusEmprestimos.jsf`, `emiteHistoricoEmprestimos.jsf`, `/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/buscaInternaAcervo.jsf` |
| Pesquisar artigo no acervo | [biblioteca_artigos.md](features/biblioteca_artigos.md) | `/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/buscaInternaAcervoArtigos.jsf` (busca + "Mostrar Detalhes" A4J) |
| Situação, reservas, agendamento, políticas, vínculos, cadastro, quitação | [biblioteca_conta.md](features/biblioteca_conta.md) | `/sigaa/biblioteca/circulacao/verificaSituacaoUsuarioBiblioteca.jsf`, `paginaMostraInformacoesPoliticasEmprestimos.jsf`, `paginaMostraInforamacoesVinculosUsuario.jsf` |
| DSI, ficha catalográfica, empréstimo entre bibliotecas, compra de livros | [biblioteca_solicitacoes.md](features/biblioteca_solicitacoes.md) | `/sigaa/biblioteca/disseminacao_seletiva_informacao/listaMeuPerfilDeInteresse.jsf`, `/sigaa/biblioteca/informacao_referencia/solicitacao_emprestimo/minhasSolicitacoes.jsf`; compras no SIPAC via GET `/sigaa/entrarSistema.do?sistema=sipac&...&url=listaReqBiblioteca.do%3Facao=474` (e `manipulaReqBiblioteca.do%3Facao=480`) |

### Comunicação e outros

| Área | Documento | Páginas |
|---|---|---|
| Caixa postal | [caixa_postal.md](features/caixa_postal.md) | GET `/sigaa/abrirCaixaPostal.jsf` → `/cxpostal/caixa_postal.jsf`, `/cxpostal/ver_mensagem.jsf`, `/cxpostal/envia_mensagem.jsf` |
| Atendimento à coordenação (consulta) | [atendimento_coordenacao.md](features/atendimento_coordenacao.md) | `/sigaa/geral/atendimento_aluno/form.jsf`, resposta por GET AJAX `/sigaa/geral/atendimento_aluno/tela_aluno.jsf?id=N` |
| Ouvidoria e processos (consulta) | [ouvidoria.md](features/ouvidoria.md) | `/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf` (tabela aninhada por grupo) |
| Pergunta à coordenação, manifestação e esclarecimentos (escrita) | [comunicacao_escrita.md](features/comunicacao_escrita.md) | `/sigaa/geral/atendimento_aluno/form.jsf` (`form#novaPergunta`); Ouvidoria > Entrar em Contato = `redirectManual()` → Fala.BR (`sistema.ouvidorias.gov.br`); formulário interno `/sigaa/ouvidoria/Manifestacao/discente/form.jsf` e `/sigaa/ouvidoria/Esclarecimento/responder_esclarecimento.jsf` (pelos JSPs) |
| Dossiê | [dossie.md](features/dossie.md) | `/sigaa/ensino/discente/lista_documentos.jsf`, arquivo em `/sigaa/verArquivo?idArquivo=N&key=...` |
| Comunidades | [comunidades.md](features/comunidades.md) | `/sigaa/cv/visualizar_comunidades.jsf`, `/sigaa/cv/buscar_comunidade.jsf` |
| Foto do perfil | [foto_perfil.md](features/foto_perfil.md) | GET `/sigaa/portais/discente/perfil.jsf` |
| Restaurante (SIPAC) | [restaurante.md](features/restaurante.md) | GET `/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf?voltar=/sigaa/verPortalDiscente` → `sipac.unir.br/sipac/logon.do?...` (302, leva o login) → `/sipac/restaurante/vendas/saldo_cartao.jsf` |
| Buscas institucionais | [buscas_institucionais.md](features/buscas_institucionais.md) | `/sigaa/stricto/banca_pos/consulta_defesas.jsf`, `/sigaa/extrator/lista_publica.jsf` (CH docente, autocomplete RichFaces); Acervo dos Docentes responde "Comportamento Inesperado!" |
| Links externos | [links_externos.md](features/links_externos.md) | Lidos do HTML do portal; o Repositório Institucional é um `jsfcljs` cujo POST responde 302 para `http://www.ri.unir.br` |

### Pesquisa, extensão, monitoria, bolsas, estágio, mobilidade

| Área | Documento | Páginas |
|---|---|---|
| Pesquisa / IC | [pesquisa_ic.md](features/pesquisa_ic.md) | GET `/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente`, `/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta&popular=true`, `relatorioBolsaFinal.do`/`relatorioBolsaParcial.do?dispatch=listarRelatorios`, `resumoCongresso.do?dispatch=listarResumosAutor`; `/sigaa/projetos/MembroProjeto/projetos_que_participo.jsf`, `/sigaa/pesquisa/declaracoesPesquisa/lista_declaracao_bolsista_plano_trabalho.jsf`, `/sigaa/pesquisa/certificados_CIC/listar_autor_certificado.jsf` |
| Pesquisa / IC (escritas) | [pesquisa_ic_escrita.md](features/pesquisa_ic_escrita.md) | GET `relatorioBolsaParcial.do`/`relatorioBolsaFinal.do?dispatch=listarPlanos` e `dispatch=popularEnvio`; `/sigaa/pesquisa/congresso_iniciacao_cientifica/lista_plano_trabalho.jsf`, `submeter_trabalho_completo.jsf`, `view.jsf`; `/sigaa/pesquisa/justificativa_ausencia_cic/formDiscente.jsf` |
| Extensão | [extensao.md](features/extensao.md) | `/sigaa/extensao/Atividade/lista.jsf`, `DiscenteExtensao/atividades_discente.jsf`, `PlanoTrabalho/planos_discente.jsf`, `RelatorioBolsistaExtensao/lista.jsf`, `DocumentosAutenticados/lista.jsf` |
| Monitoria | [monitoria.md](features/monitoria.md) | `/sigaa/monitoria/ProjetoMonitoria/consultar_projeto.jsf`, GET `/sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf`, `RelatorioMonitor/lista.jsf`, `DocumentosAutenticados/lista_discentes.jsf`, `ResumoSid/lista_participacoes.jsf` |
| Ações associadas | [acoes_associadas.md](features/acoes_associadas.md) | `/sigaa/projetos/ProjetoBase/lista.jsf`, `/sigaa/projetos/PlanoTrabalho/planos_discente.jsf`, `/sigaa/projetos/DeclaracaoCertificado/certificados_declaracoes_discente.jsf` |
| Bolsas | [bolsas.md](features/bolsas.md) | `/sigaa/sae/cadastro_unico/adesao/adesoes_discente.jsf`, `/sigaa/sae/BolsaAuxilio/acompanhamento.jsf`, `/sigaa/sae/desbloqueioAcessoRU/acompanhar_solicitacao.jsf`, `/sigaa/graduacao/agregador_bolsa/busca.jsf`, `.../acompanhamento_interesse/lista.jsf` |
| Bolsas (escritas) | [bolsas_escrita.md](features/bolsas_escrita.md) | `/sigaa/sae/cadastro_unico/adesao/aprensentacao_programa.jsf` (→ `form_perfil`, `form_endereco_familia`, `form_questionario`, `grupo_familiar`), `/sigaa/sae/DeclaracaoNaoAcumuloBolsas/declaracao.jsf`, `/sigaa/sae/BolsaAuxilio/solicitacao.jsf` → `form.jsf`, `/sigaa/sae/BolsaAuxilio/renovar_bolsa.jsf`, `/sigaa/sae/desbloqueioAcessoRU/form.jsf`, `/sigaa/graduacao/agregador_bolsa/inscricao_oportunidade.jsf` |
| Estágio | [estagio.md](features/estagio.md) | `/sigaa/estagio/oferta_estagio/lista.jsf` |
| Mobilidade | [mobilidade.md](features/mobilidade.md) | `/sigaa/relacoes_internacionais/edital_mobilidade/lista.jsf`, `/sigaa/relacoes_internacionais/inscricao_mobilidade/list.jsf` |
| Inscrição em extensão | [inscricao_extensao.md](features/inscricao_extensao.md) | GET `/sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf`; `/sigaa/public/extensao/paginaListaPeriodosInscricoesAbertosAtividades.jsf`, `paginaRealizaInscricaoCursosEventosExtensao.jsf`; login gov.br `/sigaa/public/servicos_digitais/extensao/loginCursosEventosExtensao.jsf` |
| Inscrição em monitoria | [inscricao_monitoria.md](features/inscricao_monitoria.md) | `/sigaa/graduacao/agregador_bolsa/busca.jsf`, `/sigaa/monitoria/DiscenteMonitoria/inscricao_discente.jsf`, `aceitar_recusar_monitoria.jsf` |
| Inscrição em mobilidade | [inscricao_mobilidade.md](features/inscricao_mobilidade.md) | `/sigaa/relacoes_internacionais/inscricao_mobilidade/form.jsf` |
| Pré-cadastro de estágio | [pre_cadastro_estagio.md](features/pre_cadastro_estagio.md) | `/sigaa/estagio/convenio_estagio/lista.jsf`, `/sigaa/estagio/estagio/form.jsf`, `view.jsf` |

### Ainda não mapeado

Todos os itens do inventário estão mapeados. As páginas com dados que só foram vistas vazias
estão listadas no [roadmap](roadmap.md#b-consultas-vistas-só-no-estado-vazio-ou-modeladas).

## Convenções do núcleo

Valem para todas as páginas (detalhes em [inventario-sigaa.md](inventario-sigaa.md#observações-gerais-de-navegação-valem-para-todas-as-áreas)):

- mensagens: `parsers.extract_messages` / `mensagens_por_tipo` (`ul.erros|info|warning|sucesso`,
  `#painel-mensagens .alert-danger` "Ops! ..." com `ul > li` sem classe, `li` de "sem dados"
  dentro do `div.alert-warning` do aviso global, `p.empty-listing`/`p.vazio`, linha vermelha
  `td[colspan] font color=red`, `td.erro` "Acesso Negado", "Comportamento Inesperado!"
  `#painel-erro`; o aviso "O sistema será reiniciado..." é ignorado);
- cabeçalho da turma virtual: `#linkCodigoTurma` ("DIN00059 - "), `#linkNomeTurma`,
  `#linkPeriodoTurma` (" - T01 (2026.2 - 6T1234)") → `parsers.cabecalho_turma_virtual`;
- turmas de outros semestres: `GET /sigaa/portais/discente/turmas.jsf`, usado por
  `Navegador.abrir_turma(turma, periodo)`;
- datas: "dd/mm/aaaa às HHhMM", "Inicia em ... e finaliza em ...", "De ... até ..." no
  horário de Rondônia (UTC-4) → helpers de data de `parsers.py`;
- formulários enviados em ISO-8859-1 (`client.codificar`, `SIGAA_CHARSET`).
