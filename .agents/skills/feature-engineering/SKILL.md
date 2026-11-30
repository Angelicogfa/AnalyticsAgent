---
name: feature-engineering
description: >
  Projeta features temporais sem data leakage e sem training-serving skew, encapsulando todo pré-processamento em
  Pipeline/ColumnTransformer ajustados apenas no treino de cada fold.
---

# Skill: Feature Engineering sem Leakage

1. Agregações temporais respeitam a janela `[t - W, t]` e nunca tocam `(t, t + H]`.
2. Imputação, encoding, scaling e seleção ficam dentro de `Pipeline` / `ColumnTransformer` ajustados só no treino.
3. Seeds fixas (`random_state`) e, em notebooks, `ANALYTICS_TEST_MODE=1` → amostra controlada.
4. Antes de entregar: `uv run .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py --path <arquivo.ipynb|dir> --output outputs/<SPEC-ID>/leakage.json`.
