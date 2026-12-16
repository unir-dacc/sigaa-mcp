# Feature: validacao_diploma

Módulo: `src/sigaa_mcp/features/validacao_diploma.py`. Mapeado em **16/12/2026** no SIGAA da
UNIR v4.19.16 (portal do discente beta), com uma conta de graduação **sem solicitações
anteriores** (o formulário abre direto); o resto foi modelado pelos JSPs/MBean públicos
(`diplomas/documentos_diploma/*.jsp`, `DocumentoDiplomaDiscenteMBean`). Nenhum dado pessoal
registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `documentos_validacao_diploma(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Solicitar Validação de Documentos para Registro de Diploma | 2 |
| `solicitar_validacao_documentos(documentos, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem (+ "Cadastrar Nova Solicitação" se houver lista) | 2-3 (prévia); +1 POST por arquivo + "Submeter" + 2 para conferir |

`documentos`: `{tipo do documento: caminho do PDF}`; o tipo é o rótulo do SIGAA, um trecho
único dele ou o número da linha (1, 2...). Cache `validacao_diploma:documentos`.

## Páginas

- **Formulário** (sem solicitação anterior; `iniciarSolicitacao` → `preCadastrar`): h2 "Portal
  do Discente > Documentos para Registro de Diploma", `div.descricaoOperacao` com a lista
  (`ul > li`) dos documentos obrigatórios e "Os documentos devem ser enviados ... em formato
  PDF", `table.visualizacao` com Matrícula/Nome/CPF/Curso (**ignorada**), `form`
  multipart (`action=/sigaa/diplomas/documentos_diploma/form_solicitacao_discente.jsf`) com uma
  linha por documento em `table.subFormulario`: `th.obrigatorio > label` + `input[type=file]`
  (`onchange="submit();"`, name `<form>:<repeat>:<i>:<campo>`). Depois do upload a linha mostra
  o nome do arquivo (link `jsfcljs`) e "Alterar Arquivo" (A4J). Botões "Submeter",
  "<< Voltar", "Cancelar". Em 16/12/2026 a UNIR exigia só "Documento de Identificação
  (identidade, habilitação, etc.)".
- **Lista** (com solicitações anteriores): h2 "... > Solicitações de Validação de Documentos
  para Registro de Diploma", link "Cadastrar Nova Solicitação" (`preCadastrar`) e
  `table.listagem` caption "Solicitações Encontradas" (Data da Solicitação "dd/mm/aaaa às
  HH:mm" | Situação: Solicitada, Validada, Negada, Cancelada | ícones Visualizar/Cancelar).
- `preCadastrar` recusa se já houver uma "Solicitada" ("Você já possui uma solicitação de
  validação de documentos aguardando validação.") e avisa se já houver documentos validados.
- "Submeter" (`cadastrar`) grava e redireciona ao portal com "Operação realizada com
  sucesso!".

Abrir a página, a lista e "Cadastrar Nova Solicitação" não gravam nada. Cada upload do
`onchange` só guarda o arquivo na sessão (`gerarLink`); **só o "Submeter" grava**.

## Escrita

- Cada arquivo passa por `uploads.preparar_upload` antes de acessar o SIGAA.
- Prévia: documentos (tipo, arquivo, caminho, tamanho, SHA-256), documentos obrigatórios,
  formato exigido, solicitações anteriores; `avisos` se já houver documentos validados.
- Problemas (sem token): tipo desconhecido/ambíguo/repetido (listando os tipos do
  formulário), obrigatório faltando, arquivo vazio, arquivo que não é PDF (extensão `.pdf` e
  conteúdo `%PDF`), **campos visíveis desconhecidos**; solicitação "Solicitada" pendente vira
  erro.
- Token amarrado a {tipo: [caminho, SHA-256]}.
- Execução (como o navegador): um POST multipart por arquivo (campos do formulário + aquele
  arquivo, sem botão); qualquer falha nessa fase (HTTP, erro do SIGAA, arquivo que não ficou
  anexado) vira erro "nada foi solicitado" (o "Submeter" não foi clicado). Antes do "Submeter",
  a página é conferida de novo: campos desconhecidos ou obrigatório sem arquivo → erro sem
  enviar. Depois, POST multipart com o botão "Submeter", resultado por `resultado_operacao` e
  conferência na lista (uma solicitação "Solicitada"). Timeout no "Submeter" →
  `resultado_incerto`.

## Sem validação real

- Uploads do `onchange` e "Submeter" nunca foram executados no SIGAA real: a página após cada
  upload (linha com o nome do arquivo) e a mensagem de sucesso vêm do JSP/MBean.
- A lista "Solicitações Encontradas" com dados só foi modelada (a conta não tinha
  solicitações).
- Campos de arquivo vazios não são enviados (o navegador os envia com `filename=""`; o httpx
  não permite nome vazio). O SIGAA trata os dois casos como "nenhum arquivo".
