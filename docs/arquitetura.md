# Arquitetura

```
Cliente MCP (Claude Desktop / Claude Code / outro)
        │  JSON-RPC via stdio
        ▼
server.py  ── MCPServer (SDK mcp 2.x): define as ferramentas, cache em memória, tratamento de erros
        │
        ▼
client.py  ── SigaaClient: sessão httpx, login, re-login automático,
        │      navegação JSF, limite de taxa, lock (navegação sequencial)
        │
        ├── jsf.py      ── interpreta links `jsfcljs(...)` e monta o POST com ViewState
        └── parsers.py  ── HTML → modelos (models.py); funções puras, testáveis
        │
        ▼
https://sigaa.unir.br  (SIGAA v4.19, JSF 1.2 + RichFaces 3.3.3)
```

## Módulos

| Arquivo | Responsabilidade |
|---|---|
| `server.py` | Registro das ferramentas MCP, cache com TTL, conversão para JSON |
| `client.py` | HTTP, cookies (`JSESSIONID`), login, detecção de sessão expirada |
| `jsf.py` | Extrai `form` + parâmetros de `onclick` e monta a submissão do formulário |
| `parsers.py` | Seletores CSS de cada página; não fazem I/O |
| `models.py` | Dataclasses retornadas pelas ferramentas |
| `debug.py` | CLI `sigaa-debug` para salvar HTML real localmente |

## Por que navegação sequencial?

O JSF guarda o estado da árvore de componentes **no servidor**, associado à sessão. Cada
página tem um `javax.faces.ViewState`; um POST precisa do ViewState da página de onde o
"clique" saiu. Requisições paralelas na mesma sessão invalidam ViewStates entre si. Por isso o
`SigaaClient` usa um `asyncio.Lock` e cada operação refaz o caminho a partir do portal
(ex.: portal → turma → Frequência).

## Navegação JSF

Os links do SIGAA têm a forma:

```js
jsfcljs(document.getElementById('form'),
        {'form:j_id_jsp_1946451058_41':'form:j_id_jsp_1946451058_41',
         'frontEndIdTurma':'<id opaco>'}, '');
```

`jsf.py` localiza o `<a>` pelo **texto visível** (ou, para turmas, pelo código da disciplina na
mesma linha), lê o dicionário de parâmetros, junta com os campos do formulário (incluindo o
ViewState) e envia o POST para o `action` do formulário. Os ids `j_id_jsp_*` **nunca** ficam
fixos no código, pois mudam a cada versão do SIGAA.

## Sessão e login

1. `GET /sigaa/verTelaLogin.do` → formulário `loginForm`
2. `POST /sigaa/logar.do?dispatch=logOn` com `user.login`, `user.senha` (+ campos ocultos)
3. Sucesso detectado pela presença do link `logar.do?dispatch=logOff`
4. Se alguma resposta trouxer a tela de login ou "sessão expirou", o cliente refaz o login
   (no acesso ao portal) uma vez.

## Testes

- `tests/fixtures.py`: HTML **sintético**, com a mesma estrutura das páginas reais e sem
  nenhum dado pessoal.
- `tests/test_parsers.py`: parsers e interpretação JSF.
- `tests/test_client.py`: fluxo completo contra um SIGAA falso (`httpx.MockTransport`):
  login, erro de senha, clique JSF, turma → frequência, re-login.
