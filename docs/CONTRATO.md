# Contrato de implementação — rsl-tool (MVP)

Documento compartilhado entre Backend e Frontend. A especificação completa está em
`docs/especificacao.md`. Este contrato fixa o que cada lado precisa saber do outro.
**Idioma da interface, mensagens de erro e nomes de domínio: português.**

## 1. Estrutura do repositório

```
rsl-tool/
├── pyproject.toml            # pacote "rsl-tool", comando de console "rsl" -> rsl.cli:main
├── README.md  LICENSE (MIT)  .gitignore
├── docs/ (especificacao.md, CONTRATO.md)
├── rsl/
│   ├── __init__.py  db.py  models.py  normalize.py  importers.py  dedup.py
│   ├── prisma.py  audit.py  controls.py  api.py  cli.py
│   ├── seed/protocolo_inicial.json  seed/strings_scopus.json
│   └── web/                  # FRONTEND (estático, sem build): index.html app.js style.css
└── tests/ (conftest.py, fixtures/, test_*.py)
```

O FastAPI serve `rsl/web/` em `/` (index.html) e a API em `/api/*`. Sem CDN, sem rede: tudo local.
Python 3.11+. Dependências: fastapi, uvicorn, sqlalchemy>=2, bibtexparser<2, rispy, rapidfuzz, python-multipart.

## 2. Execução

- `rsl init [--dir ./data] [--revisor principal]` cria `data/rsl.db`, `data/imports/`, `data/pdfs/`; semeia protocolo v1, fontes, histórico de strings do Scopus e a execução de busca Scopus de 2026-12-08 (total informado 596, sem arquivo).
- `rsl serve [--dir ./data] [--port 8765] [--no-browser]` (faz init se o banco não existir; abre o navegador).
- `rsl restaurar backup.zip --dir ./data`.
- App factory: `rsl.api.create_app(data_dir: Path) -> FastAPI` (usada pelos testes).

## 3. Modelo de dados (SQLAlchemy 2, SQLite; datas UTC ingênuas, ISO no JSON)

```
review(id, titulo, revisor_principal, criado_em)
protocol_version(id, review_id, numero, conteudo_json, justificativa, criado_em)
source(id, nome UNIQUE, origem 'bases'|'outros')        -- Scopus, IEEE Xplore, ACM Digital Library, Web of Science, Snowballing(outros)
search_string(id, source_id, versao, string, executado_em(date str), resultados, observacao, criado_em)
search_run(id, source_id, string, executado_em(date str), total_informado, filtros,
           arquivo_nome, arquivo_sha256 UNIQUE NULL, formato, total_importado, protocol_version_id, criado_em)
raw_record(id, search_run_id, campos_brutos_json)
study(id, titulo, titulo_normalizado, autores, primeiro_autor, ano, venue, doi, doi_normalizado,
      resumo, palavras_chave, tipo, is_controle, nota, origem, merged_into_id NULL, raw_record_id UNIQUE, criado_em)
duplicate_link(id, study_id_mantido, study_id_removido, metodo, score, decidido_em, desfeito_em NULL)
dedup_candidate(id, study_a_id, study_b_id, score, motivo, status 'pendente'|'mesclado'|'distinto', criado_em, decidido_em)
decision(id, study_id, fase 'TA'|'FT', revisor, decisao 'incluir'|'excluir'|'duvida', reason_code NULL,
         nota, protocol_version_id, decidido_em, anulada_em NULL)
audit_log(id, entidade, entidade_id, acao, antes_json, depois_json, usuario, momento)
```

Regras:
- Cada raw_record gera exatamente 1 study (1:1). Mesclar = `removido.merged_into_id = mantido.id` + `duplicate_link`. As bases de origem de um estudo canônico = suas + as dos estudos mesclados nele (calculado). Desfazer = `desfeito_em` + `merged_into_id = NULL`. Nada é apagado fisicamente.
- Estudo ativo = `merged_into_id IS NULL`.
- Decisão vigente (estudo, fase) = decisão de maior id, não anulada, do `review.revisor_principal`.
- Toda escrita relevante grava `audit_log` (antes/depois em JSON). Usuário = header `X-Revisor` (padrão: revisor principal).
- Motivos de exclusão = `conteudo.criterios_exclusao` da versão vigente do protocolo; `excluir` sem motivo válido → HTTP 422 (CA5).

## 4. Conteúdo do protocolo (`conteudo_json`)

```json
{
  "titulo": "...", "objetivo": "...",
  "rqs": [{"id":"RQ1","texto":"..."}],
  "picoc": {"populacao":"","intervencao":"","comparacao":"","resultado":"","contexto":""},
  "bases": [{"nome":"Scopus","status":"executada","observacao":"..."}],
  "criterios_inclusao": [{"codigo":"IC1","texto":"..."}],
  "criterios_exclusao": [{"codigo":"EC1","texto":"...","pendente":false}],
  "qualidade": {"itens":[{"codigo":"QA1","texto":"..."}], "corte": 4},
  "extracao": [{"campo":"Plataforma alvo","tipo":"multi-enum","opcoes":["Linux","..."],"rq":"RQ1"}],
  "termos": {"inclusao":["resource usage","CPU", "..."], "exclusao":["network traffic","..."]},
  "controles": [{"codigo":"C1","referencia":"Diamantopoulos et al. (SANER)","titulo":"Towards Online Malware Detection Using Process Resource Utilization Metrics","doi":"","ano":2026}]
}
```
O seed preenche tudo com o conteúdo das seções 3.1–3.9 e 8.3 da especificação.

## 5. API (JSON; erros: `{"detail": "mensagem em português"}`)

| Método e rota | Entrada | Saída |
|---|---|---|
| GET `/api/status` | — | `{review:{titulo,revisor_principal}, protocolo:{numero,criado_em}, contagens:{identificados,duplicatas,ativos,pendentes_ta,incluidos_ta,excluidos_ta,duvidas_ta,suspeitas_pendentes}}` |
| GET `/api/protocolo` | — | `{id,numero,conteudo,justificativa,criado_em}` (vigente) |
| GET `/api/protocolo/versoes` | — | `[{id,numero,justificativa,criado_em}]` desc |
| GET `/api/protocolo/versoes/{numero}` | — | versão completa |
| POST `/api/protocolo` | `{conteudo, justificativa}` (justificativa obrigatória) | nova versão |
| GET `/api/fontes` | — | `[{id,nome,origem}]` |
| POST `/api/fontes` | `{nome, origem}` | fonte |
| GET `/api/strings?fonte_id=` | — | `[{id,fonte_id,fonte,versao,string,executado_em,resultados,observacao,criado_em}]` |
| POST `/api/strings` | `{fonte_id,versao,string,executado_em,resultados,observacao}` | string |
| GET `/api/buscas` | — | `[{id,fonte_id,fonte,string,executado_em,total_informado,filtros,arquivo_nome,arquivo_sha256,formato,total_importado,divergencia:bool,protocolo_numero,criado_em}]` |
| POST `/api/buscas` | `{fonte_id,string,executado_em,total_informado,filtros}` | busca |
| POST `/api/buscas/{id}/importar` | multipart `arquivo` (.bib/.ris/.csv/.txt) | `{importados, total_informado, divergencia:bool, duplicatas_automaticas, suspeitas, controles_marcados, avisos:[str]}`; 409 se a busca já tem arquivo ou se o SHA-256 já foi importado (CA2) |
| GET `/api/duplicatas/fila` | — | `[{id,score,motivo,a:Estudo,b:Estudo}]` pendentes |
| POST `/api/duplicatas/{cid}/mesclar` | `{manter_id}` | `{ok}` |
| POST `/api/duplicatas/{cid}/distintos` | — | `{ok}` |
| GET `/api/duplicatas/links` | — | `[{id,metodo,score,decidido_em,desfeito_em,mantido:{id,titulo},removido:{id,titulo}}]` |
| POST `/api/duplicatas/links/{id}/desfazer` | — | `{ok}` |
| GET `/api/triagem/fila?fase=TA` | — | `[{id,titulo,ano,decisao|null,motivo|null}]` estudos ativos, ordem por id |
| GET `/api/estudos/{id}` | — | `Estudo` completo + `fontes:[nome]`, `decisoes:{TA:{decisao,motivo,nota,revisor,decidido_em}|null, FT:...}`, `historico:[decisões]` |
| PUT `/api/estudos/{id}/nota` | `{nota}` | `{ok}` |
| POST `/api/estudos/{id}/controle` | `{is_controle}` | `{ok}` |
| POST `/api/decisoes` | `{study_id, fase:'TA', decisao, motivo?, nota?}` | `{id, study_id, decisao, motivo}`; 422 se excluir sem motivo válido |
| POST `/api/decisoes/desfazer` | `{fase:'TA'}` | `{study_id, decisao_vigente:{decisao,motivo}|null}`; 404 se nada a desfazer |
| GET `/api/prisma` | — | ver §6 |
| GET `/api/prisma.svg` | — | `image/svg+xml` |
| GET `/api/controles` | — | `{controles:[{codigo,referencia,titulo,encontrado:bool,study_id,bases:[nome]}], recall_por_base:{nome:{recuperados,total}}}` |
| GET `/api/auditoria?limite=200` | — | `[{id,entidade,entidade_id,acao,antes,depois,usuario,momento}]` desc |
| GET `/api/export/log.csv` `/log.json` `/decisoes.csv` `/prisma.csv` `/backup.zip` | — | download |

`Estudo` = `{id,titulo,autores,ano,venue,doi,resumo,palavras_chave,tipo,is_controle,nota,origem,primeiro_autor}`.

## 6. PRISMA (`GET /api/prisma`)

```json
{
 "identificacao": {"por_base": {"Scopus": 596}, "total": 596, "duplicatas": 3, "automacao": 0, "outros_removidos": 0},
 "triagem": {"triados": 593, "excluidos": 0, "pendentes": 593, "por_motivo": {"EC1": 0}},
 "elegibilidade": {"buscados": 0, "nao_recuperados": 0, "avaliados": 0, "excluidos": 0, "por_motivo": {}, "pendentes": 0},
 "incluidos": {"bases": 0, "outros_metodos": 0, "total": 0},
 "invariantes": [{"nome": "...", "expressao": "596 − 3 − 0 = 593", "ok": true, "detalhe": ""}],
 "final_ok": false,
 "avisos": ["593 registros sem decisão na triagem", "2 duplicatas suspeitas pendentes"]
}
```
Cada caixa é calculada **de forma independente** a partir das tabelas (não deduzida da anterior), para que as invariantes da seção 9.2 sejam uma verificação real. Fase FT ainda não tem UI (v2): use decisões FT se existirem; `buscados` = vigentes TA em (incluir, duvida).

## 7. Guia visual (UI/UX)

Pedido do usuário: **interface clean, fundo branco, preto, cinza-escuro nos detalhes.**
- Tokens CSS: `--bg:#ffffff; --fg:#0a0a0a; --ink-2:#2b2b2b; --muted:#6b6b6b; --line:#e6e6e6; --soft:#f6f6f6; --focus:#0a0a0a`. Tema escuro opcional (toggle) invertendo tokens; padrão claro.
- Cor só com significado: destaque de termos — inclusão `background:#e8f2ea; color:#14532d`, exclusão `background:#f8e7e7; color:#7f1d1d`; alerta de invariante falha em `#7f1d1d`. Nada além disso.
- Tipografia: `system-ui` para UI; `ui-monospace` para strings de busca, códigos (EC1, RQ1), SHA e `<kbd>`. Resumo na triagem 17px, `max-width: 68ch`, `line-height 1.6`. Números com `font-variant-numeric: tabular-nums`.
- Layout: barra lateral fixa à esquerda (220px, borda direita 1px `--line`, marca "rsl·tool" em mono), conteúdo com `max-width` ~1100px. Sem sombras pesadas; bordas 1px, raio 6px. Botão primário: fundo preto/texto branco; secundário: branco com borda `#d4d4d4`.
- Foco visível em tudo (outline 2px `--focus`). Contraste AA. Tudo operável por teclado.

## Desvios do backend

Todos aditivos (nenhum campo/rota do contrato foi removido ou renomeado):
- `GET /api/estudos/{id}`: também traz `merged_into_id`, `mesclados:[{id,titulo,doi}]`; itens de `historico` têm `id, fase, decisao, motivo, nota, revisor, decidido_em, anulada_em, protocolo_numero`.
- `GET /api/duplicatas/fila`: `a` e `b` trazem também `fontes:[nome]`. Pares em que um dos estudos já foi mesclado não aparecem (nem contam como pendentes).
- `GET /api/triagem/fila?fase=FT`: lista só os ativos com decisão TA vigente `incluir`/`duvida`.
- PRISMA: na fase FT, `excluir` com motivo **EC7** (texto completo indisponível) conta como "não recuperado", não como exclusão por motivo. FT `duvida` conta como pendente. Invariantes extras: Σ motivos da triagem = excluídos na triagem; vínculos de duplicata ativos = estudos mesclados. `final_ok` também exige ≥ 1 registro identificado.
- `formato` da busca pode ser `bibtex`, `ris`, `csv`, `tsv` ou `wos_txt` (WoS texto marcado).
- Mesclagem automática: se só um dos estudos tem decisão, ele é mantido (para não órfãos da triagem); depois vale "mais campos preenchidos". Títulos normalizados com < 20 caracteres nunca são mesclados só pelo título (vão para a fila).
- CLI: `rsl serve` aceita `--host` e `--revisor`; `rsl restaurar` recusa sobrescrever um banco existente sem `--forcar` (o antigo vira `rsl.db.antes-restauracao`).
- `conteudo_json` do seed tem chaves extras: `string_scopus`, `justificativa_exclusoes_titulo`, `qualidade.pontuacao`, `qualidade.observacao`, `extracao[].exemplo`.
