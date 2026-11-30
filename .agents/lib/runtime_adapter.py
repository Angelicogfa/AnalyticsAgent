"""Adaptador de runtime dos hooks: Google Antigravity e Claude Code (stdlib pura).

Os hooks do harness avaliam chamadas no vocabulário do Antigravity (`run_command`/`CommandLine`,
`write_file`/`Path`/`Content`, `edit_file`/`Replacement`, `call_mcp_tool`). Este módulo:

  1. detecta o runtime pelo payload (Claude Code envia `hook_event_name`/`tool_name`/`tool_input`);
  2. normaliza o payload do Claude Code para esse vocabulário (uma única lógica de política para os dois);
  3. resolve raiz do workspace, raiz/dados do plugin e identidade do agente nos dois runtimes;
  4. formata a saída de cada evento no contrato do runtime de origem.

Contrato Claude Code (PreToolUse): `allow` NÃO emite decisão (exit 0 sem saída) para não pular os prompts de
permissão do usuário; `force_ask` vira `permissionDecision: "ask"`; `deny` vira `permissionDecision: "deny"`.
"""

from __future__ import annotations

import os
from pathlib import Path

PLUGIN_NAME = "analytics-agent"

# Ferramentas de escrita do Claude Code -> vocabulário interno
_CLAUDE_WRITE_TOOLS = {"Write": "write_file", "Edit": "edit_file", "MultiEdit": "edit_file", "NotebookEdit": "edit_file"}


def is_claude_code(payload: dict) -> bool:
    return "hook_event_name" in payload or "tool_name" in payload or "session_id" in payload


def plugin_root() -> Path | None:
    for var in ("PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
        raw = os.environ.get(var, "").strip()
        if raw:
            return Path(raw)
    return None


def plugin_data() -> Path | None:
    for var in ("PLUGIN_DATA", "CLAUDE_PLUGIN_DATA"):
        raw = os.environ.get(var, "").strip()
        if raw:
            return Path(raw)
    return None


def workspace_root(payload: dict, fallback: Path) -> Path:
    """Antigravity: `workspacePaths[0]`; Claude Code: `CLAUDE_PROJECT_DIR` ou `cwd` do payload."""
    workspace_paths = payload.get("workspacePaths") or []
    if workspace_paths:
        return Path(workspace_paths[0])
    if is_claude_code(payload):
        project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "").strip()
        if project_dir:
            return Path(project_dir)
        if payload.get("cwd"):
            return Path(str(payload["cwd"]))
    return fallback


def harness_root(fallback: Path) -> Path:
    """Diretório que contém `workflows/`, `hooks/`, `config.json` (`.agents/` no repo; raiz no bundle Antigravity)."""
    root = plugin_root()
    if root:
        for cand in (root / ".agents", root):
            if (cand / "workflows" / "data_task_orchestrator.py").exists():
                return cand
    return fallback


def agent_identity(payload: dict) -> str:
    """`ANALYTICS_AGENT_ROLE` > `agentName` (Antigravity) > `agent_type` (Claude Code, sem o prefixo do plugin)."""
    explicit = os.environ.get("ANALYTICS_AGENT_ROLE", "").strip()
    if explicit:
        return explicit
    name = str(payload.get("agentName", "") or payload.get("agent_type", "") or "")
    return name.split(":")[-1].strip()


def _split_mcp_name(tool_name: str) -> tuple[str, str]:
    """`mcp__<server>__<tool>` (ou `mcp__plugin_<plugin>_<server>__<tool>`) -> (server, tool)."""
    parts = tool_name.split("__")
    if len(parts) >= 3:
        return parts[1], "__".join(parts[2:])
    return "", tool_name


def normalize_tool_call(payload: dict) -> dict:
    """Retorna `{"id", "name", "args"}` no vocabulário Antigravity, qualquer que seja o runtime."""
    if not is_claude_code(payload):
        tool_call = payload.get("toolCall") or {}
        return {"id": tool_call.get("id", ""), "name": str(tool_call.get("name", "")), "args": tool_call.get("args") or {}}

    name = str(payload.get("tool_name", ""))
    tin = payload.get("tool_input") or {}
    tool_id = payload.get("tool_use_id", "")
    if name == "Bash":
        return {"id": tool_id, "name": "run_command", "args": {"CommandLine": str(tin.get("command", ""))}}
    if name in _CLAUDE_WRITE_TOOLS:
        path = str(tin.get("file_path") or tin.get("notebook_path") or "")
        if name == "Write":
            return {"id": tool_id, "name": "write_file", "args": {"Path": path, "Content": str(tin.get("content", ""))}}
        if name == "MultiEdit":
            replacement = "\n".join(str(e.get("new_string", "")) for e in (tin.get("edits") or []) if isinstance(e, dict))
        elif name == "NotebookEdit":
            replacement = str(tin.get("new_source", ""))
        else:
            replacement = str(tin.get("new_string", ""))
        return {"id": tool_id, "name": "edit_file", "args": {"Path": path, "Replacement": replacement}}
    if name.startswith("mcp__"):
        server, tool = _split_mcp_name(name)
        return {
            "id": tool_id,
            "name": "call_mcp_tool",
            "args": {"ServerName": server, "ToolName": tool, "Arguments": tin},
        }
    return {"id": tool_id, "name": name, "args": tin if isinstance(tin, dict) else {}}


def conversation_id(payload: dict) -> str:
    return str(payload.get("conversationId", "") or payload.get("session_id", ""))


def model_name(payload: dict) -> str:
    return str(payload.get("modelName", "") or payload.get("model", "") or "")


def tool_error(payload: dict) -> str:
    """Erro da ferramenta (Antigravity: `error`; Claude Code: `tool_response.error`/`is_error`, quando presentes)."""
    if payload.get("error"):
        return str(payload["error"])
    resp = payload.get("tool_response")
    if isinstance(resp, dict):
        if resp.get("error"):
            return str(resp["error"])
        if resp.get("is_error") is True:
            return "tool reported is_error"
    return ""


# ---------------------------------------------------------------------------
# Saídas por evento
# ---------------------------------------------------------------------------
def pretool_output(payload: dict, decision: str, reason: str = "") -> dict | None:
    """`None` = não emitir nada (fluxo normal de permissões do runtime)."""
    if not is_claude_code(payload):
        out = {"decision": decision}
        if decision != "allow" and reason:
            out["reason"] = reason
        return out
    if decision == "allow":
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if decision == "deny" else "ask",
            "permissionDecisionReason": reason,
        }
    }


def session_start_output(payload: dict, message: str) -> dict:
    if not is_claude_code(payload):
        return {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}
