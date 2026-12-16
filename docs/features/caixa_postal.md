# Caixa Postal

Módulo: `src/sigaa_mcp/features/caixa_postal.py`. Testes: `tests/features/test_caixa_postal.py`
(lista/leitura), `tests/features/test_caixa_postal_envio.py` (busca, perfil e envio no
`FakeSigaa`), `tests/e2e/test_caixa_postal.py` e `tests/e2e/test_caixa_postal_envio.py`.

| Ferramenta | Anotação | Retorno |
|---|---|---|
| `listar_mensagens(pasta="entrada", nao_lidas=False, atualizar=False)` | somente leitura | `{pasta, total, exibidas, nao_lidas_exibidas, mensagens: [...], avisos: [...]}` |
| `ler_mensagem(mensagem, pasta="entrada")` | `readOnly=False, destructive=False, idempotent=True` (**marca como lida**) | `{id, assunto, texto, data, data_original, remetente, unidade, destinatario, aviso, anexos, pasta, estava_nao_lida}` |
| `buscar_destinatarios(nome, limite=10)` | somente leitura | `{consulta, total, destinatarios: [{ref, nome, vinculo}], avisos}` |
| `perfil_usuario(ref_ou_nome, atualizar=False)` | somente leitura | `{nome, vinculo, departamento, formacao, curso, tem_foto, pagina_publica, ref, encontrado, turmas_em_comum, tipo?, descricao?, lattes?}` |
| `enviar_mensagem(destinatarios, assunto, texto, enviar_copia_email=True, confirmar=False, token_confirmacao=None)` | `ESCRITA` | sem `confirmar`: `{enviado: false, previa, aviso}`; com: `{enviado, confirmado_pelo_sigaa, conferido_na_caixa_de_saida, mensagens, previa}` |

Item da lista: `id` (o `idMensagem` do SIGAA, estável; serve para `ler_mensagem`), `assunto`
(o SIGAA corta assuntos longos em ~50 caracteres + "..."; nesse caso `assunto_completo=false`
e o "..." é removido), `remetente` (pasta entrada) ou `destinatario` (pasta saída), `data`
(ISO `aaaa-mm-ddThh:mm`), `data_original` (`dd/mm/aaaa hh:mm`), `lida`, `anexo`.

Limites: no máximo **50** mensagens (`LIMITE_MENSAGENS`) e **5** páginas da lista
(`LIMITE_PAGINAS`) por consulta; o SIGAA mostra **20 mensagens por página**. Se sobrar, `avisos`
diz "Mostrando N mensagens das primeiras P página(s) de T; as mais antigas não foram
listadas.". Pastas aceitas: `entrada` (padrão) e `saida` (também "enviadas"); a Lixeira não é
exposta. Excluir, responder e encaminhar **não** são implementados.

## Origem do mapeamento

Levantamento em 15/12/2026 (SIGAA UNIR v4.19), conta de estudante: entrada com 6 mensagens
(1 página), saída com 38 (2 páginas, o que validou a paginação ao vivo). No real foi aberta
**apenas uma mensagem já lida**; nenhuma não lida foi aberta (contagem de não lidas
inalterada antes/depois). O formulário de envio foi aberto, a busca de sugestões e o
"Adicionar Destinatário" foram exercitados ao vivo, mas **o botão "Enviar" nunca foi clicado**:
o envio só foi testado no `FakeSigaa`. O primeiro envio real fica para o orquestrador, com
autorização do usuário.

## Caminho

`GET /sigaa/abrirCaixaPostal.jsf` (ícone de envelope do portal) redireciona para
`/cxpostal/caixa_postal.jsf`, **outra aplicação** que reaproveita a sessão do SIGAA (sem novo
login). Não é preciso passar pelo portal se a sessão já existe: o módulo tenta o GET direto e
só abre o portal (que faz login) se a resposta não for a caixa.

**A Caixa Postal guarda na sessão a última pasta, página e tela** (lista, mensagem aberta ou
formulário de envio). Um novo GET volta onde parou: na Caixa de Saída, na página 2 ou no
formulário. Por isso o módulo sempre confere a pasta (`caption`) e a página (`select`) e,
se estiver numa mensagem/formulário, clica em "Caixa de Entrada" (`a[title="Caixa de
Entrada"]`, presente em todas as telas).

## Lista: `/cxpostal/caixa_postal.jsf`

- `form#form` (`action=/cxpostal/caixa_postal.jsf`), `div#mailbox`.
- `div#pastas li > a` com `title`: "Caixa de Entrada" (`form:cxEntrada`), "Caixa de Saída"
  (`form:cxSaida`), "Lixeira", "Enviar Mensagem" (`form:cmdMsg`), todos `jsfcljs`;
  "Remover Mensagem" (A4J, com `confirm`) e `select#form:selectOpMarcarMsg` ("Marcar como
  lida/não lida", A4J no `onchange`) **nunca são usados**. O `select` vai com o valor padrão
  (`8`, "-- Marcar Mensagem --") nas submissões, como faria o navegador.
- `div#mensagens caption`: "Caixa de Entrada" / "Caixa de Saída" (identifica a pasta).
- `table.rich-table#form:itens`, cabeçalho `Todos | Assunto | Remetente | Anexo | Data`
  (na saída, `Destinatário`). Linhas `tr.rich-table-row` (`linhaPar`/`linhaImpar`):
  - Assunto: `a#form:itens:N:verMsg` com `img alt="Lida"`/`"Não Lida"` (envelope aberto/fechado)
    + link do assunto (`tituloResumido` se lida, `msgResumido` em negrito se não lida). Todo
    link da linha é `jsfcljs` com `idMensagem`.
  - Remetente/Destinatário: `span#form:itens:N:panelRemetente` = `<span>LOGIN</span> /
    <span>UNIDADE (código)</span>`. O LOGIN é numérico de 11 dígitos (provavelmente CPF) e
    **não é devolvido**; `remetente` é a unidade/setor (ex.: `PROGRAD (11.01)`). O nome da
    pessoa só aparece ao abrir a mensagem.
  - Anexo: `img[title="Mensagem com arquivo anexado"]` dentro do link.
  - Data: `dd/mm/aaaa hh:mm`.
- Paginação: `select#form:SelectOneMenuPaginacao` (`option value="0"` = "Pag. 1",
  `onchange="submit()"`); trocar de página = POST do formulário inteiro com o novo valor.
  `span#form:contador` + "Registro(s) Encontrado(s)" = total da pasta.
- Mensagens do sistema: `#painel-erros ul.warning` (o aviso de reinício às 22:00 é descartado).

## Mensagem: `/cxpostal/ver_mensagem.jsf`

Aberta pelo `jsfcljs` do assunto (`idMensagem`). **Abrir marca como lida.**

- `table.lerMsg` (`caption` "Mensagem"); rótulos em `thead strong`: "Assunto:",
  "Remetente:" (`NNNN - NOME`; o número é removido), "Unidade:", "Destinatário:" (idem),
  "Data/Hora:". Uma linha "Anexo" não apareceu na mensagem aberta; o parser aceita qualquer
  rótulo que comece com "Anexo" e devolve os textos dos links (modelado, não validado).
- `tbody b`: aviso do sistema (ex.: "mensagem automática... não responda") → campo `aviso`.
- Corpo: `div#mensagem > span[style*=pre-wrap]` (texto com quebras de linha preservadas).
- `table.opcoesMensagem`: Responder, Encaminhar, Imprimir, Remover (não usados).
- `div#pastas`: Caixa de Entrada/Saída/Lixeira, Anterior, Próxima.

`ler_mensagem(mensagem)`: `mensagem` = `id` exato ou trecho do assunto (sem acento/caixa/
pontuação; um assunto completo também casa com o assunto cortado da lista). Percorre até 5
páginas. Mais de um resultado → `{erro, candidatas: [...]}` **sem abrir nada**. Depois de ler,
o cache de `listar_mensagens` é invalidado (o estado "lida" mudou).

## Enviar Mensagem: `/cxpostal/envia_mensagem.jsf`

Aberto pelo link `title="Enviar Mensagem"` da lista. `form#form`
`enctype="multipart/form-data"`:

| Campo | Observação |
|---|---|
| `form:usuarioAuto` (text) | "Para:" com suggestionbox RichFaces 3.3.3 `form:suggestion` (`minChars` 3) |
| `form:suggestion_selection` (hidden) | índice da sugestão escolhida |
| `a#form:addDestinatario` | "Adicionar Destinatário" (A4J) → atualiza `span#form:tabDestinatarios` |
| `form:assunto` (text) | |
| `form:texto` (textarea) | por trás do TinyMCE: o corpo é **HTML** (o módulo escapa e gera `<p>`/`<br />`) |
| `form:nome`, `form:arquivo2` (file), "Anexar Arquivo" | anexos (não implementados) |
| `form:confLeitura` (checkbox, `title=confirmaResposta`) | "Desejo receber por e-mail uma confirmação da leitura" (não marcado) |
| `form:enviarEmail` (checkbox, marcado) | "Desejo enviar esta mensagem com cópia para o e-mail do usuário" → `enviar_copia_email` |
| submit `form:btnBotaoCancelar` **value="Enviar"** | o nome engana: é o botão Enviar. O módulo acha o botão pelo `value` |
| submit `form:btnBotaoVoltar` value="Cancelar" | `confirm(...)`; não usado |

### Sugestões (A4J)

Script de inicialização: `new RichFaces.Suggestion('form','form:usuarioAuto','form:suggestion',
{..., 'onselect': A4J.AJAX.Submit(... 'parameters':{'form:suggestion:j_id_jsp_..._12': ...}),
'parameters':{'form:suggestion':'form:suggestion','ajaxSingle':'form:suggestion'},
'containerId':'j_id_jsp_..._0'})`. O módulo lê `containerId` e o parâmetro do `onselect`
desse script (ids `j_id_jsp_*` nunca ficam fixos).

POST (urlencoded) para o `action`: campos do form + ViewState + `AJAXREQUEST=<containerId>`,
`AJAX:EVENTS_COUNT=1`, `form:usuarioAuto=<texto>`, `inputvalue=<texto>`,
`form:suggestion=form:suggestion`, `ajaxSingle=form:suggestion`. Resposta `text/xml` (XHTML) com
`table#form:suggestion:suggest` e linhas `tr.richfaces_suggestionEntry`: `td` oculto + `td`
visível, ambos `NOME COMPLETO (login)`. O login é numérico de 11 dígitos (CPF) ou um login
textual antigo; **nunca é devolvido**: o módulo gera `ref` = HMAC-SHA256 (chave aleatória por
processo) do login, 10 hex, guardada só em memória por 1 hora.

Comportamento observado: a busca casa com o início do nome **e** com trechos do meio
("silva" → 45 pessoas; "jose" → 336, todas devolvidas de uma vez). Há homônimos (mesmo nome,
logins diferentes). Segundo teste do orquestrador no navegador, nomes compostos às vezes
trazem só uma pessoa, e respostas sobrepostas podem trazer a lista da consulta anterior. Por
isso o módulo: (1) com nome composto e ≤ 1 resultado, consulta também o último termo e filtra
por todos os termos; (2) confere que as sugestões contêm o texto buscado e repete uma vez se
não contiverem; (3) avisa para refinar quando vem 1 resultado ou há homônimos. Acentos são
indiferentes.

### Seleção, adição e envio

1. Seleção (como o clique na sugestão): POST A4J com `form:usuarioAuto=<NOME (login)>`,
   `form:suggestion_selection=<índice na última lista>` e o parâmetro do `onselect`. Resposta
   vazia (`Ajax-Update-Ids` vazio).
2. Adição: POST A4J com `form:addDestinatario=form:addDestinatario` (+ os mesmos campos).
   Resposta atualiza `form:usuarioAuto` (limpo), `form:suggestion` e `span#form:tabDestinatarios`
   com uma linha por destinatário (`<td>NOME (login)</td>` + link "Remover Destinatário"
   `form:tabDestRem` com `idDestRem`). O módulo confere que o valor entrou na lista. Os passos
   1 e 2 foram validados ao vivo (sem enviar).
3. Envio (**só no FakeSigaa**): POST **multipart** (campo de arquivo vazio, como o navegador)
   com os campos do form, `form:assunto`, `form:texto` (HTML), `form:enviarEmail=on` (ou
   ausente), `form:usuarioAuto` vazio e `form:btnBotaoCancelar=Enviar`.
   Resultado interpretado por `ul.erros` (recusa) ou mensagem com "sucesso"/"enviada"
   (`ul.info`); como a resposta real ainda não é conhecida, o módulo também confere se o
   assunto aparece entre as 5 primeiras da **Caixa de Saída** (`conferido_na_caixa_de_saida`).

`enviar_mensagem` sem `confirmar=true` só resolve os destinatários (refs: nenhuma requisição;
nomes: busca de sugestões) e devolve a prévia. Nome ambíguo → erro com as opções e refs.

## Perfil: Turma > Participantes (`/sigaa/ava/participantes.jsf`)

O SIGAA não tem página de perfil de terceiros fora das turmas. `perfil_usuario` abre
**Participantes** de cada turma atual (2 requisições por turma, cache de 1 hora) e casa a
pessoa pelo login (de `ref`) ou pelo nome.

- `table.participantes`, uma célula `td[valign=top]` por pessoa, precedida da foto
  (`/shared/verFoto?...` = tem foto; `/sigaa/img/no_picture.png` = não tem) e seguida do link
  "Enviar Mensagem" `onclick="Mensagem.show(1, '<login>', ...)"` (o mesmo login das sugestões).
- Docente: `strong > a[href^="/sigaa/public/RedirectDocente?login=..."]` (página pública; a URL
  tem o login e **não é devolvida**, só `pagina_publica=true`), "Departamento:", "Formação:".
- Discente: nome em `strong`, "Curso:", "Matrícula:" (**não devolvida**) e o ícone
  `a[title="Visualizar Perfil"]` com `A4J.AJAX.Submit('<form>', event, {'parameters':
  {'idPessoa': N, '<id do link>': ...}, 'containerId': '...'})`.
- Modal "Perfil do Discente" (POST A4J para `/sigaa/ava/participantes.jsf`, mesmo esquema do
  suggestionbox, via `a4j_submission`): resposta com `span#basePanelPerfil`. Rótulos vistos:
  título `h1` (tipo, ex.: "Aluno de Graduação"), **Curso:**, **Matrícula:**, seção `h1`
  "Perfil" com **Descrição:** e **Lattes:**. Devolvidos: `tipo`, `descricao`, `lattes`
  (matrícula nunca). Abrir o modal custa mais 3 requisições (reabre a turma e Participantes).

Pessoa fora das turmas atuais → `encontrado=false` com aviso. `vinculo` em
`buscar_destinatarios`/prévia só é preenchido para quem já foi visto nos participantes
(sem requisições extras).

## Privacidade

Nenhuma ferramenta devolve login/CPF, matrícula, e-mail ou URL com login de terceiros. Os
testes de integração verificam que os logins fictícios não aparecem no JSON de retorno; os
e2e verificam que não há sequência de 11 dígitos.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
