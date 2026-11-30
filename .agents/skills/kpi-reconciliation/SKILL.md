---
name: kpi-reconciliation
description: >
  Define KPIs com fórmula matemática canônica e prova determinísticamente que os números Gold/PBIP reconciliam com a
  camada Silver/origem (totais de controle com tolerância documentada na SPEC).
---

# Skill: KPIs & Reconciliação Semântica

1. Cada KPI: numerador, denominador, grão, filtros, tratamento de nulos e janela temporal — **na SPEC**, nunca inferidos.
2. Queries/scripts de reconciliação em `src/data_products/analytics/` e testes em `tests/unit/` comparando Gold vs. Silver
   (divergência esperada `0%` ou tolerância documentada).
3. SQL Endpoints do Fabric: Python 3.11/3.12, `AzureCliCredential`, `refreshMetadata` se dessincronizado, bundle CA (`RULE-02`).
4. Cenários `semantic_reconciliation` aceitos viram testes em `tests/specs/<SPEC-ID>/phase_<pid>/` (governance-critic).
