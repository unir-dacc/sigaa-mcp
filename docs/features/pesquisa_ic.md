# Feature: pesquisa_ic

Módulo: `src/sigaa_mcp/features/pesquisa_ic.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), com uma conta de graduação **com** planos de IC
finalizados, relatórios finais, trabalhos no CIC e certificados (mas sem relatórios
parciais nem participação em "Projetos que Participo"). Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `meus_planos_ic(detalhar=True, atualizar=False)` | `SOMENTE_LEITURA` | Plano de Trabalho > Meus Planos de Trabalho (+ detalhe de cada plano) | 1 + 1 por plano (máx. 10) |
| `projetos_pesquisa(meus=True, termo=None, ano=None, atualizar=False)` | `SOMENTE_LEITURA` | Projeto de Pesquisa > Projetos que Participo / Consultar Projetos | 2 |
| `relatorios_ic(atualizar=False)` | `SOMENTE_LEITURA` | Relatórios de IC > Parciais/Finais > Consultar | 2 |
| `trabalhos_cic(atualizar=False)` | `SOMENTE_LEITURA` | Congresso de IC > Meus Trabalhos | 1 |
| `certificados_ic(atualizar=False)` | `SOMENTE_LEITURA` | Certificados e Declarações > Iniciação Científica + Congresso de IC > Certificados | 4 |
| `baixar_certificado_ic(item, pasta=None)` | `DOWNLOAD_LOCAL` | idem, clique em "Emitir ..." | 3 |

Requisições contadas sem o login. Cache `pesquisa_ic:*` (TTL padrão).

## ⛔ Nunca clicar

Relatórios Parciais/Finais > **Enviar** (`dispatch=listarPlanos`), Congresso de IC >
**Submeter Trabalho Completo** e **Justificar Ausência - Autor**, ícone **Editar Trabalho**
de "Meus Trabalhos". O módulo só conhece os links listados abaixo; o teste de integração
falha se algum POST desses itens for feito.

Desde 16/12/2026, enviar relatório, submeter trabalho completo ao CIC e justificar ausência
existem como **escritas com prévia + confirmação** em outro módulo (`enviar_relatorio_ic`,
`submeter_trabalho_cic`, `justificar_ausencia_cic`:
[pesquisa_ic_escrita.md](pesquisa_ic_escrita.md)); "Editar Trabalho" continua fora do escopo.
Este módulo de consulta continua sem clicar nesses itens.

## Menu (portal beta)

Seção `Pesquisa`, com submenus `<li><a href="#">Submenu</a><ul>...</ul></li>`. Itens GET
(`href` direto) e `jsfcljs` misturados:

| Submenu | Item | Tipo | URL / ação |
|---|---|---|---|
| Projeto de Pesquisa | Consultar Projetos | GET | `/sigaa/pesquisa/projetoPesquisa/buscarProjetos.do?dispatch=consulta&popular=true` |
| Projeto de Pesquisa | Projetos que Participo | `jsfcljs` | → `/sigaa/projetos/MembroProjeto/projetos_que_participo.jsf` |
| Plano de Trabalho | Meus Planos de Trabalho | GET | `/sigaa/pesquisa/planoTrabalho/wizard.do?dispatch=listarPorDiscente` |
| Relatórios de Iniciação Científica > Relatórios Parciais | Consultar | GET | `/sigaa/pesquisa/relatorioBolsaParcial.do?dispatch=listarRelatorios` |
| Relatórios de Iniciação Científica > Relatórios Finais | Consultar | GET | `/sigaa/pesquisa/relatorioBolsaFinal.do?dispatch=listarRelatorios` |
| Certificados e Declarações | Iniciação Científica | `jsfcljs` | → `/sigaa/pesquisa/declaracoesPesquisa/lista_declaracao_bolsista_plano_trabalho.jsf` |
| Congresso de Iniciação Científica | Meus Trabalhos | GET | `/sigaa/pesquisa/resumoCongresso.do?dispatch=listarResumosAutor` |
| Congresso de Iniciação Científica | Certificados | `jsfcljs` | → `/sigaa/pesquisa/certificados_CIC/listar_autor_certificado.jsf` |

Textos repetidos em outras seções ("Consultar Projetos" em Monitoria, "Meus Planos de
Trabalho" em Extensão/Ações Associadas, "Certificados e Declarações" em Extensão,
"Certificados" em Monitoria > Meus Certificados): `link_menu(soup, secao, texto)` escolhe o
`<a>` cujo `li` de seção mais próximo (primeiro `a`/`span` filho do `li` ancestral) tem o
texto da seção. O texto casa pelo início, sem acentos ("Certificados e Declara" acha a
grafia "Declaracões" de Ações Associadas).

## Páginas

Layout clássico: `#conteudo`, breadcrumb `h2` "Portal do Discente > ...", legenda
`div.infoAltRem`, `table.listagem` com `caption`, linhas `linhaPar`/`linhaImpar`. As
tabelas são localizadas pelo `caption` e os campos pelos `thead th` (sem acentos).

- **Meus Planos de Trabalho**: `table.listagem` caption "Planos de Trabalho"; colunas
  Projeto de Pesquisa (link `buscarProjetos.do?dispatch=view&id=`) | Discente Ativo
  (**ignorada**: nome do estudante) | Modalidade da Bolsa | Status | ícone "Visualizar Plano
  de Trabalho" (`wizard.do?dispatch=view&obj.id=`). Agrupado por `tr.orientador`
  (`<td colspan=5><b>Orientador:</b> NOME</td>`). `tfoot` "n planos de trabalho encontrados".
  **Não traz o título do plano**: por isso `detalhar`.
- **Detalhe do plano** (`wizard.do?dispatch=view&obj.id=`): `table.formulario` com pares
  `th`/`td`: Projeto de Pesquisa ("CÓDIGO - Título"), Orientador, Centro, Departamento,
  Discente (**ignorado**: matrícula e nome), Tipo de Bolsa, Direcionamento(s), Status do
  Plano, Edital, Cota ("PIBIC2026/2027 (dd/mm/aaaa a dd/mm/aaaa)" → vigência); depois seções
  `th[colspan=2]` (Título, Introdução, Objetivos, Metodologia...) com o texto na linha
  seguinte, cronograma `table#cronograma` e tabelas de resumos do CIC e relatório final.
- **Projetos que Participo**: `form#form` (action `projetos_que_participo.jsf`),
  `table.listagem` caption "Lista dos projetos que o usuário participa": Projeto | Categoria
  | Função | Ch | Início | Fim | Situação | ícones (`pesquisa/view.gif` = Emitir Declaração,
  `view.gif` = Visualizar Projeto). Vazio (real): `<td colspan=6><font color=red>` "Não há
  membros de equipe cadastrados em ações ativas coordenadas pelo usuário atual."
- **Consultar Projetos**: `form[name=projetoPesquisaForm]` (Struts, POST para
  `buscarProjetos.do`). Cada critério tem um checkbox `filtros` (valores: 2 tipo, 22 código,
  10 ano `obj.codigo.ano`, 11 pesquisador, 13 centro, 14 unidade, 20 título `titulo`,
  21 objetivos, 23 linha, 15 área, 16 grupo, 17 agência, 25 edital, 18 situação,
  26 natureza, 27 tipo de pesquisa, 19 relatório). O botão "Buscar" faz
  `submitMethod('list')` (`dispatch=list`). Como `filtros` se repete e `FormSubmission` só
  guarda um valor por campo, o segundo filtro vai na query string da URL. Resultado:
  `table.listagem` caption "Projetos de Pesquisa encontrados ( n )": Código | Centro |
  Título/Coordenador (coordenador em `<i>` após `<br>`) | Tipo (INT/EXT) | Situação | Data de
  Cadastro | ícone; agrupado por `tr.ano`. Sem resultados: só o formulário (sem tabela).
- **Relatórios Finais > Consultar**: `table.listagem` caption "Meus Relatórios Finais de
  Iniciação Científica": Cota | Orientador | Última modificação em | Submetido? | Parecer
  Emitido? (Sim/Não → true/false) | ícone Visualizar Relatório
  (`relatorioBolsaFinal.do?idRelatorio=&dispatch=view`; o detalhe não mostra o texto do
  parecer, só o conteúdo do relatório). **Parciais** sem dados (real): volta ao portal com
  "Ops! Não foram encontrados relatórios parciais de iniciação científica submetidos por
  você".
- **Meus Trabalhos (CIC)**: `table.listagem` caption "Trabalhos para Congressos de Iniciação
  Científica": Código | Título | Minha Participação (AUTOR/CO_AUTOR) | Data de Envio |
  Status | Painel Nº | ícones; agrupado por `td.subFormulario[colspan]` "34º CIC (2025)".
- **Certificados de IC**: `form` com id `j_id_jsp_*` (action
  `lista_declaracao_bolsista_plano_trabalho.jsf`), `table.listagem` caption "Lista dos meus
  Planos de trabalho": Código | Plano de Trabalho | Orientador | Tipo de Bolsa | Período do
  Discente | link(s) `jsfcljs` com `title` "Emitir Certificado" (`pesquisa/certificado.png`)
  ou "Emitir Declaração" (`comprovante.png`), parâmetro `id`. O POST devolve **PDF**
  (`attachment; filename=CERTIFICADO_BOLSISTA_PROPESQ_<matrícula>.pdf`): o arquivo é salvo
  como `certificado_ic_<código>_<data>.pdf` (sem a matrícula).
- **Certificados do CIC**: `form#formListagem` (action `listar_autor_certificado.jsf`),
  `table#lista-solicitacoes.listagem` caption "Trabalhos de Congressos de Iniciação Científica
  (n)": Código | Título | Minha Participação (AUTOR/COAUTOR) | Status | ícone "Visualizar Menu"
  (`exibirOpcoes(id)`). Cada trabalho tem uma linha oculta `tr#trOpcoes<id>` com
  `ul.listaOpcoes li a` (`jsfcljs`, `idProcesso`) "Certificação de Apresentação Online" ou
  `div` "Não há certificados disponíveis para o trabalho selecionado." O POST devolve PDF
  (`certificado_autor.pdf`).

## Identificadores de `baixar_certificado_ic`

`certificados_ic` numera os documentos: `ic1`, `ic2`... (um por link de emissão da página de
IC) e `cic1`, `cic2`... (um por link do CIC). `baixar_certificado_ic` abre só a página da
origem do item; aceita também o código ou parte do título, se identificar um único
documento (senão devolve erro com a lista de itens).

## Validação real

- ✅ Meus Planos (lista + detalhe), Consultar Projetos (busca por título), Relatórios Finais,
  Relatórios Parciais (vazio), Meus Trabalhos, Certificados de IC e do CIC, emissão real de
  um certificado de IC e um do CIC (PDF).
- ⚠️ **Projetos que Participo com dados**: só visto vazio; a linha com dados segue as
  colunas reais do cabeçalho (e o SIGAA_MAIS, extensão pública que reestiliza a página).
- ⚠️ **Relatórios Parciais com dados**: só visto vazio (volta ao portal). O parser procura
  `table.listagem` com caption "Meus Relatórios ..."/"Relatórios Parciais" e lê os
  cabeçalhos dinamicamente (`campos` traz todas as colunas), supondo a mesma estrutura da
  lista de relatórios finais.
- ⚠️ **"Emitir Declaração" de IC**: a legenda mostra o ícone, mas a conta só tinha "Emitir
  Certificado"; o tipo é reconhecido pelo `title`/ícone (`comprovante`).
- ⚠️ Lista de planos vazia e páginas de certificados vazias: não vistas; tratadas pelo
  padrão geral ("Ops!" no portal ou linha em vermelho na tabela).
