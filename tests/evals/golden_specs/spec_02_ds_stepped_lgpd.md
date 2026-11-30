---
spec_id: SPEC-2026-902
title: "Golden 02 — Propensão de inadimplência com LGPD (stepped)"
status: DRAFT
methodology: dama-dmbok
execution_mode: stepped
ceremony: standard
deliverable_format: notebook
lgpd: true
owner: "Golden SPEC (eval)"
created_at: "2026-11-30"
---

# SPEC-2026-902 — Golden 02 — Propensão de inadimplência com LGPD (stepped)

> SPEC v2.2 (`dama-dmbok`). `plan.json` é o contrato executável; sincronize com `python .agents/workflows/spec_cli.py sync`.

## 1. Intake, Escopo e *Clarification Gate*

### 1.1. Campos Obrigatórios de Entrada
- **Objetivo mensurável:** Modelo de propensão de inadimplência com Brier <= 0,18 em OOT, sem CPF em texto claro em nenhuma saída.
- **Fonte e destino dos dados:** `silver.clientes` (contém `cpf`) + `silver.faturas` → `outputs/SPEC-2026-902/` e `src/data_products/science/propensao/`.
- **Granularidade esperada:** 1 linha por cliente pseudonimizado × mês de referência.
- **Ambiente alvo:** `fabric`
- **Restrições operacionais e de privacidade:** `execution_mode: stepped` | `lgpd: true` | `deliverable_format (DS/Analytics): notebook`

### 1.2. Escopo
- **Dentro do escopo (In-Scope):**
  - Notebook P1 (.ipynb) com EDA, modelagem e calibração
  - Módulo P2 (.py) de scoring
- **Fora do escopo (Out-of-Scope):**
  - Deploy de API

### 1.3. Registro do *Clarification Gate*
- **Rodadas de esclarecimento executadas:** `1`
- **Perguntas e respostas consolidadas:**
  1. Formato do entregável de P2? → Python (.py), por escolha explícita do usuário.
- **Premissas explícitas acordadas:**
  - Base legal: execução de contrato (Art. 7º, V).
  - CPF pseudonimizado com hash e sal fora do Git.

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
- [ ] `changes_gold_schema_or_kpi_formula`: `false`
- [x] `involves_statistical_modeling_or_ml`: `true`
- [x] `lgpd_enabled`: `true`
- [x] `crosses_multiple_domains`: `true`

- **Classificação final:** `standard`
- **Justificativa (`rationale`):** Modelo preditivo novo sobre base com CPF (LGPD ativo) e produtização em Python.

---

## 3. Grounding, Metadados e Referências (`knowledge-researcher`)

- **Artefato de pesquisa:** `specs/active/SPEC-2026-902/research_notes.md`

| Referência | Artefato / Fonte | Premissa ou Restrição Extraída |
| :--- | :--- | :--- |
| `KB-001` | `knowledge/data-science/KB-001-exemplo-dinamica-ciencia-de-dados.md` | Diagnóstico e validação OOT. |

---

## 4. Matriz de Proporcionalidade — Domínios Metodológicos (`dama-dmbok`)

| Domínio (`methodology_domains`) | Status | Fase(s) | Justificativa |
| :--- | :--- | :--- | :--- |
| **Data Governance** | `APPLICABLE` | P2 | Gates human_checkpoint e veto de privacidade. |
| **Data Architecture** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Modeling & Design** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Storage & Operations** | `APPLICABLE` | P2 | Módulo Python de scoring (P2). |
| **Data Security** | `APPLICABLE` | P1 | Módulo LGPD: pseudonimização de cpf antes da análise. |
| **Data Integration & Interoperability** | `N/A` | — | Fora do escopo desta demanda. |
| **Document & Content Management** | `APPLICABLE` | P1 | Notebook narrativo P1 com KB-NNN. |
| **Reference & Master Data** | `N/A` | — | Fora do escopo desta demanda. |
| **Data Warehousing & BI** | `N/A` | — | Fora do escopo desta demanda. |
| **Metadata Management** | `APPLICABLE` | P2 | Linhagem do score até a origem. |
| **Data Quality** | `APPLICABLE` | P1 | verify_notebook, check_leakage e scan_pii_outputs. |

---

## 5. Convenção de Entregáveis Analíticos (`.ipynb` Padrão vs. `.py`)

- **Formato padrão:** `notebook`; por fase: `P1`=`notebook`, `P2`=`python`
- **Contrato de métricas:** `outputs/SPEC-2026-902/<Pn>_metrics.json`
- **Validação:** `verify_notebook.py --fresh-kernel --timeout 300` (`ANALYTICS_TEST_MODE=1`) para `.ipynb`; `pytest` para `.py`; `check_leakage.py` em ambos.

---

## 6. Plano de Implementação Faseado (`phases[]` — `P1..PN`)

### 6.1. Mapa Geral de Fases (Stage-Gate)

| Fase | Nome | Especialista(s) | Formato Principal | `handles_personal_data` | `gate_mode` | Regressão Anterior | Checks Base (`base_checks`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1` | `EDA e modelagem em notebook com dados pessoais` | `data-scientist` | `notebook` | `true` | `human_checkpoint` | `false` | `check_leakage.py / scan_pii_outputs.py` |
| `P2` | `Scoring produtizado em Python` | `data-scientist` | `python` | `true` | `human_checkpoint` | `true` | `check_leakage.py / scan_pii_outputs.py` |

---

### 6.2. Detalhamento — Fase `P1`: EDA e modelagem em notebook com dados pessoais

- **Domínios metodológicos cobertos:** Document & Content Management, Data Quality, Data Security
- **Formato de entregável da fase:** `notebook`
- **Manipula dados pessoais:** `true`
- **Portão de saída:** `human_checkpoint`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `false`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P1`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-T1` | Notebook de propensão com pseudonimização de CPF | `data-scientist` | eda-diagnostics, feature-engineering, oot-calibration-validation | Data Quality | `[]` | `notebooks/SPEC-2026-902/P1_propensao.ipynb`<br>`outputs/SPEC-2026-902/P1_metrics.json` | `uv run python .agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py --fresh-kernel --timeout 300 notebooks/SPEC-2026-902/P1_propensao.ipynb` | Notebook executa em kernel limpo, sem leakage e sem PII em outputs. |

#### Fluxo de Validação Base da Fase `P1` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py notebooks/SPEC-2026-902/P1_propensao.ipynb`
- [ ] `uv run python .agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py outputs/SPEC-2026-902 notebooks/SPEC-2026-902`

#### Cenários de Teste Sugeridos — Fase `P1` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P1-01` | `suggested` | `contract_and_pii` | Notebook com coluna cpf na origem | scan_pii_outputs.py varre outputs e células | Nenhum CPF em texto claro | `tests/specs/SPEC-2026-902/phase_p1/test_no_pii.py::test_outputs_have_no_cpf` |
| `TS-P1-02` | `suggested` | `adversarial_edge` | Notebook com %%sql, %matplotlib e !echo | check_leakage.py analisa o .ipynb | Sem SyntaxError e com vazamento real reportado | — |

---

### 6.3. Detalhamento — Fase `P2`: Scoring produtizado em Python

- **Domínios metodológicos cobertos:** Data Storage & Operations, Metadata Management, Data Governance
- **Formato de entregável da fase:** `python`
- **Manipula dados pessoais:** `true`
- **Portão de saída:** `human_checkpoint`
- **Máximo de retentativas:** `2`
- **Regressão de fases anteriores:** `true`
- **Revisão do `governance-critic`:** `true`

#### Tarefas do Sub-DAG da Fase `P2`

| ID | Título | Agente | Skills | Domínio | `depends_on` | `artifacts_out` | Verificação | DoD |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P2-T1` | Módulo de scoring determinístico tipado | `data-scientist` | statistical-modeling | Data Storage & Operations | `["P1-T1"]` | `src/data_products/science/propensao/score.py`<br>`outputs/SPEC-2026-902/P2_metrics.json` | `uv run pytest tests/unit -q -k propensao` | Funções puras tipadas com entrypoint determinístico. |

#### Fluxo de Validação Base da Fase `P2` (`validation_flow.base_checks`)
- [ ] `uv run python .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py src/data_products/science/propensao`
- [ ] `uv run python .agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py outputs/SPEC-2026-902`

#### Cenários de Teste Sugeridos — Fase `P2` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |

---

## 7. Contratos de Dados (ODCS v3.x) e Linhagem

N/A — Sem alteração de contrato ODCS

---

## 8. Conformidade LGPD (Módulo Opcional — Condicional a `lgpd: true`)

> **Status do módulo nesta SPEC:** ATIVADO (`lgpd: true`)

- **Finalidade específica do tratamento:** Gestão de risco de crédito da carteira ativa.
- **Base legal (Lei nº 13.709/2018):** Execução de contrato (Art. 7º, V).
- **Classificação de dados (Art. 5º):**
  - Dados pessoais identificados: `cpf`
  - Dados pessoais sensíveis identificados: Nenhum
- **Política de minimização e mascaramento:** `cpf` substituído por hash com sal antes de qualquer célula analítica; nenhum output exibe identificadores.
- **Salvaguarda de modo `auto`:** fases com `handles_personal_data: true` usam `human_checkpoint` e/ou `scan_pii_outputs.py` (verificado por `validate_plan.py`, R8).
- **Retenção e expurgo:** 12 meses.
- **Garantia de higiene de saída:** nenhum dado pessoal em texto claro em logs, outputs de `.ipynb`, `metrics.json`, fixtures ou commits.

---

## 9. Decisões Arquiteturais (ADRs)

| ID | Decisão | Justificativa | Alternativas Rejeitadas |
| :--- | :--- | :--- | :--- |
| `ADR-001` | P1 em Jupyter Notebook (.ipynb) e P2 em Python (.py) | Exploração auditável em notebook e scoring estável em módulo testável. | Tudo em notebook; Tudo em .py |

---

## 10. Sincronização SSOT, Revisão Adversarial e *Spec Lock*

### 10.1. Pré-Checks Determinísticos Obrigatórios
- [ ] `python .agents/workflows/spec_cli.py sync --spec-id SPEC-2026-902 --check` retornou `exit code 0`.
- [ ] `python .agents/workflows/validate_plan.py specs/active/SPEC-2026-902/plan.json` retornou `exit code 0`.

### 10.2. Parecer do `governance-critic`
- **Veredito:** `PENDING` (Ciclo `0/2`)

### 10.3. Curadoria Humana e Congelamento (*Spec Lock*)
- **Cenários de teste aceitos:** Nenhum (execução apenas com base_checks)
- **Aprovação para `LOCKED`:** `[ ] Aprovado para início da Fase P1` — via `data_task_orchestrator.py approve`.
