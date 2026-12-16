# Feature: atendimento_coordenacao

Módulo: `src/sigaa_mcp/features/atendimento_coordenacao.py` (utilitários comuns em
`features/_outros.py`). Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do
discente (beta), conta de graduação **sem perguntas** (a página só foi vista vazia), e em
**16/12/2026** nos JSPs públicos do SIGAA (`geral/atendimento_aluno/form.jsp`,
`tela_aluno.jsp`, `AtendimentoAlunoMBean`). Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `perguntas_coordenacao(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Coordenação de Curso > Atendimento ao Aluno | 2 |
| `ler_pergunta_coordenacao(pergunta, atualizar=False)` | muda estado de forma idempotente (`readOnlyHint=False`, `destructiveHint=False`, `idempotentHint=True`; categoria `DOWNLOAD_LOCAL` no teste de protocolo, como `ler_mensagem`) | idem + ícone "Ver Resposta" (GET `tela_aluno.jsf?id=N`) | 3 |

Cache: `atendimento:perguntas`, `atendimento:pergunta:<pergunta>`.

## Escrita fica em outra feature

Enviar pergunta (`form#novaPergunta`: `novaPergunta:titulo`, `novaPergunta:pergunta`, botões
"Enviar" `novaPergunta:gravar` e "Cancelar") e responder pedido de esclarecimento são feitos
por `features/comunicacao_escrita.py` (`enviar_pergunta_coordenacao`,
`responder_esclarecimento_coordenacao`, com prévia + `token_confirmacao`; veja
`docs/features/comunicacao_escrita.md`). As ferramentas daqui **nunca** enviam o formulário;
o e2e usa `proibir_envio`.

## Página

- `/sigaa/geral/atendimento_aluno/form.jsf`, h2 "Portal do Discente > Atendimento ao Aluno",
  `div.descricaoOperacao#ajuda` ("A mensagem de resposta será enviada para seu email... Para
  ler a resposta basta clicar no ícone de abrir pergunta."), `div.infoAltRem` com a unidade
  de destino ("Sua Pergunta será enviada para COORDENAÇÃO DO CURSO ..."), o formulário e o
  aviso de campos obrigatórios.
- Sem perguntas: `<i></i><center>Não possui perguntas.</center>` logo após o formulário
  (sem `ul.info`): vira mensagem.
- Com perguntas (não visto na UNIR; JSP `form.jsp`): legenda `div.infoAltRem` ("Ver
  Resposta"/"Ocultar Resposta") e `table.listagem` com `thead` de **`td`** "Pergunta",
  "Status" e uma coluna de ícone. Cada pergunta é uma linha `linhaPar`/`linhaImpar` (título,
  `statusAtendimento.descricao`, link `href="javascript:void(0)"
  onclick="habilitarDetalhes(<id>);"` title "Ver Resposta" com `img#icone_<id>`
  `biblioteca/baixo.gif`) seguida de `<tr><td colspan="3" id="linha_<id>"
  class="detalhesDiscente"></td></tr>` vazio (ignorado). Atalhos: `titulo` (Título,
  Assunto, Pergunta), `data` (Data, Data de cadastro/envio: não existe no JSP), `situacao`
  (Situação, Status, Respondida). Sem tabela e sem o aviso de lista vazia, a ferramenta
  devolve erro de layout em vez de lista vazia.
- Status (`StatusAtendimentoAluno`): 1 = aluno perguntou, 2 = atendente leu, 3 = atendente
  respondeu, 4 = aluno leu (o código público não grava o 4 em lugar nenhum).

## Resposta (`ler_pergunta_coordenacao`)

Escolhe a linha pelo título exato, posição ("1") ou trecho único de qualquer coluna.

- **Fluxo do JSP**: `habilitarDetalhes(id)` faz `getContent("/sigaa/geral/atendimento_aluno/
  tela_aluno.jsf?id=" + id, linha)` (AJAX, GET) e mostra o fragmento na linha seguinte. A
  ferramenta extrai o id do `onclick`/`href` (`habilitarDetalhes(N)`) ou do id `icone_N`
  /`linha_N` e faz `nav.get("/sigaa/geral/atendimento_aluno/tela_aluno.jsf?id=N")`.
- Fragmento `tela_aluno.jsp` (sem breadcrumb): não respondida → `<i><center><strong>Esta
  pergunta ainda não foi respondida.</strong></center></i>` (`respondida: false`, a frase em
  `mensagens`); respondida → `table.visualizacao` (linha `td colspan=2 > h2` "Resposta",
  `th` "Atendente:", "Titulo:", "Pergunta:", "Data/Hora:" = data do atendimento) e, abaixo,
  `table.formulario` com o texto da resposta numa célula sem rótulo (`tbody` dentro de
  `td`, HTML inválido que o lxml reorganiza). Atalhos: `respondida_por` = Atendente (nome do
  servidor exibido), `data_resposta` = Data/Hora, `resposta` = texto do
  `table.formulario`. Outro layout cai na leitura genérica (`parse_detalhe`).
- **Fallback** (linha sem `habilitarDetalhes`/`icone_N`, outra versão do SIGAA): aciona o
  ícone de abrir (link `jsfcljs`, GET ou botão-imagem `input[type=image]`, com rótulo
  "Visualizar/Abrir/Ver..." ou `view.gif`; rótulos de escrita são recusados) e lê o detalhe
  de forma genérica: pares rótulo/valor (`th`+`td`, `td.label`, `dt`+`dd`) e seções
  (`caption`/`legend`/`h3`/`h4` + conteúdo).
- Campos do estudante (Discente, Matrícula, E-mail...) ficam de fora; CPF, telefones e
  e-mails não institucionais são omitidos dos textos (e-mails `@unir.br` são mantidos).

### Efeito colateral (por que não é `SOMENTE_LEITURA`)

`tela_aluno.jsp` chama `${atendimentoAluno.carregarPergunta}` →
`AtendimentoAlunoMBean.getCarregarPergunta()`: carrega a pergunta pelo `id` e, **se o usuário
logado tiver vínculo de servidor ativo** (`getServidorUsuario() != null`), grava
`statusAtendimento = ATENDENTE_LEU` (2) com `getGenericDAO().update(...)`. Para um estudante
sem vínculo de servidor nada é gravado e a tela não marca a pergunta como lida pelo aluno
(o status 4, "aluno leu", não é gravado por essa tela). Para um estudante que também é
servidor, abrir a resposta (pelo navegador ou pela ferramenta) regride o status de uma
pergunta respondida (3) para 2: ela volta à lista de pendentes da coordenação e a própria
tela passa a dizer "ainda não foi respondida". Como a ferramenta não sabe se o usuário tem
esse vínculo, ela é anotada como "muda estado de forma idempotente" e avisa na descrição.

## Sem validação real

Toda a parte com dados: lista de perguntas, `tela_aluno.jsf` e o efeito no status (estrutura
dos JSPs públicos; testada só com HTML sintético). O `getContent` do SIGAA (script comum,
fora do repositório público) foi suposto como GET simples.
