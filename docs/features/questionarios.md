# Questionários e enquetes (turma virtual)

Módulo: `src/sigaa_mcp/features/questionarios.py`. Ferramentas:

- `listar_questionarios(turma, atualizar=False)` (somente leitura; **nunca** abre um questionário)
- `listar_enquetes(turma, atualizar=False)` (somente leitura; abre só a tela de resultado)
- `votar_enquete(turma, enquete, opcao, periodo=None, confirmar=False, token_confirmacao=None)` (**escrita**; sem `confirmar=True`
  só devolve uma prévia)
- `responder_questionario(turma, questionario, respostas, periodo=None, confirmar=False, token_confirmacao=None)` (**escrita**,
  consome tentativa; veja "Responder questionário" abaixo)

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR. **Limitação importante**: na conta usada,
nenhuma turma (2 do semestre + 39 anteriores, de 2023.1 a 2026.1) tinha questionário ou
enquete. Só o **estado vazio** foi visto no SIGAA real; as listagens com itens, a tela de
resultado e o formulário de voto foram implementados de forma defensiva (cabeçalhos lidos
dinamicamente, ações reconhecidas pelo `title`/texto do ícone) e testados só com HTML
sintético. Quando aparecer uma turma com questionário/enquete, salve o HTML com
`sigaa-debug caminho --turma X "Questionários"` (ou `"Enquetes"`) e ajuste os parsers/fixtures.

## Questionários

Caminho: turma → menu lateral *Atividades > Questionários* (`formMenu`, link de texto
`Questionários`).

Página real (vazia): `form#formAva` com `action=/sigaa/ava/QuestionarioTurma/listarDiscente.jsf`,
`fieldset > legend "Questionários"` e `p.empty-listing` "Nenhum item foi encontrado.".

Com itens (esperado, não visto): `table` dentro do mesmo `fieldset` (padrão das listagens da
turma virtual: `table.listing`, `thead th`, linhas `tr.even|odd`, ícones `a[onclick*=jsfcljs]`
com `title`). O parser:

- acha colunas pelo cabeçalho: título (`Título`/`Questionário`/`Nome`), `Início`, `Fim`
  (`Término`/`Encerramento`), `Período`/`Prazo`/`Data` (as duas datas numa coluna), `Nota`/
  `Resultado`, `Situação`/`Status`; o resto vai para `outros` (ex.: `Tentativas`, `Tempo
  limite`, `Duração`);
- datas `dd/mm/aaaa` com hora opcional (`HH:MM` ou `HHhMM`) viram ISO 8601 com `-04:00`;
  `periodo_original` guarda o texto; fim sem hora = 23:59;
- `aberto` pelo período; `respondido` pela coluna de situação ou, na falta dela, pelos ícones
  (`Visualizar respostas/resultado` → `true`; só `Responder/Iniciar` → `false`; nenhum →
  `null`);
- `acoes` lista os rótulos dos ícones da linha **sem clicar** neles; linha de uma célula logo
  abaixo vira `descricao`.

Estrutura real da listagem com itens, segundo o JSP público `ava/QuestionarioTurma/
listarDiscente.jsp` (fontes do SIGAA publicados no GitHub): `div.infoAltRem` (": Responder",
": Visualizar resposta submetida"), `table.listing` com colunas **Título | Início | Fim** e
dois ícones `h:commandLink` (o `title` fica na `img`): "Responder" (`corrigir.png`, só
renderizado dentro do período de entrega) e "Visualizar resposta submetida" (`view.gif`,
**sempre** presente). Por isso este último não indica que o questionário foi respondido
(`respondido` fica `null` sem coluna de situação). Tentativas e tempo **não** aparecem na
listagem.

## Responder questionário (`responder_questionario`)

Modelado a partir dos JSPs `visualizarQuestionario.jsp` e `formResponderQuestionario.jsp`
e do bean `QuestionarioTurmaMBean` (métodos `iniciarResponderQuestionario`,
`responderQuestionario`, `submeterRespostas`), com fixtures de teste sintéticas na mesma
estrutura. **Nunca visto no SIGAA da UNIR** (a conta não tem questionários).

### Fluxo no SIGAA

1. Ícone "Responder" da listagem → `iniciarResponderQuestionario`: **só lê** (questionário,
   tentativas já feitas, resposta em andamento) e mostra a tela de instruções
   (`visualizarQuestionario.jsp`, form `j_id_jsp_*`):
   - aviso "Ao clicar no botão 'Acessar Questionário' sua tentativa já será contabilizada";
   - descrição (`div` com `border:1px solid #CCC`), regra da nota ("nota de sua última
     tentativa" / "melhor tentativa" / "média de suas tentativas");
   - "Inicia em <data> às HhM e finaliza em <data> às HhM";
   - uma de: "Este questionário permite N tentativa(s) e você ainda tem M tentativa(s)
     restante(s).", "Você iniciou uma resposta mas não a finalizou. Ainda há tempo de
     enviá-la." ou "Você não pode responder este questionário." (+ `ul.warning` com o motivo);
   - botões "Acessar Questionário", "<< Voltar aos Questionários", "Visualizar Resultado".
2. "Acessar Questionário" (`responderQuestionario`) **conta a tentativa** (grava a resposta
   com a data de início; o cronômetro é `duracao` minutos a partir dela) e abre
   `formResponderQuestionario.jsp`:
   - `div#relogio` + `<script>var tempoRestante = <segundos>;</script>`;
   - `form#form` com `table#form:dataTableQuestionario` (rich:dataTable); por questão uma
     célula com `span.pergunta` "N. título", `span.descricaoPergunta` (HTML) e um campo:
     `form:dataTableQuestionario:<i>:unicaEscolha` (radios, `label[for]`),
     `...:multiplaEscolha` (checkboxes), `...:respostaVf` (radios `true`/`false`, rótulos
     Verdadeiro/Falso), `...:respostaDissertativaLimiteCaracteres` (textarea; limite em
     `span[id$=limiteCampoCaracteres]` + "palavras"/"caracteres") ou `...:respostaNumerica`;
   - questões podem ser **sorteadas/embaralhadas** e as alternativas também
     (`misturarPerguntas`, `misturarAlternativas`);
   - botões: "Enviar" (`form:enviarRespostas`), "Sair do Questionário"; no modo "uma questão
     por vez": "<< Questão Anterior", "Última Questão", "Próxima Questão >>" e, na última,
     "Enviar" (`form:enviarRespostasUlt`);
   - um `a4j:poll` salva as respostas a cada 5 minutos (ignorado pela ferramenta).
3. "Enviar" (`submeterRespostas`): confere prazo, tempo da tentativa e se todas as questões
   foram respondidas; sucesso = "Suas respostas foram enviadas com sucesso!" e a tela de
   resultado. Chamar "Acessar Questionário" de novo dentro do tempo retoma a mesma tentativa.

### O que a ferramenta faz

- **Prévia** (`confirmar=false`): abre a turma, a listagem e, se houver o ícone "Responder",
  a tela de instruções (só leitura, item 1). Devolve período, tentativas permitidas/restantes,
  tentativa em andamento, regra da nota, descrição e as respostas que serão enviadas, com o
  aviso de que confirmar vai **INICIAR** a tentativa e **ENVIAR**. As questões não aparecem
  (só depois de iniciar). Problemas (recusa sem iniciar): respostas vazias/mal formadas,
  sem ícone "Responder" (fora do período), sem botão "Acessar Questionário", "não pode
  responder" ou 0 tentativas restantes.
- **Confirmada** (`confirmar=true` **e** o `token_confirmacao` da prévia, amarrado a turma,
  período, título do questionário e respostas; sem token válido nada é iniciado): "Acessar
  Questionário" → lê as questões → `casar_respostas`:
  - chave = número ("1", "Questão 2") ou enunciado/título (exato, depois trecho único; sem
    acento e sem caixa); valor = texto da alternativa (exato, depois trecho único) ou letra
    ("b", "b)") na ordem exibida; lista ou "a; c" na múltipla escolha; V/F/Verdadeiro/Falso;
    texto (com limite de caracteres/palavras) na dissertativa; número na numérica;
  - qualquer problema (chave sem questão ou ambígua, duas chaves para a mesma questão,
    alternativa inexistente/ambígua, questão sem resposta, tempo esgotado) → **não envia** e
    devolve `{"erro", "enviado": false, "tentativa_iniciada": true, "problemas", "questoes"
    (número, título, enunciado, tipo, alternativas "a) ...", limite), "tempo_restante_segundos"}`.
    **A tentativa fica iniciada** (o cronômetro corre); refazer as respostas e chamar de novo
    dentro do tempo retoma a mesma tentativa;
  - tudo certo → POST do `form#form` com os campos (checkboxes repetem o nome) + "Enviar";
    `resultado_operacao` ("sucesso" → `confirmado_pelo_sigaa=true`; `ul.erros` → recusa).
  - modo "uma questão por vez": avança com "Próxima Questão >>" preenchendo cada questão cuja
    chave se refere só a ela; na última, confere tudo e só então "Enviar". Se não casar, não
    envia (as respostas já preenchidas ficam salvas na tentativa iniciada).
- Cache `questionarios:` invalidado após executar. Numeração/letras valem para a ordem
  exibida no momento do envio: com embaralhamento, prefira enunciado e texto da alternativa.
- `ver_questao_questionario` **não existe**: ver as questões exige iniciar a tentativa.
- `FormSubmission.data` é `dict`; para repetir o nome do campo (múltipla escolha) o módulo
  usa `CamposRepetidos` (subclasse de `dict` cujo `items()` inclui pares extras).

## Enquetes

Caminho: turma → *Atividades > Enquetes*. Página real (vazia): `form#j_id_jsp_…_295` com
`action=/sigaa/ava/Enquete/listar.jsf`, `fieldset > legend "Enquetes"`, `p.empty-listing`
"Nenhum item foi encontrado". A página principal da turma também tem o bloco lateral
"Enquete" (`div.blocoDireita`), vazio: `<center>Nenhuma enquete encontrada</center>`.

Com itens (esperado, não visto): `table` no `fieldset`. O parser:

- pergunta (`Pergunta`/`Enquete`/`Título`/`Descrição` ou primeira célula), período como nos
  questionários (`Prazo` com duas datas também funciona), coluna `Votou`/`Situação` se houver;
- `pode_votar` = há ícone com "Votar"/"Voto"; `ja_votou` pela coluna, ou `true` quando está
  aberta, sem "Votar" e com ícone de resultado; senão `null`;
- `resultado`: para cada enquete com ícone de resultado (`Resultado`/`Visualizar`), abre a
  tela (só leitura) e lê a primeira tabela com linhas "opção | votos | %".

### Votar (`votar_enquete`)

1. Abre a listagem, escolhe a enquete pela pergunta (exata ou trecho único) e clica no ícone
   "Votar" (se não existir: problema "encerrada ou já votada").
2. Na tela de voto procura um `form` com `input[type=radio]` (opções = `label[for]` ou texto
   ao redor) e um botão `input[type=submit|button]` com valor "Votar" (ou um link jsfcljs
   "Votar"). Sem formulário → devolve as mensagens do SIGAA (ex.: "já votou").
3. Opção escolhida por texto exato, número (1, 2, ...) ou trecho único.
4. **Sem `confirmar`**: prévia (enquete, opções, opção escolhida, problemas, aviso de que o voto
   normalmente não pode ser alterado). **Com `confirmar=True`**: POST do formulário com o radio
   marcado + o botão, interpreta `ul.info` ("sucesso"/"registrado"/"computado") ou `ul.erros`,
   invalida o cache `enquetes:`.

Nunca validado no real: nenhum voto foi enviado (o e2e só pede a prévia, com
`Navegador.enviar` bloqueado, e foi pulado por falta de enquete aberta).

## Testes

- `tests/features/test_questionarios.py`: estado vazio (cópia da estrutura real), listagens
  sintéticas (colunas Início/Fim, Período/Situação, Prazo com duas datas), resultado,
  formulário de voto (botão submit e link jsfcljs), prévia sem envio, voto confirmado,
  recusado, sem formulário, opção inválida; a listagem de questionários nunca faz POST na
  página do questionário.
- `tests/e2e/test_questionarios.py`: listagens das turmas atuais (formato) com `clicar_link`
  e `enviar` bloqueados; prévia de voto se houver enquete aberta.
- `tests/features/test_questionarios_responder.py`: listagem no formato do JSP, tela de
  instruções, formulário com os 5 tipos de questão, modo "uma questão por vez", casamento de
  respostas (sucesso e todos os problemas), POST com checkboxes repetidos; integração:
  prévia sem iniciar nem enviar, recusas sem iniciar, envio confirmado (corpo conferido),
  respostas que não casam (iniciada, não enviada), tempo esgotado, recusa do SIGAA ao acessar
  e ao enviar.
- `tests/e2e/test_questionarios_responder.py`: só prévia (`proibir_envio`); pulado sem
  questionário aberto.

## O que ficou sem validação real (responder questionário)

Tudo além da listagem vazia: a listagem com itens, a tela de instruções, o formulário de
respostas, o modo "uma questão por vez", a resposta do "Enviar" e as mensagens de erro
foram modelados pelos fontes públicos do SIGAA (versão do repositório não necessariamente
igual à 4.19.16 da UNIR) e testados só com HTML sintético. Quando aparecer um questionário,
salve a listagem e a tela de instruções com `sigaa-debug caminho --turma X "Questionários"`
(o ícone "Responder" só abre as instruções; **não** clique em "Acessar Questionário") e
confira os parsers. Nenhuma tentativa foi iniciada e nenhuma resposta enviada no SIGAA real.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
