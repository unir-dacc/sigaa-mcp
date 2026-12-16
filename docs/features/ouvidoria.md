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

## ⛔ Nunca acionar

"Entrar em Contato" (nova manifestação) e o ícone `email_go.png` "Responder Pedido de
Esclarecimento" de cada linha. `_outros.abrir_visualizar` só aciona ícones com rótulo
"Visualizar/Abrir/Ver/Detalhes" (ou `view.gif`) e recusa rótulos com
responder/enviar/cadastrar/remover/excluir/cancelar/inativar/alterar/participar/solicitar.

## Acompanhar Manifestações

- `/sigaa/ouvidoria/Manifestacao/discente/acompanhar.jsf`, h2 "Portal do Discente >
  Acompanhar Manifestações", `form#formBusca`, legenda `div.infoAltRem`: `view.gif` =
  "Visualizar Detalhes da Manifestação", `email_go.png` = "Responder Pedido de
  Esclarecimento".
- `table.listagem` caption **"Manifestações Encontradas(n)"** (o `n` vira `total`). Vazio:
  `tr.vazio > td` "Não foi encontrada nenhuma manifestação cadastrada para seu usuário."
  (sem `thead`).
- Com dados (não visto): cabeçalho lido dinamicamente; atalhos `protocolo` (Protocolo,
  Número, Nº, Código), `assunto` (Assunto, Título, Categoria), `data` (Data..., Cadastro,
  Autuação), `situacao` (Situação, Status). Todas as colunas em `campos`.

## Detalhe (`ler_manifestacao`)

Escolhe a linha pelo protocolo exato, posição ("1") ou trecho único de qualquer coluna e
aciona o ícone de visualizar (link `jsfcljs`, GET ou botão-imagem). O detalhe é lido de
forma genérica: pares rótulo/valor (`th`+`td`, `td.label`+`td`, `td` terminado em ":" +
`td`, `dt`+`dd`); atalhos `manifestacao` (Manifestação, Mensagem, Texto, Descrição) e
`resposta` (Resposta, Parecer, Despacho). Campos pessoais (Nome, Manifestante, Interessado,
CPF, RG, E-mail, Telefone, Endereço...) ficam de fora; CPF, telefones e e-mails não
institucionais (fora de `unir.br`) são trocados por "[... omitido]" nos textos.

## Consultar Processos do Aluno

Sem processos o SIGAA **volta ao portal** com `#painel-mensagens div.alert-danger`:
`<p><b>Ops!</b></p><ul><li>Não existe nenhum processo cujo identificador é sua matricula.
Matricula: NNNN</li></ul>`. `parsers.extract_messages` (v. atual) não lê esse `li` (ignora
`div` com `li` e não seleciona o `li`): `_outros.mensagens` o lê e **remove a matrícula**.
Com processos (não visto): `table.listagem` lida dinamicamente; atalhos `numero` (Processo,
Número, Protocolo), `assunto`, `data` (Data, Cadastro, Autuação), `situacao` e
`unidade_atual` (Unidade Atual, Localização, Unidade de Destino, Unidade); colunas pessoais
(Interessado...) ficam de fora.

## Sem validação real

- Lista de manifestações com dados, página de detalhe e resposta (estrutura suposta;
  testada só com HTML sintético). Se o ícone de visualizar abrir um modal AJAX (sem
  `jsfcljs`/href), `ler_manifestacao` devolve erro "Ícone de visualização não encontrado".
- Lista de processos com dados (página interna desconhecida; se não tiver `table.listagem`
  nem mensagem, vira erro de layout em vez de lista vazia).
