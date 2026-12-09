# Especificação — Ferramenta de Apoio à Revisão Sistemática (RSL)

**Projeto de mestrado:** Detecção Explicável de Ameaças Zero-Day via Observabilidade Passiva
(extensão da metodologia Tricorder / TriAD para segurança cibernética) — ICMC/USP
**Orientador:** Prof. Dr. Paulo Sérgio Lopes de Souza
**Versão do documento:** 0.1 — 08/12/2026
**Guias metodológicos:** Kitchenham & Charters (2007) para RSL em Engenharia de Software; PRISMA 2020 para relato e diagrama de fluxo.

---

## Sumário

1. Objetivo e escopo
2. Visão geral do processo (fluxo PRISMA)
3. Protocolo da revisão (conteúdo já definido)
4. Requisitos funcionais por fase
5. Modelo de dados
6. Formatos de importação e exportação
7. Regras de deduplicação
8. Interface de triagem (UX)
9. Diagrama PRISMA 2020 e verificações de consistência
10. Concordância entre revisores
11. Priorização por aprendizado ativo (opcional)
12. Requisitos não funcionais
13. Arquitetura e stack sugeridas
14. Roadmap (MVP → v3)
15. Critérios de aceite
16. Pendências e decisões em aberto

---

## 1. Objetivo e escopo

### 1.1 Objetivo
Ferramenta local, open source, que conduza uma revisão sistemática de ponta a ponta com **rastreabilidade total**: toda contagem do diagrama PRISMA deve ser reproduzível a partir dos dados e do log de decisões.

### 1.2 Dentro do escopo
- Registro do protocolo (RQs, PICOC, strings, critérios), com versionamento.
- Registro de cada execução de busca por base (string exata, data, total, arquivo exportado).
- Importação de BibTeX, RIS e CSV (Scopus, IEEE Xplore, ACM DL, Web of Science).
- Deduplicação automática + revisão manual de duplicatas suspeitas.
- Triagem por título/resumo, com motivo de exclusão obrigatório.
- Elegibilidade por texto completo (anexar PDF, motivo de exclusão).
- Avaliação de qualidade (checklist com pontuação).
- Extração de dados (formulário configurável).
- Snowballing (backward/forward) como "outros métodos" no PRISMA.
- Geração do diagrama PRISMA 2020 e de relatórios/tabelas para a dissertação.
- Segundo revisor (opcional), com cálculo de Cohen's κ.

### 1.3 Fora do escopo
- Executar buscas automaticamente nas bases (as buscas são feitas manualmente nas interfaces oficiais; a ferramenta só registra e importa).
- Download automático de PDFs atrás de paywall.
- Escrita da dissertação.

---

## 2. Visão geral do processo (fluxo PRISMA)

```
PLANEJAMENTO
  Protocolo (RQs, PICOC, strings, critérios, checklist, formulário)
        │
IDENTIFICAÇÃO
  Busca nas bases ──► Importação (registro por base) ──► Deduplicação
  Snowballing (outros métodos) ─────────────────────────────┐
        │                                                    │
TRIAGEM                                                      │
  Título + resumo ──► incluído / excluído (motivo) / dúvida  │
        │                                                    │
ELEGIBILIDADE                                                │
  Recuperação do texto completo ──► leitura ──► incl./excl.  │
        │                                                    │
INCLUSÃO  ◄──────────────────────────────────────────────────┘
  Avaliação de qualidade ──► Extração de dados ──► Síntese ──► Relatório + PRISMA
```

---

## 3. Protocolo da revisão (conteúdo já definido)

> A ferramenta deve permitir cadastrar e versionar todo o conteúdo desta seção. Abaixo, o estado atual.

### 3.1 Questões de pesquisa

| ID | Questão |
|---|---|
| RQ1 | Que abordagens detectam ataques ou comportamento malicioso em hosts (máquinas, VMs, contêineres) usando telemetria de consumo de recursos (CPU, memória, I/O)? |
| RQ2 | Que técnicas de detecção são usadas (supervisionadas, não supervisionadas, one-class, aprendizado sobre comportamento benigno) e como são avaliadas (métricas, datasets, ataques)? |
| RQ3 | Que trabalhos explicam o alerta (xAI), apontando a métrica ou o recurso físico que desviou? |
| RQ4 | Quais limitações são relatadas: evasão, concept drift, overhead, dependência de plataforma (kernel, hardware, nuvem)? |

### 3.2 PICOC

| Elemento | Definição |
|---|---|
| População | Hosts, máquinas virtuais, contêineres, processos, servidores |
| Intervenção | Detecção de ataques/anomalias por telemetria de consumo de recursos |
| Comparação | EDR/XDR, eBPF, contadores de hardware (HPC/TDT), NDR (não entra na string) |
| Resultado (Outcome) | Taxa de detecção, falsos positivos, latência, overhead, explicabilidade |
| Contexto | Segurança; ameaças zero-day/desconhecidas |

### 3.3 Bases de dados

| Base | Status | Observação |
|---|---|---|
| Scopus | ✅ Executada | Base de calibração da string |
| IEEE Xplore | ⏳ Pendente | Tradução da string a fazer |
| ACM Digital Library | ⏳ Pendente | Tradução da string a fazer |
| Web of Science | ⏳ Pendente | Requer acesso CAFe |
| Google Scholar | — | Apenas snowballing |

### 3.4 String de busca — Scopus (final, validada)

**Data de execução:** 08/12/2026 **Resultados:** 596

```
TITLE-ABS-KEY ( ( "intrusion detection" OR "malware detection" OR "attack detection" OR "threat detection" OR "ransomware detection" OR "zero-day" OR "unknown attack*" OR "anomaly-based detection" ) AND ( ( resource* W/3 ( metric* OR profil* OR pattern* OR telemetry OR monitor* ) ) OR ( ( cpu OR memory OR "disk i/o" OR "system performance" ) W/3 ( usage OR utili?ation OR consumption OR metric* OR pattern* ) ) OR "host telemetry" OR "system telemetry" ) ) AND NOT TITLE ( manet OR "ad hoc" OR "sensor network*" OR wsn* OR "delay tolerant" OR vehicular OR "in-vehicle" OR "CAN bus" OR blockchain OR "block chain" OR "smart contract*" OR sdn OR "software-defined" OR routing OR "game theor*" OR iot OR "internet of things" OR iiot OR iomt OR 5g OR 6g OR "o-ran" OR mqtt OR "industrial control" OR "smart grid" OR "network intrusion" OR "network traffic" OR "smart city" OR overhead OR snort OR energy OR "resource-constrained" OR "string matching" OR "pattern matching" ) AND SUBJAREA ( COMP ) AND ( DOCTYPE ( ar ) OR DOCTYPE ( cp ) ) AND PUBYEAR > 2014 AND ( LANGUAGE ( english ) OR LANGUAGE ( portuguese ) )
```

**Histórico de calibração (registrar na ferramenta como versões da string):**

| Versão | Mudança principal | Resultados |
|---|---|---|
| v1 | Três blocos genéricos (detecção / recurso / host) | 13.281 |
| v2 | Bloco de segurança obrigatório, proximidade W/2, filtros | 2.453 |
| v3 | Exclusão por título de MANET/WSN/veicular/blockchain/SDN | 1.793 |
| v5 | Recurso como métrica/perfil/padrão (W/3); exclusão de IoT, overhead, energia | 604 |
| final | + `wsn*`, `"smart grid"`, `"block chain"` | 596 |

**Justificativas das exclusões por título (para o protocolo):** o escopo é telemetria de hosts de propósito geral; redes ad hoc/sensores, veículos, IoT embarcado, smart grid e controle industrial usam "consumo de recursos" no sentido de bateria/banda ou do custo do próprio detector, não como sinal de detecção.

### 3.5 Artigos de controle (validação da string)

Validação: **6/6 recuperados** no Scopus (teste com `AND TITLE(...)`).

| # | Referência | Ano |
|---|---|---|
| C1 | Diamantopoulos, Natsos, Symeonidis — *Towards Online Malware Detection Using Process Resource Utilization Metrics* (SANER) | 2026 |
| C2 | Aloseel, Al-Rubaye, Zolotas, Shaw — *Attack-Detection Architectural Framework Based on Anomalous Patterns of System Performance and Resource Utilization – Part II* (IEEE Access, 9) | 2021 |
| C3 | McDole, Abdelsalam, Gupta, Mittal — *Analyzing CNN Based Behavioural Malware Detection Techniques on Cloud IaaS* (LNCS 12403) | 2020 |
| C4 | Alagrash, Mohan, Gollapalli, Rrushi — *Machine learning and recognition of user tasks for malware detection* (IEEE TPS-ISA) | 2019 |
| C5 | Alagrash, Badih, Rrushi — *Malware Detection via Machine Learning and Recognition of Non Stationary Tasks* (IEEE DASC/PiCom/CBDCom/CyberSciTech) | 2020 |
| C6 | Beltran-Lopez, Gil Perez, Nespoli — *Towards robust and explainable ransomware detection and attribution with host telemetry datasets* (Cluster Computing, 29) | 2026 |

**Requisito:** a ferramenta deve permitir marcar registros como "controle" e reportar, por base, quantos controles foram recuperados (recall da string).

### 3.6 Critérios de inclusão (rascunho)

| ID | Critério |
|---|---|
| IC1 | Estudo primário que propõe ou avalia detecção de ataques, malware ou intrusões em hosts, VMs ou contêineres usando telemetria de consumo de recursos (CPU, memória, I/O, disco) como sinal de entrada principal. |
| IC2 | Apresenta avaliação empírica (experimento, estudo de caso ou simulação com dados). |
| IC3 | Publicado em periódico ou conferência com revisão por pares, 2015–2026, em inglês ou português. |

### 3.7 Critérios de exclusão (rascunho)

| ID | Critério |
|---|---|
| EC1 | "Consumo de recursos" refere-se apenas ao custo/overhead do próprio detector. |
| EC2 | Detecção baseada apenas em tráfego de rede (NIDS), sem telemetria do host. |
| EC3 | Domínio fora do escopo: redes ad hoc/sensores, veicular, IoT embarcado, smart grid, controle industrial. |
| EC4 | Plataforma móvel (Android/iOS). **⚠ decisão pendente com o orientador.** |
| EC5 | Sinal exclusivamente de contadores de hardware (HPC), canal lateral (EM/cache), introspecção de memória via hipervisor, syscalls ou grafos de proveniência → classificar como **trabalho relacionado**, não estudo primário. **⚠ decisão pendente.** |
| EC6 | Estudo secundário (revisão, survey) → não incluído, mas usado para snowballing. |
| EC7 | Texto completo indisponível. |
| EC8 | Pôster, resumo estendido ou artigo curto sem avaliação. |
| EC9 | Versão duplicada ou estendida de outro estudo incluído (manter a mais completa). |

**Requisito:** códigos de motivo (EC1…EC9) devem ser configuráveis; cada exclusão exige exatamente um motivo principal (o PRISMA reporta exclusões por motivo na fase de texto completo).

### 3.8 Checklist de qualidade (rascunho)

Pontuação por item: Sim = 1, Parcial = 0,5, Não = 0. Ponto de corte a definir (sugestão: ≥ 4 de 8).

| ID | Pergunta |
|---|---|
| QA1 | Os objetivos e o problema estão claramente definidos? |
| QA2 | A coleta de telemetria está descrita (métricas, granularidade, taxa de amostragem)? |
| QA3 | O comportamento benigno de referência (baseline) está descrito? |
| QA4 | Os ataques/malwares avaliados e o dataset estão descritos? |
| QA5 | São reportadas métricas incluindo falsos positivos (FPR, precisão, PR-AUC)? |
| QA6 | Há comparação com alguma linha de base ou trabalho anterior? |
| QA7 | O overhead ou a latência de detecção é reportado? |
| QA8 | Ameaças à validade/limitações são discutidas, e há dados ou código disponíveis? |

### 3.9 Formulário de extração (rascunho)

| Campo | Tipo | Valores / exemplo | RQ |
|---|---|---|---|
| Referência completa | texto | — | — |
| Ano, venue, tipo | texto/enum | periódico, conferência | — |
| Plataforma alvo | multi-enum | Linux, Windows, VM, contêiner, Kubernetes, nuvem IaaS | RQ1 |
| Granularidade | enum | processo, árvore de processos, host, VM, contêiner | RQ1 |
| Mecanismo de coleta | multi-enum | /proc ou psutil, perf, agente, eBPF, hipervisor, hardware | RQ1/RQ4 |
| Nível de invasividade | enum | passivo (contadores do SO) / agente / kernel / hardware / nuvem | RQ4 |
| Métricas usadas | multi-enum + texto | CPU, memória RSS, I/O ops, I/O bytes, disco, rede do host, threads | RQ1 |
| Intervalo de amostragem | número (s) | 0,1 | RQ1 |
| Janelamento | enum + texto | lote, janela deslizante (tamanho/passo), streaming | RQ2 |
| Paradigma de aprendizado | enum | supervisionado, semi, não supervisionado, one-class | RQ2 |
| Treino só com benigno? | sim/não | — | RQ2 |
| Algoritmos | multi-texto | Isolation Forest, LOF, OCSVM, autoencoder, CNN, LSTM | RQ2 |
| Tipos de ataque | multi-enum | ransomware, cryptojacking, fileless, LOTL, APT, DoS, rootkit, outro | RQ2 |
| Avaliação zero-day | enum | nenhuma / leave-one-attack-out / ataques não vistos | RQ2 |
| Dataset | texto + público? | ex.: RanSMAP | RQ2 |
| Métricas de avaliação | multi-enum | acurácia, TPR, FPR, F1, ROC-AUC, PR-AUC | RQ2 |
| Melhores resultados | texto | ex.: TPR 0,97 / FPR 0,02 | RQ2 |
| Latência de detecção | texto | — | RQ2/RQ4 |
| Explicabilidade | enum | nenhuma / global / local / por métrica (causa raiz) | RQ3 |
| Método de xAI | multi-texto | SHAP, LIME, atenção, regras | RQ3 |
| Evasão/adversarial considerada? | sim/não + texto | throttling, mimetismo | RQ4 |
| Concept drift considerado? | sim/não + texto | — | RQ4 |
| Overhead reportado | texto | % CPU, memória | RQ4 |
| Dependências de plataforma | texto | versão de kernel, CPU específica, nuvem | RQ4 |
| Código disponível? | sim/não + URL | — | QA8 |
| Limitações declaradas | texto | — | RQ4 |
| Notas do revisor | texto | — | — |

---

## 4. Requisitos funcionais por fase

### 4.1 Planejamento (protocolo)

| ID | Requisito | Prioridade |
|---|---|---|
| RF-P01 | Cadastrar título, objetivos, RQs, PICOC, bases, critérios IC/EC, checklist de qualidade e formulário de extração. | MVP |
| RF-P02 | Versionar o protocolo: toda alteração gera nova versão com data e justificativa; decisões guardam a versão vigente. | MVP |
| RF-P03 | Cadastrar strings por base, com histórico de versões (string, data, resultados, observação). | MVP |
| RF-P04 | Cadastrar artigos de controle (título, DOI) e calcular recall por base após a importação. | v2 |
| RF-P05 | Exportar o protocolo completo em Markdown/PDF para anexar à dissertação. | v2 |

### 4.2 Identificação (busca e importação)

| ID | Requisito | Prioridade |
|---|---|---|
| RF-I01 | Registrar cada execução de busca: base, string exata, data, total informado pela base, filtros aplicados. | MVP |
| RF-I02 | Importar arquivos BibTeX, RIS e CSV, associando cada registro à execução de busca de origem. | MVP |
| RF-I03 | Guardar o hash (SHA-256) do arquivo importado; impedir reimportação acidental do mesmo arquivo. | MVP |
| RF-I04 | Conferir o total importado contra o total informado pela base e alertar em caso de divergência. | MVP |
| RF-I05 | Preservar o registro bruto original (campos como vieram) além do registro normalizado. | MVP |
| RF-I06 | Importar registros vindos de snowballing, marcados como "outros métodos", com o estudo de origem e a direção (backward/forward). | v3 |

### 4.3 Deduplicação

| ID | Requisito | Prioridade |
|---|---|---|
| RF-D01 | Detectar duplicatas automaticamente (regras na Seção 7). | MVP |
| RF-D02 | Fila de duplicatas suspeitas (similaridade intermediária) para decisão manual, com comparação lado a lado. | MVP |
| RF-D03 | Mesclar duplicatas mantendo um registro canônico e os vínculos com todas as bases de origem. | MVP |
| RF-D04 | Desfazer mesclagem. | v2 |
| RF-D05 | Reportar a contagem de duplicatas removidas para o PRISMA. | MVP |

### 4.4 Triagem por título e resumo

| ID | Requisito | Prioridade |
|---|---|---|
| RF-T01 | Exibir um registro por vez: título, autores, ano, venue, palavras-chave e resumo. | MVP |
| RF-T02 | Decisões: Incluir, Excluir (com motivo obrigatório), Dúvida (vai para o texto completo). | MVP |
| RF-T03 | Atalhos de teclado para todas as ações (Seção 8). | MVP |
| RF-T04 | Destacar no resumo termos configuráveis (verde: termos de inclusão; vermelho: termos de exclusão). | MVP |
| RF-T05 | Nota livre por registro. | MVP |
| RF-T06 | Desfazer a última decisão; editar decisões anteriores (com registro no log). | MVP |
| RF-T07 | Barra de progresso e contadores por decisão e por motivo. | MVP |
| RF-T08 | Filtros: pendentes, incluídos, excluídos por motivo, dúvidas, por base, por ano. | v2 |
| RF-T09 | Modo segundo revisor cego (Seção 10). | v3 |
| RF-T10 | Ordenação por aprendizado ativo (Seção 11). | v3 (opcional) |

### 4.5 Elegibilidade (texto completo)

| ID | Requisito | Prioridade |
|---|---|---|
| RF-E01 | Lista de estudos para recuperação de texto completo com link do DOI. | v2 |
| RF-E02 | Anexar PDF (arquivo local) ou marcar "não recuperado" com motivo. | v2 |
| RF-E03 | Decisão final de elegibilidade com motivo de exclusão obrigatório. | v2 |
| RF-E04 | Visualizador de PDF lado a lado com o formulário. | v3 |

### 4.6 Avaliação de qualidade

| ID | Requisito | Prioridade |
|---|---|---|
| RF-Q01 | Preencher o checklist por estudo (Sim/Parcial/Não) com justificativa. | v2 |
| RF-Q02 | Calcular pontuação e aplicar o ponto de corte configurado. | v2 |
| RF-Q03 | Tabela consolidada de qualidade exportável. | v2 |

### 4.7 Extração de dados

| ID | Requisito | Prioridade |
|---|---|---|
| RF-X01 | Formulário configurável (texto, número, enum, multi-enum, sim/não, URL). | v2 |
| RF-X02 | Vincular cada campo a uma RQ. | v2 |
| RF-X03 | Exportar a matriz estudos × campos em CSV/XLSX. | v2 |
| RF-X04 | Tabelas e gráficos de síntese por RQ (contagens por categoria, ano, venue). | v3 |

### 4.8 Snowballing

| ID | Requisito | Prioridade |
|---|---|---|
| RF-S01 | Para cada estudo incluído, registrar candidatos backward (referências) e forward (citações). | v3 |
| RF-S02 | Candidatos passam pela mesma deduplicação e triagem. | v3 |
| RF-S03 | Iterações numeradas até não haver novos incluídos. | v3 |
| RF-S04 | Contagens alimentam o braço "outros métodos" do PRISMA. | v3 |

### 4.9 Relatórios

| ID | Requisito | Prioridade |
|---|---|---|
| RF-R01 | Diagrama PRISMA 2020 gerado a partir dos dados (SVG e PNG). | MVP |
| RF-R02 | Exportar os números em CSV no formato do app PRISMA2020 (Haddaway et al., 2022). | MVP |
| RF-R03 | Tabela de estudos incluídos (referência, ano, venue, qualidade). | v2 |
| RF-R04 | Exportar a lista de incluídos em BibTeX para o LaTeX da dissertação. | v2 |
| RF-R05 | Exportar o log completo de decisões (auditoria). | MVP |

---

## 5. Modelo de dados

```
review            (id, titulo, criado_em)
protocol_version  (id, review_id, numero, conteudo_json, justificativa, criado_em)
source            (id, nome)                          -- Scopus, IEEE, ACM, WoS, Snowballing
search_run        (id, source_id, string, executado_em, total_informado,
                   filtros, arquivo_nome, arquivo_sha256, protocol_version_id)
raw_record        (id, search_run_id, campos_brutos_json)
study             (id, titulo, titulo_normalizado, autores, ano, venue, doi,
                   resumo, palavras_chave, tipo, is_controle)
study_source      (study_id, raw_record_id)           -- 1 estudo ↔ N registros brutos
duplicate_link    (study_id_mantido, study_id_removido, metodo, decidido_em)
reason_code       (codigo, descricao, fase)           -- EC1..EC9
decision          (id, study_id, fase, revisor, decisao, reason_code, nota,
                   protocol_version_id, decidido_em)  -- fase: TA | FT
fulltext          (study_id, caminho_pdf, recuperado, motivo_nao_recuperado)
quality_item      (id, codigo, pergunta)
quality_answer    (study_id, quality_item_id, resposta, justificativa, revisor)
extraction_field  (id, nome, tipo, opcoes_json, rq)
extraction_value  (study_id, extraction_field_id, valor_json, revisor)
snowball_link     (study_origem_id, study_candidato_id, direcao, iteracao)
audit_log         (id, entidade, entidade_id, acao, antes_json, depois_json,
                   usuario, momento)
```

**Regras:**
- Nada é apagado fisicamente; exclusões são lógicas e registradas no `audit_log`.
- A decisão vigente de um estudo numa fase é a mais recente do revisor principal (ou a de consenso, se houver dois revisores).

---

## 6. Formatos de importação e exportação

### 6.1 Importação

| Base | Formato recomendado | Campos obrigatórios na exportação |
|---|---|---|
| Scopus | BibTeX ou CSV | título, autores, ano, fonte, DOI, resumo, palavras-chave, tipo de documento |
| IEEE Xplore | CSV ou BibTeX | idem |
| ACM DL | BibTeX | idem (o resumo pode exigir exportação "with abstract") |
| Web of Science | BibTeX ou "Plain text / Tab-delimited" | idem |

Bibliotecas sugeridas (Python): `bibtexparser`, `rispy`, `pandas`.

### 6.2 Exportação

| Artefato | Formato |
|---|---|
| Diagrama PRISMA | SVG, PNG |
| Números do PRISMA | CSV (compatível com PRISMA2020) |
| Decisões e log | CSV, JSON |
| Incluídos | BibTeX, CSV |
| Qualidade e extração | CSV, XLSX |
| Protocolo | Markdown |
| Backup completo | arquivo único (SQLite) + pasta de PDFs |

---

## 7. Regras de deduplicação

Ordem de aplicação:

1. **DOI igual** (após normalizar: minúsculas, sem `https://doi.org/`, sem espaços) → duplicata automática.
2. **Título normalizado igual** + mesmo ano (±1) → duplicata automática.
   Normalização: minúsculas, sem acentos, sem pontuação, espaços colapsados.
3. **Similaridade de título ≥ 0,95** (ex.: `rapidfuzz.token_set_ratio`) + mesmo primeiro autor (sobrenome) → duplicata automática.
4. **Similaridade entre 0,85 e 0,95** → fila de revisão manual.
5. Versões diferentes (ex.: conferência e periódico estendido) **não** são duplicatas: tratar com EC9 na elegibilidade.

Na mesclagem, manter o registro com mais campos preenchidos (preferência: o que tem resumo e DOI).

---

## 8. Interface de triagem (UX)

### 8.1 Layout
- Coluna principal: título (grande), autores · ano · venue, palavras-chave e resumo com termos destacados.
- Barra lateral: progresso (n/N), contadores por decisão e por motivo, nota do registro.
- Rodapé: botões de ação com os atalhos visíveis.

### 8.2 Atalhos de teclado

| Tecla | Ação |
|---|---|
| `I` | Incluir |
| `E` | Excluir (abre a seleção de motivo) |
| `1`–`9` | Motivo de exclusão EC1–EC9 |
| `D` | Dúvida |
| `N` | Focar na nota |
| `←` / `→` | Registro anterior / próximo |
| `U` | Desfazer última decisão |
| `/` | Buscar |

### 8.3 Termos destacados (configuráveis)
- **Inclusão (verde):** resource usage, resource utilization, CPU, memory, I/O, host, process, virtual machine, container, telemetry, anomaly, unsupervised, one-class, Isolation Forest, explainable, SHAP, ransomware, cryptojacking, fileless, zero-day.
- **Exclusão (vermelho):** network traffic, packet, flow, NetFlow, IoT, sensor, vehicular, overhead, energy consumption, lightweight IDS, resource-constrained, Android, permission.

### 8.4 Visual
- Tema claro/escuro, tipografia legível (resumo com 16–18 px, linha de 60–75 caracteres).
- Funcionar bem só com o teclado; nenhuma ação exige o mouse.

---

## 9. Diagrama PRISMA 2020 e verificações de consistência

### 9.1 Caixas do diagrama (calculadas automaticamente)

**Identificação**
- Registros identificados por base (Scopus *n*, IEEE *n*, ACM *n*, WoS *n*)
- Registros removidos antes da triagem: duplicatas *n*; marcados como inelegíveis por automação *n*; outros motivos *n*

**Triagem**
- Registros triados *n* → excluídos *n*
- Relatórios buscados para recuperação *n* → não recuperados *n*
- Relatórios avaliados para elegibilidade *n* → excluídos *n* (**por motivo**: EC1 *n*, EC2 *n*, …)

**Incluídos**
- Estudos incluídos na revisão *n*; relatórios dos estudos incluídos *n*

**Outros métodos (snowballing)** — mesmas caixas em paralelo.

### 9.2 Verificações de consistência (invariantes)

A ferramenta deve verificar e alertar se alguma igualdade falhar:

```
Σ identificados por base − duplicatas − outros removidos = triados
triados − excluídos na triagem                           = buscados para recuperação
buscados − não recuperados                               = avaliados para elegibilidade
avaliados − Σ excluídos por motivo                       = incluídos (bases)
incluídos (bases) + incluídos (outros métodos)           = total incluído
```

Nenhum estudo pode estar sem decisão na fase em que se encontra quando o diagrama for gerado como "final".

---

## 10. Concordância entre revisores (opcional)

- **Modo cego:** o segundo revisor não vê as decisões do primeiro.
- **Amostra:** permitir dupla triagem de 100% ou de uma amostra aleatória (ex.: 20%), com semente registrada.
- **Cohen's κ** por fase:

```
κ = (p_o − p_e) / (1 − p_e)
p_o = proporção de concordância observada
p_e = Σ_k (proporção do revisor A na classe k × proporção do revisor B na classe k)
```

- Interpretação (Landis & Koch): < 0,20 fraca; 0,21–0,40 razoável; 0,41–0,60 moderada; 0,61–0,80 substancial; > 0,80 quase perfeita.
- **Resolução de conflitos:** lista de divergências; decisão de consenso registrada separadamente, com nota.

---

## 11. Priorização por aprendizado ativo (opcional)

- Modelo simples e reprodutível: TF-IDF (título + resumo) + regressão logística, re-treinada a cada *k* decisões.
- Uso **apenas para ordenar a fila**; a política padrão é triar 100% dos registros.
- Se for usado critério de parada, ele precisa estar no protocolo (ex.: parar após *N* exclusões consecutivas, com *N* justificado), e o relatório deve informar quantos registros não foram lidos.
- Registrar a semente, o modelo e a ordem apresentada (reprodutibilidade).
- Alternativa pronta: importar/exportar compatível com o ASReview LAB.

---

## 12. Requisitos não funcionais

| ID | Requisito |
|---|---|
| RNF01 | **Local-first:** roda na máquina do pesquisador, sem depender de serviço externo; dados ficam numa pasta do projeto. |
| RNF02 | **Reprodutibilidade:** qualquer número do PRISMA pode ser recalculado a partir do banco e do log. |
| RNF03 | **Auditabilidade:** toda decisão tem data, revisor e versão do protocolo; nada é apagado fisicamente. |
| RNF04 | **Portabilidade:** Linux, Windows e macOS. |
| RNF05 | **Desempenho:** triagem fluida com até 10.000 registros (próximo registro em < 100 ms). |
| RNF06 | **Backup:** exportação completa em um clique; o banco é um arquivo único versionável. |
| RNF07 | **Open source:** licença MIT ou Apache-2.0; README com instalação em um comando. |
| RNF08 | **Testes:** testes automatizados para importação, deduplicação e invariantes do PRISMA. |
| RNF09 | **Privacidade:** nenhuma telemetria; nenhum dado sai da máquina. |
| RNF10 | **Acessibilidade:** navegação completa por teclado; contraste AA. |

---

## 13. Arquitetura e stack sugeridas

Opção alinhada à stack que você já conhece da TriAD (Python + Flask + SQLite + front-end web):

```
┌────────────────────────────── Navegador (localhost) ─────────────────────────────┐
│  UI web: Protocolo · Buscas · Duplicatas · Triagem · Texto completo ·             │
│          Qualidade · Extração · PRISMA · Relatórios                               │
└───────────────────────────────▲───────────────────────────────────────────────────┘
                                │ HTTP/JSON
┌───────────────────────────────┴───────────────────────────────────────────────────┐
│  Back-end Python (FastAPI ou Flask)                                               │
│  importers/ (bibtex, ris, csv por base) · dedup/ (rapidfuzz) · prisma/ (contagem, │
│  invariantes, SVG) · kappa/ · active_learning/ (scikit-learn, opcional) · export/ │
└───────────────────────────────▲───────────────────────────────────────────────────┘
                                │ SQLAlchemy
                    ┌───────────┴───────────┐
                    │  SQLite (rsl.db)      │   + pasta pdfs/
                    └───────────────────────┘
```

- **Back-end:** Python 3.11+, FastAPI (ou Flask), SQLAlchemy, `bibtexparser`, `rispy`, `pandas`, `rapidfuzz`, `scikit-learn` (opcional).
- **Front-end:** SPA leve (Svelte, Vue ou React) ou páginas server-side com HTMX; priorizar a tela de triagem.
- **Diagrama PRISMA:** SVG gerado no back-end a partir de um template (sem dependência de R).
- **Distribuição:** `pipx install` ou um `docker compose up`.

Estrutura de pastas sugerida:

```
rsl-tool/
├── backend/
│   ├── app.py
│   ├── models.py
│   ├── importers/   (scopus.py, ieee.py, acm.py, wos.py, bibtex.py, ris.py)
│   ├── dedup.py
│   ├── prisma.py
│   ├── kappa.py
│   ├── active_learning.py
│   └── export.py
├── frontend/
├── tests/
├── data/            (rsl.db, pdfs/, imports/)
└── README.md
```

---

## 14. Roadmap

| Fase | Entregas | Permite |
|---|---|---|
| **MVP** | Protocolo + strings versionadas; registro de buscas; importação BibTeX/CSV do Scopus; deduplicação; triagem por título/resumo com atalhos e motivos; PRISMA (identificação + triagem) com invariantes; exportação do log. | Começar a triar os 596 do Scopus. |
| **v2** | Importadores IEEE/ACM/WoS; recall dos artigos de controle por base; texto completo + motivos; checklist de qualidade; formulário de extração; exportação de incluídos em BibTeX; PRISMA completo. | Fechar a revisão nas 4 bases. |
| **v3** | Snowballing; segundo revisor + κ; aprendizado ativo opcional; gráficos de síntese por RQ; visualizador de PDF. | Revisão com rigor máximo e capítulo de resultados. |

---

## 15. Critérios de aceite

| # | Critério |
|---|---|
| CA1 | Importar o BibTeX dos 596 resultados do Scopus resulta em 596 registros associados à busca de 08/12/2026. |
| CA2 | Reimportar o mesmo arquivo é bloqueado (hash igual). |
| CA3 | Os 6 artigos de controle são marcados e aparecem como recuperados no relatório de recall. |
| CA4 | Importar Scopus + IEEE com sobreposição gera duplicatas detectadas por DOI e por título, e a contagem entra no PRISMA. |
| CA5 | É impossível excluir um registro na triagem sem motivo. |
| CA6 | O diagrama PRISMA gerado passa em todas as invariantes da Seção 9.2. |
| CA7 | Desfazer e editar decisões gera entradas no `audit_log` e atualiza as contagens. |
| CA8 | A triagem completa pode ser feita só com o teclado. |
| CA9 | A exportação completa, restaurada em outra máquina, reproduz os mesmos números do PRISMA. |

---

## 16. Pendências e decisões em aberto

| # | Pendência | Responsável |
|---|---|---|
| P1 | Confirmar com o orientador: revisão sistemática completa ou mapeamento sistemático. | Você + orientador |
| P2 | Decidir EC4 (Android/mobile) e EC5 (HPC, canal lateral, hipervisor, syscalls, proveniência). | Você + orientador |
| P3 | Traduzir e executar a string em IEEE Xplore, ACM DL e Web of Science; registrar data, total e recall dos controles. | Você (+ apoio do Claude) |
| P4 | Exportar os 596 do Scopus em BibTeX com resumo. | Você |
| P5 | Definir ponto de corte da qualidade e se haverá segundo revisor (e em que amostra). | Você + orientador |
| P6 | Decidir: ferramenta própria (este documento) ou Parsifal/ASReview com esta especificação como checklist. | Você |
| P7 | Verificar se o grupo (Maria Luiza, Thiago) usou StArt ou Parsifal, para manter o padrão do laboratório. | Você |

---

## Referências metodológicas

- Kitchenham, B.; Charters, S. *Guidelines for performing Systematic Literature Reviews in Software Engineering*. EBSE Technical Report, 2007.
- Page, M. J. et al. *The PRISMA 2020 statement: an updated guideline for reporting systematic reviews*. BMJ, 372:n71, 2021.
- Haddaway, N. R.; Page, M. J.; Pritchard, C. C.; McGuinness, L. A. *PRISMA2020: An R package and Shiny app for producing PRISMA 2020-compliant flow diagrams*. Campbell Systematic Reviews, 18, e1230, 2022.
- van de Schoot, R. et al. *An open source machine learning framework for efficient and transparent systematic reviews*. Nature Machine Intelligence, 3, 125–133, 2021.
- Wohlin, C. *Guidelines for snowballing in systematic literature studies*. EASE, 2014.
- Landis, J. R.; Koch, G. G. *The measurement of observer agreement for categorical data*. Biometrics, 33(1), 159–174, 1977.
