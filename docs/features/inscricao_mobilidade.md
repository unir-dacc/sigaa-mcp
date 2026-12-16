# Feature: inscricao_mobilidade

Módulo: `src/sigaa_mcp/features/inscricao_mobilidade.py` (reaproveita `mobilidade._abrir` e
`mobilidade.buscar_inscricoes`; questionário em `_formulario_inscricao`). Mapeado em
**16/12/2026** no SIGAA da UNIR v4.19.16 (lista sem editais) e nos JSPs públicos
(`relacoes_internacionais/edital_mobilidade/lista.jsp`, `inscricao_mobilidade/form.jsp`,
`InscricaoMobilidadeMBean`). Decisão do usuário (16/12/2026): o MCP pode fazer essa inscrição.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `editais_mobilidade_abertos(incluir_fechados=False, atualizar=False)` | `SOMENTE_LEITURA` | Relações Internacionais > Mobilidade > Editais de Mobilidade > Realizar Inscrição (lista) | 2 |
| `inscrever_edital_mobilidade(edital, respostas=None, documentos=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | ícone "Realizar Inscrição" > botão "Realizar Inscrição" | prévia 3; execução +1 multipart + 3-5 (conferência) |

Cache `mobilidade:inscricao:editais`; a execução invalida `mobilidade:*`.

## Páginas

- **Lista** (`iniciaInscricao` → `editalMobilidadeMBean.listar`, só lista): `form#formListaEditais`
  (filtros) e um segundo form (`j_id_jsp_*`) com a legenda (Visualizar Edital / Realizar
  Inscrição) e `table.listagem` caption "Lista de Editais de Mobilidade" cujo cabeçalho é
  `thead > tr > td > strong` (não `th`): Título do Edital | Programa de Mobilidade | Tipo de
  Mobilidade | Período de Inscrições ("dd/mm/aaaa hh:mm a dd/mm/aaaa hh:mm") | Status (PUBLICADO
  em verde) | ícones `visualizarEdital` e **`realizarInscricao`** (`selecionarEdital`, parâmetro
  `id`). `inscricoes_abertas` = agora dentro do período exibido. Real: "Ops! Não foram
  encontrados resultados para a busca com estes parâmetros.".
- **Formulário** (`selecionarEdital`: recusa sem vagas, fora do período ou já inscrito — "Você
  já está inscrito no edital X." — e só abre a tela): `form#form` `multipart/form-data`, "Dados
  do Edital de Mobilidade" (Programa, Tipo, Título, Período, Vagas), arquivos do edital
  (`:tbEquipe`, só descrição), "Descrição e Orientações aos Candidatos" (`td.texto`) e, se o
  edital tiver, o questionário padrão (inclusive perguntas de arquivo = os **documentos**).
  Botões: **"Realizar Inscrição"** (`realizarInscricao`: valida as respostas e grava a inscrição
  com status SUBMETIDA; volta à lista com "Operação realizada com sucesso") e "Cancelar".
- Conferência: `mobilidade.buscar_inscricoes` (Visualizar Inscrição/Processo de Mobilidade).

## Regras

Problemas (sem token): fora do período; sem ícone; mensagem ao abrir o formulário; pergunta
obrigatória sem resposta ou inexistente; arquivo obrigatório ausente; documentos num edital sem
pergunta de arquivo; campo desconhecido. `documentos` = {número ou trecho da pergunta:
caminho}; cada arquivo passa por `preparar_upload` antes de acessar o SIGAA e vai no token pelo
SHA-256. Inputs de arquivo sem anexo vão vazios, como no navegador.

## Sem validação real

Validado no real (16/12/2026): lista vazia e erro legível da prévia (MCP stdio + e2e). **Não
visto no real**: lista com editais, formulário, questionário/documentos e resposta da
inscrição (modelados pelos JSPs; `FakeSigaa`).
