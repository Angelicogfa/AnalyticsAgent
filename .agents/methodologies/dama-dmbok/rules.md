# Regras do Perfil `dama-dmbok` (padrão)

1. **Matriz de Proporcionalidade completa:** os 11 domínios de `methodology.json → domains[]` aparecem em
   `methodology_coverage[]`, cada um `APPLICABLE` (com fase/tarefa que o cobre) ou `N/A` (justificativa de 1 linha).
2. **Data Governance é sempre `APPLICABLE`:** coberta pelo Spec Lock, pelos gates de fase e pelo `governance-critic`.
3. **Data Security é sempre `APPLICABLE`:** `security_gate.py` (+ módulo LGPD quando `lgpd: true`).
4. **Data Quality:** toda fase tem ao menos um validador determinístico em `base_checks`
   (`validate_odcs.py`, `check_leakage.py`, `verify_notebook.py`, `pbip_precheck.py` ou `pytest`).
5. **Data Modeling & Design / Data Integration:** criação ou alteração de schema Silver/Gold exige contrato ODCS v3 em `contracts/`.
6. **Data Warehousing & BI:** KPI novo ou alterado exige fórmula canônica na SPEC (nunca inferida) e reconciliação Gold vs. Silver.
7. **Metadata Management / Document & Content Management:** `research_notes.md` com citações `KB-NNN` no modo `standard`.
