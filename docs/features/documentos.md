# Feature: documentos

Módulo: `src/sigaa_mcp/features/documentos.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem |
|---|---|---|
| `indices_academicos(atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Consultar Índices Acadêmicos |
| `baixar_historico(pasta=None)` | `DOWNLOAD_LOCAL` | Ensino > Emitir Histórico |
| `baixar_atestado_matricula(pasta=None)` | `DOWNLOAD_LOCAL` | Ensino > Emitir Atestado de Matrícula |
| `baixar_declaracao_vinculo(pasta=None)` | `DOWNLOAD_LOCAL` | Ensino > Emitir Declaração de Vínculo |

Nenhuma emissão pede formulário nem gera solicitação no SIGAA: é um clique no menu que
devolve o documento.

## Links no portal

Todos são `<a href="#" onclick="jsfcljs(document.getElementById('form'), {...}, '')">` do
`form#form` do portal, localizados pelo texto (ids `j_id_jsp_*` mudam):

| Texto (menu Ensino) | Atalho no portal | Resposta |
|---|---|---|
| Consultar Índices Acadêmicos | `a[href=/sigaa/portal/discente/detalhar_indices]` "Detalhar índices" (GET) | HTML |
| Emitir Histórico | Histórico acadêmico | PDF |
| Emitir Atestado de Matrícula | Atestado de matrícula | HTML imprimível |
| Emitir Declaração de Vínculo | Declaração de vínculo | PDF |

Cuidado: existe também *Emitir Atestado de Matrícula para Período Suplementar*; por isso a
busca do link é por texto **exato**.

O quadro do perfil no portal também mostra alguns índices (`ul.detalhes-usuario-indices > li`,
com `<abbr title="nome por extenso">SIGLA</abbr>: valor`), mas só uma parte deles.

## Índices acadêmicos

- Clique no menu → POST para o portal, resposta `relatorio_indices_discente.jsf`
  (`text/html;charset=ISO-8859-1`). O GET em `/sigaa/portal/discente/detalhar_indices` leva à
  mesma página (usado como alternativa se o link do menu sumir).
- **Lento**: a página leva ~10-20 s para ser gerada e já estourou o timeout padrão de 30 s
  do cliente. O módulo usa `timeout=SIGAA_TIMEOUT_INDICES` (padrão 90 s) só nesse clique
  (timeout por requisição do `Navegador`).
- Layout de relatório (`#relatorio-container`, sem o menu e sem o link de logout):
  - `.dataAtual`: "Emitido em dd/mm/aaaa hh:mm".
  - `table#identificacao`: pares `th` "Rótulo:" / `td` valor: *Período Letivo*, *Nível*,
    *Matrícula*, *Vínculo*, *Nome*, *Curso*, *Cidade*, *Formação*. O parser só devolve
    período e nível.
  - `h2` "Índices Acadêmicos" + `table.tabelaRelatorio` com `thead th`: **Sigla**, **Índice**,
    **Valor** (lidos dinamicamente). Valores com ponto decimal (`7.1234`). Siglas vistas:
    MC, IRA, MCN, IECH, IEPL, IEA, IEAN, IECHP.
  - Gráficos (img `cewolf`) da MCN e do IEAN, cada um com tabela
    `<td><strong>Média das MCs:</strong></td><td>7,1234</td>` (Média, Desvio Padrão, Maior,
    Menor) e `<center>Você está entre as <strong><em>NN,NN%</em></strong> melhores MCs do seu
    curso.</center>`. Valores com vírgula decimal.
  - `table.tabelaRelatorio#tabelaDescricao`: `td > b` sigla + `td` descrição.
  - Modal RichFaces `#panel` com as fórmulas (ignorado).
  - `#autenticacao`: "… acesse `<span class="autenticacao">URL</span>` informando o número
    do documento `<span>N</span>`, a data de emissão e o código de verificação `<span>X</span>`".
- Não há detalhamento por período: o IECHP já é "por período" (semestre de referência).

Retorno: `periodo`, `nivel`, `indices[]` (`sigla`, `nome`, `valor` float, `valor_texto`,
`descricao`), `estatisticas` (rótulo → float), `posicao[]`, `autenticacao`, `mensagens`.

## Histórico e declaração de vínculo

- Clique no menu → POST para o portal; a resposta é o PDF direto:
  `content-type: application/pdf`, `content-disposition: attachment; filename=…_<matrícula>.pdf`.
  O nome do servidor (com a matrícula) é descartado.
- O código de verificação fica dentro do PDF; não é extraído (sem dependência de PDF).

## Atestado de matrícula

- Clique no menu → POST para o portal; a resposta é um **documento HTML imprimível**
  (`text/html;charset=ISO-8859-1`, sem PDF disponível): `#relatorio-container`,
  `h3` "Atestado de Matrícula", `table#identificacao`, `table#matriculas` (turmas: `td.codigo`,
  `span.componente`, `span.docente`, `td.status`, `td.horario`), `table#horario` e
  `#autenticacao` com o código de verificação (verificação por matrícula + data + código).
- Salvo como `.html` com `<meta charset>` e `<base href="https://sigaa.unir.br/">` inseridos,
  para abrir no navegador com acentos e CSS corretos (o SIGAA só informa o charset no
  cabeçalho HTTP).

## Downloads

- Destino: `pasta` ou `$SIGAA_DOWNLOAD_DIR/documentos` (padrão `~/Downloads/sigaa/documentos`).
- Nome: `<documento>_AAAA-MM-DD.<ext>` (`historico`, `atestado_matricula`,
  `declaracao_vinculo`); se existir, `<nome> (1).<ext>`, `(2)`… (padrão único do projeto,
  `downloads.salvar_sem_sobrescrever`: `open(…, "xb")`, nunca sobrescreve).
- Retorno: `documento`, `caminho`, `tamanho`, `mime`, `autenticacao`. HTML: bloco
  `#autenticacao` (código, número, URL, data de emissão). PDF (histórico, declaração de
  vínculo): texto extraído com `pypdf` (puro Python); o rodapé real traz "... acesse
  https://sigaa.unir.br/sigaa/public, informando a matrícula, data de emissão e o código de
  verificação: <10 caracteres>", então vêm `codigo_verificacao` e `url_verificacao`;
  `numero_documento` e `emitido_em` ficam `null` (não aparecem no PDF). Conferido no SIGAA
  real em 15/12/2026; PDF sem texto ou corrompido devolve `autenticacao: null` sem erro.

### Respostas tratadas

1. PDF (ou outro binário) → salvo como veio.
2. HTML com `#relatorio-container`/`#autenticacao` → documento imprimível, salvo como `.html`.
3. HTML intermediário com link para o arquivo (`href` com `.pdf` ou texto
   "PDF/Baixar/Download") → o link é seguido **uma** vez.
4. HTML com mensagens (`extract_messages`) → erro com a mensagem do SIGAA.
5. HTML com formulário a preencher (select/text/radio…) → erro "não suportado": a ferramenta
   nunca envia formulários (poderia gerar uma solicitação oficial).
