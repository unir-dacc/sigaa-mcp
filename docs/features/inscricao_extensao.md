# Feature: inscricao_extensao

Módulo: `src/sigaa_mcp/features/inscricao_extensao.py` (questionário comum em
`features/_formulario_inscricao.py`). Mapeado em **16/12/2026** no SIGAA da UNIR v4.19.16 e
nos JSPs públicos do SIGAA (`public/extensao/paginaListaPeriodosInscricoes*.jsp`,
`paginaRealizaInscricaoCursosEventosExtensao.jsp`, `geral/questionario/_formulario_respostas.jsp`
e `InscricaoParticipanteAtividadeMBean`). Decisão do usuário (16/12/2026): o MCP pode fazer
essa inscrição. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `acoes_com_inscricao_aberta(termo=None, atualizar=False)` | `SOMENTE_LEITURA` | lista pública de cursos e eventos com inscrição aberta (GET) | 1 |
| `inscrever_acao_extensao(acao, respostas=None, arquivo=None, descricao_arquivo=None, instituicao=None, documentos=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Extensão > Inscrição On-line em Ações de Extensão | prévia 2-3; execução +1 POST multipart + 2 (conferência) |

Cache `extensao:inscricao:publica`; a execução invalida `extensao:*`.

## Páginas

- **Lista pública** `GET /sigaa/public/extensao/paginaListaPeriodosInscricoesAtividadesPublico.jsf`
  (sem login): `form#formListaCursosEventosExtensao` (busca: título, tipo, área, coordenador,
  período; não usada) e `table.listagem` caption "Inscrições Abertas ( n )" com cabeçalho em
  duas linhas: Título | Tipo | Inscrições até | **Vagas** (`colspan`) → Total, Aprovadas,
  Pendentes, Restantes | ícones. O parser expande o `colspan` pela 2ª linha ("Vagas Total"...).
  Célula do título: `span` em negrito + `<i>Coordenação: ...</i>`. Ícones: "Ver Detalhes do Curso
  ou Evento de Extensão." (`jsfcljs`, parâmetro `idAtividadeExtensaoSelecionada` → `id`) e
  "Inscrever-se" (link GET `/sigaa/link/public/extensao/acessarAreaInscrito`). Linha oculta
  `tr#atividade<ID>` com a tabela "Mini Atividades" (Título, Data Realização, Hora, Local). Real
  (16/12/2026): 5 ações (CURSO e EVENTO), mini atividades vazias.
- **Menu do discente** (`inscricaoParticipanteAtividadeMBean.iniciaInscricaoCursosEEventosAbertos`:
  só procura o cadastro de participante pelo CPF e lista os períodos abertos). **Na UNIR leva a
  `/sigaa/public/servicos_digitais/extensao/loginCursosEventosExtensao.jsf`**: `form#form-login`
  com "Entrar com gov.br" / "Acessar como estrangeiro" (Área de Inscritos de Cursos e Eventos).
  `eh_login_externo` detecta essa tela; a ferramenta **não** faz login gov.br (credencial de
  terceiro, fora do SIGAA): a prévia traz a ação (da lista pública) e o problema, sem token.
- **Lista interna** (modelada pelo JSP `paginaListaPeriodosInscricoesAbertosAtividades.jsp`,
  exibida quando o participante já está autenticado): mesma tabela, títulos das ações já
  inscritas em **verde** (`inscrito=true`) e ícone "Inscrever-se" `jsfcljs`
  (`preIncreverParticipante`, parâmetro `idPeriodoAbertoSelecionado`): só prepara o formulário;
  se já houver inscrição ou as vagas tiverem acabado, o SIGAA volta com a mensagem.
- **Formulário de inscrição** (`formRealizaInscricaoCursoEventoExtensao`, `multipart/form-data`):
  Dados da Atividade (Coordenador, Vagas Restantes, Unidade Proponente), aviso "exige a
  confirmação do coordenador", Instruções (`div.descricaoOperacao`), Vínculo > **Instituição**
  (`:instituicao`, obrigatório; padrão da ferramenta: o já preenchido ou "UNIR - Universidade
  Federal de Rondônia"), **Taxa de Matrícula** (checkbox "Concordo com os termos" +
  `:comboModalidades`) só quando há cobrança, Arquivo (`:descricao` + `:uFile`, `th.required`
  quando obrigatório) e o questionário (`...:dataTableQuestionario`). Botão
  `:cmdButRealizarInscricao` "Confirmar Inscrição" (`inscreverParticipante`, ÚNICO passo que
  grava). Sucesso: "Inscrição realizada com sucesso!" ou, com confirmação do coordenador/taxa,
  "Sua inscrição está pendente de aprovação..." + "Inscrição submetida com sucesso!".

## Questionário (comum com mobilidade)

`rich:dataTable` `...:dataTableQuestionario`, uma linha por pergunta: `<b>N. texto</b>`,
`span.required` nas obrigatórias e o campo pelo sufixo do `name`: `respostaVf` (rádio
true/false), `respostaDissertativa` (textarea), `respostaNumerica`, `unicaEscolha` (rádios com
`label`), `multiplaEscolha` (checkboxes) ou `input[type=file]` (pergunta de arquivo →
parâmetro `documentos`). `respostas` aceita o número ou trecho da pergunta; alternativas pelo
texto (igual > número da alternativa > começa com > contém); múltipla escolha como lista ou
"A; B".

## Regras da ferramenta

Problemas (sem token): exige login gov.br; já inscrito; vagas esgotadas; sem ícone de
inscrição; obrigatória sem resposta; pergunta inexistente; arquivo obrigatório ausente;
**taxa de inscrição** (termo de pagamento: não aceito pelo usuário); **qualquer campo
desconhecido** no formulário. Uploads passam por `uploads.preparar_upload` antes de acessar o
SIGAA; o token fica amarrado ao SHA-256. A prévia mostra o anexo (nome, tamanho, SHA-256
resumido), as respostas, as instruções e o aviso de compromisso. Depois de executar, a lista
interna é reaberta para conferir o verde (`verificacao.inscrito`).

## Sem validação real

Validado no real (16/12/2026): lista pública, detecção do login gov.br e a prévia sem token,
pelo servidor MCP (stdio) e e2e. **Não visto no real** (a UNIR exige gov.br): a lista interna,
o formulário de inscrição, o questionário, a resposta da confirmação e a marcação em verde —
tudo modelado pelos JSPs públicos e testado só no `FakeSigaa`.
