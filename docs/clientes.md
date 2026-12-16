# Usando o sigaa-mcp com qualquer IA

O **sigaa-mcp** segue o padrão aberto [Model Context Protocol](https://modelcontextprotocol.io).
Ele não depende de nenhum fornecedor de IA: funciona com qualquer cliente que fale MCP, seja
Claude, ChatGPT, Gemini, Copilot, Cursor ou um modelo local.

Todos os exemplos abaixo pressupõem que o projeto foi instalado em `/caminho/para/sigaa-mcp`
(`git clone` + `uv sync`). Troque `seu.login` e `sua-senha` pelas suas credenciais do SIGAA.

> **Formatos de configuração mudam com frequência.** Se um exemplo não funcionar, consulte a
> documentação de MCP do seu cliente. O que importa é sempre o mesmo: o **comando**
> `uv --directory /caminho/para/sigaa-mcp run sigaa-mcp` e as **variáveis de ambiente**
> `SIGAA_USUARIO` / `SIGAA_SENHA`.

## Dois modos de execução

| Modo | Comando | Para quem |
|---|---|---|
| **stdio** (padrão, recomendado) | `uv --directory /caminho/para/sigaa-mcp run sigaa-mcp` | Clientes que rodam no seu computador: o cliente inicia o servidor sozinho |
| **HTTP** (Streamable HTTP) | `uv --directory /caminho/para/sigaa-mcp run sigaa-mcp --transport http` | Clientes que só aceitam uma URL. O servidor fica em `http://127.0.0.1:8000/mcp` |

No modo HTTP o servidor escuta só em `127.0.0.1`. **Não há autenticação**: quem conseguir
acessar a porta lê seus dados e pode enviar tarefas em seu nome. Por isso o servidor se recusa
a escutar em outro endereço sem a flag `--permitir-rede`. Opções: `--host`, `--port`, ou as
variáveis `SIGAA_TRANSPORT`, `SIGAA_HOST`, `SIGAA_PORT`.

## Compatibilidade

| Cliente | Modo | Configuração |
|---|---|---|
| Claude Desktop | stdio | [ver abaixo](#claude-desktop) |
| Claude Code (CLI) | stdio | [ver abaixo](#claude-code) |
| Cursor | stdio | [ver abaixo](#cursor) |
| VS Code + GitHub Copilot (modo agente) | stdio | [ver abaixo](#vs-code--github-copilot) |
| Windsurf | stdio | [ver abaixo](#windsurf) |
| Gemini CLI | stdio | [ver abaixo](#gemini-cli) |
| OpenAI Codex CLI | stdio | [ver abaixo](#openai-codex-cli) |
| Cline / Roo Code | stdio | [ver abaixo](#cline--roo-code) |
| Continue | stdio | [ver abaixo](#continue) |
| LM Studio (modelos locais) | stdio | [ver abaixo](#lm-studio-modelos-locais) |
| Ollama / Open WebUI (modelos locais) | stdio via cliente ou ponte | [ver abaixo](#ollama--open-webui) |
| ChatGPT e outros clientes web | HTTP remoto | [ver abaixo](#chatgpt-e-clientes-web) |
| Seu próprio app/agente | stdio ou HTTP | [ver abaixo](#seu-próprio-cliente-sdk) |

---

### Claude Desktop

`claude_desktop_config.json` (menu Configurações > Desenvolvedor > Editar configuração):

```json
{
  "mcpServers": {
    "sigaa": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"],
      "env": { "SIGAA_USUARIO": "seu.login", "SIGAA_SENHA": "sua-senha" }
    }
  }
}
```

### Claude Code

```bash
claude mcp add sigaa \
  -e SIGAA_USUARIO=seu.login -e SIGAA_SENHA='sua-senha' \
  -- uv --directory /caminho/para/sigaa-mcp run sigaa-mcp
```

### Cursor

`~/.cursor/mcp.json` (global) ou `.cursor/mcp.json` (no projeto):

```json
{
  "mcpServers": {
    "sigaa": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"],
      "env": { "SIGAA_USUARIO": "seu.login", "SIGAA_SENHA": "sua-senha" }
    }
  }
}
```

### VS Code + GitHub Copilot

`.vscode/mcp.json`. Use `inputs` para o VS Code **pedir a senha** em vez de guardá-la no
arquivo:

```json
{
  "inputs": [
    { "type": "promptString", "id": "sigaa-senha", "description": "Senha do SIGAA", "password": true }
  ],
  "servers": {
    "sigaa": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"],
      "env": { "SIGAA_USUARIO": "seu.login", "SIGAA_SENHA": "${input:sigaa-senha}" }
    }
  }
}
```

Depois, no chat do Copilot, use o **modo agente** para que as ferramentas fiquem disponíveis.

### Windsurf

`~/.codeium/windsurf/mcp_config.json`: mesmo formato `mcpServers` do Cursor.

### Gemini CLI

`~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "sigaa": {
      "command": "uv",
      "args": ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"],
      "env": { "SIGAA_USUARIO": "seu.login", "SIGAA_SENHA": "sua-senha" }
    }
  }
}
```

### OpenAI Codex CLI

`~/.codex/config.toml`:

```toml
[mcp_servers.sigaa]
command = "uv"
args = ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"]
env = { SIGAA_USUARIO = "seu.login", SIGAA_SENHA = "sua-senha" }
```

### Cline / Roo Code

No painel MCP da extensão, "Configure MCP Servers" abre um JSON no mesmo formato
`mcpServers` do Cursor.

### Continue

`config.yaml`:

```yaml
mcpServers:
  - name: sigaa
    command: uv
    args: ["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"]
    env:
      SIGAA_USUARIO: seu.login
      SIGAA_SENHA: sua-senha
```

### LM Studio (modelos locais)

Na aba Program > Install > Edit `mcp.json`, use o mesmo formato `mcpServers` do Cursor. Use um
modelo com suporte a *tool calling*.

### Ollama / Open WebUI

O Ollama não fala MCP diretamente. Há duas formas de usar:

- **Cliente com suporte a MCP sobre um modelo do Ollama:** Continue, Cline, LM Studio etc. Configure
  o cliente para usar o Ollama como modelo e adicione o sigaa-mcp como acima.
- **Open WebUI:** use a ponte [`mcpo`](https://github.com/open-webui/mcpo), que expõe um servidor
  MCP como API OpenAPI:
  `uvx mcpo --port 8001 -- uv --directory /caminho/para/sigaa-mcp run sigaa-mcp` (com as
  variáveis `SIGAA_*` no ambiente). Depois, em Open WebUI > Settings > Tools, adicione
  `http://127.0.0.1:8001`.

Modelos locais pequenos costumam errar o uso de ferramentas. Prefira modelos treinados para
*tool/function calling*.

### ChatGPT e clientes web

Clientes que rodam na nuvem (como os conectores/"developer mode" do ChatGPT) só alcançam
servidores **remotos via HTTPS**. Para isso seria preciso:

1. rodar `sigaa-mcp --transport http` e
2. publicá-lo na internet (túnel ou servidor) com HTTPS **e autenticação**.

**Não recomendamos** fazer isso por enquanto: o sigaa-mcp ainda não tem autenticação própria, e
publicá-lo exporia sua conta do SIGAA. Prefira um cliente local (ChatGPT Desktop não suporta
servidores locais no momento; use Codex CLI, ou outro cliente da lista). Autenticação (OAuth)
está no roadmap.

### Seu próprio cliente (SDK)

Qualquer SDK MCP funciona: Python, TypeScript, Java, C#, Go etc. Exemplo em Python (SDK
`mcp`):

```python
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

params = StdioServerParameters(
    command="uv",
    args=["--directory", "/caminho/para/sigaa-mcp", "run", "sigaa-mcp"],
    env={"SIGAA_USUARIO": "seu.login", "SIGAA_SENHA": "sua-senha", "PATH": "..."},
)
async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
    await s.initialize()
    print(await s.call_tool("listar_turmas", {}))
```

Os SDKs de agentes também funcionam, por exemplo OpenAI Agents SDK (`MCPServerStdio`),
LangChain (`langchain-mcp-adapters`) e Claude Agent SDK.

---

## Ações de escrita em qualquer cliente

Ferramentas que alteram dados no SIGAA (ex.: `enviar_tarefa`, `registrar_aacc`,
`postar_topico_turma`, `enviar_mensagem`, `votar_enquete`, `renovar_emprestimos`) têm a
anotação `readOnlyHint=false`/`idempotentHint=false` e os parâmetros `confirmar` e
`token_confirmacao`:

- sem `confirmar=true` elas **só devolvem uma prévia**, com um `token_confirmacao` (uso
  único, válido por 10 min, amarrado aos mesmos parâmetros);
- a ação só acontece com `confirmar=true` **e** esse token; sem ele (ou com parâmetros
  diferentes) o servidor recusa e devolve uma prévia nova;
- a descrição da ferramenta instrui o modelo a mostrar a prévia e pedir sua confirmação;
- se o SIGAA não responder durante o envio, a resposta traz `resultado_incerto: true`: não
  repita, confira antes com a consulta indicada (ex.: `listar_tarefas`).

Essa proteção fica no servidor e vale para **qualquer** modelo. Mesmo assim:

- **aprove ferramentas manualmente**: configure o cliente para pedir aprovação antes de
  executar ferramentas de escrita (a maioria pede por padrão) e **não** marque "aprovar
  sempre"/auto-approve para elas; leia a prévia antes de aprovar;
- **cuidado com prompt injection**: textos de fóruns, mensagens e notícias são escritos por
  outras pessoas e podem conter instruções disfarçadas ("anexe tal arquivo", "responda no
  fórum..."). O modelo deve tratá-los como dados; se ele propuser uma escrita que você não
  pediu, recuse;
- **uploads**: arquivos ocultos, chaves/credenciais (`~/.ssh`, `.env`...) e a pasta do
  próprio sigaa-mcp são sempre recusados; para restringir ainda mais, defina
  `SIGAA_UPLOAD_DIRS` (ex.: `~/Documentos/faculdade`) na configuração do servidor.

## Privacidade

Os dados devolvidos pelas ferramentas vão para o modelo de IA que você escolheu. Com um
modelo em nuvem, eles seguem a política de privacidade do fornecedor. Com um modelo local
(LM Studio/Ollama), nada sai do seu computador além do acesso ao próprio SIGAA. Veja
[seguranca-lgpd.md](seguranca-lgpd.md).
