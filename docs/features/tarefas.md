# Tarefas (turma virtual)

Módulo: `src/sigaa_mcp/features/tarefas.py`. Ferramentas:

- `listar_tarefas(turma, periodo=None, atualizar=False, com_arquivo_enviado=False)`
  (somente leitura; `com_arquivo_enviado=True` abre a resposta de cada tarefa enviada e
  preenche `arquivo_enviado`: **1 requisição a mais por tarefa enviada**; cache separado)
- `baixar_envio(turma, tarefa, pasta=None, periodo=None)` (`DOWNLOAD_LOCAL`): baixa o arquivo
  que o **próprio** estudante enviou; devolve `{turma, tarefa, arquivo, caminho, tamanho
  (bytes), mime, comentario, corrigida}`. Pasta padrão `SIGAA_DOWNLOAD_DIR/<código>/envios/`;
  nunca sobrescreve (`nome (1).ext`)
- `enviar_tarefa(turma, tarefa, arquivo, comentario=None, confirmar=False, token_confirmacao=None)` (**escrita**;
  sem `confirmar=True` só devolve uma prévia)

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR. Ids `j_id_jsp_*` abaixo são só exemplos:
mudam por versão/página e **nunca** são fixados no código.

## Caminho

Portal do discente → turma (link com `frontEndIdTurma`) → menu lateral *Atividades >
Tarefas* (`formMenu`, link cujo texto é `Tarefas`). A resposta vem de
`/sigaa/ava/TarefaTurma/listar.jsf`.

## Lista de tarefas

- Formulário `form#j_id_jsp_…_295` (`action=/sigaa/ava/TarefaTurma/listar.jsf`,
  urlencoded) com `<fieldset><legend>Tarefas</legend>`.
- Legenda de ícones em `div.infoAltRem`: `enviar_tarefa.png` (Enviar Tarefa), `note.png`
  (Visualizar Tarefa Enviada/Corrigida), `accept.png` (Tarefa Corrigida).
- Dois blocos, cada um `fieldset > legend` (`Tarefas Individuais`, `Tarefas Em Grupo`) com uma
  `table.listing`. Cabeçalho (`thead th`, lido dinamicamente): *(ícone)*, `Título`,
  `Período de Entrega`, `Possui Nota`, `Envios`, *(ícone)*, *(ícone)*.
- Cada tarefa ocupa **duas** linhas `tr.even|odd`:
  1. principal: células com `rowspan="2"` (exceto o título, `td.first` em negrito):
     - 1ª célula `td.icon`: `img[src*=accept.png]` quando corrigida;
     - período: `de dd/mm/aaaa às HHhMM a dd/mm/aaaa às HHhMM` (horário de Rondônia, UTC-4);
     - `Possui Nota`: `Sim`/`Não`; `Envios`: número;
     - `a[title="Enviar tarefa"]` (jsfcljs com `{'<form>:j_id…_297…': …, 'id': '<id da tarefa>'}`)
       aparece **mesmo fora do prazo**;
     - `a[title="Visualizar Tarefa Enviada/Corrigida"]` só quando já há resposta enviada.
  2. descrição: `td.first` com o enunciado em HTML e anexos do professor
     (`a[href^="/sigaa/verProducao?idArquivo=…"]`, texto "Baixar arquivo").
- Sem tarefas: `p.empty-listing` "Nenhum item foi encontrado".
- "Aberta" é calculado pelo período; o SIGAA confirma ao abrir o envio (ver abaixo).

## Visualizar resposta enviada

Clique em `Visualizar Tarefa Enviada/Corrigida` (POST no form da lista, parâmetros
`{'<form>:j_id…_300[j_id_N]': …, 'id': '<id da tarefa>'}`; o sufixo `j_id_N` é o índice da
linha) → resposta servida em `/sigaa/ava/TarefaTurma/listar.jsf`:
`fieldset > legend "Resposta enviada"`, `ul.form > li` com `label` + `div.campo`
(`Enviada Por` só em tarefas em grupo, `Arquivo`, `Comentários`). Texto da página:
"Se a tarefa estiver marcada como corrigida, os comentários do professor poderão ser
visualizados nesta tela". Não havia tarefa corrigida na conta usada; o parser lê todos os pares
rótulo/valor e procura rótulos com "Nota" e "Professor/Correção/Parecer". `listar_tarefas` só
abre essa tela para tarefas corrigidas (poucas requisições).

### Baixar os anexos do professor (`baixar_anexo_tarefa`)

`baixar_anexo_tarefa(turma, tarefa, indice_anexo=0, pasta=None, periodo=None)` (`DOWNLOAD_LOCAL`).
Os anexos da descrição da tarefa (os mesmos de `listar_tarefas` → `anexos`) são links GET
`/sigaa/verProducao?idArquivo=...&key=...` que **só funcionam na sessão autenticada** (fora
dela o SIGAA responde 302 para a tela de login, mesmo com `key`). A ferramenta reabre a
lista de Tarefas na sessão do servidor e baixa o anexo pedido (`indice_anexo=null` baixa
todos) para `SIGAA_DOWNLOAD_DIR/<código>/tarefas/`, sem sobrescrever; o nome vem do
`Content-Disposition` (o texto do link costuma ser só "Baixar arquivo"). Validado no SIGAA real
em 16/12/2026 (enunciados em PDF das atividades de uma turma). Origem: relato de uso real em
que o enunciado ("As questões estão descritas no arquivo em anexo") não podia ser lido.

### Baixar o arquivo enviado (`baixar_envio`)

Mapeado em 15/12/2026 (tarefa individual enviada). O campo `Arquivo` tem um link GET (não
JSF):

```html
<a href="/sigaa/verProducao?idProducao=<n>&amp;key=<hash>" title="Baixar Arquivo Enviado">
  <img alt="Baixar Arquivo Enviado" src="/sigaa/ava/img/page_white_put.png"/> nome.pdf</a>
```

O texto do link é o nome do arquivo enviado. `parse_envio` acha o link pelo `title` do ícone
(`jsf.find_link_por_titulo`, com fallback para o `a[href*=verProducao]` do campo `Arquivo`) e
lê `Comentários` (o comentário que o estudante enviou; vazio = `None`). O download é um GET
(`Navegador.get`, timeout 120 s) que devolve o arquivo (`application/pdf` no caso testado);
se vier uma página HTML sem `attachment`, a ferramenta devolve erro com as mensagens dela.

Fluxo: turma → Tarefas → linha da tarefa (só linhas internas, `jsf.linhas_internas` via
`_iter_tarefas`: um bug anterior abriu o "Visualizar" da tarefa errada por causa das tabelas
aninhadas) → `Visualizar Tarefa Enviada/Corrigida` → GET do link. Tarefa sem esse ícone → erro
listando as tarefas com envio. `listar_tarefas(com_arquivo_enviado=True)` reabre a tela de
cada tarefa enviada a partir da mesma página da lista (ViewState antigo, aceito pelo SIGAA:
validado no e2e com 4 tarefas, cada uma com o próprio arquivo).

## Formulário de envio ("Responder tarefa")

Clique em `Enviar tarefa` (POST no formulário da lista):

- **Fora do prazo**: volta à lista com `#painel-erros ul.erros li`:
  "Esta tarefa só estará disponível no período de dd/mm/aaaa às 0h0 até dd/mm/aaaa às 23h59."
- **Dentro do prazo**: página `/sigaa/ava/TarefaTurma/enviarTarefa.jsf` com
  `form#j_id_jsp_…_295`, `method=post`, **`enctype="multipart/form-data"`**,
  `action=/sigaa/ava/TarefaTurma/enviarTarefa.jsf`, contendo `fieldset.responderTarefa`
  (legend "Responder tarefa"):

| Campo | Tipo | Observação |
|---|---|---|
| `<form>` | hidden | nome do form = valor |
| `<form>:j_id…_296` | hidden | id da tarefa |
| `<form>:j_id…_297` / `_298` | hidden | `true` / `false` |
| `<form>:j_id…_299` / `_300` / `_301` | hidden | título, descrição (HTML), data final |
| `<form>:idArquivo` | file | obrigatório; dica `span.descricao-campo`: "Tamanho máximo: 10 MB" |
| `<form>:idComentarios` | textarea | "Comentários que podem ser visualizados pelo professor" (TinyMCE) |
| `<form>:idEnviar` | submit `Enviar` | precisa ir no POST para disparar a ação |
| `<form>:idCancelar` | submit `Cancelar` | não enviar |
| `javax.faces.ViewState` | hidden | |

  Também exibe `ul.form` com Nome da Tarefa, Descrição, Grupo (tarefas em grupo), Arquivo do
  Professor e Período ("Inicia em … e finaliza em …"). Não há indicação de extensões
  permitidas; o formulário **não** mostra o envio anterior (isso vem da lista).
- A página contém outro form multipart (`parecerpdf`, CAENE); o parser escolhe o form que tem
  o `input[type=file]` dentro de `fieldset.responderTarefa`.

## Envio (implementado, **não exercitado no SIGAA real**)

POST multipart para o `action` do form com todos os campos acima (via `jsf.form_fields`),
o comentário, `idEnviar=Enviar` e o arquivo em `idArquivo`. Por segurança o envio nunca foi
executado no SIGAA real, então as mensagens de retorno são presumidas:

- sucesso: mensagem em `ul.info` contendo "sucesso" → `confirmado_pelo_sigaa: true`;
- erro: `ul.erros li` (ex.: campo obrigatório, prazo) → `{"erro": ...}`;
- nenhuma das duas: `enviado: true`, `confirmado_pelo_sigaa: null` e aviso para conferir com
  `listar_tarefas(atualizar=true)`.

**Envio real validado em 15/12/2026** (autorizado pelo usuário, tarefa individual aberta e já
enviada antes): o POST multipart retornou "Operação realizada com sucesso!" e
`confirmado_pelo_sigaa: true`.

**Reenvio dentro do prazo SUBSTITUI a resposta anterior** (confirmado no mesmo teste): o ícone
"Enviar tarefa" continua disponível após o envio; após reenviar, a tela "Visualizar Tarefa
Enviada/Corrigida" mostra apenas o arquivo novo (`Arquivo: <nome>`). Não existe opção de
cancelar/excluir um envio (nem na lista nem na tela de visualização): após o prazo, só o
professor pode intervir.

Atenção ao conferir: a lista tem tabelas aninhadas (`table#tarefas` envolve tudo); para achar o
link "Visualizar" de uma tarefa use só as linhas mais internas (`jsf.linhas_internas`: `tr` sem
`tr` dentro), como `_iter_tarefas` faz. Links-ícone por `jsf.find_link_por_titulo`. A
coluna "Envios" não é o número de envios do aluno (provavelmente total de envios da turma).

## Mensagens gerais

Avisos do sistema (ex.: reinício programado) aparecem em `#painel-erros ul.warning li` em
todas as páginas; o `extract_messages` do núcleo os descarta. O envio usa o padrão
`app.acao_escrita` (prévia + `confirmar` + `token_confirmacao`, amarrado à tarefa, ao caminho e ao SHA-256 do arquivo) e `parsers.resultado_operacao`. O arquivo passa por `uploads.preparar_upload` antes de qualquer acesso ao SIGAA.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
