# Feature: bolsas

Módulo: `src/sigaa_mcp/features/bolsas.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), conta de graduação com adesões ao Cadastro Único, dois
registros de interesse e **sem** bolsas, assinaturas ou solicitações de auxílio/desbloqueio.
Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem (menu Bolsas) | Requisições |
|---|---|---|---:|
| `cadastro_unico(atualizar=False)` | `SOMENTE_LEITURA` | Cadastro Único > Consultar Adesões | 2 |
| `minhas_bolsas(atualizar=False)` | `SOMENTE_LEITURA` | Minhas Bolsas na Instituição | 2 |
| `oportunidades_bolsa(tipo=None, ano=None, filtro=None, so_com_vagas=False, so_meu_curso=False, limite=30, atualizar=False)` | `SOMENTE_LEITURA` | Oportunidades de Bolsa (busca) | 2 + 1 por tipo (8 com todos) |
| `registros_interesse(atualizar=False)` | `SOMENTE_LEITURA` | Acompanhar Meus Registros de Interesse | 2 |
| `acompanhar_bolsa_auxilio(atualizar=False)` | `SOMENTE_LEITURA` | Solicitação de Bolsas > Acompanhar Solicitação de Bolsa Auxílio | 2 |
| `acompanhar_desbloqueio_ru(atualizar=False)` | `SOMENTE_LEITURA` | Solicitação de Bolsas > Acompanhar Solicitação de Desbloqueio do RU | 2 |
| `declaracao_bolsista(atualizar=False)` | `SOMENTE_LEITURA` | Declaração de Bolsista > Visualizar Assinaturas | 2 |
| `baixar_declaracao_prioritario(pasta=None)` | `DOWNLOAD_LOCAL` | Cadastro Único > Declaração de Discente Prioritário | 2 |

Cada consulta = GET do portal + POST `jsfcljs` do item (link achado pelo texto). Cache
`bolsas:<consulta>`; em `oportunidades_bolsa` o cache guarda o resultado bruto por
tipos/ano/curso e `filtro`, `so_com_vagas` e `limite` são aplicados localmente (mudar só os
filtros não gera requisição).

## ⛔ Nunca clicar

Aderir (Cadastro Único), Assinar Declaração, Solicitação de Bolsa Auxílio, Solicitar
Desbloqueio de Acesso ao RU, Renovar Bolsa Auxílio; nas listas: "Editar Documentação",
"Cadastrar Interesse", "Participar da Seleção de Bolsas de Extensão", "Enviar Mensagem ao
Responsável", "Enviar documentação", "Solicitar recurso". `_ACOES` recusa qualquer texto que
comece com aderir/assinar/solicita.../renovar/cadastrar/enviar/participar (testado contra o
menu inteiro). O link "Detalhes do Cadastro Único" também **não** é seguido: abre o
questionário socioeconômico respondido (renda, grupo familiar, saúde), dado sensível.

Desde 16/12/2026, aderir, assinar, solicitar/renovar bolsa auxílio, pedir desbloqueio do RU e
registrar interesse existem como **escritas com prévia + confirmação** em outro módulo
([`bolsas_escrita.md`](bolsas_escrita.md)); este módulo de consultas continua recusando esses
links.

## Menu

Itens `jsfcljs` em `form#form` do portal, submenu `<li><a href="#">Bolsas</a><ul>...`:
Cadastro Único (Aderir, Consultar Adesões, Declaração de Discente Prioritário), Declaração de
Bolsista (Assinar Declaração, Visualizar Assinaturas), Oportunidades de Bolsa, Acompanhar
Meus Registros de Interesse, Minhas Bolsas na Instituição, Solicitação de Bolsas (Solicitação
de Bolsa Auxílio, Solicitar Desbloqueio de Acesso ao RU, Acompanhar Solicitação de Bolsa
Auxílio, Acompanhar Solicitação de Desbloqueio do RU, Renovar Bolsa Auxílio). Há também o
atalho "Consultar bolsas" (= Oportunidades). Todos os textos são únicos no portal.

## "Sem dados" volta ao portal (mensagem sem classe)

Minhas Bolsas e Visualizar Assinaturas, sem dados, devolvem o **portal** com a mensagem
**dentro do mesmo `div.alert.alert-warning`** do aviso global, como `<li>` de um `<ul>` sem
classe:

- "Não foram encontradas bolsas remuneradas pela instituição para este vínculo."
- "Caro discente, você não preencheu nenhuma declaração de não acúmulo de bolsas ainda."

`parsers.extract_messages` não lê esses `li` (pula o `div` que tem `li` e o `ul` não tem
classe) e ainda trataria o `div.alert-warning` como global. O helper local `mensagens()` lê
`#painel-mensagens li` e descarta só os avisos globais ("será reiniciado"...). Detecção de
"voltou ao portal": o link "Consultar Adesões" está na resposta.

## Páginas (real)

- **Consultar Adesões** (`/sigaa/sae/cadastro_unico/adesao/adesoes_discente.jsf`, h2 "Portal do
  Discente > Cadastro Único"): `div.infoAltRem` (Detalhes / Editar Documentação) e
  `table.listagem` caption "Minhas Adesões (n)". Cabeçalho `th`: Ano-Período | Data da
  adesão | Situação | `th[colspan=2]` vazio, **mas** cada linha tem 7 `td`: ano-período,
  uma coluna sem título (valor "SIM" em todas as linhas vistas), data, situação (VALIDADO,
  INDEFERIDO), parecer (texto longo; quando favorável cita "este parecer é válido até:
  dd/mm/aaaa"), ícone Detalhes (`title="Detalhes do Cadastro Único"`, `jsfcljs` com `id`) e
  ícone Editar (às vezes desabilitado, `seta_cinza.gif`). Por isso `parse_adesoes` lê pelo
  conteúdo (regex de período e de data), não pelo cabeçalho; a coluna sem título vai em
  `outros`. Não há "classificação" na lista nem nos detalhes.
- **Detalhes do Cadastro Único** (`visualizar_respostas.jsf`): `table.formulario` caption
  "Questionário Sócio Econômico" com as respostas (`span.radio.marcado`). **Não usado.**
- **Declaração de Discente Prioritário**: o POST do item devolve o PDF direto (~5,6 KB),
  com cabeçalho estranho `Content-Type: content-type: application/pdf; attachment;
  filename=declaracao_prioritario_<matrícula>.pdf` e sem `Content-Disposition`. O arquivo é
  salvo como `declaracao_prioritario_AAAA-MM-DD.pdf` em `$SIGAA_DOWNLOAD_DIR/documentos`
  (o nome sugerido traz a matrícula e é ignorado). Resposta HTML = erro com as mensagens.
- **Oportunidades de Bolsa** (`/sigaa/graduacao/agregador_bolsa/busca.jsf`, h2 "Vagas de Bolsas
  Disponíveis na UNIR"): `form#busca` com `select busca:tipo` (MONITORIA=1, EXTENSÃO=2,
  PESQUISA=3, APOIO TÉCNICO=4, AÇÕES INTEGRADAS=5, TUTORIA=6; o valor é lido da opção pelo
  texto), `busca:buscaAnoAtividade` (padrão: ano atual), filtros opcionais com checkbox
  (tipo de atividade, orientador, disciplina, unidade, centro, departamento, área CNPq,
  unidade administrativa, `busca:voltadaCursoCheck` "Trazer somente vagas correlatas ao
  perfil do meu curso") e os botões `busca:btaoBuscar` (Buscar) / `busca:btaoCancel`. A
  busca é `Navegador.enviar` com os campos do formulário + tipo + `busca:btaoBuscar=Buscar`.
  O resultado vem na mesma página (formulário de novo, reaproveitado para o próximo tipo):
  `div.infoAltRem` + `table.listagem` caption "Oportunidades encontradas(n)" fora do
  `form#busca` (em `form#listagemResultado`). Dois formatos:
  - **Pesquisa**: cabeçalho Descrição da Bolsa | Unidade | (ícones); linhas de grupo
    `td.responsavelBolsa[colspan=6]` "NOME DO DOCENTE: <small>N vaga(s) remunerada(s)</small>"
    seguidas das bolsas; Unidade = `span[title=nome completo]` com a sigla.
  - **Extensão**: Descrição da Bolsa | Vagas Remuneradas | Responsável | Unidade | (ícones).
  - Ícones: "Detalhes do projeto", "Cadastrar Interesse" (Pesquisa) ou "Participar da Seleção
    de Bolsas de Extensão", "Enviar Mensagem ao Responsável pela Bolsa" (nenhum é clicado).
  - Sem resultado: "Nenhum registro localizado." como `li` sem classe no `#painel-mensagens`
    (Monitoria, Ações Integradas, Tutoria em 15/12/2026) ou só o formulário de novo (Apoio
    Técnico). Em 15/12/2026: Pesquisa 110, Extensão 361 (página de ~940 KB): daí `limite`.
  - O **período** da bolsa não aparece na lista (só em "Detalhes do projeto", não aberto para
    economizar requisições): `periodo` fica `None`.
- **Acompanhar Meus Registros de Interesse**
  (`/sigaa/graduacao/agregador_bolsa/acompanhamento_interesse/lista.jsf`, h2 "Minhas
  inscrições"): `table.listagem` caption "Lista de Inscrições", `th` Descrição | Tipo da Bolsa |
  Status | (Enviar Mensagem) | (Visualizar Detalhes: GET `/sigaa/pesquisa/planoTrabalho/
  wizard.do?dispatch=view&obj.id=...`). Status ex.: `FINALIZADO (<font color="green">VOCÊ FOI
  SELECIONADO)</font>`.
- **Acompanhar Solicitação de Bolsa Auxílio** (`/sigaa/sae/BolsaAuxilio/acompanhamento.jsf`):
  `table.listagem` caption "PERÍODOS DE DIVULGAÇÃO DO RESULTADO" (cabeçalho em
  `thead > tr > td > b`: Tipo da Bolsa | Resultados | Município | Discentes permitidos) e
  `table.formulario` caption "Solicitações Encontradas" (`th`: Ano/Período da Solicitação |
  Tipo da Bolsa Auxílio | Data da solicitação | Situação da Bolsa Auxílio | 3 ícones: parecer,
  enviar documentação, solicitar recurso). Vazio: `td[colspan=4]` "Não foi encontrada nenhuma
  bolsa / solicitação.".
- **Acompanhar Solicitação de Desbloqueio do RU**
  (`/sigaa/sae/desbloqueioAcessoRU/acompanhar_solicitacao.jsf`): `table.listagem` caption
  "Solicitações de Desbloqueio do RU", `th` Ano-Período | **Nome do Discente** (removida) |
  Data de Cadastro da solicitação | Status da Solicitação | Período de Desbloqueio Solicitado
  | `td[colspan=4]` (ícones Justificativa / Baixar Arquivo). Vazio: `td[colspan=5]`
  "Não foi encontrado nenhuma solicitação para o calendário atual.".

Leitura genérica (`parse_tabela`): cabeçalho do `thead` (ou da primeira linha com `th`,
expandindo `colspan`), linhas só da própria tabela, colunas sem rótulo/vazias/pessoais
(Nome do Discente, Discente, Aluno, Matrícula, CPF, E-mail) fora; linha única com `colspan` =
mensagem. Página interna sem tabela nem mensagem = `SigaaError` (layout mudou).

## Sem validação real (a conta não tinha dados)

- **Minhas Bolsas na Instituição** e **Visualizar Assinaturas** com dados: só vistos voltando
  ao portal; a leitura com dados usa o padrão `table.listagem` (teste com HTML sintético).
- Solicitações de **bolsa auxílio** e de **desbloqueio do RU** com linhas (só as tabelas vazias
  foram vistas; os cabeçalhos são reais).
- Cadastro Único **sem nenhuma adesão** (formato da mensagem desconhecido; o parser aceita
  portal com mensagem, linha `colspan` ou mensagem do `#painel-mensagens`).
- Declaração de Discente Prioritário para quem **não** tem adesão validada (presume-se volta
  ao portal com mensagem; a ferramenta devolve erro com as mensagens).
- Oportunidades de Monitoria, Apoio Técnico, Ações Integradas e Tutoria **com** resultados
  (vazias em 15/12/2026); presume-se um dos dois formatos acima. O filtro `so_meu_curso` foi
  testado só no FakeSigaa.
