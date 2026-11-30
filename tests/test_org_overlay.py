"""Padrões organizacionais opcionais aplicados sobre os padrões agnósticos do projeto."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, base_plan, load_module

OVERLAY = load_module("t_org_overlay", REPO_ROOT / ".agents" / "lib" / "org_overlay.py")
EXAMPLE = REPO_ROOT / ".agents" / "org.example"
PROJECT_CFG = json.loads((REPO_ROOT / ".agents" / "config.json").read_text(encoding="utf-8"))
PROJECT_POL = json.loads((REPO_ROOT / "ops" / "governance" / "policy.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_ambient_org(monkeypatch):
    monkeypatch.delenv("ANALYTICS_ORG_DIR", raising=False)
    monkeypatch.delenv("PLUGIN_ROOT", raising=False)


def test_project_is_organization_agnostic_by_default(validator) -> None:
    assert not (REPO_ROOT / ".agents" / "org").exists()
    assert OVERLAY.find_org_dir(REPO_ROOT) is None
    assert OVERLAY.effective_config(PROJECT_CFG, REPO_ROOT) is PROJECT_CFG
    assert "enforce" not in validator.load_config(REPO_ROOT)


def test_merge_semantics_org_prevails_and_lists_extend() -> None:
    merged, warnings = OVERLAY.apply_config_overlay(PROJECT_CFG, {
        "execution": {"default_mode": "auto"},
        "methodology": {"active": "crisp-dm"},
        "intake": {"forbid_silent_inference_of": ["sla_definitions"]},
    })
    assert warnings == []
    assert merged["execution"]["default_mode"] == "auto" and merged["methodology"]["active"] == "crisp-dm"
    assert merged["intake"]["forbid_silent_inference_of"][-1] == "sla_definitions"
    assert merged["intake"]["forbid_silent_inference_of"][0] == "business_rules"
    assert PROJECT_CFG["execution"]["default_mode"] == "stepped"  # projeto não é mutado


def test_allowlists_can_only_be_narrowed() -> None:
    merged, warnings = OVERLAY.apply_config_overlay(PROJECT_CFG, {"execution": {
        "allowed_ceremonies": ["standard"], "allowed_check_prefixes": ["uv run", "make"], "allowed_modes": ["x"]}})
    assert merged["execution"]["allowed_ceremonies"] == ["standard"]
    assert merged["execution"]["allowed_check_prefixes"] == ["uv run"]
    assert merged["execution"]["allowed_modes"] == PROJECT_CFG["execution"]["allowed_modes"]
    assert any("make" in w for w in warnings) and any("esvaziaria" in w for w in warnings)


def test_security_floor_cannot_be_relaxed() -> None:
    merged, warnings = OVERLAY.apply_config_overlay(PROJECT_CFG, {
        "execution": {"auto_mode_boundaries": {"require_hitl_for_git_push": False, "max_tool_calls_per_spec": 20}},
        "intake": {"clarification_gate_enabled": False},
    })
    assert merged["execution"]["auto_mode_boundaries"]["require_hitl_for_git_push"] is True
    assert merged["execution"]["auto_mode_boundaries"]["max_tool_calls_per_spec"] == 20  # endurecer é permitido
    assert merged["intake"]["clarification_gate_enabled"] is True
    assert len(warnings) == 2

    pol, pwarn = OVERLAY.apply_policy_overlay(PROJECT_POL, {"security": {"blockedCommandPatterns": [
        {"id": "SEC-SQL-DROP", "pattern": "x", "decision": "allow", "reason": "afrouxar"},
        {"id": "ORG-NEW", "pattern": "(?i)rm -rf", "decision": "deny", "reason": "novo"},
    ]}})
    rules = {r["id"]: r for r in pol["security"]["blockedCommandPatterns"]}
    assert rules["SEC-SQL-DROP"]["decision"] == "deny" and "ORG-NEW" in rules
    assert any("SEC-SQL-DROP" in w for w in pwarn)


def test_discovery_order(tmp_path: Path, monkeypatch) -> None:
    ws = tmp_path / "ws"
    (ws / ".agents" / "org").mkdir(parents=True)
    env_dir = tmp_path / "env_org"
    env_dir.mkdir()
    assert OVERLAY.find_org_dir(ws) == ws / ".agents" / "org"
    monkeypatch.setenv("ANALYTICS_ORG_DIR", str(env_dir))
    assert OVERLAY.find_org_dir(ws) == env_dir


def test_enforce_is_validated_and_drives_fsm_defaults(workspace, validator, fsm, monkeypatch, capsys) -> None:
    shutil.copytree(EXAMPLE, workspace / ".agents" / "org")
    cfg = validator.load_config(workspace)
    assert cfg["_org"]["id"] == "example-org" and cfg["enforce"]["lgpd_enabled"] is True

    errors, _ = validator.validate(base_plan(), workspace, cfg)
    assert any("[ORG] a organização exige lgpd_enabled=true" in e for e in errors)
    assert any("require_critic_review=true" in e for e in errors)

    ok = base_plan(lgpd_enabled=True)
    for ph in ok["phases"]:
        ph["validation_flow"]["require_critic_review"] = True
    assert not [e for e in validator.validate(ok, workspace, cfg)[0] if e.startswith("[ORG]")]

    ft = base_plan(ceremony="fast-track")
    assert any("[CFG] ceremony" in e for e in validator.validate(ft, workspace, cfg)[0])

    assert fsm.main(["--root", str(workspace), "init", "--spec-id", "SPEC-2026-400", "--title", "Com overlay"]) == 0
    capsys.readouterr()
    d = workspace / "specs/active/SPEC-2026-400"
    assert json.loads((d / "plan.json").read_text(encoding="utf-8"))["lgpd_enabled"] is True
    assert json.loads((d / "state.json").read_text(encoding="utf-8"))["org_overlay"] == "example-org"


def test_security_gate_applies_org_policy(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".agents").mkdir(parents=True)
    shutil.copytree(EXAMPLE, ws / ".agents" / "org")
    cmd = "aws s3api put-bucket-acl --bucket dados --acl public-read"
    payload = {"workspacePaths": [str(ws)], "toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}}
    gate = REPO_ROOT / ".agents" / "hooks" / "security_gate.py"
    out = subprocess.run([sys.executable, str(gate)], input=json.dumps(payload), capture_output=True, text=True,
                         check=True)
    assert json.loads(out.stdout)["decision"] == "deny" and "ORG-EXAMPLE-NO-PUBLIC-BUCKET" in out.stdout
    # Sem overlay, o mesmo comando segue apenas os padrões do projeto
    shutil.rmtree(ws / ".agents" / "org")
    out = subprocess.run([sys.executable, str(gate)], input=json.dumps(payload), capture_output=True, text=True,
                         check=True)
    assert json.loads(out.stdout)["decision"] == "allow"


def test_plugin_bundles_org_overlay_and_rules(tmp_path: Path) -> None:
    plugin = tmp_path / "plugin"
    subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "warmup.py"), "install", "--source-dir", str(REPO_ROOT),
                    "--target-dir", str(plugin), "--org-dir", str(EXAMPLE)], check=True, capture_output=True, text=True)
    assert (plugin / "org" / "policy.json").exists() and (plugin / "lib" / "org_overlay.py").exists()
    rules = (plugin / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert rules.rstrip().endswith((EXAMPLE / "rules" / "90-example-org-standards.md").read_text(encoding="utf-8").strip())
    st = json.loads(subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "warmup.py"), "status", "--target-dir",
                                    str(plugin)], check=True, capture_output=True, text=True).stdout)
    assert st["orgOverlay"] == "example-org"


def test_session_bootstrap_announces_org_rules(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".agents").mkdir(parents=True)
    shutil.copytree(EXAMPLE, ws / ".agents" / "org")
    boot = REPO_ROOT / ".agents" / "hooks" / "session_bootstrap.py"
    res = subprocess.run([sys.executable, str(boot)], input=json.dumps({"workspacePaths": [str(ws)]}),
                         capture_output=True, text=True, check=True)
    msg = json.loads(res.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "example-org" in msg and "90-example-org-standards.md" in msg and "LGPD: ativo" in msg
