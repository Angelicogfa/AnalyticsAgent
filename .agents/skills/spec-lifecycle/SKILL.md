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
| Veredito crítico | `data_task_orchestrator.py review --spec-id <ID> --verdict APPROVED` (só `governance-critic`) |
| *Spec Lock* | `data_task_orchestrator.py approve --spec-id <ID>` (`→ LOCKED`) |
| Executar fases | `data_task_orchestrator.py next --spec-id <ID>` (repita; cada chamada avança até precisar de agente/humano) |
| Replanejar / abortar | `data_task_orchestrator.py revise --spec-id <ID>` / `abort` |

Arquivos: `specs/active/<ID>/{SPEC.md, plan.json, state.json, research_notes.md, reviews/}`.
`state.json` é gerido exclusivamente pela FSM — nunca edite à mão.
