"""Regressões da revisão sistêmica (R-01..R-14; ver docs/migration/v2.2-analise-e-ajustes.md §5)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, base_plan, fill_spec_content, generate_valid_cpf, load_module, write_spec_pair

GATE = load_module("t_rev_gate", REPO_ROOT / ".agents/hooks/security_gate.py")
POLICY = json.loads((REPO_ROOT / "ops/governance/policy.json").read_text(encoding="utf-8"))
CONFIG = json.loads((REPO_ROOT / ".agents/config.json").read_text(encoding="utf-8"))
ORCH = "python .agents/workflows/data_task_orchestrator.py"


# R-01 ----------------------------------------------------------------------
@pytest.mark.parametrize("cmd, rule", [
    (f"{ORCH} approve --spec-id SPEC-2026-001", "FSM-HITL-APPROVE"),
    (f"{ORCH} submit --spec-id SPEC-2026-001 --human-override", "FSM-HITL-OVERRIDE"),
    (f"{ORCH} revise --spec-id SPEC-2026-001 --reopen P2", "FSM-HITL-REVISE-ABORT"),
    (f"{ORCH} abort --spec-id SPEC-2026-001", "FSM-HITL-REVISE-ABORT"),
])
def test_human_acts_of_the_fsm_require_confirmation(cmd, rule) -> None:
    assert GATE.evaluate_fsm_command(cmd, POLICY, "orchestrator-architect")[:2] == ("force_ask", rule)


def test_review_is_exclusive_to_the_critic() -> None:
    cmd = f"{ORCH} review --spec-id SPEC-2026-001 --verdict APPROVED --report r.md"
    assert GATE.evaluate_fsm_command(cmd, POLICY, "governance-critic")[0] == "allow"
    assert GATE.evaluate_fsm_command(cmd, POLICY, "orchestrator-architect")[1] == "FSM-CRITIC-REVIEW"
    assert GATE.evaluate_fsm_command(cmd, POLICY, "")[0] == "force_ask"  # identidade desconhecida
    assert GATE.evaluate_fsm_command(f"{ORCH} next --spec-id SPEC-2026-001", POLICY, "")[0] == "allow"


@pytest.mark.parametrize("path", [
    "specs/active/SPEC-2026-001/state.json", "specs/active/SPEC-2026-001/budget.json",
    "specs/active/SPEC-2026-001/plan.sync.json",
])
def test_fsm_state_files_cannot_be_written_by_tools(path) -> None:
    assert GATE.evaluate_file_write({"Path": path, "Content": "{}"}, POLICY)[1] == "FSM-STATE-PROTECTED"
    assert GATE.evaluate_write_scope("orchestrator-architect", path.replace("plan.sync", "state"), REPO_ROOT,
                                     CONFIG)[0] == "deny"


# R-13 / R-10 (destrutivos no auto) ----------------------------------------
def test_auto_mode_destructive_ops_and_budget_across_specs(tmp_path: Path) -> None:
    st = {"spec_id": "SPEC-2026-001", "spec_status": "IN_PROGRESS", "execution_mode": "auto", "tool_calls": 0}
    for cmd in ("rm -rf data/processed", "git reset --hard HEAD~1", 'sqlcmd -Q "DELETE FROM silver.t"'):
        assert GATE.evaluate_auto_mode("run_command", {"CommandLine": cmd}, POLICY, CONFIG, st)[1] == "AUTO-DESTRUCTIVE"
    ok = 'sqlcmd -Q "DELETE FROM silver.t WHERE dt_ref = 1"'
    assert GATE.evaluate_auto_mode("run_command", {"CommandLine": ok}, POLICY, CONFIG, st)[0] == "allow"

    ws = tmp_path / "ws"
    for sid, calls in (("SPEC-2026-001", 1), ("SPEC-2026-002", 60)):
        d = ws / "specs/active" / sid
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps({**st, "spec_id": sid}), encoding="utf-8")
        (d / "budget.json").write_text(json.dumps({"tool_calls": calls}), encoding="utf-8")
    payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "pytest -q"}}}
    assert GATE.evaluate(payload, ws, POLICY, CONFIG)[1] == "AUTO-TOOL-BUDGET"  # 2ª SPEC também é considerada


# R-02 ----------------------------------------------------------------------
def test_pytest_collects_only_completed_phase_scenario_tests(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "tests/specs").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "tests/specs/conftest.py", root / "tests/specs/conftest.py")
    for sid, pid, state in (("SPEC-2026-801", "P1", "PHASE_COMPLETED"), ("SPEC-2026-802", "P1", "PHASE_EXECUTING")):
        d = root / "specs/active" / sid
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps({"phases": {pid: {"state": state}}}), encoding="utf-8")
        t = root / f"tests/specs/{sid}/phase_{pid.lower()}/test_case.py"
        t.parent.mkdir(parents=True)
        t.write_text(f"def test_case():\n    assert {'True' if state == 'PHASE_COMPLETED' else 'False'}\n",
                     encoding="utf-8")
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--import-mode=importlib", "tests/specs"]
    res = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
    assert res.returncode == 0 and "1 passed" in res.stdout, res.stdout  # teste vermelho em andamento ignorado
    res = subprocess.run(cmd, cwd=root, capture_output=True, text=True, env={**__import__("os").environ,
                                                                             "ANALYTICS_FSM_PHASE_RUN": "1"})
    assert "1 failed" in res.stdout  # a FSM enxerga a fase em andamento


# R-14 (sync por hashes) / R-10 (conteúdo da SPEC) ---------------------------
def test_sync_direction_uses_hash_record_not_mtime(workspace, spec_cli) -> None:
    spec_path, plan_path = write_spec_pair(spec_cli, workspace, base_plan("SPEC-2026-810"))
    record = plan_path.with_name("plan.sync.json")
    assert record.exists()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["execution_mode"] = "auto"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    assert spec_cli.sync(spec_path, plan_path)["direction"] == "from-plan"
    # Ambos alterados: exige direção explícita
    plan["execution_mode"] = "stepped"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    spec_path.write_text(spec_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(spec_cli.SyncError):
        spec_cli.sync(spec_path, plan_path)
    record.unlink()
    with pytest.raises(spec_cli.SyncError):
        spec_cli.sync(spec_path, plan_path)


def test_spec_content_checks_intake_and_lgpd_section(spec_cli) -> None:
    tpl = (REPO_ROOT / ".agents/methodologies/dama-dmbok/spec-template.md").read_text(encoding="utf-8")
    plan = base_plan(lgpd_enabled=True)
    errors = spec_cli.validate_spec_content(tpl, plan, CONFIG)
    assert sum(e.startswith("[INTAKE]") for e in errors) == 5 and sum(e.startswith("[LGPD]") for e in errors) == 2
    assert spec_cli.validate_spec_content(fill_spec_content(tpl), plan, CONFIG) == []
    assert not [e for e in spec_cli.validate_spec_content(tpl, base_plan(), CONFIG) if e.startswith("[LGPD]")]


# R-10 (chaves de configuração com efeito real) ------------------------------
def test_config_keys_drive_validation(validator) -> None:
    plan = base_plan(execution_mode="auto")
    plan["phases"][0]["test_scenarios"] = [{
        "id": "TS-P1-01", "status": "accepted", "type": "data_invariant", "given": "Massa sintética",
        "when": "Pipeline roda", "then": "Sem duplicidade", "mapped_test_file": "tests/specs/SPEC-2026-101/phase_p1/test_a.py::test_a"}]
    plan["phases"][0]["freeze_accepted_tests_before_exec"] = False
    assert any("trava SHA-256" in e for e in validator.validate(plan, REPO_ROOT)[0])

    cfg = json.loads(json.dumps(CONFIG))
    plan = base_plan()
    warnings = validator.validate(plan, REPO_ROOT, cfg)[1]
    assert any("cenário(s) propostos" in w for w in warnings) and any("[MODE]" in w for w in warnings)
    cfg["testing"]["suggest_scenarios_on_spec"] = False
    assert not any("cenário(s) propostos" in w for w in validator.validate(plan, REPO_ROOT, cfg)[1])

    lgpd = base_plan(lgpd_enabled=True)
    lgpd["phases"][0]["validation_flow"]["base_checks"] = [
        "uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/a.odcs.yaml"]
    assert any("--check-pii" in e for e in validator.validate(lgpd, REPO_ROOT, cfg)[0])
    cfg["compliance"]["lgpd"]["strict_pii_veto"] = False
    errs, warns = validator.validate(lgpd, REPO_ROOT, cfg)
    assert not any("--check-pii" in e for e in errs) and any("--check-pii" in w for w in warns)


def test_config_has_no_dead_keys() -> None:
    """Toda chave folha do config.json é lida por código ou instrução de agente (bootstrap)."""
    sources = "\n".join(p.read_text(encoding="utf-8") for p in [
        *(REPO_ROOT / ".agents" / "workflows").glob("*.py"), *(REPO_ROOT / ".agents" / "hooks").glob("*.py"),
        *(REPO_ROOT / ".agents" / "lib").glob("*.py"), *(REPO_ROOT / "ops").glob("*.py"),
        *(REPO_ROOT / ".agents" / "claude-code").glob("*.py"),
        *(REPO_ROOT / ".agents" / "skills").rglob("*.py"),
    ])

    def leaves(d: dict, prefix=()):
        for k, v in d.items():
            if isinstance(v, dict) and k not in {"write_scopes", "agents", "fast_track_requires_all",
                                                 "force_standard_if_any"}:
                yield from leaves(v, (*prefix, k))
            else:
                yield (*prefix, k)

    dead = [".".join(p) for p in leaves(CONFIG) if f'"{p[-1]}"' not in sources]
    assert dead == [], dead


# R-14 (scanner, bootstrap, higiene, macro_stages) ---------------------------
def test_pii_scanner_precision(tmp_path: Path) -> None:
    scan = load_module("t_rev_scan", REPO_ROOT / ".agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py")
    raw = generate_valid_cpf().replace(".", "").replace("-", "")
    assert scan.scan_text(f"pedido {raw}") == []  # 11 dígitos crus sem contexto: não é CPF
    assert scan.scan_text(f"cpf do cliente {raw}") == ["CPF"]
    assert scan.scan_text("fixo (11) 3456-7890") == ["TELEFONE"]


def test_bootstrap_injects_org_rules_and_inference_guard(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".agents").mkdir(parents=True)
    shutil.copytree(REPO_ROOT / ".agents/org.example", ws / ".agents/org")
    res = subprocess.run([sys.executable, str(REPO_ROOT / ".agents/hooks/session_bootstrap.py")],
                         input=json.dumps({"workspacePaths": [str(ws)]}), capture_output=True, text=True, check=True)
    msg = json.loads(res.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "REGRAS DA ORGANIZAÇÃO" in msg and "ORG-RULE-90" in msg
    assert "Proibido inferir em silêncio" in msg and "kpi_definitions" in msg


def test_hygiene_budget_counts_env_org_rules(tmp_path: Path, monkeypatch) -> None:
    hygiene = load_module("t_rev_hygiene", REPO_ROOT / "ops/check_repo_hygiene.py")
    org = tmp_path / "org"
    (org / "rules").mkdir(parents=True)
    (org / "rules" / "big.md").write_text("x" * 20_000, encoding="utf-8")
    monkeypatch.setenv("ANALYTICS_ORG_DIR", str(org))
    assert any(f["ruleId"] == "CONTEXT-CONSOLIDATED" for f in hygiene.check_context_budget(REPO_ROOT))


def test_macro_stage_owners_exist_in_registry() -> None:
    registry = set(CONFIG["agents"]["registry"])
    for meth in (REPO_ROOT / ".agents/methodologies").glob("*/methodology.json"):
        for stage in json.loads(meth.read_text(encoding="utf-8"))["macro_stages"]:
            owners = [stage.get("owner_agent")] if stage.get("owner_agent") else stage.get("owners_agents_pool", [])
            owners += stage.get("owner_agents_pool", [])
            assert owners and set(owners) <= registry, (meth.parent.name, stage["id"])


def test_verify_notebook_does_not_delete_previous_metrics(tmp_path: Path) -> None:
    verify = REPO_ROOT / ".agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py"
    metrics = tmp_path / "outputs/SPEC-2026-300/P1_metrics.json"
    metrics.parent.mkdir(parents=True)
    metrics.write_text('{"anterior": 1}', encoding="utf-8")
    nb = tmp_path / "notebooks/SPEC-2026-300/P1_x.ipynb"
    nb.parent.mkdir(parents=True)
    nb.write_text("{invalido", encoding="utf-8")
    subprocess.run([sys.executable, str(verify), "notebooks/SPEC-2026-300/P1_x.ipynb"], cwd=tmp_path,
                   capture_output=True, text=True)
    assert json.loads(metrics.read_text(encoding="utf-8")) == {"anterior": 1}
