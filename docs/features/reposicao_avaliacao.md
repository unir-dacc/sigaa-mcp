# Feature: reposicao_avaliacao

Módulo: `src/sigaa_mcp/features/reposicao_avaliacao.py`. Mapeado em **16/12/2026** no SIGAA da
UNIR v4.19.16 (portal do discente beta), com uma conta de graduação que tinha **uma avaliação
elegível**; o envio foi modelado pelos JSPs/MBean públicos do SIGAA
(`graduacao/solicitacao_reposicao_prova/*.jsp`, `SolicitacaoReposicaoAvaliacaoMBean`). Nenhum
dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `avaliacoes_para_reposicao(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Reposição de Avaliação > Solicitar Reposição de Avaliação | 2 |
| `solicitar_reposicao_avaliacao(turma, avaliacao, justificativa, arquivo=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem + ícone "Selecionar Avaliação" + "Confirmar" | 3 (prévia); +1 POST multipart (+2 se precisar abrir a lista para conferir) |

Cache: `reposicao:avaliacoes` (consulta). Depois do envio são invalidados `reposicao:` e
`solicitacoes:` (cache de `andamento_solicitacoes`).

## Páginas

1. **Lista** (`/sigaa/graduacao/solicitacao_reposicao_prova/lista_turmas.jsf`, h2 "Portal do
   Discente > Reposição de Avaliação > Solicitar de Reposição de Avaliação"): `form` com
   `table.listagem` externa (cabeçalho `thead td`: Disciplina | Turma | Docente(s)); cada turma
   é um `tr` com "CÓDIGO - Nome" | turma | docentes, seguido de `table.listagem` aninhadas: uma
   com o cabeçalho (`th` Avaliação | Data | Hora) e uma por avaliação (`tr.linhaPar/Impar`) com
   o link-ícone `a[title="Selecionar Avaliação"]` (`avancar.gif`, `jsfcljs` com
   `idAvaliacao`).
   - Sem avaliação no prazo, o MBean (`iniciar`) devolve erro e o SIGAA **volta ao portal** com
     "Não existe nenhuma Avaliação disponível para Reposição, ou está fora do prazo para
     solicitar reposição!" (lido por `extract_messages`).
2. **Formulário** (`form#form`, `enctype=multipart/form-data`, action `.../form.jsf`, h2 "... >
   Selecionar Turma"): `table.visualizacao` (Turma, Docente(s), Avaliação, Data/Hora),
   `textarea#form:justificativa` (obrigatória, `th.obrigatorio`), `input[type=file]#form:anexo`
   (opcional; ajuda `div.popUp` "(Tamanho máximo: 5 MB)", parâmetro do SIGAA, padrão 5 MB) e
   os botões "Confirmar" / "<< Selecionar Outra Turma" / "Cancelar".
   - `iniciarSolicitacao` recusa no período de férias ("Não pode solicitar Reposição de
     Avaliação no Período de Férias") e se já houver solicitação ativa para a avaliação.
3. **Envio** ("Confirmar" → `beforeCadastrar` → `cadastrar`): grava, envia e-mail ao(s)
   docente(s) e redireciona para "Exibir Solicitações" com "Sua solicitação foi cadastrada com
   sucesso. Foi enviado um e-mail para o(s) Docente(s)..." e o aviso "ATENÇÃO! Esta Solicitação
   não garante a Reposição da Avaliação...". Erros: "Já existe uma solicitação ativa...",
   "O arquivo deve ter tamanho menor ou igual a N MB.", justificativa obrigatória.

Abrir a lista (`iniciar`) e o formulário (`iniciarSolicitacao`) só consultam (o MBean apenas
prepara o comando na sessão): o e2e e a prévia abrem os dois com segurança.

## Escrita

- Arquivo (opcional) validado por `uploads.preparar_upload` antes de acessar o SIGAA.
- Prévia: código/disciplina/turma/docentes, avaliação, data ISO, hora, `dados_no_formulario`,
  justificativa, arquivo (nome, caminho, tamanho, SHA-256), tamanho máximo do anexo.
- Problemas (sem token): justificativa vazia, arquivo vazio ou maior que o limite, formulário
  sem campo de justificativa/anexo ou sem "Confirmar", **campos visíveis desconhecidos** (o
  envio é recusado e eles são listados).
- Token amarrado a turma, `idAvaliacao`, justificativa, caminho e SHA-256 do arquivo.
- Execução: um POST multipart com os campos do formulário, a justificativa, o botão
  "Confirmar" e o arquivo (sem arquivo, a parte do arquivo não é enviada). Resultado por
  `resultado_operacao`; conferência na lista "Exibir Solicitações" (a resposta do redirect ou,
  se não for a lista, o menu): linha com a mesma avaliação e data (`verificado_na_lista`,
  `solicitacao` sem colunas pessoais). Timeout no POST → `resultado_incerto`.

## Sem validação real

- O "Confirmar" nunca foi clicado no SIGAA real: a resposta (redirect para a lista com a
  mensagem de sucesso) e as mensagens de erro vêm do MBean público.
- A lista "Exibir Solicitações" com dados só foi modelada (vista vazia em
  `solicitacoes_academicas`).
- Lista e formulário reais foram vistos em 16/12/2026 com uma avaliação (só prévia).
