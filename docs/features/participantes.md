# Participantes e Ver Grupo (turma virtual)

Módulo: `src/sigaa_mcp/features/participantes.py`. Ferramentas (somente leitura, aceitam
`periodo` para turmas de semestres anteriores):

- `participantes_turma(turma, periodo=None, atualizar=False)`
- `ver_grupo(turma, periodo=None, atualizar=False)`

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (DIN00059, DIN00047 e uma turma de 2025.2),
com conferência no JSP público `ava/GrupoDiscentes/ver_grupo.jsp`.

## Privacidade

As duas páginas mostram dados de terceiros: matrícula, login (em geral o CPF), e-mail (em
Ver Grupo), foto e a URL da página pública do docente (com o login). **Nada disso é
devolvido**: só nome, curso (discentes), departamento/formação (docentes) e indicadores
booleanos (`tem_foto`, `pagina_publica`). Os testes (integração e e2e) conferem que não há
sequência de 9+ dígitos, `@`, `login=` nem `verFoto` no JSON devolvido.

## Participantes (`/sigaa/ava/participantes.jsf`)

Caminho: turma → *Turma > Participantes* (`formMenu`, link de texto `Participantes`).

- `form` (id `j_id_jsp_*`) com `fieldset > legend` " Docentes (n)" e " Discentes (n)" (as
  contagens vêm daqui), cada um seguido de uma `table.participantes`.
- Uma pessoa = `td[valign=top]`, precedida da célula da foto (`/shared/verFoto?...` = tem
  foto; `/sigaa/img/no_picture.png` = não tem) e seguida do link "Enviar Mensagem"
  (`Mensagem.show(1, '<login>', ...)`). Duas pessoas por `tr` na lista de discentes; a primeira
  linha é `td.subFormulario`.
- Docente: `strong > a[href^="/sigaa/public/RedirectDocente?login=..."]` + "Departamento:" e
  "Formação:" em `em`.
- Discente: nome em `strong` (com o ícone A4J "Visualizar Perfil" dentro), "Curso:" e
  "Matrícula:" em `em`.
- O parser reaproveita `caixa_postal.parse_participantes` e remonta o resultado sem login.

Retorno: `{turma, total_docentes, total_discentes, docentes: [{nome, departamento, formacao,
pagina_publica, tem_foto}], discentes: [{nome, curso, tem_foto}], mensagens}`. Página sem
`table.participantes` nem legendas: devolve as mensagens do SIGAA se houver; senão
`SigaaError` (layout mudou).

## Ver Grupo (`/sigaa/ava/GrupoDiscentes/ver_grupo.jsf`)

Caminho: turma → *Alunos > Ver Grupo*.

- `form#formAva`; com grupo: `div.descricaoOperacao`, `legend` "Grupo", oculto
  `input#formAva:idNomeGrupo` (nome atual), `span#formAva:grupo` (a4j:outputPanel) com
  `table.formAva`: `th` "Nome do Grupo:" / `td` nome e `th` "Número de Participantes:" / `td`.
- Membros: `table.participantes` com "Curso:", "Matrícula:", "Usuário:" e "E-mail:" (só
  nome e curso são devolvidos).
- Sem grupo: `p.empty-listing` "Caro aluno, você ainda não foi cadastrado em nenhum grupo."
  → `tem_grupo=false`, `grupo=null` e a mensagem.
- `pode_alterar_nome`: há `a[title="Alterar Nome do Grupo"]` (o JSP só o renderiza com
  `permiteAlunoModificarNomeGrupo`, configuração do docente; vem junto de
  `div.infoAltRem` ": Alterar Nome do Grupo"). Nas turmas vistas não havia permissão.
- O diálogo "ALTERAR NOME DO GRUPO" (`div#formAva:panelGrupo`) está sempre no HTML, mesmo
  sem grupo ou sem permissão; veja `grupo_perfil_turma.md`.

## Testes

- `tests/features/test_participantes.py`: HTML sintético com a estrutura real
  (participantes, grupo com/sem permissão, sem grupo, layout desconhecido), integração com
  `FakeSigaa` (turma atual, turma antiga com `periodo`, cache) e verificação de que nenhum
  dado sensível fictício aparece no retorno.
- `tests/e2e/test_participantes.py`: formato e ausência de dados sensíveis no SIGAA real.

## Validação real

`participantes_turma` (turma atual e de 2025.2 com `periodo`) e `ver_grupo` (com grupo, sem
grupo e turma antiga) chamadas pelo servidor MCP real via stdio em 15/12/2026. Não visto:
grupo com permissão para alterar o nome, turma sem docente.
