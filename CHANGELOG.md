# Changelog

## [2.3.2] — 2026-11-30

### Alterado
- `data-scientist`: nova regra 5 do protocolo — mesmo no formato notebook, a lógica reutilizável (features e
  pipelines anti-leakage, métricas exportadas, splits OOT/calibração, código usado em mais de um notebook ou
  candidato a serving) é extraída para `src/data_products/science/` com testes em `tests/unit/`; o `.ipynb` só importa
  e narra. Regra espelhada em `src/AGENTS.md`.

## [2.3.1] — 2026-11-30

### Adicionado
- **Idioma pt-BR obrigatório** (`config.json → communication`): regra P0 nº 7 no `AGENTS.md`, lembrete no
  `SessionStart` (Antigravity e Claude Code), diretriz em todos os subagentes gerados e na skill `run-spec`.

### Alterado
- Versão do plugin/marketplace para `2.3.1`, para que `claude plugin update analytics-agent@analyticsagent` detecte a
  atualização.

## [2.3.0] — 2026-11-30

### Adicionado
- **Suporte ao Claude Code** com a mesma fonte única do Antigravity (que continua funcionando sem mudanças):
  - Repositório como **plugin + marketplace** (`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`):
    `claude plugin marketplace add Angelicogfa/AnalyticsAgent` + `claude plugin install analytics-agent@analyticsagent`
    instala o harness em qualquer projeto, **sem clonar o repositório**.
  - Plugin opt-in `analytics-agent-mcp` (MCPs Fabric, AWS e Power BI) no mesmo marketplace.
  - Subagentes `agents/*.md` **gerados** de `.agents/agents/` por `.agents/claude-code/build_agents.py` (com `--check`
    na suíte), com modelo/effort por agente vindos de `config.json → model_tiering.providers.anthropic`
    (`pro` → `opus`/`high`; `flash` → `sonnet`/`medium`; escalonamento humano → `fable`).
  - `.agents/lib/runtime_adapter.py`: os 4 hooks aceitam o payload do Claude Code (Bash/Write/Edit/MultiEdit/NotebookEdit/
    `mcp__*`), usam `agent_type` como identidade do subagente (escopos de escrita e veredito exclusivo do critic),
    `CLAUDE_PLUGIN_ROOT`/`CLAUDE_PLUGIN_DATA`/`CLAUDE_PROJECT_DIR`, e respondem no contrato do Claude Code
    (`permissionDecision: deny|ask`; `allow` não emite decisão para preservar os prompts de permissão do usuário).
  - `SessionStart` injeta as regras P0 (`AGENTS.md`, até 10.000 caracteres) e os caminhos absolutos do harness quando o
    plugin roda num projeto externo; no clone, `CLAUDE.md` importa `AGENTS.md` e `.agents/rules/`.
  - Skill `run-spec`: equivalente ao `run_workflow(phased_workflow.py)` — a sessão principal é o hub e despacha os
    subagentes guiada pela FSM.
  - `tests/test_claude_code_plugin.py` e guia `docs/migration/v2.3-claude-code.md`.

### Alterado
- `project-warmup` documenta os dois runtimes (no Claude Code, `init-workspace` usa o plugin instalado, sem rede).
- Versão do pacote/plugin: `2.3.0`.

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
