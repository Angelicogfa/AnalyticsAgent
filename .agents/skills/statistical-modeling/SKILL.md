---
name: statistical-modeling
description: >
  Conduz modelagem estatística rigorosa (statsmodels, GLMs, mistos, séries temporais, sobrevivência, inferência causal)
  com interpretação criteriosa de summary(), diagnóstico de resíduos e plano B da literatura.
---

# Skill: Modelagem Estatística & Análise de `summary()`

## Interpretação de `summary()`
- Tamanho de efeito, sinal esperado vs. observado, IC 95%, erros-padrão robustos (HC3 / cluster / HAC Newey-West).
- p-values ajustados para múltiplos testes (Bonferroni / Benjamini-Hochberg FDR).
- Nunca remova/mantenha variáveis só por p-value bruto: cheque **VIF**, confundidores e significância prática.

## Diagnóstico de especificação e resíduos
Normalidade/caudas, heterocedasticidade (Breusch-Pagan / White), autocorrelação (Durbin-Watson / Ljung-Box),
pontos influentes (Cook's Distance), AIC/BIC.

## Plano B
Premissa paramétrica violada → família adequada (GLM Gamma/Tweedie/Binomial Negativa, regressão quantílica,
modelos mistos, bootstrap), justificada por `KB-NNN` ou literatura.
