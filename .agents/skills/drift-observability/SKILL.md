---
name: drift-observability
description: >
  Garante reprodutibilidade de versões de modelo (pinning no MLflow/SageMaker Registry), monitores de drift (PSI/KS),
  SLOs de latência/erro e critérios de rollout Shadow -> Canary -> Champion com rollback testado para N-1.
---

# Skill: Registry, Drift & Rollout

1. Pinning imutável: `SPEC-ID`, digest/lockfile e assinatura de entrada/saída no Model Registry.
2. Drift de features e predições (PSI/KS) com limiares documentados na SPEC; alarmes de SLO (p95/p99, taxa 5xx).
3. Promoção `Shadow → Canary → Champion` com critérios objetivos; rollback imediato para `N-1` testado.
4. Zero dados pessoais em logs, métricas e traces.
