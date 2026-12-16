# Feature: comunidades

Módulo: `src/sigaa_mcp/features/comunidades.py` (utilitários comuns em `features/_outros.py`).
Mapeado em **15/12/2026** no SIGAA da UNIR v4.19.16, portal do discente (beta), conta de
graduação **sem comunidades** associadas; a busca foi vista com e sem resultados. Nenhum dado
pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `minhas_comunidades(atualizar=False)` | `SOMENTE_LEITURA` | Outros > Ambientes Virtuais > Minhas Comunidades | 2 |
| `buscar_comunidades(termo, tipo=None, pagina=1, atualizar=False)` | `SOMENTE_LEITURA` | Outros > Ambientes Virtuais > Buscar Comunidades Virtuais | 3 (+1 se `pagina` > 1) |

Cache: `comunidades:minhas`, `comunidades:busca:<termo>:<tipo>:<pagina>`.

## ⛔ Nunca acionar

No resultado da busca cada linha tem botões-imagem `input[type=image]` "Participar dessa
comunidade" (`td.botaoParticiparPublica`), "Solicitar participação" (`td.botaoParticiparModerada`,
com `confirm`), "Visualizar comunidade mas não tornar-se membro" (`td.botaoVisualizar`) e o link
`jsfcljs` "Inativar Comunidade Virtual" (`cross.png`, com `idComunidade`; aparece em todas as
linhas). Há também o diálogo `#dialogIngressoComunidade` ("Solicitar Cadastro" com código de
acesso). Nada disso é acionado: `jsf.form_fields` ignora botões-imagem e o POST de troca de
página leva só os campos do formulário + o `select` de página.

## Minhas Comunidades

- `/sigaa/cv/visualizar_comunidades.jsf`, h2 "Portal do Discente > Todas as Comunidades
  Virtuais que você está associado", texto explicativo (tipos Privada, Pública e Não
  Moderada, Moderada) e o atalho `jsfcljs` "Buscar Comunidades Virtuais".
- Sem comunidades: **nenhuma tabela nem mensagem**. A página é reconhecida pelo h2; outra
  página sem tabela vira erro de layout.
- Com comunidades (não visto): supõe-se `table.listagem` como a da busca.

## Buscar Comunidades Virtuais

- `/sigaa/cv/buscar_comunidade.jsf`, `form#formulario` ("Buscar Comunidade"):
  `input#formulario:nomeComunidade`, `select` sem id fixo com TODAS(5), MODERADA(4),
  PÚBLICA(2), RESTRITO A GRUPO(3) (escolhido pelo texto da opção) e botões
  `formulario:buscar` ("Buscar") / `formulario:cancelar`. O formulário é localizado pelo
  campo `...nomeComunidade` + botão "Buscar"; o `select` pelas opções.
- Resultado na mesma URL: outro `form` com `table.listagem` caption "Comunidades
  localizadas", `thead th`: Nome da comunidade | Tipo da comunidade | Criada em | Criada por |
  5 colunas de ações. **6 linhas por página**; abaixo, `select` "Pag. N" com
  `onchange="submit()"` (valor = N-1), botão-imagem "Avançar" e `em` "N Registro(s)
  Encontrado(s)". Comunidades privadas não aparecem.
- Sem resultado: a página volta só com o formulário (sem tabela nem mensagem) → lista vazia.

## Retorno

`{nome, tipo, criada_em}` por comunidade; **"Criada por" não é devolvido** (nome de
terceiro). A busca devolve também `termo`, `tipo`, `pagina`, `total_paginas`, `total`.

## Sem validação real

- "Minhas Comunidades" com comunidades (a conta não participa de nenhuma).
- Os filtros de tipo diferentes de TODAS foram conferidos só no formulário (valores das
  opções), não no resultado.
