# Regras do Perfil `crisp-dm`

1. **Fases CRISP-DM como domínios:** `Business Understanding`, `Data Understanding`, `Data Preparation`, `Modeling`,
   `Evaluation`, `Deployment` — todos presentes em `methodology_coverage[]` (`APPLICABLE` ou `N/A` justificado).
2. **Business Understanding é sempre `APPLICABLE`:** objetivo mensurável e critério de sucesso vêm do Intake.
3. **Modeling exige Evaluation:** se `Modeling` for `APPLICABLE`, `Evaluation` também é (validação OOT/calibração).
4. **Iteração controlada:** voltar de `Evaluation` para `Data Preparation` é feito com `data_task_orchestrator.py revise`
   (nova versão do plano), nunca por edição silenciosa de uma SPEC `LOCKED`.
5. **Deployment:** só com fase própria executada pelo `mlops-engineer` e `gate_mode: human_checkpoint`.
