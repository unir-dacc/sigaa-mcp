# Calendário acadêmico

Ferramenta: `calendario_academico(periodo=None, apenas_futuros=False, atualizar=False)`
(módulo `src/sigaa_mcp/features/calendario.py`, somente leitura).

Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do discente (graduação).

## Caminho

1. Portal do discente → menu **Ensino** → **Calendário Acadêmico** (link `jsfcljs` no
   `form#form` do portal; localizado pelo texto visível).
2. Lista de calendários → ícone "Visualizar Calendário Acadêmico" da linha do período.
3. Página de visualização com os prazos.

São 2 POSTs JSF a partir do portal (3 requisições contando o GET do portal).

## Lista de calendários

- URL do POST/resposta: `/sigaa/administracao/calendario_academico/consulta.jsf`.
- Título: `h2.title` "Portal do Discente > Consulta de Calendário Acadêmico".
- `form#form` (`action=/sigaa/administracao/calendario_academico/consulta.jsf`), ocultos
  `form` e `javax.faces.ViewState`.
- `table.listagem` (caption "Lista de Calendários"), com todos os períodos desde 1978:
  - seção por período: `thead > tr.secao > td[colspan=2]` = "Calendário 2026.2";
  - uma ou mais linhas `tr.linhaPar|linhaImpar` por período: 1ª `td` = descrição
    ("CALENDÁRIO GERAL", às vezes "ENSINO A DISTÂNCIA"; alguns períodos antigos têm dois
    "CALENDÁRIO GERAL"); 2ª `td` = `<a id="form:visualizar…" title="Visualizar Calendário
    Acadêmico">` **sem texto** (só `<img src="/sigaa/img/view.gif">`), com
    `jsfcljs(…, {'form:visualizarj_id_N': …, 'id': '<id do calendário>'})`.
- A lista inclui o próximo período (ex.: 2027.1) antes do atual.
- O semestre atual do estudante está no cabeçalho:
  `.painel-usuario-identificacao .matricula` → "Semestre atual: 2026.2".

Escolha do calendário: período pedido (ou o semestre atual do cabeçalho); dentro do
período, a linha cuja descrição contém "GERAL", senão a primeira. O link é localizado pela
linha da tabela (nunca pelo id `form:visualizarj_id_N` nem pelo `id` do calendário).

## Visualização do calendário

- Resposta do POST em `consulta.jsf`; `form#form` com `action=…/calendario_academico/view.jsf`.
- Título: "Portal do Discente > Visualização do Calendário Acadêmico".
- `table.visualizacao` (caption "Dados do Calendário Acadêmico"), linhas `th` (rótulo,
  normalmente terminado em `:`; alguns sem, ex.: "Trancamento de Programa") + `td` (valor).
- Seções: `tr > td.subFormulario[colspan=2]`:
  - (sem seção) Unidade Responsável, Nível de Ensino, Ano/Semestre ("2026/2"), Vigente
    ("Sim"/"Não"), Ano - Período de Férias Vigente ("2026-4"), Ano - Período das Turmas na
    Solicitação ("2027-1"), **Período Letivo**, Período de Férias;
  - Datas para Turmas Regulares: Consolidação de Turmas, Solicitação de Cadastro de Turmas do
    Próximo Período, Cadastro de Turmas, Trancamento de Turmas, Trancamento de Programa,
    Trancamento de Programa a Posteriori;
  - Datas para Turmas de Férias (requerimento, solicitação, cadastro, matrícula);
  - Datas para Turmas de Ensino Individualizado;
  - Datas para Períodos de Matrículas, Rematrícula e Processamentos: Matrícula OnLine,
    Matrícula de Alunos Ingressantes, de Aluno Especial, Extraordinária, Análises,
    Processamento de Matrícula, Ajustes, Rematrícula, Processamento de Rematrícula…;
  - Datas para Períodos de Submissão dos Planos de Docência Assistida.
- Valores de data: `De dd/mm/aaaa até dd/mm/aaaa` (com quebras de linha/espaços).
- Sem data: "Não Definido" (e o erro de digitação **"Não Defindo"** em Matrícula
  Extraordinária).
- HTML malformado: na seção de férias há `<tr>` aninhado dentro de outro `<tr>`; o parser
  percorre todos os `tr` e usa só `th`/`td` filhos diretos.
- Rodapé: link `javascript: history.go(-1)` "<< Voltar". Não havia PDF/arquivo: o
  calendário é HTML. Se o SIGAA passar a servir arquivo (content-type `application/*`) ou só
  links `.pdf`/`verArquivo`, a ferramenta devolve `{"aviso": …, "arquivos": [...]}`.

## Retorno da ferramenta

```json
{
  "periodo": "2030.2", "descricao": "CALENDÁRIO GERAL", "unidade": "…", "nivel": "GRADUAÇÃO",
  "vigente": true,
  "periodo_letivo": {"evento": "Período Letivo", "inicio": "2030-08-05", "fim": "2030-12-16",
                     "texto": "De 05/08/2030 até 16/12/2030", "secao": null},
  "eventos": [{"evento": "Consolidação de Turmas", "inicio": "2030-11-13", "fim": "2030-12-23",
               "texto": "De 13/11/2030 até 23/12/2030", "secao": "Datas para Turmas Regulares"}],
  "nao_definidos": ["Matrícula Extraordinária"],
  "informacoes": {"Ano - Período de Férias Vigente": "2030-4"},
  "mensagens": []
}
```

- `apenas_futuros=true`: mantém eventos com `fim >= hoje` (fuso UTC-4, Porto Velho) e
  acrescenta `referencia` (data usada). O cache guarda o calendário completo; o filtro é
  aplicado depois.
- `periodo` aceita `2027.1`, `2027/1` ou `2027-1`; período inexistente → `{"erro": …}` com os
  períodos mais recentes.
- Cache: `calendario:<periodo|atual>`.
