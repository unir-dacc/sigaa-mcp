# Plano de curso, programa do componente e datas de avaliações

Módulo: `src/sigaa_mcp/features/plano_curso.py`. Ferramentas (somente leitura, cache de
`SIGAA_CACHE_TTL` por turma):

| Ferramenta | Origem | Retorno |
|---|---|---|
| `plano_de_curso(turma, atualizar=False)` | Turma > Plano de Curso | `{turma, cadastrado, objetivos, metodologia, procedimentos_avaliacao, horario_atendimento, cronograma, avaliacoes, referencias_basicas, referencias_complementares, outros, mensagens}` |
| `programa_componente(turma, atualizar=False)` | Turma > Visualizar Programa | `{turma, codigo, componente, carga_horaria, unidade, tipo, modalidade, ementa, ano_periodo, objetivos, conteudo, competencias, pre_requisitos, co_requisitos, equivalencias, referencias_basicas, referencias_complementares, outros, mensagens}` (ou `{turma, aviso}` se vier um arquivo) |
| `avaliacoes_turma(turma, atualizar=False)` | Atividades > Avaliações | `{turma, avaliacoes: [...], mensagens}` |

Convenções:
- Seção ausente ou vazia → `null` (ex.: "Referências Complementares" sem linhas, "ementa não
  cadastrada"). Listas vazias só em `avaliacoes_turma.avaliacoes` (com a mensagem do SIGAA).
- Datas em ISO 8601 (`data`, `inicio`, `fim`) **e** o texto original (`data_texto`,
  `periodo_texto`); hora em `HH:MM`.
- Textos ricos (metodologia, procedimentos, objetivos) preservam parágrafos (uma linha cada) e
  itens de lista (`- item`); tags inline (`<strong>`) e quebras do código-fonte HTML não
  quebram linha.
- O aviso global "O sistema será reiniciado às 22:00..." (`ul.warning`, em toda página) é
  removido de `mensagens`.
- Rótulos sem campo fixo vão para `outros` (`{rótulo: texto}`), para não perder dados de
  outras instalações do SIGAA.

Requisições: cada ferramenta faz portal (GET) → turma (POST) → item do menu (POST). O detalhe
de cada avaliação **não** é aberto (só repete descrição, data e hora).

## Levantamento

15/12/2026, SIGAA UNIR v4.19, duas turmas da conta: uma com plano cadastrado (cronograma,
2 avaliações, 3 referências básicas, 0 complementares) e uma **sem plano** e **sem
avaliações**. "Visualizar Programa" abriu HTML (página de impressão) nas duas; nenhuma tinha
ementa cadastrada nem pré-requisitos/competências na página. Campos `local`/`observacao` de
avaliações não existem na UNIR (nem na lista nem no detalhe): ficam `null`, mas o parser lê
colunas "Local"/"Observação" se aparecerem.

## Caminho

Portal do discente → turma (`frontEndIdTurma`) → menu lateral (`form#formMenu`, links
`jsfcljs` com `div.itemMenu`) → POST `/sigaa/ava/index.jsf`:
- "Plano de Curso" (painel Turma);
- "Visualizar Programa" (painel Turma);
- "Avaliações" (painel Atividades; o primeiro link `jsfcljs` com esse texto exato).

## Plano de Curso: `/sigaa/ava/PlanoCurso/visualizar.jsf`

```html
<div id="conteudo">
  <div id="painel-erros"><ul class="warning"><li>aviso global</li></ul></div>
  <fieldset><legend>Plano de Curso</legend></fieldset>
  <table class="listagem">                       <!-- pares th/td, sem thead -->
    <caption>Metodologia de Ensino e Avaliação</caption>
    <tr><th>Metodologia:</th><td><p>…</p><ul><li><p>…</p></li></ul></td></tr>
    <tr><th>Procedimentos de Avaliação da Aprendizagem:</th><td>… fórmula da média …</td></tr>
    <tr><th>Horário de atendimento:</th><td>texto</td></tr>
  </table>
  <form action="/sigaa/ava/PlanoCurso/visualizar.jsf">
    <table class="listagem"><caption>Programa</caption>   <!-- ignorada: só um ícone -->
      <tr><th>Programa atual do componente:</th><td><a onclick="jsfcljs(…,'idComponente':'N')">
  </form>
  <table class="listagem" id="listaTopicosAula"><caption>Cronograma de Aulas</caption>
    <thead><tr><th>Início</th><th>Fim</th><th>Descrição</th></tr></thead>
    <tbody><tr class="linhaPar"><td class="data"><div>dd/mm/aaaa</div></td>
      <td class="data"><div>dd/mm/aaaa</div></td><td class="descricao"><div>…</div></td></tr>
  </table>
  <table class="listagem" id="listaAvaliacoes"><caption>Avaliações</caption>
    <thead><tr><th>Data</th><th>Descrição</th></tr></thead>
    <tbody><tr><td class="data">dd/mm/aaaa</td><td class="descricao"><span>…</span></td></tr>
  </table>
  <div class="infoAltRem"><img src="/sigaa/img/destaque.png"/>: Referência consta na biblioteca</div>
  <table class="listagem"><caption>Referências Básicas</caption>
    <thead><tr><th>Tipo de material</th><th>Descrição</th></tr></thead> …
  <table class="listagem"><caption>Referências Complementares</caption> … <tbody></tbody>
```

- Tabelas identificadas por `id` (`listaTopicosAula`, `listaAvaliacoes`) ou pela `caption`;
  colunas lidas pelo cabeçalho. O `div.descricao` do cronograma tem `height:15px` (corte
  visual), mas o texto completo está no HTML.
- `na_biblioteca`: linha com `img[src*=destaque]`.
- Não há "Objetivos" no plano da UNIR (estão no programa); o campo existe para outras
  instalações (`th` "Objetivos").
- **Sem plano**: o SIGAA devolve a página principal da turma (`form#formAva`,
  `div.intro-aval`) com `ul.warning li` "Esta turma ainda não possui um plano cadastrado." →
  `cadastrado: false` e a mensagem.
- Nem `legend` "Plano de Curso" nem as tabelas nem mensagens → `SigaaError` (layout mudou).

## Visualizar Programa: página de impressão (`#relatorio-container`)

Abre na mesma sessão como HTML (`text/html`), sem o menu do portal; o link "Voltar" usa
`history.back()`. Se um dia vier `application/pdf` (ou outro binário), a ferramenta devolve
`{turma, aviso}`.

```html
<div id="relatorio">
  <table class="visualizacao">
    <tr><th>Componente Curricular:</th><td>COD00000 - Nome</td></tr>  <!-- → codigo, componente -->
    <tr><th>Carga Horária:</th><td>60 horas</td></tr>
    <tr><th>Unidade Responsável:</th><td>…</td></tr>
    <tr><th>Tipo do Componente:</th><td>DISCIPLINA</td></tr>
    <tr><th>Ementa:</th><td><i> ementa não cadastrada </i></td></tr>   <!-- → null -->
    <tr><th>Modalidade:</th><td>Presencial</td></tr>
  </table>
  <h3>Dados do Programa</h3>
  <table class="programaRelatorio">
    <tr><td><b>Ano-Período:</b> 2021.2</td></tr>
    <tr><th colspan="2">Objetivos:</th></tr>
    <tr><td class="itemPrograma" colspan="2">…</td></tr>
    <tr><th colspan="2">Conteúdo:</th></tr>
    <tr><td class="itemPrograma" colspan="2">…</td></tr>
    <span id="panelIR"><table class="rich-table" id="listaIndicacoesBasicas">
      <thead><tr><th>Tipo de material</th><th>Descrição</th><th></th></tr></thead>
      <tbody id="listaIndicacoesBasicas:tb"><tr class="rich-table-row"><td>Outros</td><td>…</td>
        <td><form …/></td></tr></tbody></table></span>
  </table>
```

- Rótulos mapeados sem acento/caixa por prefixo: componente, carga horária, unidade, tipo,
  modalidade, ementa, ano-período, objetivo, conteúdo, competência, pré-requisito,
  co-requisito, equivalência; o resto vai para `outros`.
- Referências: tabelas `id^=listaIndicacoes` (`…Complementares` → complementares).
- O `programaRelatorio` está em 2021.2 nas duas turmas: é o programa vigente do componente,
  não o semestre da turma.

## Avaliações: `/sigaa/ava/DataAvaliacao/listar.jsf`

```html
<form action="/sigaa/ava/DataAvaliacao/listar.jsf">
  <fieldset><legend>Datas de Avaliações</legend>
    <div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
    <table class="listing">
      <thead><tr><th>Data</th><th>Hora</th><th>Descrição</th><th></th></tr></thead>
      <tbody><tr class="even|odd"><td class="first width75">dd/mm/aaaa</td>
        <td class="width120">HH:MM</td><td>Descrição</td>
        <td class="icon"><a title="Visualizar" onclick="jsfcljs(…,'id':'N')">…</a></td></tr>
    </tbody></table>
    <!-- vazio --> <p class="empty-listing">Nenhum item foi encontrado</p>
  </fieldset>
```

Detalhe (`/sigaa/ava/DataAvaliacao/mostrar.jsf`, não usado): `ul.form li` com `label`
"Descrição:", "Data da Avaliação:", "Hora da Avaliação:" — mesmos dados da lista.

## Testes

- `tests/features/test_plano_curso.py`: parsers com HTML sintético (plano completo, sem plano,
  seções ausentes, programa com "ementa não cadastrada", avaliações com/sem itens e com
  colunas extras, layout desconhecido) e fluxo no `FakeSigaa` (POSTs do menu, PDF no
  programa, cache, turma inexistente → `{"erro": ...}`).
- `tests/e2e/test_plano_curso.py`: formato no SIGAA real (primeira turma do semestre).
