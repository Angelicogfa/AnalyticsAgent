---
name: eda-diagnostics
description: >
  Executa diagnósticos determinísticos de EDA antes de qualquer feature engineering ou modelagem: nulos, cardinalidade,
  assimetria/curtose, outliers (IQR), colinearidade (|r| >= 0.85), desbalanceamento do alvo e PSI treino vs. OOT.
---

# Skill: EDA & Diagnósticos (absorve o antigo sub-operador de EDA)

1. Rode `statistical-diagnostics-runner` (`scripts/run_diagnostics.py`) e salve o JSON em `outputs/<SPEC-ID>/`.
2. Meça: taxa de nulos, cardinalidade, assimetria, curtose, outliers (IQR), pares $|r| \ge 0.85$, desbalanceamento e PSI.
3. Premissa violada → interrompa o ajuste ingênuo, registre a evidência numérica e acione o plano B da literatura (`KB-NNN`).
4. Nunca imprima amostras com PII; mostre apenas agregados.
5. Em notebook: seção **Diagnóstico de Dados** com as tabelas/gráficos e as métricas exportadas em `metrics.json`.
