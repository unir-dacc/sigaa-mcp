# Feature: pre_cadastro_estagio

Módulo: `src/sigaa_mcp/features/pre_cadastro_estagio.py` (conferência com
`estagio.buscar_estagios`). Mapeado em **16/12/2026** no SIGAA da UNIR v4.19.16 (seletor real,
sem convênios ativos, inclusive buscando "UNIVERSIDADE" e "A") e nos JSPs públicos
(`estagio/convenio_estagio/lista.jsp` + `include/_busca.jsp`/`_lista.jsp`, `estagio/estagio/
form.jsp` + includes, `estagio/estagio/view.jsp`, `EstagioMBean`, `ConvenioEstagioMBean`).
Decisão do usuário (16/12/2026): o MCP pode fazer o pré-cadastro.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `formulario_pre_cadastro_estagio(concedente=None, convenio=None, atualizar=False)` | `SOMENTE_LEITURA` | Estágio > Pré-cadastro de Estágio (seletor; com `convenio`, o formulário) | 2 a 4 |
| `pre_cadastrar_estagio(convenio, dados, concedente=None, arquivos=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | ... > "Selecionar Convênio de Estágio" > "Continuar >>" > "Confirmar" | prévia 3 + 1 por autocompletar; execução +2 por autocompletar + 2 a 3 |

Cache `estagio:precadastro:*`; a execução invalida `estagio:*`.

## Fluxo

1. **Menu** (`estagioMBean.iniciarPreCadastro` → `convenioEstagioMBean.iniciarSeletorEstagio`,
   só convênios ATIVOS): h2 "Consulta de Convênio de Estágio", `form#form` (action
   `/sigaa/estagio/convenio_estagio/lista.jsf`) com filtros `form:checkEmpresa`/`form:empresa`
   (Concedente), título, CPF/CNPJ, responsável, número, modalidade, efetivação, agente de
   integração e `form:btBuscar`. Real: "Ops! Não foram encontrados resultados para a busca com
   estes parâmetros.". A ferramenta busca por concedente (maiúsculas, como o `CAPS()` da tela).
2. **Lista** (modelada): `table.listagem` "Convênios de Estágio Encontrados (n)": Nº de
   Convênio | Concedente ("CNPJ/CPF - nome" no modo seletor: só **CNPJ** é devolvido; CPF de
   pessoa física nunca) | Título | Período de Vigência | Tipo do Convênio | Solicitado Por
   (**ignorado**) | Data Solicitação | Situação | ícone "Selecionar Convênio de Estágio"
   (`selecionarConvenio` → `selecionaConvenioEstagio`: só monta o formulário na sessão).
3. **Formulário** "Cadastro de Estágio" (`form#form`, `multipart/form-data`; o `form#formDados`
   traz "Dados da Oferta de Estágio" do concedente — devolvidos sem responsáveis/CPF — e os
   dados do discente, **ignorados**). Campos (rótulo = `th` da linha, `title` nos horários ou a
   seção `td.subFormulario`; rótulos repetidos ganham "Seção - "): Tipo do Estágio, Carga
   Horária Semanal, Alterna Teoria e Prática (rádio), Valor da Bolsa/Aux. Transporte, transporte
   alternativo (checkbox), **Professor Orientador do Estágio** e **Setor de Estágio**
   (`rich:suggestionbox`), Local de Estágio (CNPJ, nome, endereço, telefones), Responsável pelo
   local, **Supervisor** (`supervisoresEstagioComboBox` + "Adicionar Supervisor"), horários
   (`t<turno>d<dia>horainicio/horaFim`), seguro (+ apólice digitalizada, arquivo), vigência
   (datas `formataData`) e Plano de Atividades (textarea). Obrigatório = `th.obrigatorio` ou
   `span.obrigatorio`. Botões: Cancelar, **"Continuar >>"** (`proximoPasso`: valida e mostra a
   conferência; nada é gravado).
4. **Conferência** (`view.jsp`): "Confirmar" (`cadastrar`, ÚNICO passo que grava; para discente
   não pede senha), "<< Voltar", "Cancelar". Se aparecer senha (`confirma_senha.jsp`), a
   ferramenta usa a senha do login configurada no servidor (como `foto_perfil`, nunca exibida);
   **qualquer outro campo/termo** → não confirma (`campos` no erro).

## Autocompletar

Script `new RichFaces.Suggestion('form','form:nomeDocente','form:sbDocente',{... 'onselect':
A4J.AJAX.Submit(... 'parameters':{'form:sbDocente:j_id..':...}), 'containerId':...})`. Consulta
(prévia, só leitura): POST AJAX com o texto, `form:sbDocente=form:sbDocente`,
`ajaxSingle`, `inputvalue`; resposta `table#form:sbDocente:suggest` com
`tr.richfaces_suggestionEntry` (SIAPE + nome; só o nome vai para a prévia). Seleção (só na
execução): repete a consulta e envia `form:sbDocente_selection=<índice>` + o parâmetro do
`onselect` (mesmo esquema validado no real em `caixa_postal`).

## Sem validação real

Validado no real (16/12/2026): seletor vazio e busca por concedente (sem convênios ativos na
UNIR), pelo MCP stdio e e2e. **Não visto no real**: lista de convênios, formulário,
autocompletar do orientador/setor, "Adicionar Supervisor", conferência e resposta do
"Confirmar" — tudo modelado pelos JSPs e testado no `FakeSigaa`.
