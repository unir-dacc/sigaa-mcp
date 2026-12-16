# Feature: atendimento_coordenacao

Módulo: `src/sigaa_mcp/features/atendimento_coordenacao.py` (utilitários comuns em
`features/_outros.py`). Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do
discente (beta), conta de graduação **sem perguntas** (a página só foi vista vazia). Nenhum
dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `perguntas_coordenacao(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Coordenação de Curso > Atendimento ao Aluno | 2 |
| `ler_pergunta_coordenacao(pergunta, atualizar=False)` | `SOMENTE_LEITURA` | idem + ícone de abrir pergunta | 3 |

Cache: `atendimento:perguntas`, `atendimento:pergunta:<pergunta>`.

## ⛔ Fora do escopo

Enviar pergunta: `form#novaPergunta` (`novaPergunta:titulo`, `novaPergunta:pergunta`,
botões "Enviar" `novaPergunta:gravar` e "Cancelar") **nunca** é enviado. O e2e usa
`proibir_envio`.

## Página

- `/sigaa/geral/atendimento_aluno/form.jsf`, h2 "Portal do Discente > Atendimento ao Aluno",
  `div.descricaoOperacao#ajuda` ("A mensagem de resposta será enviada para seu email... Para
  ler a resposta basta clicar no ícone de abrir pergunta."), `div.infoAltRem` com a unidade
  de destino ("Sua Pergunta será enviada para COORDENAÇÃO DO CURSO ..."), o formulário e o
  aviso de campos obrigatórios.
- Sem perguntas: `<i></i><center>Não possui perguntas.</center>` logo após o formulário
  (sem `ul.info`): vira mensagem.
- Com perguntas (não visto): supõe-se `table.listagem` (cabeçalho lido dinamicamente;
  atalhos `titulo` (Título, Assunto, Pergunta), `data` (Data, Data de cadastro/envio),
  `situacao` (Situação, Status, Respondida)). Sem tabela e sem o aviso de lista vazia, a
  ferramenta devolve erro de layout em vez de lista vazia.

## Detalhe (`ler_pergunta_coordenacao`)

Escolhe a linha pelo título exato, posição ("1") ou trecho único de qualquer coluna e
aciona o ícone de abrir (link `jsfcljs`, GET ou botão-imagem `input[type=image]`, com
rótulo "Visualizar/Abrir/Ver..." ou `view.gif`; rótulos de escrita são recusados). O detalhe
é lido de forma genérica: pares rótulo/valor (`th`+`td`, `td.label`, `dt`+`dd`) e seções
(`caption`/`legend`/`h3`/`h4` + conteúdo); atalhos `pergunta`, `resposta`,
`data_resposta` ("Data da Resposta", "Respondida em") e `respondida_por` ("Respondida por",
"Responsável": nome do servidor exibido como responsável). Campos do estudante (Discente,
Matrícula, E-mail...) ficam de fora; CPF, telefones e e-mails não institucionais são
omitidos dos textos (e-mails `@unir.br` são mantidos).

## Sem validação real

Toda a parte com dados: lista de perguntas, ícone de abrir e página/modal de resposta. Se a
resposta abrir num modal AJAX (sem `jsfcljs`/href), a ferramenta devolve "Ícone de
visualização não encontrado" em vez de dados errados.
