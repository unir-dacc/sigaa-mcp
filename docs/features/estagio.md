# Feature: estagio

Módulo: `src/sigaa_mcp/features/estagio.py`. Mapeado em **15/12/2026** no SIGAA da UNIR
v4.19.16, portal do discente (beta), com uma conta de graduação **sem estágios** e com o
**Mural de Vagas vazio** para o curso nesta data. As listas com dados foram modeladas pela
estrutura vazia real + capturas de tela públicas de manuais do SIGAA de outras instituições
(mesmo produto); veja "Sem validação real". Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `vagas_estagio(termo=None, curso=None, atualizar=False)` | `SOMENTE_LEITURA` | Estágio > Mural de Vagas (+ Visualizar Oferta de Estágio) | 2 + 1 por oferta (máx. 8) |
| `meus_estagios(atualizar=False)` | `SOMENTE_LEITURA` | Estágio > Gerenciar Estágios | 2 |

Somente consulta: só cliques `jsfcljs` em itens de menu e no ícone "Visualizar Oferta de
Estágio" (nenhum formulário é enviado; o e2e usa `proibir_envio`). Cache
`estagio:vagas:<termo>:<curso>` e `estagio:meus`. Reaproveita os helpers de
`features/monitoria.py` (`link_no_menu`, `abrir_menu`, `mensagens`, `eh_portal`,
`rotulos_legenda`, `link_icone`, `ACOES_PROIBIDAS`).

## ⛔ Nunca clicar

Pré-cadastro de Estágio, "Inscrever-se em Processo Seletivo" (ícone do mural), "Cancelar"
do mural, Assinar Termo, Gerir Aditivo, Pendência de Preenchimento/Validação de Relatório,
Renovar/Rescindir. `ACOES_PROIBIDAS` recusa esses rótulos; o teste de integração falha se o
POST de inscrição aparecer.

Desde 16/12/2026 o pré-cadastro existe como **escrita com prévia + confirmação** em outro
módulo (`pre_cadastrar_estagio`: [pre_cadastro_estagio.md](pre_cadastro_estagio.md)). A
inscrição em processo seletivo do mural, assinaturas, aditivos e rescisão continuam fora do
escopo; este módulo de consulta continua sem clicar em nenhum desses itens.

## Menu (portal beta)

```
Estágio
├── Mural de Vagas         jsfcljs   (atalho do portal: "Vagas de estágio")
├── Pré-cadastro de Estágio   ⛔
└── Gerenciar Estágios     jsfcljs
```

## Mural de Vagas

**Vazio (real)**: POST do menu → página com h2 "Portal do Discente > Mural de Vagas",
`div.descricaoOperacao` ("Nesta tela serão exibidas as Ofertas de Estágio abertas e
disponíveis para o seu Curso."), `form#form` (action `/sigaa/estagio/oferta_estagio/lista.jsf`)
com `table.listagem` contendo só o `tfoot` com o botão "Cancelar" (`form:btCancel`). Sem
mensagem: a ferramenta devolve `ofertas=[]` e a observação "Nenhuma oferta de estágio aberta
no Mural de Vagas.". Manuais citam a mensagem "Nenhuma oferta de estágio encontrada" em
outras instituições (capturada por `mensagens`, se aparecer).

**Com dados (modelado, manual público)**: legenda `div.infoAltRem` "Visualizar Oferta de
Estágio" (lupa) e "Inscrever-se em Processo Seletivo" ⛔; tabelas `listagem` com caption
"Ofertas de Estágio Encontradas (n)" (curso do estudante → `grupo="seu_curso"`) e "Ofertas de
Estágio de Outros Cursos (n)" (`grupo="outros_cursos"`); colunas Título da Oferta | Turno do
Estágio | Vagas Disponíveis | Valor da Bolsa | Fim das Inscrições | ícones. O parser também
aceita os títulos de grupo como linha única dentro de uma só tabela.

**Detalhe "Visualizar Oferta de Estágio" (modelado, manual público)**: caption "Dados da
Oferta de Estágio" e seções (`td.subFormulario`):
- *Dados da Instituição do Estágio*: Tipo do Convênio, CNPJ, Nome (→ `concedente`),
  Responsável (→ `contato.responsavel`), e-mail/telefone se houver (→ `contato`);
- *Dados da Oferta de Estágio*: Título, Número de Vagas, Carga Horária Semanal, Valor da
  Bolsa, Aux. Transporte, Início da Publicação, Fim da Publicação (→ `inicio_inscricoes`/
  `fim_inscricoes`), área se houver;
- *Cursos para os quais as vagas serão Ofertadas*: subtabela "Cursos" (→ `cursos`);
- *Descrição detalhada da Oferta* (→ `descricao`); seção de requisitos, se houver
  (→ `requisitos`);
- *Dados do Discente* (só na tela de inscrição): **ignorada**.

Os detalhes são abertos a partir da mesma lista (mesmo ViewState). Se o SIGAA não devolver o
detalhe (lista sem estado), o mural é reaberto uma vez e o clique repetido.

Parâmetros: `curso` vazio = só o grupo do seu curso; `"todos"` = inclui outros cursos; outro
texto = filtra pelos cursos atendidos (detalhe) ou pelo título. `termo` procura no título,
colunas e detalhes; com mais de 8 ofertas, filtra antes pelas colunas da lista.

## Gerenciar Estágios

**Vazio (real)**: volta ao **portal** com "Ops! Você não possui Estágios Cadastrados.".

**Com dados (modelado, manual público)**: h2 "Portal Discente > Gerenciar Estagiários",
`table.listagem` caption "Estagiários Encontrados (n)": Discente (**ignorada**) | Local de
Estágio | Orientador(a) | Tipo do Estágio | Período do Estágio ("dd/mm/aaaa a dd/mm/aaaa" →
`inicio`/`fim`) | Data do Cadastro | Status + ícone "Menu de Opções". Linhas de grupo
"Instituição: <concedente>" (→ `concedente`). O menu de opções (Visualizar Estágio e
Aditivos, Termo de Compromisso, Declaração, Assinar Termo ⛔, Visualizar Relatórios,
Acompanhar Assinaturas) fica numa linha com tabela aninhada, ignorada. Status vistos em
manuais: EM_ANALISE_EMPRESA, EM ANÁLISE PEDAGÓGICA, PENDENTE DE ASSINATURA DO ORIENTADOR,
NECESSITA DE CORREÇÃO, APROVADO.

`supervisor` só é preenchido se a lista tiver essa coluna: o supervisor técnico aparece no
detalhe "Visualizar Estágio e Aditivos", que não é aberto (é um menu JavaScript; sem dados
reais para mapear).

## Sem validação real

Não foram vistos com dados reais: a lista do mural com ofertas, o detalhe da oferta, a lista
de estágios do estudante e o detalhe do estágio (supervisor). Os formatos vêm de capturas de
tela de manuais públicos do SIGAA (UFS, estagiário) e da estrutura vazia real; os parsers
leem cabeçalhos/rótulos dinamicamente e guardam tudo em `campos`/`detalhes`. Os e2e
(`tests/e2e/test_estagio.py`) validam o estado vazio.
