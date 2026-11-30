---
name: spec-lifecycle
description: >
  Ciclo de vida de SPECs v2.2: criação a partir do template da metodologia, sincronização SSOT SPEC.md <-> plan.json,
  validação determinística do plano e transições da FSM faseada (submit, review, approve, next, revise, abort).
---

# Skill: Ciclo de Vida de SPECs (v2.2)

| Passo | Comando |
| :--- | :--- |
| Criar | `python .agents/workflows/data_task_orchestrator.py init --spec-id SPEC-YYYY-NNN --title "..." [--methodology crisp-dm] [--execution-mode auto] [--lgpd]` |
| Esclarecer (opcional) | `data_task_orchestrator.py clarify --spec-id <ID> --questions 3` → `clarify --spec-id <ID> --resolve` |
| Sincronizar (SSOT) | `python .agents/workflows/spec_cli.py sync --spec-id <ID> [--from-spec \| --from-plan \| --check]` |
| Validar plano | `python .agents/workflows/validate_plan.py specs/active/<ID>/plan.json` |
| Cenários | `data_task_orchestrator.py accept-scenarios --spec-id <ID> --ids TS-P1-01` / `dismiss-scenarios` |
| Enviar p/ revisão | `data_task_orchestrator.py submit --spec-id <ID>` (`DRAFT → IN_REVIEW`) |
| Veredito crítico | `data_task_orchestrator.py review --spec-id <ID> --verdict APPROVED --report specs/active/<ID>/reviews/plan_review.md` (só `governance-critic`; vale para o plano atual) |
| *Spec Lock* | `data_task_orchestrator.py approve --spec-id <ID>` (`→ LOCKED`; ato humano) |
| Executar fases | `data_task_orchestrator.py next --spec-id <ID>` (repita; em `stepped`, `approve` ao fim de cada fase) |
| Replanejar / abortar | `data_task_orchestrator.py revise --spec-id <ID> [--reopen P2]` / `abort` (atos humanos) |

Arquivos: `specs/active/<ID>/{SPEC.md, plan.json, state.json, budget.json, plan.sync.json, research_notes.md, reviews/}`.
`state.json`, `budget.json` e `plan.sync.json` são geridos pela FSM/hooks (escrita direta é bloqueada); `status` só muda pela FSM.
