---
name: lgpd-privacy-compliance
description: >
  Módulo opt-in de conformidade LGPD (Lei nº 13.709/2018), carregado somente quando lgpd: true. Exige finalidade,
  base legal (Art. 7º/11), classificação de dados (Art. 5º), minimização/mascaramento antes das camadas analíticas,
  retenção e higiene de saída, com varredura determinística de PII via scan_pii_outputs.py.
---

# Skill: LGPD Privacy Compliance (condicional a `lgpd: true`)

## Quando carregar
Somente se o frontmatter da SPEC (ou `.agents/config.json → compliance.lgpd.enabled`) tiver `lgpd: true`.
Com `lgpd: false` (padrão) este módulo não é carregado — a higiene base (zero segredos, não imprimir PII) continua valendo.

## Checklist do `governance-critic` (poder de veto)
1. **Finalidade específica** e **base legal** (Art. 7º; Art. 11 para dados sensíveis) registradas na Seção 8 da SPEC — nunca inferidas.
2. **Classificação (Art. 5º):** colunas pessoais e sensíveis listadas; contrato ODCS com `classification: restricted`.
3. **Minimização/mascaramento:** colunas descartadas ou pseudonimizadas (hash com sal fora do Git, tokenização) **antes** de Silver/BI/ML.
4. **Blindagem `auto` + LGPD:** fase com `handles_personal_data: true` usa `gate_mode: human_checkpoint` **ou** inclui
   `scan_pii_outputs.py` em `base_checks` (verificado por `validate_plan.py`, regra R8).
5. **Contratos:** `validate_odcs.py --check-pii` (PII exposta = BLOCKER).
6. **Retenção e expurgo** documentados.
7. **Higiene de saída:** zero PII em logs, outputs de `.ipynb`, `outputs/*_metrics.json`, fixtures e commits.

## Varredura determinística
```bash
uv run .agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py outputs/<SPEC-ID> notebooks/<SPEC-ID> [--output relatorio.json]
```
Detecta CPF/CNPJ (com dígitos verificadores), e-mail e telefone BR em `.json`, `.csv`, `.md`, `.txt`, `.log` e nas
**células de output** de notebooks. O relatório nunca reproduz o valor encontrado (apenas `[REDACTED]`). Exit 1 se houver achados.
