"""FSM faseada (data_task_orchestrator.py): lock, loop único em phases[], trava SHA-256 de testes `accepted`
isolados por SPEC, circuit breaker localizado, semântica stepped/auto, veredito atrelado ao plano, status exclusivo
da FSM e final_integrity_check sem auditoria LLM redundante (inclui regressões da revisão sistêmica)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import base_plan, phase, task, write_report, write_spec_pair

EXISTS = 'python -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'{p}\').exists() else 1)"'


def run(fsm, ws: Path, *argv: str, capsys=None) -> tuple[int, dict]:
    code = fsm.main(["--root", str(ws), *argv])
    out = capsys.readouterr().out if capsys else ""
    return code, (json.loads(out) if out.strip() else {})


def review(fsm, ws: Path, sid: str, verdict: str, *extra: str, capsys, name: str = "plan_review.md") -> int:
    rel = write_report(ws, sid, name)
    return run(fsm, ws, "review", "--spec-id", sid, "--verdict", verdict, "--report", rel, *extra, capsys=capsys)[0]


def lock(fsm, ws: Path, spec_id: str, capsys) -> None:
    assert run(fsm, ws, "submit", "--spec-id", spec_id, capsys=capsys)[0] == 0
    assert review(fsm, ws, spec_id, "APPROVED", capsys=capsys) == 0
    code, res = run(fsm, ws, "approve", "--spec-id", spec_id, capsys=capsys)
    assert code == 0 and res["spec_status"] == "LOCKED", res


def file_plan(spec_id: str, mode: str = "auto", **phase_overrides) -> dict:
    """Plano de 2 fases cujas tarefas concluem quando arquivos-marcadores existem."""
    plan = base_plan(spec_id, execution_mode=mode)
    for ph in plan["phases"]:
        for t in ph["tasks"]:
            t["verification_cmd"] = EXISTS.format(p=t["artifacts_out"][0])
        ph.update(phase_overrides.get(ph["phase_id"], {}))
    return plan


def fast_track(spec_id: str, scenarios: list | None = None) -> dict:
    plan = base_plan(spec_id, ceremony="fast-track")
    plan["triage_assessment"].update(modifies_existing_artifact_only=True, no_new_ml_model_or_gold_table=True,
                                     creates_new_data_product=False, crosses_multiple_domains=False)
    domains = [c["domain"] for c in plan["methodology_coverage"]]
    plan["phases"] = [phase("P1", [task("P1-T1", "analytics-bi-engineer", "Data Quality",
                                        ["src/data_products/analytics/m.tmdl"], 'python -c "print(1)"')], domains,
                            test_scenarios=scenarios or [])]
    return plan


def touch(ws: Path, rel: str, content: str = "# artefato\n") -> None:
    p = ws / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


ALL_ARTIFACTS = ("src/data_products/engineering/a.py", "contracts/a.odcs.yaml", "src/data_products/analytics/kpi.py")


def test_init_creates_synced_skeleton(fsm, workspace, capsys) -> None:
    code, _ = run(fsm, workspace, "init", "--spec-id", "SPEC-2026-200", "--title", "Nova demanda", capsys=capsys)
    assert code == 0
    d = workspace / "specs/active/SPEC-2026-200"
    assert {p.name for p in d.iterdir()} >= {"SPEC.md", "plan.json", "state.json", "reviews", "plan.sync.json"}
    assert "# SPEC-2026-200 — Nova demanda" in (d / "SPEC.md").read_text(encoding="utf-8")
    code, res = run(fsm, workspace, "validate-plan", "--spec-id", "SPEC-2026-200", capsys=capsys)
    assert code == 1 and res["valid"] is False  # esqueleto ainda sem tarefas
    assert run(fsm, workspace, "init", "--spec-id", "SPEC-2026-200", "--title", "dup", capsys=capsys)[0] == 2


def test_clarification_gate_single_round_and_only_in_draft(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-201"
    write_spec_pair(spec_cli, workspace, base_plan(sid))
    assert run(fsm, workspace, "clarify", "--spec-id", sid, "--questions", "6", capsys=capsys)[0] == 2
    assert run(fsm, workspace, "clarify", "--spec-id", sid, "--questions", "3", capsys=capsys)[0] == 0
    assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 2  # bloqueado
    assert run(fsm, workspace, "clarify", "--spec-id", sid, "--resolve", capsys=capsys)[0] == 0
    assert run(fsm, workspace, "clarify", "--spec-id", sid, "--questions", "1", capsys=capsys)[0] == 2


def test_clarify_after_lock_is_rejected_without_touching_plan(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-213"
    _, plan_path = write_spec_pair(spec_cli, workspace, fast_track(sid))
    assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[0] == 0
    before = plan_path.read_text(encoding="utf-8")
    assert run(fsm, workspace, "clarify", "--spec-id", sid, "--questions", "1", capsys=capsys)[0] == 2
    assert plan_path.read_text(encoding="utf-8") == before


def test_submit_requires_intake_and_grounding(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-214"
    write_spec_pair(spec_cli, workspace, base_plan(sid), complete=False)
    code, res = run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)
    errors = " ".join(res["errors"])
    assert code == 1 and "[INTAKE]" in errors and "[GROUNDING]" in errors


def test_standard_lock_requires_critic_and_review_circuit_breaker(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-202"
    spec_path, _ = write_spec_pair(spec_cli, workspace, base_plan(sid))
    assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[0] == 2  # sem submit/review
    assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 0
    # Veredito sem parecer escrito é recusado
    assert run(fsm, workspace, "review", "--spec-id", sid, "--verdict", "APPROVED", capsys=capsys)[0] == 2
    review(fsm, workspace, sid, "REJECTED", capsys=capsys)
    assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 0
    review(fsm, workspace, sid, "REJECTED", capsys=capsys)
    state = json.loads((spec_path.parent / "state.json").read_text(encoding="utf-8"))
    assert state["plan_review"]["escalated"] is True and state["spec_status"] == "DRAFT"
    assert run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)[0] == 2
    assert run(fsm, workspace, "submit", "--spec-id", sid, "--human-override", capsys=capsys)[0] == 0


def test_critic_verdict_is_bound_to_the_reviewed_plan(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-215"
    _, plan_path = write_spec_pair(spec_cli, workspace, base_plan(sid))
    run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)
    review(fsm, workspace, sid, "APPROVED", capsys=capsys)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["phases"][0]["tasks"][0]["definition_of_done"] = "Critério alterado depois da revisão do critic."
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    code, _ = run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)
    assert code == 2 and json.loads(plan_path.read_text(encoding="utf-8"))["status"] == "IN_REVIEW"
    review(fsm, workspace, sid, "APPROVED", capsys=capsys)  # nova revisão sobre o plano atual
    assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[1]["spec_status"] == "LOCKED"


def test_status_is_owned_by_the_fsm(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-216"
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, base_plan(sid))
    run(fsm, workspace, "status", "--spec-id", sid, capsys=capsys)
    spec_path.write_text(spec_path.read_text(encoding="utf-8").replace("status: DRAFT", "status: LOCKED", 1),
                         encoding="utf-8")
    with pytest.raises(spec_cli.SyncError):
        spec_cli.sync(spec_path, plan_path, "from-spec")
    # Edição direta do plan.json também é detectada pela FSM
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["status"] = "LOCKED"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    code, res = run(fsm, workspace, "submit", "--spec-id", sid, capsys=capsys)
    assert code == 1 and any("[STATUS]" in e for e in res["errors"])


def test_full_auto_execution_with_final_llm_audit_in_exception_mode(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-203"
    write_spec_pair(spec_cli, workspace, file_plan(sid))
    lock(fsm, workspace, sid, capsys)

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "IN_PROGRESS" and res["phase_state"] == "PHASE_EXECUTING"
    action = res["action_required"]
    assert action["kind"] == "dispatch_tasks"
    assert [i["task"] for i in action["detail"] if i["ready"]] == ["P1-T1"]

    touch(workspace, ALL_ARTIFACTS[0])
    touch(workspace, ALL_ARTIFACTS[1])
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P2" and res["phases"]["P1"]["state"] == "PHASE_COMPLETED"

    touch(workspace, ALL_ARTIFACTS[2])
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["action_required"]["kind"] == "final_audit"
    assert review(fsm, workspace, sid, "APPROVED", "--final", capsys=capsys, name="final_audit.md") == 0
    code, res = run(fsm, workspace, "status", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "COMPLETED"
    events = (workspace / "ops/telemetry/events.jsonl").read_text(encoding="utf-8")
    assert "PHASE_COMPLETED" in events and "FINAL_AUDIT_REQUIRED" in events


def test_rejected_final_audit_has_a_remediation_path(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-217"
    write_spec_pair(spec_cli, workspace, file_plan(sid))
    for rel in ALL_ARTIFACTS:
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)
    assert run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)[1]["action_required"]["kind"] == "final_audit"
    review(fsm, workspace, sid, "REJECTED", "--final", capsys=capsys, name="final_audit.md")
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert code == 1 and res["action_required"]["kind"] == "final_audit_rejected"

    assert run(fsm, workspace, "revise", "--spec-id", sid, "--reopen", "P2", capsys=capsys)[0] == 0
    state = json.loads((workspace / "specs/active" / sid / "state.json").read_text(encoding="utf-8"))
    assert state["phases"]["P1"]["state"] == "PHASE_COMPLETED" and state["phases"]["P2"]["state"] == "PHASE_PENDING"
    assert state["final"] == {}
    lock(fsm, workspace, sid, capsys)
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["phases"]["P2"]["state"] == "PHASE_COMPLETED" and res["action_required"]["kind"] == "final_audit"


def test_all_phases_critic_reviewed_skip_redundant_final_llm_audit(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-204"
    plan = file_plan(sid)
    for ph in plan["phases"]:
        ph["validation_flow"]["require_critic_review"] = True
    write_spec_pair(spec_cli, workspace, plan)
    for rel in ALL_ARTIFACTS:
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)
    for pid in ("P1", "P2"):
        code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
        assert res["action_required"]["kind"] == "phase_review" and res["current_phase"] == pid
        assert review(fsm, workspace, sid, "APPROVED", "--phase", pid, capsys=capsys,
                      name=f"phase_{pid}_report.md") == 0
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["spec_status"] == "COMPLETED"
    assert res["final"]["llm_audit_skipped"] is True and res["final"]["state"] == "PASSED"


def test_stepped_mode_pauses_for_human_approval_after_every_phase(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-218"
    write_spec_pair(spec_cli, workspace, file_plan(sid, mode="stepped"))  # gates declarados como `auto`
    for rel in ALL_ARTIFACTS:
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P1" and res["phase_state"] == "WAITING_HUMAN_APPROVAL"
    assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[1]["current_phase"] == "P2"
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P2" and res["phase_state"] == "WAITING_HUMAN_APPROVAL"


def test_accepted_scenarios_are_scaffolded_frozen_and_tamper_triggers_localized_breaker(
        fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-205"
    plan = file_plan(sid)
    mapped = f"tests/specs/{sid}/phase_p2/test_kpi.py::test_kpi_ok"
    plan["phases"][1]["test_scenarios"] = [{
        "id": "TS-P2-01", "status": "accepted", "type": "semantic_reconciliation", "given": "KPI calculado",
        "when": "Teste roda", "then": "Teste passa", "mapped_test_file": mapped}]
    plan["phases"][1]["max_phase_retries"] = 1
    write_spec_pair(spec_cli, workspace, plan)
    for rel in ALL_ARTIFACTS:
        touch(workspace, rel)
    lock(fsm, workspace, sid, capsys)

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["current_phase"] == "P2" and res["action_required"]["kind"] == "scaffold_tests"
    assert res["action_required"]["owner"] == "governance-critic"
    assert res["action_required"]["detail"]["dir"] == f"tests/specs/{sid}/phase_p2"

    test_file = workspace / f"tests/specs/{sid}/phase_p2/test_kpi.py"
    touch(workspace, test_file.relative_to(workspace).as_posix(),
          'def test_kpi_ok():\n    """Given/When/Then"""\n    assert True\n')
    state_path = workspace / "specs/active" / sid / "state.json"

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
    assert list(state["phases"]["P2"]["test_hashes"]) == [f"tests/specs/{sid}/phase_p2/test_kpi.py"]
    assert state["phases"]["P2"]["last_failure"]["check"] == "test_hash_mismatch"
    assert code == 1

    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["phases"]["P2"]["state"] == "CIRCUIT_BREAKER_TRIGGERED"
    assert res["phases"]["P1"]["state"] == "PHASE_COMPLETED"  # fases anteriores preservadas
    assert res["action_required"]["kind"] == "circuit_breaker"

    assert run(fsm, workspace, "revise", "--spec-id", sid, "--reason", "teste adulterado", capsys=capsys)[0] == 0
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["phases"]["P1"]["state"] == "PHASE_COMPLETED" and state["phases"]["P2"]["state"] == "PHASE_PENDING"


def test_phase_tests_of_different_specs_never_collide(fsm, workspace, spec_cli, capsys) -> None:
    def scen(sid: str, fn: str) -> list:
        return [{"id": "TS-P1-01", "status": "accepted", "type": "data_invariant", "given": "Massa sintética",
                 "when": "Pipeline roda", "then": "Sem duplicidade",
                 "mapped_test_file": f"tests/specs/{sid}/phase_p1/{fn}.py::{fn}"}]

    a, b = "SPEC-2026-221", "SPEC-2026-222"
    for sid in (a, b):
        write_spec_pair(spec_cli, workspace, fast_track(sid, scen(sid, "test_case")))
        assert run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)[0] == 0
    touch(workspace, f"tests/specs/{a}/phase_p1/test_case.py", "def test_case():\n    assert True\n")
    res = run(fsm, workspace, "next", "--spec-id", a, "--max-steps", "3", capsys=capsys)[1]
    assert res["phase_state"] == "PHASE_EXECUTING"  # testes de A congelados
    # B grava um teste com o MESMO nome de arquivo, ainda vermelho (TDD)
    touch(workspace, f"tests/specs/{b}/phase_p1/test_case.py", "def test_case():\n    assert False\n")
    res = run(fsm, workspace, "next", "--spec-id", a, capsys=capsys)[1]
    assert res["spec_status"] == "COMPLETED"  # sem falso positivo de adulteração nem teste alheio


def test_failing_base_check_retries_then_breaks(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-206"
    plan = file_plan(sid)
    plan["phases"][0]["validation_flow"]["base_checks"] = [EXISTS.format(p="outputs/never.json")]
    plan["phases"][0]["max_phase_retries"] = 2
    write_spec_pair(spec_cli, workspace, plan)
    touch(workspace, ALL_ARTIFACTS[0])
    touch(workspace, ALL_ARTIFACTS[1])
    lock(fsm, workspace, sid, capsys)
    kinds = [run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)[1]["action_required"]["kind"]
             for _ in range(3)]
    assert kinds == ["phase_failed", "phase_failed", "circuit_breaker"]


def test_human_checkpoint_in_auto_mode_pauses_until_approved(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-207"
    write_spec_pair(spec_cli, workspace, file_plan(sid, P1={"gate_mode": "human_checkpoint"}))
    touch(workspace, ALL_ARTIFACTS[0])
    touch(workspace, ALL_ARTIFACTS[1])
    lock(fsm, workspace, sid, capsys)
    code, res = run(fsm, workspace, "next", "--spec-id", sid, capsys=capsys)
    assert res["phase_state"] == "WAITING_HUMAN_APPROVAL" and res["action_required"]["kind"] == "phase_approval"
    code, res = run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)
    assert res["phases"]["P1"]["state"] == "PHASE_COMPLETED" and res["current_phase"] == "P2"


def test_fast_track_single_phase_completes_deterministically(fsm, workspace, spec_cli, capsys) -> None:
    sid = "SPEC-2026-208"
    write_spec_pair(spec_cli, workspace, fast_track(sid))
    code, res = run(fsm, workspace, "approve", "--spec-id", sid, capsys=capsys)  # sem submit/review
    assert code == 0 and res["spec_status"] == "LOCKED"
    assert json.loads((workspace / "specs/active" / sid / "budget.json").read_text())["tool_calls"] == 0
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


def test_commands_outside_allowlist_or_blocked_by_gate_never_run(fsm, workspace) -> None:
    ctx = fsm.Ctx(workspace, "SPEC-2026-210")
    assert fsm.run_cmd(ctx, "bash -c 'echo hi'")[0] == 126
    assert fsm.run_cmd(ctx, 'python -c "import os" && terraform destroy')[0] == 126
    assert fsm.run_cmd(ctx, 'python -c "print(42)"') == (0, "42\n")


def test_internal_commands_do_not_depend_on_plan_allowlist(fsm, workspace) -> None:
    (workspace / ".agents" / "org").mkdir()
    (workspace / ".agents" / "org" / "config.json").write_text(
        json.dumps({"execution": {"allowed_check_prefixes": ["uv run"]}}), encoding="utf-8")
    ctx = fsm.Ctx(workspace, "SPEC-2026-212")
    assert ctx.config["execution"]["allowed_check_prefixes"] == ["uv run"]
    assert fsm.run_cmd(ctx, 'python -c "print(1)"')[0] == 126  # comando do plano: allowlist da organização vale
    touch(workspace, "tests/specs/SPEC-2026-212/phase_p1/test_ok.py", "def test_ok():\n    assert True\n")
    assert fsm.run_phase_tests(ctx, "tests/specs/SPEC-2026-212/phase_p1")[0] == 0  # interno: independe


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
        assert sc["mapped_test_file"] == f"tests/specs/{sid}/phase_p1/test_ts_p1_01.py::test_ts_p1_01"
    assert spec_cli.check(spec_path, plan_path) == []
