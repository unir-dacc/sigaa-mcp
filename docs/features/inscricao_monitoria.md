# Feature: inscricao_monitoria

Módulo: `src/sigaa_mcp/features/inscricao_monitoria.py` (reaproveita `bolsas.montar_busca` e
os leitores de `monitoria`). Mapeado em **16/12/2026** no SIGAA da UNIR v4.19.16 (menu e busca
reais, sem seleções abertas) e nos JSPs públicos (`graduacao/agregador_bolsa/busca.jsp`,
`monitoria/DiscenteMonitoria/inscricao_discente.jsp`, `meus_projetos.jsp`,
`aceitar_recusar_monitoria.jsp`, `AgregadorBolsasMBean`, `DiscenteMonitoriaMBean`). Decisão do
usuário (16/12/2026): o MCP pode inscrever e responder a convocação. Dados bancários: fora do
escopo (nunca lidos para o retorno nem alterados).

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `selecoes_monitoria_abertas(termo=None, atualizar=False)` | `SOMENTE_LEITURA` | Monitoria > Inscrever-se em Seleção de Monitoria (busca tipo MONITORIA) | 3 |
| `inscrever_selecao_monitoria(projeto, email=None, telefone=None, qualificacoes=None, lattes=None, componente=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | ícone "Inscrever-se neste projeto" > "Inscrever-se na Seleção" | prévia 4; execução +1 + 2 (conferência) |
| `responder_convocacao_monitoria(projeto, aceitar, justificativa=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | Meus Projetos de Monitoria > "Aceitar ou Recusar Monitoria" > "Confirmar" | prévia 2; execução +1 + 1 |

Cache `monitoria:inscricao:selecoes`; as escritas invalidam `monitoria:*`.

## Páginas

- **Busca** (`agregadorBolsas.iniciarBuscar`, real): h2 "Vagas de Bolsas Disponíveis na UNIR",
  `form#busca` (`busca:tipo` 1=MONITORIA, ano, orientador, disciplina, unidade, centro...;
  botões `busca:btaoBuscar`/`busca:btaoCancel`). É a mesma página de Bolsas > Oportunidades de
  Bolsa. Sem seleções (real): "Ops! Nenhum registro localizado.".
- **Resultado com dados** (modelado pelo JSP): `form#listagemResultado` > `table.listagem`
  "Oportunidades encontradas(n)", agrupada por unidade (`td.responsavelBolsa`): Descrição da
  Bolsa | Vagas Remuneradas | Vagas Voluntárias | Responsável | ícones "Detalhes do projeto",
  **"Inscrever-se neste projeto"** (só se a prova está aberta; parâmetro `id` = prova →
  `id_selecao`) e "Enviar Mensagem ao Responsável pela Bolsa".
- **Inscrição** (`iniciarInscricaoDiscente`: valida inscrição anterior, componentes exigidos e
  Cadastro Único; só abre a tela): "Dados da Prova Seletiva" (Projeto Ensino, Título da Prova,
  Inscrições até, Data da Prova, Vagas, Situação, Outras Informações), "Lista de Requisitos"
  (`:dtComponentesProva`: Obrigatório, Componente Curricular), **Dados bancários (ignorados)** e
  Dados do Aluno: `:email_dados_aluno`, `:telefone_dados_aluno` (**maxlength 8** no JSP; a
  ferramenta lê o `maxlength` real), `:qualificacoes_dados_aluno` (textarea, obrigatória),
  `:lattes_dados_aluno` (URL opcional). Botões "<< Voltar", **"Inscrever-se na Seleção"**
  (`realizarInscricaoDiscente`: grava, e-mail ao coordenador e ao discente, volta ao portal com
  "Operação realizada com sucesso. E-mail de confirmação enviado para: ..." — o e-mail é
  anonimizado no retorno) e "Cancelar". Conferência: "Visualizar Resultado da Seleção".
- **Aceitar ou recusar** (ícone `monitoria/businessman_preferences.png` de Meus Projetos, só
  para CONVOCADO; `iniciarAceitarOuRecusarMonitoria` valida dados bancários de bolsistas e só
  abre o formulário): dados do projeto/prova/classificação/vínculo (o rótulo "Discente" é
  ignorado), `:SelectOneMenuAceita` (TRUE=SIM, FALSE=NÃO), `:justificativa` (obrigatória para
  recusar) e "Confirmar" (`aceitarOuRecusarMonitoria`). Sucesso: volta a Meus Projetos com
  "Operação realizada com sucesso.". `monitoria.link_icone` recusa ações de escrita, então o
  módulo usa `icone()` (mesma lógica, sem a recusa).

## Regras

Problemas (sem token): sem ícone de inscrição/aceite; mensagem do SIGAA ao abrir a tela (já
inscrito, requisitos, Cadastro Único, dados bancários inválidos...); e-mail inválido; telefone
maior que o campo; qualificações vazias; Lattes sem `http(s)://`; `componente` fora dos
requisitos; recusa sem justificativa; campo desconhecido. A prévia nunca mostra banco/agência/
conta.

## Sem validação real

Validado no real (16/12/2026): menu, busca vazia, erro legível sem seleção e sem projetos (MCP
stdio + e2e). **Não visto no real**: resultado com seleções, a tela de inscrição, a resposta da
inscrição, a tela de aceite e sua resposta — modelados pelos JSPs e testados no `FakeSigaa`.
