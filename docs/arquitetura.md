# Arquitetura

```
Cliente MCP (qualquer: Claude, ChatGPT/Codex, Gemini, Copilot, Cursor, modelos locais...)
        │  JSON-RPC via stdio (padrão) ou Streamable HTTP (/mcp, só localhost)
        ▼
server.py + features/*.py ── ferramentas (@ferramenta), cache em memória (TTL)
        │
app.py  ── MCPServer (SDK mcp 2.x), anotações, @ferramenta (erros → {"erro"}),
        │  acao_escrita (prévia + confirmação), cliente compartilhado
        ▼
client.py  ── SigaaClient: sessão httpx, login, re-login automático, limite de taxa,
        │      lock (navegação sequencial) e Navegador (passos de navegação JSF)
        │
        ├── jsf.py        ── interpreta links `jsfcljs(...)`, monta o POST com ViewState,
        │                    acha links-ícone e linhas de tabelas aninhadas
        ├── parsers.py    ── HTML → modelos (models.py); mensagens, datas, cabeçalhos; puro
        ├── downloads.py  ── nomes seguros, gravar sem sobrescrever, tipo do arquivo
        ├── uploads.py    ── arquivos locais que podem ir ao SIGAA (nada de segredos)
        └── erros.py      ── SigaaError, LoginError, TurmaNaoEncontrada
        │
        ▼
https://sigaa.unir.br  (SIGAA v4.19, JSF 1.2 + RichFaces 3.3.3)
```

## Módulos

| Arquivo | Responsabilidade |
|---|---|
| `server.py` | Ferramentas do núcleo (turmas, notas, frequência, turma virtual) e `features.carregar()`; ponto de entrada (stdio/HTTP) |
| `features/<nome>.py` | Uma funcionalidade por módulo: parsers próprios, navegação e ferramentas |
| `app.py` | `MCPServer`, anotações (`SOMENTE_LEITURA`, `DOWNLOAD_LOCAL`, `ESCRITA`), `@ferramenta`, `erro`, `acao_escrita`, cache (`cached`, `chave_turma`, `invalidar_cache`) |
| `client.py` | HTTP, cookies (`JSESSIONID`), login, detecção de sessão perdida, timeout por requisição, `Navegador` |
| `jsf.py` | Extrai `form` + parâmetros de `onclick` e monta a submissão; `find_link`, `find_link_por_titulo`, `linhas_internas` |
| `parsers.py` | Seletores CSS de cada página; mensagens (`extract_messages`, `mensagens_por_tipo`, `resultado_operacao`); datas (`FUSO_SIGAA`, `data_hora`, `intervalo_iso`...); `cabecalho_turma_virtual`; turmas anteriores. Sem I/O |
| `downloads.py` | `sanitizar_nome`, `salvar_sem_sobrescrever` (`nome (1).ext`...), `pasta_destino`, `mime_de`, `eh_pagina`... |
| `uploads.py` | `validar_arquivo_upload`/`preparar_upload`: resolve symlinks, recusa ocultos, segredos, pastas do sistema e do projeto; `SIGAA_UPLOAD_DIRS` |
| `models.py` | Dataclasses retornadas pelas ferramentas |
| `erros.py` | Exceções (sem dependências, usadas por parsers e cliente) |
| `debug.py` | CLI `sigaa-debug` para salvar HTML real localmente (`--periodo` para turmas antigas) |

## Por que navegação sequencial?

O JSF guarda o estado da árvore de componentes **no servidor**, associado à sessão. Cada
página tem um `javax.faces.ViewState`; um POST precisa do ViewState da página de onde o
"clique" saiu. Requisições paralelas na mesma sessão invalidam ViewStates entre si. Por isso o
`SigaaClient` usa um `asyncio.Lock` (`client.navegar()`) e cada operação refaz o caminho a
partir do portal (ex.: portal → turma → Frequência).

## Navegação JSF

Os links do SIGAA têm a forma:

```js
jsfcljs(document.getElementById('form'),
        {'form:j_id_jsp_1946451058_41':'form:j_id_jsp_1946451058_41',
         'frontEndIdTurma':'<id opaco>'}, '');
```

`jsf.py` localiza o `<a>` pelo **texto visível** (ou pelo `title`/`alt` do ícone, ou, para
turmas, pelo código da disciplina na mesma linha), lê o dicionário de parâmetros, junta com os
campos do formulário (incluindo o ViewState) e envia o POST para o `action` do formulário. Os
ids `j_id_jsp_*` **nunca** ficam fixos no código, pois mudam a cada versão do SIGAA.

## Abrir uma turma (`Navegador.abrir_turma(turma, periodo=None)`)

1. Portal do discente → "Minhas turmas" (semestre atual). Se a turma estiver lá (e o
   `periodo`, se informado, for o dela), clica no link (`frontEndIdTurma`).
2. Senão, `GET /sigaa/portais/discente/turmas.jsf` ("Ver turmas anteriores": todas as turmas
   já cursadas, por período), escolhe a linha pelo código/nome (+ período; disciplina cursada
   em mais de um período exige `periodo`) e clica em "Acessar Turma Virtual".
3. Confere código e período no cabeçalho da turma aberta (`#linkCodigoTurma`,
   `#linkPeriodoTurma`); se o SIGAA abriu outra turma, lança `SigaaError`.

A partir da página da turma, o menu lateral (`formMenu`) funciona igual para turmas atuais e
antigas (Frequência, Notícias, Tarefas, Arquivos...).

## Sessão e login

1. `GET /sigaa/verTelaLogin.do` → formulário `loginForm`
2. `POST /sigaa/logar.do?dispatch=logOn` com `user.login`, `user.senha` (+ campos ocultos)
3. Sucesso detectado pela presença do link `logar.do?dispatch=logOff`
4. Sessão perdida = URL `verTelaLogin` ou, **só em respostas HTML**, tela de login / "sessão
   expirou" (PDFs e outros binários não são decodificados). No portal e em `Navegador.get` o
   cliente refaz o login e repete uma vez; num POST JSF (o ViewState se perdeu) lança
   `SigaaError` e a próxima chamada faz login de novo.
5. `timeout` por requisição (`nav.clicar(..., timeout=90)`) para páginas lentas (índices).

## Erros

Toda ferramenta é registrada com `@ferramenta`: `SigaaError` vira `{"erro": "<mensagem>"}`,
`httpx.HTTPError` vira mensagem amigável (timeout, HTTP 5xx, falha de rede), `OSError` vira
erro de arquivo local e qualquer outra exceção vira "Erro inesperado..." (stack trace só no log
do servidor, em stderr). Nenhum stack trace chega ao cliente MCP.

## Escrita

Ações que alteram o SIGAA usam `app.acao_escrita`:

1. sem `confirmar=true` devolvem só a prévia, com um `token_confirmacao` (HMAC com segredo
   aleatório do processo sobre o nome da ferramenta + parâmetros normalizados; uso único;
   10 min);
2. com problemas de validação recusam sem executar;
3. `confirmar=true` sem token válido não executa e devolve uma prévia nova;
4. executam (POSTs com timeout maior), invalidam o cache e interpretam a resposta
   (`parsers.resultado_operacao`); timeout/falha de rede/HTTP 5xx durante a execução vira
   `resultado_incerto: true` ("NÃO repita; confira com <consulta>"), porque o SIGAA pode ter
   gravado.

Uploads passam por `uploads.preparar_upload` antes de qualquer acesso ao SIGAA. Veja o
CLAUDE.md, seção "Ferramentas de escrita", e `docs/seguranca-lgpd.md`.

## Testes

- `tests/fixtures.py`: HTML **sintético**, com a mesma estrutura das páginas reais e sem
  nenhum dado pessoal (`PORTAL` com menu Ensino, `TURMA_VIRTUAL` com menu completo,
  `turma_virtual(codigo, nome, periodo)`, `TURMAS_ANTERIORES`).
- `tests/fake_sigaa.py`: SIGAA falso (`httpx.MockTransport`) com login, portal, turmas atuais e
  anteriores e frequência; features acrescentam rotas.
- `tests/test_parsers.py`, `tests/test_downloads.py`, `tests/test_app.py`: helpers do núcleo.
- `tests/test_client.py`: login, erro de senha, clique JSF, sessão perdida, timeout, abrir
  turma atual/antiga/por período, re-login.
- `tests/test_server_stdio.py`: todas as ferramentas pelo protocolo MCP (stdio e HTTP), com
  anotações por categoria (escritas com `confirmar` e `token_confirmacao`).
- `tests/test_todas_ferramentas.py`: todas as ferramentas registradas com o SIGAA lento, fora
  do ar, com HTTP 500 ou páginas estranhas: nenhuma deixa exceção escapar e nenhuma escrita
  executa sem token.
- `tests/escrita.py`: `confirmar(ferramenta, ...)` faz prévia + confirmação com o token.
- `tests/features/`, `tests/e2e/`: por feature; e2e contra o SIGAA real (só leitura;
  `tests/e2e/conftest.py` tem `proibir_envio`).
