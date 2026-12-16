# Feature: diploma

Módulo: `src/sigaa_mcp/features/diploma.py` (+ utilitários em
`features/_consultas_portal.py`). Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal
do discente (beta), conta de graduação **sem diploma, sem lista de concluintes divulgada, fora
do período do fluxo pós-TCC e sem produções acadêmicas**: todas as páginas foram vistas só no
estado vazio. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `diploma_digital(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Impressão de Diploma Digital | 2 |
| `baixar_diploma_digital(pasta=None, indice=1)` | `DOWNLOAD_LOCAL` | idem + ícone "Visualizar Diploma" | 3 |
| `aptos_colar_grau(curso=None, atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Alunos Aptos a Colar Grau | 2 (+1 se pedir curso) |
| `procedimentos_pos_tcc(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Acompanhar Procedimentos após Defesa de TCC | 2 |
| `producoes_academicas(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Produções Acadêmicas > Termo de Autorização | 2 |

Requisições = GET do portal + clique(s). Cache `diploma:*`.

## ⛔ Nunca clicar

"Solicitar Validação de Documentos para Registro de Diploma" (menu Ensino) e, em Produções
Acadêmicas, os ícones "Assinar Termo de Autorização" (`check.png`) e "Alterar Termo de
Autorização" (`alterar.gif`). O download só aceita o ícone "Visualizar"; links com
"assinar/alterar/solicitar/cadastrar/excluir/remover" são recusados.

Desde 16/12/2026, solicitar a validação de documentos e assinar o termo de autorização
existem como **escritas com prévia + confirmação** em outros módulos
([validacao_diploma.md](validacao_diploma.md), [termo_autorizacao.md](termo_autorizacao.md));
este módulo de consulta continua sem clicar nesses itens ("Alterar Termo" não é usado em
nenhum módulo).

## Páginas (estado real visto)

- **Impressão de Diploma Digital**: página interna, h2 "Portal do Discente > Registros de
  Diplomas Digitais Emitidos pela Instituição", `form#form`
  (`action=/sigaa/diplomas/diploma_digital/lista.jsf`), legenda `div.infoAltRem`
  "`view.gif`: Visualizar Diploma", `table.listagem#listagem` caption "Diploma Digital Válido".
  Vazio: `tr > td[style*=italic]` "Nenhum diploma digital encontrado.".
- **Alunos Aptos a Colar Grau**: fora do período **volta ao portal** com
  `#painel-mensagens div.alert-danger` "Ops!" e `ul > li` (sem classe): "Apenas é possível
  acessar a funcionalidade caso a lista tenha sido divulgada/enviada pelo órgão
  responsável." / "Não está no período de divulgação da lista de concluíntes para este
  Ano-Período.".
- **Acompanhar Procedimentos após Defesa de TCC**: fora do período volta ao portal com "Ops!
  Não está no Período Oficial de Implantação do Fluxo de Acompanhar Procedimentos de
  Trabalho de Conclusão de Curso.".
- **Termo de Autorização** (Produções Acadêmicas): h2 "Portal do Discente > Emissão de Termos
  de Autorização de Produções Acadêmicas", `div.descricaoOperacao` com o endereço do
  repositório (`http://www.ri.unir.br`), `form#formListaTermosAutorizacaoPublicacoes`
  (`/sigaa/biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsf`),
  legenda Visualizar/Assinar/Alterar Termo, `table.listagem` caption "Produções Acadêmicas (
  N )". Vazio: `td[colspan=6]` vermelho "Não existem Publicações Acadêmicas"; `tfoot` com o
  botão Cancelar.

## Mensagens "Ops!"

`parsers.extract_messages` lê o `<ul>` sem classe do alerta "Ops!" do portal beta (cada item
vira "Ops! <texto>"), ignora os avisos globais ("O sistema será reiniciado...") e transforma a
página "Comportamento Inesperado!" (`#painel-erro`) numa mensagem de erro
(`parsers.erro_interno`). `_consultas_portal.mensagens` é só ele. `eh_portal` reconhece a volta
ao portal pelos itens de menu.

## Privacidade

- `aptos_colar_grau` devolve só `divulgada`, `na_lista` (compara o nome do cabeçalho do
  portal, `.painel-usuario-identificacao span`, com as células da lista, sem acento/caixa) e
  `total_na_lista`. Nomes e matrículas de terceiros nunca saem do parser.
- Colunas "Matrícula", "Discente", "Nome", "CPF", "E-mail"... são descartadas de todas as
  tabelas (`COLUNAS_PESSOAIS`).

## Sem validação real (formato presumido)

- Diploma com dados: colunas lidas do cabeçalho; download pelo ícone `view.gif` da linha
  (`jsfcljs` ou `href`), salvo como o SIGAA mandar (PDF/XML/HTML) em
  `$SIGAA_DOWNLOAD_DIR/diploma`. `links_verificacao` procura links com
  "verifica/autentic/valida" na página.
- Lista de aptos divulgada: assume `table.listagem` com uma linha por concluinte; se a página
  pedir o curso (`select`), escolhe a opção (`curso`) e envia o formulário (botão que não é
  Cancelar/Voltar) ou devolve `precisa_curso` + `cursos`.
- Fluxo pós-TCC em período: leitura genérica (`table.visualizacao` em `dados`,
  `table.listagem` em `tabelas`).
- Produções acadêmicas com itens: colunas do cabeçalho + títulos dos ícones como
  `acoes_disponiveis` (só informativo).
