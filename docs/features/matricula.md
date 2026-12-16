# Matrícula on-line (somente leitura)

Módulo `src/sigaa_mcp/features/matricula.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (graduação), fora do período de matrícula (2026.2 em andamento).

| Ferramenta | Categoria | Origem no menu |
|---|---|---|
| `comprovante_matricula(periodo=None, atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Matrícula On-Line > Ver Comprovante de Matrícula |
| `comprovante_matricula_ferias(atualizar=False)` | `SOMENTE_LEITURA` | ... > Ver Comprovante de Matrícula para Turmas de Férias |
| `comprovante_matricula_suplementar(atualizar=False)` | `SOMENTE_LEITURA` | ... > Ver Comprovante de Matrícula para Turmas Suplementares |
| `baixar_comprovante_matricula(pasta=None, tipo="regular")` | `DOWNLOAD_LOCAL` | qualquer um dos três comprovantes |
| `orientacoes_matricula(atualizar=False)` | `SOMENTE_LEITURA` | ... > Ver Orientações de Matrícula |
| `resultado_processamento_matricula(atualizar=False)` | `SOMENTE_LEITURA` | ... > Ver Resultado do Processamento (+ relatório de cada turma) |
| `plano_matriculas(atualizar=False)` | `SOMENTE_LEITURA` | ... > Meu Plano de Matrículas |
| `turmas_proximo_semestre(componente=None, atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Consultar Turmas do Próx. Semestre |

**Nunca clicar (neste módulo):** "Realizar Matrícula" (regular, férias, suplementar,
extraordinária, flexibilização de pré-requisito), confirmar/solicitar e editar o plano. O
módulo só abre os itens de `ITENS` e recusa qualquer texto começado por Realizar/Confirmar/
Solicitar/Cancelar/Trancar/Excluir/Alterar (`_conferir_item_leitura`); os testes de
integração e o e2e conferem que nenhum desses itens é clicado.

**Escrita em outros módulos (decisão de 16/12/2026):** a matrícula on-line (regular,
suplementar e extraordinárias) é feita por `realizar_matricula`
([matricula_online.md](matricula_online.md)) e a edição do plano por `adicionar_ao_plano`/
`remover_do_plano` ([plano_matriculas_escrita.md](plano_matriculas_escrita.md)), sempre com
prévia + `token_confirmacao`. Matrícula em turma de férias e com flexibilização de
pré-requisito continuam só consulta.

## Menu

Portal beta (`/sigaa/portais/discente/beta/discente.jsf`), `form#form`: todos os itens são
`<a href="#" onclick="jsfcljs(...)">`, localizados pelo **texto exato** (há textos que são
prefixo de outros: "Ver Comprovante de Matrícula" × "... para Turmas de Férias"). Submenu
"Matrícula On-Line": Realizar Matrícula, Realizar Matrícula em Turma de Férias, Realizar
Matrícula em Período Suplementar, Realizar Matrícula Extraordinária (+ Férias/Suplementar),
Realizar Matrícula com Flexibilização de Pré-requisito, **Ver Comprovante de Matrícula**,
**Ver Comprovante de Matrícula para Turmas de Férias**, **Ver Comprovante de Matrícula para
Turmas Suplementares**, **Ver Orientações de Matrícula**, **Ver Resultado do
Processamento**, **Meu Plano de Matrículas**. Fora do submenu: **Consultar Turmas do Próx.
Semestre**. Cada consulta = GET do portal + 1 POST JSF.

## "Sem dados" / fora do período

O POST volta ao **portal** (mesma URL) com:

```html
<div id="painel-mensagens">
  <div class="alert alert-danger alert-dismissible" role="alert">
    <button class="close">...<span class="sr-only">Fechar</span></button>
    <div class="icone">...</div>
    <div class="conteudo"><p><b>Ops!</b></p><ul><li>MENSAGEM</li></ul></div>
  </div>
  <div class="alert alert-warning ...">(aviso global de manutenção: ignorado)</div>
</div>
```

`parsers.extract_messages` (núcleo) lê esse formato e devolve "Ops! MENSAGEM"
(`mensagens_pagina` da feature é só um apelido dele). Mensagens vistas:

- Férias: "O discente selecionado não possui matrículas em componentes do período de férias
  vigente."
- Suplementar: "Não há Calendário Suplementar Vigente."
- Próx. semestre: "A coordenação de curso ainda não realizou nenhuma solicitação de turma
  para 2027.1" (o período é extraído da mensagem).

As ferramentas devolvem a lista vazia + `mensagens`. Sem conteúdo nem mensagem → `SigaaError`
(layout mudou).

## Comprovante de matrícula (= "Ver Resultado do Processamento")

Resposta: `/sigaa/graduacao/matricula/comprovante_solicitacoes.jsf`, página de impressão
(HTML, não PDF; `text/html;charset=ISO-8859-1`, sem `Content-Disposition`). "Ver Resultado
do Processamento" devolve **a mesma página** (byte a byte).

- `#relatorio-container` > `#relatorio-cabecalho` com `span.dataAtual` "Emitido em
  dd/mm/aaaa hh:mm".
- `h3` "Comprovante de Solicitação de Matrícula N° NNNNNN"; `h4` "Período AAAA.P".
- `table.visualizacao.bg-claro`: linhas `td` vazio + `th` (rótulo) + `td` (valor): Matrícula,
  Discente, Curso, Status, Tipo. A ferramenta devolve só curso/status/tipo; a matrícula é
  usada internamente para achar a linha do estudante no relatório do processamento.
- `table.listagem` (caption "Turmas selecionadas"), `thead`: Componente Curricular | Turma |
  Local | Situação. Linhas `tr.linhaPar|linhaImpar`: "CÓDIGO - Nome - 80h", "Turma 01",
  local, e na situação um `<a onclick="window.open('/sigaa/relatorioProcessamento?idTurma=N',
  'resultado', ...)">DEFERIDA</a>`.
- `table.formulario` (grade): `tr.titulo` com Horários | Seg | Ter | Qua | Qui | Sex | Sáb;
  linhas com o horário ("07:50 - 08:40") e `span#<dia>_<slot>` com "---"; linhas vazias
  (`td[colspan=7]`) separam os turnos. As células são preenchidas por JavaScript logo
  abaixo: `var elem = document.getElementById('5_100'); if (elem) { elem.innerHTML =
  'DIN00001'; }`. O parser lê essas atribuições (e também células já preenchidas) e une
  horários seguidos do mesmo componente: `["Qui 13:50-16:20"]`.
- Rodapé: "Para verificar a autenticidade deste documento acesse https://.../sigaa/public",
  `center` "Data de Emissão: dd/mm/aaaa", "Número do Documento: N", "Código de Verificação:
  hex".

`baixar_comprovante_matricula` salva esse HTML com `<meta charset>` e `<base href>` (abre
fora do SIGAA) como `comprovante_matricula[_ferias|_suplementar]_<período>.html` em
`$SIGAA_DOWNLOAD_DIR/matricula`, sem sobrescrever. Se algum dia o SIGAA devolver PDF/anexo,
salva o arquivo como veio (coberto por teste com PDF sintético).

## Relatório do processamento da turma

GET `/sigaa/relatorioProcessamento?idTurma=N` (popup; id lido do `onclick` do comprovante,
nunca fixado). `h1` "Resultado do Processamento de Matrícula" (texto com uma palavra por
linha e entidades HTML).

- "Informações da Turma": tabela de pares `td`/`td`: Componente Curricular, Turma, Horário
  ("6T1234 (05/08/2026 - 16/12/2026)"), Capacidade.
- `table.reservas`: Vagas Reservadas | Ingressantes* | Demais alunos; linha `tr.total`.
- Uma tabela por grupo (caption, ex.: "OUTROS") com `th.no` # | `th.mat` Matrícula |
  `th.nome` Nome | `th.curso` Curso | `th.sit` Situação | `th.tipo` Prior., **com todos os
  alunos processados**.
- "Legenda de Prioridades": I Aluno Nivelado, II Pré-concluinte, III Em Recuperação, III*
  Em Recuperação com prioridade, IV Adiantado, V Cursando componente eletivo.

**Privacidade:** a página lista nome e matrícula de terceiros. A feature usa só a linha do
próprio estudante (posição, situação, prioridade) e o total de linhas; nomes e matrículas de
outros alunos nunca são devolvidos (há teste para isso). Relatório indisponível (HTTP 4xx ou
página inesperada) vira mensagem só naquela turma. Custo: 1 GET por turma do comprovante.

## Orientações de matrícula

Resposta (URL do portal; conteúdo de `/sigaa/graduacao/matricula/turmas_analisadas.jsf`):
`h2` "Portal do Discente > Matrícula de Discente > Matrículas Submetidas",
`div.descricaoOperacao` (texto fixo) e `div.box-secao`s com `div.titulo > h3`:

- "Dados do discente": `dl.dl-horizontal` (Discente "matrícula - nome", Matriz Curricular,
  Currículo) e um botão "Ver histórico" (`jsfcljs`, não usado).
- "Solicitações de matrícula analisadas": `table.table.listagem`, `thead`: (vazio) |
  Componente Curricular | Situação | Submetida em | Analisada em | Analisada por | (vazio).
  1ª coluna: `a[title="Ver Detalhes dessa turma"]` "Turma 01" (`PainelTurma.show(id)`);
  componente `<b><a title="Ver Detalhes do Componente Curricular">CÓDIGO</a> - Nome</b>`;
  situação da solicitação ("SUBMETIDA"); datas `dd/mm/aaaa`; última coluna sem título =
  resultado ("DEFERIDA").
- "Orientação geral de matrícula": `<p>` com o texto (vazio nesta conta).

Segundo o texto da página, orientações negativas trazem "uma observação específica para o
componente"; o parser trata uma linha com menos de 3 células (ex.: `td[colspan=7]`) como
observação da solicitação anterior (**não validado no real**: a conta não tinha
indeferimentos).

## Meu Plano de Matrículas

Resposta (URL do portal; conteúdo de `/sigaa/graduacao/matricula/plano_matricula/
plano.jsf`): `h2` "Portal do Discente > Plano de Matrícula 2026.2", `table.visualizacao`
(mesmos dados do discente do comprovante) e `table.listagem` (caption "Plano de
Matrícula"), `thead`: Turma | Componente Curricular | Cadastrada em | Situação | Analisada
em | Analisada por.

- Seções: `tr > td.subFormulario[colspan=6]` ("Solicitações de Matrícula", "Matrículas sem
  Solicitação pelo Discente").
- Situação: `span.statusProcessamento` "SUBMETIDA" + texto "DEFERIDA" (vira
  `situacao_solicitacao` + `situacao`); matrículas sem solicitação só "MATRICULADO".
- Linha extra após um item: `td` vazio | "Docente(s):" | `td[colspan=4]` "(Usuário:
  <b>NNNNNNNNNNN</b>)". O identificador "Usuário" é removido; sobra só o nome do docente
  (vazio nesta conta).
- Botão `input[type=submit]` "Cancelar" (`form` `plano.jsf`): **nunca enviado**.

## Consultar Turmas do Próx. Semestre

Validado no real **apenas o "sem dados"** ("Ops! A coordenação de curso ainda não realizou
nenhuma solicitação de turma para 2027.1"). A página com turmas **não foi vista**: o parser
procura `table.listagem|listing|tabelaRelatorio` com coluna Componente/Disciplina/Código,
lê o cabeçalho dinamicamente (Código, Componente/Disciplina, Turma, Docente/Professor,
Horário, Vagas/Capacidade, Local), trata linhas de uma célula como seção e devolve também
todas as colunas em `colunas`. O filtro `componente` casa código exato ou trecho do nome,
sem diferenciar acentos (sobre a lista em cache).

## O que ficou sem validação real

- Comprovantes de férias e suplementar com dados (só a mensagem "sem dados").
- Turmas do próximo semestre com dados (layout hipotético, veja acima).
- Orientações com observação negativa e "Orientação geral" preenchida.
- Solicitação indeferida no comprovante/relatório (situações diferentes de DEFERIDA /
  MATRICULADO); `deferida` usa prefixos (INDEFERIDA/NEGADA/CANCELADA... → false;
  DEFERIDA/MATRICULADO... → true; outros → null).
- Durante o período de matrícula as páginas podem ter outro conteúdo (ex.: comprovante com
  turmas "EM ESPERA"/"SUBMETIDA").
