# Feature: dossie

Módulo: `src/sigaa_mcp/features/dossie.py` (utilitários comuns em `features/_outros.py`).
Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do discente (beta), conta de
graduação com **um** documento no dossiê. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `documentos_dossie(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Dossiê Eletrônico do Aluno | 2 (portal + clique) |
| `baixar_documento_dossie(documento, pasta=None)` | `DOWNLOAD_LOCAL` | idem + ícone "Visualizar Arquivo" | 3 |

Cache: `dossie:lista`. O download não usa cache e salva em `pasta` ou
`SIGAA_DOWNLOAD_DIR/dossie/` com `downloads.salvar_sem_sobrescrever` (`nome (1).ext`...).

## Página

- Menu: `a#form:dossie_eletronico_do_aluno` ("Dossiê Eletrônico do Aluno", `jsfcljs` no
  `form#form` do portal; localizado pelo texto).
- Resposta: `/sigaa/ensino/discente/lista_documentos.jsf`, h2 "Portal do Discente > Dossiê
  Eletrônico do Aluno", `form` **multipart** (nunca enviado), legenda `div.infoAltRem`
  "Visualizar Arquivo".
- `table.listagem` caption "Documentos Digitalizados do Discente"; `thead` com **`td`** (não
  `th`): Documento | Tipo | (ícone). Linhas de agrupamento `td.subFormulario[colspan=3]`
  (ex.: "Dossiê Eletrônico") → campo `categoria`. Linhas `linhaPar`/`linhaImpar`: 1ª célula
  com `img` do tipo de arquivo + nome do arquivo; 2ª o tipo (ex.: "Não Informado").
- Ícone: `<a href="/sigaa/verArquivo?idArquivo=N&key=HEX" target="_blank"
  title="Visualizar Arquivo">` (GET, sem `jsfcljs`). A URL tem uma **chave de acesso**: é
  usada só para baixar e nunca devolvida.
- O arquivo vem como PDF; se o SIGAA devolver HTML (sem `attachment`), vira erro com as
  mensagens da página.

## Retorno

`documentos_dossie`: `{"total", "documentos": [{documento, tipo, categoria, data, descricao,
tem_arquivo}], "mensagens", "observacao"}`. A página real **não tem data nem descrição**:
esses campos ficam `None` (são preenchidos só se aparecer uma coluna "Data"/"Descrição").
O nome do documento é o nome do arquivo enviado (pode conter o nome do próprio estudante).

`baixar_documento_dossie`: `{"documento", "caminho", "tamanho", "mime"}`. `documento` aceita
nome exato, posição ("1") ou trecho único (sem acentos/caixa); ambiguidade vira erro com as
opções.

## Sem validação real

- Dossiê vazio (só visto com 1 documento): o parser aceita a linha única com `colspan` ou o
  retorno ao portal com "Ops!" como mensagem; página sem tabela nem mensagem = erro de
  layout.
- Colunas extras (data, descrição) e outros grupos além de "Dossiê Eletrônico".
