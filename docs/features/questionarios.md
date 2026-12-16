# Questionários e enquetes (turma virtual)

Módulo: `src/sigaa_mcp/features/questionarios.py`. Ferramentas:

- `listar_questionarios(turma, atualizar=False)` (somente leitura; **nunca** abre um questionário)
- `listar_enquetes(turma, atualizar=False)` (somente leitura; abre só a tela de resultado)
- `votar_enquete(turma, enquete, opcao, periodo=None, confirmar=False, token_confirmacao=None)` (**escrita**; sem `confirmar=True`
  só devolve uma prévia)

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

### Para quem for implementar "responder questionário" (fora do escopo agora)

Não foi possível ver nada além da listagem vazia. O que procurar quando houver um
questionário (sem clicar no ícone de responder, que pode iniciar uma tentativa):

- na listagem: ícone/link de responder/iniciar (`acoes`), colunas de tentativas restantes e
  tempo limite (aparecem em `outros`), nota/situação;
- a legenda de ícones (`div.infoAltRem`) acima da tabela, se houver, diz o significado de
  cada ícone;
- o clique de "responder" provavelmente leva a uma tela de confirmação/instruções (tempo,
  tentativas) antes de iniciar: mapear essa tela com cuidado e **parar** nela; o envio
  precisa seguir o padrão de escrita (prévia + `confirmar`).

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

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
