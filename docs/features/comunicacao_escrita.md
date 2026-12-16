# Feature: comunicacao_escrita

Módulo: `src/sigaa_mcp/features/comunicacao_escrita.py` (reaproveita `features/_outros.py`,
`atendimento_coordenacao` e `ouvidoria`). Mapeado em **16/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), e nos JSPs públicos do SIGAA (UFRN). Decisão do
usuário (16/12/2026): o MCP pode enviar pergunta à coordenação e abrir manifestação na
Ouvidoria. Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições (prévia) |
|---|---|---|---:|
| `enviar_pergunta_coordenacao(titulo, texto, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Outros > Coordenação de Curso > Atendimento ao Aluno | 2 (+1 POST e 2 de conferência ao confirmar) |
| `responder_esclarecimento_coordenacao(pergunta, texto, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem, ação "Responder Pedido de Esclarecimento" da linha (se existir) | 2 (sem a ação) / 3 |
| `formulario_manifestacao_ouvidoria(categoria=None, atualizar=False)` | `SOMENTE_LEITURA` | Outros > Ouvidoria > Entrar em Contato | 1 (externo) / 2–3 |
| `abrir_manifestacao_ouvidoria(tipo, assunto, texto, titulo=None, categoria=None, sigilo=None, arquivos=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem | 1 (externo) / 2–3 |
| `responder_esclarecimento_ouvidoria(manifestacao, texto, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Outros > Ouvidoria > Acompanhar Manifestações, ícone `email_go.png` | 3 |

Cache: `comunicacao:ouvidoria:<categoria>` (formulário). Escritas invalidam `atendimento:`
(pergunta/esclarecimento da coordenação) ou `ouvidoria:` (manifestação/esclarecimento).

## Proteções comuns

- Padrão `app.acao_escrita`: prévia com o texto completo + `token_confirmacao` amarrado aos
  parâmetros já resolvidos (título, texto, valores das opções escolhidas, caminho e SHA-256
  dos anexos); `resultado_incerto` em timeout no POST.
- Aviso da prévia: a mensagem é entregue à coordenação/Ouvidoria identificada com nome e
  matrícula e **não pode ser desfeita nem apagada pelo sigaa-mcp**.
- `avisos_privacidade` (não bloqueiam): CPF, e-mail, telefone, números de 9–12 dígitos
  (matrícula/documento) e nomes próprios de pessoas (3+ palavras capitalizadas, ou 2+ depois
  de "professor(a)", "aluno(a)", "colega", "servidor(a)", "Sr./Sra."...).
- **Campos desconhecidos bloqueiam**: todo controle visível do formulário (fora hidden e
  botões) precisa ser reconhecido (`classificar`: sufixo do `name` ou rótulo + tipo de
  controle esperado). Sobrou campo → problema "campos que o sigaa-mcp não conhece", sem token.
- Rótulos lidos na ordem: `label[for]` (também pelo sufixo do id: o JSP da Ouvidoria usa
  `for="anonima"`), `th` da linha, `label` da linha, `p.descricao` anterior (Atendimento ao
  Aluno), `caption` da tabela (Mensagem da Ouvidoria). Obrigatório = `class="required"`,
  `span.required` ou `img required.gif` no rótulo.
- `textarea` com editor (classe `mce`/`editor` ou script TinyMCE/CKEditor citando o id ou
  `textareas`): o texto vai como HTML (`texto_para_html`: escapa e usa `<p>`/`<br />`). Nas
  páginas vistas o campo é texto simples.
- Uploads só por `uploads.preparar_upload`, **antes** de acessar o SIGAA.

## Atendimento ao Aluno (pergunta)

HTML real (16/12/2026) igual ao JSP `geral/atendimento_aluno/form.jsp`:
`form#novaPergunta` (`application/x-www-form-urlencoded`, action
`/sigaa/geral/atendimento_aluno/form.jsf`), `div.infoAltRem` "Sua Pergunta será enviada para
<br/>COORDENAÇÃO DO CURSO DE ..." (vira `destino`), `p.descricao` "Informe um titulo" +
`input#novaPergunta:titulo` (sem `maxlength`), `p.descricao` "Elabore sua pergunta" +
`textarea#novaPergunta:pergunta`, botões `novaPergunta:gravar` "Enviar" e "Cancelar"
(`onclick confirm`).

- Abrir o item do menu (`AtendimentoAlunoMBean.novaPergunta`) só prepara a operação; para
  graduação exige aluno regular ("Na graduação, somente alunos regulares podem realizar
  esta operação." → formulário indisponível).
- Limites (`AtendimentoAlunoMBean.cadastrar`): título obrigatório e com **menos de 110
  caracteres** ("Seja mais breve no título. Máximo de 110 caracteres."); pergunta
  obrigatória (sem limite declarado: o sigaa-mcp limita a 20.000 caracteres).
- Sucesso: redireciona ao portal com "Sua pergunta foi enviada para a coordenação do seu
  curso. Você receberá a resposta por e-mail ou pode consultá-la pelo próprio SIGAA." (sem
  "sucesso" no texto: a ferramenta reconhece "pergunta foi enviada").
- Depois de executar, confere em `perguntas_coordenacao(atualizar=True)` (`conferencia`:
  `encontrada` True/False/None).

### Responder Pedido de Esclarecimento (coordenação)

O Atendimento ao Aluno do SIGAA padrão **não tem** essa ação: a lista (`table.listagem`,
`thead` com `td` "Pergunta", "Status") só tem o ícone "Ver Resposta"
(`habilitarDetalhes(id)`). `responder_esclarecimento_coordenacao` procura na linha um
link/botão com "esclarec" no `title`/`alt`/texto ou ícone `email_go`; sem ele devolve
`{"erro", "enviado": false, "disponivel": false, "sugestao"}` sem abrir nada (sugere
`enviar_pergunta_coordenacao`). Se existir (outra versão do SIGAA), abre o link
(`jsfcljs`/GET; botões não são acionados) e segue o mesmo fluxo da Ouvidoria abaixo.

## Ouvidoria > Entrar em Contato (manifestação)

**Na UNIR é externo**: o item é `<a href="#" onClick="javascript:redirectManual()">` e a
função, num `<script>` do portal, faz `window.open("https://sistema.ouvidorias.gov.br/
publico/Manifestacao/RegistrarManifestacao.aspx?ReturnUrl=%2f", "_blank")` (Fala.BR).
`destino_contato` acha o item dentro do `li` "Ouvidoria" (o "Entrar em Contato" da CAENE
fica em outra seção), segue a função JS até o `window.open`/`location` e compara o host com
o do SIGAA. Externo → `formulario_manifestacao_ouvidoria` e `abrir_manifestacao_ouvidoria`
devolvem `redirecionamento_externo: true`, `sistema`, `link` e `explicacao`, **sem enviar
nada nem gerar token** (só o GET do portal). Link `jsfcljs` → formulário interno;
`href` interno → GET.

Formulário interno (JSP `ouvidoria/Manifestacao/discente/form.jsp`; não visto na UNIR):
`form#formManifestacao` (`multipart/form-data`), tabela de identificação (Categoria de
Solicitante, Nome, Matrícula: nunca devolvida), `select#formManifestacao:categoria`
("Categoria do Assunto", `onchange="submit()"`: recarrega com os assuntos),
`select#...:assunto`, radios `...:tipo` ("Tipo da Manifestação"; padrão "Crítica" em
`preCadastrar`), `input#...:titulo` (`maxlength="50"`), `input[type=file]#...:ifuArquivo`,
checkbox `...:anonima` ("Desejo que meu sigilo seja mantido."; o sigilo **não** vale para a
Ouvidoria, só para a unidade que responde), `textarea#...:mensagem` (caption "Mensagem"),
botões `...:btn_notificar` "Cadastrar Manifestação" e "Cancelar".

- Validação no SIGAA: categoria, assunto, tipo, título e mensagem obrigatórios; anexo < 50 MB
  (ajuda: "no máximo 50Mb") e nome do arquivo ≤ 100 caracteres. O sigaa-mcp: `sigilo`
  obrigatório (true/false) quando há a opção, 1 anexo no máximo, `categoria` obrigatória se
  houver mais de uma, `titulo` padrão = assunto (cortado no `maxlength`).
- A categoria é escolhida com um `jsfcljs` sintético sem botão (equivalente ao
  `submit()` do `onchange`; só recarrega). O envio é multipart (arquivo vazio como parte sem
  `filename` quando não há anexo).
- Sucesso: página "Comprovante da Manifestação" com "Sua manifestação foi cadastrada com
  sucesso sob o número de protocolo/ano **N/AAAA**" (vira `protocolo`).

## Ouvidoria > Responder Pedido de Esclarecimento

Lista "Acompanhar Manifestações" (JSP `ouvidoria/Manifestacao/discente/acompanhar.jsp`):
`table.listagem` **aninhada** em outra `table.listagem`, linhas de dados feitas de `th`
(Data de Cadastro, Número/Ano, Status, Categoria do Solicitante, Título) e, quando
`esperandoEsclarecimento`, `h:commandLink title="Responder Pedido de Esclarecimento"` com
`email_go.png` e o parâmetro `idManifestacao` (`EsclarecimentoOuvidoriaMBean
.iniciarResponderEsclarecimento`: só prepara). `linhas_listagem` lê essas linhas pelo
cabeçalho de cada tabela com `_outros.linhas_listagem_aninhada`, a mesma leitura de
`manifestacoes_ouvidoria`/`ler_manifestacao`.

Página `ouvidoria/Esclarecimento/responder_esclarecimento.jsp`: `form#form`, "Solicitação de
Esclarecimento:" (devolvida na prévia), `textarea` sem id fixo na linha "Resposta:"
(`th.required`; `disabled` se já respondida → problema), botões "Responder Solicitação",
"<< Voltar" e "Cancelar"; abaixo, os detalhes da manifestação (dados do manifestante: nunca
devolvidos). Resposta vazia → "Resposta: Campo obrigatório não informado."; sucesso volta à
lista com "Resposta do esclarecimento para a manifestação de protocolo/ano N/AAAA enviada
com sucesso.".

## Sem validação real

Nenhuma escrita desta feature foi executada no SIGAA real (só prévias, com `proibir_envio`).
Ficou sem validação:

- a resposta real do "Enviar" da pergunta (mensagem no portal beta, possível recusa) e a
  conferência em `perguntas_coordenacao` (a conta não tem perguntas);
- o formulário interno da Ouvidoria inteiro (na UNIR o item leva ao Fala.BR): recarga por
  categoria via POST urlencoded num formulário multipart, envio multipart sem arquivo,
  comprovante;
- "Responder Pedido de Esclarecimento" da Ouvidoria (a conta não tem manifestações) e a
  variante da coordenação (inexistente no SIGAA padrão);
- detecção de editor HTML (nenhum dos formulários vistos usa editor).
