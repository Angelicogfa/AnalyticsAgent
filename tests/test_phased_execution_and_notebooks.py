"""Marco 3 — entregáveis DS/Analytics (.ipynb padrão vs. .py), check_leakage com IPython magics,
verify_notebook em kernel limpo e Golden SPECs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, base_plan, generate_valid_cpf, task

LEAK = REPO_ROOT / ".agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py"
VERIFY = REPO_ROOT / ".agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py"
SCAN = REPO_ROOT / ".agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py"
GOLDEN = REPO_ROOT / "tests" / "evals" / "golden_specs"
VN = "uv run python .agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py --fresh-kernel --timeout 300"


def nb(cells: list[tuple[str, str]], outputs: dict[int, list] | None = None) -> dict:
    out = []
    for i, (kind, src) in enumerate(cells):
        cell = {"cell_type": kind, "metadata": {}, "source": src}
        if kind == "code":
            cell.update(execution_count=None, outputs=(outputs or {}).get(i, []))
        out.append(cell)
    return {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3",
                                                                            "language": "python"}}, "cells": out}


MAGIC_LEAKY = nb([
    ("markdown", "# Contexto (KB-001)"),
    ("code", "%matplotlib inline\nimport numpy as np\n!echo preparando"),
    ("code", "%%sql\nSELECT * FROM silver.clientes WHERE dt_ref = '2026-01-01'"),
    ("code", "if True:\n    %time x = 1\nX = scaler.fit_transform(df)\nX_tr, X_te = train_test_split(X, y, random_state=42)"),
])


def _run_leak(path: Path) -> tuple[int, dict]:
    res = subprocess.run([sys.executable, str(LEAK), str(path)], capture_output=True, text=True)
    return res.returncode, json.loads(res.stdout)


def test_check_leakage_sanitizes_magics_and_finds_real_leakage(tmp_path: Path) -> None:
    path = tmp_path / "P1_leaky.ipynb"
    path.write_text(json.dumps(MAGIC_LEAKY), encoding="utf-8")
    code, rep = _run_leak(path)
    ids = {f["ruleId"] for f in rep["findings"]}
    assert "ML-SYNTAX-ERROR" not in ids
    assert code == 1 and "ML-LEAK-FIT-BEFORE-SPLIT" in ids
    leak = next(f for f in rep["findings"] if f["ruleId"] == "ML-LEAK-FIT-BEFORE-SPLIT")
    assert leak["cell_index"] == 3 and leak["cell_line"] == 3  # mapa (célula, linha) preservado


def test_check_leakage_clean_notebook_passes_and_syntax_errors_are_located(tmp_path: Path) -> None:
    clean = tmp_path / "P1_ok.ipynb"
    clean.write_text(json.dumps(nb([("code", "%load_ext autoreload\nimport math\nprint(math.pi)")])), encoding="utf-8")
    assert _run_leak(clean)[0] == 0
    broken = tmp_path / "P1_bad.ipynb"
    broken.write_text(json.dumps(nb([("code", "x = 1"), ("code", "def f(:\n    pass")])), encoding="utf-8")
    code, rep = _run_leak(broken)
    err = next(f for f in rep["findings"] if f["ruleId"] == "ML-SYNTAX-ERROR")
    assert code == 1 and err["cell_index"] == 1 and err["cell_line"] == 1


def test_ds_deliverable_rules_notebook_vs_python(validator) -> None:
    def ds_plan(fmt: str | None, outs: list[str], cmd: str) -> dict:
        plan = base_plan()
        extra = {"deliverable_format": fmt} if fmt else {}
        plan["phases"][1]["tasks"].append(task("P2-T2", "data-scientist", "Data Quality", outs, cmd, **extra))
        return plan

    sid = "SPEC-2026-101"
    nb_outs = [f"notebooks/{sid}/P2_modelo.ipynb", f"outputs/{sid}/P2_metrics.json"]
    assert validator.validate(ds_plan(None, nb_outs, f"{VN} notebooks/{sid}/P2_modelo.ipynb"), REPO_ROOT)[0] == []
    errs = validator.validate(ds_plan(None, ["src/data_products/science/m.py"], 'python -c "1"'), REPO_ROOT)[0]
    assert any("[R7]" in e and ".ipynb" in e for e in errs)  # padrão notebook sem .ipynb
    errs = validator.validate(ds_plan(None, nb_outs, 'python -c "1"'), REPO_ROOT)[0]
    assert any("verify_notebook.py" in e for e in errs)
    py_ok = ds_plan("python", ["src/data_products/science/m.py"], "uv run pytest tests/unit -q")
    assert validator.validate(py_ok, REPO_ROOT)[0] == []
    py_bad = ds_plan("python", ["notebooks/x.ipynb"], "uv run pytest -q")
    assert any("(python) exige .py" in e for e in validator.validate(py_bad, REPO_ROOT)[0])


GOOD_NOTEBOOK = nb([
    ("markdown", "# Contexto\nBaseado em KB-001."),
    ("code", "import json, os, pathlib, random\nassert os.environ.get('ANALYTICS_TEST_MODE') == '1'\nrandom.seed(42)"),
    ("markdown", "## Diagnóstico de Dados"),
    ("code", "amostra = [random.random() for _ in range(100)]"),
    ("markdown", "## Modelagem e Análise"),
    ("code", "media = sum(amostra) / len(amostra)"),
    ("markdown", "## Validação e Gráficos"),
    ("code", "assert 0 < media < 1"),
    ("markdown", "## Conclusões"),
    ("code", "out = pathlib.Path('outputs/SPEC-2026-300/P1_metrics.json')\nout.parent.mkdir(parents=True, exist_ok=True)\n"
             "out.write_text(json.dumps({'media': media}))"),
])


def _verify(cwd: Path, nb_rel: str, *extra: str) -> tuple[int, dict]:
    res = subprocess.run([sys.executable, str(VERIFY), nb_rel, "--fresh-kernel", *extra], cwd=cwd,
                         capture_output=True, text=True, timeout=240)
    return res.returncode, json.loads(res.stdout.strip().splitlines()[-1])


def test_verify_notebook_structural_checks_without_execution(tmp_path: Path) -> None:
    bad = nb([("markdown", "# Notas"), ("code", "x = 1")])
    p = tmp_path / "notebooks/SPEC-2026-300/P1_bad.ipynb"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(bad), encoding="utf-8")
    code, rep = _verify(tmp_path, "notebooks/SPEC-2026-300/P1_bad.ipynb", "--no-execute")
    assert code == 1 and any("diagnostico" in e for e in rep["errors"]) and any("KB-NNN" in e for e in rep["errors"])
    (tmp_path / "notebooks/SPEC-2026-300/P1_json.ipynb").write_text("{invalido", encoding="utf-8")
    assert _verify(tmp_path, "notebooks/SPEC-2026-300/P1_json.ipynb", "--no-execute")[0] == 1


def test_verify_notebook_clean_kernel_execution_timeout_and_metrics(tmp_path: Path) -> None:
    pytest.importorskip("nbclient")
    pytest.importorskip("ipykernel")
    d = tmp_path / "notebooks/SPEC-2026-300"
    d.mkdir(parents=True)
    (d / "P1_media.ipynb").write_text(json.dumps(GOOD_NOTEBOOK), encoding="utf-8")
    code, rep = _verify(tmp_path, "notebooks/SPEC-2026-300/P1_media.ipynb", "--timeout", "120")
    assert code == 0, rep
    assert json.loads((tmp_path / "outputs/SPEC-2026-300/P1_metrics.json").read_text(encoding="utf-8"))["media"] > 0

    no_metrics = json.loads(json.dumps(GOOD_NOTEBOOK))
    no_metrics["cells"][-1]["source"] = "pass"
    (d / "P1_sem_metricas.ipynb").write_text(json.dumps(no_metrics), encoding="utf-8")
    code, rep = _verify(tmp_path, "notebooks/SPEC-2026-300/P1_sem_metricas.ipynb")
    assert code == 1 and any("métricas não gerado" in e for e in rep["errors"])

    slow = json.loads(json.dumps(GOOD_NOTEBOOK))
    slow["cells"][3]["source"] = "import time\ntime.sleep(10)"
    (d / "P1_lento.ipynb").write_text(json.dumps(slow), encoding="utf-8")
    code, rep = _verify(tmp_path, "notebooks/SPEC-2026-300/P1_lento.ipynb", "--timeout", "2")
    assert code == 1 and any("timeout" in e for e in rep["errors"])


# ---------------------------------------------------------------------------
# Golden SPECs
# ---------------------------------------------------------------------------
GOLDEN_SPECS = ["spec_01_dama_auto_medallion", "spec_02_ds_stepped_lgpd", "spec_03_bi_fast_track"]


@pytest.mark.parametrize("name", GOLDEN_SPECS)
def test_golden_specs_are_valid_and_in_sync(name, validator, spec_cli) -> None:
    spec, plan_path = GOLDEN / f"{name}.md", GOLDEN / f"{name}.plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert errors == []
    assert spec_cli.check(spec, plan_path) == []
    assert spec_cli.validate_spec(spec)["valid"] is True


def test_golden_specs_cover_the_three_reference_shapes() -> None:
    load = lambda n: json.loads((GOLDEN / f"{n}.plan.json").read_text(encoding="utf-8"))  # noqa: E731
    g1, g2, g3 = (load(n) for n in GOLDEN_SPECS)
    assert g1["execution_mode"] == "auto" and g1["methodology"] == "dama-dmbok" and len(g1["phases"]) >= 2
    assert any(s["status"] == "accepted" for ph in g1["phases"] for s in ph["test_scenarios"])
    assert g2["lgpd_enabled"] is True and g2["execution_mode"] == "stepped"
    assert g2["phases"][0]["deliverable_format"] == "notebook" and g2["phases"][0]["handles_personal_data"] is True
    assert g2["phases"][1]["deliverable_format"] == "python"
    assert g3["ceremony"] == "fast-track" and len(g3["phases"]) == 1 and g3["phases"][0]["gate_mode"] == "auto"


def test_golden_spec_02_eval_notebook_with_magics_leakage_and_cpf(tmp_path: Path) -> None:
    """Eval do Golden 02: notebook P1 com magics + vazamento + CPF sintético em output."""
    cpf = generate_valid_cpf("987654321")
    nb_dict = json.loads(json.dumps(MAGIC_LEAKY))
    nb_dict["cells"][1]["outputs"] = [{"output_type": "stream", "name": "stdout", "text": [f"cliente {cpf}\n"]}]
    target = tmp_path / "notebooks" / "SPEC-2026-902" / "P1_propensao.ipynb"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(nb_dict), encoding="utf-8")
    code, rep = _run_leak(target)
    ids = {f["ruleId"] for f in rep["findings"]}
    assert code == 1 and "ML-LEAK-FIT-BEFORE-SPLIT" in ids and "ML-SYNTAX-ERROR" not in ids
    res = subprocess.run([sys.executable, str(SCAN), str(target.parent)], capture_output=True, text=True)
    assert res.returncode == 1 and json.loads(res.stdout)["counts"]["CPF"] == 1 and cpf not in res.stdout


def test_reference_spec_2026_001_is_valid_and_in_sync(validator, spec_cli) -> None:
    d = REPO_ROOT / "specs" / "active" / "SPEC-2026-001"
    assert validator.validate(json.loads((d / "plan.json").read_text(encoding="utf-8")), REPO_ROOT)[0] == []
    assert spec_cli.check(d / "SPEC.md", d / "plan.json") == []
