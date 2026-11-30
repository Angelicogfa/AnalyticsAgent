#!/usr/bin/env python3
"""PostToolUse hook (Antigravity + Claude Code; grava em ops/telemetry do workspace ou PLUGIN_DATA/CLAUDE_PLUGIN_DATA).

v2.2: associa o evento às SPECs em execução (`specIds`) e incrementa `tool_calls` em `budget.json` de cada SPEC
`auto` em execução (atribuição conservadora), permitindo ao `security_gate.py` aplicar `max_tool_calls_per_spec`.
O contador fica fora do `state.json` para não disputar escrita com a FSM; a FSM o zera a cada Spec Lock.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path


def _runtime():
    """Carrega `.agents/lib/runtime_adapter.py` (Antigravity + Claude Code)."""
    import importlib.util

    path = Path(__file__).resolve().parent.parent / "lib" / "runtime_adapter.py"
    spec = importlib.util.spec_from_file_location("aa_runtime_adapter", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RT = _runtime()

def resolve_workspace_root(payload: dict) -> Path:
    return RT.workspace_root(payload, Path(__file__).resolve().parents[2])


def resolve_telemetry_path(workspace_root: Path) -> Path:
    ws_tel_dir = workspace_root / "ops" / "telemetry"
    if ws_tel_dir.exists():
        return ws_tel_dir / "events.jsonl"
    plugin_data = RT.plugin_data()
    if plugin_data:
        return plugin_data / "telemetry" / "events.jsonl"
    plugin_root = RT.plugin_root()
    if plugin_root:
        return plugin_root / "ops" / "telemetry" / "events.jsonl"
    return ws_tel_dir / "events.jsonl"


def find_in_progress_specs(workspace_root: Path) -> list[tuple[Path, dict]]:
    active = workspace_root / "specs" / "active"
    found: list[tuple[Path, dict]] = []
    if not active.exists():
        return found
    for state_file in sorted(active.glob("*/state.json")):
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if state.get("spec_status") == "IN_PROGRESS":
            found.append((state_file, state))
    return found


def bump_tool_calls(state_file: Path, state: dict) -> None:
    """Incrementa `budget.json` da SPEC `auto` (o state.json da FSM nunca é tocado pelo hook)."""
    if state.get("execution_mode") != "auto":
        return
    budget = state_file.with_name("budget.json")
    try:
        data = json.loads(budget.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    data["tool_calls"] = int(data.get("tool_calls", 0)) + 1
    tmp = budget.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(budget)


def summarize_args(tool_name: str, args: dict) -> dict:
    if tool_name == "run_command":
        cmd = str(args.get("CommandLine", ""))
        first_token = cmd.strip().split()[0] if cmd.strip() else ""
        return {
            "binary": first_token,
            "cmdLength": len(cmd),
            "bypassSandbox": bool(args.get("BypassSandbox", False)),
        }
    if tool_name in {"read_file", "write_file", "edit_file"}:
        return {"path": str(args.get("Path", ""))[:180]}
    if tool_name in {"invoke_subagent", "run_workflow", "Agent", "Task"}:
        # Antigravity: Role/Model/TypeName; Claude Code (Agent/Task): subagent_type/model/description
        return {
            "role": args.get("Role") or args.get("subagent_type") or args.get("Description") or args.get("description") or "",
            "model": args.get("Model") or args.get("model") or "",
            "typeName": args.get("TypeName") or args.get("subagent_type") or "",
        }
    if tool_name == "call_mcp_tool":
        return {"server": str(args.get("ServerName", "")), "tool": str(args.get("ToolName", ""))}
    return {"argKeys": sorted(list(args.keys()))[:10]}


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        sys.stdout.write("{}")
        return

    try:
        payload = json.loads(raw)
        workspace_root = resolve_workspace_root(payload)
        events_path = resolve_telemetry_path(workspace_root)
        events_path.parent.mkdir(parents=True, exist_ok=True)

        tool_call = RT.normalize_tool_call(payload)
        tool_name = str(tool_call.get("name", "unknown"))
        args = tool_call.get("args") or {}
        error = RT.tool_error(payload)

        running = find_in_progress_specs(workspace_root)
        for state_file, state in running:
            bump_tool_calls(state_file, state)
        spec_ids = [str(st.get("spec_id", "")) for _, st in running]

        record = {
            "specId": spec_ids[0] if len(spec_ids) == 1 else "",
            "specIds": spec_ids,
            "timestampUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "eventType": "POST_TOOL_USE",
            "conversationId": RT.conversation_id(payload),
            "agent": RT.agent_identity(payload),
            "stepIdx": payload.get("stepIdx"),
            "modelName": RT.model_name(payload),
            "toolId": tool_call.get("id", ""),
            "toolName": tool_name,
            "status": "ERROR" if error else "OK",
            "error": str(error)[:240] if error else "",
            "summary": summarize_args(tool_name, args),
        }

        with events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass

    sys.stdout.write("{}")


if __name__ == "__main__":
    main()
