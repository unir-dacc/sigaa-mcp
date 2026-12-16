# Feature: extensao

Módulo: `src/sigaa_mcp/features/extensao.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação com participações em extensão como
membro de equipe e como público-alvo (e nenhuma como discente/bolsista). Nenhum dado pessoal
registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `acoes_extensao(termo=None, ano=None, atualizar=False)` | `SOMENTE_LEITURA` | Extensão > Consultar Ações (busca) | 3 |
| `minhas_acoes_extensao(atualizar=False)` | `SOMENTE_LEITURA` | Minhas Ações como Membro da Equipe + Certificados e Declarações | 4 |
| `planos_trabalho_extensao(atualizar=False)` | `SOMENTE_LEITURA` | Meus Planos de Trabalho | 2 |
| `relatorios_extensao(atualizar=False)` | `SOMENTE_LEITURA` | Meus Relatórios | 2 |
| `resultados_inscricoes_extensao(atualizar=False)` | `SOMENTE_LEITURA` | Visualizar Resultados das Inscrições | 2 |
| `certificados_extensao(incluir_carga_horaria=False, atualizar=False)` | `SOMENTE_LEITURA` | Certificados e Declarações | 2 (+1 por item com CH) |
| `baixar_certificado_extensao(item, pasta=None, documento=None)` | `DOWNLOAD_LOCAL` | Certificados e Declarações > Emitir Certificado/Declaração | 3 |

Cache: `extensao:<ferramenta>[:...]` (TTL padrão). Downloads em
`$SIGAA_DOWNLOAD_DIR/extensao/` com `downloads.salvar_sem_sobrescrever`.

## ⛔ Nunca clicar

"Inscrição On-line em Ações de Extensão" e, em "Meus Relatórios", os ícones
Cadastrar/Editar/Enviar/Cancelar. `abrir_menu` recusa qualquer texto com
inscrição on-line/inscrever/enviar/cadastrar/submeter/cancelar/remover/excluir/editar/alterar.
Também **nunca** é aberta a tela "Visualizar" de participação como **público-alvo**
("Visualizar Dados do Participante"): ela mostra CPF, nome, nome social, data de nascimento,
endereço completo, CEP, e-mail e celular do estudante. Não tem dado da ação nem a CH.

A inscrição on-line existe desde 16/12/2026 como escrita com prévia + confirmação em outro
módulo, `inscrever_acao_extensao` ([inscricao_extensao.md](inscricao_extensao.md)); na UNIR o
menu leva ao login gov.br, então a ferramenta só explica (prévia sem token). Os relatórios de
extensão continuam fora do escopo; este módulo de consulta continua sem clicar nesses itens.

## Menu

`<li><a href="#">Extensão</a><ul>` no menu do portal, todos `jsfcljs` no `form#form`:
Consultar Ações, Meus Planos de Trabalho, Minhas Ações como Membro da Equipe, Meus
Relatórios, Certificados e Declarações, Inscrição On-line em Ações de Extensão, Visualizar
Resultados das Inscrições. "Meus Planos de Trabalho" (Pesquisa/Ações Associadas) e "Meus
Relatórios" (Monitoria) se repetem: o link é procurado dentro do `li` "Extensão"
(`link_menu_extensao`).

## Páginas

- **Consultar Ações** (`form#formBuscaAtividade`, action `/sigaa/extensao/Atividade/lista.jsf`):
  cada filtro tem um checkbox `formBuscaAtividade:selectBusca<X>` que precisa ir `on`
  (o `onchange` do campo o marca no navegador). Usados: `selectBuscaTitulo`/`buscaTitulo`,
  `selectBuscaCodigo`/`buscaCodigo` (ex.: EV001-2025), `selectBuscaAno`/`buscaAno` (vem
  preenchido com o ano atual) e o botão `formBuscaAtividade:btBuscar=Buscar`. Selects vazios
  ou `multiple` sem seleção (`buscaTipoAcao`, `programaEstrategico`) não são enviados, como
  no navegador; `buscaEdital` tem `onchange="submit()"` e não é tocado. Resultado: o
  formulário de novo + `form#form table#listagem.listagem` caption "Ações de extensão
  localizadas (n)": Código | Título (+ `<br/><i>Coordenador(a): ...</i>`) | Unidade | Situação
  (EM EXECUÇÃO, CONCLUÍDA, PROJETO CANCELADO...) | Dimensão Acadêmica | ícones "Visualizar
  Ação" e "Versão para Impressão". Sem termo nem ano, a ferramenta filtra pelo ano atual.
- **Minhas Ações como Membro da Equipe** (`/sigaa/extensao/DiscenteExtensao/atividades_discente.jsf`):
  `table.listagem` Código | Título | Data Cadastro | ícone "Visualizar Ação" (`id` da ação).
  **Não** mostra função, período nem situação: a ferramenta completa função, categoria,
  início e fim com a lista de certificados (casando pelo título) e informa
  `documento_disponivel` (certificado = participação finalizada; declaração = ativa).
  "Visualizar Ação" abre a ação inteira (~200 KB: equipe com nomes de terceiros, orçamento,
  fotos...) e não é usada.
- **Meus Planos de Trabalho** (`/sigaa/extensao/PlanoTrabalho/planos_discente.jsf`):
  `table.listagem` Ação de Extensão | Vínculo | Início | Fim | Situação | 3 ícones. Vazio:
  `td[colspan=7] > font[color=red]` "Usuário atual não participa ou participou como discente
  de ações de extensão."
- **Meus Relatórios** (`/sigaa/extensao/RelatorioBolsistaExtensao/lista.jsf`, h2 "Relatório de
  Discente de Extensão"): `table.listagem` Ação de Extensão | Data Envio | Parecer | 3 ícones.
  Vazio: "Não há ações de extensão ativas onde o usuário atual é bolsista ativo."
- **Visualizar Resultados das Inscrições**: sem inscrição, volta ao **portal** com
  `#painel-mensagens div.alert-danger` "Ops!" + `ul > li` (sem classe) "Você não participou de
  nenhum processo de seletivo de extensão, portanto, não pode visualizar os resultados das
  seleções." (`parsers.extract_messages` devolve "Ops! Você não participou..."; o helper
  `mensagens` do módulo só acrescenta a linha única de `table.listagem` vazia sem cor).
- **Certificados e Declarações** (`/sigaa/extensao/DocumentosAutenticados/lista.jsf`, h2
  "Documentos autenticados de Extensão"; texto: certificados só com a participação
  finalizada, declarações para membros ativos, discente de extensão só após o relatório
  final). Legenda `div.infoAltRem`: Visualizar, Emitir Declaração, Emitir Certificado. Três
  `table.listagem` (caption):
  1. "...como membro de equipe organizadora...": Membro Projeto (**nome; ignorado**) |
     Categoria | Função | Início | Fim | ícones `form:view_membro_equipe_*` (param `idMembro`),
     `form:emitir_declaracao_membro_equipe_*`, `form:emitir_certificado_membro_equipe_*`;
  2. "...como público alvo...": Participante (**nome; ignorado**) | Categoria | Participação
     (OUVINTE, ALUNO(A), PARTICIPANTE, AUTOR(A)...) | Data do Cadastro | Frequência |
     `form:view_participante_*` (**nunca clicado**) e `form:emitir_certificado_participante_*`;
  3. "...como discente...": vazio nesta conta ("Usuário atual não participa...").

  HTML estranho: cada participação é um `tr.linhaPar|linhaImpar` que contém um `thead` com
  `td.subFormulario` (título da ação: `"2026 - TÍTULO"` para equipe, `"PJ001-2024 - TÍTULO"`
  ou `"Mini Atividade - EV001-2025 - TÍTULO"` para público-alvo) e os `th`, seguidos dos `td`
  de dados. O parser lê a tabela em ordem de documento (título → `th` → `td`), sem depender de
  como o lxml reorganiza as tags. `numero` = posição do item na página (1, 2, 3...).
  Itens sem certificado (participação não finalizada, frequência insuficiente) não têm o
  ícone.
- **Visualizar Membro da Equipe** (página de impressão): `table.tabelaRelatorio` com Título
  da Ação, Ano, Coordenador(a), Membro da Equipe, Categoria, Função, **CH Total: "60 hora(s)"**,
  CH Semanal, Data Início, Data Fim. Só "CH Total" é lido.
- **Emitir Certificado/Declaração**: o POST devolve o **PDF direto** (~90 KB, 1-2 páginas) com
  nome e **CPF** do estudante. Textos observados:
  - público-alvo: "participou do evento de extensão X, com carga horária de 35 hora(s),
    coordenado pelo(a) Professor(a) ...";
  - membro da equipe: "... na função de DISCENTE MEMBRO DA EQUIPE, com 60 hora(s) de
    atividades desenvolvidas" ou "com carga horária prevista de 40 hora(s) de atividades"
    (declaração); alguns certificados de equipe citam antes a CH do evento ("com carga
    horária de 4 hora(s)"), por isso para equipe a regex "N hora(s) de atividades" vem
    primeiro.
  O texto é extraído em memória com `pypdf` e só a CH é devolvida.

## Carga horária (`incluir_carga_horaria=True`)

1 requisição por item: membro da equipe → "Visualizar" (CH Total; se faltar, o PDF do
certificado/declaração); público-alvo → PDF do certificado; sem certificado →
`carga_horaria: null` + `observacao`. Todos os cliques saem da mesma página da lista (o
SIGAA aceita o ViewState dela várias vezes); se um clique falhar, a lista é reaberta.
`carga_horaria_total` soma os itens com CH. Com ~20 participações leva ~30 s.

## Validação real (15/12/2026)

- Validado no SIGAA real: as 7 ferramentas pelo servidor MCP (stdio), e2e de formato
  (`tests/e2e/test_extensao.py`), CH de equipe (Visualizar) e de público-alvo (PDF), download
  de um certificado (`%PDF`).
- **Sem validação real** (a conta não tem dados): planos de trabalho, relatórios e resultados
  de inscrições **com** itens (só o estado vazio foi visto; o parser lê os cabeçalhos
  dinamicamente e os resultados devolvem todas as colunas), a 3ª tabela de certificados
  (discente de extensão), busca de ações sem resultado (mensagem do SIGAA não observada),
  certificado de discente de extensão e declaração de público-alvo.
