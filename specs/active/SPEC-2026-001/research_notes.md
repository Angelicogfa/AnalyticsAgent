# Research Notes — SPEC-2026-001 (exemplo)

> Artefato do `knowledge-researcher` (Etapa 3 — Grounding). Exemplo ilustrativo.

| Premissa | Fonte | Teste diagnóstico | Plano B |
| :--- | :--- | :--- | :--- |
| Desbalanceamento do alvo (churn < 10%) | `KB-001` | Taxa do alvo por `dt_corte` | PR-AUC como métrica primária; calibração isotônica |
| Covariate shift entre treino e OOT | `KB-001` | PSI por feature (alerta > 0,2) | Recalibrar janela de treino (rolling origin) |
| Censura à direita na janela de performance | Literatura de sobrevivência | Contagem de clientes sem maturação de 60 dias | Excluir safras imaturas ou modelo de sobrevivência |
| Linhagem e contratos | `contracts/templates/data-contract.odcs.yaml` | `validate_odcs.py --check-pii` | Bloquear promoção para Silver |
