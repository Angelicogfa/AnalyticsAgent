#!/usr/bin/env python3
"""Curadoria offline de lições (v2.2, stdlib pura) — substitui o antigo agente de curadoria em runtime.

Lê a telemetria (`ops/telemetry/events.jsonl`) e o registro de padrões
(`ops/patterns/repetitive_tasks_registry.json`), agrupa ocorrências recorrentes e gera **propostas**
de SKILL/RULE somente quando a recorrência atinge `curation.min_recurrence_threshold` (padrão 3).

Nunca edita `.agents/rules/` nem `.agents/skills/`: o modo é `offline_pr_only` — um humano decide e abre PR
(usando as skills `skill-extractor` / `rule-promoter`).

Uso: python ops/curate_lessons.py [--root .] [--output ops/curation/proposals.json]
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
from pathlib import Path


def load_json(path: Path, default: dict) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def iter_events(path: Path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


def event_signature(ev: dict) -> tuple[str, str] | None:
    """Assinatura estável de um evento candidato a lição (sem conteúdo sensível)."""
    etype = ev.get("eventType", "")
    if etype == "PRE_TOOL_GATE" and ev.get("decision") in {"deny", "force_ask"}:
        return "rule", f"gate:{ev.get('ruleId', 'UNKNOWN')}"
    if etype == "POST_TOOL_USE" and ev.get("status") == "ERROR":
        # Normaliza números/caminhos para agrupar erros equivalentes
        err = re.sub(r"[0-9]+", "N", str(ev.get("error", "")))[:80]
        return "skill", f"tool-error:{ev.get('toolName', '?')}:{err}"
    if etype in {"PHASE_FAILED", "CIRCUIT_BREAKER_TRIGGERED"}:
        return "rule", f"fsm:{etype}:{ev.get('failedCheck', '?')}"
    return None


def count_earned_rules(root: Path) -> int:
    rules_dir = root / ".agents" / "rules"
    return sum(1 for rf in rules_dir.glob("*.md") if "Earned Rule" in rf.read_text(encoding="utf-8", errors="ignore"))


def curate(root: Path) -> dict:
    config = load_json(root / ".agents" / "config.json", {})
    overlay = root / ".agents" / "lib" / "org_overlay.py"
    if overlay.exists():
        import importlib.util

        spec = importlib.util.spec_from_file_location("aa_org_overlay", overlay)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            config = mod.effective_config(config, root)
    curation = config.get("curation", {})
    threshold = int(curation.get("min_recurrence_threshold", 3))
    max_rules = int(curation.get("max_active_earned_rules", 15))

    counter: collections.Counter[tuple[str, str]] = collections.Counter()
    for ev in iter_events(root / "ops" / "telemetry" / "events.jsonl"):
        sig = event_signature(ev)
        if sig:
            counter[sig] += 1

    proposals: list[dict] = []
    for (kind, signature), n in counter.most_common():
        if n >= threshold:
            proposals.append({"kind": kind, "source": "telemetry", "signature": signature, "occurrences": n})

    registry = load_json(root / "ops" / "patterns" / "repetitive_tasks_registry.json", {"patterns": []})
    for pat in registry.get("patterns", []):
        if int(pat.get("occurrences", 0)) >= threshold and not pat.get("extractedSkill"):
            proposals.append(
                {"kind": "skill", "source": "registry", "signature": pat.get("name", pat.get("id")),
                 "occurrences": int(pat["occurrences"])}
            )

    earned = count_earned_rules(root)
    new_rules = sum(1 for p in proposals if p["kind"] == "rule")
    warnings = []
    if earned + new_rules > max_rules:
        warnings.append(
            f"Orçamento de Earned Rules excedido ({earned} ativas + {new_rules} propostas > {max_rules}): "
            "pode/consolide regras antes de promover novas."
        )
    return {
        "generatedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": curation.get("mode", "offline_pr_only"),
        "threshold": threshold,
        "activeEarnedRules": earned,
        "maxActiveEarnedRules": max_rules,
        "proposals": proposals,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Curadoria offline de lições por recorrência.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    report = curate(root)
    out = Path(args.output) if args.output else root / "ops" / "curation" / "proposals.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Propostas de curadoria: {len(report['proposals'])} (limiar={report['threshold']}) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
