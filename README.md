# rsl-tool

Ferramenta **local-first** e open source (MIT) para conduzir uma revisão sistemática da
literatura (RSL) com **rastreabilidade total**: cada número do diagrama PRISMA 2020 é
recalculado a partir do banco SQLite e do log de auditoria. Roda na sua máquina, no
navegador, sem conta, sem nuvem e sem telemetria; nenhum dado sai do computador.

Segue Kitchenham & Charters (2007) para o processo e PRISMA 2020 para o relato. A
especificação completa está em [`docs/especificacao.md`](docs/especificacao.md) e o
contrato entre backend e frontend em [`docs/CONTRATO.md`](docs/CONTRATO.md).

![Tela de triagem por título e resumo](docs/screenshots/triagem.png)

## O que a versão atual (MVP) faz

- **Protocolo versionado**: RQs, PICOC, bases, critérios de inclusão/exclusão (EC1–EC9),
  checklist de qualidade, formulário de extração, termos destacados e artigos de controle.
  Toda alteração gera uma nova versão com data e justificativa obrigatória; cada decisão
  guarda a versão vigente do protocolo.
- **Strings de busca por base** com histórico de versões (string, data, resultados, observação).
  O histórico de calibração da string do Scopus (v1 → final, 596 resultados) já vem semeado.
- **Registro de cada execução de busca** (base, string exata, data, total informado, filtros)
  e **importação** de BibTeX, RIS, CSV/TSV e Web of Science (texto marcado), associando cada
  registro à execução de origem. O arquivo é guardado com seu SHA-256: reimportar o mesmo
  arquivo é bloqueado, e a ferramenta alerta quando o total importado difere do total
  informado pela base. O registro bruto original é preservado.
- **Deduplicação** automática (DOI, título normalizado + ano, alta similaridade + mesmo
  primeiro autor) e **fila de duplicatas suspeitas** com comparação lado a lado; mesclagens
  manuais e automáticas podem ser desfeitas.
- **Triagem por título e resumo** um registro por vez, inteiramente pelo teclado, com motivo
  de exclusão obrigatório, nota livre, desfazer, termos destacados no resumo (verde/vermelho),
  progresso e contadores por decisão e por motivo.
- **Diagrama PRISMA 2020** (SVG e PNG) calculado a partir dos dados, com as **invariantes de
  consistência** da especificação (§9.2) verificadas e exibidas, e exportação dos números em
  CSV no formato do app PRISMA2020 (Haddaway et al., 2022).
- **Artigos de controle**: marcados automaticamente na importação, com recall por base.
- **Auditoria**: toda escrita relevante gera entrada com estado antes/depois, revisor e data.
  Nada é apagado fisicamente. Exportação do log (CSV/JSON), das decisões (CSV) e
  **backup completo** em um clique (.zip).
- Tema claro/escuro.

## Instalação

Requer Python 3.11 ou superior. Na pasta do projeto:

```bash
pipx install .        # recomendado: instala o comando "rsl" isolado
# ou
pip install -e .      # instalação editável, num ambiente virtual
```

## Uso

```bash
rsl serve                         # cria ./data na primeira vez e abre http://127.0.0.1:8765/
rsl serve --dir ~/rsl/minha-rsl   # usa outra pasta de dados
rsl serve --port 8800 --no-browser
```

Outros comandos: `rsl init [--dir ./data] [--revisor nome]` (só cria e semeia o banco) e
`rsl restaurar backup.zip --dir ./data` (veja abaixo).

## Fluxo rápido (primeira rodada no Scopus)

1. **Exporte do Scopus** todos os resultados da busca em **BibTeX**, marcando os campos de
   citação, bibliográficos e **resumo e palavras-chave** (sem o resumo a triagem fica só pelo
   título). CSV também funciona.
2. Abra **Buscas**. A execução do Scopus de **08/12/2026** (string final, total informado 596)
   já está registrada. Clique em **Importar arquivo** nessa linha e escolha o `.bib`.
   O painel mostra quantos registros entraram, se o total confere com o informado pela base,
   quantas duplicatas foram mescladas automaticamente, quantas ficaram suspeitas e quantos
   artigos de controle foram encontrados. Para outra base ou outra rodada, use
   **+ Nova execução de busca** e importe nela.
3. Abra **Duplicatas** e resolva os pares suspeitos: <kbd>A</kbd> mantém o registro A,
   <kbd>B</kbd> mantém o B, <kbd>D</kbd> marca como distintos. As mesclagens ficam listadas
   abaixo e podem ser desfeitas.
4. Abra **Triagem** e decida registro por registro, só com o teclado:

   | Tecla | Ação |
   |---|---|
   | <kbd>I</kbd> | Incluir |
   | <kbd>E</kbd> | Excluir (abre a lista de motivos; <kbd>1</kbd>–<kbd>9</kbd> escolhe, <kbd>Esc</kbd> cancela) |
   | <kbd>1</kbd>–<kbd>9</kbd> | Excluir direto com o motivo EC1–EC9 |
   | <kbd>D</kbd> | Dúvida (segue para o texto completo) |
   | <kbd>N</kbd> | Focar a nota do registro (<kbd>Esc</kbd> sai do campo) |
   | <kbd>←</kbd> / <kbd>→</kbd> | Registro anterior / próximo |
   | <kbd>U</kbd> | Desfazer a última decisão |
   | <kbd>/</kbd> | Buscar nos títulos (<kbd>Enter</kbd> vai à próxima ocorrência) |
   | <kbd>?</kbd> | Mostrar a ajuda de atalhos |

   Não é possível excluir sem motivo. Após cada decisão abre o próximo registro pendente.
   O filtro na barra lateral mostra pendentes, todos, incluídos, excluídos (também por
   motivo) ou dúvidas, para revisar e editar decisões anteriores (a edição fica no log).
5. Abra **PRISMA**: confira as invariantes (todas com ✓) e os avisos, e baixe o diagrama em
   SVG ou PNG e os números em CSV. Em **Controles**, veja o recall da string por base.
6. Em **Auditoria**, exporte o log e faça um **backup completo** ao fim de cada sessão.

Os motivos de exclusão, os termos destacados e os controles vêm do protocolo vigente e
podem ser alterados em **Protocolo → Editar protocolo** (cria uma nova versão).

O campo **Revisor** na barra lateral é opcional: vazio, as ações são registradas em nome do
revisor principal do projeto (`principal`, ou o definido com `--revisor` no `rsl init`).
As contagens e o PRISMA consideram apenas as decisões do revisor principal.

## Dados, backup e restauração

Tudo fica na pasta de dados (padrão `./data`):

```
data/
├── rsl.db      # banco SQLite único (protocolo, buscas, registros, decisões, log)
├── imports/    # cópia de cada arquivo importado, nomeada pelo SHA-256
└── pdfs/       # reservado para os textos completos (v2)
```

- **Backup**: botão *Backup completo (.zip)* em Auditoria (ou `GET /api/export/backup.zip`).
  O zip contém uma cópia consistente de `rsl.db` mais `imports/` e `pdfs/`.
- **Restaurar** (em outra máquina, por exemplo):

  ```bash
  rsl restaurar rsl-backup-AAAAMMDD-HHMMSS.zip --dir ./data
  rsl serve --dir ./data
  ```

  Os números do PRISMA são os mesmos do momento do backup. Se já existir um banco na pasta,
  a restauração é recusada; com `--forcar`, o banco atual é guardado como
  `rsl.db.antes-restauracao`.

## Roteiro

| Fase | Situação | Conteúdo |
|---|---|---|
| **MVP** | ✅ pronto | Protocolo e strings versionados; registro de buscas; importação (BibTeX, RIS, CSV, WoS); deduplicação com fila manual; triagem por título/resumo com atalhos e motivos; PRISMA (identificação + triagem) com invariantes; exportação do log e backup. |
| **v2** | ⏳ pendente | Interface de texto completo (anexar PDF, não recuperados, decisão de elegibilidade com motivo); checklist de qualidade; formulário de extração e exportação CSV/XLSX; exportação dos incluídos em BibTeX; exportação do protocolo em Markdown/PDF; PRISMA completo. |
| **v3** | ⏳ pendente | Snowballing (braço "outros métodos"); segundo revisor cego e Cohen's κ; ordenação por aprendizado ativo (opcional); gráficos de síntese por RQ; visualizador de PDF. |

Observações sobre o estado atual:

- A fase de texto completo (FT) ainda não tem interface. Por isso, enquanto houver registros
  incluídos ou em dúvida na triagem, o PRISMA aparece como "ainda não é final" (eles estão
  pendentes na fase seguinte), mesmo com todas as invariantes conferindo.
- Os importadores de IEEE Xplore, ACM DL e Web of Science já leem os formatos comuns dessas
  bases, mas foram testados apenas com arquivos sintéticos.

## Desenvolvimento

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
python -m pytest -q          # testes de importação, deduplicação, decisões, PRISMA e backup
rsl serve --dir /tmp/rsl-dev --no-browser
```

- Backend: FastAPI + SQLAlchemy 2 + SQLite (`rsl/*.py`); app factory `rsl.api.create_app(pasta)`.
- Frontend: SPA estática em JavaScript puro, sem build e sem CDN (`rsl/web/`).
- A API JSON fica em `/api/*` (lista de rotas em `docs/CONTRATO.md`).

## Licença

[MIT](LICENSE).
