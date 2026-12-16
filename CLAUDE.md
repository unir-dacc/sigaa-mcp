# CLAUDE.md

Guia para agentes (Claude Code) e pessoas que contribuem com o **sigaa-mcp**: um servidor MCP
que acessa o SIGAA da UNIR por scraping, em nome do próprio estudante (DACC/UNIR).

## Comandos

```bash
uv sync                                   # instala dependências
uv run ruff check . && uv run ruff format --check .   # lint + formatação
uv run pre-commit install                 # uma vez: ruff lint+format (e bloqueio de .env/dumps) a cada commit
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

Além disso, `tests/test_server_stdio.py` garante que **todas** as ferramentas aparecem pelo
protocolo MCP (stdio e HTTP) com as anotações certas: acrescente a ferramenta nova ao conjunto
da categoria (`SOMENTE_LEITURA`, `DOWNLOAD_LOCAL` ou `ESCRITA`; e `COM_PERIODO` se aceitar
`periodo`). O teste falha se sobrar ou faltar ferramenta.

Infra de teste compartilhada: `tests/fake_sigaa.py` (`FakeSigaa`: login, portal, turmas do
portal e de "Ver turmas anteriores", Frequência; rotas extras via `rotas=[...]`; POST multipart
não é decodificado) e `tests/fixtures.py` (`PORTAL` com o menu Ensino, `TURMA_VIRTUAL` com o
menu lateral completo, `turma_virtual(codigo, nome, periodo)`, `TURMAS_ANTERIORES`).

Antes de concluir uma tarefa:
- `uv run ruff check . && uv run ruff format --check . && uv run pytest` precisam passar;
- se existir `.env`, rode também `uv run --env-file .env pytest -m e2e`;
- atualize `README.md` (checklist de funcionalidades), `docs/mapeamento-sigaa.md` (páginas e
  seletores novos) e `docs/roadmap.md`.

## Fluxo para uma nova funcionalidade

1. Salve o HTML real com `sigaa-debug` (vai para `dumps/`, que é ignorado pelo git).
2. Documente a página em `docs/features/<nome>.md`: URL, formulários, seletores e mensagens
   (descobertas gerais sobre o SIGAA vão para `docs/inventario-sigaa.md`).
3. Crie HTML **sintético** com a mesma estrutura (no teste da feature, ou em
   `tests/fixtures.py` se for compartilhado): copie tags, classes e ids e troque todo o
   conteúdo por dados fictícios.
4. Escreva o parser (função pura) e o teste unitário, reaproveitando os helpers do núcleo.
5. Escreva a navegação com o `Navegador` e o teste de integração (`FakeSigaa`).
6. Exponha a ferramenta com `@ferramenta` e escreva o teste e2e.
7. Marque o item no checklist do README.

## Como adicionar uma feature (padrão obrigatório)

Cada funcionalidade do SIGAA vive em **um módulo próprio**, para que várias pessoas/agentes
trabalhem em paralelo sem conflito:

| Arquivo | Conteúdo |
|---|---|
| `src/sigaa_mcp/features/<nome>.py` | dataclasses, parsers (funções puras), navegação e `@mcp.tool` |
| `tests/features/test_<nome>.py` | unitários (parser) + integração (`FakeSigaa` com `rotas`) |
| `tests/e2e/test_<nome>.py` | e2e no SIGAA real (`pytestmark` igual a `tests/e2e/test_sigaa_real.py`) |
| `tests/ferramentas/<nome>.py` | conjuntos `SOMENTE_LEITURA`, `DOWNLOAD_LOCAL`, `ESCRITA` (e `COM_PERIODO`) com as ferramentas da feature, conferidos pelo teste de protocolo |
| `docs/features/<nome>.md` | mapeamento da página: caminho no menu, formulários, seletores, mensagens |

Esqueleto de `features/<nome>.py`:

```python
from typing import Any

from sigaa_mcp.app import SOMENTE_LEITURA, cached, chave_turma, ferramenta, get_client
from sigaa_mcp.client import SigaaError
from sigaa_mcp.models import to_dict
from sigaa_mcp.parsers import clean, extract_messages, soup_of


def parse_algo(html: str) -> list[Algo]: ...  # puro, testável; layout estranho => SigaaError


async def html_algo(client, turma: str, periodo: str | None = None) -> str:  # navegação
    async with client.navegar() as nav:
        pagina = await nav.abrir_turma(turma, periodo)
        return (await nav.clicar(pagina, "Notícias")).text


@ferramenta(SOMENTE_LEITURA)
async def algo(turma: str, periodo: str | None = None, atualizar: bool = False) -> Any:
    """Descrição para o modelo: o que retorna e de onde vem.

    Args:
        turma: código (ex.: DIN00059) ou nome da disciplina.
        periodo: período letivo (ex.: "2025.1") para turmas de semestres anteriores.
        atualizar: ignora o cache e busca de novo no SIGAA.
    """

    async def f():
        return to_dict(parse_algo(await html_algo(get_client(), turma, periodo)))

    return await cached(chave_turma("algo", turma, periodo), f, atualizar)
```

`@ferramenta(ANOTACAO)` (de `app.py`) substitui `@mcp.tool(...)` + `try/except`: registra a
ferramenta e converte **qualquer** exceção em `{"erro": "..."}` legível (`SigaaError` pela
mensagem; `httpx.HTTPError` → "O SIGAA demorou demais..." / "erro HTTP 503..."; `OSError` →
erro de arquivo local; o resto → "Erro inesperado..." com o stack trace só no log). Basta
lançar `SigaaError` com uma mensagem clara. Para devolver erro sem exceção: `erro("mensagem")`.

O módulo é carregado sozinho (`features.carregar()`), sem precisar registrá-lo em outro lugar.

### Núcleo à disposição das features

`Navegador` (via `async with client.navegar() as nav`), todos com `timeout=` opcional por
requisição (segundos; padrão 30 s do cliente):
- `portal()` — portal do discente (login/re-login automático);
- `abrir_turma(turma, periodo=None)` — turma virtual por código ou nome. Sem `periodo`: "Minhas
  turmas" do portal; se não estiver lá (ou com `periodo` de outro semestre), usa
  `GET /sigaa/portais/discente/turmas.jsf` ("Ver turmas anteriores"). Confere código/período
  no cabeçalho da turma aberta. `abrir_turma_anterior(turma, periodo)` força a lista e devolve
  `(TurmaAnterior, página)`;
- `clicar(pagina, texto, exact=True)` / `clicar_link(pagina, tag_a)` — POST JSF (`jsfcljs`);
- `enviar(sub, files=None)` — envia formulário montado (escrita/busca; ver abaixo);
- `get(url)` — GET relativo ao SIGAA; garante login e, se a sessão caiu, refaz o login e repete.
Sessão perdida num POST vira `SigaaError("Sessão do SIGAA expirou...")` (o corpo só é lido
quando a resposta é HTML).

`parsers.py` (puro):
- mensagens: `extract_messages(html, incluir_globais=False)` (ul.erros/info/warning,
  `#painel-mensagens .alert-danger` "Ops! ...", `p.empty-listing` "Nenhum item foi
  encontrado"; ignora avisos globais como `div.alert-warning` e "O sistema será
  reiniciado..."), `mensagens_por_tipo(html) -> {"erros", "info", "avisos"}`,
  `resultado_operacao(html) -> {"confirmado": True|False|None, "mensagens"}`;
- datas (fuso `FUSO_SIGAA`, UTC-4): `datas_hora`/`data_hora`/`intervalo_data_hora`
  ("dd/mm/aaaa às HHhMM", "Inicia em ... e finaliza em ...", "dd/mm/aaaa hh:mm"),
  `formatar_data_hora` ("dd/mm/aaaa hh:mm"), `data_ordenavel`, `data_iso`, `intervalo_iso`
  ("De ... até ..." → ISO), `hoje_sigaa`;
- períodos e turma: `normalizar_periodo` ("2026/2" → "2026.2"), `semestre_atual(html)`,
  `cabecalho_turma_virtual(html) -> {codigo, nome, periodo}`, `separar_titulo_data`
  (título de tópico "Assunto (dd/mm/aaaa - dd/mm/aaaa)"), `linhas_turmas_anteriores`,
  `parse_turmas_anteriores`, `escolher_turma_anterior`;
- `soup_of`, `clean`, `clean_multiline`, `parse_turma_virtual`, `parse_turmas_portal`...

`jsf.py`: `find_link(soup, texto)` (link pelo texto), `find_link_por_titulo(raiz, regex,
somente_jsf=False)` (links-ícone pelo `title`/`alt` da imagem, ex.: "Visualizar"),
`linhas_internas(tabela)` (só `tr` sem `tr` dentro: use antes de procurar links por linha em
tabelas aninhadas, como a de Tarefas), `find_form`, `form_fields`, `build_submission`,
`FormSubmission`.

`downloads.py` (ferramentas `DOWNLOAD_LOCAL`): `pasta_destino(pasta, *partes)` (pasta do
usuário ou `SIGAA_DOWNLOAD_DIR/<partes>`), `sanitizar_nome`, `nome_arquivo(nome_no_sigaa,
resp)`, `salvar_sem_sobrescrever(pasta, nome, conteudo)` — **padrão único**: nunca sobrescreve,
usa `nome (1).ext`, `nome (2).ext`...; `nome_content_disposition`, `mime_de`, `extensao_de`,
`eh_pdf`, `eh_html`, `eh_anexo`, `eh_pagina` (HTML sem `attachment` = o SIGAA devolveu uma
página, em geral de erro, e não o arquivo).

`app.py`: `ferramenta`, `erro`, `cached`, `chave_turma(prefixo, turma, periodo)`,
`invalidar_cache`, `acao_escrita` (abaixo), anotações `SOMENTE_LEITURA`/`DOWNLOAD_LOCAL`/
`ESCRITA`. `erros.py`: `SigaaError`, `LoginError`, `TurmaNaoEncontrada` (também exportadas por
`client.py`).

Para mapear páginas reais: `uv run --env-file .env sigaa-debug caminho [--turma X] "Link" ...`
(veja `sigaa-debug --help`).

**Arquivos do núcleo** (`app.py`, `client.py`, `jsf.py`, `parsers.py`, `models.py`,
`downloads.py`, `erros.py`, `server.py`, `tests/fixtures.py`, `tests/fake_sigaa.py`,
`tests/e2e/conftest.py`, `README.md`, `docs/roadmap.md`): ao
trabalhar numa feature em paralelo com outras, **não os edite**. Se precisar de algo no
núcleo, implemente localmente no módulo da feature e relate a sugestão; quem integra
(orquestrador) move para o núcleo e atualiza README/roadmap.

**Prioridade das features:** primeiro o que é comum a todo SIGAA e usado por qualquer
estudante (turma virtual, notas, documentos, calendário); depois o que é específico
(biblioteca, bolsas, pesquisa, estágio...). O inventário fica em `docs/inventario-sigaa.md`.

## Arquitetura (resumo; detalhes em `docs/arquitetura.md`)

- `app.py`: instância `MCPServer` (SDK `mcp` 2.x), anotações, `@ferramenta` (erros
  centralizados), `acao_escrita`, cache com TTL e cliente compartilhado.
- `server.py`: ferramentas do núcleo + `features.carregar()`; `features/`: uma funcionalidade por módulo.
- `client.py`: sessão httpx, login/re-login, limite de taxa, lock (o JSF exige navegação
  sequencial) e `Navegador` (passos de navegação, inclusive turmas de outros semestres).
- `jsf.py`: interpreta `onclick="jsfcljs(...)"` e monta o POST com `javax.faces.ViewState`.
- `parsers.py`: HTML → dataclasses de `models.py`; mensagens, datas e cabeçalhos. Sem I/O.
- `downloads.py`: nomes seguros, gravação sem sobrescrever e detecção de tipo dos downloads.
- `erros.py`: exceções (`SigaaError` e derivadas).

## Compatível com qualquer IA

O sigaa-mcp é para **qualquer cliente MCP** (Claude, ChatGPT/Codex, Gemini, Copilot, Cursor,
modelos locais...), não só para o Claude:
- nomes, descrições (docstrings) e mensagens de ferramentas devem ser neutros, sem citar um
  cliente ou modelo específico;
- use só recursos do protocolo MCP padrão (tools + annotations); não dependa de comportamento
  de um cliente específico;
- toda proteção de escrita fica no servidor (prévia + `confirmar`), nunca só no prompt;
- retornos em JSON simples e autoexplicativo (modelos menores também precisam entender);
- ao adicionar opção de execução, atualize `docs/clientes.md`;
- o transporte HTTP só escuta em localhost sem `--permitir-rede` (não há autenticação).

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
  Localize links pelo texto visível (`jsf.find_link`), pelo `title`/`alt` do ícone
  (`jsf.find_link_por_titulo`) ou pela linha da tabela (`jsf.linhas_internas` se houver
  tabelas aninhadas).
- Prefira classes semânticas estáveis (`tabelaRelatorio`, `topico-aula`, `menu-direita`) a
  posições ou estilos inline.
- Leia cabeçalhos de tabela dinamicamente em vez de assumir a ordem das colunas.
- Trate "sem dados" como estado válido: devolva as mensagens do SIGAA (`extract_messages`,
  que já inclui "Ops! ..." do portal e "Nenhum item foi encontrado" e ignora avisos globais) em
  vez de falhar.
- Ao detectar mudança de layout, lance `SigaaError` com mensagem clara; não devolva dados
  silenciosamente errados.

**Ferramentas MCP**
- Consultas: `annotations=SOMENTE_LEITURA`. Downloads para o disco local: `DOWNLOAD_LOCAL`
  (salve com `downloads.salvar_sem_sobrescrever` em `downloads.pasta_destino(pasta, ...)`).
- Docstring da ferramenta = descrição para o modelo: diga o que retorna e explique os
  argumentos.
- Use `@ferramenta(...)`: erros viram `{"erro": "..."}` legível e nenhum stack trace vaza.
- Ferramenta por turma: aceite `periodo: str | None = None` (turmas de semestres anteriores) e
  passe para `nav.abrir_turma(turma, periodo)`; chave de cache com `chave_turma`.

**Ferramentas de escrita** (enviar tarefa, postar em fórum, responder questionário, votar em
enquete, alterar perfil, renovar empréstimo...): padrão único com `app.acao_escrita`, extraído
de `features/tarefas.py` (`enviar_tarefa` é o exemplo de referência):

```python
@ferramenta(ESCRITA)
async def fazer_algo(turma: str, texto: str, confirmar: bool = False) -> Any:
    """... (AÇÃO DE ESCRITA). Sem confirmar=true NADA é feito: devolve uma prévia. Mostre a
    prévia ao usuário e só chame de novo com confirmar=true após confirmação explícita."""
    async with get_client().navegar() as nav:
        pagina = ...  # abre o formulário (o POST precisa do ViewState desta página)
        previa = {"turma": turma, "texto": texto, ...}  # o que será feito, em JSON simples
        problemas = [...]  # validações locais (prazo, tamanho, campos); vazio = ok

        async def executar() -> dict:
            resp = await nav.enviar(sub)  # o POST de escrita
            return parsers.resultado_operacao(resp.text)  # {"confirmado", "mensagens"}

        return await acao_escrita(
            previa=previa, problemas=problemas, confirmar=confirmar, executar=executar,
            aviso="NADA foi feito. Mostre esta prévia ao usuário e peça confirmação explícita; "
            "só então chame fazer_algo de novo com confirmar=true.",
            cache_prefixo="algo:",  # cache invalidado após executar
        )
```

`acao_escrita` devolve `{"executado": False, "previa", "problemas", "aviso"}` sem confirmação;
recusa (sem executar) se houver `problemas`; depois de executar, invalida o cache e devolve
`{"executado": True, "confirmado_pelo_sigaa": True|None, "previa", "mensagens"}` ou
`{"erro": "O SIGAA recusou...", "executado": False}` (`chave="enviado"` etc. para renomear
`executado`). Regras obrigatórias:
- anotação `ESCRITA`, parâmetro `confirmar: bool = False` e toda a proteção **no servidor**;
- teste de integração (FakeSigaa) cobrindo a prévia sem confirmação (nada enviado), a recusa
  com problemas e o envio confirmado (corpo do POST conferido);
- e2e **só** com `confirmar=False` e com `pytest.mark.usefixtures("proibir_envio")`
  (`tests/e2e/conftest.py`: qualquer `Navegador.enviar` falha o teste);
- **execução real (`confirmar=true` no SIGAA real) só com autorização explícita do usuário
  para aquela ação específica**, nunca por iniciativa do agente, nem para "testar". Agentes
  validam no real apenas a prévia.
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
