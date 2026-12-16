# AACC: Atividades Curriculares Complementares

Módulo: `src/sigaa_mcp/features/aacc.py`. Ferramentas:

| Ferramenta | Anotação | O que faz |
|---|---|---|
| `listar_aacc(atualizar=False)` | somente leitura | registros (data ISO + original, grupo, categoria, descrição, observação, CH, status, `pode_alterar`), total aprovado, somas por status e por categoria |
| `detalhar_aacc(registro)` | somente leitura | tipo completo (grupo/categoria/descrição/teto de horas), nome do comprovante, CH desenvolvida, observação, status. **Não** devolve Matrícula/Nome |
| `baixar_comprovante_aacc(registro, pasta=None)` | download local | salva o comprovante em `pasta` ou `SIGAA_DOWNLOAD_DIR/aacc`, sem sobrescrever |
| `tipos_aacc(atualizar=False)` | somente leitura | opções do formulário (id interno, grupo, categoria, descrição, CH teto), abrindo o formulário **sem enviar nada** |
| `registrar_aacc(tipo, arquivo, observacao, confirmar=False, token_confirmacao=None, verificar_comprovantes_duplicados=False)` | **escrita** | sem `confirmar=True`: prévia com `token_confirmacao`; com o token: envia as duas etapas e verifica na lista |

`registro` = índice de `listar_aacc` (1, 2, ...) ou trecho único de data/tipo/observação/status.
`tipo` = id interno, descrição exata ou trecho único (sem diferenciar acentos/caixa); se
ambíguo ou inexistente, o erro lista as opções.

Mapeado em 15/12/2026 no SIGAA v4.19 da UNIR. Ids `j_id_jsp_*` são só exemplos: **nunca**
são fixados no código (links localizados por texto/título; campos pelo `name` lido do HTML).

## Caminho

Portal do discente → menu *Ensino* → link `jsfcljs` com o texto **"Registro de Atividades
Curriculares Complementares"** (POST no `form` do portal). A resposta é a lista (URL da
resposta é a do portal; o `form#form` da página aponta para
`/sigaa/graduacao/registro_atividade_autonoma/lista.jsf`).

## Lista de registros

- Título "Registro da Atividade Curricular Complementar"; link "Cadastrar Novo Registro"
  (`jsfcljs` no `form#form`).
- `form#form` (urlencoded, `action=.../lista.jsf`) > `table.listagem`, caption
  "Registros de Atividades Curriculares Complementares do Discente (N)".
- `thead th` (lido dinamicamente): **Data | Tipo | Observação / Descrição | CH | Status |
  (ícone) | (ícone)**.
- Linha de grupo: `td.subFormulario[colspan=7]` (ex.: "ATIVIDADES ACADÊMICO
  CIENTÍFICO-CULTURAIS - AACC"); vale para as linhas seguintes.
- Registros: `tr.linhaPar|linhaImpar`, com as **5 primeiras células em `th`**:
  `dd/mm/aaaa`; "CATEGORIA - DESCRIÇÃO" (às vezes com vírgula final); observação; `10.0h`;
  status. 6ª célula (`td`): `a[title="Detalhar Anotação"]`, `id=form:detalhar…`,
  `jsfcljs` com `{'form:detalhar…': …, 'id': '<id do registro>'}`. 7ª célula: ação de
  alteração (vazia quando "SUBMETIDO PARA ANÁLISE"; `pode_alterar` fica `true` se houver
  link "Alterar").
- Total: **`tr.caixaCinza` dentro do `tbody`** (não no `tfoot`): `th[colspan=3]`
  "Carga Horária Total Aprovada:" + `th` "0h". O `tfoot` só tem o botão
  `form:btnCancelar` (nunca enviado).
- Não há CH exigida/pendente por categoria nesta página.
- Status vistos: "SUBMETIDO PARA ANÁLISE". Outros (aprovado, retornado para adequação,
  rejeitado) só pelo texto do formulário: o parser não depende dos valores.

## Detalhe do registro

Clique em "Detalhar Anotação" → `form#form` com `action=.../view.jsf` e
`table.visualizacao` (caption "Detalhes do Registro da Atividade"), pares `th`/`td`:
Matrícula, Nome (**descartados**), "Tipo da Atividade Curricular Complementar"
(`GRUPO/CATEGORIA - DESCRIÇÃO (10.0h)`), "Comprovante da Atividade" (link
`a[title="Baixar arquivo"]`, `jsfcljs` com target `_blank`, texto = nome do arquivo),
"Carga Horária Desenvolvida" (`10,00 h`), "Observações", "Status". `tfoot`: `form:listar`
("<< Voltar") e `form:btnCancelar`.

**Comprovante**: o POST do link devolve o binário direto (`application/pdf` no caso real;
validado via MCP: arquivo salvo com cabeçalho `%PDF-`). O nome salvo vem do texto do link.

## Formulário "Cadastrar Novo Registro" (etapa 1)

- `form#form`, **`enctype="multipart/form-data"`**, `action=.../form.jsf`.
- `table.formulario` com "Dados do Discente" (só leitura) e "Dados da Atividade".
- Campos (`th.required`):

  | Rótulo | `name` | Tipo |
  |---|---|---|
  | Comprovante da Atividade | `form:arquivo` | `file` (sem `accept`/limite no HTML) |
  | Tipo da Atividade Curricular Complementar | `form:tipoAtividadeAutonoma` | `select`; `0` = "-- SELECIONE --" |
  | Observação / Descrição | `form:observacoes` | `text`, `maxlength=80` |

- Ocultos: `form=form`, `javax.faces.ViewState`. Botões: `form:btnCancelar` e
  `form:submeter` ("Próximo Passo >>").
- Rótulo das opções: `"<GRUPO>/<CATEGORIA> - <DESCRIÇÃO> (<CH>h)"`. Variações reais: sem
  espaço após o hífen ("CULTURAL -PARTICIPAÇÃO..."), descrição truncada (~200 caracteres),
  hífens dentro do grupo e da descrição. O parser divide no primeiro `/` (grupo) e no
  primeiro hífen (categoria). 22 opções no currículo mapeado; ids variam por currículo.

Envio (`confirmar=True`): `jsf.form_fields(form)` + tipo + observação +
`form:submeter=Próximo Passo >>`, multipart com o arquivo em `form:arquivo`.

## Etapa 2 (NÃO validada no SIGAA real)

Por restrição do projeto, **"Próximo Passo >>" nunca foi clicado no SIGAA real** (enviaria
um registro oficial à coordenação). A resposta é interpretada de forma tolerante
(`interpretar_etapa2`):

| Situação | Como é detectada | O que a ferramenta faz |
|---|---|---|
| `erro` | `ul.erros li` (ex.: "Campo obrigatório não informado") ou a página volta com `input[type=file]` | devolve `erro` com as mensagens do SIGAA; nada é confirmado |
| `sucesso` | mensagem com "sucesso" sem tela intermediária | não faz segundo POST; re-lista e verifica |
| `confirmacao` | **exatamente um** botão/link cujo texto contém Confirmar/Cadastrar/Submeter/Enviar (excluindo Cancelar/Voltar/`<<`/Alterar/Excluir) e nenhum campo a preencher além de ocultos/botões | envia só esse botão (+ campos ocultos e ViewState; multipart se o form for multipart); re-lista e verifica |
| `inesperada` | qualquer outra coisa (nenhum ou vários botões finais, campos extras como senha/declaração, outro "Próximo Passo") | **não prossegue**; devolve `erro` com mensagens, rótulos (sem Matrícula/Nome), botões e campos extras |

Após o envio: `invalidar_cache("aacc:")`, nova abertura da lista e
`verificado_na_lista=true` se o total aumentou e há mais registros com o mesmo tipo
(comparação por prefixo da descrição) e a mesma observação do que antes.

Pontos a confirmar quando o usuário autorizar um registro real:
- formato da tela da etapa 2 (texto do botão final, se pede senha ou declaração);
- mensagem de sucesso e para onde o SIGAA redireciona;
- limites de tamanho/extensão do arquivo (não declarados no HTML);
- se o registro aparece imediatamente na lista como "SUBMETIDO PARA ANÁLISE".

## Prévia (`confirmar=False`)

Abre lista + formulário (GET/POSTs de navegação, sem enviar o formulário) e devolve tipo
escolhido (com CH teto) e `teto_horas_tipo`, arquivo (nome, caminho real, tamanho, `sha256`),
observação, `max_observacao`, `registros_atuais`, `problemas` (arquivo vazio, observação
vazia ou maior que o `maxlength`), `avisos` e o `token_confirmacao`. Avisos:

- possível duplicado: mesmo tipo e mesma observação já existentes;
- teto de horas: o SIGAA registra a atividade pelo teto do tipo e a coordenação pode reduzir
  a carga horária na análise;
- com `verificar_comprovantes_duplicados=true` (só na prévia): baixa em memória, sem salvar,
  os comprovantes dos registros do mesmo tipo (até 10; ~2 requisições por registro: Detalhar
  + Baixar arquivo, reaproveitando a página da lista) e avisa se o MESMO arquivo (SHA-256)
  já foi usado. Comprovantes que o SIGAA não deixa baixar ficam de fora (com nota).

O arquivo passa por `uploads.preparar_upload` antes de qualquer acesso ao SIGAA (recusa
ocultos, chaves/credenciais, pastas do sistema e do projeto). O token fica amarrado ao tipo
escolhido (id), ao caminho real, ao SHA-256 do arquivo e à observação. Timeout no envio vira
`resultado_incerto` (confira com `listar_aacc(atualizar=true)` antes de repetir).

### Tipos com rótulo cortado

O SIGAA corta o rótulo do select (e a coluna Tipo da lista) em ~200 caracteres, às vezes no
meio de "E/OU" (rótulo terminando em ", E/"). `dividir_tipo` só separa grupo e categoria numa
"/" seguida de "CATEGORIA -" que não venha logo depois de "E"/"OU"; `_mesmo_tipo` (duplicata
e verificação pós-registro) compara as descrições sem o "rabo" cortado (", E/", ",", " -"),
aceitando igualdade ou prefixo de pelo menos 40 caracteres, e exige a mesma categoria quando
as duas são conhecidas.

## Testes

- `tests/features/test_aacc.py`: parsers com HTML sintético (`th` em `tr.linhaPar/Impar`,
  `td.subFormulario`, `tr.caixaCinza`, select no formato real) e fluxos no `FakeSigaa`:
  listar, detalhar, baixar (sem sobrescrever), tipos e prévia sem POST para `form.jsf`,
  envio confirmado (multipart com arquivo/tipo/observação/ViewState, etapa 2 só com
  "Confirmar", re-lista), confirmação multipart, cadastro sem etapa 2, erro de validação,
  etapa 2 inesperada (senha, outro passo, só Voltar/Cancelar), observação > 80 e vazia,
  arquivo inexistente, tipo ambíguo.
- `tests/e2e/test_aacc.py`: lista, tipos (≥ 1 com CH > 0), detalhe e prévia com arquivo
  temporário; `Navegador.enviar` falha o teste se chamado.
