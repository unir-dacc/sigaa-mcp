# Feature: comprovantes_solicitacoes

Módulo: `src/sigaa_mcp/features/comprovantes_solicitacoes.py`. Mapeado em **15/12/2026** no
SIGAA da UNIR (portal do discente beta), conta de graduação **sem nenhuma solicitação** de
turma específica, de férias ou de pós-graduação: as três páginas foram vistas **só no estado
vazio**. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `comprovante_solicitacoes_turmas(tipo="especifica", atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Solicitar Turmas Específicas / Solicitações de Turma de Férias > Emitir Comprovante de Solicitações | 2 |
| `comprovante_solicitacao_pos_graduacao(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Solicitar Matrícula em Turma de Pós-graduação > Ver Comprovante de Solicitação de Matrícula | 2 |
| `baixar_comprovante_solicitacoes(tipo, pasta=None)` | `DOWNLOAD_LOCAL` | os mesmos itens; salva em `$SIGAA_DOWNLOAD_DIR/solicitacoes` | 2 |

Somente leitura: um GET do portal e um clique `jsfcljs`; nenhum formulário é enviado (o e2e
usa `proibir_envio`). Cache `comprovantes_solicitacoes:<tipo>`.

## ⛔ Nunca clicar

Nos mesmos submenus: "Solicitar Turma Específica", "Solicitar Turma de Férias", "Solicitar
Matrícula", "Visualizar Solicitações Enviadas" (consulta do módulo `solicitacoes_academicas`) e
"Realizar Matrícula ...". O módulo só conhece os três links abaixo e, antes de clicar,
confere o texto do link encontrado: tem de começar com "Emitir Comprovante"/"Ver Comprovante"
e não conter solicitar/realizar/cancelar/excluir/remover/confirmar (`conferir_link`).

As solicitações em si (turma específica, de férias e de pós-graduação) existem desde
16/12/2026 como **escritas com prévia + confirmação** em outro módulo (`solicitar_turma`,
`cancelar_solicitacao_turma`: [solicitar_turmas.md](solicitar_turmas.md)); este módulo de
consulta continua sem clicar nesses itens.

## Menu

Submenus `<li><a href="#">Seção</a><ul>...</ul></li>` do menu Ensino. "Emitir Comprovante de
Solicitações" aparece **duas vezes**: o link é escolhido dentro do `li` da seção
(`_consultas_portal.link_na_secao`).

| `tipo` | Seção | Link |
|---|---|---|
| `especifica` | Solicitar Turmas Específicas | Emitir Comprovante de Solicitações |
| `ferias` | Solicitações de Turma de Férias | Emitir Comprovante de Solicitações |
| `pos_graduacao` | Solicitar Matrícula em Turma de Pós-graduação | Ver Comprovante de Solicitação de Matrícula |

`tipo` aceita variações ("Turma Específica", "férias", "pós-graduação", "pos").

## Páginas (estado vazio, real)

Todas voltam ao **portal** (`/sigaa/portais/discente/beta/discente.jsf`) com
`#painel-mensagens`:

- turma específica: `div.alert-danger` "Ops!" + `ul > li` "O Discente não possui nenhuma
  solicitação de Específica pendente.";
- turma de férias: idem, "O Discente não possui nenhuma solicitação de de Férias pendente."
  (grafia do SIGAA);
- pós-graduação: `div.alert-warning` (sem "Ops!") com `ul > li` "Você ainda não solicitou
  matrícula no semestre AAAA.P" (o `li` entra em `extract_messages`; não é aviso global).

Retorno: `solicitacoes: []`, `total: 0`, `mensagens` com o texto acima e `observacao`. O
download devolve erro com a mensagem do SIGAA e não salva nada.

## Página com dados (modelada, sem validação real)

Lida de forma genérica, supondo o layout de impressão do comprovante de matrícula
(`docs/features/matricula.md`), que o SIGAA usa nos comprovantes de solicitação:

- título: primeiro `h2/h3/h4` com "Comprovante" (número "N° ..." extraído dele); período no
  `h4` "Período AAAA.P"; emissão em `.dataAtual`;
- `table.visualizacao` do discente: só Curso/Status/Tipo (nome e matrícula descartados);
- cada `table.listagem` com cabeçalho: uma linha = uma solicitação, com todas as colunas em
  `campos` (cabeçalho dinâmico; colunas pessoais — Discente, Matrícula, Nome, CPF... —
  descartadas) e atalhos `componente`/`codigo`/`carga_horaria` ("CÓDIGO - Nome - 60h"),
  `turma`, `situacao`, `data` quando as colunas existem; linha única com `colspan` vira
  mensagem;
- grade `table.formulario` preenchida por JavaScript → `horarios` por código (mesmo parser do
  comprovante de matrícula);
- rodapé: número do documento, código de verificação, data de emissão e URL de verificação.

O download salva o HTML como página autônoma (`<meta charset>` + `<base href>`), ou o PDF se o
SIGAA mandar um anexo: `comprovante_solicitacoes_<tipo>_<período ou data>.<ext>`, sem
sobrescrever.

## Sem validação real

- As três páginas **com solicitações** (layout, colunas, título, presença da grade e do
  rodapé): conferir com `sigaa-debug` quando houver uma solicitação de turma específica/férias
  ou de matrícula em turma de pós-graduação e ajustar `tests/features/test_comprovantes_solicitacoes.py`.
- Se o comprovante com dados for PDF/anexo em vez de página de impressão (tratado, não visto).
