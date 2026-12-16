# Avisar Ausência do Professor

Módulo: `src/sigaa_mcp/features/ausencia_professor.py`. Ferramentas:

- `turmas_ausencia(turma=None, atualizar=False)` (somente leitura): turmas, campos e, com
  `turma`, docentes e datas de aula oferecidos pelo formulário;
- `avisar_ausencia_professor(turma, data, observacao=None, docente=None, confirmar=False,
  token_confirmacao=None)` (**escrita**; sem `confirmar=True` só devolve uma prévia, com
  `token_confirmacao` amarrado aos valores resolvidos: id da disciplina, id do docente, data e
  observação; a execução exige `confirmar=true` **e** esse token).

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR. Foram feitos só o clique no menu e a recarga
do formulário ao escolher a disciplina (leitura); "Notificar" **nunca** foi clicado. Ids
`j_id_jsp_*` são exemplos e não são fixados no código.

## Caminho

Portal do discente (beta) → menu *Outros* → "Avisar Ausência do Professor" (link `jsfcljs` em
`form#form`; o texto tem espaços nas pontas, `jsf.find_link` normaliza). Resposta:
`/sigaa/ensino/aviso_falta/discente/form.jsf`.

## Página

- `h2`: "Portal do Discente > Avisar Ausência do Professor".
- `div#ajuda.descricaoOperacao`: "A notificação é completamente anônima. Nenhuma informação a
  seu respeito será revelada para qualquer docente. Sua privacidade está garantida. O Chefe do
  Departamento responsável pela disciplina e a PROGRAD receberão sua notificação anônima."
  (devolvido em `destino`).
- `form#formDenuncia` (urlencoded, `action=/sigaa/ensino/aviso_falta/discente/form.jsf`) com
  `table.formulario` (caption "Informações sobre a notificação"); todas as linhas com
  `th.required`:
  - **Disciplina**: `select#formDenuncia:disciplina` com `onchange="submit()"`; opções
    `value=<id opaco da turma>` e texto = nome da disciplina (sem código). A 1ª opção é
    `0` "--> SELECIONE <--";
  - **Professor**: `select#formDenuncia:docente` (`onchange="verificaOutroProfessor()"`, função
    que não está na página); vazio até escolher a disciplina; depois, `value=<id>` e nome;
  - **Data da Aula**: antes da disciplina, `select#formDenuncia:data_vazio` vazio; depois,
    `select#formDenuncia:data` com `value="dd/mm/aaaa"` e texto "Sex, 07 de Agosto de 2026".
    Há **uma opção por aula** (datas repetidas quando há duas aulas no dia) e só aulas **já
    ocorridas** (na conta usada: até a última aula antes de hoje);
  - **Observações**: `textarea#formDenuncia:observacao` (sem `maxlength`);
  - botões `formDenuncia:btn_notificar` "Notificar" e `formDenuncia:btn_cancelar` "Cancelar"
    (com `confirm(...)`); `javax.faces.ViewState`.

Os campos são achados pelo rótulo do `th` (Disciplina/Professor/Data/Observações), com o
`name` como alternativa; o código da turma vem do cruzamento nome ↔ "Minhas turmas" do portal.

## Recarga ao escolher a disciplina (leitura)

O `onchange="submit()"` envia o formulário inteiro (com o ViewState) sem botão; o JSF só
reexibe a página com docentes e datas. A ferramenta reproduz isso com `Navegador.clicar_link`
sobre um `<a onclick="jsfcljs(...)">` sintético com `{'formDenuncia:disciplina': '<id>'}` (o
mesmo POST que o navegador faria, sem o botão Notificar). Por isso a prévia funciona mesmo
com `proibir_envio` no e2e.

## Envio (só no FakeSigaa)

POST urlencoded do formulário recarregado com disciplina, docente, data, observação e
`formDenuncia:btn_notificar=Notificar`, via `Navegador.enviar`. Resultado por
`parsers.resultado_operacao`. Timeout/falha de rede durante o envio devolve
`resultado_incerto: true`: o sigaa-mcp não lista avisos já enviados, então **não** reenviar
sem conferir no próprio SIGAA.

## Validações da ferramenta

- turma pelo código (via portal) ou nome (exato/trecho único, sem acentos/maiúsculas);
- docente: automático se houver um só; com vários, `docente` obrigatório (trecho único);
- data (`dd/mm/aaaa` ou `aaaa-mm-dd`) precisa ser uma das oferecidas;
- observação obrigatória quando o `th` de Observações é `required` (é, hoje).

## Sem validação real

- resposta do "Notificar" (mensagem de sucesso, página de destino, erros de validação do
  servidor) — nenhuma notificação foi enviada;
- o que acontece quando não há turmas (provavelmente volta ao portal com "Ops! ...": a
  ferramenta devolve `disponivel: false` com as mensagens) e se há opção "Outro professor"
  (sugerida pelo nome `verificaOutroProfessor`) com campo de texto extra;
- se o SIGAA limita a quantidade de avisos por aula/estudante ou permite cancelar um aviso
  (o sigaa-mcp não oferece desfazer).
