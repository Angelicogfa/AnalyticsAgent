# Templates de SPEC (v2.2)

Os templates de SPEC pertencem às **metodologias pluggables**:

- `.agents/methodologies/dama-dmbok/spec-template.md` (padrão)
- `.agents/methodologies/crisp-dm/spec-template.md`

Crie uma nova SPEC com:

```bash
python .agents/workflows/data_task_orchestrator.py init --spec-id SPEC-2026-002 --title "Minha demanda" [--methodology crisp-dm]
```

Em workspaces externos (Plugin Global), `analytics-agent-warmup init-workspace` copia os templates para
`specs/templates/<metodologia>.spec-template.md`.
