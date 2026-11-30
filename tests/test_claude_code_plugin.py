"""Runtime Claude Code: plugin/marketplace, subagentes gerados (modelos Anthropic) e hooks com payload do Claude Code."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT, load_module

HOOKS = REPO_ROOT / ".agents" / "hooks"
RT = load_module("t_runtime_adapter", REPO_ROOT / ".agents" / "lib" / "runtime_adapter.py")
CLAUDE_ENV_VARS = ("CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR", "PLUGIN_ROOT", "PLUGIN_DATA",
                   "ANALYTICS_AGENT_ROLE")


@pytest.fixture(autouse=True)
def _clean_runtime_env(monkeypatch):
    for var in CLAUDE_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _frontmatter(path: Path) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert m, path
    out = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------------------
# Manifestos
# ---------------------------------------------------------------------------
def test_plugin_and_marketplace_manifests_are_consistent():
    plugin = _json(REPO_ROOT / ".claude-plugin" / "plugin.json")
    market = _json(REPO_ROOT / ".claude-plugin" / "marketplace.json")
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)

    assert plugin["name"] == "analytics-agent" and plugin["version"] == version
    assert "agents" not in plugin, "agentes de plugin vêm do diretório padrão agents/"
    assert not (REPO_ROOT / ".mcp.json").exists(), "MCPs ficam no plugin opt-in analytics-agent-mcp"
    for rel in plugin["skills"] + [plugin["hooks"]]:
        assert rel.startswith("./") and (REPO_ROOT / rel).exists(), rel

    names = {p["name"]: p for p in market["plugins"]}
    assert set(names) == {"analytics-agent", "analytics-agent-mcp"}
    for entry in market["plugins"]:
        src = REPO_ROOT / entry["source"]
        assert entry["source"].startswith("./") and (src / ".claude-plugin" / "plugin.json").exists()
        assert _json(src / ".claude-plugin" / "plugin.json")["name"] == entry["name"]
        assert entry["version"] == version
    for reserved in ("claude", "anthropic"):
        assert not market["name"].startswith(reserved) and not plugin["name"].startswith(reserved)


def test_mcp_plugin_mirrors_antigravity_connectors():
    base = REPO_ROOT / ".agents" / "plugins" / "multicloud-mcp-connectors"
    assert _json(base / ".mcp.json") == _json(base / "mcp_config.json")


def test_claude_hooks_reference_existing_scripts():
    hooks = _json(REPO_ROOT / ".agents" / "claude-code" / "hooks.json")["hooks"]
    assert set(hooks) == {"SessionStart", "PreToolUse", "PostToolUse", "Stop"}
    for groups in hooks.values():
        for group in groups:
            for h in group["hooks"]:
                rel = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"]+)", h["command"]).group(1)
                assert (REPO_ROOT / rel).exists(), rel
    pre = hooks["PreToolUse"][0]["matcher"]
    for tool in ("Bash", "Write", "Edit", "MultiEdit", "NotebookEdit", "mcp__fabric__x"):
        assert re.fullmatch(pre, tool), tool


# ---------------------------------------------------------------------------
# Subagentes gerados e modelos
# ---------------------------------------------------------------------------
def test_generated_agents_are_in_sync():
    res = subprocess.run([sys.executable, str(REPO_ROOT / ".agents" / "claude-code" / "build_agents.py"), "--check"],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


def test_agent_models_follow_anthropic_tiering():
    config = _json(REPO_ROOT / ".agents" / "config.json")
    tiering = config["model_tiering"]
    anthropic = tiering["providers"]["anthropic"]
    assert anthropic["tiers"]["pro"]["model"] == "opus" and anthropic["tiers"]["flash"]["model"] == "sonnet"
    assert anthropic["escalation"]["model"] == "fable"
    generated = sorted((REPO_ROOT / "agents").glob("*.md"))
    assert [p.stem for p in generated] == sorted(config["agents"]["registry"])
    for path in generated:
        fm = _frontmatter(path)
        expected = anthropic["tiers"][tiering["agents"][path.stem]]
        assert fm["name"] == path.stem
        assert fm["model"] == expected["model"] and fm["effort"] == expected["effort"]
        assert "pro" not in fm["model"] and "gemini" not in path.read_text(encoding="utf-8").lower()
    assert _frontmatter(REPO_ROOT / "agents" / "governance-critic.md")["model"] == "opus"
    assert _frontmatter(REPO_ROOT / "agents" / "data-engineer.md")["model"] == "sonnet"


def test_generated_agents_resolve_harness_paths_via_plugin_root():
    body = (REPO_ROOT / "agents" / "orchestrator-architect.md").read_text(encoding="utf-8")
    assert 'python3 "${CLAUDE_PLUGIN_ROOT}/.agents/workflows/spec_cli.py"' in body
    assert not re.search(r"\bpython3?\s+\.agents/", body)


# ---------------------------------------------------------------------------
# Adaptador de runtime
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("tool_name", "tool_input", "name", "args"),
    [
        ("Bash", {"command": "pytest -q"}, "run_command", {"CommandLine": "pytest -q"}),
        ("Write", {"file_path": "/w/a.py", "content": "x"}, "write_file", {"Path": "/w/a.py", "Content": "x"}),
        ("Edit", {"file_path": "/w/a.py", "old_string": "a", "new_string": "b"}, "edit_file",
         {"Path": "/w/a.py", "Replacement": "b"}),
        ("MultiEdit", {"file_path": "/w/a.py", "edits": [{"new_string": "b"}, {"new_string": "c"}]}, "edit_file",
         {"Path": "/w/a.py", "Replacement": "b\nc"}),
        ("NotebookEdit", {"notebook_path": "/w/n.ipynb", "new_source": "print(1)"}, "edit_file",
         {"Path": "/w/n.ipynb", "Replacement": "print(1)"}),
    ],
)
def test_normalize_claude_tool_calls(tool_name, tool_input, name, args):
    out = RT.normalize_tool_call({"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input})
    assert out["name"] == name and out["args"] == args


def test_normalize_mcp_and_identity():
    out = RT.normalize_tool_call({"tool_name": "mcp__plugin_analytics-agent-mcp_fabric__delete_item",
                                  "tool_input": {"id": 1}})
    assert out["name"] == "call_mcp_tool" and out["args"]["ToolName"] == "delete_item"
    assert RT.agent_identity({"agent_type": "analytics-agent:data-engineer"}) == "data-engineer"
    assert RT.agent_identity({"agentName": "governance-critic"}) == "governance-critic"
    legacy = {"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}}
    assert RT.normalize_tool_call(legacy)["args"] == {"CommandLine": "ls"} and not RT.is_claude_code(legacy)


# ---------------------------------------------------------------------------
# Hooks ponta a ponta com payload do Claude Code
# ---------------------------------------------------------------------------
def _run_hook(script: str, payload: dict, env_extra: dict) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in CLAUDE_ENV_VARS}
    env.update(env_extra)
    return subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), env=env,
                          capture_output=True, text=True, check=True)


@pytest.fixture
def claude_ws(tmp_path):
    ws = tmp_path / "external-project"
    ws.mkdir()
    env = {"CLAUDE_PLUGIN_ROOT": str(REPO_ROOT), "CLAUDE_PLUGIN_DATA": str(tmp_path / "plugin-data"),
           "CLAUDE_PROJECT_DIR": str(ws)}
    return ws, env, tmp_path / "plugin-data"


def _pre(ws: Path, tool_name: str, tool_input: dict, **extra) -> dict:
    return {"hook_event_name": "PreToolUse", "session_id": "s-test", "cwd": str(ws), "tool_name": tool_name,
            "tool_input": tool_input, **extra}


def test_security_gate_claude_decisions(claude_ws):
    ws, env, data = claude_ws
    allow = _run_hook("security_gate.py", _pre(ws, "Bash", {"command": "pytest -q"}), env)
    assert allow.stdout.strip() == "", "allow não pode emitir decisão (preserva prompts de permissão)"

    deny = json.loads(_run_hook("security_gate.py",
                                _pre(ws, "Bash", {"command": "aws s3 rm s3://prod-bucket --recursive"}), env).stdout)
    assert deny["hookSpecificOutput"]["permissionDecision"] == "deny"

    ask = json.loads(_run_hook("security_gate.py", _pre(
        ws, "Bash", {"command": 'python3 "/p/.agents/workflows/data_task_orchestrator.py" approve --spec-id SPEC-2026-001'}),
        env).stdout)
    assert ask["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert "FSM-HITL-APPROVE" in ask["hookSpecificOutput"]["permissionDecisionReason"]

    mcp = json.loads(_run_hook("security_gate.py", _pre(
        ws, "mcp__plugin_analytics-agent-mcp_fabric-mcp-server__delete_workspace", {"id": "1"}), env).stdout)
    assert mcp["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert (data / "telemetry" / "events.jsonl").exists() and not (ws / "ops").exists()


def test_security_gate_scopes_by_claude_subagent(claude_ws):
    ws, env, _ = claude_ws
    out_scope = _pre(ws, "Write", {"file_path": str(ws / "specs/active/SPEC-2026-001/plan.json"), "content": "{}"},
                     agent_type="analytics-agent:data-engineer")
    res = json.loads(_run_hook("security_gate.py", out_scope, env).stdout)
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny" and "SCOPE-VIOLATION" in str(res)

    in_scope = _pre(ws, "Write", {"file_path": str(ws / "src/data_products/engineering/a.py"), "content": "x = 1\n"},
                    agent_type="analytics-agent:data-engineer")
    assert _run_hook("security_gate.py", in_scope, env).stdout.strip() == ""

    critic_review = _pre(ws, "Bash", {"command": "python3 data_task_orchestrator.py review --spec-id SPEC-2026-001"},
                         agent_type="analytics-agent:governance-critic")
    assert _run_hook("security_gate.py", critic_review, env).stdout.strip() == ""


def test_session_bootstrap_injects_rules_in_external_project(claude_ws):
    ws, env, _ = claude_ws
    payload = {"hook_event_name": "SessionStart", "session_id": "s-test", "cwd": str(ws), "source": "startup"}
    ctx = json.loads(_run_hook("session_bootstrap.py", payload, env).stdout)["hookSpecificOutput"]
    text = ctx["additionalContext"]
    assert ctx["hookEventName"] == "SessionStart"
    assert len(text) <= 10_000
    assert "Claude Code" in text and "REGRAS P0" in text and "Regras Invioláveis" in text
    assert str(REPO_ROOT / ".agents" / "workflows" / "data_task_orchestrator.py") in text


def test_session_bootstrap_skips_rules_when_workspace_has_agents_md(claude_ws):
    _, env, _ = claude_ws
    env = {**env, "CLAUDE_PROJECT_DIR": str(REPO_ROOT)}
    payload = {"hook_event_name": "SessionStart", "session_id": "s-test", "cwd": str(REPO_ROOT)}
    text = json.loads(_run_hook("session_bootstrap.py", payload, env).stdout)["hookSpecificOutput"]["additionalContext"]
    assert "REGRAS P0" not in text and "HARNESS" in text


def test_post_and_stop_hooks_record_claude_events(claude_ws):
    ws, env, data = claude_ws
    post = {"hook_event_name": "PostToolUse", "session_id": "s-test", "cwd": str(ws), "tool_name": "Agent",
            "tool_input": {"subagent_type": "analytics-agent:data-engineer"}, "tool_response": {}}
    _run_hook("telemetry_logger.py", post, env)
    _run_hook("stop_gate.py", {"hook_event_name": "Stop", "session_id": "s-test", "cwd": str(ws),
                               "stop_hook_active": False}, env)
    events = [json.loads(line) for line in (data / "telemetry" / "events.jsonl").read_text().splitlines()]
    assert events[0]["summary"]["role"] == "analytics-agent:data-engineer"
    assert events[-1]["eventType"] == "TURN_STOP" and events[-1]["runtime"] == "claude-code"
    assert all(e["conversationId"] == "s-test" for e in events)


# ---------------------------------------------------------------------------
# Idioma pt-BR
# ---------------------------------------------------------------------------
def test_language_ptbr_is_enforced_in_every_layer(claude_ws):
    config = _json(REPO_ROOT / ".agents" / "config.json")
    assert config["communication"]["language"] == "pt-BR"
    assert "Idioma pt-BR" in (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for path in (REPO_ROOT / "agents").glob("*.md"):
        assert "**Idioma (pt-BR):**" in path.read_text(encoding="utf-8"), path.name
    assert "português do Brasil" in (REPO_ROOT / ".agents" / "skills" / "run-spec" / "SKILL.md").read_text(
        encoding="utf-8")

    ws, env, _ = claude_ws
    payload = {"hook_event_name": "SessionStart", "session_id": "s-test", "cwd": str(ws)}
    text = json.loads(_run_hook("session_bootstrap.py", payload, env).stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Idioma obrigatório (pt-BR)" in text and "[...] contexto truncado" not in text


def test_data_scientist_extracts_reusable_logic_to_science_package():
    for path in (REPO_ROOT / ".agents" / "agents" / "data-scientist.md", REPO_ROOT / "agents" / "data-scientist.md"):
        text = path.read_text(encoding="utf-8")
        assert "Lógica reutilizável fora do notebook" in text, path
        assert "from data_products.science.<módulo> import" in text and "tests/unit/" in text, path
