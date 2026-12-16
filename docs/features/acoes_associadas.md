# Feature: acoes_associadas

Módulo: `src/sigaa_mcp/features/acoes_associadas.py` (reaproveita os helpers de
`pesquisa_ic.py`: `link_menu`, `mensagens`, leitura de tabelas e gravação do documento).
Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do discente (beta), conta de
graduação **sem** planos nem certificados de Ações Associadas. Nenhum dado pessoal aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `acoes_associadas(termo=None, ano=None, atualizar=False)` | `SOMENTE_LEITURA` | Ações Associadas > Consultar Ações Associadas (+ busca) | 3 |
| `planos_acoes_associadas(atualizar=False)` | `SOMENTE_LEITURA` | Ações Associadas > Meus Planos de Trabalho | 2 |
| `certificados_acoes_associadas(atualizar=False)` | `SOMENTE_LEITURA` | Ações Associadas > Certificados e Declaracões | 2 |
| `baixar_certificado_acao_associada(item, pasta=None)` | `DOWNLOAD_LOCAL` | idem, ícone Emitir Declaração/Certificado | 3 |

Cache `acoes_associadas:*`. A consulta envia o formulário de busca (leitura); nenhuma outra
ação é feita.

## Menu

Seção `Ações Associadas` do portal beta, três links `jsfcljs` (POST para o portal):
"Consultar Ações Associadas", "Meus Planos de Trabalho" (mesmo texto em Pesquisa e
Extensão: o primeiro `jsfcljs` com esse texto é o da Extensão, porque o de Pesquisa é GET) e
"Certificados e Declaracões" (grafia do SIGAA; Extensão tem "Certificados e Declarações").
Os links são escolhidos pela seção (`pesquisa_ic.link_menu`).

## Páginas

- **Consultar** (`/sigaa/projetos/ProjetoBase/lista.jsf`, h2 "Portal do Discente > Consultar
  Ações Acadêmicas Integradas"): `form#form` `table.formulario` caption "Busca por Ações
  Acadêmicas Integradas". Cada critério tem um checkbox `form:selectBusca*` + campo:
  Título (`form:buscaTitulo`), Ano (`form:buscaAno`, pré-preenchido com o ano atual),
  Período (`form:dataInicio`/`form:dataFim`), Edital, Área CNPq, Unidade, Coordenador
  (`form:buscaNome` + hidden `form:buscaServidor`, autocompletar), Situação, Ação
  (renovação/projeto novo), Financiamento e Dimensão acadêmica (checkboxes `j_id_jsp_*`).
  Envio: botão `form:btBuscar` ("Buscar"). O módulo desmarca todos os `selectBusca*` e
  marca só título/ano pedidos. Resultado: `form#form_lista`, `table#listagem.listagem`
  caption "Ações acadêmicas localizadas (n)": Nº Inst. | Título | Unidade | Situação |
  ícones (Visualizar Ação, Visualizar Orçamento Consolidado, Versão para impressão; todos
  `jsfcljs` com `id`). Há `<tr></tr>` vazios entre as linhas. Sem resultados (real): mesma
  página com `#painel-mensagens div.alert-danger` "Ops!" `ul > li` "Não foram encontrados
  resultados para a busca com estes parâmetros." (não capturado por
  `parsers.extract_messages`: usamos `pesquisa_ic.mensagens`).
- **Meus Planos de Trabalho** (`/sigaa/projetos/PlanoTrabalho/planos_discente.jsf`):
  legenda Visualizar Ação (`view.gif`) / Visualizar Discente (`businessman_view.png`) /
  Visualizar Plano (`report.png`); `table.listagem` caption "Lista de participações como
  discente das Ações Ações Associadas (Planos de Trabalho)": Ação | Vínculo | Início | Fim |
  Situação | 3 ícones. Vazio (real): `<td colspan=7><font color=red>` "Usuário atual não
  participa ou participou como discente de Ações Associadas."
- **Certificados e Declarações**
  (`/sigaa/projetos/DeclaracaoCertificado/certificados_declaracoes_discente.jsf`, h2 "...
  Declarações e Certificados de Participação em Projetos de Ações Associadas"): legenda
  Visualizar (`extensao/businessman_view.png`), Emitir Declaração (`comprovante.png`), Emitir
  Certificado (`certificate.png`). `table.formulario` caption "Certificados e Declarações
  disponíveis" contendo `table#form:dtAvaliacoes.subFormulario` caption "Certificados e/ou
  Declarações de Membro do Projeto" (Projeto | Função | 3 ícones) e, depois,
  `table.subFormulario` caption "Certificados e/ou Declarações dos Planos de Trabalho"
  (Ação | Vínculo | Início | Fim | Situação | 3 ícones). Vazio (real): `tbody` vazio e
  `<tr><td> </td></tr>`, **sem mensagem** do SIGAA (o módulo devolve "Nenhum certificado ou
  declaração disponível.").

## Identificadores

`certificados_acoes_associadas` numera um item por link de emissão: `membro1`, `membro2`...
(membro do projeto) e `plano1`... (planos de trabalho); `documento` é `declaracao` ou
`certificado` (pelo `title`/`alt` ou pelo ícone). `baixar_certificado_acao_associada` aceita
também parte do título, se identificar um único documento.

## Validação real

- ✅ Consultar (busca por ano com resultados e por título sem resultados), Meus Planos e
  Certificados no estado vazio.
- ⚠️ **Planos e certificados com dados** e a **emissão** (PDF ou HTML?) não foram vistos:
  a conta não tem participação. As linhas com dados foram modeladas pelos cabeçalhos e
  legendas reais e pelo SIGAA_MAIS (extensão pública que reestiliza essas páginas e
  identifica as ações pelos ícones `comprovante`/`certificate`/`businessman_view`/
  `view.gif`). Supõe-se que os ícones de emissão sejam `<a onclick="jsfcljs(...)">` (como
  nas demais listas de certificados do SIGAA) e que o POST devolva o arquivo; se devolver
  uma página, a ferramenta lança erro com as mensagens do SIGAA.
