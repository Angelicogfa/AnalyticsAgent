#!/usr/bin/env python3
"""PreToolUse hook (Antigravity + Claude Code) — gate determinístico de segurança (v2.2, stdlib pura).

Responsabilidades:
  1. Segredos/credenciais e bypass TLS em comandos, escritas de arquivo e chamadas MCP.
  2. Comandos e operações MCP destrutivas.
  3. Fronteiras do modo `auto` (`execution.auto_mode_boundaries` em .agents/config.json):
     escrita em produção, `git push`, operações destrutivas e orçamento de tool calls por SPEC.
  4. Escopos de escrita por agente (`agents.write_scopes`) quando a identidade do agente é conhecida
     (variável `ANALYTICS_AGENT_ROLE`, campo `agentName` do Antigravity ou `agent_type` do Claude Code).

Runtimes: o payload do Claude Code (`tool_name`/`tool_input`) é normalizado por `.agents/lib/runtime_adapter.py`
para o vocabulário interno; no Claude Code, `allow` não emite decisão (preserva os prompts de permissão do usuário).

Modo Dual (workspace template ou Plugin Global via PLUGIN_ROOT/PLUGIN_DATA ou CLAUDE_PLUGIN_ROOT/CLAUDE_PLUGIN_DATA). Precedência da política:
  1. <workspace>/ops/governance/policy.json
  2. <PLUGIN_ROOT>/ops/governance/policy.json
  3. caminhos relativos ao script
Padrões organizacionais (opcionais) são aplicados por cima via `.agents/lib/org_overlay.py`, sem afrouxar o piso
de segurança do projeto.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import json
import re
import sys
from pathlib import Path

DECISION_RANK = {"allow": 0, "force_ask": 1, "deny": 2}



def _runtime():
    """Carrega `.agents/lib/runtime_adapter.py` (Antigravity + Claude Code)."""
    import importlib.util

    path = Path(__file__).resolve().parent.parent / "lib" / "runtime_adapter.py"
    spec = importlib.util.spec_from_file_location("aa_runtime_adapter", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RT = _runtime()

def _org_overlay():
    """Carrega `.agents/lib/org_overlay.py` (ou `<plugin>/lib/`); ausente => apenas padrões do projeto."""
    import importlib.util

    path = Path(__file__).resolve().parent.parent / "lib" / "org_overlay.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("aa_org_overlay", path)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def resolve_workspace_root(payload: dict) -> Path:
    return RT.workspace_root(payload, Path(__file__).resolve().parents[2])


def resolve_plugin_root() -> Path | None:
    return RT.plugin_root()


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


def _first_existing_json(candidates: list[Path]) -> dict:
    for path in candidates:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


def load_policy(workspace_root: Path) -> dict:
    candidates = [workspace_root / "ops" / "governance" / "policy.json"]
    plugin_root = resolve_plugin_root()
    if plugin_root:
        candidates.append(plugin_root / "ops" / "governance" / "policy.json")
    script_dir = Path(__file__).resolve().parent
    candidates.append(script_dir.parent / "ops" / "governance" / "policy.json")
    candidates.append(script_dir.parents[1] / "ops" / "governance" / "policy.json")
    policy = _first_existing_json(candidates)
    org = _org_overlay()
    return org.effective_policy(policy, workspace_root) if org else policy


def load_config(workspace_root: Path) -> dict:
    candidates = [workspace_root / ".agents" / "config.json"]
    plugin_root = resolve_plugin_root()
    if plugin_root:
        candidates.append(plugin_root / "config.json")
    candidates.append(Path(__file__).resolve().parent.parent / "config.json")
    config = _first_existing_json(candidates)
    org = _org_overlay()
    return org.effective_config(config, workspace_root) if org else config


def find_active_auto_specs(workspace_root: Path) -> list[dict]:
    """SPECs em execução no modo `auto`, com o contador de tool calls lido de `budget.json`.

    O contador vive em arquivo próprio (escrito só pelo telemetry_logger) para não disputar `state.json` com a FSM.
    """
    active = workspace_root / "specs" / "active"
    found: list[dict] = []
    if not active.exists():
        return found
    for state_file in sorted(active.glob("*/state.json")):
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if state.get("spec_status") == "IN_PROGRESS" and state.get("execution_mode") == "auto":
            budget = state_file.with_name("budget.json")
            try:
                state["tool_calls"] = int(json.loads(budget.read_text(encoding="utf-8")).get("tool_calls", 0))
            except (OSError, json.JSONDecodeError, ValueError):
                state["tool_calls"] = 0
            state["_path"] = str(state_file)
            found.append(state)
    return found


def find_active_auto_spec(workspace_root: Path) -> dict | None:
    specs = find_active_auto_specs(workspace_root)
    return specs[0] if specs else None


def record_gate_event(workspace_root: Path, payload: dict, decision: str, rule_id: str, reason: str) -> None:
    events_path = resolve_telemetry_path(workspace_root)
    events_path.parent.mkdir(parents=True, exist_ok=True)
    tool_call = RT.normalize_tool_call(payload)
    event = {
        "timestampUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "eventType": "PRE_TOOL_GATE",
        "conversationId": RT.conversation_id(payload),
        "stepIdx": payload.get("stepIdx"),
        "modelName": RT.model_name(payload),
        "agent": RT.agent_identity(payload),
        "toolName": tool_call.get("name", ""),
        "decision": decision,
        "ruleId": rule_id,
        "reason": reason,
    }
    with events_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Avaliadores base (sempre ativos)
# ---------------------------------------------------------------------------
def evaluate_command(cmd: str, policy: dict) -> tuple[str, str, str]:
    security = policy.get("security", {})
    for rule in security.get("blockedCommandPatterns", []):
        if re.search(rule["pattern"], cmd):
            return rule.get("decision", "deny"), rule["id"], rule["reason"]

    for secret in security.get("secretPatterns", []):
        if re.search(secret["pattern"], cmd):
            return "deny", secret["id"], f"Bloqueado por vazamento potencial de segredo: {secret['reason']}"

    return "allow", "OK", "Comando aprovado pelo gate determinístico."


def evaluate_fsm_command(cmd: str, policy: dict, agent: str = "") -> tuple[str, str, str]:
    """Atos humanos da FSM e veredito exclusivo do governance-critic (HITL determinístico)."""
    fsm_gov = policy.get("fsmGovernance", {})
    for rule in fsm_gov.get("hitlCommandPatterns", []):
        if re.search(rule["pattern"], cmd):
            return rule.get("decision", "force_ask"), rule["id"], rule["reason"]
    for rule in fsm_gov.get("criticOnlyCommandPatterns", []):
        if re.search(rule["pattern"], cmd) and agent != rule.get("allowedAgent"):
            return rule.get("decision", "force_ask"), rule["id"], rule["reason"]
    return "allow", "OK", "Comando da FSM permitido."


def evaluate_file_write(args: dict, policy: dict) -> tuple[str, str, str]:
    target_path = str(args.get("Path", ""))
    content = str(args.get("Content", "") or args.get("Replacement", ""))

    normalized = target_path.replace("\\", "/").lower()
    for pat in policy.get("fsmGovernance", {}).get("protectedStatePathPatterns", []):
        if re.search(pat, normalized):
            return (
                "deny",
                "FSM-STATE-PROTECTED",
                "Arquivos de estado da FSM (state.json, budget.json, *.sync.json) só são escritos pela própria FSM/hooks.",
            )
    if normalized.endswith("ops/governance/policy.json") or normalized.endswith(".agents/config.json"):
        return (
            "force_ask",
            "GOV-POLICY-EDIT",
            "Alteração em policy.json/config.json exige aprovação humana explícita.",
        )

    security = policy.get("security", {})
    for secret in security.get("secretPatterns", []):
        if re.search(secret["pattern"], content):
            return (
                "deny",
                secret["id"],
                f"Escrita bloqueada: {secret['reason']} Use Key Vault / Secrets Manager ou sessão local (az/aws login).",
            )

    if not normalized.endswith(".md"):
        for rule in security.get("blockedCodePatterns", []):
            if re.search(rule["pattern"], content):
                return "deny", rule["id"], rule["reason"]

    return "allow", "OK", "Escrita de arquivo aprovada pelo gate determinístico."


def evaluate_mcp_call(tool_name: str, args: dict, policy: dict) -> tuple[str, str, str]:
    mcp_gov = policy.get("mcpGovernance", {})
    effective_tool = str(args.get("ToolName", "") or tool_name)
    server_name = str(args.get("ServerName", ""))
    serialized_args = json.dumps(args, ensure_ascii=False)

    security = policy.get("security", {})
    for secret in security.get("secretPatterns", []):
        if re.search(secret["pattern"], serialized_args):
            return "deny", secret["id"], f"Chamada MCP bloqueada: {secret['reason']}"

    for rule in security.get("blockedCommandPatterns", []):
        if re.search(rule["pattern"], serialized_args):
            return rule.get("decision", "deny"), f"MCP-{rule['id']}", rule["reason"]

    for pat in mcp_gov.get("destructiveToolPatterns", []):
        if re.search(pat, effective_tool):
            return (
                "deny",
                "MCP-DESTRUCTIVE-BLOCKED",
                f"Operação MCP destrutiva '{effective_tool}' ({server_name or 'mcp'}) bloqueada pela política P0.",
            )

    for pat in mcp_gov.get("safeReadOnlyPatterns", []):
        if re.search(pat, effective_tool):
            return "allow", "MCP-READONLY-OK", "Operação MCP somente leitura/metadados permitida."

    for pat in mcp_gov.get("mutatingToolPatterns", []):
        if re.search(pat, effective_tool):
            return (
                "force_ask",
                "MCP-MUTATION-CONFIRM",
                f"Operação MCP mutável '{effective_tool}' ({server_name or 'mcp'}) exige SPEC LOCKED e confirmação humana.",
            )

    return "allow", "OK", "Chamada MCP aprovada."


# ---------------------------------------------------------------------------
# Fronteiras do modo auto e escopos de escrita
# ---------------------------------------------------------------------------
def _is_mcp_mutation(tool_name: str, args: dict, policy: dict) -> bool:
    effective_tool = str(args.get("ToolName", "") or tool_name)
    pats = policy.get("mcpGovernance", {}).get("mutatingToolPatterns", [])
    return any(re.search(p, effective_tool) for p in pats)


def evaluate_auto_mode(
    tool_name: str,
    args: dict,
    policy: dict,
    config: dict,
    auto_state: dict | None,
) -> tuple[str, str, str]:
    """Aplica `execution.auto_mode_boundaries` quando há uma SPEC `auto` em execução."""
    if not auto_state:
        return "allow", "OK", "Sem SPEC em modo auto."
    boundaries = config.get("execution", {}).get("auto_mode_boundaries", {})
    auto_pol = policy.get("autoModeBoundaries", {})
    spec_id = auto_state.get("spec_id", "?")

    max_calls = int(boundaries.get("max_tool_calls_per_spec", 0) or 0)
    if max_calls and int(auto_state.get("tool_calls", 0)) >= max_calls:
        return (
            "force_ask",
            "AUTO-TOOL-BUDGET",
            f"{spec_id}: orçamento de {max_calls} tool calls do modo auto atingido; confirme para continuar.",
        )

    cmd = str(args.get("CommandLine", "")) if tool_name == "run_command" else ""
    if cmd and boundaries.get("require_hitl_for_destructive_ops", True):
        for pat in auto_pol.get("destructiveCommandPatterns", []):
            if re.search(pat, cmd):
                return "force_ask", "AUTO-DESTRUCTIVE", f"{spec_id}: operação destrutiva no modo auto exige HITL."
    if cmd and boundaries.get("require_hitl_for_git_push", True):
        if re.search(auto_pol.get("gitPushPattern", r"(?i)\bgit\s+push\b"), cmd):
            return "force_ask", "AUTO-GIT-PUSH", f"{spec_id}: `git push` no modo auto exige confirmação humana."

    if boundaries.get("require_hitl_for_production_writes", True):
        prod_pats = auto_pol.get("productionTargetPatterns", [])
        if cmd:
            mut_pats = auto_pol.get("productionMutationCommandPatterns", [])
            if any(re.search(p, cmd) for p in mut_pats) and any(re.search(p, cmd) for p in prod_pats):
                return "force_ask", "AUTO-PROD-WRITE", f"{spec_id}: comando contra produção exige HITL no modo auto."
        if tool_name not in {"run_command", "write_file", "edit_file"} and _is_mcp_mutation(tool_name, args, policy):
            serialized = json.dumps(args, ensure_ascii=False)
            if any(re.search(p, serialized) for p in prod_pats):
                return "force_ask", "AUTO-PROD-WRITE", f"{spec_id}: mutação MCP em produção exige HITL no modo auto."

    return "allow", "OK", "Fronteiras do modo auto respeitadas."


def _match_scope(rel_path: str, pattern: str) -> bool:
    pattern = pattern.replace("\\", "/")
    if pattern.endswith("/"):
        return fnmatch.fnmatch(rel_path, pattern + "*")
    return fnmatch.fnmatch(rel_path, pattern)


def evaluate_write_scope(agent: str, target_path: str, workspace_root: Path, config: dict) -> tuple[str, str, str]:
    """Nega escrita fora do `write_scope` do agente (quando a identidade é conhecida)."""
    scopes = config.get("agents", {}).get("write_scopes", {})
    if not agent or agent not in scopes:
        return "allow", "OK", "Agente sem identidade/escopo declarado."
    path = Path(target_path)
    try:
        rel = path.resolve().relative_to(workspace_root.resolve()).as_posix() if path.is_absolute() else path.as_posix()
    except ValueError:
        return "deny", "SCOPE-OUTSIDE-WORKSPACE", f"{agent} não pode escrever fora do workspace: {target_path}"
    if rel.startswith("./"):
        rel = rel[2:]
    entry = scopes[agent]
    allowed = any(_match_scope(rel, p) for p in entry.get("allow", []))
    excluded = any(_match_scope(rel, p) for p in entry.get("exclude", []))
    if allowed and not excluded:
        return "allow", "SCOPE-OK", "Escrita dentro do escopo do agente."
    return "deny", "SCOPE-VIOLATION", f"Agente '{agent}' não tem permissão de escrita em '{rel}'."


def _worst(*results: tuple[str, str, str]) -> tuple[str, str, str]:
    return max(results, key=lambda r: DECISION_RANK.get(r[0], 2))


def evaluate(payload: dict, workspace_root: Path, policy: dict, config: dict) -> tuple[str, str, str]:
    tool_call = RT.normalize_tool_call(payload)
    tool_name = str(tool_call.get("name", ""))
    args = tool_call.get("args") or {}

    agent = RT.agent_identity(payload)
    if tool_name == "run_command":
        cmd = str(args.get("CommandLine", ""))
        base = _worst(evaluate_command(cmd, policy), evaluate_fsm_command(cmd, policy, agent))
    elif tool_name in {"write_file", "edit_file"}:
        base = evaluate_file_write(args, policy)
        base = _worst(base, evaluate_write_scope(agent, str(args.get("Path", "")), workspace_root, config))
    elif tool_name == "call_mcp_tool" or any(k in tool_name.lower() for k in ("fabric", "aws", "powerbi", "mcp")):
        base = evaluate_mcp_call(tool_name, args, policy)
    else:
        base = ("allow", "OK", "Ferramenta permitida.")

    if base[0] == "deny":
        return base
    results = [base] + [
        evaluate_auto_mode(tool_name, args, policy, config, st) for st in find_active_auto_specs(workspace_root)
    ]
    return _worst(*results)


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        sys.stdout.write(json.dumps({"decision": "allow"}))
        return

    payload = json.loads(raw)
    workspace_root = resolve_workspace_root(payload)
    policy = load_policy(workspace_root)
    config = load_config(workspace_root)

    decision, rule_id, reason = evaluate(payload, workspace_root, policy, config)
    if decision != "allow":
        record_gate_event(workspace_root, payload, decision, rule_id, reason)

    output = RT.pretool_output(payload, decision, f"[{rule_id}] {reason}")
    if output is not None:
        sys.stdout.write(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
