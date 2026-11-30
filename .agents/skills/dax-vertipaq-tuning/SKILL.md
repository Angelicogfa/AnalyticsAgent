---
name: dax-vertipaq-tuning
description: >
  Audita modelos semânticos .pbip/TMDL e medidas DAX quanto a performance (Formula Engine vs. Storage Engine,
  CallbackDataID, iteradores sobre tabela inteira, M2M/bidirecionais, cardinalidade VertiPaq) e guardrails Direct Lake.
---

# Skill: DAX, VertiPaq & Direct Lake

1. `pbip_precheck.py` com **0 blockers** (skill `powerbi-pbip-semantic-ops`) e, quando disponível, Tabular Editor BPA.
2. Revise medidas: `FILTER(ALL(...))`, iteradores aninhados, `CallbackDataID`, relacionamentos bidirecionais/M2M.
3. VertiPaq Analyzer / DAX Studio: cardinalidade de colunas, ausência de Auto Date/Time (`LocalDateTable_*`).
4. Direct Lake: evitar *fallback* silencioso para DirectQuery (V-Order, limites de linhas/colunas da capacidade).
