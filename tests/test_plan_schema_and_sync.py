"""Marco 2 — contrato único phases[] (validate_plan.py) e SSOT SPEC.md <-> plan.json (spec_cli.py sync)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from tests.conftest import REPO_ROOT, WORKFLOWS, base_plan, phase, task, write_spec_pair

SCHEMA = json.loads((REPO_ROOT / "specs" / "schemas" / "plan.schema.json").read_text(encoding="utf-8"))


def test_schema_is_unified_on_phases() -> None:
    props = SCHEMA["properties"]
    assert SCHEMA["properties"]["schema_version"]["const"] == "2.2"
    assert "phases" in SCHEMA["required"] and "tasks" not in props
    phase_props = props["phases"]["items"]["properties"]
    assert "methodology_domains" in phase_props and "test_scenarios" in phase_props
    assert "dama" not in json.dumps(SCHEMA).lower()  # agnóstico de metodologia


def test_valid_plan_passes_cli(tmp_path, validator) -> None:
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(base_plan()), encoding="utf-8")
    res = subprocess.run([sys.executable, str(WORKFLOWS / "validate_plan.py"), str(p), "--root", str(REPO_ROOT)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout
    assert json.loads(res.stdout)["valid"] is True


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda p: p["phases"][0]["tasks"][0].update(depends_on=["P1-T2"]), "[R2]"),
        (lambda p: p["phases"][0]["tasks"][0].update(depends_on=["P2-T1"]), "[R1]"),
        (lambda p: p["phases"][0]["tasks"][0].update(depends_on=["P1-T9"]), "[R1]"),
        (lambda p: p["phases"][0]["tasks"][1].update(depends_on=[], artifacts_out=["src/data_products/engineering/a.py"]),
         "[R3]"),
        (lambda p: p["phases"][0]["tasks"][0].update(verification_cmd="bash -c 'rm -rf /'"), "[CMD]"),
        (lambda p: p.update(unexpected=True), "campo não permitido"),
        (lambda p: p.update(spec_id="SPEC-001"), "padrão"),
    ],
)
def test_semantic_rules_reject_bad_plans(validator, mutate, expected) -> None:
    plan = base_plan()
    mutate(plan)
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert any(expected in e for e in errors), errors


def test_dependent_tasks_may_share_artifacts(validator) -> None:
    plan = base_plan()
    plan["phases"][0]["tasks"][1]["artifacts_out"] = ["src/data_products/engineering/a.py"]  # P1-T2 depende de P1-T1
    assert validator.validate(plan, REPO_ROOT)[0] == []


def test_scenarios_are_strictly_optional(validator) -> None:
    plan = base_plan()
    plan["phases"][0]["test_scenarios"] = [
        {"id": "TS-P1-01", "status": "suggested", "type": "data_invariant", "given": "Massa sintética",
         "when": "Pipeline roda", "then": "Sem duplicidade"},
        {"id": "TS-P1-02", "status": "dismissed", "type": "adversarial_edge", "given": "Tabela vazia",
         "when": "Pipeline roda", "then": "Falha segura"},
    ]
    assert validator.validate(plan, REPO_ROOT)[0] == []
    plan["phases"][0]["test_scenarios"][0]["status"] = "accepted"
    assert any("[R6]" in e for e in validator.validate(plan, REPO_ROOT)[0])
    plan["phases"][0]["test_scenarios"][0]["mapped_test_file"] = "tests/specs/SPEC-2026-101/phase_p2/test_x.py::test_a"
    assert any("tests/specs/SPEC-2026-101/phase_p1/" in e for e in validator.validate(plan, REPO_ROOT)[0])
    plan["phases"][0]["test_scenarios"][0]["mapped_test_file"] = "tests/specs/SPEC-2026-101/phase_p1/test_x.py::test_a"
    assert validator.validate(plan, REPO_ROOT)[0] == []


def _fast_track_plan() -> dict:
    plan = base_plan(ceremony="fast-track")
    plan["triage_assessment"].update(modifies_existing_artifact_only=True, no_new_ml_model_or_gold_table=True,
                                     creates_new_data_product=False, crosses_multiple_domains=False)
    p1 = plan["phases"][0]
    p1["methodology_domains"] = [c["domain"] for c in plan["methodology_coverage"]]
    plan["phases"] = [p1]
    return plan


def test_fast_track_boolean_triage(validator) -> None:
    plan = _fast_track_plan()
    assert validator.validate(plan, REPO_ROOT)[0] == []
    bad = _fast_track_plan()
    bad["triage_assessment"]["involves_statistical_modeling_or_ml"] = True
    assert any("ceremony forçada: standard" in e for e in validator.validate(bad, REPO_ROOT)[0])
    bad = _fast_track_plan()
    bad["phases"][0]["gate_mode"] = "human_checkpoint"
    bad["phases"][0]["validation_flow"]["require_critic_review"] = True
    bad["phases"][0]["tasks"].append(task("P1-T3", "data-engineer", "Data Quality", ["x.py"], 'python -c "1"'))
    errs = " ".join(validator.validate(bad, REPO_ROOT)[0])
    for expected in ("gate_mode='auto'", "require_critic_review=false", "no máximo 2 tarefas"):
        assert expected in errs
    bad = _fast_track_plan()
    bad["phases"].append(phase("P2", [task("P2-T1", "data-engineer", "Data Quality", ["y.py"], 'python -c "1"')],
                               ["Data Quality"]))
    assert any("exatamente 1 fase" in e for e in validator.validate(bad, REPO_ROOT)[0])


# ---------------------------------------------------------------------------
# SSOT
# ---------------------------------------------------------------------------
def _scenario_plan() -> dict:
    plan = base_plan()
    plan["phases"][0]["test_scenarios"] = [
        {"id": "TS-P1-01", "status": "suggested", "type": "data_invariant", "given": "Dois carregamentos iguais",
         "when": "Pipeline reprocessa", "then": "Nenhuma chave duplicada"}
    ]
    return plan


def test_sync_check_detects_divergence_and_sync_from_spec_updates_plan(workspace, spec_cli) -> None:
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, _scenario_plan())
    assert spec_cli.check(spec_path, plan_path) == []

    time.sleep(0.01)
    text = spec_path.read_text(encoding="utf-8")
    row = next(ln for ln in text.splitlines() if ln.startswith("| `TS-P1-01`"))
    new_row = row.replace("`suggested`", "`accepted`").replace("| — |", "| `tests/specs/SPEC-2026-101/phase_p1/test_keys.py::test_unique` |")
    spec_path.write_text(text.replace(row, new_row), encoding="utf-8")
    os.utime(spec_path, (time.time() + 5, time.time() + 5))

    cli = [sys.executable, str(WORKFLOWS / "spec_cli.py"), "sync", "--root", str(workspace), "--spec-id",
           "SPEC-2026-101"]
    assert subprocess.run([*cli, "--check"], capture_output=True, text=True).returncode == 1
    res = subprocess.run(cli, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["direction"] == "from-spec"
    sc = json.loads(plan_path.read_text(encoding="utf-8"))["phases"][0]["test_scenarios"][0]
    assert sc["status"] == "accepted" and sc["mapped_test_file"] == "tests/specs/SPEC-2026-101/phase_p1/test_keys.py::test_unique"
    assert subprocess.run([*cli, "--check"], capture_output=True, text=True).returncode == 0


def test_sync_from_plan_and_phase_metadata(workspace, spec_cli) -> None:
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, _scenario_plan())
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["phases"][1]["gate_mode"] = "human_checkpoint"
    plan["phases"][0]["test_scenarios"][0]["status"] = "dismissed"
    plan["execution_mode"] = "auto"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    assert spec_cli.check(spec_path, plan_path)
    res = spec_cli.sync(spec_path, plan_path, "from-plan")
    assert res["synced"] is True
    text = spec_path.read_text(encoding="utf-8")
    assert "execution_mode: auto" in text and "`dismissed`" in text and "`human_checkpoint`" in text

    # Edição de metadados de fase no SPEC.md também é propagada
    text = text.replace("| `P2` | `Fase P2 de teste` |", "| `P2` | `Fase P2 renomeada` |")
    spec_path.write_text(text, encoding="utf-8")
    spec_cli.sync(spec_path, plan_path, "from-spec")
    assert json.loads(plan_path.read_text(encoding="utf-8"))["phases"][1]["name"] == "Fase P2 renomeada"


def test_structural_changes_in_spec_md_are_rejected(workspace, spec_cli) -> None:
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, base_plan())
    text = spec_path.read_text(encoding="utf-8")
    p2 = next(ln for ln in text.splitlines() if ln.startswith("| `P2`"))
    spec_path.write_text(text.replace(p2, p2 + "\n" + p2.replace("`P2`", "`P3`")), encoding="utf-8")
    with pytest.raises(spec_cli.SyncError):
        spec_cli.sync(spec_path, plan_path, "from-spec")
    bad = text.replace("`human_checkpoint`", "`sometimes`") if "`human_checkpoint`" in text else text.replace(
        "| `auto` |", "| `sometimes` |", 1)
    spec_path.write_text(bad, encoding="utf-8")
    with pytest.raises(spec_cli.SyncError):
        spec_cli.sync(spec_path, plan_path, "from-spec")


def test_spec_lock_fails_when_out_of_sync(workspace, spec_cli, fsm) -> None:
    plan = _fast_track_plan()
    plan["spec_id"] = "SPEC-2026-102"
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, plan)
    text = spec_path.read_text(encoding="utf-8")
    spec_path.write_text(text.replace("execution_mode: stepped", "execution_mode: auto"), encoding="utf-8")
    ctx = fsm.Ctx(workspace, "SPEC-2026-102")
    res = fsm.cmd_approve(ctx, None)
    assert res["_exit"] == 1 and any(e.startswith("[SSOT]") for e in res["errors"])
    assert json.loads(plan_path.read_text(encoding="utf-8"))["status"] == "DRAFT"
    # Após sincronizar, o lock (fast-track, sem revisão crítica) é permitido
    spec_cli.sync(spec_path, plan_path, "from-spec")
    assert fsm.cmd_approve(ctx, None).get("_exit", 0) == 0
    assert json.loads(plan_path.read_text(encoding="utf-8"))["status"] == "LOCKED"
    assert "status: LOCKED" in spec_path.read_text(encoding="utf-8")
