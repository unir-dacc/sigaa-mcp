# CLAUDE.md

Guia para agentes (Claude Code) e pessoas que contribuem com o **sigaa-mcp**: um servidor MCP
que acessa o SIGAA da UNIR por scraping, em nome do próprio estudante. Projeto de PIBIT
(DACC/UNIR).

## Comandos

```bash
uv sync                                   # instala dependências
uv run ruff check . && uv run ruff format --check .   # lint + formatação
uv run pytest                             # unitários + integração + protocolo MCP (sem rede)
uv run --env-file .env pytest -m e2e      # e2e contra o SIGAA REAL (precisa de .env)
uv run --env-file .env sigaa-debug turma <CODIGO>     # salva HTML real em dumps/
npx @modelcontextprotocol/inspector uv run sigaa-mcp  # inspecionar o servidor
```

## Regra de ouro: toda mudança vem com testes

Nenhuma funcionalidade ou correção está pronta sem testes nas três camadas:

1. **Unitário** (`tests/test_parsers.py`): parser novo/alterado testado com HTML de
   `tests/fixtures.py`.
2. **Integração** (`tests/test_client.py`): o fluxo de navegação novo é exercitado contra o
   `FakeSigaa` (`httpx.MockTransport`), incluindo os POSTs JSF esperados.
3. **E2E** (`tests/e2e/test_sigaa_real.py`): um teste contra o SIGAA real, marcado com
   `e2e`, com asserções **só de formato/estrutura** (nunca valores pessoais).

Além disso, `tests/test_server_stdio.py` garante que toda ferramenta nova aparece pelo
protocolo MCP: atualize o conjunto `FERRAMENTAS`.

Antes de concluir uma tarefa:
- `uv run ruff check . && uv run ruff format --check . && uv run pytest` precisam passar;
- se existir `.env`, rode também `uv run --env-file .env pytest -m e2e`;
- atualize `README.md` (checklist de funcionalidades), `docs/mapeamento-sigaa.md` (páginas e
  seletores novos) e `docs/roadmap.md`.

## Fluxo para uma nova funcionalidade

1. Salve o HTML real com `sigaa-debug` (vai para `dumps/`, que é ignorado pelo git).
2. Documente a página em `docs/mapeamento-sigaa.md`: URL, formulários, seletores e mensagens.
3. Crie uma fixture **sintética** em `tests/fixtures.py` com a mesma estrutura: copie as tags,
   classes e ids e troque todo o conteúdo por dados fictícios.
4. Escreva o parser (função pura em `parsers.py`) e o teste unitário.
5. Adicione a navegação em `client.py` (método `html_*`) e o teste de integração.
6. Exponha a ferramenta em `server.py` e escreva o teste e2e.
7. Marque o item no checklist do README.

## Arquitetura (resumo; detalhes em `docs/arquitetura.md`)

- `server.py`: ferramentas MCP (`MCPServer`, SDK `mcp` 2.x), cache com TTL e erros amigáveis.
- `client.py`: sessão httpx, login/re-login, limite de taxa e lock (o JSF exige navegação
  sequencial).
- `jsf.py`: interpreta `onclick="jsfcljs(...)"` e monta o POST com `javax.faces.ViewState`.
- `parsers.py`: HTML → dataclasses de `models.py`. Sem I/O.

## Boas práticas de código

**Estilo**
- Python 3.12+, tipagem em todas as funções públicas (`str | None`, não `Optional`).
- `ruff` é a fonte da verdade (linha de 100 colunas). Não desative regras sem justificar.
- Nomes de domínio em português, iguais aos do SIGAA (`turma`, `periodo`, `frequencia`);
  termos técnicos em inglês quando forem o padrão (`client`, `parser`, `cache`).
- Docstrings curtas dizendo o **porquê** e a origem do dado (página/menu do SIGAA).
- Funções pequenas e puras sempre que possível; I/O concentrado em `client.py`.

**Scraping robusto**
- **Nunca** fixar ids `j_id_jsp_*` nem `frontEndIdTurma`: eles mudam por versão ou sessão.
  Localize links pelo texto visível (`jsf.find_link`) ou pela linha da tabela.
- Prefira classes semânticas estáveis (`tabelaRelatorio`, `topico-aula`, `menu-direita`) a
  posições ou estilos inline.
- Leia cabeçalhos de tabela dinamicamente em vez de assumir a ordem das colunas.
- Trate "sem dados" como estado válido: devolva as mensagens do SIGAA (`extract_messages`) em
  vez de falhar.
- Ao detectar mudança de layout, lance `SigaaError` com mensagem clara; não devolva dados
  silenciosamente errados.

**Ferramentas MCP**
- Somente leitura por padrão, com `annotations=_SOMENTE_LEITURA`.
- Qualquer ação de **escrita** (enviar tarefa, matrícula etc.) exige: anotação
  `destructiveHint`, parâmetro de confirmação explícita, teste de integração cobrindo a
  recusa sem confirmação, e **nenhum** teste e2e que execute a escrita de verdade.
- Docstring da ferramenta = descrição para o modelo: diga o que retorna e explique os
  argumentos.
- Erros esperados viram `{"erro": "..."}` legível; não deixe stack trace vazar.
- Retornos em dataclasses → `to_dict`; campos vazios como `None`, não `"--"`.

**Uso responsável do SIGAA**
- Respeite `SIGAA_INTERVALO` (≥ 1 s) e o cache; nada de requisições em paralelo na sessão.
- Não crie varreduras em massa nem acesse dados de terceiros.

## Segurança e dados pessoais (inegociável)

- **Nunca** commitar `.env`, `dumps/`, HTML real, nomes, matrículas, CPF, e-mails, ids de
  sessão/ViewState. Revise `git diff --cached` antes de cada commit.
- Fixtures são sempre sintéticas ou anonimizadas.
- Credenciais só por variável de ambiente; nunca em log, retorno de ferramenta ou mensagem
  de erro.
- Agentes não leem nem imprimem o conteúdo de `.env` e não digitam senhas: quem roda o
  e2e/sigaa-debug é o código, com o `.env` do usuário.
- Testes e2e não imprimem dados pessoais e não fazem asserções sobre eles.

## Git

- Commits em português no padrão Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`,
  `refactor:`, `ci:`).
- O CI (`.github/workflows/ci.yml`) roda lint, formatação e testes em Python 3.12 e 3.13 a
  cada push/PR. O e2e no CI é manual (`e2e.yml`); prefira rodar localmente.
