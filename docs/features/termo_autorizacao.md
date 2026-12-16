# Feature: termo_autorizacao

Módulo: `src/sigaa_mcp/features/termo_autorizacao.py`. A lista real foi vista em 15-16/12/2026
**sem produções acadêmicas** ("Não existem Publicações Acadêmicas"); o formulário de assinatura
foi modelado pelos JSPs/MBean públicos do SIGAA
(`biblioteca/publicacoes_academicas/listaPublicacoesAcademicasDiscente.jsp`,
`assinaTermoAutorizacaoPublicacaoAcademica.jsp`, `WEB-INF/jsp/include/confirma_senha.jsp`,
`TermoAutorizacaoPublicacaoMBean`). Nenhum dado pessoal registrado aqui.

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `termo_autorizacao_producao(producao, atualizar=False)` | `SOMENTE_LEITURA` | Ensino > Produções Acadêmicas > Termo de Autorização (+ ícone "Assinar") | 2-3 |
| `assinar_termo_autorizacao(producao, disponibilizacao="publica", agencia_fomento=None, data_embargo=None, justificativa_embargo=None, confirmar=False, token_confirmacao=None)` | `ESCRITA` | idem + "Assinar Termo de Autorização" | 3 (prévia); +1 POST (+1 com "Embargada") + 2 para conferir |

`producao`: índice (1, 2...; o mesmo de `producoes_academicas`), número da ata ou trecho único
do título. Cache `termo:<producao>`; depois de assinar, `termo:` e `diploma:producoes`.

## Páginas

- **Lista** (`form#formListaTermosAutorizacaoPublicacoes`, `table.listagem` caption "Produções
  Acadêmicas ( N )"; cabeçalho em `tbody > tr > th`: Ata | Título | Status | Status do Termo de
  Autorização | 3 ícones). Ícones (`jsfcljs`): "Visualizar Termo de Autorização" (`view.gif`,
  `idTermoAutorizacao`; só com termo emitido), "Assinar Termo de Autorização" (`check.png`,
  `idPublicacaoAcademica`; só sem termo, status "NÃO ASSINADO") e "Alterar Termo de
  Autorização" (`alterar.gif`; embargo rejeitado ou em validação). Vazia: `td[colspan=6]`
  vermelho "Não existem Publicações Acadêmicas".
- **Formulário** (`form#formAssinaTermoAutorizacao`, urlencoded): texto do termo (parâmetro
  da instituição) em `table.formulario > tr > td[style*=justify] > table`; "Identificação do
  Autor" (Autor, Identidade, CPF, E-mail, Telefone) e "Orientador / Membros da banca" (nomes,
  CPF, e-mail) — **nunca devolvidos**; "Dados da Produção" (Título, Palavras-chave, Data da
  Defesa, Titulação, Instituição de Defesa, CNPJ: lista fechada); "Agência de Fomento"
  (`select …:instituicaoFormento`, valor 0 = nenhuma); "Liberação para Disponibilização"
  (`radio …:tipoPublicacao`: `false` Pública / `true` Embargada, `onclick="submit()"`); com
  "Embargada" a página recarrega com "Disponibilização Pública a Partir do Dia"
  (`…:dataAPartirDoDia`, dd/mm/aaaa, padrão hoje + 1 ano) e "Justificativa do Embargo"
  (`textarea …:justificativa`, contador de 250); "Confirme Sua Senha" (`div.confirmaSenha`,
  ocultos `inputHiddenOpcaoExibir`/`apenasSenha=true`, `input[type=password] …:senha`);
  botões "Assinar Termo de Autorização" (`confirm('... Essa operação não poderá ser
  desfeita.')`) e "Cancelar".
- **Resultado** (`assinarTermoAutorizacao`): senha conferida (`confirmaSenha`), grava e vai
  para "Acompanhar Procedimentos após Defesa" com "Termo de Autorização assinado com sucesso."
  ou, embargado, "Termo de Autorização submetido para análise do embargo.".

Abrir a lista (`iniciarEmissaoDiscente`) e o formulário (`preAssinar...`) só consultam.
"Visualizar Termo" **nunca é clicado**: cada visualização gera um documento autenticado
(`geraEmissao`).

## Escrita

- Senha: a do login (`SIGAA_SENHA`), lida do cliente da sessão como em `foto_perfil`; nunca
  aparece na prévia, no retorno nem no log. Outros dados de confirmação (CPF, data de
  nascimento) contam como campos desconhecidos.
- Prévia: produção (ata, título, status, status do termo), **texto completo do termo**, dados
  da produção, opções escolhidas (disponibilização, agência, data e justificativa do embargo).
- Problemas (sem token): texto do termo ausente, botão/radio/senha ausentes, campos visíveis
  desconhecidos, "embargada" sem data futura (dd/mm/aaaa ou ISO) ou sem justificativa (até
  250), data/justificativa com "publica". Agência inexistente/ambígua → erro com as opções.
- Token amarrado a `idPublicacaoAcademica`, opções e ao SHA-256 do texto do termo.
- Execução: com "Embargada", primeiro o POST sem botão que o `onclick` faria (recarrega com
  os campos do embargo; falha aqui = "nada foi assinado"). Na etapa final, campos
  desconhecidos, campos do embargo ausentes ou texto do termo diferente da prévia → erro sem
  assinar. Depois, POST com opções + senha + "Assinar Termo de Autorização"; sucesso por
  `resultado_operacao` ou pelas mensagens "Termo de Autorização assinado/submetido";
  conferência na lista (status do termo deixa de ser "NÃO ASSINADO"). Timeout → 
  `resultado_incerto`.

## Sem validação real

- A conta não tem produções acadêmicas: lista com itens, formulário de assinatura, recarga
  com "Embargada", erros de senha e mensagens de sucesso são **todos modelados** pelos JSPs.
  O texto do termo é localizado pela célula `td[style*=justify]` com tabela interna; se não
  for achado, nada é assinado (problema na prévia).
- "Alterar Termo de Autorização" (embargo rejeitado/pendente) não é suportado.
- A versão de graduação do JSP (`graduacao/termo_autorizacao/...`) tem a mesma estrutura de
  campos; não se sabe qual delas a UNIR usa para TCC.
