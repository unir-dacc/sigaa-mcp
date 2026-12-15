# sigaa-mcp

Servidor [MCP (Model Context Protocol)](https://modelcontextprotocol.io) para o **SIGAA da UNIR**.
Permite que assistentes de IA (Claude Desktop, Claude Code e outros clientes MCP) consultem, em
nome do próprio estudante, informações acadêmicas como turmas, notas, frequência e o conteúdo da
turma virtual.

> Projeto de PIBIT — Departamento Acadêmico de Ciência da Computação (DACC/UNIR).

O SIGAA da UNIR não oferece API pública, então o acesso é feito por **scraping** da interface
web, com as credenciais do próprio estudante. O servidor roda **localmente** na máquina do
estudante e é **somente leitura**.

## Ferramentas disponíveis

| Ferramenta | O que faz |
|---|---|
| `listar_turmas` | Turmas do semestre atual (código, nome, local, horário) |
| `consultar_notas` | Relatório de notas de todos os períodos (filtro opcional por período) |
| `consultar_frequencia` | Mapa de frequência de uma turma, com totais e percentuais |
| `turma_virtual` | Tópicos de aula, materiais, links, notícias, atividades e avaliações de uma turma |
| `atividades_pendentes` | Atividades e avaliações de todas as turmas do semestre |

Todas aceitam `atualizar=true` para ignorar o cache (padrão: 5 minutos).

## Instalação

Requisitos: Python 3.12+ e [uv](https://docs.astral.sh/uv/).

```bash
git clone git@github.com:unir-dacc/sigaa-mcp.git
cd sigaa-mcp
uv sync
```

### Claude Code

```bash
claude mcp add sigaa \
  -e SIGAA_USUARIO=seu.login -e SIGAA_SENHA='sua-senha' \
  -- uv --directory /caminho/para/sigaa-mcp run sigaa-mcp
```

### Claude Desktop (`claude_desktop_config.json`)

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

### Variáveis de ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `SIGAA_USUARIO` | — | Login do SIGAA (obrigatório) |
| `SIGAA_SENHA` | — | Senha do SIGAA (obrigatório) |
| `SIGAA_URL` | `https://sigaa.unir.br` | URL base |
| `SIGAA_INTERVALO` | `1.0` | Intervalo mínimo entre requisições (s) |
| `SIGAA_CACHE_TTL` | `300` | Tempo de cache das respostas (s) |
| `SIGAA_LOG` | `INFO` | Nível de log (vai para stderr) |

## Exemplos de uso

- "Quais são minhas turmas este semestre?"
- "Quantas faltas eu tenho em Transmissão de Dados? Estou em risco de reprovar por falta?"
- "Quais atividades eu tenho para entregar essa semana?"
- "Resuma os materiais da turma de Processamento de Imagens."

## Desenvolvimento

```bash
uv run pytest          # testes (HTML sintético, sem acesso à rede)
uv run ruff check .    # lint
npx @modelcontextprotocol/inspector uv run sigaa-mcp   # MCP Inspector
```

Quando o layout do SIGAA mudar, use `sigaa-debug` para salvar o HTML real em `dumps/`
(ignorado pelo git) e ajustar os parsers:

```bash
uv run --env-file .env sigaa-debug turma DIN00059
uv run --env-file .env sigaa-debug menu DIN00059 "Frequência"
```

## Documentação

- [Arquitetura](docs/arquitetura.md)
- [Mapeamento do SIGAA da UNIR](docs/mapeamento-sigaa.md) — páginas, formulários e seletores
- [Segurança e LGPD](docs/seguranca-lgpd.md)
- [Roadmap](docs/roadmap.md)

## Aviso

Projeto acadêmico, não oficial, sem vínculo com a DTI/UNIR nem com a UFRN (desenvolvedora do
SIGAA). Use apenas com a sua própria conta. Mudanças no SIGAA podem quebrar o scraping.

## Licença

MIT
