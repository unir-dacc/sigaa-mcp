# Feature: biblioteca_conta

Módulo: `src/sigaa_mcp/features/biblioteca_conta.py` (reaproveita `mensagens_pagina`, a busca
no acervo e a ficha do título de `features/biblioteca.py`). Mapeado em **15/12/2026** no SIGAA
da UNIR v4.19.16, portal do discente (beta), conta de graduação **com cadastro na
biblioteca, sem pendências, sem empréstimos, sem reservas e sem agendamentos**. Nenhum dado
pessoal registrado aqui.

| Ferramenta | Anotação | Origem |
|---|---|---|
| `situacao_biblioteca(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Verificar minha Situação / Emitir Documento de Quitação (só a consulta) |
| `minhas_reservas(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Reservas de Materiais > Visualizar Minhas Reservas |
| `meus_agendamentos(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Empréstimos > Agendamento de Empréstimo |
| `politicas_emprestimo(biblioteca=None, vinculo=None, atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Informações ao Usuário > Visualizar as Políticas de Empréstimo |
| `vinculos_biblioteca(atualizar=False)` | `SOMENTE_LEITURA` | Biblioteca > Informações ao Usuário > Visualizar meus Vínculos no Sistema |
| `cadastrar_biblioteca(senha_biblioteca=None, vinculo=None, aceitar_termo=False, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Biblioteca > Cadastrar para Utilizar os Serviços da Biblioteca |
| `solicitar_reserva(material, biblioteca=None, id_titulo=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | ficha do título no acervo > ícone "Solicitar Reserva" |
| `cancelar_reserva(reserva, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Visualizar Minhas Reservas > ícone "Cancelar Reserva" |
| `agendar_emprestimo(material, biblioteca, data, horario=None, tipo=None, comentarios=None, id_titulo=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Agendamento de Empréstimo > Novo Agendamento |
| `emitir_quitacao(vinculo=None, confirmar=False, confirmar_encerramento_vinculo=False, token_confirmacao=None)` | `ESCRITA` | Verificar minha Situação > botão "Emitir Quitação" |

Cache: `biblioteca:situacao`, `biblioteca:reservas`, `biblioteca:agendamentos`,
`biblioteca:vinculos`, `biblioteca:politicas:<biblioteca>:<vinculo>`. Toda escrita executada
chama `invalidar_cache("biblioteca:")` (também limpa o cache da feature `biblioteca`).

## Fontes

- **Telas de consulta**: HTML real (salvo fora do repositório) + estrutura conferida pelo e2e.
- **Telas de escrita** (que não podem ser abertas na conta real): JSPs e managed beans do
  código-fonte público do SIGAA (repositório público no GitHub com a árvore
  `sigaa/app/sigaa.ear/sigaa.war/biblioteca/...` e `sigaa/biblioteca/br/ufrn/sigaa/biblioteca/...`),
  mais o menu do portal de outra instituição (fixture pública), que expõe a ação de cada item:

| Item do menu | Ação JSF (`#{...}`) | Efeito ao abrir (pelo fonte) |
|---|---|---|
| Cadastrar para Utilizar os Serviços | `cadastroUsuarioBibliotecaMBean.iniciarAutoCadastro` | abre o Termo de Responsabilidade (se ativo) ou o formulário; **não** cadastra. Mesmo assim o item nunca é aberto sem `confirmar=true` |
| Verificar minha Situação / Emitir Documento de Quitação | `verificaSituacaoUsuarioBibliotecaMBean.verificaSituacaoUsuarioAtualmenteLogado` | só carrega a situação; quem não tem cadastro é mandado ao formulário de cadastro |
| Visualizar Minhas Reservas | `visualizarReservasMaterialBibliotecaMBean.iniciaVisualizacaoMinhasReservas` | consulta |
| Solicitar Nova Reserva | `solicitarReservaMaterialBibliotecaMBean.iniciarReservaPeloUsuario` | abre a busca no acervo em modo seleção (não usado: reservamos pela ficha do título) |
| Agendamento de Empréstimo | `solicitacaoAgendamentoEmprestimoMBean.buscarSolicitacoes` | consulta |
| Visualizar meus Vínculos no Sistema | `...iniciarVerificacaoMeusVinculos` | consulta |
| Visualizar as Políticas de Empréstimo | `visualizarPoliticasDeEmprestimoMBean.iniciarVisualizacao` | consulta (não exige cadastro) |

## ⛔ Segurança

- Nenhuma escrita foi executada no SIGAA real. O e2e (`tests/e2e/test_biblioteca_conta.py`)
  faz falhar qualquer POST para `verificaSituacaoUsuarioBiblioteca`, `criarSenhaUsuarioBiblioteca`,
  `termoResponsabilidade`, `confirmaReservaMaterial`, `paginaDetalhesMateriaisInterna`,
  `ReservasMaterialBiblioteca`, `novaSolicitacao`, `resumoSolicitacao`, `cancelarSolicitacao`,
  qualquer campo com `Quitacao`/`Reserva`/`senha`/`confirmButton`/`idSolicitacao` e o clique
  no item "Cadastrar para Utilizar os Serviços da Biblioteca".
- `cadastrar_biblioteca` com `confirmar=false` **não faz nenhuma requisição ao item de
  cadastro**: a prévia usa só "Políticas de Empréstimo" (mostra se há vínculo em uso = já
  cadastrado) e "Vínculos no Sistema". A senha da biblioteca nunca aparece na prévia (`******`);
  o `token_confirmacao` fica amarrado ao SHA-256 dela.
- Toda escrita exige `confirmar=true` **e** o `token_confirmacao` da prévia (uso único,
  amarrado aos parâmetros resolvidos: id do título e biblioteca escolhida na reserva; título,
  biblioteca e data da reserva cancelada; biblioteca/tipo resolvidos, data, horário e
  comentários do agendamento; vínculo quitado). Conferência depois de `resultado_incerto`:
  `politicas_emprestimo` (cadastro), `minhas_reservas` (reserva e cancelamento),
  `meus_agendamentos` (agendamento) e `situacao_biblioteca` (quitação), com `atualizar=true`.
- `emitir_quitacao`: prévia com `ATENCAO` (encerra o vínculo) como primeira chave, situação,
  empréstimos ativos e pendências. Sem `confirmar_encerramento_vinculo=true` a prévia traz o
  problema correspondente e **nenhum** token, e `confirmar=true` é recusado **antes** de
  qualquer POST; o token só vem na prévia com os dois confirmadores. Empréstimos ativos,
  pendências ("color:red"), ausência do botão ou vínculo ambíguo também viram `problemas`.

## Situação ("Verificar a Situação do Usuário") — real

- Clique no menu → POST ao portal; resposta com `form#formVerificaSituacaoUsario`
  `[action=/sigaa/biblioteca/circulacao/verificaSituacaoUsuarioBiblioteca.jsf]`, `h2`
  "Portal do Discente > Verificar a Situação do Usuário", `.descricaoOperacao` com o aviso
  "Caso seja emitido o documento de quitação, o respectivo vínculo será finalizado".
- `table.visualizacao` (caption "Situação do Usuário nas Bibliotecas"):
  1. quadro de dados cadastrais (`table.listagem.tabelaRelatorio`: foto, CPF, nome, telefone,
     e-mail, endereço) — **ignorado**;
  2. `div` centralizado com `span style="color:green"` "Usuário Sem Pendências" (vermelho =
     pendência);
  3. `table.subFormulario` "Vínculos Ativos do Usuário" e "Vínculos Inativos do Usuário". Por
     vínculo: linha de cabeçalho (`td colspan=5` com o nome + `[ VÍNCULO ATUAL ]`,
     `[ VÍNCULO QUITADO ]`, `[Vínculo Nunca Utilizado]`; `td colspan=2` com o
     `input[type=submit][value="Emitir Quitação"]` —
     `formVerificaSituacaoUsario:cmdEmiteQuitacaoComConfirmacaoEncerramento`, `onclick=confirm(
     'Confirma o Encerramento deste Vínculo ?...')`, sufixo `j_id_N` quando há vários), linha
     "( matrícula - curso, unidade )", e então "Usuário não possui empréstimos ativos com esse
     vínculo" ou cabeçalho `th` (Cód. Barras, Data de Empréstimo, Data de Renovação, Prazo para
     Devolução, Biblioteca, Renovável) + uma linha por empréstimo (prazo em `#FF0000` =
     atrasado). O botão só aparece sem empréstimos ativos e sem pendências.
  4. Sem nenhum vínculo: "Usuário nunca utilizou, nem possui vínculos para utilizar a
     biblioteca" e um botão "Emitir Quitação" no `tfoot` (tratado como vínculo "sem vínculo").
- **Visto no real**: um vínculo ativo atual, sem empréstimos, com o botão (não clicado).
- Resposta da emissão (pelo fonte, **não vista**): `documentoQuitacaoBiblioteca.jsp` com `h3`
  "DECLARAÇÃO DE QUITAÇÃO", "Esse vínculo foi quitado..." e `#divAutenticacao` com o código de
  verificação. A ferramenta devolve `confirmado_pelo_sigaa=true` + "Código de verificação: X".

## Reservas — real (estado vazio) + fonte

- Sem reservas: volta ao portal com `.alert-danger` "Ops! O discente não possui solitações de
  reserva de materiais." (visto).
- Com reservas (fonte, `visualizaReservasMaterialBibliotecaDeUmUsuario.jsp`, **não visto**):
  `form#formularioListaReservasDoUsuario`, quadro de dados cadastrais (ignorado), `table.listagem`
  "Reservas do Usuário ( N )" com Data da Solicitação, Título Reservado, Biblioteca, Status,
  Posição ("2°"), Previsão de Retirada, Data para Retirada e o ícone `delete_old.gif`
  "Cancelar Reserva" (`cmdLinkCancelarPropriaReserva`, `jsfcljs` com `idReservaCancelamento`,
  `confirm()` no navegador). Cancelar = clicar no link; sucesso: "Reserva cancelada com
  sucesso." (cancelada pelo próprio usuário, sem motivo).
- Solicitar reserva (fonte): na ficha do título (`paginaDetalhesMateriaisInterna`, real),
  `tr.biblioteca` tem o ícone `img/seta.gif` "Solicitar Reserva"
  (`formDetalhesMateriaisInterno:linkSolicitarReserva`, `jsfcljs` com `idTitulo`,
  `idBiblioteca`...) só nas bibliotecas que trabalham com reserva. O clique leva a
  `confirmaReservaMaterialBiblioteca.jsp` (`form#formularioSolicitarReserva`, "Previsão para
  retirada do material: dd/mm/aaaa hh:mm", reservas já existentes) com
  `formularioSolicitarReserva:solicitarReservas` "Confirmar Reserva"; títulos com volumes
  passam antes por uma tela de escolha de volume (não suportada: a ferramenta para e avisa).
  Sucesso: "Sua reserva foi confirmada com sucesso. Será enviada uma comunicação eletrônica...".
  O SIGAA recusa reservar título com exemplar disponível; a prévia avisa
  (`aviso_disponivel`).
- A prévia (real) faz a busca multicampo por título e abre a ficha (consultas), sem clicar no
  ícone de reserva. `material` ambíguo → `problemas` com `id_titulo` das opções.

## Agendamento de empréstimo — real (lista vazia) + fonte

- Clique no menu → `form[action=/sigaa/biblioteca/informacao_referencia/solicitacao_emprestimo/minhasSolicitacoes.jsf]`
  (id `j_id_jsp_*`), `h2` "Meus Agendamentos de Empréstimo", `.infoAltRem` e `table.listagem`
  "Meus Agendamentos". Vazio: uma linha "Não há solicitações cadastradas." (visto).
- Colunas (fonte): Número, Tipo de Agendamento, Biblioteca onde a solicitação se encontra,
  Horário agendado, Data da Solicitação, Situação + ícones Visualizar e Cancelar
  (`delete_old.gif`, `idSolicitacao`). Situações: Solicitado, Confirmado, Cancelado pelo
  Usuário/Bibliotecário/por não Comparecimento/por não Confirmação, Atendido.
- **"Novo Agendamento"** (`img/clock.png` + link) só aparece quando alguma biblioteca está
  realizando agendamentos. **Na UNIR, em 15/12/2026, não aparecia** → `agendar_emprestimo`
  devolve o problema "nenhuma biblioteca está aceitando agendamento" (validado no real).
- Formulário (fonte `novaSolicitacao.jsp`, **não visto**): `form#formSolicitaAgendamento` com
  `comBoxTiposAgendamento` (select só se houver mais de um tipo) e `comBoxBibliotecas`, ambos
  com `a4j:support onchange` (recarrega período/horários); "Período disponível para
  agendamento: X até Y"; "Data do Agendamento" (`inputText` dd/mm/aaaa com `a4j:support`);
  `horarioSolicitacao` (`selectOneListbox`); "Pesquisar no Acervo" (commandLink → busca no
  acervo em modo seleção, `img/seta.gif` "Selecionar" com `idTitulo`; só LIVRO com exemplar
  disponível; limite da política); "Títulos adicionados"; `txtComentarios` (≤ 100);
  "Avançar >>" → `resumoSolicitacao.jsp` com "Cadastrar Solicitação" → "Solicitação de
  agendamento cadastrada com sucesso. Aguarde a confirmação..." e volta à lista.
- A ferramenta reproduz esses passos (AJAX do tipo/biblioteca e da data, horário, busca +
  "Selecionar", "Avançar", "Cadastrar Solicitação") — **todos sem validação real**.

## Políticas de empréstimo — real (com AJAX)

- `form#formVisualizarPoliticaPolitica[action=/sigaa/biblioteca/circulacao/paginaMostraInformacoesPoliticasEmprestimos.jsf]`,
  `table.formulario` "Política de Empréstimo": "O senhor(a) está utilizando a Política de
  Empréstimo de:" + vínculo em uso (sem cadastro: "...utilizando nenhuma Política de
  Empréstimo no momento"), `select#...:biblioteca` e `select#...:selectTipoUsuario`
  (desabilitado até escolher a biblioteca), ambos com
  `onchange="A4J.AJAX.Submit('formVisualizarPoliticaPolitica',event,{'similarityGroupingId':...,'parameters':{'<id>':'<id>'},'containerId':'j_id_jsp_..._0'})"`.
- Requisição AJAX (RichFaces 3.3), reproduzida por `submissao_a4j`: POST ao `action` com os
  campos do form, o novo valor, `AJAXREQUEST=<containerId>` e os `parameters`. Resposta
  `text/xml` (XHTML) com o painel re-renderizado e
  `span#ajax-view-state > input[name=javax.faces.ViewState]` (usado no POST seguinte).
- Depois do vínculo: `table#formVisualizarPoliticaPolitica:dataTablePoliticas` com Tipo do
  Empréstimo, Status dos Materiais, Tipo dos Materiais, Quantidade de Materiais, Prazo do
  Empréstimo, Unidade (DIAS/HORAS), Quantidade de Renovações. Visto no real: uma biblioteca e
  duas políticas para graduação.

## Vínculos no sistema — real

- `form[action=/sigaa/biblioteca/circulacao/paginaMostraInforamacoesVinculosUsuario.jsf]`
  (erro de digitação do próprio SIGAA no nome), `table.visualizacao` "Informações dos
  Vínculos": dados cadastrais (ignorados) e uma `table.subFormulario` por categoria ("Vínculos
  de Discente"...) com Matrícula, Nível de Ensino, Tipo de Discente, Status do Discente,
  Permite Empréstimos ? (Sim/Não) e uma coluna sem título (observação).

## Cadastro — só fonte (**nunca aberto**)

- Clique no menu → se o Termo de Responsabilidade estiver ativo:
  `termoResponsabilidadeAdesaoBibliotecas.jsp` (`form#form`, texto do termo,
  `form:checkConcordancia`, botão `form:btnIniciarSolicit` "Iniciar Cadastro >>"); senão
  direto `criarSenhaUsuarioBiblioteca.jsp`: `form#form`, `select#form:listaComponentesCurriculares`
  (vínculos ativos não usados, o 1º é o recomendado), `senha1`/`senha2` (senha numérica de 6
  a 8 dígitos, `input[type=password]` sem prefixo de form), `senhaSigaa` (senha do sistema),
  botões "Cadastrar" (novo) ou "Alterar" (já cadastrado: troca a senha) e "Cancelar".
- Mensagens (fonte): "A senha do sistema está incorreta!", "As senhas digitadas não
  conferem!", "Selecione um Vínculo...", sucesso "Usuário cadastrado para utilizar os
  serviços das bibliotecas do sistema." (volta à página anterior).
- A ferramenta: sem `aceitar_termo=true` para no termo (devolve o texto do termo, nada é
  gravado); com o termo aceito marca o checkbox (`on`) e avança; no formulário recusa se só
  houver "Alterar"; preenche vínculo, `senha1`=`senha2`=`senha_biblioteca` e `senhaSigaa` com
  a senha do SIGAA do servidor (`SIGAA_SENHA`, lida do cliente; nunca devolvida).

## Validação

- Real (15/12/2026, e2e e servidor MCP via stdio): todas as consultas (`situacao_biblioteca`
  com vínculo ativo e botão de quitação, `minhas_reservas` vazio, `meus_agendamentos` vazio e
  sem "Novo Agendamento", `politicas_emprestimo` com os dois AJAX, `vinculos_biblioteca`) e as
  **prévias** de todas as escritas (`cadastrar_biblioteca`: já cadastrado;
  `emitir_quitacao`: aviso + vínculo atual; `cancelar_reserva`: sem reservas;
  `agendar_emprestimo`: agendamento indisponível; `solicitar_reserva`: título ambíguo e
  título por `id_titulo`, com a biblioteca que aceita reserva e exemplares).
- **Sem validação real** (testado só com HTML sintético no `FakeSigaa`, modelado pelos JSPs
  públicos): situação com empréstimos ativos/pendências/sem vínculo; lista de reservas com
  itens; lista de agendamentos com itens; **todas as execuções** (`confirmar=true`): termo e
  formulário de cadastro e a mensagem de sucesso; confirmação e resultado da reserva (e a tela
  de volumes); cancelamento de reserva; todo o formulário de agendamento (AJAX, horários,
  busca em modo seleção, resumo); documento de quitação e código de verificação.
