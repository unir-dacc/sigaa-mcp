# Segurança e LGPD

## Princípios

1. **Execução local**: o servidor MCP roda na máquina do estudante. Nenhum servidor
   intermediário recebe credenciais ou dados acadêmicos.
2. **Somente leitura**: nenhuma ferramenta altera dados no SIGAA (matrícula, envio de
   tarefas, fórum). Ações de escrita, se vierem, devem pedir confirmação explícita.
3. **Mínimo de dados**: as ferramentas devolvem só o necessário para responder à pergunta.
4. **Uma conta, um dono**: cada estudante usa a própria conta. Não há modo multiusuário.

## Credenciais

- Lidas apenas das variáveis `SIGAA_USUARIO` / `SIGAA_SENHA`.
- Nunca são registradas em log, nem devolvidas por ferramentas.
- `.env` está no `.gitignore`. Prefira configurar no cliente MCP ou num gerenciador de
  segredos.
- Melhoria planejada: ler a senha do keyring do sistema operacional.

## Dados pessoais no repositório

- O HTML real (gerado por `sigaa-debug`) vai para `dumps/`, que está no `.gitignore`.
- Fixtures de teste são **sintéticas** ou **anonimizadas** à mão: remover nome, matrícula,
  CPF, e-mail, foto, ids de sessão/ViewState e `frontEndIdTurma`.
- Revisar o diff antes de cada commit.

## Observação importante sobre o cliente de IA

Os dados retornados pelas ferramentas são enviados ao modelo de linguagem usado pelo cliente
MCP. O estudante deve saber disso e decidir o que consultar. Com modelos locais (LM Studio,
Ollama) os dados não saem do computador; veja `docs/clientes.md`. Isso deve estar claro na
documentação para usuários finais.

## Uso responsável do SIGAA

- Limite de taxa (`SIGAA_INTERVALO`, padrão 1 s entre requisições) e cache (`SIGAA_CACHE_TTL`).
- `User-Agent` identificando o projeto.
- Sem varreduras em massa, sem acesso a dados de terceiros.
- **Recomendado**: apresentar o projeto à DTI/UNIR e pedir ciência/autorização formal.
