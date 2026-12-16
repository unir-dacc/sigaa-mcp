# sigaa-mcp

Servidor [MCP (Model Context Protocol)](https://modelcontextprotocol.io) para o **SIGAA da UNIR**.
Funciona com **qualquer IA compatível com MCP**: Claude, ChatGPT/Codex, Gemini, GitHub Copilot,
Cursor, Windsurf, Continue, Cline, LM Studio, modelos locais (Ollama) e apps próprios. A IA
consulta, em nome do próprio estudante, turmas, notas, frequência, tarefas, materiais,
documentos e o conteúdo da turma virtual.

> Projeto do Departamento Acadêmico de Ciência da Computação (DACC/UNIR).

O SIGAA da UNIR não oferece API pública, então o acesso é feito por **scraping** da interface
web, com as credenciais do próprio estudante. O servidor roda **localmente** na máquina do
estudante. A maioria das ferramentas é de consulta; as de escrita (enviar tarefa, postar em
fórum, reservar livro, alterar foto...) só agem depois de uma prévia e da confirmação explícita
(`confirmar=true` com o `token_confirmacao` da prévia).

## Ferramentas disponíveis

| Ferramenta | O que faz |
|---|---|
| `listar_turmas` | Turmas do semestre atual (código, nome, local, horário) |
| `consultar_notas` | Relatório de notas de todos os períodos (filtro opcional por período) |
| `consultar_frequencia` | Mapa de frequência de uma turma, com totais e percentuais |
| `turma_virtual` | Tópicos de aula, materiais, links, notícias, atividades e avaliações de uma turma |
| `atividades_pendentes` | Atividades e avaliações de todas as turmas do semestre |
| `calendario_academico` | Calendário acadêmico (período atual ou outro), com filtro de eventos futuros |
| `listar_turmas_anteriores` | Todas as turmas já cursadas, por período |
| `turma_virtual_anterior` | Conteúdo da turma virtual de uma turma antiga |
| `listar_tarefas` | Tarefas da turma: prazos, se está aberta, se foi enviada, nota/comentário |
| `enviar_tarefa` | Envia arquivo como resposta de tarefa (**escrita**: prévia e só envia com `confirmar=true`) |
| `listar_materiais` | Arquivos, links e vídeos da turma (tópicos + menu Arquivos) |
| `baixar_material` | Baixa um arquivo da turma para `SIGAA_DOWNLOAD_DIR` |
| `indices_academicos` | MC, IRA, IECH, IEPL etc. com estatísticas |
| `baixar_historico` | Histórico escolar (PDF) |
| `baixar_declaracao_vinculo` | Declaração de vínculo (PDF) |
| `baixar_atestado_matricula` | Atestado de matrícula (HTML imprimível, com código de verificação) |
| `listar_aacc`, `detalhar_aacc`, `baixar_comprovante_aacc` | AACC registradas, horas por categoria/status e comprovantes |
| `tipos_aacc`, `registrar_aacc` | Tipos de AACC do currículo e registro de nova AACC (**escrita**: prévia + `confirmar=true`) |
| `plano_de_curso`, `programa_componente`, `avaliacoes_turma` | Plano de curso (cronograma, avaliação, atendimento), ementa/programa e datas de avaliações |
| `integralizacao`, `componentes_pendentes` | Progresso no curso e disciplinas obrigatórias que faltam |
| `emprestimos_ativos`, `historico_emprestimos`, `pesquisar_acervo` | Biblioteca: empréstimos, histórico e busca no acervo com disponibilidade |
| `renovar_emprestimos` | Renova empréstimos (**escrita**: prévia + `confirmar=true`) |
| `listar_noticias` | Notícias de uma turma, com texto completo |
| `noticias_recentes` | Notícias mais recentes de todas as turmas do semestre |

As consultas aceitam `atualizar=true` para ignorar o cache (padrão: 5 minutos). As
ferramentas por turma (`consultar_frequencia`, `turma_virtual`, `listar_tarefas`,
`listar_materiais`, `baixar_material`, `listar_noticias`) aceitam `periodo` (ex.: `2025.1`)
para turmas de semestres anteriores; sem ele, usam a turma do semestre atual (ou a única
turma com aquele código no histórico).

## Funcionalidades do SIGAA × o que o MCP faz

Lista tirada do portal do discente do SIGAA da UNIR (v4.19.16, dez/2026).

**Legenda:** ✅ implementado · 🟡 parcial · ⬜ ainda não implementado · ✍️ ação de escrita (sempre com prévia + `confirmar=true` e `token_confirmacao`) · ⛔ fora do escopo
(ação de escrita sensível ou irreversível, que o MCP não deve fazer sozinho)

### Resumo

**O que o MCP faz hoje**
- [x] Login, sessão e re-login automático
- [x] Listar as turmas do semestre
- [x] Notas de todos os períodos
- [x] Frequência por turma (aulas, faltas e percentuais)
- [x] Conteúdo da turma virtual (tópicos, materiais, links)
- [x] Atividades e avaliações agendadas de todas as turmas
- [x] Calendário acadêmico (qualquer período, datas ISO, só eventos futuros)
- [x] Turmas de semestres anteriores e as turmas virtuais delas
- [x] Tarefas: listar (prazos, situação, nota) e **enviar** com prévia + confirmação
- [x] Materiais da turma: listar e baixar arquivos
- [x] Índices acadêmicos (MC, IRA, IECH, IEPL...)
- [x] Baixar histórico (PDF), declaração de vínculo (PDF) e atestado de matrícula
- [x] AACC (atividades complementares): consultar, detalhar, baixar comprovante, tipos e **registrar** com confirmação
- [x] Plano de curso, programa do componente e datas de avaliações
- [x] Integralização (CH pendente, % integralizado) e componentes obrigatórios pendentes
- [x] Biblioteca: empréstimos ativos, histórico, pesquisa no acervo e **renovação** com confirmação
- [x] Fóruns (turma e curso): ler e **postar/responder** com confirmação
- [x] Notas detalhadas por turma (avaliações e pesos), questionários (listar) e enquetes (listar e **votar**)
- [x] Notícias da turma (inclusive de semestres anteriores) e notícias recentes de todas as turmas, com texto completo

**O que o MCP ainda não faz**
- [ ] Biblioteca (empréstimos, renovação)
- [ ] Pesquisa, extensão, monitoria, bolsas, estágio

**Ações de escrita planejadas** (todas com prévia e `confirmar=true`): postar em fóruns, responder
questionários, votar em enquetes, alterar nome do grupo e perfil na turma, preencher a avaliação
institucional, inscrição em atividades de campo, serviços da biblioteca (cadastro, reservas,
agendamento, interesses, ficha catalográfica, empréstimo entre bibliotecas, compra de livros,
documento de quitação), alterar foto e avisar ausência do professor.

**O que o MCP não vai fazer:** matrícula, trancamento, solicitações oficiais (turmas, reposição,
diploma), inscrições em extensão/monitoria/mobilidade/estágio, bolsas e RU, relatórios de IC,
dados pessoais e senha, ouvidoria, compra de créditos e assinaturas de documentos.

### Turma virtual

| Funcionalidade | Status | Ferramenta |
|---|:---:|---|
| Página principal: tópicos de aula, materiais e links | ✅ | `turma_virtual` |
| Blocos laterais: Atividades, Avaliações, Notícias, Andamento das aulas | ✅ | `turma_virtual`, `atividades_pendentes` |
| Frequência (mapa de frequências e percentuais) | ✅ | `consultar_frequencia` |
| Ver Notas (por turma, com avaliações e pesos) | ✅ | `notas_da_turma` |
| Tarefas: listar, prazos, status de envio | ✅ | `listar_tarefas` |
| Tarefas: **enviar atividade** | ✅ | `enviar_tarefa` (prévia + `confirmar=true`) |
| Arquivos: listar e baixar materiais | ✅ | `listar_materiais`, `baixar_material` |
| Notícias (texto completo) | ✅ | `listar_noticias`, `noticias_recentes` |
| Fóruns: ler | ✅ | `foruns_turma`, `topicos_forum_turma`, `ler_topico_turma` |
| Fóruns: postar tópico e responder | ✅ ✍️ | `postar_topico_turma`, `responder_topico_turma` (envio ainda não validado no real) |
| Questionários: listar | ✅ | `listar_questionarios` |
| Questionários: responder | ⬜ ✍️ | planejado |
| Enquetes: listar/resultado e **votar** | ✅ ✍️ | `listar_enquetes`, `votar_enquete` (voto ainda não validado no real) |
| Plano de Curso, Visualizar Programa, Referências | ✅ | `plano_de_curso`, `programa_componente` |
| Participantes, Ver Grupo | ⬜ | |
| Alterar nome do grupo | ⬜ ✍️ | planejado |
| Conteúdo/Página web, Vídeos | ⬜ | |
| Avaliações (lista completa) | ✅ | `avaliacoes_turma` |
| Situação dos Discentes, Linha do Tempo | ⬜ | |
| Gerenciar Perfil (perfil na turma) | ⬜ ✍️ | planejado |

### Ensino

| Funcionalidade | Status | Ferramenta |
|---|:---:|---|
| Consultar Minhas Notas | ✅ | `consultar_notas` |
| Minhas turmas do semestre | ✅ | `listar_turmas` |
| Consultar Índices Acadêmicos | ✅ | `indices_academicos` |
| Emitir Histórico | ✅ | `baixar_historico` |
| Emitir Atestado de Matrícula | ✅ | `baixar_atestado_matricula` |
| Emitir Declaração de Vínculo | ✅ | `baixar_declaracao_vinculo` |
| Calendário Acadêmico | ✅ | `calendario_academico` |
| Ver turmas anteriores (lista e turma virtual) | ✅ | `listar_turmas_anteriores`, `turma_virtual_anterior` |
| Consultar Turmas do Próx. Semestre | ⬜ | |
| Consultas Gerais: Curso, Componente Curricular, Estrutura Curricular, Turma, Unidades | ⬜ | |
| Ver Comprovante de Matrícula / Orientações / Resultado do Processamento | ⬜ | |
| AACC: consultar registros, detalhar e baixar comprovante | ✅ | `listar_aacc`, `detalhar_aacc`, `baixar_comprovante_aacc` |
| AACC: **registrar** nova atividade com comprovante | ✅ ✍️ | `tipos_aacc`, `registrar_aacc` (etapa final ainda não validada no real) |
| Acompanhar Procedimentos após Defesa de TCC | ⬜ | |
| Impressão de Diploma Digital, Alunos Aptos a Colar Grau | ⬜ | |
| Matrícula On-Line (regular, férias, suplementar, extraordinária, flexibilização) | ⛔ | |
| Meu Plano de Matrículas | ⛔ | |
| Solicitar Turma Específica / de Férias / de Pós-graduação | ⛔ | |
| Trancamento Parcial e Geral | ⛔ | |
| Reposição de Avaliação (solicitar) | ⛔ | |
| Avaliação Institucional (preencher) | ⬜ ✍️ | planejado |
| Produções Acadêmicas (Termo de Autorização) | ⛔ | |
| Solicitar Validação de Documentos para Diploma | ⛔ | |
| Atividades de Campo (buscar) | ⬜ | |
| Atividades de Campo (inscrever-se) | ⬜ ✍️ | planejado |

### Biblioteca

| Funcionalidade | Status |
|---|:---:|
| Visualizar Empréstimos Ativos / Histórico | ✅ `emprestimos_ativos`, `historico_emprestimos` |
| Renovar Meus Empréstimos | ✅ ✍️ `renovar_emprestimos` |
| Pesquisar Material no Acervo | ✅ `pesquisar_acervo` |
| Reservas: visualizar | ⬜ |
| Reservas: solicitar, Agendamento de Empréstimo | ⬜ ✍️ |
| Situação na biblioteca | ⬜ |
| Emitir Documento de Quitação (**encerra o vínculo com a biblioteca**) | ⬜ ✍️ |
| Cadastro nos serviços, Disseminação Seletiva (interesse), Ficha Catalográfica, Empréstimo entre Bibliotecas, Compra de Livros | ⬜ ✍️ |
| Biblioteca Digital, Repositório Institucional (links externos) | ⬜ |

### Pesquisa, Extensão, Monitoria e Ações Associadas

| Funcionalidade | Status |
|---|:---:|
| Pesquisa: Consultar Projetos, Projetos que Participo, Meus Planos de Trabalho | ⬜ |
| Pesquisa: Relatórios de IC (consultar) | ⬜ |
| Pesquisa: Relatórios de IC (enviar), Congresso de IC (submeter, justificar ausência) | ⛔ |
| Pesquisa: Certificados e Declarações | ⬜ |
| Extensão: Consultar Ações, Minhas Ações, Planos, Relatórios, Certificados, Resultados | ⬜ |
| Extensão: Inscrição On-line | ⛔ |
| Monitoria: Consultar Projetos, Meus Projetos, Relatórios, Certificados, Resultado da Seleção | ⬜ |
| Monitoria: Inscrever-se em Seleção | ⛔ |
| Ações Associadas: Consultar, Planos, Certificados | ⬜ |

### Bolsas, Estágio e Relações Internacionais

| Funcionalidade | Status |
|---|:---:|
| Oportunidades de Bolsa, Minhas Bolsas, Acompanhar Registros de Interesse | ⬜ |
| Acompanhar Solicitação de Bolsa Auxílio / Desbloqueio do RU | ⬜ |
| Cadastro Único, Declaração de Bolsista, Solicitar/Renovar Bolsa, Desbloqueio do RU | ⛔ |
| Estágio: Mural de Vagas, Gerenciar Estágios (consulta) | ⬜ |
| Estágio: Pré-cadastro | ⛔ |
| Mobilidade: Visualizar Inscrição/Processo | ⬜ |
| Mobilidade: Realizar Inscrição | ⛔ |

### Outros

| Funcionalidade | Status |
|---|:---:|
| Caixa postal (ler mensagens) | ⬜ |
| Fórum do curso: ler | ✅ `forum_curso`, `ler_topico_curso` |
| Fórum do curso: postar/responder | ✅ ✍️ `postar_topico_curso`, `responder_topico_curso` |
| Saldo do Cartão do Restaurante | ⬜ |
| Consultar Processos do Aluno, Dossiê Eletrônico do Aluno | ⬜ |
| Acompanhar Manifestações (Ouvidoria) | ⬜ |
| Comunidades Virtuais (consultar) | ⬜ |
| Produções Intelectuais: Acervo dos Docentes, Defesas de Pós-graduação | ⬜ |
| Avisar Ausência do Professor | ⬜ ✍️ |
| Alterar foto do perfil | ⬜ ✍️ |
| Compra de Créditos, Ouvidoria (contato), CAENE, Psicologia, Mesário Voluntário, Comprovar Vacinação, Senha por Celular, Assinatura no SIPAC | ⛔ |

## Instalação

Requisitos: Python 3.12+ e [uv](https://docs.astral.sh/uv/).

```bash
git clone git@github.com:unir-dacc/sigaa-mcp.git
cd sigaa-mcp
uv sync
```

### Configurar no seu cliente de IA

O comando do servidor é sempre o mesmo:

```bash
uv --directory /caminho/para/sigaa-mcp run sigaa-mcp            # stdio (padrão)
uv --directory /caminho/para/sigaa-mcp run sigaa-mcp --transport http   # http://127.0.0.1:8000/mcp
```

Exemplo no formato `mcpServers`, usado por Claude Desktop, Cursor, Windsurf, Gemini CLI, Cline e
LM Studio:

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

**Guia de cada cliente** (Claude, VS Code/Copilot, Codex CLI, Continue, Ollama/Open WebUI,
ChatGPT, SDKs...): [docs/clientes.md](docs/clientes.md).

### Variáveis de ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `SIGAA_USUARIO` | — | Login do SIGAA (obrigatório) |
| `SIGAA_SENHA` | — | Senha do SIGAA (obrigatório) |
| `SIGAA_URL` | `https://sigaa.unir.br` | URL base |
| `SIGAA_INTERVALO` | `1.0` | Intervalo mínimo entre requisições (s) |
| `SIGAA_CACHE_TTL` | `300` | Tempo de cache das respostas (s) |
| `SIGAA_LOG` | `INFO` | Nível de log (vai para stderr) |
| `SIGAA_LOG_HTTP` | `WARNING` | Nível de log do httpx (URLs podem conter dados de login: só reduza para depurar) |
| `SIGAA_DOWNLOAD_DIR` | `~/Downloads/sigaa` | Onde salvar materiais e documentos baixados |
| `SIGAA_TRANSPORT` | `stdio` | `stdio` ou `http` (o mesmo que `--transport`) |
| `SIGAA_HOST` / `SIGAA_PORT` | `127.0.0.1` / `8000` | Endereço do modo HTTP (só localhost sem `--permitir-rede`) |
| `SIGAA_UPLOAD_DIRS` | — (qualquer pasta comum) | Pastas, separadas por `:`, de onde ferramentas de escrita podem enviar arquivos (`enviar_tarefa`, `registrar_aacc`, `alterar_foto`, `solicitar_ficha_catalografica`...). Sempre recusados: arquivos/pastas ocultos, `.env*`, chaves e credenciais (`~/.ssh`, `~/.gnupg`, `~/.config`, `~/.aws`, `~/.kube`, `*.pem`, `*.key`, `id_rsa*`, `.netrc`, `.pgpass`, `credentials*`, `*.kdbx`), pastas do sistema e a pasta do próprio sigaa-mcp |
| `SIGAA_UPLOAD_MAX` | `52428800` | Tamanho máximo (bytes) de um arquivo enviado |
| `SIGAA_CONFIRMACAO_VALIDADE` | `600` | Validade (s) do `token_confirmacao` devolvido na prévia de uma escrita |
| `SIGAA_TIMEOUT_ESCRITA` / `SIGAA_TIMEOUT_UPLOAD` | `90` / `120` | Timeout (s) dos envios de escrita / com arquivo (as consultas usam 30 s) |

**Escritas** (enviar tarefa, registrar AACC, postar em fórum, mensagem, voto, renovação,
questionário, avaliação institucional, foto, grupo/perfil da turma, biblioteca...):
a primeira chamada só devolve uma **prévia** com `token_confirmacao`; a ação só acontece numa
segunda chamada com `confirmar=true` e esse token (uso único, válido por 10 min e amarrado aos
mesmos parâmetros). Se o SIGAA não responder durante o envio, a resposta traz
`resultado_incerto: true`: **não repita**, confira primeiro com a consulta indicada.

## Exemplos de uso

- "Quais são minhas turmas este semestre?"
- "Quantas faltas eu tenho em Transmissão de Dados? Estou em risco de reprovar por falta?"
- "Quais atividades eu tenho para entregar essa semana?"
- "Resuma os materiais da turma de Processamento de Imagens."

## Desenvolvimento

```bash
uv run pytest                              # unitários + integração + protocolo MCP (sem rede)
uv run --env-file .env pytest -m e2e       # e2e contra o SIGAA real (sua conta, só leitura)
uv run ruff check . && uv run ruff format --check .   # lint e formatação
uv run pre-commit install                  # uma vez: ruff (lint + format) a cada commit
npx @modelcontextprotocol/inspector uv run sigaa-mcp   # MCP Inspector
```

O gancho de pre-commit (`.pre-commit-config.yaml`) roda o `ruff` do projeto e recusa
`.env`/`dumps/` no commit. Para rodar em tudo: `uv run pre-commit run --all-files`.

Quando o layout do SIGAA mudar, use `sigaa-debug` para salvar o HTML real em `dumps/`
(ignorado pelo git) e ajustar os parsers:

```bash
uv run --env-file .env sigaa-debug turma DIN00059
uv run --env-file .env sigaa-debug menu DIN00059 "Frequência"
```

## Documentação

- [Usando com qualquer IA (guia de clientes)](docs/clientes.md)
- [Arquitetura](docs/arquitetura.md)
- [Mapeamento do SIGAA da UNIR](docs/mapeamento-sigaa.md) — páginas, formulários e seletores
- [Segurança e LGPD](docs/seguranca-lgpd.md)
- [Roadmap](docs/roadmap.md)
- [CLAUDE.md](CLAUDE.md) — boas práticas de código e regras para contribuir

## Aviso

Projeto acadêmico, não oficial, sem vínculo com a DTI/UNIR nem com a UFRN (desenvolvedora do
SIGAA). Use apenas com a sua própria conta. Mudanças no SIGAA podem quebrar o scraping.

## Licença

MIT
