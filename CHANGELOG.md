# Changelog

## [2.2.0] — 2026-11-30

### Alterado
- Squad reduzida de 22 para **7 agentes** em pasta plana (`orchestrator-architect`, `knowledge-researcher`,
  `governance-critic`, `data-engineer`, `data-scientist`, `analytics-bi-engineer`, `mlops-engineer`), com escopos de
  escrita disjuntos. Camada de Domain Managers e os 12 sub-operadores folha convertidos em Skills
  (`eda-diagnostics`, `statistical-modeling`, `feature-engineering`, `oot-calibration-validation`, `ingestion-contracts`,
  `kpi-reconciliation`, `dax-vertipaq-tuning`, `drift-observability`).
- Agentes removidos/renomeados: `orchestrator` e `planner-architect` → `orchestrator-architect`; `literature-researcher`
  → `knowledge-researcher`; `plan-reviewer-critic` e `governance-auditor` → `governance-critic`;
  `data-scientist-statistician` → `data-scientist`; `analytics-bi-specialist` → `analytics-bi-engineer`;
  `backend-mlops-specialist` → `mlops-engineer`; `skill-curator` → `ops/curate_lessons.py` (offline).
- Regras enxugadas para 3 arquivos: `00-core-governance.md`, `01-statistical-and-data-rigor.md`
  (antiga RULE-03), `02-mcp-auth-and-tls-runtime.md` (antiga RULE-05).
- `data_task_orchestrator.py` passa a ser a FSM determinística (CLI stdlib); o roteiro `run_workflow` com agentes
  vive em `phased_workflow.py` (`workflow.json.entry`).
- `spec_cli.py` movido para `.agents/workflows/` com `sync [--from-spec|--from-plan|--check]`.
- SPECs em `specs/active/<SPEC-YYYY-NNN>/` (`SPEC.md` + `plan.json` + `state.json`); exemplo `SPEC-001` migrado para `SPEC-2026-001`.
- `check_leakage.py` com suporte a `.ipynb` (sanitização de IPython magics); `validate_odcs.py --check-pii`.

### Adicionado
- `.agents/config.json` v2.2; `specs/schemas/plan.schema.json` (contrato único `phases[]`); `validate_plan.py`.
- Metodologias pluggables `dama-dmbok` (padrão) e `crisp-dm`.
- Módulo LGPD opt-in (`lgpd-privacy-compliance`, `scan_pii_outputs.py`).
- `verify_notebook.py` (kernel limpo, `ANALYTICS_TEST_MODE=1`, contrato `metrics.json`).
- `ops/check_repo_hygiene.py`, `ops/curate_lessons.py`, Golden SPECs em `tests/evals/golden_specs/`.

- Camada opcional de **padrões organizacionais** (`.agents/lib/org_overlay.py`): políticas e processos do projeto
  permanecem agnósticos; padrões de uma organização são aplicados por cima via `$ANALYTICS_ORG_DIR`, `.agents/org/`
  ou `warmup install --org-dir`, sem afrouxar o piso de segurança do projeto. Exemplo em `.agents/org.example/`.

- **Revisão sistêmica (R-01..R-14, ver `docs/migration/`)**: HITL determinístico para atos humanos da FSM e
  veredito exclusivo do critic com parecer obrigatório; testes de cenários em `tests/specs/<SPEC-ID>/phase_<pid>/`;
  veredito atrelado ao fingerprint do plano; `status` exclusivo da FSM; `stepped` com aprovação humana por fase;
  saída para auditoria final rejeitada (`revise --reopen`); correções no `phased_workflow.py` (plugin, despacho);
  comandos internos fora da allowlist do plano; chaves de configuração antes sem efeito implementadas; grounding
  obrigatório em `standard`; orçamento de tool calls em `budget.json`; sync com direção por hashes.

### Removido
- Escopo FinOps completo: agente `de-finops-performance`, regra `02-finops-and-cost-tiering.md`, skill
  `finops-cost-estimator`, seção `finops` do `policy.json` e o hook `security_finops_gate.py` (substituído por
  `security_gate.py`).
- Regras `01-plan-review-critique-loop.md` e `04-skill-and-rule-evolution.md` (absorvidas por RULE-00 e pela curadoria offline).
- Templates v1 em `specs/templates/*.spec.md` (substituídos pelos templates das metodologias).
