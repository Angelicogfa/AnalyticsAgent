---
spec_id: SPEC-2026-001
title: "Predição de Churn B2B com Feature Store Cross-Cloud (AWS → Fabric)"
status: DRAFT
methodology: dama-dmbok
execution_mode: stepped
ceremony: standard
deliverable_format: notebook
lgpd: true
owner: "Squad Churn B2B (exemplo)"
created_at: "2026-11-30"
---

# SPEC-2026-001 — Predição de Churn B2B com Feature Store Cross-Cloud (AWS → Fabric)

> SPEC v2.2 (`dama-dmbok`). `plan.json` é o contrato executável; sincronize com `python .agents/workflows/spec_cli.py sync`.

## 1. Intake, Escopo e *Clarification Gate*

### 1.1. Campos Obrigatórios de Entrada
- **Objetivo mensurável:** Estimar a probabilidade de churn em 60 dias para clientes B2B ativos, com PR-AUC e Brier Score superiores ao baseline logístico em validação Out-of-Time.
- **Fonte e destino dos dados:** AWS S3/Iceberg `silver/product_usage_iceberg` (Glue) + Fabric `lakehouse_finance.silver_contracts` → `gold_churn_features` e `gold_churn_scores` (Direct Lake).
- **Granularidade esperada:** 1 linha por `customer_id` × `dt_corte` mensal; janela de observação `[t-90, t]`, performance `(t, t+60]`.
- **Ambiente alvo:** `fabric + aws + powerbi`
- **Restrições operacionais e de privacidade:** `execution_mode: stepped` | `lgpd: true` | `deliverable_format (DS/Analytics): notebook`

### 1.2. Escopo
- **Dentro do escopo (In-Scope):**
  - Feature table e escores Gold de churn
  - Notebook de modelagem com validação OOT e calibração
  - Reconciliação Gold vs. Silver para Direct Lake
- **Fora do escopo (Out-of-Scope):**
  - Serving online/API (fase futura do mlops-engineer)
  - Alteração de contratos de faturamento existentes

### 1.3. Registro do *Clarification Gate*
- **Rodadas de esclarecimento executadas:** `1`
- **Perguntas e respostas consolidadas:**
  1. Base legal LGPD para uso de cnpj/e-mail? → Legítimo interesse (Art. 7º, IX), confirmado pelo DPO.
- **Premissas explícitas acordadas:**
  - Janela de observação de 90 dias e performance de 60 dias (t, t+60].
  - Base legal LGPD: legítimo interesse (Art. 7º, IX) — confirmada pelo DPO no Clarification Gate.

---

## 2. Triagem Determinística (`standard` vs. `fast-track`)

### Bloco A — Requisitos para `fast-track`
- [ ] `modifies_existing_artifact_only`: `false`
- [x] `no_odcs_contract_breaking_change`: `true`
- [ ] `no_new_ml_model_or_gold_table`: `false`
- [ ] `lgpd_disabled`: `false`
- [ ] `within_size_limit`: `false`

### Bloco B — Gatilhos Obrigatórios de `standard`
- [x] `creates_new_data_product`: `true`
- [x] `changes_gold_schema_or_kpi_formula`: `true`
- [x] `involves_statistical_modeling_or_ml`: `true`
- [x] `lgpd_enabled`: `true`
- [x] `crosses_multiple_domains`: `true`

- **Classificação final:** `standard`
- **Justificativa (`rationale`):** Novo produto de dados (feature table + escores Gold) com modelo preditivo, PII (cnpj/e-mail) e três domínios.

---

## 3. Grounding, Metadados e Referências (`knowledge-researcher`)

- **Artefato de pesquisa:** `specs/active/SPEC-2026-001/research_notes.md`

| Referência | Artefato / Fonte | Premissa ou Restrição Extraída |
| :--- | :--- | :--- |
| `KB-001` | `knowledge/data-science/KB-001-exemplo-dinamica-ciencia-de-dados.md` | Diagnóstico antes da modelagem e validação OOT. |
| `SPEC-000` | `specs/internal/SPEC-000-mcp-fabric-aws-runtime.md` | Python 3.11/3.12 e TLS corporativo para Fabric/AWS. |

---

## 4. Matriz de Proporcionalidade — Domínios Metodológicos (`dama-dmbok`)

| Domínio (`methodology_domains`) | Status | Fase(s) | Justificativa |
| :--- | :--- | :--- | :--- |
| **Data Governance** | `APPLICABLE` | P3 | Spec Lock, gates por fase e governance-critic. |
| **Data Architecture** | `APPLICABLE` | P1 | Shortcut OneLake → S3 e fronteiras AWS/Fabric em P1. |
| **Data Modeling & Design** | `APPLICABLE` | P1 | Contratos ODCS v3 de silver_usage_monthly e gold_churn_features. |
| **Data Storage & Operations** | `APPLICABLE` | P1 | Pipelines Medallion idempotentes (P1). |
| **Data Security** | `APPLICABLE` | P1 | security_gate.py + módulo LGPD (pseudonimização de cnpj/e-mail). |
| **Data Integration & Interoperability** | `APPLICABLE` | P1 | Ingestão AWS Glue/Iceberg via OneLake Shortcut. |
| **Document & Content Management** | `APPLICABLE` | P2 | research_notes.md e notebook narrativo (P2). |
| **Reference & Master Data** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Warehousing & BI** | `APPLICABLE` | P3 | Escores Gold reconciliados para Direct Lake (P3). |
| **Metadata Management** | `APPLICABLE` | P2 | Linhagem Bronze→Gold e citações KB-NNN. |
| **Data Quality** | `APPLICABLE` | P2 | validate_odcs, check_leakage, verify_notebook e reconciliação. |

---

## 5. Convenção de Entregáveis Analíticos (`.ipynb` Padrão vs. `.py`)

- **Formato padrão:** `notebook`; por fase: `P1`=`sql_pipeline`, `P2`=`notebook`, `P3`=`pbip_tmdl`
- **Contrato de métricas:** `outputs/SPEC-2026-001/<Pn>_metrics.json`
- **Validação:** `verify_notebook.py --fresh-kernel --timeout 300` (`ANALYTICS_TEST_MODE=1`) para `.ipynb`; `pytest` para `.py`; `check_leakage.py` em ambos.

---

## 6. Plano de Implementação Faseado (`phases[]` — `P1..PN`)

### 6.1. Mapa Geral de Fases (Stage-Gate)

| Fase | Nome | Especialista(s) | Formato Principal | `handles_personal_data` | `gate_mode` | Regressão Anterior | Checks Base (`base_checks`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1` | `Ingestão cross-cloud e feature table` | `data-engineer` | `sql_pipeline` | `true` | `human_checkpoint` | `false` | `validate_odcs.py` |
| `P2` | `Modelagem de churn com validação OOT` | `data-scientist` | `notebook` | `true` | `human_checkpoint` | `true` | `check_leakage.py / scan_pii_outputs.py` |
| `P3` | `Publicação Gold e reconciliação Direct Lake` | `analytics-bi-engineer` | `pbip_tmdl` | `false` | `human_checkpoint` | `true` | `pbip_precheck.py` |

---

### 6.2. Detalhamento — Fase `P1`: Ingestão cross-cloud e feature table

- **Domínios metodológicos cobertos:** Data Architecture, Data Integration & Interoperability, Data Modeling & Design, Data Storage & Operations, Data Security
- **Formato de entregável da fase:** `sql_pipeline`
- **Manipula dados pessoais:** `true`
- **Portão de saída:** `human_checkpoint`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `false`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P1`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-T1` | Contrato ODCS e ingestão de uso mensal via Shortcut | `data-engineer` | ingestion-contracts, odcs-contract-validator | Data Integration & Interoperability | `[]` | `contracts/churn-silver_usage_monthly.odcs.yaml`<br>`src/data_products/engineering/churn/usage_monthly.py` | `uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/churn-silver_usage_monthly.odcs.yaml --check-pii` | Contrato ODCS válido com --check-pii e pipeline idempotente. |
| `P1-T2` | Feature table gold_churn_features pseudonimizada | `data-engineer` | medallion-pipeline-scaffolder | Data Modeling & Design | `["P1-T1"]` | `contracts/churn-gold_churn_features.odcs.yaml`<br>`src/data_products/engineering/churn/features.py` | `uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/churn-gold_churn_features.odcs.yaml --check-pii` | Features até dt_corte e cnpj/e-mail removidos ou hasheados antes da Silver. |

#### Fluxo de Validação Base da Fase `P1` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/churn-gold_churn_features.odcs.yaml --check-pii`
- [ ] `uv run pytest tests/unit -q`

#### Cenários de Teste Sugeridos — Fase `P1` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P1-01` | `suggested` | `contract_and_pii` | Contrato gold_churn_features publicado | validate_odcs.py --check-pii é executado | Nenhuma coluna pessoal classificada como public/internal | `tests/specs/SPEC-2026-001/phase_p1/test_churn_contracts.py::test_no_pii_exposed` |
| `TS-P1-02` | `suggested` | `data_invariant` | Reprocessamento do mesmo dt_ref | O pipeline roda duas vezes | Contagem de linhas idêntica (idempotência) | — |

---

### 6.3. Detalhamento — Fase `P2`: Modelagem de churn com validação OOT

- **Domínios metodológicos cobertos:** Document & Content Management, Data Quality, Metadata Management
- **Formato de entregável da fase:** `notebook`
- **Manipula dados pessoais:** `true`
- **Portão de saída:** `human_checkpoint`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `true`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P2`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P2-T1` | Notebook de diagnóstico, modelagem e calibração | `data-scientist` | eda-diagnostics, feature-engineering, oot-calibration-validation | Data Quality | `["P1-T2"]` | `notebooks/SPEC-2026-001/P2_churn_model.ipynb`<br>`outputs/SPEC-2026-001/P2_metrics.json` | `uv run python .agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py --fresh-kernel --timeout 300 notebooks/SPEC-2026-001/P2_churn_model.ipynb` | Notebook aprovado em kernel limpo, PR-AUC e Brier exportados em metrics.json. |

#### Fluxo de Validação Base da Fase `P2` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py notebooks/SPEC-2026-001/P2_churn_model.ipynb`
- [ ] `uv run python .agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py outputs/SPEC-2026-001`

#### Cenários de Teste Sugeridos — Fase `P2` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P2-01` | `suggested` | `statistical_oot` | Split OOT por dt_corte | O notebook gera P2_metrics.json | Brier do candidato <= Brier do baseline logístico | — |

---

### 6.4. Detalhamento — Fase `P3`: Publicação Gold e reconciliação Direct Lake

- **Domínios metodológicos cobertos:** Data Warehousing & BI, Data Governance
- **Formato de entregável da fase:** `pbip_tmdl`
- **Manipula dados pessoais:** `false`
- **Portão de saída:** `human_checkpoint`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `true`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P3`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P3-T1` | Escores Gold e reconciliação contra Silver | `analytics-bi-engineer` | kpi-reconciliation, powerbi-pbip-semantic-ops | Data Warehousing & BI | `["P2-T1"]` | `src/data_products/analytics/churn/reconcile_scores.py` | `uv run pytest tests/unit -q -k churn` | Totais de clientes ativos Gold = Silver (tolerância 0%). |

#### Fluxo de Validação Base da Fase `P3` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/powerbi-pbip-semantic-ops/scripts/pbip_precheck.py --path src/data_products/analytics/pbip --output ops/telemetry/pbip_SPEC-2026-001.json`

#### Cenários de Teste Sugeridos — Fase `P3` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |

---

## 7. Contratos de Dados (ODCS v3.x) e Linhagem

| Contrato | Ação | Camada | Quebra Compatibilidade? | Validação |
| :--- | :--- | :--- | :--- | :--- |
| `contracts/churn-silver_usage_monthly.odcs.yaml` | `CREATE` | `Silver` | `Não` | `validate_odcs.py --check-pii` |
| `contracts/churn-gold_churn_features.odcs.yaml` | `CREATE` | `Gold` | `Não` | `validate_odcs.py --check-pii` |

---

## 8. Conformidade LGPD (Módulo Opcional — Condicional a `lgpd: true`)

> **Status do módulo nesta SPEC:** ATIVADO (`lgpd: true`)

- **Finalidade específica do tratamento:** Priorizar ações de retenção de clientes B2B.
- **Base legal (Lei nº 13.709/2018):** Legítimo interesse (Art. 7º, IX), com teste de balanceamento registrado.
- **Classificação de dados (Art. 5º):**
  - Dados pessoais identificados: `cnpj`, `email_contato`
  - Dados pessoais sensíveis identificados: Nenhum
- **Política de minimização e mascaramento:** `email_contato` descartado na Bronze; `cnpj` pseudonimizado (SHA-256 com sal em Key Vault) antes da Silver.
- **Salvaguarda de modo `auto`:** fases com `handles_personal_data: true` usam `human_checkpoint` e/ou `scan_pii_outputs.py` (verificado por `validate_plan.py`, R8).
- **Retenção e expurgo:** 24 meses para features; escores substituídos mensalmente.
- **Garantia de higiene de saída:** nenhum dado pessoal em texto claro em logs, outputs de `.ipynb`, `metrics.json`, fixtures ou commits.

---

## 9. Decisões Arquiteturais (ADRs)

| ID | Decisão | Justificativa | Alternativas Rejeitadas |
| :--- | :--- | :--- | :--- |
| `ADR-001` | P2 em Jupyter Notebook (.ipynb) e produtização posterior pelo mlops-engineer | Auditabilidade narrativa da modelagem com execução determinística em kernel limpo. | Script .py direto em src/; Notebook sem verificação |
| `ADR-002` | OneLake Shortcut para S3 em vez de cópia Bronze AWS → Azure | Evita duplicação e mantém fonte única da camada Silver na AWS. | Data Pipeline de cópia bruta |

---

## 10. Sincronização SSOT, Revisão Adversarial e *Spec Lock*

### 10.1. Pré-Checks Determinísticos Obrigatórios
- [ ] `python .agents/workflows/spec_cli.py sync --spec-id SPEC-2026-001 --check` retornou `exit code 0`.
- [ ] `python .agents/workflows/validate_plan.py specs/active/SPEC-2026-001/plan.json` retornou `exit code 0`.

### 10.2. Parecer do `governance-critic`
- **Veredito:** `PENDING` (Ciclo `0/2`)

### 10.3. Curadoria Humana e Congelamento (*Spec Lock*)
- **Cenários de teste aceitos:** Nenhum (execução apenas com base_checks)
- **Aprovação para `LOCKED`:** `[ ] Aprovado para início da Fase P1` — via `data_task_orchestrator.py approve`.
