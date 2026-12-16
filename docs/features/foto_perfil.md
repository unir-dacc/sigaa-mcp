# Foto do perfil

Módulo: `src/sigaa_mcp/features/foto_perfil.py`. Ferramentas:

- `foto_perfil(atualizar=False)` (somente leitura): se já há foto e o que o formulário aceita;
- `alterar_foto(arquivo, data_nascimento=None, cpf=None, confirmar=False,
  token_confirmacao=None)` (**escrita**; sem `confirmar=True` só devolve uma prévia, com
  `token_confirmacao` amarrado ao caminho real e ao SHA-256 do arquivo e aos dados informados;
  se o arquivo mudar depois da prévia, a confirmação é recusada). A variante de "Confirme Seus
  Dados" não entra no token (o SIGAA a troca a cada carga).

Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR, só abrindo a página (nenhum formulário
enviado). Ids `j_id_jsp_*` abaixo são exemplos: mudam por versão/página e **nunca** são fixados
no código.

## Caminho

Portal do discente (beta) → cabeçalho, menu da foto (`a#fotoUsuario` abre
`ul#detalhes-usuario`) → `div.foto-perfil > div.acoes > a` "Alterar", um **GET** para
`/sigaa/portais/discente/perfil.jsf` (página "Editar Perfil"). A ferramenta faz esse GET
direto (`Navegador.get`), sem passar pelo portal.

No cabeçalho, sem foto, as imagens são `/shared/beta/img/avatar_no_picture.gif`
(`alt="Usuário sem foto"`).

## Página "Editar Perfil"

- `h2` "Editar Perfil" + `div.descricaoOperacao`: "Caro discente, A foto adicionada ao seu
  perfil será utilizada no Portal da Turma como parte de sua identificação para os outros
  alunos e professores. Sugerimos discrição ao selecioná-la." (devolvido em `visibilidade`).
- `form#j_id_jsp_…_1`, `method=post`, **`enctype="multipart/form-data"`**,
  `action=/sigaa/portais/discente/perfil.jsf`, com `table.formulario` (caption "Dados do
  perfil"):
  - `input[type=hidden][name=idFoto]` (vazio; usado pela captura por webcam);
  - `img#fotoPerfil.fotoPerfil` `width=100 height=125`; sem foto, `src=/sigaa/img/no_picture.png`
    (com foto o `src` muda — ver "Sem validação real");
  - "Alterar foto:" dois `input[type=radio][name=tipoenviofoto]` **sem `value`**:
    `#tipoenviofotoarquivo` (marcado: "Enviando um arquivo do seu computador") e
    `#tipoenviofotowebcam` (Flash `CameraFotoSigaa.swf`, obsoleto). O navegador envia `on`
    para rádio sem `value`; a ferramenta faz o mesmo;
  - `input[type=file]#alterarFoto[name=alterarFoto]` **sem `accept`** e sem limite de tamanho
    declarado; dica: "(Atenção: Imagens menores que 70x70 poderão ficar desfocadas)";
  - `textarea#descricaoPessoal`, `textarea#areasInteresse`, `input#curriculoLattes`
    (`maxlength=300`) e `textarea[name=j_id_jsp_…_11]` (Assinatura, usada na caixa postal):
    **o mesmo POST grava o perfil inteiro**, então a ferramenta reenvia os valores atuais
    sem alteração (tirando a 1ª quebra de linha do `textarea`, como o navegador);
  - `div.confirmaSenha > table.subFormulario.confirmacao` (caption "Confirme Seus Dados"):
    hidden `inputHiddenOpcaoExibir` e `apenasSenha` + linhas `th.obrigatorio` que **variam a
    cada carga da página** (5 GETs seguidos em 15/12/2026 deram 3, 3, 1, 1, 2):
    | `inputHiddenOpcaoExibir` | Campos |
    |---|---|
    | `1` | `input#Data[name=Data]` (`title="Data de Nascimento"`, `maxlength=10`, máscara `##/##/####`) + senha |
    | `2` | só `input[type=password]#senha[name=senha]` |
    | `3` | `input#cpf[name=cpf]` (`maxlength=14`, `onblur="formataCPF(...)"`) + senha |

    O tipo de cada linha é deduzido do rótulo/`name` (senha = `type=password`; "nascimento";
    "cpf"); qualquer outro vira `outro` (não suportado, a ferramenta recusa);
  - botões `input[type=submit]` "Gravar perfil" (`.btn-primary`) e "Cancelar" (com
    `confirm(...)`); `javax.faces.ViewState`.

## Validações da ferramenta

- arquivo local existente e permitido para upload (`uploads.preparar_upload`, antes de acessar
  o SIGAA): recusa arquivos ocultos, de credenciais (`.env`, `id_rsa*`, `*.pem`...), de pastas
  de sistema/configuração e de dentro do projeto; com `SIGAA_UPLOAD_DIRS`, só dessas pastas;
- extensão `.jpg`, `.jpeg` ou `.png` (ou a lista do `accept`, se o SIGAA passar a declarar);
- conteúdo realmente PNG/JPEG (bytes iniciais) e coerente com a extensão;
- não vazio; até 5 MB (limite **local** de segurança; o SIGAA não declara limite — se passar a
  declarar "tamanho máximo de N MB" no formulário, vale o do SIGAA);
- "Confirme Seus Dados": a página é carregada (GET) até a variante poder ser preenchida com o
  que o usuário informou — a variante "só senha" sempre pode —, no máximo 3 vezes
  (`TENTATIVAS`); o POST usa a página (e o ViewState) da última carga. Sem conseguir, a prévia
  lista o dado pedido como problema ("O SIGAA pediu 'CPF'...: informe cpf"). Validações:
  `data_nascimento` em `dd/mm/aaaa` ou `aaaa-mm-dd` (enviada como `dd/mm/aaaa`), `cpf` com
  dígitos verificadores válidos (enviado como `000.000.000-00`), senha configurada no servidor;
- avisos (não impedem): imagem menor que o mínimo da dica (70x70) e proporção muito diferente
  da exibição (100x125).

A senha é a do login (`SIGAA_SENHA`), lida do cliente da sessão; nunca entra na prévia, no
log ou no retorno. Data de nascimento e CPF não são ecoados: a prévia mostra só
`confirmacao_pedida_pelo_sigaa` (rótulos) e `dados_informados` (nomes dos parâmetros).

## Envio (só no FakeSigaa)

POST multipart para o `action` com todos os campos do formulário (inclusive
`inputHiddenOpcaoExibir` da carga usada) + `tipoenviofoto=on`, os campos da variante
(`Data`/`cpf` e `senha`), o botão "Gravar perfil" e o arquivo em `alterarFoto`. O resultado é
interpretado por `parsers.resultado_operacao` (mensagem com "sucesso" → confirmado; `ul.erros`
→ recusado).

## Sem validação real

Nada foi gravado no SIGAA real (a troca exige autorização explícita do usuário). Ficaram sem
validação:

- a resposta do "Gravar perfil" (mensagem de sucesso, página de destino) e a mensagem de erro
  quando data de nascimento/CPF/senha não conferem;
- se existem outras variantes de "Confirme Seus Dados" além de 1/2/3 (só essas apareceram) e
  se o SIGAA aceita o CPF sem pontuação (a ferramenta envia formatado, como o `formataCPF`);
- se o SIGAA tem limite de tamanho/dimensão no servidor e como recusa formatos inválidos;
- o `src` de `img#fotoPerfil` quando já há foto (a detecção usa "não contém `no_picture`") e
  se aparece um botão de excluir foto (há CSS `.btnExcluirFoto` na página);
- se o SIGAA bloqueia a conta após várias confirmações com dados errados (por isso a
  ferramenta recusa localmente quando falta o dado pedido ou ele é inválido).
