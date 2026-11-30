# Golden SPECs (v2.2)

SPECs de referência usadas como regressão da suíte (`tests/test_phased_execution_and_notebooks.py`). Cada uma é um par
`<nome>.md` (revisão humana) + `<nome>.plan.json` (contrato FSM) sincronizado por `spec_cli.py`.

| Golden | Forma coberta |
| :--- | :--- |
| `spec_01_dama_auto_medallion` | DAMA-DMBOK, `execution_mode: auto`, 2 fases Medallion, cenário `accepted` |
| `spec_02_ds_stepped_lgpd` | `lgpd: true`, `stepped`, P1 `.ipynb` (magics + leakage + CPF sintético no eval) e P2 `.py` |
| `spec_03_bi_fast_track` | `fast-track`: fase única `P1`, gate `auto`, sem revisão crítica |

```bash
python .agents/workflows/validate_plan.py tests/evals/golden_specs/spec_02_ds_stepped_lgpd.plan.json
python .agents/workflows/spec_cli.py sync --spec-path tests/evals/golden_specs/spec_02_ds_stepped_lgpd.md \
  --plan-path tests/evals/golden_specs/spec_02_ds_stepped_lgpd.plan.json --check
```
