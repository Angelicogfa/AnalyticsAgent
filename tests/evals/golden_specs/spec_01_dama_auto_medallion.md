---
spec_id: SPEC-2026-901
title: "Golden 01 — Pipeline Medallion de pedidos em modo auto"
status: DRAFT
methodology: dama-dmbok
execution_mode: auto
ceremony: standard
deliverable_format: notebook
lgpd: false
owner: "Golden SPEC (eval)"
created_at: "2026-11-30"
---

# SPEC-2026-901 — Golden 01 — Pipeline Medallion de pedidos em modo auto

> SPEC v2.2 (`dama-dmbok`). `plan.json` é o contrato executável; sincronize com `python .agents/workflows/spec_cli.py sync`.

## 1. Intake, Escopo e *Clarification Gate*

### 1.1. Campos Obrigatórios de Entrada
- **Objetivo mensurável:** Publicar `gold.fct_orders` diária sem duplicidade de `order_id` e com contrato ODCS válido.
- **Fonte e destino dos dados:** S3 `raw/orders/` → Bronze → Silver → `gold.fct_orders`.
- **Granularidade esperada:** 1 linha por `order_id`; partição `dt_ref` diária.
- **Ambiente alvo:** `aws`
- **Restrições operacionais e de privacidade:** `execution_mode: auto` | `lgpd: false` | `deliverable_format (DS/Analytics): notebook`

### 1.2. Escopo
- **Dentro do escopo (In-Scope):**
  - Bronze/Silver/Gold de pedidos
  - Contrato ODCS da Gold
- **Fora do escopo (Out-of-Scope):**
  - Dashboards de pedidos

### 1.3. Registro do *Clarification Gate*
- **Rodadas de esclarecimento executadas:** `0`
- **Perguntas e respostas consolidadas:** Nenhuma.
- **Premissas explícitas acordadas:**
  - Origem em S3 particionada por dt_ref.

---

## 2. Triagem Determinística (`standard` vs. `fast-track`)

### Bloco A — Requisitos para `fast-track`
- [ ] `modifies_existing_artifact_only`: `false`
- [x] `no_odcs_contract_breaking_change`: `true`
- [ ] `no_new_ml_model_or_gold_table`: `false`
- [x] `lgpd_disabled`: `true`
- [ ] `within_size_limit`: `false`

### Bloco B — Gatilhos Obrigatórios de `standard`
- [x] `creates_new_data_product`: `true`
- [x] `changes_gold_schema_or_kpi_formula`: `true`
- [ ] `involves_statistical_modeling_or_ml`: `false`
- [ ] `lgpd_enabled`: `false`
- [ ] `crosses_multiple_domains`: `false`

- **Classificação final:** `standard`
- **Justificativa (`rationale`):** Cria novo pipeline Bronze→Silver→Gold e nova tabela Gold de pedidos.

---

## 3. Grounding, Metadados e Referências (`knowledge-researcher`)

- **Artefato de pesquisa:** `specs/active/SPEC-2026-901/research_notes.md`

| Referência | Artefato / Fonte | Premissa ou Restrição Extraída |
| :--- | :--- | :--- |
| `ODCS-REF` | `contracts/templates/data-contract.odcs.yaml` | Template ODCS v3. |

---

## 4. Matriz de Proporcionalidade — Domínios Metodológicos (`dama-dmbok`)

| Domínio (`methodology_domains`) | Status | Fase(s) | Justificativa |
| :--- | :--- | :--- | :--- |
| **Data Governance** | `APPLICABLE` | P2 | Gates automáticos com revisão do governance-critic em cada fase. |
| **Data Architecture** | `APPLICABLE` | P1 | Fronteiras Bronze/Silver/Gold (P1). |
| **Data Modeling & Design** | `APPLICABLE` | P2 | Contrato ODCS da Gold (P2). |
| **Data Storage & Operations** | `APPLICABLE` | P1 | Medallion idempotente. |
| **Data Security** | `APPLICABLE` | P1 | security_gate.py (modo auto com HITL para produção). |
| **Data Integration & Interoperability** | `APPLICABLE` | P1 | Ingestão incremental (P1). |
| **Document & Content Management** | `N/A` | — | Fora do escopo desta demanda. |
| **Reference & Master Data** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Warehousing & BI** | `N/A` | — | Fora do escopo desta demanda. |
| **Metadata Management** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Quality** | `APPLICABLE` | P2 | validate_odcs + pytest. |

---

## 5. Convenção de Entregáveis Analíticos (`.ipynb` Padrão vs. `.py`)

N/A — Demanda sem escopo DS/Analytics

---

## 6. Plano de Implementação Faseado (`phases[]` — `P1..PN`)

### 6.1. Mapa Geral de Fases (Stage-Gate)

| Fase | Nome | Especialista(s) | Formato Principal | `handles_personal_data` | `gate_mode` | Regressão Anterior | Checks Base (`base_checks`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1` | `Bronze e Silver de pedidos` | `data-engineer` | `sql_pipeline` | `false` | `auto` | `false` | `uv` |
| `P2` | `Gold de pedidos com contrato` | `data-engineer` | `sql_pipeline` | `false` | `auto` | `true` | `validate_odcs.py` |

---

### 6.2. Detalhamento — Fase `P1`: Bronze e Silver de pedidos

- **Domínios metodológicos cobertos:** Data Architecture, Data Integration & Interoperability, Data Storage & Operations, Data Security
- **Formato de entregável da fase:** `sql_pipeline`
- **Manipula dados pessoais:** `false`
- **Portão de saída:** `auto`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `false`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P1`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-T1` | Ingestão incremental Bronze de pedidos | `data-engineer` | ingestion-contracts | Data Integration & Interoperability | `[]` | `src/data_products/engineering/orders/bronze.py` | `uv run pytest tests/unit -q -k orders_bronze` | Ingestão incremental por dt_ref sem duplicidades. |
| `P1-T2` | Silver deduplicada e tipada | `data-engineer` | medallion-pipeline-scaffolder | Data Storage & Operations | `["P1-T1"]` | `src/data_products/engineering/orders/silver.py` | `uv run pytest tests/unit -q -k orders_silver` | MERGE idempotente e tipos conforme contrato. |

#### Fluxo de Validação Base da Fase `P1` (`validation_flow.base_checks`)
- [ ] `uv run pytest tests/unit -q`

#### Cenários de Teste Sugeridos — Fase `P1` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P1-01` | `accepted` | `data_invariant` | Dois carregamentos do mesmo dt_ref | A Silver é reprocessada | Nenhuma chave order_id duplicada | `tests/specs/SPEC-2026-901/phase_p1/test_orders_silver.py::test_no_duplicate_keys` |

---

### 6.3. Detalhamento — Fase `P2`: Gold de pedidos com contrato

- **Domínios metodológicos cobertos:** Data Modeling & Design, Data Quality, Data Governance
- **Formato de entregável da fase:** `sql_pipeline`
- **Manipula dados pessoais:** `false`
- **Portão de saída:** `auto`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `true`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P2`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P2-T1` | Tabela Gold fct_orders e contrato ODCS | `data-engineer` | odcs-contract-validator | Data Modeling & Design | `["P1-T2"]` | `contracts/orders-gold_fct_orders.odcs.yaml`<br>`src/data_products/engineering/orders/gold.py` | `uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/orders-gold_fct_orders.odcs.yaml` | Contrato ODCS sem blockers e Gold particionada por dt_ref. |

#### Fluxo de Validação Base da Fase `P2` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/orders-gold_fct_orders.odcs.yaml`
- [ ] `uv run pytest tests/unit -q`

#### Cenários de Teste Sugeridos — Fase `P2` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P2-01` | `suggested` | `semantic_reconciliation` | Gold e Silver do mesmo dt_ref | Totais de controle são comparados | Divergência de valor total = 0% | — |

---

## 7. Contratos de Dados (ODCS v3.x) e Linhagem

| Contrato | Ação | Camada | Quebra Compatibilidade? | Validação |
| :--- | :--- | :--- | :--- | :--- |
| `contracts/orders-gold_fct_orders.odcs.yaml` | `CREATE` | `Gold` | `Não` | `validate_odcs.py` |

---

## 8. Conformidade LGPD (Módulo Opcional — Condicional a `lgpd: true`)

> **Status do módulo nesta SPEC:** DESATIVADO (`lgpd: false`) — Seção N/A

---

## 9. Decisões Arquiteturais (ADRs)

Nenhuma decisão arquitetural nova.

---

## 10. Sincronização SSOT, Revisão Adversarial e *Spec Lock*

### 10.1. Pré-Checks Determinísticos Obrigatórios
- [ ] `python .agents/workflows/spec_cli.py sync --spec-id SPEC-2026-901 --check` retornou `exit code 0`.
- [ ] `python .agents/workflows/validate_plan.py specs/active/SPEC-2026-901/plan.json` retornou `exit code 0`.

### 10.2. Parecer do `governance-critic`
- **Veredito:** `PENDING` (Ciclo `0/2`)

### 10.3. Curadoria Humana e Congelamento (*Spec Lock*)
- **Cenários de teste aceitos:** TS-P1-01
- **Aprovação para `LOCKED`:** `[ ] Aprovado para início da Fase P1` — via `data_task_orchestrator.py approve`.
