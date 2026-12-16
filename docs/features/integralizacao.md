# Feature: integralizacao

Módulo: `src/sigaa_mcp/features/integralizacao.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `integralizacao(atualizar=False)` | `SOMENTE_LEITURA` | Portal clássico (GET) → quadro "Dados Institucionais"/"Integralizações"; cabeçalho do portal beta como alternativa | 2 |
| `componentes_pendentes(curriculo=None, atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Consultas Gerais > Consultar Estrutura Curricular + Consultar Minhas Notas | ~7 |

Ambas são somente leitura: só GETs e cliques de consulta/busca (nenhum formulário que grave
dados). Os retornos **não** trazem nome, matrícula, CPF nem e-mail, embora essas páginas os
exibam.

## Resumo de integralização

### Portal clássico (fonte principal)

`GET /sigaa/portais/discente/discente.jsf` (portal antigo). Mesmo com o usuário no layout
beta, a página é servida com o cabeçalho beta **e** o conteúdo antigo, sem trocar a preferência
de layout (a troca é outra URL, `/sigaa/portal/discente/beta/layout`, que **não** é usada).

`div#agenda-docente` com `<h4> Dados Institucionais </h4>` e uma `table` de pares
`<td>Rótulo:</td><td>valor</td>`:

| Rótulo | Devolvido? |
|---|---|
| Matrícula | **não** (dado pessoal) |
| Curso | sim — `NOME DO CURSO/UNIDADE - CIDADE - GRAU - TURNO` (ex.: `... - BACHARELADO - MT`) |
| Nível | sim (`GRADUAÇÃO`) |
| Status | sim (`ATIVO`...) |
| E-Mail | **não** (dado pessoal) |
| Entrada | sim (`AAAA.P`) |

Na mesma tabela: "Índices Acadêmicos" (MC, IRA, MCN, IECH, IEPL, IEA, IEAN, IECHP em
`<acronym>`; ignorados aqui, veja `indices_academicos`) e "Integralizações:":

```html
<tr><td> CH. Obrigatória Pendente </td><td align="right"> 120 </td></tr>
<tr><td> CH. Optativa Pendente </td>   <td align="right"> 80 </td></tr>
<tr><td> CH. Total Currículo </td>     <td align="right"> 4000 </td></tr>
<tr><td> CH. Complementar Pendente </td><td align="right"> 200 </td></tr>
<tr><td colspan="2"><div style="... width: 75.1234...%; background: silver;">&nbsp;</div></td></tr>
<tr><td colspan="2" align="center"> 75% Integralizado </td></tr>
```

O percentual com casas decimais vem do `width` da barra (arredondado para 2 casas); o texto
"75% Integralizado" fica em `textos_originais`. O menu dessa página é JSCookMenu (não
`jsfcljs`), por isso a navegação continua a partir do portal beta.

### Cabeçalho do portal beta (alternativa)

Sempre presente no portal beta (`/sigaa/portais/discente/beta/discente.jsf`):

- `.painel-usuario-identificacao`: 1ª `div` "Olá, NOME" (**ignorada**), 2ª `div` sem classe
  com o curso resumido ("Nome Do Curso - Bacharelado"), `div.matricula` "Semestre atual:
  <span>AAAA.P</span>".
- `li.detalhes-usuario-ch > table`: "CH. obrigatória pendente", "CH. optativa pendente",
  "CH. total do currículo" (sem a complementar).
- `.progress-bar` com texto " 75% ". **Atenção**: `aria-valuenow` vem fixo em 60 e não reflete
  o progresso; o módulo usa o texto.
- `td.detalhes-usuario-matricula` e `td.detalhes-usuario-nome`: dados pessoais, ignorados.

O módulo lê as linhas de CH pelo rótulo (`tr` com 2 `td`, rótulo começando com "CH."), então
funciona com os dois layouts. Sem nenhuma linha de CH → `SigaaError` (layout mudou).

O **currículo** (código da estrutura curricular) não aparece em nenhuma dessas páginas: ele é
devolvido por `componentes_pendentes` (`curriculo.codigo`).

## Componentes obrigatórios pendentes

### 1. Consultar Estrutura Curricular

Menu Ensino > Consultas Gerais > "Consultar Estrutura Curricular" (`jsfcljs` no `form#form`
do portal beta) → `/sigaa/geral/estrutura_curricular/busca_geral.jsf`.

`form#busca` (action `busca_geral.jsf`):

| Campo | Tipo | Uso |
|---|---|---|
| `busca:checkCurso` + `busca:curso` | checkbox + select (~180 cursos de todos os campi) | curso; o `onchange` do select submete o form para carregar as matrizes (não é necessário) |
| `busca:checkMatriz` + `busca:matriz` | checkbox + select (vazio até escolher o curso) | não usado |
| `busca:checkCodigo` + `busca:codigo` | checkbox + texto | código da estrutura (parâmetro `curriculo`) |
| `busca:somenteAtivas` | checkbox, **marcado** por padrão | desmarcado quando `curriculo` é informado (o currículo do estudante pode estar inativo) |
| `busca:btnBuscar` / `busca:btnCancelar` | submit "Buscar" / "Cancelar" | envia só "Buscar" |

Checkbox sem atributo `value` é enviado como `"on"` (como o navegador).

**Escolha do curso**: o texto das opções é `NOME/UNIDADE - CIDADE - GRAU` e o curso de
"Dados Institucionais" é o mesmo texto + ` - TURNO`. O módulo escolhe a opção mais longa que é
prefixo do curso (comparação sem acento/maiúsculas) e guarda o resto (turno, ex.: `mt`).

### 2. Lista de estruturas

`form#resultado` (action `/sigaa/graduacao/curriculo/lista.jsf`), `table.listagem` com
caption "Lista de Estruturas Curriculares Encontradas (n)"; cabeçalho em `thead > tr > td`:
Cód, Ano-Período, Matriz Curricular (`NOME - Presencial - TURNO`), Situação (`CONSOLIDADA`...)
e ícones `a[title=Detalhar]`, `a[title="Relatório da Estrutura Curricular"]`,
`a[title="Declaração de Prazo Máximo"]` (`jsfcljs` com `'id': '<id interno>'`).

Desempate quando há mais de uma linha: (1) matriz que termina com o mesmo turno do curso;
(2) abre até 3 relatórios e fica com o de "Carga Horária Mínima" igual à "CH. total do
currículo" do portal; (3) senão devolve erro listando as opções e pedindo `curriculo`.

### 3. Relatório da Estrutura Curricular

Clique no ícone → página de relatório (`lista.jsf`, layout de impressão, com
`#divAutenticacao`):

- `h3.tituloTabela` "Dados da Estrutura Curricular" + `table.formulario` com `th`/`td`:
  Código, Matriz Curricular, Unidade de Vinculação, Município de funcionamento, "Período Letivo
  de Entrada em Vigor" (`AAAA . P`), "Carga Horária Mínima" (`4000h`), sob "Carga Horária
  Obrigatória": "Subtotal de CH de Aula", "Subtotal de CH de Orientação...", "Total", depois
  "Carga Horária Optativa Mínima", "Carga Horária Complementar Mínima", "Carga Horária EAD
  Total", "Carga Horária Máxima de Componentes Eletivos", "Carga Horária Máxima por Período
  Letivo" e "Prazo Para Conclusão (em semestres)" (tabela interna Mínimo/Médio/Máximo).
- Componentes numa tabela interna, por seção:
  - `tr.tituloRelatorio` (título da seção): "Componentes Optativos", "Componentes
    Complementares", "1º Nível", "2º Nível"...
  - `tr.header`: `td[colspan=2]` "Componente Curricular", "CH Detalhada", "Tipo", "Natureza".
  - `tr.componentes`: `td` código, `td` "Nome - 60h", `td` "60h Aula" (ou "80h Orientação
    Acadêmica/Profissional"), `td > small` tipo (DISCIPLINA, TRABALHO DE CONCLUSÃO DE CURSO,
    ATIVIDADE INTEGRADORA DE FORMAÇÃO...), `td > small` natureza (OBRIGATORIO, OPTATIVO,
    COMPLEMENTAR).
  - `tr` com "CH Total: NNNh" ao fim de cada seção.

### 4. Cruzamento com o relatório de notas

Relatório de notas do núcleo (`client.html_relatorio_notas` + `parsers.parse_relatorio_notas`,
2 requisições). Um obrigatório é considerado cumprido se alguma situação começa com APROVAD,
APROVEITAD, DISPENSAD, CUMPRI, INCORPORAD, TRANSFERID ou CONCLU. Os demais são candidatos:

- `em_andamento`: registro no semestre atual sem situação (ou MATRICULADO/EM ESPERA);
- `sem_aprovacao`: cursado sem aprovação (ex.: REPROVADO);
- `nao_cursado`: sem nenhum registro.

**Limitação**: o relatório de notas **não** mostra componentes integralizados por
aproveitamento, equivalência ou dispensa (no mapeamento, vários obrigatórios "sem nota" já
estavam integralizados). Por isso a soma é conferida com a "CH obrigatória pendente" do SIGAA:

| Situação | `pendentes` | `conferido` |
|---|---|---|
| soma de todos os candidatos = CH pendente | todos | true |
| soma só dos `em_andamento` = CH pendente | só os em andamento (os outros vão para `integralizados_sem_registro_de_nota`) | true |
| não confere | em andamento; o resto em `possivelmente_pendentes` | false (observação sugere o histórico) |
| SIGAA não informou a CH pendente | todos | false |

No mapeamento real a conferência bateu exatamente (CH pendente = componentes em andamento).

### Caminho mais preciso (não implementado)

O histórico ("Emitir Histórico") lista os componentes obrigatórios pendentes, mas é **PDF**;
ler o texto exigiria uma dependência nova (ex.: `pypdf`). Fica como evolução se a conferência
falhar com frequência.

## Mensagens

- Busca sem resultado: lista vazia → erro "Nenhuma estrutura curricular encontrada...".
- Páginas internas podem trazer `ul.erros`/`ul.info` (repassadas na mensagem de erro).
