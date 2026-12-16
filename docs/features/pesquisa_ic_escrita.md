# Feature: pesquisa_ic_escrita

Módulo: `src/sigaa_mcp/features/pesquisa_ic_escrita.py` (escritas de Pesquisa / Iniciação
Científica; as consultas ficam em [`pesquisa_ic`](pesquisa_ic.md), reaproveitado por import).
Decisão do usuário em **16/12/2026**: o MCP pode enviar relatórios de IC, submeter trabalho ao
Congresso de Iniciação Científica (CIC) e justificar ausência no CIC.

Mapeado em 16/12/2026 a partir das fontes públicas do SIGAA (JSPs de `pesquisa/` e as classes
`RelatorioBolsa{Parcial,Final}Action`, `ResumoCongressoMBean`,
`JustificativaAusenciaDiscenteCICTMbean`, validadores e domínio) e das telas iniciais do SIGAA
da UNIR v4.19.16 que **não gravam nada** (veja "Validação real"). Nenhum dado pessoal aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `formulario_relatorio_ic(plano=None, tipo="parcial")` | `SOMENTE_LEITURA` | Relatórios de IC > Parciais/Finais > Enviar (+ formulário do plano) | 1 (+1) |
| `enviar_relatorio_ic(plano, tipo, secoes, arquivo=None, finalizar=True, tipo_pesquisa=None, pesquisa_concluida=None, objetivos_ods=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem + "Gravar e Enviar"/"Apenas Gravar (Rascunho)" | prévia 2; execução +1 POST +1 GET (conferência) |
| `formulario_trabalho_cic(evento=None, plano=None)` | `SOMENTE_LEITURA` | Congresso de IC > Submeter Trabalho Completo | 2 + 1 por plano (título, máx. 10); com `plano` +1 POST |
| `submeter_trabalho_cic(plano, titulo, resumo, palavras_chave, secoes=None, autores=None, arquivo=None, descricao_arquivo=None, tipo_pesquisa=None, pesquisa_concluida=None, objetivos_ods=None, aceitar_termo_imagem=False, evento=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem + vídeo → "Avançar >>" → termo → "Submeter Resumo" | prévia 3 (+títulos); execução 2-3 POST +1 GET |
| `justificar_ausencia_cic(trabalho, justificativa, arquivo=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Congresso de IC > Justificar Ausência - Autor | prévia 2 (+1 GET se `trabalho` for o código); execução +1 POST |

Requisições sem o login. Depois de executar, o cache `pesquisa_ic:` é invalidado; confira com
`relatorios_ic(atualizar=true)` ou `trabalhos_cic(atualizar=true)`.

## Proteções

- `app.acao_escrita`: prévia sem `confirmar`; `token_confirmacao` de uso único amarrado ao
  plano, à ação (gravar/enviar), aos textos informados, às opções, ao **SHA-256 de todos os
  textos que serão enviados** (inclusive os mantidos do rascunho: se o rascunho mudar no SIGAA
  depois da prévia, a confirmação é recusada) e ao SHA-256 do anexo.
- A prévia mostra **cada campo**: texto completo, `caracteres` contados como o SIGAA (texto no
  charset ISO-8859-1, com `&#NNNN;` para caracteres fora dele, sem `\r` e sem espaços nas
  pontas; no editor rico, sem tags e com entidades decodificadas), `limite`, `origem`
  (`informado`, `mantido do SIGAA`, `vazio`), `excede_em` e `caracteres_especiais`.
- Viram `problemas` (sem token): texto acima do limite; campo obrigatório vazio no envio
  definitivo; chave de `secoes` que o formulário não tem; **campo do formulário que o módulo
  não conhece** (textarea fora da lista das fontes, grupo de opções desconhecido); botão de
  ação ausente; ODS inexistente/ambíguo; anexo sem campo no formulário; vídeo que não é vídeo
  ou maior que o limite da página; termo de imagem não aceito; CPF pedido pelo formulário;
  área de conhecimento a escolher; coautores diferentes dos do formulário; período de
  submissão encerrado; trabalho da justificativa diferente do pedido.
- Uploads só por `uploads.preparar_upload` (antes de acessar o SIGAA).
- Identificação do estudante (linhas "Discente", "Autor", CPF, coluna "Discente Ativo") não é
  devolvida.

## Relatórios de IC (parcial/final)

Menu (portal beta): `Pesquisa > Relatórios de Iniciação Científica > Relatórios
Parciais|Finais > Enviar`, GET `/sigaa/pesquisa/relatorioBolsa{Parcial,Final}.do?dispatch=listarPlanos`
(conferido no portal real). `listarPlanos` só lista (`findAllEmAndamento...`); sem planos, o
SIGAA volta ao portal com "Ops! Não foram encontrados planos de trabalho em andamento
designados para você..." (real). Parcial fechado: "O sistema não está aberto para o envio de
Relatórios Parciais." (fonte).

- **Lista** (`lista_planos.jsp`): `table.listagem` caption "Meus Planos de Trabalho"; cada
  plano em duas linhas: `td[colspan=4] em` (título ou "Título não informado") | `td[rowspan=2]`
  "Relatório submetido?" Sim/Não | `td[rowspan=2] a` seta (`img[title="Enviar Relatório"]`,
  `href=...do?dispatch=popularEnvio&obj.planoTrabalho.id=N`); segunda linha: "Projeto" + `a`
  código | orientador | cota | modalidade.
- **Abrir** (`popularEnvio`, GET): só carrega o formulário (sem `execute`). Erros voltam à
  lista: prazo ("O relatório final pode ser enviado somente após passados N% do período...";
  parcial: `validarPeriodoEnvio`), "Não é possível modificar o relatório pois voce já submeteu
  ao parecer do orientador", parecer já emitido.
- **Formulário** (`form_envio.jsp`, Struts `form` action `/sigaa/pesquisa/relatorioBolsa*.do`):
  cabeçalho `table.formulario` com `th`/`td` (Discente — ignorado —, Orientador, Título do
  Plano de Trabalho, Projeto, Última alteração em). Botões `html:button` → `input` com
  `onclick="submitMethod('gravar'|'enviar'|'cancelar', this)"`: o POST leva `dispatch`.
  - Parcial (`obj.*`, todos obrigatórios, até 5000 cada, `StringUtils.removeCarriageReturn`):
    `atividadesRealizadas` → `atividades_realizadas`, `comparacaoOriginalExecutado` →
    `comparacao_plano`, `outrasAtividades` → `outras_atividades`, `resultadosPreliminares` →
    `resultados_preliminares`. Ajuda: "...prazo de envio que é até dd/mm/aaaa" (`prazo_envio`).
  - Final (`ufrn:textarea` com `maxlength`): `resumo` 1500 (base do resumo do CIC),
    `palavrasChave` 70, `title` 200, `abstracts` 1500 (`abstract`), `keywords` 70,
    `introducao` 4000, `metodologia` 6000, `resultadosDiscussao` 20000 (`resultados`),
    `conclusoes` 3000, `bibliografia` 8000 (`referencias`); rádios `obj.pesquisaCientifica`
    (true Científica / false Tecnológica) e `obj.pesquisaConcluida` (false Em andamento /
    true Concluída; **desabilitado** quando o resumo do CIC já diz concluída — o navegador não
    envia); `html:multibox` `objetivosSustentaveisSelecionados` (ODS; obrigatório no envio).
  - Sem campo de anexo nas fontes; se o SIGAA da UNIR tiver um `input type=file`, ele é usado.
- **Resultado**: `enviar` → "Relatório Final|Parcial de Bolsa enviado com sucesso!"
  (`addInformation`) e a visualização; `gravar` → "... gravado com sucesso!"; validação →
  volta ao formulário com `ul.erros` ("Resumo: campo obrigatório não informado", "MAXIMO_
  CARACTERES"...).

## Trabalho completo no CIC

Menu: `Pesquisa > Congresso de Iniciação Científica > Submeter Trabalho Completo` (`jsfcljs`,
`resumoCongressoMBean.iniciarListagem`: só lista). Sem congresso ativo: "Não há Congresso de
Iniciação Científica ativo no momento." (fonte).

- **Lista** (`lista_plano_trabalho.jsp`, conferida no real): `div.descricaoOperacao` com `h3`
  "NNº Congresso de Iniciação Científica", "Período do Congresso: d a d", `ul li` de
  restrições; `table.listagem` caption "Planos de Trabalho": Projeto de Pesquisa | Discente
  Ativo (**ignorado**) | Modalidade da Bolsa | Status | Visualizar | seta; agrupada por
  `tr.orientador`. A seta é um **`form` por plano** (id `j_id_jsp_*`, action
  `lista_plano_trabalho.jsf`) com `input[name=idPlano]` e `input type=image
  name="<form>:enviarTrabalho" title="Enviar Trabalho Completo" onclick="submit()"`. O POST
  leva `<botão>.x/.y` e chama `iniciarEnvio` (`actionListener`, `immediate`): **só abre o
  formulário** (`prepareMovimento` + preenchimento com o relatório final), sem `execute`.
  Erros possíveis (fonte): período de submissão não vigente, restrições, "Caro discente,
  realize o envio do Relatório final...", autor duplicado no congresso, área de conhecimento
  indefinida.
- **Formulário** (`submeter_trabalho_completo.jsp`, `form#form` multipart): período "Período
  para submissão dos trabalhos: d a d"; Autor (ignorado), Orientador, coautores
  `ul#coAutores li span.nome` (inclusão por autocomplete A4J — **não suportada**: `autores`
  só confere a lista); área (`input name=areaConhecimentoCnpq` + Grande Área/Área/...; se
  indefinida, `select` → problema); rádios Tipo/Progresso (`h:selectOneRadio`, `label for`);
  ODS (`h:selectManyCheckbox`); textos: Título (textarea **sem id**, achado pelo rótulo da
  linha anterior, `textCounter(..., 200)`), `form:resumo`, `form:palavrasChave`, `form:title`,
  `form:abstracts`, `form:keywords`, `form:txt-introducao`, `form:txt-metodologia`,
  `form:txt-resultados-discussao`, `form:txt-conclusoes`, `form:txt-bibliografia` (limites em
  `span#form:<id>MaxCaracteres`; os `mceEditor` são TinyMCE: o MCP envia HTML escapado com
  `<br />` nas quebras e conta como o validador, sem tags). Anexos: imagens
  (`form:descricaoImagem` + `form:uFileImagem` + commandLink "Adicionar Imagem") e **vídeo
  obrigatório** ("Anexo do Vídeo: adicione um arquivo de vídeo...") MP4 "com no máximo N MB"
  (`form:descricaoVideo` + `form:uFileVideo` + commandLink "Adicionar Arquivo"); tabelas
  "Arquivos já adicionados". Botões: "<< Voltar", "Cancelar", "Avançar >>"
  (`submeterDadosGerais`: valida e vai para a conferência, sem gravar).
- **Execução** (só com token): (1) se houver `arquivo`, POST multipart com os campos + vídeo +
  parâmetros do commandLink (`adicionarApresentacao`, guarda na sessão) — sem "Arquivo
  inserido com sucesso!"/formulário de volta → `SigaaError` "NADA foi submetido"; (2) POST
  "Avançar >>" (multipart) — sem a página de conferência → `SigaaError` com as mensagens; falha
  de rede nas etapas 1-2 também vira "NADA foi submetido" (nada é gravado antes da etapa 3);
  (3) `view.jsp` (`form#viewResumo`): marca o `h:selectBooleanCheckbox` do "TERMO DE
  AUTORIZAÇÃO DO USO DE IMAGEM, VOZ E VÍDEO" e clica "Submeter Resumo" (`enviar` →
  `execute`; sucesso: `OPERACAO_SUCESSO` + comprovante). Depois, GET Meus Trabalhos para
  achar o trabalho pelo título (`trabalho_registrado`).

## Justificativa de ausência (autor)

Menu: `Pesquisa > Congresso de Iniciação Científica > Justificar Ausência - Autor` (`jsfcljs`,
`preCadastrarJustificativaAutor`: verifica período/autoria e abre o formulário, sem gravar).
Fora do período (real, 16/12/2026): "Ops! Não é permitido realizar justificativa de ausência
fora do período determinado no calendário do Congresso de Iniciação Científica e
Tecnológica." Outros (fonte): "Não há registro seu como autor de resumo no congresso atual.",
"Você já justificou sua ausência...", "Não há congresso ativo para justificar ausência."

- **Formulário** (`formDiscente.jsp`, `form#form` multipart): `th`/`td` Edição do Congresso,
  Título do Resumo, Autor (ignorado); `textarea#form:observacao` (limite 1000 no `onkeyup`,
  que **trunca** no navegador: o MCP recusa acima do limite), `input#form:observacao_count`
  desabilitado (não é enviado), `input type=file`, botões "Cadastrar"/"Cancelar".
- `trabalho` precisa corresponder ao "Título do Resumo" (ou ao código em Meus Trabalhos).
- **Resultado**: `cadastrar` → `OPERACAO_SUCESSO` e volta ao portal.

## Validação real

Telas abertas no real (16/12/2026), todas sem gravação segundo as fontes: portal (itens de
menu), `listarPlanos` parcial e final (conta sem plano em andamento: "Ops!"), lista de planos do
CIC (35º CIC, dois planos finalizados) e "Justificar Ausência - Autor" (fora do período).
Pelo MCP real (stdio) só as consultas e prévias acima.

⚠️ **Sem validação real** (modelado pelos JSPs públicos, testado no `FakeSigaa`):

- formulários de relatório parcial/final (renderização real dos `ufrn:textarea`,
  `html:button`, `multibox`; nomes e limites), "Gravar e Enviar"/"Apenas Gravar" e mensagens;
- abertura do formulário do CIC (o botão-seta chama-se "Enviar Trabalho Completo"; pela regra
  de nunca clicar em "Enviar" no real, não foi aberto, embora pelas fontes só abra o
  formulário), formulário, upload do vídeo, "Avançar >>", termo e "Submeter Resumo";
- formulário de justificativa e "Cadastrar".

Execução real (`confirmar=true`) só com autorização explícita do usuário para aquela ação.
