# Avaliação Institucional

Módulo: `src/sigaa_mcp/features/avaliacao_institucional.py`. Ferramentas:

| Ferramenta | Categoria | O que faz |
|---|---|---|
| `formulario_avaliacao_institucional(avaliacao=None, atualizar=False)` | somente leitura | avaliações disponíveis + estrutura do formulário (perguntas, escalas, turmas/docentes, comentários, respostas já salvas, progresso) |
| `rever_avaliacao_anterior(avaliacao=None, atualizar=False)` | somente leitura | lista das avaliações já respondidas; com `avaliacao`, as respostas dadas |
| `resultado_avaliacao_institucional(atualizar=False)` | somente leitura | resultado liberado (tabelas genéricas) ou a mensagem do SIGAA |
| `observacoes_turmas(atualizar=False)` | somente leitura | consulta; para estudantes o SIGAA responde "Acesso Negado" |
| `preencher_avaliacao_institucional(respostas, comentarios=None, finalizar=False, avaliacao=None, confirmar=False, token_confirmacao=None)` | **escrita** | prévia sem `confirmar` (com `token_confirmacao`); "Salvar" (`finalizar=False`) ou "Finalizar" (`finalizar=True`) |

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR, **fora do período de preenchimento**.

## Menu

Portal do discente (beta) > **Ensino > Avaliação Institucional** (`form#form`, links `jsfcljs`):

- `Preencher a Avaliação Institucional` (também o atalho `Realizar Avaliação institucional`);
- `Rever a Avaliação Anterior`;
- `Consultar o Resultado da Avaliação`;
- `Observações sobre as minhas Turmas`.

O portal também tem o módulo `/sigaa/verPortalAvaliacao.do` (GET, ícone "inativo" para
estudantes): não usado.

## Lista de avaliações (Preencher) — validado no real (vazia)

POST do menu → página com `form#form` `action=/sigaa/avaliacao/calendario/lista.jsf`,
`h2` "Portal do Discente > Lista de Avaliações Institucionais", `div.descricaoOperacao`
("Abaixo estão listadas as Avaliações Institucionais disponíveis para preenchimento...") e
legenda `div.infoAltRem` (`seta.gif`: "Preencher Avaliação Institucional").

`table.formulario` com `caption` "Lista de Avaliações Institucionais"; cabeçalho em
`thead > tr > td`: **Ano-Período | Formulário | Perfil Entrevistado | Ensino à Distância |
Período de Resposta | (ícone)**. Fora do período o `tbody` vem **vazio** (sem mensagem). No
`tfoot`, botão "Cancelar" (não usado). O parser lê o cabeçalho dinamicamente; o período
"dd/mm/aaaa à dd/mm/aaaa" vira `inicio`/`fim` ISO e `no_prazo`.

Com avaliação disponível (não visto na UNIR; estrutura de outra instituição com o mesmo
SIGAA): linha com `a[onclick=jsfcljs(...{'form:...','id':'<n>'})]` + `img[title="Preencher
Avaliação Institucional"]`. O clique pode abrir uma tela intermediária (`h2` "Avaliação
Institucional", link "Preencher Avaliação") antes do questionário; a ferramenta clica nela se
existir. Já respondida: `#painel-erros ul.erros li` "Avaliação Institucional já realizada.".

## Formulário — estrutura validada pela tela "Rever" (real)

`form#form` (`/sigaa/avaliacao/view_discente.jsf` na tela "Rever"; no preenchimento,
esperado `/sigaa/avaliacao/discente.jsf`). `h2` "... > Questionário da Avaliação da Docência
pelo Aluno", `div.descricaoOperacao` (na tela "Rever": "Você está visualizando a avaliação do
ano-período ... (anterior), não sendo possível alterá-la."), `input[name=aba]` oculto.

- `div#dimensoes-avaliacao-<id>` com abas YUI (`.ytab-strip`, "Dimensão 1"...) e um
  `div.aba` por dimensão com `h3` (ex.: "Avaliação do Professor pelo Aluno", "AVALIAÇÃO DA
  INSTITUIÇÃO PELO DISCENTE").
- Faixa de grupo: `table > tr[style*="background-color: #FFFFE4"]` com número ("1.1") e
  texto (enunciado do grupo).
- **Perguntas por turma** (nota): `table.turma` com uma célula por turma
  (`a[onclick="PainelTurma.show(<idTurma>)"][title="<siape> - <docente>"]`, texto = código da
  turma), seguida de uma `table` por pergunta: `tr.pergunta.linhaPar|linhaImpar`, 1ª célula
  "1.1.1. <texto>" e um `select name="p_<idPergunta>_<idDocenteTurma>"` por turma, na mesma
  ordem das colunas. Escala: `""` (vazio), `10`..`0` e `-1` = "N/A".
  Turmas com mais de um docente (outra instituição): linha com o link da turma na 1ª célula
  e um `acronym[title="<siape> - <docente>"]` por docente; tratado pelo parser.
- **Múltipla escolha**: `table` cujo 1º `tr` (sem classe) traz "1.1.1. <enunciado>" em
  `td[colspan=12]`; cada alternativa é um `tr.pergunta` com `input name="p_<idPergunta>"
  value="<idAlternativa>"` (checkbox desabilitado na tela "Rever"; no preenchimento pode ser
  radio ou checkbox), a letra ("a)") e o rótulo. Alternativas com texto livre ("Sim, qual?",
  "Outros?", "Vou contribuir...") têm `input type=text name="c_<idPergunta>" maxlength=60`.
- **Comentários** (`div.aba#comentario`, `h3` "ESPAÇO DESTINADO PARA COMENTÁRIOS
  OPCIONAIS"): "Realizou trancamento de disciplina(s) neste período letivo?" (texto na tela
  "Rever"; no preenchimento é tratado como pergunta se vier como radio); por turma, checkbox
  sem `name` (só mostra o campo) + texto "<turma> - <docente>" + `textarea name="obs_<id>"`
  com limite de 600 caracteres no `onkeyup` (`length > 600`); "Comentários gerais" (`h5`) +
  `textarea name="form:j_id_jsp_..."`. Em turmas com vários docentes (outra instituição):
  `select name="opcao_tmd_<id>"` (Nenhum/docente/Todos) + `textarea name="obs_tmd_<id>"`.
- **Botões** (preenchimento, não visto na UNIR): `table.botoes` com links `jsfcljs`
  "Salvar" e "Finalizar" (o parser aceita também `input type=submit`). Pelo manual do SIGAA,
  "Salvar" guarda as respostas para edição até o fim do prazo e "Finalizar" grava em
  definitivo. Sucesso esperado: "Avaliação Institucional cadastrado(a) com sucesso!".

Na UNIR há dois formulários: "AVALIAÇÃO DO PROFESSOR PELO ALUNO" / "AVALIAÇÃO DOCENTE PELO
DISCENTE" (só notas por turma) e "AVALIAÇÃO INSTITUCIONAL DISCENTE" (≈40 perguntas de
múltipla escolha em eixos + uma nota por turma).

## Rever a Avaliação Anterior — validado no real

`form#j_id_jsp_..._1` `action=/sigaa/avaliacao/calendario/lista_anterior.jsf`, `h2` "...
Lista de Avaliações Institucionais Anteriores"; `table.formulario` igual à lista acima, **sem**
a coluna "Perfil Entrevistado"; ícone `a#<form>:rever...` (`jsfcljs` com `id`) +
`img[title="Rever Avaliação Institucional"]`. O clique abre `view_discente.jsf`
(somente leitura, campos `disabled`, sem botões).

## Consultar o Resultado / Observações — validado no real

- Resultado sem dados: volta ao portal com `#painel-mensagens > div.alert-danger` contendo
  `p > b "Ops!"` e `ul > li` "Não há resultados liberados para consulta.". Com resultados:
  não visto; a ferramenta devolve as tabelas da página (cabeçalhos dinâmicos).
- Observações: página de erro com `td.erro` "Acesso Negado / Usuário Não Autorizado".

Mensagens: `parsers.extract_messages` do núcleo lê o "Ops!" real do portal beta (itens
do `ul` sem classe, devolvidos como "Ops! <texto>"), `ul.sucesso` e `td.erro` ("Acesso
Negado"); o módulo não tem mais leitor de mensagens próprio.

## Preenchimento (`preencher_avaliacao_institucional`)

1. Abre o formulário pelo mesmo caminho de leitura (lista → linha → [tela intermediária]).
2. Casa `respostas`: chave = número ("1.1.1"), id ("2883"), nome do campo ou trecho único do
   texto; "pergunta|turma" restringe a uma turma/docente. Valor = valor da escala, rótulo,
   letra ou trecho único; em pergunta por turma, valor único = todas as turmas, ou objeto
   `{turma_ou_docente: opção}`; texto livre com `{"opcao": ..., "texto": ...}`.
   `comentarios`: `"geral"` ou turma/trecho do rótulo; limite contado no charset do SIGAA.
3. Qualquer pergunta/turma/opção que não case vira `problemas` e **nada** é enviado.
   `finalizar=True` exige todos os campos respondidos. Mais de uma alternativa marcada na
   mesma pergunta ainda não é suportada por este módulo (o `FormSubmission` do núcleo já
   aceita lista como valor, ou seja, chave repetida; falta só montar a resposta).
4. POST: `jsf.form_fields` do formulário (mantém respostas já salvas) + respostas novas +
   parâmetros do botão ("Salvar" ou "Finalizar"). Resposta interpretada por
   `parsers.resultado_operacao` (sucesso / `ul.erros` / alerta "Ops!").
5. Confirmação via `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único,
   10 min) amarrado à avaliação escolhida, ao título do formulário, a `finalizar` e aos
   valores resolvidos de cada campo (`plano.valores`); confirmar exige `confirmar=true` **e**
   esse token. Timeout/falha de rede no POST devolve `resultado_incerto: true` (não repita;
   confira com `formulario_avaliacao_institucional(atualizar=true)`).

## O que ficou sem validação no SIGAA real

- A lista com avaliação disponível, a tela intermediária, o formulário editável (tipo dos
  inputs de múltipla escolha: radio x checkbox; a pergunta de trancamento), os botões e as
  mensagens após Salvar/Finalizar. Se abrir o formulário já marca a avaliação como
  "iniciada" no SIGAA também não foi possível verificar (as implementações públicas
  consultadas indicam que nada é gravado antes de "Salvar").
- A página de resultado com dados.

Quando o período abrir: `sigaa-debug caminho "Preencher a Avaliação Institucional"` (e o
clique da linha) salva o HTML em `dumps/`; confira `parse_formulario` e ajuste as fixtures
sintéticas de `tests/features/test_avaliacao_institucional.py`.
