# Feature: ouvidoria

Módulo: `src/sigaa_mcp/features/ouvidoria.py` (utilitários comuns em `features/_outros.py`).
Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do discente (beta), conta de
graduação **sem manifestações nem processos** (as duas páginas só foram vistas vazias).
Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `manifestacoes_ouvidoria(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Ouvidoria > Acompanhar Manifestações | 2 |
| `ler_manifestacao(protocolo, atualizar=False)` | `SOMENTE_LEITURA` | idem + ícone "Visualizar Detalhes da Manifestação" | 3 |
| `processos_aluno(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Consultar Processos do Aluno | 2 |

Cache: `ouvidoria:manifestacoes`, `ouvidoria:manifestacao:<protocolo>`, `ouvidoria:processos`.

## ⛔ Nunca acionar (nesta feature)

As ferramentas daqui só consultam: nunca acionam "Entrar em Contato" (nova manifestação) nem
o ícone `email_go.png` "Responder Pedido de Esclarecimento" de cada linha. Essas escritas
existem em `features/comunicacao_escrita.py` (`abrir_manifestacao_ouvidoria`,
`responder_esclarecimento_ouvidoria`, com prévia + `token_confirmacao`; veja
`docs/features/comunicacao_escrita.md`). `_outros.abrir_visualizar` só aciona ícones com
rótulo "Visualizar/Abrir/Ver/Detalhes" (ou `view.gif`) e recusa rótulos com
responder/enviar/cadastrar/remover/excluir/cancelar/inativar/alterar/participar/solicitar.

## Acompanhar Manifestações

- `/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf`, h2 "Portal do Discente >
  Acompanhar Manifestações", `form#formBusca`, legenda `div.infoAltRem`: `view.gif` =
  "Visualizar Detalhes da Manifestação", `email_go.png` = "Responder Pedido de
  Esclarecimento".
- `table.listagem` caption **"Manifestações Encontradas(n)"** (o `n` vira `total`). Vazio:
  `tr.vazio > td` "Não foi encontrada nenhuma manifestação cadastrada para seu usuário."
  (sem `thead`).
- Com dados (não visto na UNIR; estrutura do JSP público
  `ouvidoria/Manifestacao/discente/acompanhar.jsp`): a `table.listagem` externa (caption)
  tem uma linha de grupo `td.subFormulario` "Minhas Manifestações(n)" e, numa
  `<tr><td>`, **outra `table.listagem` aninhada** com `thead` (Data de Cadastro, Número/Ano,
  Status, Categoria do Solicitante, Título e três colunas de ícones) e linhas de dados
  feitas de **`th`** (não `td`). O status respondido vem dentro de um `<p>` verde. Cada
  linha tem o botão-imagem `h:commandButton image="/img/view.gif"` "Visualizar Detalhes da
  Manifestação" (`input type=image`, `actionListener` com `f:attribute idManifestacao`) e,
  se `esperandoEsclarecimento`, o `h:commandLink` "Responder Pedido de Esclarecimento".
  Quando há cópias, vem outro grupo "Manifestações Copiadas Para Mim(n)" com a mesma tabela
  (categoria = "Manifestação Sigilosa" se anônima).
- Leitura: `_outros.linhas_listagem_aninhada` (também usada por `comunicacao_escrita`):
  cabeçalho de cada tabela, linhas que contêm tabela ignoradas, `th` aceito como dado,
  `grupo` = linha `subFormulario` anterior sem a contagem. A leitura genérica
  (`ler_tabela`) tratava a tabela interna inteira como "mensagem" e devolvia lista vazia
  (corrigido em 16/12/2026). O formato simples (uma tabela com `td`) continua aceito.
- Atalhos: `protocolo` (Protocolo, Número/Ano, Nº, Código), `assunto` (Assunto, Título,
  Categoria), `data` (Data de Cadastro...), `situacao` (Situação, Status) e `grupo`. Todas
  as colunas em `campos`.

## Detalhe (`ler_manifestacao`)

Escolhe a linha pelo protocolo exato, posição ("1") ou trecho único de qualquer coluna e
aciona o ícone de visualizar (no JSP, o botão-imagem: POST do `formBusca` com
`<name>.x`/`<name>.y`; também link `jsfcljs` ou GET). O detalhe é lido de
forma genérica: pares rótulo/valor (`th`+`td`, `td.label`+`td`, `td` terminado em ":" +
`td`, `dt`+`dd`); atalhos `manifestacao` (Manifestação, Mensagem, Texto, Descrição) e
`resposta` (Resposta, Parecer, Despacho). Campos pessoais (Nome, Manifestante, Interessado,
CPF, RG, E-mail, Telefone, Endereço...) ficam de fora; CPF, telefones e e-mails não
institucionais (fora de `unir.br`) são trocados por "[... omitido]" nos textos.

## Consultar Processos do Aluno

Sem processos o SIGAA **volta ao portal** com `#painel-mensagens div.alert-danger`:
`<p><b>Ops!</b></p><ul><li>Não existe nenhum processo cujo identificador é sua matricula.
Matricula: NNNN</li></ul>`. `parsers.extract_messages` devolve "Ops! Não existe nenhum
processo..." e `_outros.mensagens` **remove a matrícula** do texto.
Com processos (não visto): `table.listagem` lida dinamicamente; atalhos `numero` (Processo,
Número, Protocolo), `assunto`, `data` (Data, Cadastro, Autuação), `situacao` e
`unidade_atual` (Unidade Atual, Localização, Unidade de Destino, Unidade); colunas pessoais
(Interessado...) ficam de fora.

## Sem validação real

- Lista de manifestações com dados, página de detalhe e resposta (estrutura do JSP público;
  testada só com HTML sintético). O detalhe (`detalhes_manifestacao.jsp` +
  `dados_detalhes_manifestacao.jsp`) usa `td` em negrito terminado em ":" e um histórico
  com várias tabelas; `resposta` prefere o rótulo exato "Resposta" (resposta ao
  manifestante) ao de "Resposta à Ouvidoria", mas só a primeira de cada rótulo entra.
- Lista de processos com dados (página interna desconhecida; se não tiver `table.listagem`
  nem mensagem, vira erro de layout em vez de lista vazia).
