# Turmas anteriores

Módulo: `src/sigaa_mcp/features/turmas_anteriores.py` (ferramentas). O parser
(`parsers.linhas_turmas_anteriores`, `parse_turmas_anteriores`, `escolher_turma_anterior`,
`cabecalho_turma_virtual`) e a abertura da turma (`Navegador.abrir_turma_anterior`) ficam no
núcleo, porque `Navegador.abrir_turma(turma, periodo)` os usa para **qualquer** ferramenta por
turma (frequência, tarefas, materiais, notícias...) em semestres anteriores. Mapeado em
**15/12/2026** (SIGAA v4.19.16, UNIR), conta de graduação. Nenhum dado pessoal registrado; ids
`j_id_jsp_*` são exemplos e mudam.

## Ferramentas

| Ferramenta | Retorno |
|---|---|
| `listar_turmas_anteriores(periodo=None, atualizar=False)` | lista de `{periodo, codigo, nome, turma, carga_horaria, horario}` |
| `turma_virtual_anterior(turma, periodo=None, atualizar=False)` | mesmo formato de `turma_virtual` (`parse_turma_virtual`): `{turma, topicos, blocos}` |

- Filtro `periodo` sem resultados → `{"erro": "Nenhuma turma no período X. Períodos: ..."}`.
- `turma` aceita código (`DIN00059`), nome exato ou trecho do nome. Código vence nome.
- Disciplina cursada em mais de um período sem `periodo` → `{"erro": "... ambígua (informe o
  período). Opções: ..."}` (nada é aberto no SIGAA).
- O campo `turma` do retorno da turma virtual é `"<código> - <nome> (<período>)"`.

## Caminho

Portal do discente → "Ver turmas anteriores" (link simples, não JSF):

```
GET /sigaa/portais/discente/turmas.jsf
```

`nav.get(...)` garante o login (e refaz se a sessão caiu), sem precisar passar pelo portal.

## Página "Todas as Turmas Virtuais"

Apesar do nome do link, a página lista **todas** as turmas, inclusive as do semestre atual,
em ordem decrescente de período.

- `form` com id/name `j_id_jsp_*_2`, `action=/sigaa/portais/discente/turmas.jsf`, oculto com o
  próprio id e `javax.faces.ViewState` (no fim do form).
- `table.listagem` com `<caption>` "Todas as Turmas Virtuais (N)". O `<thead>` aparece **dentro**
  do `<tbody>` (HTML inválido do SIGAA; o lxml mantém assim).
- Cabeçalho (lido dinamicamente): `Disciplina`, `Turma`, `CH Total`, `Horário`, coluna vazia
  (link).
- Linha de período: `tr.destaque.no-hover > td.periodo[colspan=6]` com "2026.2". As linhas
  seguintes pertencem a ele.
- Linha de turma: `tr.linhaPar|linhaImpar`:
  - `td` 1: `"<CÓDIGO> - <Nome>"` (com espaços/quebras extras);
  - `td` 2: turma (`01`, `02`...; o MCP devolve `T01`, como no cabeçalho da turma virtual);
  - `td` 3: carga horária (`80h`);
  - `td` 4: horário, com datas nos períodos recentes (`6T1234 (05/08/2026 - 16/12/2026)`) ou
    só o código de horário nos antigos (`5T1234`);
  - `td` 5: `<a title="Acessar Turma Virtual">` com `onclick` = `prevenirDuploClique()` +
    `jsfcljs(document.getElementById('<form>'), {'<form>:j_id_jsp_*_4[j_id_N]': ...,
    'frontEndIdTurma': '<id opaco>', 'inciadoPelaBusca': 'true',
    'paginaListaTurmasOrigem': '/portais/discente/turmas.jsp'}, '')`.
- O mesmo código pode aparecer em mais de um período (disciplina refeita).
- Acima da lista há tabelas sem classe com dados do discente (ignoradas).
- Sem turmas: não observado; o parser aceita "Nenhuma turma" no texto como lista vazia e,
  sem tabela nem essa frase, lança `SigaaError` (layout mudou).

## Abrir uma turma antiga

"Clicar" no link da linha (`Navegador.clicar_link`) faz `POST /sigaa/portais/discente/turmas.jsf`
e a resposta (sem redirecionar, URL continua `turmas.jsf`) já é a página principal da turma
virtual, com a mesma estrutura descrita em `docs/mapeamento-sigaa.md` (`.topico-aula`,
`.blocoDireita`...). O `frontEndIdTurma` é lido da página a cada navegação (nunca fixado).

Cabeçalho da turma virtual, usado para conferir que a turma aberta é a pedida:

```html
<div class="dados-menu" id="nomeTurma">
  <p id="linkCodigoTurma">DIN00000 - </p>
  <p id="linkNomeTurma">Nome da Disciplina</p>
  <p id="linkPeriodoTurma"><span> - T01 </span> (2024.1 - 5T1234)</p>
</div>
```

Se o código ou o período do cabeçalho não baterem com a linha escolhida, a ferramenta devolve
erro em vez de dados de outra turma.

## Mensagens observadas

- Aviso global em `extract_messages`: "O sistema será reiniciado às 22:00 ..." (aparece em
  qualquer página nesse horário; não é específico desta feature).
