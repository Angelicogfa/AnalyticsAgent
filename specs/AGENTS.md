# Regras de Escopo — SPECs (`specs/`)

- Cada SPEC vive em `specs/active/<SPEC-ID>/` (`SPEC-YYYY-NNN`) com:
  - `SPEC.md` — interface de revisão humana (template da metodologia ativa);
  - `plan.json` — contrato executável pela FSM (`specs/schemas/plan.schema.json` v2.2);
  - `state.json` — estado da FSM (gerido **apenas** por `data_task_orchestrator.py`);
  - `research_notes.md` (`knowledge-researcher`) e `reviews/` (`governance-critic`).
- **SSOT:** após editar status de cenários ou metadados de fase, rode
  `python .agents/workflows/spec_cli.py sync --spec-id <SPEC-ID>`. O *Spec Lock* falha se `sync --check` divergir.
- **Lock:** `python .agents/workflows/data_task_orchestrator.py approve --spec-id <SPEC-ID>` só passa com
  `validate_plan.py` verde, SSOT sincronizada e (em `standard`) veredito `APPROVED` do `governance-critic`.
- Após `COMPLETED`, mova o diretório para `specs/archive/` preservando o histórico.
- `specs/internal/` guarda SPECs históricas de referência das Earned Rules (fora da FSM).
