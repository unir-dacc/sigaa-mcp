# Feature: restaurante

Módulo: `src/sigaa_mcp/features/restaurante.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16 → SIPAC v5.22.7, conta de graduação **sem cartão do restaurante**. Nenhum dado
pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `saldo_restaurante(limite=20, atualizar=False)` | `SOMENTE_LEITURA` | Outros > Saldo do Cartão do Restaurante (SIPAC) | 1 GET + 2 redirecionamentos |

Cache `restaurante:saldo` (o `limite` do extrato é aplicado depois do cache).

## ⛔ Nunca clicar

Compra de Créditos (RU), "<< Voltar para o SIGAA" (POST `jsfcljs` no SIPAC; desnecessário: a
sessão do SIGAA continua válida) e qualquer outro item do SIPAC.

## Salto SIGAA → SIPAC

O item do menu Outros é um **GET** (não `jsfcljs`):

```
/sigaa/entrarSistema.do?sistema=sipac&url=restaurante/vendas/saldo_cartao.jsf?voltar=/sigaa/verPortalDiscente
  302 → https://sipac.unir.br/sipac/logon.do?login=<LOGIN>&passaporte=true&redirect=true&url=restaurante/vendas/saldo_cartao.jsf?voltar=...
  302 → https://sipac.unir.br/sipac/restaurante/vendas/saldo_cartao.jsf?voltar=/sigaa/verPortalDiscente
```

`Navegador.get(URL_SALDO)` basta: o httpx segue os redirecionamentos (outro host) e o SIPAC
abre a sessão pelo "passaporte" sem novo login. Depois disso o portal do SIGAA continua
acessível na mesma sessão (o e2e confere). Se o SIPAC mostrar a tela de login (campo
`password`), a ferramenta devolve erro claro.

**Privacidade do log**: o 1º redirecionamento leva o **login do usuário** na URL e o httpx
registra cada requisição em INFO (`HTTP Request: GET ...`). O módulo instala no logger
`httpx` um filtro (`_MascararLogin`) que troca `login=`, `passaporte=`, `senha=` e `cpf=` por
`***`. Sugestão ao núcleo: baixar o logger `httpx` para WARNING (ou mover o filtro para
`app.py`).

## Página (real, sem cartão)

`saldo_cartao.jsf`, layout clássico do SIPAC: `#conteudo`, `h2.title` "> Saldo do Cartão do
Restaurante", `#painel-erros ul.warning` com o aviso global (ignorado por
`extract_messages`), `form#form` com `div.descricaoOperacao` (explica as operações:
Utilização do Cartão (Refeição), Compra de Créditos por GRU, Compensação de Créditos por GRU,
Compra de Créditos Presencial, Transferência de Créditos), `input[name=action]`,
`table.listagem` caption "Saldo do Cartão do Restaurante" e a nota `<p><span>*</span> Esta
informação pode está depreciada, podendo representar compensação de créditos por GRU, compra
de créditos presencial ou adiantamento de créditos.</p>` (devolvida em `notas`). Sem cartão:
uma linha `td[colspan=4] > em` "Você não possui um cartão do restaurante." →
`tem_cartao=false`.

## Leitura (`parse_saldo`)

Sem supor a ordem das colunas:
- tabelas "folha" do `#conteudo`; linha com cabeçalho (`thead`/`th` com ≥ 2 rótulos) →
  `extrato` (uma entrada por linha, rótulo → texto; `*` final do rótulo removido);
- linhas "Rótulo:" + valor (`th`+`td` ou `td` terminando em ":") → `cartao`; rótulos
  pessoais (CPF, Nome, Usuário, Matrícula, E-mail, Documento, RG) ficam de fora;
- linha única → mensagem;
- `saldo`: o par cujo rótulo contém "saldo"; senão "Saldo [atual|disponível]: R$ x" no texto;
  `saldo_valor` = número (`R$ 1.234,50` → 1234.5).

## Sem validação real

**Tudo o que depende de ter cartão**: a página com saldo, dados do cartão e extrato não pôde
ser vista (a conta não tem cartão). O teste usa um HTML hipotético no layout clássico do
SIPAC (pares "Rótulo:" + `table.listagem` com Data/Operação/Quantidade/Valor/Saldo*). A ordem
do extrato (mais recente primeiro ou não) e o formato do saldo (R$ ou nº de refeições) são
desconhecidos: a ferramenta devolve as colunas como o SIPAC mostrar e corta em `limite` na
ordem da página. Quem tiver cartão: rodar o e2e e conferir `cartao`/`extrato`.
