---
name: Nova SPEC de Produto de Dados
about: Abrir uma demanda governada (Engenharia, Ciência de Dados/Estatística, Analytics/PBIP, MLOps ou Runtime)
title: "[SPEC] <domínio>: <título curto>"
labels: ["spec", "triage"]
---

## Intake (Clarification Gate)
- **Objetivo mensurável:**
- **Fonte → destino dos dados:**
- **Granularidade (chave, agregação, grão temporal):**
- **Ambiente alvo:** `local | fabric | aws | powerbi`
- **Restrições:** `execution_mode: stepped|auto` · `lgpd: false|true` · entregável DS/Analytics: `notebook|python`

## Metodologia
- [ ] DAMA-DMBOK2 (`dama-dmbok`, padrão)
- [ ] CRISP-DM (`crisp-dm`)

## Próximo Passo no Harness
```bash
python .agents/workflows/data_task_orchestrator.py init --spec-id SPEC-YYYY-NNN --title "<título>"
```
