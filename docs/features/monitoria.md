# Feature: monitoria

Módulo: `src/sigaa_mcp/features/monitoria.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), com uma conta de graduação **sem nenhuma participação
em monitoria** (todas as páginas pessoais foram vistas só no estado vazio, e a busca de
projetos não devolveu nenhum projeto da UNIR). As listas com dados foram modeladas pela
estrutura vazia real + capturas de tela públicas de manuais do SIGAA de outras instituições
(mesmo produto, UFRN); veja "Sem validação real" abaixo. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `projetos_monitoria(termo=None, ano=None, atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Consultar Projetos (busca) | 3 |
| `meus_projetos_monitoria(atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Meus Projetos de Monitoria (+ Visualizar Monitoria) | 1 + 1 por projeto (máx. 5) |
| `relatorios_monitoria(atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Meus Relatórios | 2 |
| `resultado_selecao_monitoria(atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Visualizar Resultado da Seleção | 2 |
| `certificados_monitoria(atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Meus Certificados > Certificados de Projetos / do SID | 4 |
| `baixar_certificado_monitoria(item, pasta=None)` | `DOWNLOAD_LOCAL` | ícone "Emitir Declaração"/"Emitir Certificado" | 3 a 5 |

Cache: `monitoria:projetos:<termo>:<ano>`, `monitoria:meus`, `monitoria:relatorios`,
`monitoria:resultado`, `monitoria:certificados`. O download não usa cache. Arquivos em
`$SIGAA_DOWNLOAD_DIR/monitoria` (`certificado_monitoria_<projeto>_<data>.pdf`), sem
sobrescrever.

## ⛔ Nunca clicar

Inscrever-se em Seleção de Monitoria, Cadastrar Dados Bancários, Aceitar ou Recusar
Monitoria, Cadastrar Nova Frequência / Atividades do Mês, Cadastrar Relatório Final / de
Desligamento, Alterar/Enviar/Remover Relatório. `ACOES_PROIBIDAS` recusa qualquer link ou
ícone com esses rótulos (também usado por `estagio`), mesmo que pedido explicitamente a
`link_icone`. Os ícones disponíveis numa linha aparecem só como informação
(`acoes_no_sigaa`).

Desde 16/12/2026, inscrever-se na seleção e aceitar/recusar a convocação existem como
**escritas com prévia + confirmação** em outro módulo (`inscrever_selecao_monitoria`,
`responder_convocacao_monitoria`: [inscricao_monitoria.md](inscricao_monitoria.md)). Dados
bancários, frequência e relatórios continuam fora do escopo; este módulo de consulta continua
sem clicar em nenhum desses itens.

## Menu (portal beta)

```
Monitoria
├── Consultar Projetos                 jsfcljs  (o "Consultar Projetos" de Pesquisa é GET)
├── Meus Projetos de Monitoria         GET /sigaa/monitoria/DiscenteMonitoria/meus_projetos.jsf
├── Meus Relatórios                    jsfcljs  (Extensão também tem "Meus Relatórios")
├── Meus Certificados
│   ├── Certificados de Projetos       jsfcljs
│   └── Certificados do SID            jsfcljs
├── Inscrever-se em Seleção de Monitoria   ⛔
└── Visualizar Resultado da Seleção    jsfcljs
```

`link_no_menu(html, ("Monitoria", "Meus Certificados", "Certificados do SID"))` acha o link
pelo caminho de seções (`li > a|span` com o rótulo da seção), o que resolve os textos
repetidos sem depender da ordem dos links. Aceita `jsfcljs` e GET; `abrir_menu` faz o clique
certo.

## Páginas

Todas as internas têm `<h2>Portal do Discente > ...</h2>` (breadcrumb), o alerta global
`div.alert-warning` ("O sistema será reiniciado...", ignorado) e, quando há ícones, a legenda
`div.infoAltRem` (`<img src=X/>: Rótulo`). Os ícones das linhas são identificados pelo
`title`/`alt` ou, sem eles, pela imagem da legenda (`rotulos_legenda` + `link_icone`).

### Consultar Projetos (real)

`/sigaa/monitoria/ProjetoMonitoria/consultar_projeto.jsf`, h2 "Consultar Situação dos
Projetos de Ensino", `form#formBusca` > `table.formulario` caption "Busca por Projetos". Cada
linha: checkbox `formBusca:selectBuscaX` + rótulo + campo (nomes `formBusca:j_id_jsp_*`,
localizados pela linha do checkbox):

| Checkbox | Campo |
|---|---|
| `selectBuscaTitulo` | texto (Título do Projeto) |
| `selectBuscaTipoProjeto` | select (MONITORIA E/OU PAMQEG, PAMQEG, PROJETO DE MONITORIA, PROJETO DE TUTORIA) |
| `selectBuscaServidor` | `formBusca:nome` + `formBusca:idServidor` (autocomplete AJAX) |
| `selectBuscaEdital` | select |
| `selectBuscaAno` | texto (padrão: ano atual) |
| `selectBuscaSituacao` | select (EM EXECUÇÃO, CONCLUÍDO, ...) |
| `selectBuscaCentro` | `formBusca:nomeCentro` + `formBusca:idCentro` (autocomplete) |
| `selectBuscaComponente` | `formBusca:codigo` (+ `disciplina`/`id`, autocomplete) |

Botões: "Buscar" e "Cancelar" (este nunca é enviado). A ferramenta usa título (ou código do
componente, se o termo parecer um código) e ano. Antes da busca a página já mostra
`center > i` "Nenhum Projeto localizado". Sem resultado: alerta "Ops! Não foram encontrados
resultados para a busca com estes parâmetros." (por ano e por tipo de projeto, na UNIR, em
15/12/2026).

**Resultado com dados (modelado)**: `table.listagem` com caption "Projetos Encontrados (n)";
o parser lê o cabeçalho dinamicamente (Ano, Título, Tipo, Coordenador(a), Situação, Edital,
Unidade... qualquer subconjunto) e guarda todas as colunas em `campos`.

### Meus Projetos de Monitoria (vazio real)

GET `meus_projetos.jsf`, h2 "Lista de Projetos do Discente", legenda: Visualizar Projeto
(`view.gif`), Visualizar Monitoria (`monitoria/user1_view.png`), Cadastrar Dados Bancários
(`seta.gif`) ⛔, Aceitar ou Recusar Monitoria (`monitoria/businessman_preferences.png`) ⛔.
Vazio: `center > i` "Você não participa de projetos de monitoria.".

**Com dados (modelado, manual público)**: `table.listagem` caption "Projetos de Monitoria
Encontrados (n)": Título | Vínculo | Situação | Data de Convocação | ícones. Vínculo
"BOLSISTA" → `tipo="bolsista"`; "NÃO REMUNERADO"/"VOLUNTÁRIO" → `"voluntário"`. Situação ex.:
"ASSUMIU MONITORIA". Componente, orientador e período vêm do ícone **Visualizar Monitoria**
(clicado a partir da mesma lista, até 5 projetos), lido como pares `th "Rótulo:"` → `td`
(`pares_rotulo_valor`), descartando rótulos pessoais (Discente, Matrícula, CPF, e-mail,
telefone, endereço, banco, agência, conta...).

### Meus Relatórios (vazio real)

`/sigaa/monitoria/RelatorioMonitor/lista.jsf`, h2 "Relatórios de Monitoria", aviso
"Somente discentes ativos podem enviar Relatórios Finais e de Desligamento", legenda
(Cadastrar Relatório Final/de Desligamento, Remover, Alterar/Enviar ⛔; Visualizar).
`table.listagem.tablesorter` caption "Lista de Projetos do Monitor"; vazio: `td[colspan=4]
font[color=red]` "O usuário atual não é Monitor Projetos Ativos.".

**Com dados (modelado, manual público)**: linha do projeto (título, situação, ícones de
cadastro) seguida do subcabeçalho "Tipo de Relatório | Data do Cadastro | Data do Envio |
Situação" e das linhas de relatório ou "Não há relatórios cadastrados para este projeto". O
parser identifica a linha do projeto como a que precede o subcabeçalho.

### Visualizar Resultado da Seleção (vazio real)

Sem participação, volta ao **portal** com "Ops! Você não participou de nenhum processo de
seleção de monitoria, portanto, não pode visualizar os resultados das seleções."

**Com dados (modelado, manual público)**: h2 "Visualizar Resultados de Seleção",
`table.listagem` caption "Projetos de Monitoria Encontrados (n)": Data da Prova | Título da
prova | Projeto | Unidade + ícones "Visualizar Resultado da Seleção" e "Dados da Prova
Seletiva". Os ícones **não** são abertos: o resultado lista todos os candidatos (dados de
terceiros).

### Meus Certificados (vazio real)

- **Certificados de Projetos**: `/sigaa/monitoria/DocumentosAutenticados/lista_discentes.jsf`,
  h2 "Documentos autenticados de Monitoria", legenda Visualizar
  (`monitoria/businessman_view.png`), Emitir Declaração (`comprovante.png`), Emitir
  Certificado (`certificate.png`); `table.listagem` caption "Lista de participações do
  discente em Projetos de Monitoria": Projeto de Monitoria | Tipo de Projeto | Vínculo |
  Situação | Início | Fim | 3 colunas de ícones. Vazio: `td[colspan=7] font[color=red]`
  "Usuário atual não possui certificados pendentes de impressão.".
- **Certificados do SID**: `/sigaa/monitoria/ResumoSid/lista_participacoes.jsf`, h2 "Resumos
  do Encontro Integrado dos Programas de Ensino - EIPE", legenda Emitir Certificado
  (`pesquisa/certificado.png`); caption "Participantes de Resumos EIPE Encontrados para o
  projeto selecionado": Participou | Apresentou | Discente (**ignorada**) | Curso | ícone.
  Vazio: a mesma mensagem.

Cada ícone de emissão vira um documento numerado (`item` contínuo: primeiro os de projetos,
depois os do SID). `baixar_certificado_monitoria(item)` reabre a(s) lista(s), clica no ícone e
reaproveita `documentos._resolver_documento` (PDF direto, HTML imprimível com código de
verificação ou página intermediária com link). Se o SIGAA voltar ao portal/lista com
mensagem, devolve erro com a mensagem. Segundo o manual público, o download "é executado"
direto (PDF).

## Sem validação real

A conta usada não tem monitorias nem a UNIR tinha projetos cadastrados nesta data, então
**não foram vistos com dados reais**: o resultado da busca de projetos, a lista e o detalhe
"Visualizar Monitoria" de Meus Projetos, a lista de relatórios, a lista de resultados da
seleção, as listas de certificados com itens e o documento emitido (PDF/HTML). Esses formatos
vêm de capturas de tela de manuais públicos do SIGAA (UFRRJ, monitoria discente) e da
estrutura vazia real; os parsers leem cabeçalhos dinamicamente e guardam todas as colunas em
`campos`. Os e2e (`tests/e2e/test_monitoria.py`) validam o estado vazio e pulam o download
quando não há certificado.
