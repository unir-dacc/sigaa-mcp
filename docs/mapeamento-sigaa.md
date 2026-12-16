# Mapeamento do SIGAA da UNIR

Levantamento feito em **15/12/2026** no portal do discente, com uma conta de estudante de
graduação. Versão: **SIGAA v4.19.16** (rodapé: "SigBoss1 - v4.19.16"). Stack: JSF 1.2,
RichFaces/Ajax4jsf **3.3.3.Final**, jQuery UI.

> Nenhum dado pessoal foi registrado aqui. Ids `j_id_jsp_*` são apenas exemplos: eles mudam.

## Login

| Item | Valor |
|---|---|
| Tela | `GET /sigaa/verTelaLogin.do` |
| Formulário | `form[name=loginForm]`, `method=post`, `action=/sigaa/logar.do;jsessionid=…?dispatch=logOn` |
| Campos | `user.login` (text), `user.senha` (password) |
| Ocultos | `width`, `height`, `urlRedirect`, `subsistemaRedirect`, `acao`, `acessibilidade` |
| Captcha | não havia |
| Logout | `GET /sigaa/logar.do?dispatch=logOff` |

## Portal do discente (beta)

URL: `/sigaa/portais/discente/beta/discente.jsf`

- Um único formulário: `form#form` com ocultos `form`, `subsistema`, `javax.faces.ViewState`.
- Menu superior: Ensino, Pesquisa, Extensão, Monitoria, Ações Associadas, Biblioteca, Bolsas,
  Estágio, Relações Internacionais, Outros. Todos os itens são `<a href="#" onclick="jsfcljs(…)">`.
- Itens de **Ensino** relevantes: *Consultar Minhas Notas*, *Emitir Histórico*,
  *Emitir Atestado de Matrícula*, *Calendário Acadêmico*, *Consultar Turma*,
  *Observações sobre as minhas Turmas*.
- Atalhos: Histórico acadêmico, Declaração de vínculo, Atestado de matrícula, Avaliação
  institucional.
- **Minhas turmas**: tabela com uma linha de período (`2026.2`) seguida das turmas. Colunas:
  `td.small` (código), nome (link), local, `td.text-center.small` (horário + datas), eventos.
  O link da turma chama `jsfcljs` com `frontEndIdTurma` (id opaco) e é envolto em
  `prevenirDuploClique()`.
- `Ver turmas anteriores` → `/sigaa/portais/discente/turmas.jsf` (GET simples).
- Fórum do curso (tópicos com link JSF).

## Relatório de notas ("Consultar Minhas Notas")

POST JSF a partir do portal. Título: *Relatório de Notas do Aluno(a)*.

- Uma `table.tabelaRelatorio` por período, com `<caption>` = período (`2026.2`, `2026.1`, …).
- `thead th`: Código, Disciplina, Unidade. 1, Unidade. 2, Unidade. 3, Recuperação,
  Resultado, Faltas, Situação. (O parser lê o cabeçalho dinamicamente, então o número de
  unidades pode variar.)
- Linhas `tr.linha.linhaPar|linhaImpar`; notas em `td.nota`, situação em `td.situacao`.
- Valores vazios aparecem como `""` ou `"--"`.

## Turma virtual (AVA)

Após o clique na turma o POST retorna a turma virtual; navegações seguintes vão para
`/sigaa/ava/index.jsf`.

Formulários: `formMenu`, `formAcessarMenu`, `formAcoesTurma`, `formAva`, `formTurma`, …

**Menu lateral** (`div.itemMenu > a`, agrupado por cabeçalhos `itemMenuHeaderTurma`,
`…Alunos`, `…Materiais`, `…Atividades`, `…Relatorios`):

- Turma: Principal, Gerenciar Perfil, Plano de Curso, Participantes, Visualizar Programa,
  Fóruns, Notícias
- Alunos: Frequência, Ver Grupo, Ver Notas
- Materiais: Conteúdo/Página web, Referências, Vídeos, Arquivos
- Atividades: Avaliações, Enquetes, Tarefas, Questionários
- Estatística: Situação dos Discentes, Linha do Tempo

Os itens ficam ocultos (menu recolhido), mas estão no HTML e podem ser "clicados" pelo
`onclick`.

**Página principal**:

- Tópicos de aula: `.topico-aula` > `.titulo` ("Assunto (dd/mm/aaaa - dd/mm/aaaa)") e
  `.conteudotopico` (texto, arquivos, links externos, tarefas com "Inicia em … e finaliza em …").
- Blocos laterais `.blocoDireita` com `.headerBloco`: *Andamento das Aulas*, *Notícias*,
  *Enquete*, *Atividades* (itens "dd/mm Nova tarefa: …"), *Avaliações* ("dd/mm hh:mm" + nome),
  *Mensagens dos Fóruns*. Itens usam `.item`, `.data`, `.descricao`, `.descricao-item`.
- Cabeçalho com nome do aluno, unidade, semestre atual, código e nome da turma.

**Ver Notas** (por turma): quando não há notas, a página mostra a mensagem
"Ainda não foram lançadas notas." Por isso o MCP usa o relatório geral de notas.

**Frequência** ("Mapa de Frequências"):

- `#conteudo table.listing`, colunas *Data* e *Situação* (`Presente` ou `N Falta(s)`).
- Texto após a tabela:
  - `Presenças Registradas: N`
  - `Número de Aulas com Registro de Frequência: N`
  - `Porcentagem de Frequência em relação as Aulas com Registro de Frequência: N%`
  - `Número de Aulas definidas pela CH do Componente: N`
  - `Porcentagem de Frequência em relação a CH: N%`
- Regra exibida: aprovação exige ≥ 75% de presença.

## Outras páginas

Este arquivo cobre o núcleo (login, portal, notas, turma virtual, frequência). O mapeamento
das demais páginas fica junto de cada funcionalidade:

- [`docs/features/*.md`](features/): uma página por feature (tarefas, materiais/download,
  documentos/histórico/atestado, calendário acadêmico, turmas anteriores, notícias e as
  próximas), com caminho no menu, formulários, seletores e mensagens;
- [`docs/inventario-sigaa.md`](inventario-sigaa.md): inventário de todas as funcionalidades
  do portal do discente, observações gerais de navegação (itens GET × `jsfcljs`, textos
  duplicados no menu, "sem dados" com `div.alert-danger`, avisos globais) e o que ainda falta
  mapear.

Convenções que valem para todas as páginas e já estão no núcleo:

- mensagens: `parsers.extract_messages` / `mensagens_por_tipo` (`ul.erros|info|warning`,
  `#painel-mensagens .alert-danger` "Ops! ...", `p.empty-listing`; avisos globais
  `div.alert-warning` e "O sistema será reiniciado..." são ignorados);
- cabeçalho da turma virtual: `#linkCodigoTurma` ("DIN00059 - "), `#linkNomeTurma`,
  `#linkPeriodoTurma` (" - T01 (2026.2 - 6T1234)") → `parsers.cabecalho_turma_virtual`;
- turmas de outros semestres: `GET /sigaa/portais/discente/turmas.jsf` (veja
  `docs/features/turmas_anteriores.md`), usado por `Navegador.abrir_turma(turma, periodo)`;
- datas: "dd/mm/aaaa às HHhMM", "Inicia em ... e finaliza em ...", "De ... até ..." no
  horário de Rondônia (UTC-4) → helpers de data de `parsers.py`.
