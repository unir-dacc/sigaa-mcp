# Feature: biblioteca_artigos

Módulo: `src/sigaa_mcp/features/biblioteca_artigos.py`. Mapeado em **15/12/2026** no SIGAA da
UNIR (portal do discente beta), com buscas reais por título, autor e palavra-chave (com e sem
resultado) e dois "Mostrar Detalhes". Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `pesquisar_artigos(termo, campo="titulo", limite=20, detalhes=True, atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Pesquisar Artigo no Acervo | 3 + até 5 detalhes |

Somente consulta: o formulário de **busca** é enviado (não grava nada) e "Mostrar Detalhes" é
um POST A4J de leitura. Cache `biblioteca:artigos:<campo>:<termo>:<limite>:<detalhes>`.

## Formulário

Menu Biblioteca > "Pesquisar Artigo no Acervo" (link `jsfcljs` do portal, texto exato) abre
`form#formBuscaInternaArtigos`, action
`/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/buscaInternaAcervoArtigos.jsf`.

`table.formulario#tableDadosPesquisa`, uma linha por campo: `td > input[type=checkbox]` +
`th` (rótulo) + `td > input[type=text]` (o `onchange` marca o checkbox):

| `campo` | Rótulo | Checkbox | Texto |
|---|---|---|---|
| `titulo` | Título: | `formBuscaInternaArtigos:checkTitulo` | `...:inputTextTituloArtigo` (máx. 300) |
| `autor` | Autor: | `...:checkAutor` | `...:inputTextAutorArtigo` |
| `palavra_chave` | Palavra-Chave: | `...:checkAssunto` | `...:inputTextPalavrasChaves` |

Também: "Ordenação:" (`select` Título=1, Autor=2, Palavras-Chave=11, Mais Recentes=7; fica o
padrão) e "Registros por página:" (`select` 25/50/100; o módulo escolhe o menor ≥ `limite`).
Botões `...:botaoPesquisar` ("Pesquisar", enviado), `...:fakeBotaoPesquisar` (desabilitado) e
`...:cmdButtonLimpar` ("Limpar", nunca enviado). Os campos são localizados pelo rótulo do `th`
(ids `j_id_jsp_*` dos `select` não são fixados).

## Resultado

Volta na mesma URL, com o formulário preenchido e, no mesmo `form`, `table.listagem` caption
"Artigos Encontrados ( 1 a 25 de N )" (o total vem do caption). Cabeçalho: Autor | Título |
Palavras-chave (lido dinamicamente). Cada artigo é um `tr.linhaPar|linhaImpar` com 3 `td` e,
**aninhado dentro dele**, outro `tr` com `td[colspan=5]` e o link "Mostrar Detalhes":
`A4J.AJAX.Submit('formBuscaInternaArtigos', event, {..., 'parameters': {'ajaxSingle': ...,
'idArtigoMostrarDetalhes': N, ...}, 'containerId': 'j_id_jsp_..._0'})`. Palavras-chave vêm num
`span` separadas por `;` ou `,` (às vezes com `.` no fim); autor e palavras-chave podem vir
vazios.

Mensagens (`#painel-mensagens`, lidas por `extract_messages`):
- sem resultado: `div.alert-danger` "Ops! Não foram encontrados resultados para a busca com
  estes parâmetros." (sem tabela);
- busca ampla: `div.alert-warning` com `ul > li` "A busca de artigos resultou em um número muito
  grande de resultados, somente os 300 primeiros estão sendo mostrados." (o caption diz "de 300").

## Detalhes do artigo (A4J)

POST na action do formulário: campos do form + `parameters` do onclick + `AJAXREQUEST` =
`containerId` (`caixa_postal.a4j_submission`). Resposta `text/xml` (XHTML da página inteira);
o painel é `span#formBuscaInternaArtigos:painelInfoCompletaArtigo > div[title="Detalhes do
Artigo"] > table.visualizacao`:

- 1ª linha `td[colspan=4]` em negrito: título do **periódico**;
- pares `th`/`td`: Biblioteca, Código de Barras (do fascículo), Localização, Situação
  ("Disponível" em verde...), Ano Cronológico, Ano, Dia/Mês, Volume, Número, Edição,
  Autores Secundários, Intervalo de Páginas, Local de Publicação, Editora, Ano (2º, dos dados
  de publicação), Resumo.

`ano` = 1º "Ano" (fascículo) → "Ano Cronológico" → 2º "Ano". `disponivel` = situação começa
com "Disponível". Só os `MAX_DETALHES` (5) primeiros artigos são detalhados (uma requisição
cada); `detalhes=False` pula essa etapa. O SIGAA **não** oferece link para o texto do artigo:
ele é consultado no fascículo, na biblioteca/localização indicadas.

## Sem validação real

- Situações diferentes de "Disponível" (emprestado, em processamento...) e campos Autores
  Secundários, Editora e Resumo preenchidos: nos detalhes vistos vinham vazios (os testes usam
  HTML sintético com eles preenchidos).
- Usuário sem vínculo com a biblioteca (o portal deve voltar com "Ops!", como na busca de
  materiais): tratado como lista vazia + mensagem, não observado.
