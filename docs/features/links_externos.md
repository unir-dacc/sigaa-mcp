# Feature: links_externos

Módulo: `src/sigaa_mcp/features/links_externos.py`. Mapeado em **15/12/2026** no SIGAA da
UNIR v4.19.16, portal do discente (beta).

| Ferramenta | Anotação | Origem | Requisições |
|---|---|---|---:|
| `links_uteis(atualizar=False)` | `SOMENTE_LEITURA` | HTML do portal do discente | 1 (GET do portal) |

Nenhum link é aberto. Cache `links_externos`.

## Links encontrados no portal

| Título devolvido | Onde está no HTML | URL (15/12/2026) |
|---|---|---|
| Regulamento da graduação | atalho `a[href]` "Regulamento da graduação" | `http://www.sistemas.ufrn.br/download/sigaa/public/regulamento_dos_cursos_de_graduacao.pdf` (PDF genérico da UFRN, distribuído com o SIGAA) |
| Biblioteca Digital | menu Biblioteca, `a[href][target=_blank]` | `https://sistemas.unir.br/autenticador-colecoes` |
| Repositório Institucional | menu Biblioteca, `a#form:bib_base_externa_unir` (`jsfcljs` com target `_blank`) | **não está no HTML**: o POST responde `302` para `http://www.ri.unir.br` (o mesmo endereço aparece na página de Produções Acadêmicas). Devolvido com `origem: "conhecido"` |
| Abrir chamado (suporte de TI) | ícone "Abrir Chamado", `onclick="window.open('http://sistemas.unir.br/sos', ...)"` | `http://sistemas.unir.br/sos` |
| Ouvidoria (Fala.BR) | `<script>function redirectManual() { window.open("https://sistema.ouvidorias.gov.br/...") }` | `https://sistema.ouvidorias.gov.br/publico/Manifestacao/RegistrarManifestacao.aspx?ReturnUrl=%2f` |

Além desses, qualquer `<a href="http(s)://...">` com texto e host diferente do SIGAA entra na
lista com o texto do link como título (sem duplicar URLs). Links do próprio SIGAA (relativos
ou do mesmo host, como os módulos `/sigaa/verMenu*.do`) ficam de fora.

## Sem validação real

- O destino do Repositório Institucional é fixo (`REPOSITORIO_UNIR`); se a UNIR mudar o
  redirecionamento, atualize a constante (o `Navegador` segue redirecionamentos, então
  descobrir o destino exigiria um POST sem `follow_redirects` no núcleo).
