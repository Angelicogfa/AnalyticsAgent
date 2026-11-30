#!/usr/bin/env python3
"""Antigravity Stop hook (Modo Dual: grava em ops/telemetry do workspace ou PLUGIN_DATA).

v2.2: também expõe a checagem determinística de higiene de saída usada pelo `final_integrity_check`
da FSM: `python stop_gate.py --integrity-check --workspace <ws> [--spec-id <id>]` (exit 0 = íntegro).
Detecta arquivos temporários/checkpoints esquecidos em `outputs/`, `notebooks/` e `tests/specs/*/phase_*/`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path


def resolve_workspace_root(payload: dict) -> Path:
    workspace_paths = payload.get("workspacePaths") or []
    if workspace_paths:
        return Path(workspace_paths[0])
    return Path(__file__).resolve().parents[2]


def resolve_telemetry_path(workspace_root: Path) -> Path:
    ws_tel_dir = workspace_root / "ops" / "telemetry"
    if ws_tel_dir.exists():
        return ws_tel_dir / "events.jsonl"
    plugin_data = os.environ.get("PLUGIN_DATA", "").strip()
    if plugin_data:
        return Path(plugin_data) / "telemetry" / "events.jsonl"
    plugin_root = os.environ.get("PLUGIN_ROOT", "").strip()
    if plugin_root:
        return Path(plugin_root) / "ops" / "telemetry" / "events.jsonl"
    return ws_tel_dir / "events.jsonl"


TEMP_PATTERNS = ("*.tmp", "*.bak", "*.swp", "*~", ".ipynb_checkpoints")


def integrity_check(workspace_root: Path, spec_id: str = "") -> dict:
    roots = [workspace_root / "outputs", workspace_root / "notebooks"]
    if spec_id:
        roots = [workspace_root / "outputs" / spec_id, workspace_root / "notebooks" / spec_id]
    pattern = f"specs/{spec_id}/phase_*" if spec_id else "specs/*/phase_*"
    roots += sorted((workspace_root / "tests").glob(pattern))
    leftovers: list[str] = []
    for root in roots:
        if not root.exists():
            continue
        for pat in TEMP_PATTERNS:
            for hit in root.rglob(pat):
                leftovers.append(hit.relative_to(workspace_root).as_posix())
    return {"passed": not leftovers, "temporaryArtifacts": sorted(set(leftovers))}


def main() -> None:
    if "--integrity-check" in sys.argv:
        argv = sys.argv[1:]
        ws = Path(argv[argv.index("--workspace") + 1]) if "--workspace" in argv else Path.cwd()
        spec_id = argv[argv.index("--spec-id") + 1] if "--spec-id" in argv else ""
        report = integrity_check(ws, spec_id)
        sys.stdout.write(json.dumps(report, ensure_ascii=False))
        raise SystemExit(0 if report["passed"] else 1)

    raw = sys.stdin.read().strip()
    if raw:
        try:
            payload = json.loads(raw)
            workspace_root = resolve_workspace_root(payload)
            events_path = resolve_telemetry_path(workspace_root)
            events_path.parent.mkdir(parents=True, exist_ok=True)
            record = {
                "timestampUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "eventType": "TURN_STOP",
                "conversationId": payload.get("conversationId", ""),
                "modelName": payload.get("modelName", ""),
                "executionNum": payload.get("executionNum"),
                "terminationReason": payload.get("terminationReason", ""),
                "error": str(payload.get("error", ""))[:240],
            }
            with events_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass

    sys.stdout.write("{}")


if __name__ == "__main__":
    main()
