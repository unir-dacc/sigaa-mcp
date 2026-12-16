# Materiais extras: Conteúdo/Página web, Referências e Vídeos (turma virtual)

Módulo: `src/sigaa_mcp/features/materiais_extras.py`. Ferramentas (somente leitura, aceitam
`periodo` para turmas de semestres anteriores):

- `conteudos_turma(turma, periodo=None, atualizar=False)`
- `referencias_turma(turma, periodo=None, atualizar=False)`
- `videos_turma(turma, periodo=None, atualizar=False)`

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (turmas atuais e de 2025.1 a 2026.1), com
conferência nos JSPs públicos do SIGAA (`ava/ConteudoTurma/{listar,conteudo}.jsp`,
`ava/IndicacaoReferencia/{listar,referencia}.jsp`, `ava/VideoTurma/{listar_discente,exibir}.jsp`).
A listagem real de Referências bate com o JSP campo a campo.

## Navegação

Turma → menu lateral *Materiais* (`formMenu`, links de texto `Conteúdo/Página web`,
`Referências`, `Vídeos`). Cada item da lista tem um ícone que abre o detalhe (POST JSF com o
parâmetro `id`). O detalhe é aberto a partir da página da lista (o JSF guarda várias views);
se a resposta não for o detalhe, a lista é reaberta pelo menu e a linha é achada pelo `id`
(mesmo padrão de `noticias`). No máximo **15 detalhes** por chamada (`LIMITE_DETALHES`); os
demais itens saem só com os dados da listagem e uma mensagem avisa.

## Conteúdo/Página web (`/sigaa/ava/ConteudoTurma/listar.jsf`)

- `form` (id `j_id_jsp_*`) > `fieldset > legend` "Conteúdos".
- Vazio: `p.empty-listing` "Nenhum item foi encontrado".
- Com itens (JSP): `table.listing`, colunas **Titulo | Criado em** (dd/mm/aaaa) + ícone
  `a[title=Visualizar]` (`zoom.png`, `jsfcljs` com `id`).
- Detalhe (`mostrar.jsf`): `fieldset` "Visualização de Conteúdo" com `table.formAva`:
  `th` "Título:", "Conteúdo:" (HTML do docente, `escape=false`) e "Data Cadastro:".
- Retorno: `{turma, total, conteudos: [{titulo, data (ISO), texto}], mensagens}`. O texto
  usa `plano_curso.texto_formatado` (um parágrafo por linha, `- ` por item de lista).

## Referências (`/sigaa/ava/IndicacaoReferencia/listar.jsf`)

- `fieldset > legend` "Referências"; `div.infoAltRem` ": Visualizar".
- `table.listing`, colunas **Nome | Tipo | URL | Tópico de Aula** + ícone "Visualizar".
  "Nome" é a descrição da referência; tipo: Livro, Site, Artigo, Revista, Outros...
  Sem URL o SIGAA grava `href="http://"` com texto vazio (tratado como `null`). O `td` da
  URL tem um `div#imgUrl<id>` (prévia do site, ignorado).
- Detalhe (`mostrar.jsf`): `fieldset` "Visualização de Referência", tabela de `th > b`
  rótulo + `td` valor: "Descrição:", "Tipo:", "Autor:" e "Ano:" (artigo/revista),
  "Editora:" e "Edição:" (revista), "URL:", "Detalhes:", "Tópico de Aula:".
- Livro do acervo (`ul.form > li > table.formulario` caption "Livro"): ficha com
  **Autor | Título | Edição | Ano | Qtd** (o ano vem com ponto final, ex.: "1985.") e
  "Exemplares Disponíveis:" com **Biblioteca | Código de Barras | Tipo Material | Coleção |
  Status | Situação** (situação "Disponível" em verde, emprestado em vermelho com prazo).
  Devolvemos só `exemplares` (total), `exemplares_disponiveis` e `bibliotecas` (nomes);
  códigos de barras não.
- Retorno: `{turma, total, referencias: [{titulo, tipo, url, topico_aula, autor, ano,
  editora, edicao, detalhes, exemplares, exemplares_disponiveis, bibliotecas}], mensagens}`.

## Vídeos (`/sigaa/ava/VideoTurma/listar_discente.jsf`)

- `form#formAva` > `fieldset > legend` "Vídeos". Vazio: `p.empty-listing` "Nenhum item foi
  encontrado." (com ponto, diferente das outras duas páginas).
- Com itens (JSP): `table.listing` **Título | Descrição** + ícone `img[title="Visualizar
  Vídeo"]` (`view.gif`; o `title` fica na `img`) num `h:commandLink target=_blank`.
- Detalhe (`exibir.jsf`): página popup **sem menu** (`cabecalho_popup`): `h2` "Vídeo", `h1`
  com o título, `form#formAva` com `object > param[name=movie]` + `embed[src]` (vídeo
  externo, `linkVideo`) ou `video > source[src="/sigaa/verArquivo?idArquivo=..&key=.."]`
  (arquivo enviado ao SIGAA; pode estar "em processo de conversão"), e a descrição num
  `div` filho do form.
- Retorno: `{turma, total, videos: [{titulo, descricao, url, origem}], mensagens}`;
  `origem` = "externo" (link) ou "sigaa" (URL absoluta do `verArquivo`).

## Mensagens

`mensagens_pagina` = `parsers.extract_messages` + o "Ops!" real do portal beta
(`#painel-mensagens div.alert-danger ul > li`) e `p.vazio`, que o núcleo ainda não captura
(helper local; remover quando o núcleo for corrigido). Sem tabela e sem mensagem:
`SigaaError` (layout mudou).

## Testes

- `tests/features/test_materiais_extras.py`: HTML sintético com a estrutura real/JSP
  (listagens, detalhes de conteúdo, referência site/livro/artigo, vídeo externo/arquivo),
  integração com `FakeSigaa` (POST do detalhe com `id` e ViewState da lista, limite de
  detalhes, reabertura da lista, turma de período anterior, ferramentas e cache).
- `tests/e2e/test_materiais_extras.py`: só formato (turma em `SIGAA_E2E_TURMA` +
  `SIGAA_E2E_PERIODO`, ou a primeira do semestre).

## Sem validação real

Nas 10 turmas vistas (2025.1 a 2026.2) **não havia nenhum Conteúdo/Página web nem Vídeo**;
só Referências (listagem com Site e Livro; detalhe real só de um Livro do acervo). Por isso:

- listagem e detalhe de **Conteúdo** e de **Vídeos** seguem os JSPs públicos (não houve HTML
  real com itens);
- detalhe de referência dos tipos **Site** e **Artigo/Revista** (rótulos Autor/Ano/Editora/
  Edição) também só pelo JSP (o detalhe tem a mesma tabela `th`/`td` do Livro, conferida no
  real).
