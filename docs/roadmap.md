# Roadmap

## v0.1 (atual)

- [x] Mapeamento do portal do discente e da turma virtual
- [x] Login, sessão, re-login automático, limite de taxa
- [x] Navegação JSF genérica (`jsfcljs` + ViewState)
- [x] `listar_turmas`, `consultar_notas`, `consultar_frequencia`, `turma_virtual`,
      `atividades_pendentes`
- [x] Testes: unitários, integração (SIGAA falso), protocolo MCP (stdio) e e2e (SIGAA real)
- [x] Validar contra o SIGAA real (login, turmas, notas, frequência, turma virtual) — 15/12/2026

## v0.2

- [x] `aacc`: consultar AACC e horas por categoria
- [x] `aacc`: registrar nova AACC com upload do comprovante (escrita: prévia + `confirmar=true`; etapa final pendente de validação real)

- [x] `listar_tarefas(turma)`: página Tarefas, com prazos e status de envio
- [x] `enviar_tarefa(turma, tarefa, arquivo, confirmar)`: escrita com confirmação explícita
- [x] `listar_noticias(turma)`: texto completo das notícias (validado no real em turmas antigas)
- [x] `baixar_material(turma, arquivo)`: download para uma pasta local
- [x] `turmas_anteriores` (`/sigaa/portais/discente/turmas.jsf`)
- [x] `calendario_academico`
- [x] Núcleo consolidado: `@ferramenta` (erros centralizados), `acao_escrita` (padrão de
      escrita), `downloads`, helpers de mensagens/datas/links-ícone, timeout por requisição
- [x] `periodo` nas ferramentas por turma (turmas de semestres anteriores)
- [x] pre-commit (ruff lint + format)
- [x] Segurança das escritas: `token_confirmacao` da prévia (uso único, amarrado aos
      parâmetros), `resultado_incerto` em timeout durante o envio, uploads restritos
      (`uploads.py`, `SIGAA_UPLOAD_DIRS`) e `@ferramenta` em todas as ferramentas (teste que
      percorre todas com o SIGAA fora do ar)
- [x] Código de verificação dos PDFs (histórico, declaração de vínculo) via `pypdf`
- [ ] Datas normalizadas (ISO 8601) em todas as ferramentas e prazos calculados ("vence em 2 dias")

## Ações de escrita (decididas em 15/12/2026)

Todas com prévia + `confirmar=true`, testes de integração cobrindo a recusa sem confirmação, e
execução real só com autorização explícita do usuário para aquela ação específica.

- [ ] Fóruns: postar tópico e responder (turma e curso)
- [ ] Questionários: responder (cuidado: iniciar pode consumir tentativa / iniciar cronômetro)
- [ ] Enquetes: votar
- [ ] Turma: alterar nome do grupo; Gerenciar Perfil (perfil na turma)
- [ ] Avaliação Institucional: preencher
- [ ] Atividades de Campo: inscrever-se
- [ ] Biblioteca: cadastro nos serviços, reservas, agendamento, interesse (DSI), ficha
      catalográfica, empréstimo entre bibliotecas, compra de livros, documento de quitação
      (**encerra o vínculo**: prévia com aviso destacado)
- [ ] Alterar foto do perfil
- [ ] Avisar ausência do professor

## v0.3

- [x] Transporte HTTP (Streamable HTTP) além de stdio; guia para qualquer cliente MCP
- [ ] Autenticação (OAuth) no modo HTTP, para uso remoto seguro (ChatGPT/clientes web)

- [ ] Senha no keyring do sistema operacional
- [ ] Recursos MCP (`resources`) para materiais e histórico
- [ ] Prompts MCP prontos ("resumo da semana", "risco de reprovação por falta")
- [x] CI no GitHub Actions (lint + testes)
- [ ] Publicação no PyPI (`uvx sigaa-mcp`)

## Pesquisa

- [ ] Avaliar com estudantes a utilidade das ferramentas
- [ ] Comparar scraping vs. eventual API oficial da DTI
- [ ] Documentar como adaptar para outras instituições que usam o SIGAA
