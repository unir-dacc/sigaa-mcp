# Materiais da turma (`features/materiais.py`)

Ferramentas:

| Ferramenta | Anotação | O que faz |
|---|---|---|
| `listar_materiais(turma, periodo=None, atualizar=False)` | `SOMENTE_LEITURA` | Arquivos, links e vídeos dos tópicos de aula + arquivos do menu *Materiais > Arquivos* |
| `baixar_material(turma, arquivo, pasta=None, periodo=None)` | `DOWNLOAD_LOCAL` | Baixa um arquivo da turma para o disco local |

Mapeado em 15/12/2026 (SIGAA v4.19.16), com duas turmas reais (uma com tópicos e arquivos,
outra sem tópicos). Nenhum dado pessoal registrado aqui; ids `j_id_jsp_*` são exemplos.

## Fonte 1: página principal da turma virtual

Caminho: portal → link da turma (POST JSF com `frontEndIdTurma`). Formulário dos tópicos:
`form#formAva` (`action=/sigaa/ava/index.jsf`).

```html
<div class="topico-aula">
  <div class="titulo">Assunto (07/08/2026 - 07/08/2026) <small><i></i></small></div>
  <div class="conteudotopico">
    <p>texto … <a href="https://drive.google.com/…">https://drive.google.com/…</a></p>
    <span id="…:listaMateriais:0:dndPanel">
      <div class="item">
        <img src="/sigaa/img/porta_arquivos/icones/pdf.png"/>
        <span><a href="#" onclick="…jsfcljs(document.getElementById('formAva'),
             {'formAva:…:listaMateriais:0:j_id_jsp_…_375':'…','id':'<hash hex de 40>'},'_blank')…">
             Aula 01.pdf</a></span>
        <div class="descricao-item"><span>descrição opcional</span></div>
      </div>
      <div class="item">  <!-- tarefa: NÃO é material -->
        <img src="/sigaa/img/porta_arquivos/icones/tarefa.png"/>
        <a onclick="…{'formAva:…:idEnviarMaterialTarefa':'…','id':'<numérico>'}…">Atividade 01</a>
        <div class="descricao-item">Inicia em dd/mm/aaaa às 0h 0 e finaliza em …</div>
      </div>
    </span>
  </div>
</div>
```

- Título do tópico: "Assunto (dd/mm/aaaa - dd/mm/aaaa)" → `topico` + `data` (uma data só
  quando início = fim).
- Cada material é um `div.item`; o tipo sai do ícone `porta_arquivos/icones/<x>.png`
  (`pdf`, `zip`, …). Ícones `tarefa`, `questionario`, `forum`, `enquete`, `chat` (ou chaves
  do `onclick` com esses nomes, como `idEnviarMaterialTarefa`) são atividades e ficam de fora.
  Ícones com `video` → `video`; `link`/`site`/`url`/`referencia` → `link`; os demais → `arquivo`.
- Links externos no texto do tópico (`<a href="http…">`) viram `link`, ou `video` se o
  host for YouTube, Vimeo, eduplay/video.rnp.br ou Dailymotion. URLs repetidas no mesmo
  tópico são ignoradas.
- O código da turma (para a pasta de download) vem de `#linkCodigoTurma` ("DIN00059 - ").

## Fonte 2: Materiais > Arquivos

Caminho: turma → menu lateral "Arquivos" (`div.itemMenu > a`, `formMenu`). URL do
formulário da página: `/sigaa/ava/ArquivoTurma/listar_discente.jsf`, `form#formAva`.

- `fieldset > legend` = "Arquivos"; texto: "Esta é a listagem de todos os arquivos publicados
  pelo docente nos tópicos de aula…".
- Link "Baixar todos os arquivos" (`jsfcljs`, alvo `_blank`; **não usado**: gera um zip).
- `table.listing`: `thead th` = Título, Descrição, Tópico de Aula, (vazio). Linhas
  `tr.linhaPar|linhaImpar`; última coluna com `<a onclick="jsfcljs(…{'formAva:j_id_jsp_…_298…':…,
  'id':'<numérico>'},'_blank')"><img title="Baixar Arquivo"/></a>`.
- O tópico aparece **sem** a data. O parser lê o cabeçalho dinamicamente.
- Sem arquivos: `p.empty-listing` "Nenhum item foi encontrado".
- Na prática lista os mesmos arquivos dos tópicos; `mesclar` une as fontes por nome +
  tópico (o item da tabela só entra se não existir nos tópicos, com `origem="arquivos"`).

## Referências, Vídeos, Conteúdo/Página web

Mapeados, mas vazios na conta usada (`p.empty-listing` "Nenhum item foi encontrado"):

| Menu | `action` do formulário |
|---|---|
| Referências | `/sigaa/ava/IndicacaoReferencia/listar.jsf` |
| Vídeos | `/sigaa/ava/VideoTurma/listar_discente.jsf` |
| Conteúdo/Página web | `/sigaa/ava/ConteudoTurma/listar.jsf` |

Como não há exemplo real com itens, essas páginas **não** são consultadas (custariam 3
requisições a mais por listagem sem estrutura conhecida). Vídeos/links inseridos nos
tópicos já são cobertos pela fonte 1.

## Download

- Clique (POST JSF) no link do arquivo no tópico (`formAva` da página principal) ou, se não
  estiver nos tópicos, no link da tabela de Arquivos. A resposta é o binário direto (sem
  redirecionamento), na mesma URL do formulário (`/sigaa/ava/index.jsf`):
  - `Content-Type: application/pdf` (ou o tipo do arquivo);
  - `Content-Disposition: attachment; filename="Interpolao_Bicbica.pdf"` — o SIGAA **remove
    os caracteres não ASCII** do nome; por isso o nome salvo vem do texto do link (com
    acentos), e o `Content-Disposition`/MIME só completa a extensão quando falta;
  - sem `Content-Length` (chunked).
- Se a resposta for HTML sem `attachment`, é uma página de erro: a ferramenta devolve
  `{"erro": …}` com as mensagens do SIGAA e não grava nada.
- Escolha do arquivo: nome exato ou trecho único, sem diferenciar maiúsculas/acentos; se o
  trecho casar com mais de um nome, devolve erro listando as opções.
- Destino: `pasta` ou `SIGAA_DOWNLOAD_DIR/<código da turma>/` (padrão
  `~/Downloads/sigaa/<código>/`). Nome sanitizado (sem `/`, `\`, `..`, caracteres de
  controle ou reservados, sem ponto inicial) e conferido para ficar dentro da pasta.
  Nunca sobrescreve: grava com `open(…, "xb")` e usa `nome (1).ext`, `nome (2).ext`…
- Retorno: `arquivo`, `caminho`, `tamanho` (bytes), `mime`, `turma`, `topico`.
- Requisições por download: portal + turma + arquivo (mais o menu Arquivos se o arquivo
  não estiver nos tópicos). Cada chamada reabre a turma a partir do portal.

## Mensagens observadas

- Aviso global em `#painel-erros ul.warning li` (ex.: reinício programado do sistema) aparece
  em todas as páginas; o `extract_messages` do núcleo o descarta.
- "Nenhum item foi encontrado" (menu Arquivos vazio) só vai para `mensagens` quando a turma
  não tem nenhum material.
