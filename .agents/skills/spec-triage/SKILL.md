---
name: spec-triage
description: >
  Conduz o Intake (Clarification Gate) e a triagem booleana standard vs. fast-track de uma demanda de dados,
  aplicando as regras de .agents/config.json (intake + triage_rules) antes de compilar SPEC.md e plan.json.
---

# Skill: Intake & Triagem Booleana

## 1. Intake (`intake.required_intake_fields`)
Confirme os 5 campos: objetivo mensurável, fonte → destino, granularidade (chave, agregação, grão temporal),
ambiente alvo (`local | fabric | aws | powerbi`) e restrições (`execution_mode`, `lgpd`, `deliverable_format`).

- Lacuna bloqueante → **1 rodada** com **até 5 perguntas fechadas**, cada uma com sugestão padrão; estado `WAITING_CLARIFICATION`.
- **Proibido inferir em silêncio:** regras de negócio, fórmulas de KPI e base legal LGPD.
- Demanda DS/Analytics/Estatística/Preditiva sem formato → assuma `notebook` (`.ipynb`) **sem gastar pergunta**; se o usuário pedir Python, registre `python`.
- Registre premissas em `plan.json → intake_summary.assumptions`.

## 2. Triagem (`triage_rules`)
- `fast-track` só se **todos**: `modifies_existing_artifact_only`, `no_odcs_contract_breaking_change`,
  `no_new_ml_model_or_gold_table`, `lgpd_enabled=false`, 1 fase (`P1`) e ≤ 2 tarefas.
- **Qualquer** gatilho força `standard`: `creates_new_data_product`, `changes_gold_schema_or_kpi_formula`,
  `involves_statistical_modeling_or_ml`, `lgpd_enabled`, `crosses_multiple_domains`.
- Fast-track = fase única `P1`, `gate_mode: auto`, `require_critic_review: false`.

## 3. Verificação determinística
```bash
python .agents/workflows/validate_plan.py specs/active/<SPEC-ID>/plan.json
```
