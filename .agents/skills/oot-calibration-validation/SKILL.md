---
name: oot-calibration-validation
description: >
  Valida de forma imparcial se o modelo candidato supera o baseline com split Out-of-Time, métricas alinhadas à decisão
  de negócio, calibração (Brier/ECE, Platt/Isotonic) e estabilidade (PSI) entre treino e OOT.
---

# Skill: Validação OOT & Calibração

1. Compare sempre **baseline simples** vs. **candidatos** em split **OOT** / *rolling origin* (ou `GroupKFold` por entidade).
2. Métricas de decisão: PR-AUC, lift por decil, matriz de custo, RMSE/MAE/sMAPE.
3. Calibração: **Brier Score**, ECE, Platt Scaling / Isotonic em conjunto separado.
4. Estabilidade: PSI de features e escores, erro por subgrupo relevante.
5. Exporte tudo em `outputs/<SPEC-ID>/<Pn>_metrics.json` (contrato validado por `verify_notebook.py`).
