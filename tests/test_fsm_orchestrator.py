"""Marco 2 — FSM faseada (data_task_orchestrator.py): lock, loop único em phases[], trava SHA-256 de testes
`accepted`, circuit breaker localizado, gates humanos e final_integrity_check sem auditoria LLM redundante."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import base_plan, phase, task, write_spec_pair

EXISTS = 'python -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'{p}\').exists() else 1)"'


def run(fsm, ws: Path, *argv: str, capsys=None) -> tuple[int, dict]:
    code = fsm.main(["--root", str(ws), *argv])
    out = capsys.readouterr().out if capsys else ""
    return code, (json.loads(out) if out.strip() else {})


def lock(fsm, ws: Path, spec_id: str, capsys, review: bool = True) -> None:
    assert run(fsm, ws, "submit", "--spec-id", spec_id, capsys=capsys)[0] == 0
    if review:
        assert run(fsm, ws, "review", "--spec-id", spec_id, "--verdict", "APPROVED", capsys=capsys)[0] == 0
    code, res = run(fsm, ws, "approve", "--spec-id", spec_id, capsys=capsys)
    assert code == 0 and res["spec_status"] == "LOCKED", res


def file_plan(spec_id: str, **phase_overrides) -> dict:
    """Plano de 2 fases cujas tarefas concluem quando arquivos-marcadores existem."""
    plan = base_plan(spec_id)
    for ph in plan["phases"]:
        for t in ph["tasks"]:
            t["verification_cmd"] = EXISTS.format(p=t["artifacts_out"][0])
        ph.update(phase_overrides.get(ph["phase_id"], {}))
    return plan


def touch(ws: Path, rel: str) -> None:
    p = ws / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# artefato\n", encoding="utf-8")


def test_init_creates_synced_skeleton(fsm, workspace, capsys) -> None:
    code, _ = run(fsm, workspace, "init", "--spec-id", "SPEC-2026-200", "--title", "Nova demanda", capsys=capsys)
    assert code == 0
    d = workspace / "specs/active/SPEC-2026-200"
    assert {p.name for p in d.iterdir()} >= {"SPEC.md", "plan.json", "state.json", "reviews"}
    assert "# SPEC-2026-200 — Nova demanda" in (d / "SPEC.md").read_text(encoding="utf-8")
    code, res = run(fsm, workspace, "validate-plan", "--spec-id", "SPEC-2026-200", capsys=capsys)
    assert code == 1 and res["valid"] is False  # esqueleto ainda sem tarefas
    assert run(fsm, workspace, "init", "--spec-id", "SPEC-2026-200", "--title", "dup", capsys=capsys)[0] == 2


def test_clarification_gate_single_round(fsm, workspace, spec_cli, capsys) -> None:
    write_spec_pair(spec_cli, workspace, base_plan("SPEC-2026-201"))
    assert run(fsm, workspace, "clarify", "--spec-id", "SPEC-2026-201", "--questions", "6", capsys=capsys)[0] == 2
    assert run(fsm, workspace, "clarify", "--spec-id", "SPEC-2026-201", "--questions", "3", capsys=capsys)[0] == 0
    assert run(fsm, workspace, "submit", "--spec-id", "SPEC-2026-201", capsys=capsys)[0] == 2  # bloqueado
    assert run(fsm, workspace, "clarify", "--spec-id", "SPEC-2026-201", "--resolve", capsys=capsys)[0] == 0
    assert run(fsm, workspace, "clarify", "--spec-id", "SPEC-2026-201", "--questions", "1", capsys=capsys)[0] == 2


def test_standard_lock_requires_critic_and_review_circuit_breaker(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-202"
    spec_path, _ = write_spec_pair(spec_cli, workspace, base_plan(sid))
    assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[0] == 2  # sem submit/review
    for _ in range(2):
        assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 0
        run(fsm, workspace, "review", "--spec-id", sid, "--verdict", "REJECTED", capsys=capsys)
    state = json.loads((spec_path.parent / "state.json").read_text(encoding="utf-8"))
    assert state["plan_review"]["escalated"] is True and state["spec_status"] == "DRAFT"
    assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 2
    assert run(fsm, workspace, "submit", "--spec-id", sid, "--human-override", capsys=capsys)[0] == 0


def test_full_phased_execution_with_final_llm_audit_in_exception_mode(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-203"
    write_spec_pair(spec_cli, workspace, file_plan(sid))
    lock(fsm, workspace, sid, capsys)

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "IN_PROGRESS" and res["phase_state"] == "PHASE_EXECUTING"
    action = res["action_required"]
    assert action["kind"] == "dispatch_tasks"
    assert [i["task"] for i in action["detail"] if i["ready"]] == ["P1-T1"]

    touch(workspace, "src/data_products/engineering/a.py")
    touch(workspace, "contracts/a.odcs.yaml")
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P2" and res["phases"]["P1"]["state"] == "PHASE_COMPLETED"

    touch(workspace, "src/data_products/analytics/kpi.py")
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    # Fases sem revisão crítica -> auditoria final do governance-critic em modo exceção
    assert res["action_required"]["kind"] == "final_audit"
    assert run(fsm, workspace, "review", "--spec-id", sid, "--final", "--verdict", "APPROVED", capsys=capsys)[0] == 0
    code, res = run(fsm, workspace, "status", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "COMPLETED"
    events = (workspace / "ops/telemetry/events.jsonl").read_text(encoding="utf-8")
    assert "PHASE_COMPLETED" in events and "FINAL_AUDIT_REQUIRED" in events


def test_all_phases_critic_reviewed_skip_redundant_final_llm_audit(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-204"
    plan = file_plan(sid)
    for ph in plan["phases"]:
        ph["validation_flow"]["require_critic_review"] = True
    write_spec_pair(spec_cli, workspace, plan)
    for rel in ("src/data_products/engineering/a.py", "contracts/a.odcs.yaml", "src/data_products/analytics/kpi.py"):
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)
    reviews = workspace / "specs/active" / sid / "reviews"
    for pid in ("P1", "P2"):
        code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
        assert res["action_required"]["kind"] == "phase_review" and res["current_phase"] == pid
        (reviews / f"phase_{pid}_report.md").write_text("ok\n", encoding="utf-8")
        rel = f"specs/active/{sid}/reviews/phase_{pid}_report.md"
        assert run(fsm, workspace, "review", "--spec-id", sid, "--phase", pid, "--verdict", "APPROVED",
                   "--report", rel, capsys=capsys)[0] == 0
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "COMPLETED"
    assert res["final"]["llm_audit_skipped"] is True and res["final"]["state"] == "PASSED"


def test_accepted_scenarios_are_scaffolded_frozen_and_tamper_triggers_localized_breaker(
        fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-205"
    plan = file_plan(sid)
    plan["phases"][1]["test_scenarios"] = [{
        "id": "TS-P2-01", "status": "accepted", "type": "semantic_reconciliation", "given": "KPI calculado",
        "when": "Teste roda", "then": "Teste passa", "mapped_test_file": "tests/phase_p2/test_kpi.py::test_kpi_ok"}]
    plan["phases"][1]["max_phase_retries"] = 1
    write_spec_pair(spec_cli, workspace, plan)
    for rel in ("src/data_products/engineering/a.py", "contracts/a.odcs.yaml", "src/data_products/analytics/kpi.py"):
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P2" and res["action_required"]["kind"] == "scaffold_tests"
    assert res["action_required"]["skill"] == "bdd-test-scaffolding"

    test_file = workspace / "tests/phase_p2/test_kpi.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text('def test_kpi_ok():\n    """Given/When/Then"""\n    assert True\n', encoding="utf-8")
    state_path = workspace / "specs/active" / sid / "state.json"

    # Executor adultera o teste congelado antes da validação
    original_step = fsm.step

    def tamper_after_freeze(ctx, state, plan_):
        out = original_step(ctx, state, plan_)
        if state["phases"]["P2"].get("test_hashes") and "tampered" not in state:
            state["tampered"] = True
            test_file.write_text("def test_kpi_ok():\n    assert 1 == 1  # enfraquecido\n", encoding="utf-8")
        return out

    fsm.step = tamper_after_freeze
    try:
        code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    finally:
        fsm.step = original_step
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert list(state["phases"]["P2"]["test_hashes"]) == ["tests/phase_p2/test_kpi.py"]
    assert state["phases"]["P2"]["last_failure"]["check"] == "test_hash_mismatch"
    assert code == 1

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["phases"]["P2"]["state"] == "CIRCUIT_BREAKER_TRIGGERED"
    assert res["phases"]["P1"]["state"] == "PHASE_COMPLETED"  # fases anteriores preservadas
    assert res["action_required"]["kind"] == "circuit_breaker"

    # revise preserva P1 e reabre P2 para replanejamento
    assert run(fsm, workspace, "revise", "--spec-id", sid, "--reason", "teste adulterado", capsys=capsys)[0] == 0
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["phases"]["P1"]["state"] == "PHASE_COMPLETED" and state["phases"]["P2"]["state"] == "PHASE_PENDING"


def test_failing_base_check_retries_then_breaks(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-206"
    plan = file_plan(sid)
    plan["phases"][0]["validation_flow"]["base_checks"] = [EXISTS.format(p="outputs/never.json")]
    plan["phases"][0]["max_phase_retries"] = 2
    write_spec_pair(spec_cli, workspace, plan)
    touch(workspace, "src/data_products/engineering/a.py")
    touch(workspace, "contracts/a.odcs.yaml")
    lock(fsm, workspace, sid, capsys)
    kinds = [run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)[1]["action_required"]["kind"] for _ in range(3)]
    assert kinds == ["phase_failed", "phase_failed", "circuit_breaker"]


def test_human_checkpoint_pauses_until_approved(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-207"
    plan = file_plan(sid, P1={"gate_mode": "human_checkpoint"})
    write_spec_pair(spec_cli, workspace, plan)
    for rel in ("src/data_products/engineering/a.py", "contracts/a.odcs.yaml"):
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["phase_state"] == "WAITING_HUMAN_APPROVAL" and res["action_required"]["kind"] == "phase_approval"
    code, res = run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)
    assert res["phases"]["P1"]["state"] == "PHASE_COMPLETED" and res["current_phase"] == "P2"


def test_fast_track_single_phase_completes_deterministically(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-208"
    plan = base_plan(sid, ceremony="fast-track")
    plan["triage_assessment"].update(modifies_existing_artifact_only=True, no_new_ml_model_or_gold_table=True,
                                     creates_new_data_product=False, crosses_multiple_domains=False)
    domains = [c["domain"] for c in plan["methodology_coverage"]]
    plan["phases"] = [phase("P1", [task("P1-T1", "analytics-bi-engineer", "Data Quality",
                                        ["src/data_products/analytics/m.tmdl"], 'python -c "print(1)"')], domains)]
    write_spec_pair(spec_cli, workspace, plan)
    code, res = run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)  # sem submit/review
    assert code == 0 and res["spec_status"] == "LOCKED"
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "COMPLETED" and res["final"]["llm_audit_skipped"] is True


def test_plan_tampering_after_lock_is_detected(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-209"
    _, plan_path = write_spec_pair(spec_cli, workspace, file_plan(sid))
    lock(fsm, workspace, sid, capsys)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["phases"][0]["tasks"][0]["verification_cmd"] = 'python -c "print(0)"'
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert code == 1 and res["action_required"]["kind"] == "plan_tampered"


def test_commands_outside_allowlist_or_blocked_by_gate_never_run(fsm, workspace, spec_cli) -> None:
    ctx = fsm.Ctx(workspace, "SPEC-2026-210")
    assert fsm.run_cmd(ctx, "bash -c 'echo hi'")[0] == 126
    assert fsm.run_cmd(ctx, 'python -c "import os" && terraform destroy')[0] == 126
    assert fsm.run_cmd(ctx, 'python -c "print(42)"') == (0, "42\n")


@pytest.mark.parametrize("cmd", ["accept-scenarios", "dismiss-scenarios"])
def test_scenario_cli_updates_plan_and_spec(fsm, workspace, spec_cli, capsys, cmd) -> None:
    sid = "SPEC-2026-211"
    plan = base_plan(sid)
    plan["phases"][0]["test_scenarios"] = [{"id": "TS-P1-01", "status": "suggested", "type": "data_invariant",
                                            "given": "Massa sintética", "when": "Pipeline roda", "then": "Sem nulos"}]
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, plan)
    assert run(fsm, workspace, cmd, "--spec-id", sid, "--ids", "TS-P1-01", capsys=capsys)[0] == 0
    sc = json.loads(plan_path.read_text(encoding="utf-8"))["phases"][0]["test_scenarios"][0]
    expected = "accepted" if cmd == "accept-scenarios" else "dismissed"
    assert sc["status"] == expected
    if expected == "accepted":
        assert sc["mapped_test_file"].startswith("tests/phase_p1/")
    assert spec_cli.check(spec_path, plan_path) == []
