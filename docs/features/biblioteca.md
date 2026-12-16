# Feature: biblioteca

Módulo: `src/sigaa_mcp/features/biblioteca.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação **com cadastro na biblioteca, sem
empréstimos ativos e com histórico**. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem |
|---|---|---|
| `emprestimos_ativos(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Empréstimos > Visualizar Empréstimos Ativos |
| `historico_emprestimos(limite=50, atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Empréstimos > Meu Histórico de Empréstimos |
| `pesquisar_acervo(termo, campo="titulo", limite=20, exemplares=False)` | `SOMENTE_LEITURA` | Biblioteca > Pesquisar Material no Acervo (aba Multi Campo) |
| `renovar_emprestimos(itens, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Biblioteca > Empréstimos > Renovar Meus Empréstimos |

Cache: `biblioteca:ativos`, `biblioteca:historico` (relatório completo; `limite` só corta a
saída) e `biblioteca:acervo:<campo>:<termo>:<limite>:<exemplares>`. A renovação confirmada
chama `invalidar_cache("biblioteca:")`.

Datas são devolvidas em ISO sem fuso (`2026-12-20T23:59` ou `2026-12-20`), no horário de
Rondônia (UTC-4), como o SIGAA mostra.

## ⛔ Nunca clicar

O módulo não tem código para nenhuma destas ações, e o e2e faz falhar qualquer POST para
renovação/quitação/reserva:

- **Cadastrar para Utilizar os Serviços da Biblioteca** (o cadastro pode ser imediato);
- **Verificar minha Situação / Emitir Documento de Quitação**: emitir a quitação **encerra o
  vínculo com a biblioteca**. Nem o item de menu foi aberto neste mapeamento (o texto do link
  contém "Emitir Documento de Quitação");
- **Solicitar Reserva** (ícone `img/seta.gif` em cada biblioteca na ficha do título),
  **Solicitar Nova Reserva**, **Agendamento de Empréstimo**, Cadastrar Interesse (DSI),
  Ficha Catalográfica, Empréstimo entre Bibliotecas, Solicitar Compra de Livros.

Todas essas ações existem, desde 15/12/2026, como **escritas com prévia + confirmação** em
outros módulos: cadastro, reservas, agendamento e quitação (esta com segundo confirmador) em
[biblioteca_conta.md](biblioteca_conta.md); DSI, ficha catalográfica, empréstimo entre
bibliotecas e compra de livros em [biblioteca_solicitacoes.md](biblioteca_solicitacoes.md).
Este módulo só faz a renovação.

## Menu Biblioteca no portal

Todos são `<a href="#" onclick="jsfcljs(document.getElementById('form'), {...}, '')">` do
`form#form` do portal (localizados pelo texto; ids `j_id_jsp_*` mudam), exceto os marcados:

```
Biblioteca
├─ Cadastrar para Utilizar os Serviços da Biblioteca      ⛔ aqui (cadastrar_biblioteca)
├─ Pesquisar Material no Acervo                            → pesquisar_acervo
├─ Pesquisar Artigo no Acervo
├─ Empréstimos
│  ├─ Visualizar Empréstimos Ativos                       → emprestimos_ativos
│  ├─ Renovar Meus Empréstimos                            → renovar_emprestimos
│  ├─ Meu Histórico de Empréstimos                        → historico_emprestimos
│  └─ Agendamento de Empréstimo                           ⛔ aqui (escrita em outro módulo)
├─ Disseminação Seletiva da Informação
│  └─ Cadastrar Interesse                                 ⛔ aqui (escrita em outro módulo)
├─ Verificar minha Situação / Emitir Documento de Quitação ⛔ aqui (situacao_biblioteca, emitir_quitacao)
├─ Informações ao Usuário
│  ├─ Visualizar meus Vínculos no Sistema
│  └─ Visualizar as Políticas de Empréstimo
├─ Reservas de Materiais
│  ├─ Visualizar Minhas Reservas
│  └─ Solicitar Nova Reserva                              ⛔ aqui (escrita em outro módulo)
├─ Serviços ao Usuário
│  ├─ Serviços Diretos
│  │  ├─ Ficha Catalográfica                              ⛔ aqui (escrita em outro módulo)
│  │  └─ Solicitar Empréstimo entre Bibliotecas           ⛔ aqui (escrita em outro módulo)
│  └─ Serviços Agendados                                  (sem itens nesta conta)
├─ Biblioteca Digital           GET https://sistemas.unir.br/autenticador-colecoes
├─ Repositório Institucional    jsfcljs → site externo
└─ Compras de Livro
   ├─ Solicitar Compra de Livros   GET /sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true&discenteEspecial=false&url=listaReqBiblioteca.do%3Facao=474   ⛔
   └─ Acompanhar Solicitações...   GET /sigaa/entrarSistema.do?sistema=sipac&vinculoDiscente=true&url=manipulaReqBiblioteca.do%3Facao=480
```

## Mensagens "sem dados" / sem vínculo

- Páginas internas da circulação mostram um `div` solto em vermelho dentro do formulário:
  - ativos: "Usuário não possui empréstimos ativos";
  - renovação: "Você não possui empréstimos ativos renováveis".
- Outras funções **voltam ao portal beta** com
  `#painel-mensagens > div.alert.alert-danger` ("× Fechar Ops! ..."). Visto em:
  "Ops! O discente não possui solitações de reserva de materiais." (Visualizar Minhas
  Reservas, com o erro de digitação do próprio SIGAA) e "Ops! Não foram encontrados
  resultados para a busca com estes parâmetros." (acervo, mas aí na própria página de busca).
  O aviso de manutenção é `div.alert.alert-warning` e é ignorado.
- `mensagens_pagina()` junta `ul.erros/info/warning` (via `extract_messages`) e esses
  alertas. Sem formulário reconhecido e com mensagem, as ferramentas devolvem lista vazia +
  `mensagens`; sem formulário e sem mensagem, `SigaaError` de layout.

## Empréstimos ativos

- Clique no menu → POST ao portal; resposta com
  `form#formulario[action=/sigaa/biblioteca/circulacao/visualizaMeusEmprestimos.jsf]`,
  título `h2` "Portal do Discente > Visualizar Meus Empréstimos em Aberto". Layout clássico
  (sem `#conteudo`).
- **Com empréstimos: não visto** (a conta não tinha). Pelo padrão da circulação e por
  extensões de terceiros que tratam a página, é uma `table.listagem` com `thead th`. O parser
  lê os cabeçalhos dinamicamente (`_aplicar_coluna`): material/título/autor, código/código de
  barras, biblioteca, data do empréstimo, prazo (`prazo`/`devolver`), renovações (`1/3`,
  `1 de 3`, `1`), data de renovação, data de devolução, situação/status, tipo. Linhas de uma
  célula (`colspan`) logo após a principal são lidas como descrição do material (formato do
  histórico). Colunas não reconhecidas vão para `outros` (rótulo → valor) para não perder
  dados. `atrasado` = prazo vencido (horário de Rondônia) ou prazo em vermelho.

## Renovação

- Clique no menu → `form#formularioRenovamaMeusEmprestimos`
  `[action=/sigaa/biblioteca/circulacao/renovaMeusEmprestimos.jsf]`, com hidden
  `formularioRenovamaMeusEmprestimos:inputHiddenMensagemPaginaVisualiza`. `h2` "Portal do
  Discente > Renovar Empréstimos".
- Vazio: "Você não possui empréstimos ativos renováveis" (visto).
- **Com itens: não visto.** Segundo tutoriais públicos de outras instituições com SIGAA, a
  tela lista os empréstimos com um checkbox por linha e o botão **"Renovar Empréstimos
  Selecionados"**; depois do clique o SIGAA mostra um **comprovante** (e envia cópia por
  e-mail). Não renova após a 3ª renovação nem se houver reserva do material.
- Implementação: cada linha da `table.listagem` com `input[type=checkbox]` habilitado é
  renovável; sem checkbox (ou `disabled`) = não renovável. A confirmação desmarca todos os
  checkboxes, marca só os escolhidos (valor do `value` ou `on`) e envia o `input[type=submit]`
  cujo valor contém "Renovar" (alternativa: link `jsfcljs` com "Renovar"), via
  `Navegador.enviar`.
- Resultado: `ul.erros`/`.alert-danger` = recusado; mensagem com "sucesso"/"renovad" ou
  página com "comprovante" + "renova" = confirmado; senão `confirmado_pelo_sigaa: null` com
  aviso para conferir em `emprestimos_ativos(atualizar=true)`. Se a resposta pedir senha
  (`input[type=password]`), a ferramenta para e avisa (não suportado).
- Itens: código do exemplar (exato) ou trecho único do material; `["todos"]` = todos os
  renováveis. Item inexistente, ambíguo ou não renovável vira `problemas` e, com
  `confirmar=true`, impede o POST.

## Histórico de empréstimos

- Clique no menu → formulário `[action=/sigaa/biblioteca/circulacao/emiteHistoricoEmprestimos.jsf]`
  com: quadro de **dados cadastrais** (`table.listagem.tabelaRelatorio`: foto, matrícula,
  nome, vínculo, curso, centro, telefone, e-mail, endereço — **não expor**) e
  `table.formulario` "Período dos Empréstimos" com dois `input[type=text]` (Data Inicial
  pré-preenchida com hoje − 1 ano, Data Final vazia), botões "Emitir Histórico" e
  "Cancelar" (com `confirm()`).
- A ferramenta esvazia as duas datas (= todo o histórico) e envia "Emitir Histórico"
  (consulta; não gera solicitação).
- Resposta: relatório (`#relatorio-container`, `.dataAtual` "Emitido em ...", `h2`
  "HISTÓRICO DE EMPRÉSTIMOS DE UM USUÁRIO", de novo o quadro de dados cadastrais,
  `table#parametrosRelatorio` com o período) e `table.tabelaRelatorioBorda` com `thead th`:
  **Tipo do Empréstimo, Data de Empréstimo, Data de Renovação, Prazo para Devolução, Data de
  Devolução, Em Aberto** (SIM/NÃO). Cada empréstimo ocupa 3 linhas: a principal
  (`linhaPar`/`linhaImpar`), uma `td[colspan=6]` com
  "`CODIGO - Autor Título - Biblioteca X .`" + `<strong>Localização:</strong> número de
  chamada`, e uma linha vazia separadora. `tfoot`: "Total de Empréstimos: N". Ordem: do mais
  recente para o mais antigo.
- Cores (legenda "ATENÇÃO" no fim): status verde = em aberto; prazo vermelho = atrasado;
  data de devolução vermelha = devolvido com atraso (`devolvido_com_atraso`).
- Autor e título vêm grudados no texto do SIGAA (sem separador confiável): o campo
  `material` traz os dois.

## Pesquisa no acervo

- Clique no menu → página com 4 abas/formulários (todos com `action`
  `/sigaa/biblioteca/processos_tecnicos/pesquisas_acervo/pesquisa_interna/buscaInternaAcervo.jsf`):
  `form#formBuscaInternaSimples` (só Título), `#formBuscaInternaMultiCampo`,
  `#formBuscaInternaAvancada` e `#formBuscaInternaSimplesAutoridades`.
- Usamos **Multi Campo**: cada linha `tr` tem `input[type=checkbox]` (`...:checkTitulo`,
  `checkAutor`, `checkAssunto`, `checkLocalPublicao`, `checkEditora`, `checkAnoPublicacao`),
  `th` com o rótulo ("Título:", "Autor:", "Assunto:", "Local de Publicação:", "Editora:",
  "Ano de Publicação de: ... até:") e o `input[type=text]` (o JS `marcarCheckBox` marca o
  checkbox ao digitar; nós enviamos `on`). Selects "Ordenação" (1=Título ... 10=Mais
  Emprestados) e "Registros por página" (25/50/100), filtros opcionais Biblioteca, Coleção,
  Tipo de Material, "Somente digitais". Botão `input[type=submit][value=Pesquisar]`
  (`...:cmdPesquisaInternaMultiCampo`); "Aguarde ...", "Limpar" e "Cancelar" não são enviados.
- Resultado na mesma URL: `form#formBuscaInternaAcervoBibliotecaResultado` com paginação
  (`a.button_pagination` `jsfcljs` com `_numero_pagina_atual`; não usada: pedimos 25/50/100
  por página conforme `limite`) e `table#listagem.listagem` com `caption` "Títulos
  Encontrados ( 1 a 25 de N )" e `thead th`: **Autor, Título, Edição, Ano, Qtd.** + 3 colunas
  de ícones. A célula "Ano" tem uma tabela aninhada com "Editora Ano" (ex.: "Elsevier 2012").
  Cada título é seguido de uma linha `td[colspan=8]` (vazia nos casos vistos). O ícone
  `img/view.gif` é um `jsfcljs` com `idTitulo` e `idsBibliotecasAcervoPublicoFormatados`.
  "Qtd." = materiais ativos.
- Sem resultado: a página de busca volta com `.alert-danger` "Ops! Não foram encontrados
  resultados para a busca com estes parâmetros.".
- `exemplares=true`: clica em `view.gif` dos primeiros títulos (máx. 5) →
  `form#formDetalhesMateriaisInterno[action=.../paginaDetalhesMateriaisInterna.jsf]`:
  `table.visualizacao` "Dados do Título" e `table.subFormulario` com `caption`
  "Exemplar(es) 1 a N de N", selects de filtro (Biblioteca, Situação do Material — com
  `onchange=submit()`, não usados), segundo `thead` com **Localização, Tipo de Material,
  Coleção, Status, Situação**; `tr.biblioteca` (nome da biblioteca + ícone ⛔ Solicitar
  Reserva) seguida das linhas dos exemplares; cada exemplar tem uma linha extra "Mostrar
  Detalhes" (A4J/AJAX, ignorada). Situações possíveis (select): Disponível, Emprestado,
  Reservado, Fora de Empréstimo, Danificado, Perdido, Restauração, BAIXADO. Status
  "CONSULTA LOCAL"/coleção "Consulta Local" = só consulta (`consulta_local`).

## Ações de escrita: levantamento inicial (histórico)

Levantamento feito antes da onda de escritas de 15/12/2026, que implementou essas ações em
[biblioteca_conta.md](biblioteca_conta.md) e [biblioteca_solicitacoes.md](biblioteca_solicitacoes.md)
(o mapeamento atualizado está lá). Cadastro, reservas, agendamento, DSI, ficha catalográfica,
empréstimo entre bibliotecas, compra de livros e documento de quitação. O que
se sabe **sem clicar** (menu do portal + inventário):

| Função | Entrada | O que já se sabe | Cuidado |
|---|---|---|---|
| Cadastrar para Utilizar os Serviços | menu, `jsfcljs` | não aberto | o cadastro pode ser imediato ao clicar |
| Solicitar Nova Reserva | menu Reservas de Materiais, `jsfcljs`; também `a#formDetalhesMateriaisInterno:linkSolicitarReserva` (img `seta.gif`) por biblioteca na ficha do título, `jsfcljs` com `idTitulo`, `idBiblioteca`, `descricaoBiblioteca`, `identificadorBiblioteca` | não aberto | provavelmente pede confirmação; mapear com conta de teste |
| Visualizar Minhas Reservas (consulta) | menu, `jsfcljs` | vazio: volta ao portal com "Ops! O discente não possui solitações de reserva de materiais." | — |
| Agendamento de Empréstimo | menu Empréstimos, `jsfcljs` | inventário: tela "Meus Agendamentos" (Solicitado/Confirmado...) + solicitar | não reaberto neste mapeamento |
| Cadastrar Interesse (DSI) | menu Disseminação Seletiva da Informação, `jsfcljs` | não aberto | — |
| Ficha Catalográfica | Serviços ao Usuário > Serviços Diretos, `jsfcljs` | não aberto | — |
| Solicitar Empréstimo entre Bibliotecas | Serviços ao Usuário > Serviços Diretos, `jsfcljs` | não aberto | — |
| Solicitar Compra de Livros | GET para o SIPAC (`listaReqBiblioteca.do?acao=474`) | não aberto | sai do SIGAA |
| Documento de Quitação | menu "Verificar minha Situação / Emitir Documento de Quitação", `jsfcljs` | inventário: página com situação nas bibliotecas (vínculos ativos/inativos) e botão "Emitir Quitação" | **emitir encerra o vínculo com a biblioteca**; a consulta da situação deve ser uma ferramenta separada, sem tocar no botão |

## Validação

- Real (15/12/2026, via servidor MCP stdio e e2e): `emprestimos_ativos` (estado vazio),
  `historico_emprestimos` (com dados), `pesquisar_acervo` (com e sem resultado, com
  exemplares), `renovar_emprestimos` **só prévia** (estado vazio).
- **Sem validação real** (a conta não tinha empréstimos): o layout da tabela de empréstimos
  ativos, a tabela/checkboxes/botão da tela de renovação e toda a **confirmação da
  renovação** (POST, comprovante, mensagens de sucesso/erro). Testados só com HTML sintético
  no `FakeSigaa`. Ao ter uma conta com empréstimo, rode `sigaa-debug caminho "Visualizar
  Empréstimos Ativos"` e `"Renovar Meus Empréstimos"` (só abrir) e ajuste as fixtures.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
