---
spec_id: SPEC-2026-903
title: "Golden 03 — Ajuste de formatString de medidas (fast-track)"
status: DRAFT
methodology: dama-dmbok
execution_mode: stepped
ceremony: fast-track
deliverable_format: notebook
lgpd: false
owner: "Golden SPEC (eval)"
created_at: "2026-11-30"
---

# SPEC-2026-903 — Golden 03 — Ajuste de formatString de medidas (fast-track)

> SPEC v2.2 (`dama-dmbok`). `plan.json` é o contrato executável; sincronize com `python .agents/workflows/spec_cli.py sync`.

## 1. Intake, Escopo e *Clarification Gate*

### 1.1. Campos Obrigatórios de Entrada
- **Objetivo mensurável:** Todas as medidas de receita do modelo `vendas` com formatString `R$ #,0.00` e 0 blockers no pré-check.
- **Fonte e destino dos dados:** `src/data_products/analytics/pbip/vendas.SemanticModel` (existente) → mesmo artefato.
- **Granularidade esperada:** N/A — alteração de metadados semânticos.
- **Ambiente alvo:** `powerbi`
- **Restrições operacionais e de privacidade:** `execution_mode: stepped` | `lgpd: false` | `deliverable_format (DS/Analytics): notebook`

### 1.2. Escopo
- **Dentro do escopo (In-Scope):**
  - formatString das medidas de receita
- **Fora do escopo (Out-of-Scope):**
  - Qualquer alteração de fórmula DAX ou schema Gold

### 1.3. Registro do *Clarification Gate*
- **Rodadas de esclarecimento executadas:** `0`
- **Perguntas e respostas consolidadas:** Nenhuma.
- **Premissas explícitas acordadas:** Nenhuma.

---

## 2. Triagem Determinística (`standard` vs. `fast-track`)

### Bloco A — Requisitos para `fast-track`
- [x] `modifies_existing_artifact_only`: `true`
- [x] `no_odcs_contract_breaking_change`: `true`
- [x] `no_new_ml_model_or_gold_table`: `true`
- [x] `lgpd_disabled`: `true`
- [x] `within_size_limit`: `true`

### Bloco B — Gatilhos Obrigatórios de `standard`
- [ ] `creates_new_data_product`: `false`
- [ ] `changes_gold_schema_or_kpi_formula`: `false`
- [ ] `involves_statistical_modeling_or_ml`: `false`
- [ ] `lgpd_enabled`: `false`
- [ ] `crosses_multiple_domains`: `false`

- **Classificação final:** `fast-track`
- **Justificativa (`rationale`):** Só altera a formatação de medidas existentes no modelo .pbip, sem mudar fórmulas.

---

## 3. Grounding, Metadados e Referências (`knowledge-researcher`)

N/A — Fast-Track

---

## 4. Matriz de Proporcionalidade — Domínios Metodológicos (`dama-dmbok`)

| Domínio (`methodology_domains`) | Status | Fase(s) | Justificativa |
| :--- | :--- | :--- | :--- |
| **Data Governance** | `APPLICABLE` | P1 | Fast-track validado pela triagem booleana. |
| **Data Architecture** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Modeling & Design** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Storage & Operations** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Security** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Integration & Interoperability** | `N/A` | — | Fora do escopo desta demanda. |
| **Document & Content Management** | `N/A` | — | Fora do escopo desta demanda. |
| **Reference & Master Data** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Warehousing & BI** | `APPLICABLE` | P1 | Padronização de formatString no TMDL existente. |
| **Metadata Management** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Quality** | `APPLICABLE` | P1 | pbip_precheck.py sem blockers. |

---

## 5. Convenção de Entregáveis Analíticos (`.ipynb` Padrão vs. `.py`)

N/A — Demanda sem escopo DS/Analytics

---

## 6. Plano de Implementação Faseado (`phases[]` — `P1..PN`)

### 6.1. Mapa Geral de Fases (Stage-Gate)

| Fase | Nome | Especialista(s) | Formato Principal | `handles_personal_data` | `gate_mode` | Regressão Anterior | Checks Base (`base_checks`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1` | `Padronização de formatString das medidas` | `analytics-bi-engineer` | `pbip_tmdl` | `false` | `auto` | `false` | `pbip_precheck.py` |

---

### 6.2. Detalhamento — Fase `P1`: Padronização de formatString das medidas

- **Domínios metodológicos cobertos:** Data Warehousing & BI, Data Governance, Data Quality
- **Formato de entregável da fase:** `pbip_tmdl`
- **Manipula dados pessoais:** `false`
- **Portão de saída:** `auto`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `false`
- **Revisão do `governance-critic`:** `false`

#### Tarefas do Sub-DAG da Fase `P1`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-T1` | Aplicar formatString padrão nas medidas de receita | `analytics-bi-engineer` | tmdl-bulk-refactor | Data Warehousing & BI | `[]` | `src/data_products/analytics/pbip/vendas.SemanticModel/definition/tables/medidas.tmdl` | `uv run python .agents/skills/powerbi-pbip-semantic-ops/scripts/pbip_precheck.py --path src/data_products/analytics/pbip --output ops/telemetry/pbip_SPEC-2026-903.json` | pbip_precheck.py com 0 blockers e formatString aplicado. |

#### Fluxo de Validação Base da Fase `P1` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/powerbi-pbip-semantic-ops/scripts/pbip_precheck.py --path src/data_products/analytics/pbip --output ops/telemetry/pbip_SPEC-2026-903.json`

#### Cenários de Teste Sugeridos — Fase `P1` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |

---

## 7. Contratos de Dados (ODCS v3.x) e Linhagem

N/A — Sem alteração de contrato ODCS

---

## 8. Conformidade LGPD (Módulo Opcional — Condicional a `lgpd: true`)

> **Status do módulo nesta SPEC:** DESATIVADO (`lgpd: false`) — Seção N/A

---

## 9. Decisões Arquiteturais (ADRs)

Nenhuma decisão arquitetural nova.

---

## 10. Sincronização SSOT, Revisão Adversarial e *Spec Lock*

### 10.1. Pré-Checks Determinísticos Obrigatórios
- [ ] `python .agents/workflows/spec_cli.py sync --spec-id SPEC-2026-903 --check` retornou `exit code 0`.
- [ ] `python .agents/workflows/validate_plan.py specs/active/SPEC-2026-903/plan.json` retornou `exit code 0`.

### 10.2. Parecer do `governance-critic` *(pulado no `fast-track`)*
- **Veredito:** `PENDING` (Ciclo `0/2`)

### 10.3. Curadoria Humana e Congelamento (*Spec Lock*)
- **Cenários de teste aceitos:** Nenhum (execução apenas com base_checks)
- **Aprovação para `LOCKED`:** `[ ] Aprovado para início da Fase P1` — via `data_task_orchestrator.py approve`.
