# Notícias da turma virtual

Módulo: `src/sigaa_mcp/features/noticias.py`. Ferramentas (somente leitura):

| Ferramenta | Retorno |
|---|---|
| `listar_noticias(turma, periodo=None, atualizar=False)` | `{turma, total, noticias: [...], mensagens: [...]}` |
| `noticias_recentes(atualizar=False)` | `{turmas: [códigos], noticias: [...], mensagens: [...]}` |

Cada notícia: `turma` (código), `disciplina` (só em `noticias_recentes`), `titulo`, `data`
(`dd/mm/aaaa hh:mm` do detalhe; `dd/mm/aaaa` se o detalhe não abrir), `texto` (texto completo,
quebras de linha preservadas) e `anexo` (`{texto, url}` ou `null`).

Limites (para não sobrecarregar o SIGAA: cada notícia é um POST):
- `listar_noticias`: abre as **15** mais recentes da turma (`LIMITE_POR_TURMA`); se houver
  mais, `mensagens` avisa "Mostrando as 15 notícias mais recentes de N cadastradas.".
- `noticias_recentes`: abre as **5** mais recentes de cada turma do semestre
  (`LIMITE_RECENTES_POR_TURMA`) e devolve no máximo **15** no total (`LIMITE_RECENTES`),
  ordenadas por data, mais recentes primeiro. Turmas vêm de `parsers.parse_turmas_portal`.
  Erro numa turma vira mensagem `"<código>: <erro>"` e as demais continuam.

## Origem do mapeamento

Levantamento em 15/12/2026 (SIGAA UNIR v4.19.16). As turmas do semestre atual da conta usada
não tinham notícias; a estrutura com itens e o detalhe foram modelados pelo JSP padrão do SIGAA
(`ava/NoticiaTurma/listar.jsp` e `mostrar.jsp`) e depois **validados ao vivo na UNIR** em turmas
de semestres anteriores (abertas com `periodo`, via "Ver turmas anteriores"): lista com
título/data, detalhe com "Título:", "Data:" (`dd/mm/aaaa hh:mm`) e `td.conteudoNoticia`, texto
completo com quebras de linha, ordem por data. O formato real bate com o parser (nenhum ajuste
necessário). O e2e (`tests/e2e/test_noticias.py`) procura sozinho a primeira turma (atual ou
anterior, até 16) cujo bloco "Notícias" da turma virtual tenha itens e valida o fluxo lista →
detalhe nela.

## Caminho

Portal do discente → turma (`frontEndIdTurma`; turmas antigas via "Ver turmas anteriores",
`Navegador.abrir_turma(turma, periodo)`) → menu lateral **Turma > Notícias**
(`form#formMenu`, link pelo texto "Notícias") → POST `/sigaa/ava/index.jsf`.

## Lista: `/sigaa/ava/NoticiaTurma/listar.jsf`

```html
<form id="j_id_jsp_…_295" action="/sigaa/ava/NoticiaTurma/listar.jsf" method="post">
  <fieldset>
    <legend>Notícias</legend>
    <!-- vazio -->
    <p class="empty-listing">Nenhum item foi encontrado</p>
    <!-- com itens (aluno) -->
    <div class="infoAltRem"><img src="/sigaa/ava/img/zoom.png"/>: Visualizar</div>
    <table class="listing">
      <thead><tr><th><p align="left">Título</p></th><th>Data</th><th></th></tr></thead>
      <tbody>
        <tr class="even|odd">
          <td class="first">TÍTULO</td>
          <td class="width75">dd/mm/aaaa</td>
          <td class="icon"><a href="#" onclick="…jsfcljs(document.getElementById('j_id_jsp_…_296'),
              {'j_id_jsp_…_296:j_id_jsp_…_299[j_id_N]':'…','id':'<id da notícia>'},'')…">
              <img src="/sigaa/ava/img/zoom.png" title="Visualizar"/></a></td>
        </tr>
      </tbody>
    </table>
  </fieldset>
  <input name="javax.faces.ViewState" …/>
</form>
```

Seletores usados:
- página reconhecida por `legend` com texto "Notícias" dentro de um `fieldset`; sem isso →
  `SigaaError("Página de notícias não reconhecida")`;
- vazio: `fieldset p.empty-listing` (texto vai para `mensagens`);
- itens: `fieldset table.listing tbody tr`; colunas localizadas pelo `thead th` ("Título",
  "Data");
- link de detalhe: `jsf.find_link_por_titulo(tr, "^visualizar$", somente_jsf=True)`
  (`<a>` com `jsfcljs` cujo `img[title=Visualizar]`; fallback: primeiro link JSF da linha). O docente veria também "Alterar"/"Remover" (`page_edit.png`, `bin.png`); o
  parser os ignora.
- A lista não tem hora; ordenação usa a data do detalhe quando disponível.

## Detalhe: `/sigaa/ava/NoticiaTurma/mostrar.jsf`

POST do link "Visualizar" (formulário da lista + `id`). Estrutura:

```html
<fieldset>
  <legend>Visualização de Notícia</legend>
  <ul class="form">
    <li><label>Título:</label><span style="padding-left:20px;">TÍTULO</span></li>
    <li><label>Data:</label><span …>dd/mm/aaaa hh:mm</span></li>
    <li><table><tr><th …>Texto: </th>
        <td class="conteudoNoticia"><div …>HTML do editor (p, span, strong…)</div></td>
    </tr></table></li>
    <!-- opcional -->
    <li><label>Anexo:</label><span …><a href="/sigaa/verArquivo?idArquivo=…&key=…">nome</a></span></li>
  </ul>
  <div class="botoes-show"><input type="hidden" name="id" …/>
    <input type="submit" value="<< Voltar"/></div>
</fieldset>
```

Seletores: `legend` "Visualização de Notícia" (senão o parser devolve `None`);
`ul.form > li` com `label` + `span` (rótulos "Título:", "Data:", "Anexo:");
`td.conteudoNoticia` → `parsers.clean_multiline`.

## Navegação

Todos os detalhes são abertos a partir da **mesma página de lista** (o JSF mantém várias views
por sessão, então o ViewState da lista continua válido). Se a resposta não for o detalhe, o
módulo reabre a lista pelo menu "Notícias" (presente em toda página da turma virtual),
reencontra a linha pelo `id` do `jsfcljs` e tenta de novo; se ainda falhar, a notícia sai só
com título e data (`texto: null`).

## Mensagens

- `Nenhum item foi encontrado` (lista vazia) — devolvida em `mensagens`, com `noticias: []`.
- `Nenhuma notícia nas turmas do semestre.` / `Nenhuma turma encontrada no semestre atual.`
  (geradas pelo módulo em `noticias_recentes`).
- O aviso global "O sistema será reiniciado às 22:00…" (`#painel-erros ul.warning`) aparece
  em toda página e é descartado pelo próprio `extract_messages` (núcleo).

## Relacionado (não usado)

A página principal da turma tem o bloco lateral **Notícias** (`.blocoDireita`, já lido por
`turma_virtual`) e, em algumas instalações, um destaque da última notícia (`div#ultimaNoticia`); a lista completa vem
da página acima.
