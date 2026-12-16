# Atividades de Campo (Ensino)

Módulo: `src/sigaa_mcp/features/atividades_campo.py`. Ferramentas:

- `buscar_atividades_campo(titulo=None, data_inicio=None, data_fim=None, turma=None,
  publico_geral=False, apenas_inscricoes_abertas=False, atualizar=False)` (somente leitura;
  envia o formulário de **busca**)
- `inscrever_atividade_campo(atividade, confirmar=False, token_confirmacao=None)` (**escrita**; sem `confirmar=True`
  só devolve uma prévia)

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (portal beta). Ids `j_id_jsp_*` abaixo são só
exemplos: mudam por versão/página e **nunca** são fixados no código.

## O que foi validado no SIGAA real e o que foi modelado

- **Real**: menu, página de busca (`form#formulario`), todos os filtros, envio da busca e a
  lista **vazia**. Nenhuma busca (sem filtros, por título, período 2015–2027, turma, público
  geral, inscrições abertas) devolveu atividades: a UNIR não tinha atividades de campo
  cadastradas visíveis para a conta usada.
- **Modelado** (convenções do SIGAA; sem fonte pública dos JSPs encontrada): a lista com
  atividades, a tela "Visualizar" e o fluxo de inscrição. O código lê tudo de forma
  defensiva (colunas pelo cabeçalho, links pelo rótulo do ícone) e, na dúvida, **para sem
  enviar**. Quando surgirem atividades reais, salve o HTML com `sigaa-debug` e ajuste as
  fixtures sintéticas de `tests/features/test_atividades_campo.py`.

## Caminho

Portal do discente → menu **Ensino > Atividades de Campo** (link `jsfcljs` em `form#form`,
`{'form:j_id_jsp_…_98': …}`). A resposta é
`/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf`, breadcrumb
"Portal do Discente > Inscrever na Atividade de Campo", texto "Nesta tela são realizadas
buscas pelas Atividades de Campo disponíveis". Não há outro item no menu (nem "minhas
inscrições"): por isso **não existe** `minhas_atividades_campo`; a conferência da inscrição é
feita refazendo a busca.

## Formulário de busca (`form#formulario`)

`action=/sigaa/ensino/inscricao_atividade_campo/filtro_atividade.jsf`, urlencoded,
`table.formulario` com `caption` "Buscar Atividade de Campo". Cada filtro é uma linha `tr`
com um checkbox na 1ª célula (o JS marca o checkbox quando o campo é preenchido; o POST
precisa do checkbox `on`):

| Rótulo | Checkbox | Campo(s) |
|---|---|---|
| Título da Atividade: | `formulario:filtroTitulo` | `input text` `formulario:j_id_jsp_…_5` (size 100) |
| Período da Atividade: | `formulario:periodo` | `formulario:Data_de_Inicio_do_Periodo_da_Atividade` e `formulario:Data_de_Fim_do_Periodo_da_Atividade` (dd/mm/aaaa, maxlength 10, calendário MyFaces) |
| Turma Envolvida: | `formulario:turma` | `select` `formulario:j_id_jsp_…_12`: `0` = "--SELECIONE--"; demais = turmas do semestre do estudante, rótulo `"<CÓDIGO> - <Nome>"`, valor = id interno da turma |
| Atividades de Campo para o Público Geral | `formulario:checkfiltroPublicoGeral` | — |
| Atividades de Campo com Inscrições abertas | `formulario:checkfiltroApenasInscricoesAbertas` | — |

Botões: `formulario:botaoConsultar` ("Buscar", `btn btn-primary`) e "Cancelar" (`confirm`).
O código acha cada filtro pelo **texto da linha** e o campo pelo tipo (`text`/`select`), não
pelo `j_id`. Busca sem nenhum filtro é aceita. Período marcado com datas vazias também não
gera erro (volta a lista vazia).

## Lista de resultados

Segundo formulário (`form#j_id_jsp_…_21`, mesma `action`) com
`table.listagem.table.table-striped.table-hover`, `caption.listagem` "Lista de Atividades de
Campo". Vazia: uma linha com `p.vazio` "Nenhuma Atividade de Campo encontrada." (classe
`vazio`, **não** `empty-listing`: o helper do núcleo não a captura; o módulo tem
`mensagens_pagina`). A lista já aparece (vazia) antes da primeira busca.

Com atividades (modelado): cabeçalho `th` lido dinamicamente e casado por texto —
período de inscrição, título, turma/componente, responsável/docente, período/data, local,
vagas, situação; colunas desconhecidas vão para `outros`. Linhas de uma célula sem links são
agrupadoras (`grupo`). Links-ícone `jsfcljs` classificados pelo `title`/`alt`:
"Visualizar…/Detalhes" (leitura; "Visualizar Inscritos" nunca vira inscrição),
"Inscrever-se/Realizar Inscrição" (inscrição; o `confirm('…')` do `onclick` é devolvido na
prévia) e "Cancelar Inscrição" (=> já inscrito). O `id` vem do parâmetro sem `:` do
`jsfcljs` (ex.: `'id':'123'`). Linha sem título ou sem cabeçalho => `SigaaError`.

## Inscrição (`inscrever_atividade_campo`)

1. Sempre: portal → menu → busca **sem filtros** → escolhe a atividade por `id`, índice
   (1, 2, ... dessa busca) ou trecho único do título (sem acentos/maiúsculas).
2. `confirmar=False`: abre só o "Visualizar" (se houver) e lê pares `th`/`td` de
   `table.visualizacao|formulario|subFormulario`; rótulos com requisito/termo/observação/
   exigência/documento vão para `requisitos_e_termos`. Prévia: atividade, id, turma,
   responsável, período (texto + ISO), período de inscrição, local, vagas, situação, se
   aceita inscrição, se já inscrito, texto de confirmação do SIGAA, detalhes e o aviso de
   **compromisso** (não pode ser desfeita pelo MCP). Problemas: sem link de inscrição, já
   inscrito, vagas `0`.
3. `confirmar=True` (sem problemas): clica no link de inscrição (`_clicar_inscricao`). Se a
   resposta tiver um formulário com botão de confirmação (`confirm|inscrev|salvar|...`, que
   não seja Cancelar/Voltar/Buscar) e **qualquer** campo visível (texto, senha, select,
   checkbox de termo, arquivo, textarea), **para** e devolve
   `{"erro", "inscrito": false, "campos", "termos_exibidos", "mensagens_sigaa"}` sem enviar.
   Sem campos, envia o botão (`_enviar_inscricao`). A resposta é interpretada com
   `resultado_operacao`; depois refaz a busca pelo título e devolve `verificacao`
   (`inscrito` true/null + situação). Cache `atividades_campo:` invalidado.

Os e2e (`tests/e2e/test_atividades_campo.py`) não usam `proibir_envio` (a busca é um envio
de formulário); bloqueiam a inscrição em três camadas: `_clicar_inscricao`/
`_enviar_inscricao`, clique em link com rótulo de inscrição e qualquer POST para fora da
página de busca/portal ou com botão de confirmação/inscrição.

## Mensagens

- Lista vazia: `p.vazio` "Nenhuma Atividade de Campo encontrada."
- Aviso global `div.alert-warning` ("O sistema será reiniciado…") é ignorado.
- Se o menu voltar ao portal com `#painel-mensagens .alert-danger` ("Ops! …"), a busca
  devolve lista vazia com a mensagem.

> Toda escrita segue `app.acao_escrita`: a prévia devolve `token_confirmacao` (uso único, 10 min, amarrado aos parâmetros) e a execução exige `confirmar=true` **e** esse token; timeout/falha de rede durante o envio devolve `resultado_incerto: true` (não repita; confira com a consulta indicada).
