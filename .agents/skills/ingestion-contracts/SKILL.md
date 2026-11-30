---
name: ingestion-contracts
description: >
  Mapeia origens via MCP em modo somente leitura, estrutura ingestões incrementais idempotentes e garante contratos
  ODCS v3.x em contracts/ antes de promover dados Bronze -> Silver.
---

# Skill: Ingestão & Contratos de Dados

1. Descubra schemas/tabelas via `fabric-mcp-server` / `aws-mcp` (somente leitura) ou runbook Python 3.12 (`RULE-02`).
2. Ingestão incremental (bookmarks, watermark por `dt_ref`), reprocessável sem duplicar registros.
3. Declare o contrato em `contracts/<dominio>-<produto>.odcs.yaml` e valide:
   `uv run .agents/skills/odcs-contract-validator/scripts/validate_odcs.py --contract <arquivo> --output outputs/<SPEC-ID>/odcs.json`
   (acrescente `--check-pii` quando `lgpd: true`).
4. Mascare/tokenize colunas pessoais na saída da Bronze quando a SPEC tratar dados pessoais.
