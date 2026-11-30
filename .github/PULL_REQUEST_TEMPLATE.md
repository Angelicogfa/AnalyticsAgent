## Resumo
<!-- O que muda e por quê. Referencie o SPEC-ID (ex.: SPEC-2026-001). -->

## SPEC e Governança
- [ ] SPEC em `specs/active/<SPEC-ID>/` com `validate_plan.py` e `spec_cli.py sync --check` verdes.
- [ ] Veredito do `governance-critic` registrado (ou `fast-track` validado pela triagem booleana).
- [ ] Fases concluídas na FSM (`data_task_orchestrator.py status`), sem *circuit breaker* aberto.
- [ ] Testes de cenários `accepted` intactos (hash SHA-256 conferido em `PHASE_VALIDATING`).

## Qualidade e Segurança
- [ ] `uv run pytest` e `uv run python ops/check_repo_hygiene.py` verdes.
- [ ] Zero segredos/credenciais; zero dados pessoais em logs, outputs de notebook e `metrics.json`.
- [ ] *(Se `lgpd: true`)* `scan_pii_outputs.py` e `validate_odcs.py --check-pii` verdes; base legal registrada.
- [ ] Entregáveis DS/Analytics: `.ipynb` verificado em kernel limpo (`verify_notebook.py`) ou `.py` com testes.

## Curadoria
- [ ] `ops/curate_lessons.py` avaliado (padrões com recorrência ≥ 3 viram proposta de SKILL/RULE via PR).
