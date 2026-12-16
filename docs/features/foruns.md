# Fóruns (turma virtual e fórum do curso)

Módulo: `src/sigaa_mcp/features/foruns.py`. Mapeado em **15/12/2026** (SIGAA v4.19.16, UNIR),
conta de graduação. Nenhum dado pessoal registrado; ids `j_id_jsp_*` são exemplos e mudam.

## Ferramentas

| Ferramenta | Tipo | Retorno |
|---|---|---|
| `foruns_turma(turma, atualizar=False)` | leitura | `{turma, foruns: [{numero, titulo, descricao, tipo, autor, topicos, mensagens, ultima_mensagem, criado_em, inicio, fim, aula, compartilhado}], mensagens}` |
| `topicos_forum_turma(turma, forum, atualizar=False)` | leitura | `{turma, forum: {...}, topicos: [{numero, titulo, autor, respostas, ultima_postagem, autor_ultima_postagem}], pode_criar_topico, mensagens}` |
| `ler_topico_turma(turma, forum, topico, limite=30)` | leitura | `{turma, forum, topico, total, mensagens: [{autor, data, texto, titulo, anexo}], truncado, pode_responder, avisos}` |
| `forum_curso(atualizar=False)` | leitura | `{forum, descricao, total, topicos: [...], mensagens}` |
| `ler_topico_curso(topico, limite=30)` | leitura | `{topico, paginas, mensagens, truncado, pode_responder, avisos}` |
| `postar_topico_turma(turma, forum, titulo, texto, periodo=None, confirmar=False, token_confirmacao=None)` | **escrita** | prévia ou `{publicado, confirmado_pelo_sigaa, visivel, mensagens, previa}` |
| `responder_topico_turma(turma, forum, topico, texto, periodo=None, confirmar=False, token_confirmacao=None)` | **escrita** | idem |
| `postar_topico_curso(titulo, texto, confirmar=False, token_confirmacao=None)` | **escrita** | idem |
| `responder_topico_curso(topico, texto, confirmar=False, token_confirmacao=None)` | **escrita** | idem |

Regras comuns:

- `forum`/`topico`: título exato (sem caixa/acentos), trecho único do título ou `#número`
  (posição devolvida pelas listagens). Títulos repetidos (ex.: dois tópicos "oi") só podem ser
  escolhidos por `#número`; ambíguo ou ausente → `{"erro": "... Opções: #1 '...' (autor, data); ..."}`.
- Datas em ISO 8601 com o fuso de Rondônia (`2026-07-23T01:06:50-04:00`); só data quando o
  SIGAA não mostra a hora (`2026-08-05`).
- Autor = nome exibido. A matrícula que o fórum do curso mostra ("NOME - 2026000001, ...") e
  qualquer e-mail são removidos.
- `limite` de mensagens: 1 a 100 (padrão 30), lidas da mais antiga para a mais nova; até 10
  páginas por tópico; `truncado=true` quando sobra mensagem no SIGAA.
- O fórum do curso lê até 3 páginas da lista de tópicos (ordenada pela última postagem).
- Cache (`SIGAA_CACHE_TTL`) só nas listagens (`foruns:*`); as leituras de tópico vão sempre ao
  SIGAA; toda escrita invalida `foruns:*`.

### Escrita

Sem `confirmar=true` nada é publicado: a ferramenta devolve `previa` (onde, turma/fórum/tópico,
título, texto, se o SIGAA aceita a publicação), `problemas` e um `aviso` dizendo que a mensagem
fica **pública** para a turma (ou para todos os alunos do curso e a coordenação) e que o
sigaa-mcp não consegue apagá-la. As prévias da turma navegam até o fórum/tópico (só leitura)
para conferir se o botão "Cadastrar Tópico"/"Responder Tópico" existe; a prévia de
`postar_topico_curso` não faz requisição.

Com `confirmar=true`: valida (título 1–100 caracteres, texto não vazio, até 20.000), abre o
formulário, preenche, envia (multipart, como o navegador), interpreta a mensagem do SIGAA
(`ul.info` com "sucesso" → confirmado; `ul.erros` → `{"erro": "O SIGAA recusou..."}`) e confere
se o tópico/resposta aparece (`visivel`). Se não conseguir conferir, devolve um aviso para
checar antes de tentar de novo (evita duplicar).

Na turma virtual o campo de mensagem usa editor HTML (TinyMCE): o texto é escapado e enviado
como `<p>...<br />...</p>`. No fórum do curso o `textarea` é simples e o texto vai como está.

Nunca são clicados: "Seguir tópico" (`*:seguirTopico`, `form:toogleSeguirTopico*`),
"Remover/Apagar", "Denunciar Mensagem", "Editar", "Interromper", "Alterar".

## Turma virtual

Caminho: turma (`nav.abrir_turma`) → menu "Fóruns" (`formMenu`, `jsfcljs`).

### Lista de fóruns — `/sigaa/ava/ForumTurma/lista.jsf`

- `#conteudo > fieldset > legend "Fóruns"` + `form#form`.
- Vazio (observado em todas as 41 turmas da conta, atuais e antigas):
  `<p class="empty-listing">Nenhum fórum foi encontrado.</p>`.
- Com fóruns (estrutura do JSP `ava/ForumTurma/lista.jsp`, **não vista ao vivo**):
  `fieldset > legend "Fóruns da Turma"` com `table.listing`: Título | Tipo | Tópicos | Autor(a) |
  Criado em | Início | Fim | (lixeira). A célula do título tem o link
  `form:btnViewForum[j_id_N]` (sem id do fórum nos parâmetros), `<br/>`, opcionalmente
  `<b>Aula: </b><i>tópico de aula</i><br/>` e a descrição resumida. Datas `dd/mm/aaaa`;
  sem data → `----`. Há uma segunda tabela em `legend "Fóruns Compartilhados"` (sem Início/Fim).
- Colunas lidas pelo cabeçalho; "mensagens" e "última mensagem" só são preenchidas se o SIGAA
  tiver essas colunas (não existem na versão do JSP).

### Fórum — `/sigaa/ava/Foruns/view.jsf`

- `fieldset > legend "Fórum"` com `table.formAva` (`th` rótulo / `td` valor): Título,
  Descrição (`td.conteudoMensagemForum`, HTML), Autor(a), Arquivo, Monitorar Leitura, Tipo,
  Ordenação Padrão, Tópico de Aula, Criado em (`dd/mm/aaaa hh:mm`), Início, Fim.
- Botão de novo tópico: `input[type=submit] name="form:cmdNovoTopico"`
  value "Cadastrar <rótulo do tipo>" (só se o tipo do fórum permite e está no período).
- Tópicos: `table.listing` Tópico | Autor(a) | Respostas | Última Mensagem
  ("NOME<br/>dd/mm/aaaa hh:mm:ss") | lixeira | bandeira (seguindo). Link do título:
  `form:btnView[j_id_N]` (`prevenirDuploClique()` + `jsfcljs`). Vazio:
  `p.empty-listing` "Nenhum tópico cadastrado para este fórum."

### Tópico — `/sigaa/ava/Foruns/Mensagem/view.jsf`

- `select#form:ordem` (onchange submit): "Lista" (3), "Respostas aninhadas" (4), "Mais antigas"
  (1), "Mais recentes" (2) (valores segundo um mapeamento da UFBA). No modo lista as respostas
  vêm sem texto (`span#form:semConteudo*`); então o MCP reenvia o form com a opção "antigas"
  (só muda a exibição).
- `fieldset > legend "Tópico"` + `table.formAva`: Assunto, Mensagem
  (`td.conteudoMensagemForum`), Autor(a), Arquivo, Criado em (`dd/mm/aaaa hh:mm:ss`).
- Respostas: `span#form:comConteudo[j_id_N]` > tabela com `<b>título</b><br/><i> por </i> NOME`,
  `<i>data</i>` e `td.conteudoMensagemForum` (texto + "Ver Arquivo Anexo" com `idArquivo`).
- Botão de resposta: `input name="form:cmdResponderNoTopico"` value "Responder <rótulo>".
- Alguns tipos exigem postar antes de ver a discussão: `div.descricaoOperacao` "Para visualizar
  a discussão deste tópico você deve primeiro postar uma mensagem." (vai para `avisos`).
- **Paginação num `<form id="paginacaoForm">` aninhado** dentro de `form#form`: botões
  `input[type=image]` "Primeira/Voltar/Avançar/Última", `select` de páginas e
  "N Registro(s) Encontrado(s)". O lxml fecha o form externo no form aninhado e perde o
  `javax.faces.ViewState`; por isso os POSTs desta página são montados com `html.parser`
  (o form externo inclui os campos do aninhado, como o navegador envia). Clique em imagem
  envia `nome.x`/`nome.y`.

### Formulário de tópico/resposta — `/sigaa/ava/Foruns/Mensagem/form.jsf`

`form#form` `multipart/form-data`: `form:assunto` (texto; na resposta vem preenchido), `textarea
form:mensagem` (TinyMCE), `input[type=file] form:uFile`, `checkbox form:notificar` ("Notificar
criação do tópico para a turma?", só em tópico novo; o MCP não marca), botões `form:btnSalvar`,
`form:btnVoltar`, `form:btnCancelar`.

## Fórum do curso

### Portal (`/sigaa/portais/discente/beta/discente.jsf`)

`div#forum-curso.box-geral` ("Fórum do curso") dentro de `form#form`: links
`form:novoTopicoForum` "Cadastrar novo tópico" e `form:listarTopicosForum` "Ver todos os
tópicos" e uma tabela com os 6 últimos tópicos (`div.destaque > a` `mostrarForumMensagemCurso`
com `idForumMensagem`, `span.badge` com nº de respostas e o link **de escrita**
`form:toogleSeguirTopico` — nunca clicar). O MCP usa "Ver todos os tópicos".

### Lista — `/sigaa/graduacao/ForumCurso/listar.jsf`

- `form#listagem`; `h2` "Portal do Discente > FÓRUM DO CURSO DE <CURSO>"; `div.descricaoOperacao p`.
- Busca (`listagem:filtro` + `listagem:buscar`, não usada).
- `table.listagem` com `caption "Lista dos tópicos ativos"`: Título (`a#listagem:mostrar[j_id_N]`
  com `{'idForumMensagem': ..., 'id': <id do fórum>}`) | Autor (`td.nomeUsuario`, nome curto) |
  Respostas | Última postagem (`dd/mm/aaaa hh:mm`) | ícone remover (só nos tópicos do próprio
  usuário: `listagem:remover` com `confirm()` — nunca clicar) | bandeira seguindo.
- Ordem: última postagem mais recente primeiro. Títulos repetidos existem (ex.: "oi").
- Paginação: `select` (onchange `submit()`) com opções "Pag. N" (valor N-1) e
  "N Registro(s) Encontrado(s)". Observado: 21 tópicos em 1 página.

### Tópico — `/sigaa/graduacao/ForumCurso/mostrar.jsf`

- `div.page-header h1` "Discussão sobre <título>" (portal beta; no layout clássico é `h2`).
- `table.formulario`: para cada mensagem, `tr.bg-claro` (`td` data `dd/mm/aaaa hh:mm:ss`,
  `td` "**Postado por:** NOME - MATRÍCULA[, MATRÍCULA]", denunciar/remover) seguida de um `tr`
  com a foto e o texto (`td colspan=2`, quebras como `<br />`). A primeira mensagem é a que abriu
  o tópico. Sem mensagens: "Não possui mensagens.".
- Paginação: links `*:pageFirst|pagePrevious|pageNext|pageLast` (`<a>` jsfcljs quando ativos,
  `<span>` quando desativados) e "Página X / Y".
- Resposta (mesma página, urlencoded): `table.subFormulario caption "Responder Tópico"` com
  `input hidden idForumMensagem`, `textarea *:mensagem` e botões `*:postarmensagens`
  ("Postar Mensagem") / `*:voltarMsg`.

### Novo tópico — `/sigaa/graduacao/ForumCurso/novo.jsf`

Aberto (sem enviar) pelo link do portal: `form#form` `multipart/form-data`, `table.formulario
caption "Novo tópico"`: `form:titulo` (`maxlength=100`), `textarea form:descricao` (sem editor
HTML), botões `form:cadTopicos` ("Cadastrar Tópico") e `form:btnVolta`. Arquivo e "enviar
e-mail" só aparecem para coordenação/gestores.

## O que ficou sem validação real

- **Nenhuma escrita foi enviada ao SIGAA real** (regra do projeto). Envio, mensagem de sucesso e
  página de retorno de `postar_*`/`responder_*` foram testados só contra o `FakeSigaa`. A
  mensagem esperada ("Operação realizada com sucesso!"/`ul.info`) e a página de retorno (lista ou
  tópico) são suposições; por isso a ferramenta também confere `visivel` e, na dúvida, avisa.
- **Fóruns da turma virtual**: nenhuma das 41 turmas da conta (2 atuais + 39 anteriores) tem
  fórum, então lista com fóruns, página do fórum, tópico e formulário da turma seguem os JSPs do
  SIGAA (`ava/ForumTurma/lista.jsp`, `ava/Foruns/view.jsp`, `ava/Foruns/_topicos.jsp`,
  `ava/Foruns/Mensagem/view.jsp`, `_mensagens.jsp`, `form.jsp`, `_form.jsp`) e um mapeamento
  público do SIGAA da UFBA (v4.13). Validado ao vivo: só a lista vazia.
- Paginação da lista do fórum do curso (só havia 1 página) e das mensagens de tópicos do curso
  (só tópicos de 1 página) — seguem o JSP `graduacao/ForumCurso/mostrar.jsp`.
- Valores do `select form:ordem` e a troca de ordem no tópico da turma.

## Mensagens observadas

- "Nenhum fórum foi encontrado." (`p.empty-listing`, turma sem fórum).
- Aviso global "O sistema será reiniciado às 22:00 ..." (`ul.warning`), ignorado.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
