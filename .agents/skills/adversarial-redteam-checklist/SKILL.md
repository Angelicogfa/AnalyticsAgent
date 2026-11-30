---
name: adversarial-redteam-checklist
description: >-
  Protocolo estruturado de crítica adversarial (Red Team) otimizado para Gemini 4 Carbon
  (governance-critic). Audita planos técnicos quanto a blast radius multi-cloud,
  data leakage, contrato faseado (phases[], DAG, gates), violações estatísticas, cobertura metodológica,
  contratos ODCS, PBIP/Direct Lake e segurança/PII antes do Spec Lock e em cada PHASE_GATE.
---

# Skill: Adversarial Red Team Checklist (Carbon)

## Quando Ativar
Pelo `governance-critic` na revisão da SPEC (`IN_REVIEW`, antes do *Spec Lock*) e no `PHASE_GATE` de fases com `require_critic_review: true`. Veredito registrado com `data_task_orchestrator.py review --verdict APPROVED|REJECTED`.

## Matriz de Ataque Obrigatória (6 Vetores)
1. **Segurança, LGPD/PII e TLS (`RULE-00` / `RULE-02`):**
   - Algum passo expõe colunas PII sem mascaramento fora da Bronze ou imprime amostras sensíveis em logs?
   - Há risco de uso de `verify=False`, `az rest` em Python 3.13+, credenciais hardcoded ou mutação MCP sem aprovação?
2. **Contrato Faseado e Metodologia (`RULE-00`):**
   - `validate_plan.py` passa? Domínios `APPLICABLE` de `methodology_coverage` têm cobertura real em `phases[]`?
   - Sub-DAGs acíclicos, sem escrita paralela conflitante e com `verification_cmd`/`base_checks` determinísticos?
   - Formato DS/Analytics (`.ipynb` padrão ou `.py`) coerente com `artifacts_out` e validadores?
   - O plano copia dados brutos da AWS para Azure em vez de usar **OneLake S3 Shortcut**? Queries sem filtro de partição?
3. **Rigor Estatístico & Data Leakage (`RULE-01`):**
   - Existe risco de *target leakage*, *temporal leakage* (split aleatório em série temporal ou janela de performance invadindo observação) ou `.fit()` fora de pipeline?
   - Toda premissa apontada pelo `knowledge-researcher` (`knowledge/` + web) possui teste diagnóstico determinístico (`statistical-diagnostics-runner`) e Plano B?
4. **Resiliência & Contratos ODCS (`src/AGENTS.md`):**
   - O pipeline é 100% idempotente em reprocessamento (`MERGE` / overwrite de partição)?
   - Existe contrato `contracts/*.odcs.yaml` validado por `odcs-contract-validator`?
5. **Modelos Semânticos Power BI (`SPEC-000B`):**
   - Se envolve BI/Analytics: garante `.pbip` + TMDL + PBIR (zero `.pbix`), `pbip_precheck.py` (0 blockers), BPA/VertiPaq e prevenção de fallback DirectQuery em Direct Lake?
6. **MLOps & Rollback (`mlops-serving-ops`):**
   - Se envolve serving: justificou Batch/Serverless antes de endpoint 24/7, pinou versão no Registry e definiu rollback testável?

## Critério de Severidade
- **`BLOCKER`**: qualquer falha nos vetores 1, 3 (leakage/sem diagnóstico), 4 (não idempotente), 5 (`.pbix`/Auto DateTime) ou `validate_plan.py` com exit ≠ 0. **Impede `APPROVED`.**
- **`MAJOR`**: risco moderado de performance ou manutenção; exige mitigação ou justificativa formal na SPEC.
- **`MINOR`**: melhoria recomendada não-bloqueante.
