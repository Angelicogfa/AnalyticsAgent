"""Marco 1 — gate de higiene: zero referências órfãs ao escopo removido e topologia de 7 agentes."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from tests.conftest import REPO_ROOT, load_module

HYGIENE = REPO_ROOT / "ops" / "check_repo_hygiene.py"


def test_repository_is_clean() -> None:
    res = subprocess.run([sys.executable, str(HYGIENE), "--root", str(REPO_ROOT)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr[-2000:]


def _mini_repo(tmp_path: Path) -> Path:
    root = tmp_path / "mini"
    (root / ".agents" / "rules").mkdir(parents=True)
    shutil.copytree(REPO_ROOT / ".agents" / "agents", root / ".agents" / "agents")
    for name in ("config.json", "agents.json"):
        shutil.copy2(REPO_ROOT / ".agents" / name, root / ".agents" / name)
    (root / "AGENTS.md").write_text("# raiz\n", encoding="utf-8")
    return root


def test_detects_removed_cost_scope_and_legacy_agent_ids(tmp_path: Path) -> None:
    hygiene = load_module("t_hygiene", HYGIENE)
    root = _mini_repo(tmp_path)
    assert hygiene.run(root)["passed"] is True
    term = "Fin" + "Ops"
    legacy = "governance-" + "auditor"
    (root / "doc.md").write_text(f"Regra de {term}\nChame o `{legacy}`.\n", encoding="utf-8")
    ids = {f["ruleId"] for f in hygiene.run(root)["findings"]}
    assert "FIN" + "OPS" in ids and f"LEGACY-AGENT:{legacy}" in ids


def test_historical_docs_and_new_ids_are_allowed(tmp_path: Path) -> None:
    hygiene = load_module("t_hygiene2", HYGIENE)
    root = _mini_repo(tmp_path)
    (root / "docs" / "migration").mkdir(parents=True)
    (root / "docs" / "migration" / "old.md").write_text("orches" + "trator plan-reviewer-" + "critic\n", encoding="utf-8")
    (root / "ok.md").write_text("`orchestrator-architect` e data_task_orchestrator.py e `data-engineer`\n",
                                encoding="utf-8")
    assert hygiene.run(root)["passed"] is True


def test_detects_nested_agents_and_context_overflow(tmp_path: Path) -> None:
    hygiene = load_module("t_hygiene3", HYGIENE)
    root = _mini_repo(tmp_path)
    (root / ".agents" / "agents" / "nested").mkdir()
    (root / ".agents" / "rules" / "big.md").write_text("x" * 25_000, encoding="utf-8")
    ids = {f["ruleId"] for f in hygiene.run(root)["findings"]}
    assert {"AGENTS-NOT-FLAT", "CONTEXT-CONSOLIDATED"} <= ids


def test_curate_lessons_proposes_only_recurrent_patterns(tmp_path: Path) -> None:
    import json

    curate = load_module("t_curate", REPO_ROOT / "ops" / "curate_lessons.py")
    root = _mini_repo(tmp_path)
    tel = root / "ops" / "telemetry"
    tel.mkdir(parents=True)
    events = [{"eventType": "PRE_TOOL_GATE", "decision": "deny", "ruleId": "SEC-SQL-DROP"}] * 3
    events += [{"eventType": "PRE_TOOL_GATE", "decision": "deny", "ruleId": "SEC-AWS-KEY"}] * 2
    events += [{"eventType": "CIRCUIT_BREAKER_TRIGGERED", "failedCheck": "test_hash_mismatch"}] * 3
    tel.joinpath("events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    (root / "ops" / "patterns").mkdir(parents=True)
    (root / "ops" / "patterns" / "repetitive_tasks_registry.json").write_text(json.dumps({"patterns": [
        {"id": "PAT-9", "name": "validar-delta", "occurrences": 4, "extractedSkill": None},
        {"id": "PAT-8", "name": "ja-extraida", "occurrences": 9, "extractedSkill": "x"},
    ]}), encoding="utf-8")
    rep = curate.curate(root)
    sigs = {p["signature"] for p in rep["proposals"]}
    assert sigs == {"gate:SEC-SQL-DROP", "fsm:CIRCUIT_BREAKER_TRIGGERED:test_hash_mismatch", "validar-delta"}
    assert rep["mode"] == "offline_pr_only" and rep["threshold"] == 3
    # Nunca altera regras ou skills
    assert sorted(p.name for p in (root / ".agents" / "rules").iterdir()) == []
