# Feature: bolsas_escrita

Módulo: `src/sigaa_mcp/features/bolsas_escrita.py` (as consultas continuam em
[`bolsas.md`](bolsas.md)). Decisão do usuário (16/12/2026): o MCP pode aderir ao Cadastro
Único, solicitar/renovar bolsa auxílio, pedir desbloqueio do RU, assinar a declaração de
bolsista e registrar interesse em oportunidade de bolsa. **Compra de créditos do RU continua
fora do escopo.**

Fontes: telas iniciais reais (SIGAA da UNIR v4.19.16, 16/12/2026, abertas só para leitura) +
JSPs e MBeans públicos do SIGAA (`andersonbr/kiiuedyfpfdmdlodkd`: `sae/cadastro_unico/adesao/*`,
`sae/BolsaAuxilio/*`, `sae/desbloqueioAcessoRU/*`, `sae/DeclaracaoNaoAcumuloBolsas/*`,
`graduacao/agregador_bolsa/*`, `AdesaoCadastroUnicoBolsaMBean`, `BolsaAuxilioMBean`,
`RenovacaoBolsaAuxilioMBean`, `DesbloqueioAcessoRUMBean`, `DeclaracaoNaoAcumuloBolsasMBean`,
`InteressadoBolsaMBean`). **Nenhuma confirmação foi executada no SIGAA real.** Nenhum dado
pessoal registrado aqui.

| Ferramenta | Anotação | Origem (menu Bolsas) | Conferir com |
|---|---|---|---|
| `formulario_cadastro_unico(atualizar=False)` | `SOMENTE_LEITURA` | Cadastro Único > Aderir (só a apresentação) | — |
| `aderir_cadastro_unico(respostas, documentos=None, confirmar, token_confirmacao)` | `ESCRITA` | Cadastro Único > Aderir (5 etapas) | `cadastro_unico` |
| `formulario_bolsa_auxilio(tipo=None)` | `SOMENTE_LEITURA` | Solicitação de Bolsas > Solicitação de Bolsa Auxílio | — |
| `solicitar_bolsa_auxilio(tipo, respostas=None, documentos=None, confirmar, token_confirmacao)` | `ESCRITA` | idem | `acompanhar_bolsa_auxilio` |
| `renovar_bolsa_auxilio(bolsa, respostas=None, documentos=None, confirmar, token_confirmacao)` | `ESCRITA` | Solicitação de Bolsas > Renovar Bolsa Auxílio | `acompanhar_bolsa_auxilio` |
| `solicitar_desbloqueio_ru(justificativa=None, data_inicio=None, data_fim=None, documentos=None, confirmar, token_confirmacao)` | `ESCRITA` | Solicitação de Bolsas > Solicitar Desbloqueio de Acesso ao RU | `acompanhar_desbloqueio_ru` |
| `assinar_declaracao_bolsista(declaracao=None, data_nascimento=None, cpf=None, confirmar, token_confirmacao)` | `ESCRITA` | Declaração de Bolsista > Assinar Declaração | `declaracao_bolsista` |
| `registrar_interesse_bolsa(oportunidade, tipo, respostas=None, ano=None, confirmar, token_confirmacao)` | `ESCRITA` | Oportunidades de Bolsa > "Cadastrar Interesse"/"Participar da Seleção" | `registros_interesse` |

Todas as escritas usam `app.acao_escrita`: prévia com aviso de **solicitação oficial**
(declaração de veracidade "sob as penas da lei") ou de **compromisso** (termo), `problemas`
(sem token), `token_confirmacao` amarrado aos parâmetros (inclusive caminho + SHA-256 dos
anexos), `resultado_incerto` em timeout durante o envio, cache `bolsas*` invalidado.

## Telas iniciais (abrir não grava nada, pelos MBeans)

| Item | Método | Real em 16/12/2026 |
|---|---|---|
| Aderir | `adesaoCadastroUnico.apresentacaoCadastroUnico` (`prepareMovimento` + forward) | **aberto**: h2 "Cadastro Único de Bolsistas > Apresentação", `div.descricaoOperacao` (texto informativo), `form#form` com `form:checkConcorda` (termo, `label for`), `select` de ano/período (1 opção, sem `selected`) e "Continuar >>" |
| Assinar Declaração | `declaracaoNaoAcumuloBolsas.iniciarDeclaracao` (erro se já assinou no período) | **aberto**: h2 "Assinar Termo", `form#formConfirmacaoMatricula`, `table.listagem` caption "Assinar Termo", `th.tituloDecl` "TERMO DE COMPROMISSO" (a UNIR trocou o texto da declaração de não acúmulo por um termo de compromisso), `td.corpoDecl`, `table.confirmacao` (variante vista: Data de Nascimento + Senha), botões Confirmar/Cancelar |
| Solicitação de Bolsa Auxílio | `bolsaAuxilioMBean.iniciarSolicitacaoBolsaAuxilio` | **aberto**: `form#formAviso`, `table.listagem` "PERÍODOS DE INSCRIÇÃO" (cabeçalho `thead td b`: Tipo da Bolsa, Início, Fim, Hora término, Município, Discentes permitidos; colunas vazias entre elas), `select` ano (2026.2) e tipo (AUXILIO INTERNET), `formAviso:idTermoConcordancia` + `label`, "Continuar >>>". O tipo continua no `select` mesmo com o período encerrado (18/08 a 15/09/2026) |
| Renovar Bolsa Auxílio | `renovacaoBolsaAuxilioMBean.preCadastrar` | volta ao portal: "Ops! Não foi encontrada nenhuma bolsa passível de renovação." |
| Solicitar Desbloqueio de Acesso ao RU | `desbloqueioAcessoRUMBean.iniciarSolicitacaoDiscente` | volta ao portal: "Ops! Não é possível solicitar desbloqueio de acesso ao RU, pois o período de solicitação de desbloqueio ainda não foi definido." |

## Fluxos (fontes públicos)

### Assinar declaração (`assinar_declaracao_bolsista`)

POST do `form` com "Confirme Seus Dados" (`confirma_senha.jsp`, igual à foto do perfil: senha
do login lida do cliente, data de nascimento/CPF do usuário; até 3 cargas buscando uma
variante preenchível) + `btnConfirmar`. Sucesso: `OPERACAO_SUCESSO` e volta ao portal. A
prévia mostra o **texto** do termo (`td.corpoDecl`, quebras de `<br>`) com o nome, a
matrícula e o CPF do estudante (em `<b>` depois de "discente:", "matrícula n°" e "CPF nº")
trocados por `[seu nome]`, `[sua matrícula]`, `[seu CPF]`.

### Desbloqueio do RU (`solicitar_desbloqueio_ru`)

`desbloqueioAcessoRU/form.jsp`, `form#form` **multipart**: "Período de Referência" (já
selecionado: o vigente), "Discente Solicitante" (texto, nunca devolvido), linhas "Bolsa:"
(bolsas que dão direito), `form:dataInicio`/`form:dataFim` (dd/mm/aaaa), "Justificativa"
(`textarea`), "Documento" (`input file` + link-ícone "Anexar Documento" `jsfcljs`, que só
guarda o arquivo na sessão: "Documento anexado com sucesso!") e o botão `form:submeter`
(`confirmButton`, "Cadastrar"). Validações do SIGAA: período definido e aberto, bolsa que
permite acesso ao RU no semestre, sem solicitação anterior no semestre, datas dentro do
recesso do RU, justificativa obrigatória; anexos jpeg/jpg/png/bmp/gif/pdf/doc/docx/odt.
Depois de cadastrar o SIGAA abre "Acompanhar Solicitação" (uma linha = registrado).

### Bolsa auxílio (`solicitar_bolsa_auxilio`, `formulario_bolsa_auxilio`)

1. Tela inicial (acima). A prévia confere o tipo (igual > começa com > contém) e a janela de
   inscrição da tabela (fim inclusive até 23:59, ou até a "Hora término" se diferente de
   00:00). **Fora do período não clica em "Continuar".**
2. "Continuar >>>" (`solicitacaoBolsaAuxilio`: só valida tipo/dados básicos e faz `forward`)
   abre `/sae/BolsaAuxilio/form.jsf` (`form#form` multipart): dados pessoais só em texto
   (matrícula, CPF, endereço, telefones: nunca lidos), "Tipo da Bolsa Auxílio" e, conforme
   o tipo: turnos consecutivos (`form:turno`), meio de transporte (`select multiple`), custo
   mensal, formulários de creche/atleta/Promisaes, documentos (`select` "Tipo de Documento"
   + `input file` + "Anexar Arquivo": grava o arquivo no repositório de arquivos e liga à
   solicitação na sessão), "Justificativa de Requerimento" (`textarea` sob
   `td.subFormulario`), residência, dados do chip do MEC, dias de alimentação (caixas sob
   `rich:panel` CAFÉ/ALMOÇO/JANTAR) e o botão `form:cadastrar` (`confirmButton`).
3. "Cadastrar" (`cadastrar`): sucesso = `comprovante.jsp` ("Número do Comprovante"); recusa
   = mesma página com `ul.erros` (ex.: sem conta bancária cadastrada).

A prévia faz o passo 2 quando o período está aberto, para validar `respostas` contra os
campos reais (desconhecido/obrigatório em branco = sem token). `formulario_bolsa_auxilio`
(leitura) só faz o passo 2 com `tipo` informado e dentro do período.

### Renovação (`renovar_bolsa_auxilio`)

`renovar_bolsa.jsp`: `table.listagem` "Bolsas Passíveis de Renovação" (Ano Período, Tipo
Bolsa, Situação da Bolsa + ícones). Só o ícone **"Solicitar Renovação da Bolsa"**
(`flag_green`, `solicitarRenovacaoBolsa`: não grava; pode mandar para a adesão ao Cadastro
Único) é usado; **"Não Solicitar Renovação da Bolsa" (`flag_red`) encerra a bolsa e nunca é
clicado** (o teste do FakeSigaa falha se for). Depois, o mesmo formulário da bolsa auxílio
(botão com outro texto, mesmo id `cadastrar`).

### Adesão ao Cadastro Único (`aderir_cadastro_unico`, `formulario_cadastro_unico`)

| Etapa | JSP | Botão | Grava? |
|---|---|---|---|
| apresentação | `aprensentacao_programa.jsp` | "Continuar >>" (`iniciarPerfil`: exige o termo; recusa se já aderiu no período) | não |
| perfil | `form_perfil.jsp` (Descrição Pessoal*, Áreas de Interesse*, Currículo Lattes) | "Gravar Perfil" | **sim, o perfil** (`ATUALIZAR_PERFIL`) |
| endereço | `form_endereco_familia.jsp` (rádio "O Endereço da Família e Contatos são diferentes do apresentado acima?", tabela com CEP, logradouro, n.°, bairro, complemento, UF, município, telefones, e-mail) | "Continuar >>"/">>>" (`iniciarQuestionario`) | não |
| questionário | `form_questionario.jsp` (`/geral/questionario/_formulario_respostas.jsp`: `rich:dataTable` `dataTableQuestionario`, pergunta em `<b>N. texto</b>`, `span.required`, rádio/caixas/`textarea`/número; conforto familiar em `t:newspaperTable` com `select` Nenhum/1/2/3) | "Continuar >>" (`continuarGrupoFamiliar`, valida obrigatórias) | não |
| grupo familiar | `grupo_familiar.jsp` (novo participante: CPF, Nome, Ocupação, Valor da Renda Bruta, Sexo, Grau de Parentesco + "Adicionar Participante"; documento: Tipo de Comprovação, Membro, Tipo de Documento, Descrição, arquivo + "Adicionar Documento"; pdf/png/jpg/zip/rar) | "Confirmar Inscrição" (`finalizarQuestionario`) | **sim, a adesão** |

As perguntas do questionário só aparecem depois do perfil (que já grava), por isso a prévia
valida antes de acessar o SIGAA só as seções e os rótulos conhecidos (perfil, endereço,
participantes; CPF dos participantes com dígitos verificadores) e confere se já existe adesão
no período (`Consultar Adesões`). Na execução, se uma resposta do questionário/conforto não
casar com o formulário real, o envio **para antes do "Continuar" do questionário** e devolve
erro (a adesão não é concluída; o perfil já foi gravado com os valores da prévia). Respostas
não informadas mantêm o que o SIGAA trouxer preenchido (o MBean reaproveita as respostas da
adesão anterior quando o questionário é o mesmo).

Formato de `respostas`: `periodo`, `perfil` ({rótulo: valor}), `endereco`, `questionario`
({número da pergunta ou trecho do texto: resposta}; múltipla escolha = lista), 
`conforto_familiar` ({item: quantidade}), `grupo_familiar` (lista de {rótulo: valor}).
`documentos`: {tipo de documento: caminho}; "Tipo de Comprovação" = Discente; "Descrição" =
nome do arquivo sem extensão. Documentos de **membros** do grupo familiar não são suportados.

### Registro de interesse (`registrar_interesse_bolsa`)

Busca de oportunidades (mesmo POST de `oportunidades_bolsa`, só leitura) → linha pelo título
(igual > contém; ambíguo = problema) → ícone "Cadastrar Interesse" (pesquisa/apoio técnico) ou
"Participar da Seleção de Bolsas de Extensão/Ação Associada" (`interessadoBolsa.
iniciarCadastrarInteresse`: não grava; pode mandar para a adesão ao Cadastro Único) →
`inscricao_oportunidade.jsp` (Descrição Pessoal*, Áreas de Interesse*, Currículo Lattes
(obrigatório em pesquisa), Qualificações*) → "Inscrever-se" (`finalizarInscricaoInteresse`:
"Sua inscrição foi realizada com sucesso."; o SIGAA também atualiza o perfil e avisa o
responsável). Monitoria ("Inscrever-se neste projeto") não é tratada aqui.

## Leitor genérico de formulários

`ler_campos(form)` devolve `Campo` (rótulo, `name`, tipo `texto|area|selecao|multipla|radio|
caixas|marcar|arquivo`, obrigatório, opções, seção, `preenchido`) sem ocultos, botões, senha e
a caixa "Confirme Seus Dados". Rótulo, nesta ordem: pergunta do `dataTableQuestionario`,
`label for` (controle único), cabeçalho de `rich:panel`, `th` anterior na mesma linha (linhas
com vários `th`), outras células sem controle, linha anterior sem controle (ex.: "Descrição
Pessoal:"), texto do contêiner (ex.: rádio dentro de `div.descricaoOperacao`), `title`, fim do
`name`. Rótulos repetidos (DDD + número) ganham o fim do id: "Tel. Celular (telCelDDD)".
`preencher` casa as chaves das respostas (número da pergunta ou texto: igual > começa com >
contém) e as opções pelo texto; mensagens de problema citam só rótulos (nunca valores).

## Privacidade

- Prévias: só o que o usuário informou (CPFs mascarados `***.***.***-25`) e a estrutura dos
  campos (`publico()`: sem valor atual; sem opções em campos pessoais: CPF, nome, e-mail,
  telefone, endereço, membro/participante, renda...).
- Nunca lidos/devolvidos: dados pessoais exibidos no formulário do auxílio e do desbloqueio,
  endereço atual, respostas já preenchidas do questionário, participantes já cadastrados,
  "Detalhes do Cadastro Único".
- Log: o núcleo só registra URL e contagem de campos dos POSTs; as mensagens de problema não
  levam valores (teste `test_respostas_nao_vao_para_o_log`).

## Sem validação real

- **Nenhuma escrita foi confirmada no SIGAA real** (só no FakeSigaa, com HTML modelado pelos
  JSPs públicos).
- Cadastro Único: etapas perfil, endereço, questionário (estrutura do `rich:dataTable`, rótulos
  reais das perguntas da PRAE, rádios do conforto) e grupo familiar (AJAX do CPF do
  participante, rádio "Tipo de Comprovação" desabilitado sem participantes, redirect após
  "Adicionar"), mensagens de sucesso.
- Bolsa auxílio: formulário da 2ª etapa (dependente do tipo), "Anexar Arquivo", comprovante;
  renovação inteira (a conta não tinha bolsa renovável).
- Desbloqueio do RU: o formulário (período não definido em 16/12/2026), anexo e retorno.
- Declaração: texto e confirmação reais vistos; resposta do "Confirmar" (sucesso/recusa) não.
- Registro de interesse: só a busca; o formulário de inscrição (pesquisa/apoio técnico) e as
  telas de extensão/ação associada vêm dos JSPs.
