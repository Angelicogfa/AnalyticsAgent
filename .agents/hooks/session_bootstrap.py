#!/usr/bin/env python3
"""SessionStart hook (Antigravity + Claude Code; workspace template ou Plugin Global via PLUGIN_ROOT/CLAUDE_PLUGIN_ROOT).

No Claude Code, plugins não carregam CLAUDE.md/rules: quando o workspace não tem `AGENTS.md` (plugin instalado num
projeto externo), as regras P0 são injetadas como `additionalContext` (teto de 10.000 caracteres do runtime), junto
com os caminhos absolutos dos scripts determinísticos do harness instalado.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ORG_RULES_INJECT_MAX_BYTES = 8_000  # teto de contexto para regras do overlay injetadas no bootstrap
CLAUDE_CONTEXT_MAX_CHARS = 9_800  # Claude Code limita additionalContext a 10.000 caracteres


def harness_commands_note(harness: Path) -> str:
    """Caminhos absolutos dos scripts do harness (o plugin não fica em `.agents/` do workspace)."""
    wf = harness / "workflows"
    return (
        "\n\n--- HARNESS (Plugin Global) ---\n"
        f"Raiz do harness: {harness}. Execute os scripts determinísticos a partir da raiz do workspace com:\n"
        f'- FSM: python3 "{wf / "data_task_orchestrator.py"}" <init|submit|review|approve|next|status|...> --spec-id <ID>\n'
        f'- SSOT: python3 "{wf / "spec_cli.py"}" sync --spec-id <ID>\n'
        f'- Validação: python3 "{wf / "validate_plan.py"}" specs/active/<ID>/plan.json\n'
        f"- Skills/scripts: {harness / 'skills'}/<skill>/scripts/. Regras completas: {harness / 'rules'}/*.md.\n"
        "Onde a documentação citar `.agents/...`, use os caminhos acima. "
        "Fluxo com subagentes no Claude Code: skill `analytics-agent:run-spec`."
    )


def claude_rules_context(workspace_root: Path, harness: Path) -> str:
    """AGENTS.md do plugin injetado apenas quando o workspace não tem o seu (o CLAUDE.md do clone já o importa)."""
    if (workspace_root / "AGENTS.md").exists():
        return ""
    agents_md = harness.parent / "AGENTS.md"
    if not agents_md.exists():
        return ""
    return "\n\n--- REGRAS P0 (AGENTS.md do plugin) ---\n" + agents_md.read_text(encoding="utf-8").strip()


def cap_chars(text: str, limit: int, pointer: str) -> str:
    if len(text) <= limit:
        return text
    note = f"\n[...] contexto truncado no bootstrap; leia o restante em {pointer}."
    return text[: max(0, limit - len(note))] + note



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


def resolve_plugin_root() -> Path | None:
    return RT.plugin_root()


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


def list_active_specs(workspace_root: Path) -> list[str]:
    """Lista SPECs v2.2 (`specs/active/<SPEC-ID>/`) com status do plano, modo e fase corrente."""
    active_dir = workspace_root / "specs" / "active"
    if not active_dir.exists():
        return []
    summaries: list[str] = []
    for spec_dir in sorted(p for p in active_dir.iterdir() if p.is_dir()):
        status, mode, phase = "UNKNOWN", "?", "-"
        plan_file = spec_dir / "plan.json"
        state_file = spec_dir / "state.json"
        try:
            if plan_file.exists():
                plan = json.loads(plan_file.read_text(encoding="utf-8"))
                status, mode = plan.get("status", status), plan.get("execution_mode", mode)
            if state_file.exists():
                state = json.loads(state_file.read_text(encoding="utf-8"))
                status = state.get("spec_status", status)
                cur = state.get("current_phase")
                if cur:
                    phase = f"{cur}:{state.get('phases', {}).get(cur, {}).get('state', '?')}"
        except (OSError, json.JSONDecodeError):
            status = "INVALID_JSON"
        summaries.append(f"{spec_dir.name} [status={status}, mode={mode}, phase={phase}]")
    return summaries


def load_config(workspace_root: Path) -> dict:
    candidates = [workspace_root / ".agents" / "config.json"]
    plugin_root = resolve_plugin_root()
    if plugin_root:
        candidates.append(plugin_root / "config.json")
    candidates.append(Path(__file__).resolve().parent.parent / "config.json")
    config: dict = {}
    for c in candidates:
        if c.exists():
            try:
                config = json.loads(c.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                config = {}
            break
    org = _org_overlay()
    return org.effective_config(config, workspace_root) if org else config


def count_skill_candidates(workspace_root: Path, threshold: int = 3) -> int:
    reg_path = workspace_root / "ops" / "patterns" / "repetitive_tasks_registry.json"
    if not reg_path.exists():
        return 0
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
        return sum(
            1
            for item in data.get("patterns", [])
            if item.get("occurrences", 0) >= threshold and not item.get("extractedSkill")
        )
    except Exception:
        return 0


def count_inbox_pdfs(workspace_root: Path) -> int:
    inbox_dir = workspace_root / "knowledge" / "inbox"
    if not inbox_dir.exists():
        return 0
    return len(list(inbox_dir.glob("*.pdf")))


def main() -> None:
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    workspace_root = resolve_workspace_root(payload)
    plugin_root = resolve_plugin_root()

    mode = "Plugin Global" if plugin_root else "Workspace"
    config = load_config(workspace_root)
    threshold = int(config.get("curation", {}).get("min_recurrence_threshold", 3))
    methodology = config.get("methodology", {}).get("active", "dama-dmbok")
    lgpd = config.get("compliance", {}).get("lgpd", {}).get("enabled", False)
    exec_mode = config.get("execution", {}).get("default_mode", "stepped")
    specs = list_active_specs(workspace_root)
    candidates = count_skill_candidates(workspace_root, threshold)
    inbox_pdfs = count_inbox_pdfs(workspace_root)

    spec_line = ", ".join(specs) if specs else "nenhuma SPEC ativa em specs/active/"
    org = _org_overlay()
    org_dir = org.find_org_dir(workspace_root) if org else None
    org_rules_text = ""
    if org_dir:
        rule_files = org.org_rule_files(org_dir)
        org_note = (
            f" Padrões organizacionais ativos: '{org.org_manifest(org_dir).get('id')}' ({org_dir})"
            + (f"; regras da organização: {', '.join(p.name for p in rule_files)} (conteúdo abaixo)."
               if rule_files else ".")
        )
        # No modo repositório as regras do overlay não são carregadas nativamente: injeta o conteúdo (orçamento)
        budget = ORG_RULES_INJECT_MAX_BYTES
        chunks = [p.read_text(encoding="utf-8").strip() for p in rule_files]
        joined = "\n\n".join(chunks)
        if joined:
            org_rules_text = joined if len(joined.encode("utf-8")) <= budget else (
                joined.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
                + "\n[...] regras da organização truncadas no bootstrap; leia os arquivos completos."
            )
    else:
        org_note = " Padrões organizacionais: nenhum overlay (apenas padrões do projeto)."
    kb_note = f" PDFs novos em knowledge/inbox/: {inbox_pdfs}." if inbox_pdfs else ""
    warmup_hint = (
        " Workspace ainda sem estrutura de dados? Use a skill `project-warmup` (init-workspace)."
        if plugin_root and not (workspace_root / "specs").exists()
        else ""
    )
    is_claude = RT.is_claude_code(payload)
    if is_claude:
        mode += " · Claude Code"
    msg = (
        f"[AnalyticsAgent v2.2 — Modo {mode}] Metodologia: {methodology} | modo padrão: {exec_mode} | "
        f"LGPD: {'ativo' if lgpd else 'desativado (opt-in)'}.{org_note} "
        f"SPECs ativas: {spec_line}. "
        f"Padrões com recorrência >= {threshold} aguardando curadoria offline: {candidates}.{kb_note}{warmup_hint} "
        "Lembrete P0: Intake -> Triagem -> Grounding -> SPEC.md + plan.json (spec_cli.py sync) -> "
        "governance-critic -> Spec Lock -> loop de fases (data_task_orchestrator.py next). "
        "Guardrails determinísticos e telemetria estão ativos."
    )
    comm = config.get("communication", {})
    language, instruction = comm.get("language", ""), comm.get("instruction", "")
    if language:
        msg += f" Idioma obrigatório ({language}): {instruction}"
    forbidden = config.get("intake", {}).get("forbid_silent_inference_of", [])
    if forbidden:
        msg += f" Proibido inferir em silêncio (Clarification Gate): {', '.join(forbidden)}."
    harness = RT.harness_root(Path(__file__).resolve().parent.parent)
    if is_claude and plugin_root:
        msg += harness_commands_note(harness)
        msg += claude_rules_context(workspace_root, harness)
    if org_rules_text:
        msg += "\n\n--- REGRAS DA ORGANIZAÇÃO (overlay) ---\n" + org_rules_text
    if is_claude:
        msg = cap_chars(msg, CLAUDE_CONTEXT_MAX_CHARS, str(harness.parent / "AGENTS.md"))

    sys.stdout.write(json.dumps(RT.session_start_output(payload, msg), ensure_ascii=False))


if __name__ == "__main__":
    main()
