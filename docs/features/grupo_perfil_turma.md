# Nome do grupo e perfil na turma (turma virtual)

Módulo: `src/sigaa_mcp/features/grupo_perfil_turma.py`. Ferramentas:

- `alterar_nome_grupo(turma, novo_nome, confirmar=False, token_confirmacao=None)` — **escrita**
- `perfil_turma(turma, atualizar=False)` — somente leitura
- `atualizar_perfil_turma(turma, perfil, confirmar=False, token_confirmacao=None)` —
  **escrita**

Ambas as escritas seguem `app.acao_escrita`: sem `confirmar=true` só devolvem a prévia, com
`token_confirmacao` (uso único, 10 min) amarrado a turma + grupo atual + novo nome (ou a turma +
texto do perfil); a execução exige `confirmar=true` **e** esse token. Timeout/falha de rede
durante o envio devolve `resultado_incerto: true` (conferir com `ver_grupo(turma,
atualizar=true)` / `perfil_turma(turma, atualizar=true)` antes de repetir).
Mapeado em 15/12/2026 no SIGAA v4.19.16 da UNIR (abrindo as páginas só para ver) e conferido
com os fontes públicos do SIGAA (`ava/GrupoDiscentes/ver_grupo.jsp`,
`GrupoDiscentesMBean.alterar`, `ava/PerfilUsuarioAva/form.jsp`, `PerfilUsuarioAvaMBean`).

## Alterar nome do grupo (Alunos > Ver Grupo)

Página `/sigaa/ava/GrupoDiscentes/ver_grupo.jsf` (estrutura em `participantes.md`).

- Diálogo PrimeFaces `div#formAva:panelGrupo` ("ALTERAR NOME DO GRUPO"):
  `input#formAva:nome` (`maxlength=55`, `onblur="processObjects()"`, que copia o valor para o
  oculto `formAva:idNomeGrupo`) e o botão `input[type=button][value=Alterar]` com
  `A4J.AJAX.Submit('formAva', event, {'parameters': {'<id do botão>': '<id>'},
  'containerId': '<região>'})` e `reRender="grupo"`.
- O POST é AJAX (`caixa_postal.a4j_submission`): campos do `formAva` + `formAva:nome` e
  `formAva:idNomeGrupo` com o novo nome + o parâmetro do botão + `AJAXREQUEST`.
- **Permissão**: o método `alterar` do bean não confere a configuração do docente; só a página
  esconde o ícone `a[title="Alterar Nome do Grupo"]`. Por isso a ferramenta recusa (problema
  na prévia) quando o ícone não está na página, além de: sem grupo, nome vazio, mais de 55
  caracteres, nome igual ao atual.
- Resultado: não há mensagem de sucesso. A resposta AJAX traz `span#formAva:grupo`
  re-renderizado; se o "Nome do Grupo" lido ali for o novo → `confirmado_pelo_sigaa=true`;
  outro nome → recusa; nada → `null` com aviso para conferir com `ver_grupo(atualizar=true)`.
- Cache `grupo:` invalidado após executar. Chave do retorno: `alterado`.

## Gerenciar Perfil (Turma > Gerenciar Perfil)

Página `/sigaa/ava/PerfilUsuarioAva/form.jsf`:

- `form` (id `j_id_jsp_*`), `legend` "Gerenciar seu perfil para esta turma";
- três ocultos sem nome semântico (`h:inputHidden`): id do perfil (`0` = ainda não
  cadastrado → `ja_cadastrado`), id da turma e id da pessoa — **nunca devolvidos**;
- **único campo editável**: `textarea[id$=":perfil"]` ("Perfil:", obrigatório), com TinyMCE
  (o valor é HTML). Foto, Lattes e dados pessoais não são editados aqui (o modal "Perfil do
  Discente" de Participantes mostra este texto como "Descrição" e o Lattes vem de outro lugar);
- botões `input[type=submit]` "Cadastrar" (cria e altera: `perfilUsuarioAva.salvar`) e
  "Cancelar" (não enviado).
- Sucesso: "Operação realizada com sucesso!" (`ul.info`) e volta à página principal da
  turma; erro de validação em `ul.erros`.

`perfil_turma` devolve `{turma, disponivel, ja_cadastrado, perfil (texto), campos_editaveis,
nao_editavel_aqui, mensagens}`. `atualizar_perfil_turma` converte o texto em HTML simples
(`caixa_postal.texto_para_html`: escapa e mantém parágrafos), envia `form_fields` + textarea +
"Cadastrar" e interpreta com `resultado_operacao`. Problemas: formulário ausente, texto vazio,
texto igual ao atual. Cache `perfil_turma:` invalidado após executar; chave `atualizado`.

## Testes

- `tests/features/test_grupo_perfil_turma.py`: parsers (diálogo, resposta AJAX, formulário de
  perfil novo/já cadastrado), validações, prévia sem POST de escrita, execução confirmada só
  no `FakeSigaa` (corpo do POST conferido, inclusive ISO-8859-1 e o botão "Cancelar" fora do
  corpo), recusas (sem permissão, sem grupo, nome mantido, perfil vazio, erro do SIGAA).
- `tests/e2e/test_grupo_perfil_turma.py`: só prévias, com `proibir_envio`.

## O que ficou sem validação real

- Nenhuma escrita foi executada no SIGAA real (regra do projeto). A resposta AJAX do
  "Alterar" e a página após "Cadastrar" foram modeladas pelos JSPs/beans públicos.
- Nas turmas da conta, o docente não permite alterar o nome do grupo: o ícone "Alterar Nome
  do Grupo" (e o fluxo com permissão) não foi visto no real.
- O perfil da conta estava vazio: o conteúdo da `textarea` com HTML existente foi testado só
  com HTML sintético.
