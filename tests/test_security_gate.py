"""Marco 1 — security_gate.py: segredos, destrutivos, TLS, MCP, fronteiras do modo auto e escopos de escrita."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, load_module

GATE_PATH = REPO_ROOT / ".agents" / "hooks" / "security_gate.py"


@pytest.fixture(scope="module")
def gate():
    return load_module("t_security_gate", GATE_PATH)


@pytest.fixture(scope="module")
def policy():
    return json.loads((REPO_ROOT / "ops" / "governance" / "policy.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def config():
    return json.loads((REPO_ROOT / ".agents" / "config.json").read_text(encoding="utf-8"))


def test_policy_has_no_cost_section(policy) -> None:
    assert set(policy) == {"version", "owner", "description", "security", "mcpGovernance", "autoModeBoundaries",
                           "fsmGovernance", "telemetry"}


def test_base_rules(gate, policy) -> None:
    assert gate.evaluate_command("pytest tests/", policy)[0] == "allow"
    assert gate.evaluate_command("aws s3 rm s3://bucket --recursive", policy)[0] == "deny"
    assert gate.evaluate_command('sqlcmd -Q "DROP TABLE gold.orders"', policy)[0] == "deny"
    assert gate.evaluate_command("curl -k https://api.fabric.microsoft.com", policy)[0] == "deny"
    assert gate.evaluate_command("git push --force origin main", policy)[0] == "deny"
    # Aviso de custo de SELECT * foi removido junto com o escopo de custos
    assert gate.evaluate_command("athena query 'SELECT * FROM t'", policy)[0] == "allow"
    bad_tls = "requests.get(url, " + "verify" + "=False)"
    assert gate.evaluate_file_write({"Path": "src/data_products/x.py", "Content": bad_tls}, policy)[0] == "deny"
    fake_key = "AKIA" + "ABCDEFGHIJKLMNOP"
    assert gate.evaluate_file_write({"Path": "src/x.py", "Content": f"k='{fake_key}'"}, policy)[0] == "deny"
    assert gate.evaluate_file_write({"Path": ".agents/config.json", "Content": "{}"}, policy)[0] == "force_ask"
    mcp = {"ServerName": "fabric-mcp-server"}
    assert gate.evaluate_mcp_call("call_mcp_tool", {**mcp, "ToolName": "core_list-workspaces"}, policy)[0] == "allow"
    assert gate.evaluate_mcp_call("call_mcp_tool", {**mcp, "ToolName": "delete_workspace"}, policy)[0] == "deny"
    assert gate.evaluate_mcp_call("call_mcp_tool", {**mcp, "ToolName": "create_item"}, policy)[0] == "force_ask"


def _auto_state(**kw) -> dict:
    return {"spec_id": "SPEC-2026-001", "spec_status": "IN_PROGRESS", "execution_mode": "auto", "tool_calls": 0, **kw}


def test_auto_mode_boundaries(gate, policy, config) -> None:
    run = lambda cmd, st: gate.evaluate_auto_mode("run_command", {"CommandLine": cmd}, policy, config, st)  # noqa: E731
    assert run("git push origin feature", None)[0] == "allow"  # stepped / sem SPEC auto
    assert run("git push origin feature", _auto_state())[1] == "AUTO-GIT-PUSH"
    assert run("aws s3 cp out.parquet s3://lake-prod/gold/", _auto_state())[1] == "AUTO-PROD-WRITE"
    assert run("aws s3 cp out.parquet s3://lake-dev/gold/", _auto_state())[0] == "allow"
    assert run("pytest -q", _auto_state(tool_calls=60))[1] == "AUTO-TOOL-BUDGET"
    mcp = gate.evaluate_auto_mode("call_mcp_tool", {"ToolName": "update_item", "Workspace": "prod"}, policy, config,
                                  _auto_state())
    assert mcp[1] == "AUTO-PROD-WRITE"


def test_write_scope_enforcement(gate, config, tmp_path: Path) -> None:
    ws = tmp_path
    assert gate.evaluate_write_scope("data-scientist", "notebooks/SPEC-2026-001/P1_x.ipynb", ws, config)[0] == "allow"
    assert gate.evaluate_write_scope("data-scientist", "tests/specs/SPEC-2026-001/phase_p1/test_x.py", ws, config)[0] == "deny"
    assert gate.evaluate_write_scope("governance-critic", "tests/specs/SPEC-2026-001/phase_p1/test_x.py", ws, config)[0] == "allow"
    assert gate.evaluate_write_scope("governance-critic", "src/data_products/science/m.py", ws, config)[0] == "deny"
    oa = "orchestrator-architect"
    assert gate.evaluate_write_scope(oa, "specs/active/SPEC-2026-001/plan.json", ws, config)[0] == "allow"
    assert gate.evaluate_write_scope(oa, "specs/active/SPEC-2026-001/reviews/r.md", ws, config)[0] == "deny"
    assert gate.evaluate_write_scope(oa, "src/data_products/engineering/p.py", ws, config)[0] == "deny"
    assert gate.evaluate_write_scope("mlops-engineer", ".github/workflows/ci.yml", ws, config)[0] == "allow"
    assert gate.evaluate_write_scope("", "qualquer/coisa.py", ws, config)[0] == "allow"  # identidade desconhecida


def test_hook_end_to_end_with_agent_identity_and_auto_spec(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "ops" / "telemetry").mkdir(parents=True)
    state_dir = ws / "specs" / "active" / "SPEC-2026-001"
    state_dir.mkdir(parents=True)
    (state_dir / "state.json").write_text(json.dumps(_auto_state()), encoding="utf-8")

    def call(tool: str, args: dict, env_role: str = "") -> dict:
        payload = {"workspacePaths": [str(ws)], "toolCall": {"name": tool, "args": args}}
        env = {"PATH": "", "ANALYTICS_AGENT_ROLE": env_role} if env_role else None
        proc = subprocess.run([sys.executable, str(GATE_PATH)], input=json.dumps(payload), capture_output=True,
                              text=True, check=True, env=env)
        return json.loads(proc.stdout)

    assert call("run_command", {"CommandLine": "git push origin x"})["decision"] == "force_ask"
    assert call("write_file", {"Path": "tests/specs/SPEC-2026-001/phase_p1/t.py", "Content": "x=1"}, "data-engineer")["decision"] == "deny"
    assert call("write_file", {"Path": "contracts/c.odcs.yaml", "Content": "x: 1"}, "data-engineer")["decision"] == "allow"
    events = (ws / "ops" / "telemetry" / "events.jsonl").read_text(encoding="utf-8")
    assert "AUTO-GIT-PUSH" in events and "SCOPE-VIOLATION" in events


def test_telemetry_logger_counts_tool_calls_for_auto_spec(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "ops" / "telemetry").mkdir(parents=True)
    d = ws / "specs" / "active" / "SPEC-2026-001"
    d.mkdir(parents=True)
    (d / "state.json").write_text(json.dumps(_auto_state()), encoding="utf-8")
    (d / "budget.json").write_text(json.dumps({"tool_calls": 59}), encoding="utf-8")
    state_before = (d / "state.json").read_text(encoding="utf-8")
    payload = {"workspacePaths": [str(ws)], "toolCall": {"name": "run_command", "args": {"CommandLine": "pytest"}}}
    logger = REPO_ROOT / ".agents" / "hooks" / "telemetry_logger.py"
    subprocess.run([sys.executable, str(logger)], input=json.dumps(payload), capture_output=True, text=True, check=True)
    assert json.loads((d / "budget.json").read_text(encoding="utf-8"))["tool_calls"] == 60
    assert (d / "state.json").read_text(encoding="utf-8") == state_before  # state.json é exclusivo da FSM
    rec = json.loads((ws / "ops" / "telemetry" / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert rec["specId"] == "SPEC-2026-001"
    gate = subprocess.run([sys.executable, str(GATE_PATH)], input=json.dumps(payload), capture_output=True, text=True,
                          check=True)
    assert json.loads(gate.stdout)["decision"] == "force_ask"


def test_session_bootstrap_reports_v22_context(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    d = ws / "specs" / "active" / "SPEC-2026-001"
    d.mkdir(parents=True)
    (d / "plan.json").write_text(json.dumps({"status": "DRAFT", "execution_mode": "stepped"}), encoding="utf-8")
    boot = REPO_ROOT / ".agents" / "hooks" / "session_bootstrap.py"
    res = subprocess.run([sys.executable, str(boot)], input=json.dumps({"workspacePaths": [str(ws)]}),
                         capture_output=True, text=True, check=True)
    msg = json.loads(res.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "v2.2" in msg and "SPEC-2026-001 [status=DRAFT" in msg and "dama-dmbok" in msg
