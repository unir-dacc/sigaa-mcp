# Feature: biblioteca_solicitacoes

Módulo: `src/sigaa_mcp/features/biblioteca_solicitacoes.py`. Mapeado em **15/12/2026** no
SIGAA da UNIR v4.19.16 (portal do discente beta), conta de graduação **com cadastro na
biblioteca** e **sem nenhuma solicitação** em nenhum dos serviços. Nenhum dado pessoal
registrado aqui. Reaproveita de `features/biblioteca.py` a busca no acervo
(`montar_busca_acervo`, `parse_resultados_acervo`, `parse_exemplares`).

| Ferramenta | Anotação | Origem |
|---|---|---|
| `interesses_dsi(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Disseminação Seletiva da Informação > Cadastrar Interesse |
| `cadastrar_interesse_dsi(assuntos=None, autores=None, bibliotecas=None, informativo_novas_aquisicoes=None, area_conhecimento=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem, botão "Atualizar Perfil de Interesse" |
| `minhas_fichas_catalograficas(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Serviços ao Usuário > Serviços Diretos > Ficha Catalográfica |
| `solicitar_ficha_catalografica(biblioteca, tipo_obra, titulo, ano, local_publicacao, paginas, orientadores, palavras_chave, arquivo, autor, isbn, tipo_trabalho, coordenacao, instituicao, tipo_outro, confirmar=False, token_confirmacao=None)` (todos opcionais; os obrigatórios que faltarem viram `problemas`) | `ESCRITA` | idem > "Solicitar Ficha Catalográfica" |
| `emprestimos_entre_bibliotecas(situacao="todos", atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Serviços ao Usuário > Serviços Diretos > Solicitar Empréstimo entre Bibliotecas |
| `solicitar_emprestimo_entre_bibliotecas(material, campo="titulo", id_titulo=None, biblioteca_origem=None, biblioteca_destino=None, observacao=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem > "Solicitar Empréstimo entre Bibliotecas" > busca > "Selecionar" |
| `solicitacoes_compra_livros(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Compras de Livro (SIPAC): lista de requisições + "Acompanhar" |
| `solicitar_compra_livro(titulo, autor, editora=None, edicao=None, ano=None, isbn=None, quantidade=1, justificativa=None, biblioteca=None, importado=False, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Compras de Livro > Solicitar > "Cadastrar Nova Requisição" (SIPAC) |

Cache: prefixo `biblioteca_solic:` (`dsi`, `fichas`, `eeb:<situacao>`, `compras`); toda
escrita executada chama `invalidar_cache("biblioteca_solic:")`.

## Segurança das escritas

- Padrão `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min) e a
  execução exige `confirmar=true` **e** esse token, amarrado aos valores já resolvidos:
  DSI = assuntos/autores como no catálogo, ids das bibliotecas, informativo e id da área;
  ficha = campos exibidos na prévia + caminho real e SHA-256 do arquivo; empréstimo entre
  bibliotecas = `id_titulo`, bibliotecas e observação; compra = dados do livro. Consultas
  indicadas para conferir: `interesses_dsi`, `minhas_fichas_catalograficas`,
  `emprestimos_entre_bibliotecas` e `solicitacoes_compra_livros` (com `atualizar=true`).
- Fluxos de várias etapas (inclusões AJAX do DSI, "+" da ficha, "Selecionar" do empréstimo
  entre bibliotecas, assistente do SIPAC): uma etapa que para por falta de campo
  obrigatório (`SigaaError`, antes do botão final) vira `{"erro", "enviado"/"executado":
  False, "previa"}` (`_parar_sem_gravar`). Timeout/falha de rede/HTTP durante a execução
  vira `resultado_incerto: true` (não repetir; conferir com a consulta indicada).
- O arquivo da ficha passa por `uploads.preparar_upload` (nada de arquivos ocultos, chaves
  ou senhas, pastas do sistema ou a pasta do sigaa-mcp; `SIGAA_UPLOAD_DIRS` restringe as
  pastas); arquivo inexistente ou recusado vira `problemas`. A prévia mostra nome, tamanho
  e `sha256`.
- Toda prévia traz `aviso_irreversivel` ("a solicitação fica registrada no SIGAA/SIPAC e NÃO
  pode ser desfeita por esta ferramenta").
- **Único ponto de POST de escrita**: `_escrever(nav, sub, files=None)`. A prévia só usa
  cliques de navegação e `_consultar` (buscas, filtros e autocomplete). O teste
  `test_previas_nunca_chamam_escrever` e o e2e substituem `_escrever` por uma função que
  falha; o e2e também barra POSTs com `MARCADORES_ESCRITA` (`cmdAtualizarPerfil`,
  `cmdLinkAdicionaAutoridade`, `cmdAdicionaAssuntoAutor`, `confirmButton`,
  `manipulaRequisicaoBiblioteca`), `*_selection` preenchido e o "Selecionar" do acervo.
- Campos obrigatórios que a ferramenta não sabe preencher (rótulo desconhecido em `th`
  com classe `obrigatorio`/`required`) => nada é enviado e o erro lista os rótulos.
- "Cadastrar para Utilizar os Serviços da Biblioteca" nunca é clicado.

## Conta sem cadastro na biblioteca

O portal beta volta para si com `#painel-mensagens .alert-danger` "Ops! ..." (ex.: "Usuário
não cadastrado no sistema de bibliotecas"). As consultas devolvem lista vazia/`perfil=None` +
`mensagens`; as escritas devolvem `{"erro": "Ops! ..."}`. A conta usada no mapeamento tinha
cadastro, então essa mensagem foi modelada a partir do padrão já visto em
`docs/features/biblioteca.md` (reservas).

## Menu (ações por trás dos links)

Os itens são `jsfcljs` do `form#form` do portal (ids `j_id_jsp_*` não fixados). Em portais
de SIGAA públicos (fixture de terceiros com o menu antigo), as ações correspondentes são:

| Item | Ação JSF | Efeito ao abrir |
|---|---|---|
| Cadastrar Interesse | `configuraPerfilInteresseUsuarioBibliotecaMBean.iniciar` | mostra o perfil (nada é gravado) |
| Ficha Catalográfica | `solicitacaoServicoDocumentoMBean.verMinhasSolicitacoes` | lista |
| Solicitar Empréstimo entre Bibliotecas | `solicitacaoEmprestimoEntreBibliotecasMBean.visualizarSolicitacoes` | lista |
| Solicitar Compra de Livros | GET `entrarSistema.do?sistema=sipac&...&url=listaReqBiblioteca.do?acao=474` | lista de requisições no SIPAC |
| Acompanhar Solicitações de Compra de Livros | GET `entrarSistema.do?sistema=sipac&...&url=manipulaReqBiblioteca.do?acao=480` | filtro de materiais atendidos |

## 1. Disseminação Seletiva da Informação (DSI)

- Página `h2` "Portal do Discente > Visualizar Meu Perfil de Interesse",
  `form#formMeuPerfilDeInteresse[action=/sigaa/biblioteca/disseminacao_seletiva_informacao/listaMeuPerfilDeInteresse.jsf]`.
- `table#tablePerfilInteresseUsuario.formulario` (caption com o nome do usuário — não
  expor), dois `table.subFormulario` "Assuntos de Interesse"/"Autores de Interesse":
  - `input:text ...:descricaoAutoridadeAssuntoBuscada` / `...:descricaoAutoridadeAutorBuscada`
    (`onkeyup="CAPS(this)"`: o navegador manda em maiúsculas) com suggestionbox RichFaces
    3.3 `...:suggestionAssunto` / `...:suggestionAutor` (`minChars` 4); hidden
    `...:suggestionAssunto_selection` e `...:idAutoridadeAssuntoSelecionada` (0);
  - link "+" `a.botaoAdicionarAutoridadeAssunto` (`...:cmdLinkAdicionaAutoridadeAssuntoSelecionada`)
    e `a.botaoAdicionarAutoridadeAutor` (`...:cmdAdicionaAssuntoAutorSelecionado`), A4J;
  - itens atuais em `table#...:dtTblAutoridadesAssuntoDoUsuario` /
    `...:dtTblAutoresAutorDoUsuario` (vazio: `div` vermelho "Sem Assuntos de seu
    Interesse." / "Sem Autores de seu Interesse."), com ícone `delete.gif` para remover
    (não usado).
- Bibliotecas: `input:checkbox ...:checkBoxTodasBibliotecas` (marcado por padrão) e vários
  `...:checkBibliotecaEspecifica` com o MESMO `name` (valor = id da biblioteca, rótulo no
  `label`: "BIB-XXX - Biblioteca ...").
- "2 - Informativo de Novas Aquisições": `...:checkReceberInformativoMensal` (A4J
  `onclick` que habilita o select) e `select ...:comboAreaConhecimntoInformativo`
  (`disabled` até marcar; -1 = Todas, depois áreas CNPq).
- Botões `...:cmdAtualizarPerfil` "Atualizar Perfil de Interesse" (`confirm()`) e
  `...:cmdCancelarAtualizacaoPerfil`.
- **Autocomplete (visto no real, só a busca)**: POST para a própria página com os campos do
  formulário + `<campo>=TERMO`, `<sug>=<sug>`, `ajaxSingle=<sug>`, `inputvalue=TERMO`,
  `AJAXREQUEST=<containerId>`. Resposta `text/xml` (XHTML) com
  `table#...:suggest` e `tr.richfaces_suggestionEntry` (1º `td` oculto, 2º com o texto).
  Casa o termo em qualquer posição, sem acento ("COMPUTACAO" → "Computação", "Computação
  gráfica", "Redes neurais (Computação)"...); autores no formato do catálogo ("Machado de,
  Assis 1839-1908").
- **Execução (não validada no real)**: para cada termo, nova busca, seleção
  (`<sug>_selection=<índice>` + parâmetro do `onselect`), clique A4J no "+" (confere o item
  na tabela devolvida), A4J do checkbox do informativo se mudar, e POST final com os
  checkboxes remontados (vários `checkBibliotecaEspecifica`) + área + botão. Igual ao fluxo
  de destinatários da caixa postal, validado no real.

## 2. Ficha catalográfica

- Lista: `h2` "Portal do Discente > Minhas Solicitações de Normalização e Ficha
  Catalográfica", formulário `[action=.../normalizacao_catalogacao/minhasSolicitacoes.jsf]`,
  links `jsfcljs` "Solicitar Normalização" e "Solicitar Ficha Catalográfica" (ícone
  `adicionar.gif`), legenda Alterar/Remover/Visualizar e `table.listagem` com caption
  "Minhas Solicitações de Normalização e Ficha Catalográfica". Vazio: uma `td` vermelha "Não
  há solicitações cadastradas.". **Com solicitações: não visto** — as colunas são lidas do
  cabeçalho (`linhas_tabela`: chave = rótulo sem acento; ícones viram `acoes`).
- Formulário (aberto no real; nada enviado): `form#formSolicitaCatalogacao`
  `[action=.../novaSolicitacaoCatalogacao.jsf][enctype=multipart/form-data]`, `table.formulario`
  "Nova Solicitação de Ficha Catalográfica". Campos pelo `th` (obrigatório =
  `th.obrigatorio`/`th.required` ou `span.obrigatorio` dentro do `th`):

  | Rótulo | Campo | Obrigatório | Padrão do SIGAA |
  |---|---|---|---|
  | Biblioteca de Envio da Solicitação | `select ...:comBoxBibliotecas` (0 = SELECIONE) | sim | — |
  | Tipo de Obra | `select ...:tipoDocumento` (Dissertação, Eventos, Livro, Monografia, Outro, Periódico da UNIR, Produto técnico tecnológico, Tese) | sim | — |
  | Especifique o Tipo do Trabalho | `...:tipoOutro` (linha `#trTipoOutro`, só com "Outro") | sim, se Outro | — |
  | Arquivo do Trabalho | `input:file ...:ifuArquivoObra` (.doc, .docx, .pdf) | sim | — |
  | Título de Obra | `...:txtTitulo` (300) | sim | — |
  | Autor | `...:txtAutor` | não | "Sobrenome, Nome" do usuário |
  | Ano | `...:txtAno` | sim | ano atual |
  | Local de Publicação | `...:txtLocalPublicacao` | sim | cidade do campus |
  | Nº de Páginas | `...:txtDescricaoFisica` ("Informar a última página numerada") | sim | "0f" (tratado como vazio) |
  | ISBN | `...:txtIsbn` | não | — |
  | Orientadores | `table#...:dtTblAutoresSecundarios` (1 linha; "+" A4J adiciona) | sim | — |
  | Tipo de Trabalho | texto (`j_id`) — ex.: "Monografia (Graduação)" | não | — |
  | Coordenação e Faculdade | texto (`j_id`) | não | — |
  | Instituição | texto (`j_id`) | não | "Fundação Universidade Federal de Rondônia" |
  | Palavras-chave (de 3 a 6) | `table#...:dtTblAssuntos` (3 linhas; "+" A4J) | sim | — |

  Os campos de texto têm `onchange` A4J que só atualiza a "PRÉVIA DA FICHA" (não usado).
  Botões `...:confirmButton` "Cadastrar Solicitação" (`confirm('Confirma o envio do pedido
  para atendimento ?')`), `...:voltar`, `...:cancelar`. Texto da página: atendimento em até
  3 dias úteis; depois de recebida, a ficha pode ser alterada uma única vez.
- **Execução (não validada no real)**: "+" A4J quantas vezes for preciso (lê os novos
  `name` das linhas na resposta XHTML), depois POST multipart com o arquivo e
  `confirmButton`; resposta interpretada por `resultado_operacao`.

## 3. Empréstimo entre bibliotecas

- Lista: `h2` "Portal do Discente > Minhas Solicitações de Empréstimo entre Bibliotecas",
  `form#formPesquisaMaterialMovimentacao[action=.../outras_operacoes/paginaListaMinhasSolicitacoesEmprestimosEntreBibliotecas.jsf]`,
  filtro `select ...:valorStatusComboBox` (-1 TODOS, **-2 ATIVOS (padrão)**, 0 SOLICITADO,
  1 CANCELADO, 2 ENVIADO, 4 RECEBIDO, 3 NEGADO, 5 RETORNANDO, 6 FINALIZADO) + "Buscar";
  link `jsfcljs` "Solicitar Empréstimo entre Bibliotecas"; legenda "Cancelar Solicitação";
  `table.listagem` "Minhas Solicitações de Empréstimos entre Bibliotecas". Vazio: "Não há
  solicitações de empréstimos entre bibliotecas.". **Com solicitações: não visto**.
  A consulta envia "Buscar" com o status pedido (padrão TODOS).
- "Solicitar..." abre a **Pesquisa no Acervo** (mesmos 3 formulários de
  `docs/features/biblioteca.md`). O resultado tem, por título, `img/view.gif` ("Visualizar
  Informações dos Materiais Informacionais", consulta) e **`img/seta.gif` "Selecionar"**
  (`jsfcljs` com `idTitulo`), que inicia a solicitação.
- **Não aberto**: a tela depois de "Selecionar" (não há como provar que não registra nada).
  A execução preenche o formulário que aparecer pelos rótulos (origem, destino/retirada,
  observação) e só envia se não sobrar campo obrigatório; senão devolve erro com os
  rótulos. A prévia mostra o título e os exemplares por biblioteca (ficha do título).

## 4. Compra de livros (SIPAC)

- Os links são GET para `/sigaa/entrarSistema.do?sistema=sipac&...`, que redirecionam para
  `https://sipac.unir.br/sipac/logon.do?...&passaporte=true...` e então para a página. A
  URL intermediária contém o login do usuário: **nunca** devolver/registrar URLs do
  histórico do redirecionamento.
- "Solicitar Compra de Livros" → `listaReqBiblioteca.do?acao=474`, `h2` "> Requisição de
  Materiais Informacionais": links "Cadastrar Nova Requisição de Material Informacional"
  (`/sipac/manipulaReqBiblioteca.do?voltar=true&subsistema=1700&acao=471`) e "Requisição de
  Material Informacional" (recebidos); `table.listagem` "Lista de Requisições Cadastradas ou
  Enviadas (N)" com cabeçalho em `thead td` (Requisição, Unidade de Requisitante, Fonte
  Orçamentária, Status, Valor, ícone `alterar.gif` "Alterar Requisição") e "Lista de
  Requisições Compartilhadas (N)" (+ Usuário). Vazio: `tr` vermelha "Nenhuma Requisição
  Cadastrada ou Enviada" / "Nenhuma Requisição Compartilhada".
- "Acompanhar..." → `manipulaReqBiblioteca.do?acao=480`: `form[name=reqBibliotecaForm]`
  POST `/sipac/manipulaReqBiblioteca.do`, `select tipoMaterialInformacional` (obrigatório:
  1 LIVRO, 2 PERIÓDICO, 3 MATERIAL ESPECIAL), `select bibliotecaDestino.id`, hidden
  `acao=480`, `novaBusca=true`, botão "Filtrar". Sem filtro, a página já vem com `ul.erros`
  "Tipo de Material Informacional: Campo obrigatório não informado."; filtrando LIVRO sem
  dados: `ul.erros` "Não existem materiais informacionais atendidos solicitados pelo seu
  usuário.". Com dados: não visto (lido pelo cabeçalho).
- "Cadastrar Nova Requisição" (GET, aberto e conferido que a lista continuou com 0
  requisições): `h2` "> Dados Gerais da Requisição", `form[name=reqBibliotecaForm]` POST
  `/sipac/manipulaRequisicaoBiblioteca.do`, rádio `tipoNacionalidade` (N nacional,
  marcado; I importado), hidden `acao=400`, "Continuar >>" e "Cancelar"
  (`manipulaReqBiblioteca.do?acao=412`).
- **Passos 2+ não abertos** (o "Continuar" já é um POST do assistente de requisição). A
  execução percorre até 6 passos: preenche pelos rótulos (título, autor, editora, edição,
  ano, ISBN, quantidade, justificativa, biblioteca), clica uma vez em
  "Adicionar"/"Incluir", depois "Gravar e Enviar"/"Enviar"/"Finalizar", senão
  "Continuar"/"Próximo", senão "Confirmar"/"Cadastrar"/"Gravar"; botões do SIPAC que trocam
  `acao` por JavaScript (`document.forms[0].acao.value=401`) são respeitados. Campo
  obrigatório não informado em qualquer passo => para sem enviar aquele passo.
- O SIPAC às vezes demora: timeout próprio de 60 s (`TIMEOUT_SIPAC`).

## Validação

- Real (15/12/2026, via e2e e servidor MCP stdio): as quatro consultas (listas vazias; perfil
  DSI sem assuntos/autores), e as quatro prévias
  (DSI com busca real no autocomplete; ficha com o formulário real; empréstimo entre
  bibliotecas com busca real no acervo e ficha do título; compra com a lista real do SIPAC).
- **Sem validação real** (exigiriam registrar solicitações): toda execução com
  `confirmar=true` — seleção/inclusão no perfil DSI e "Atualizar Perfil"; "+" das tabelas
  dinâmicas e envio multipart da ficha; a tela depois de "Selecionar" e o envio do
  empréstimo entre bibliotecas; os passos 2+ do assistente do SIPAC; as tabelas das quatro
  consultas **com dados**; a mensagem "Ops!" de conta sem cadastro nestas telas; as
  mensagens de sucesso de cada serviço (interpretadas por `resultado_operacao`: "sucesso").
  Testados só com HTML sintético no `FakeSigaa`.
