#!/usr/bin/env python3
"""Antigravity SessionStart hook (Modo Dual: workspace template ou Plugin Global via PLUGIN_ROOT)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def resolve_workspace_root(payload: dict) -> Path:
    workspace_paths = payload.get("workspacePaths") or []
    if workspace_paths:
        return Path(workspace_paths[0])
    return Path(__file__).resolve().parents[2]


def resolve_plugin_root() -> Path | None:
    raw = os.environ.get("PLUGIN_ROOT", "").strip()
    return Path(raw) if raw else None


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
    if org_dir:
        rules = [p.name for p in org.org_rule_files(org_dir)]
        org_note = (
            f" Padrões organizacionais ativos: '{org.org_manifest(org_dir).get('id')}' ({org_dir})"
            + (f"; leia também as regras da organização: {', '.join(rules)}." if rules else ".")
        )
    else:
        org_note = " Padrões organizacionais: nenhum overlay (apenas padrões do projeto)."
    kb_note = f" PDFs novos em knowledge/inbox/: {inbox_pdfs}." if inbox_pdfs else ""
    warmup_hint = (
        " Workspace ainda sem estrutura de dados? Use a skill `project-warmup` (init-workspace)."
        if plugin_root and not (workspace_root / "specs").exists()
        else ""
    )
    msg = (
        f"[AnalyticsAgent v2.2 — Modo {mode}] Metodologia: {methodology} | modo padrão: {exec_mode} | "
        f"LGPD: {'ativo' if lgpd else 'desativado (opt-in)'}.{org_note} "
        f"SPECs ativas: {spec_line}. "
        f"Padrões com recorrência >= {threshold} aguardando curadoria offline: {candidates}.{kb_note}{warmup_hint} "
        "Lembrete P0: Intake -> Triagem -> Grounding -> SPEC.md + plan.json (spec_cli.py sync) -> "
        "governance-critic -> Spec Lock -> loop de fases (data_task_orchestrator.py next). "
        "Guardrails determinísticos e telemetria estão ativos."
    )

    output = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": msg,
                }
            }
        ]
    }
    sys.stdout.write(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
