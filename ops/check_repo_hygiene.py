#!/usr/bin/env python3
"""Gate determinístico de higiene do repositório (v2.2, stdlib pura).

Verifica:
  1. Zero referências órfãs ao escopo FinOps removido.
  2. Zero referências aos IDs de agentes legados da v1 (removidos ou renomeados).
  3. `.agents/agents/` plano com exatamente os 7 agentes do registro em `.agents/config.json`,
     coerente com `.agents/agents.json`.
  4. Orçamento de contexto: `AGENTS.md` < 24 KB e AGENTS.md + `.agents/rules/*.md` (+ `.agents/org/rules/*.md`,
     quando houver overlay organizacional) consolidados < 24 KB.

Documentação histórica (CHANGELOG.md, docs/migration/) e este próprio script são permitidos.
Uso: python ops/check_repo_hygiene.py [--root .] [--output relatorio.json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

MAX_CONTEXT_BYTES = 24_000

# IDs da v1 que não existem mais na v2.2 (`data-engineer` foi preservado e por isso não está aqui).
LEGACY_AGENT_IDS = (
    "orchestrator",
    "planner-architect",
    "plan-reviewer-critic",
    "governance-auditor",
    "literature-researcher",
    "skill-curator",
    "data-scientist-statistician",
    "ds-eda-diagnostics",
    "ds-statistical-modeling",
    "ds-feature-engineer",
    "ds-ml-validation-calibration",
    "de-ingestion-contracts",
    "de-medallion-spark-sql",
    "de-finops-performance",
    "analytics-bi-specialist",
    "bi-semantic-tmdl-modeler",
    "bi-dax-performance-auditor",
    "bi-kpi-reconciliation",
    "backend-mlops-specialist",
    "mlops-serving-api-builder",
    "mlops-registry-drift-monitor",
)
FORBIDDEN_TERMS = {"FINOPS": re.compile(r"(?i)fin[\s_-]?ops")}
for _aid in LEGACY_AGENT_IDS:
    FORBIDDEN_TERMS[f"LEGACY-AGENT:{_aid}"] = re.compile(rf"(?<![\w./-]){re.escape(_aid)}(?![\w-])")

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
ALLOWED_HISTORICAL = ("CHANGELOG.md", "docs/migration/", "ops/check_repo_hygiene.py")
TEXT_SUFFIXES = {
    ".md", ".py", ".json", ".yaml", ".yml", ".toml", ".txt", ".ipynb", ".tmdl", ".cfg", ".ini", ".sh", ".svg",
}
SKIP_FILES = {"uv.lock"}


def iter_text_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.name in SKIP_FILES or path.suffix.lower() not in TEXT_SUFFIXES and path.name != ".gitignore":
            continue
        rel = path.relative_to(root).as_posix()
        if any(rel == a or rel.startswith(a) for a in ALLOWED_HISTORICAL):
            continue
        # Telemetria local transitória não é versionada
        if rel.startswith("ops/telemetry/"):
            continue
        yield path, rel


def scan_forbidden_terms(root: Path) -> list[dict]:
    findings: list[dict] = []
    for path, rel in iter_text_files(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, start=1):
            for rule_id, rx in FORBIDDEN_TERMS.items():
                if rx.search(line):
                    findings.append({"ruleId": rule_id, "file": rel, "line": lineno})
    return findings


def check_agents_topology(root: Path) -> list[dict]:
    findings: list[dict] = []
    agents_dir = root / ".agents" / "agents"
    cfg_path = root / ".agents" / "config.json"
    manifest_path = root / ".agents" / "agents.json"
    if not agents_dir.exists() or not cfg_path.exists():
        return [{"ruleId": "AGENTS-MISSING", "file": ".agents/", "line": 0}]

    registry = set(json.loads(cfg_path.read_text(encoding="utf-8")).get("agents", {}).get("registry", []))
    nested = [p for p in agents_dir.rglob("*") if p.is_dir()]
    files = {p.stem for p in agents_dir.glob("*.md")}
    if nested:
        findings.append({"ruleId": "AGENTS-NOT-FLAT", "file": ".agents/agents/", "line": 0})
    if len(files) != 7 or files != registry:
        findings.append(
            {"ruleId": "AGENTS-REGISTRY-MISMATCH", "file": ".agents/agents/", "line": 0,
             "detail": {"files": sorted(files), "registry": sorted(registry)}}
        )
    if manifest_path.exists():
        entries = json.loads(manifest_path.read_text(encoding="utf-8")).get("entries", [])
        paths = {e.get("path", "").rstrip("/") for e in entries}
        if paths != {".agents/agents"}:
            findings.append({"ruleId": "AGENTS-MANIFEST", "file": ".agents/agents.json", "line": 0})
    return findings


def check_context_budget(root: Path) -> list[dict]:
    findings: list[dict] = []
    agents_md = root / "AGENTS.md"
    total = agents_md.stat().st_size if agents_md.exists() else 0
    if total >= MAX_CONTEXT_BYTES:
        findings.append({"ruleId": "CONTEXT-AGENTS-MD", "file": "AGENTS.md", "line": 0, "bytes": total})
    for rf in sorted((root / ".agents" / "rules").glob("*.md")):
        total += rf.stat().st_size
    # Regras do overlay organizacional ($ANALYTICS_ORG_DIR ou .agents/org/) também consomem o orçamento de contexto
    env_org = os.environ.get("ANALYTICS_ORG_DIR", "").strip()
    org_dir = Path(env_org) if env_org and Path(env_org).is_dir() else root / ".agents" / "org"
    for rf in sorted((org_dir / "rules").glob("*.md")):
        total += rf.stat().st_size
    if total >= MAX_CONTEXT_BYTES:
        findings.append({"ruleId": "CONTEXT-CONSOLIDATED", "file": ".agents/rules/", "line": 0, "bytes": total})
    return findings


def run(root: Path) -> dict:
    findings = scan_forbidden_terms(root) + check_agents_topology(root) + check_context_budget(root)
    return {"root": str(root), "passed": not findings, "findingsCount": len(findings), "findings": findings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate de higiene do AnalyticsAgent v2.2.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    report = run(Path(args.root).resolve())
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for f in report["findings"][:50]:
        print(f"[{f['ruleId']}] {f['file']}:{f['line']}", file=sys.stderr)
    print(json.dumps({"passed": report["passed"], "findingsCount": report["findingsCount"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
