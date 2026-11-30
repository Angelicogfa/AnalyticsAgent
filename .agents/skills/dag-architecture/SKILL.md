---
name: dag-architecture
description: >
  Desenha o contrato faseado phases[] (Stage-Gate P1..PN) e os sub-DAGs de tarefas do plan.json v2.2,
  garantindo aciclicidade, artifacts_out disjuntos em tarefas paralelas, verificação determinística por tarefa
  e cenários de teste sugeridos (opcionais).
---

# Skill: Arquitetura de Fases e Sub-DAGs

## Regras de desenho
1. **Fases (`phases[]`):** cada fase é um *stage-gate* com `methodology_domains`, `gate_mode`
   (`auto | human_checkpoint`), `max_phase_retries` (padrão 2) e `validation_flow`.
2. **Tarefas atômicas:** `owner_agent` único, `verification_cmd` determinístico (exit 0 = concluída)
   e `definition_of_done` objetiva. Prefixos de comando permitidos: `execution.allowed_check_prefixes`.
3. **Dependências:** apenas tarefas da mesma fase ou de fases anteriores; sem ciclos (Kahn).
4. **Paralelismo seguro:** tarefas sem ancestralidade na mesma fase têm `artifacts_out` disjuntos.
5. **Regressão:** a partir de `P2`, use `run_prior_phase_regression: true` quando a fase consumir artefatos anteriores.
6. **Cenários de teste (opcionais):** proponha de 1 a 3 por fase com `status: suggested` nas categorias
   `contract_and_pii | data_invariant | statistical_oot | semantic_reconciliation | adversarial_edge`.
   Só cenários `accepted` exigem `mapped_test_file` (`tests/specs/<SPEC-ID>/phase_<pid>/test_<slug>.py::test_<caso>`).
7. **Entregáveis DS/Analytics:** `notebook` → `notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb` + `verify_notebook.py`;
   `python` → `src/data_products/<area>/<slug>.py`. Ambos exportam `outputs/<SPEC-ID>/<Pn>_metrics.json`.
8. **LGPD ativo:** fase com `handles_personal_data: true` exige `human_checkpoint` **ou** `scan_pii_outputs.py` nos `base_checks`.

## Sincronização (SSOT)
```bash
python .agents/workflows/spec_cli.py sync --spec-id <SPEC-ID> [--from-spec | --from-plan | --check]
```
