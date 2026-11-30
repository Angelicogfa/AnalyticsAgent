"""Execução real do roteiro `run_workflow` (phased_workflow.py) com globais simulados do runtime Antigravity:
modo Plugin Global (sem `.agents/` no workspace) e despacho de falhas de fase ao dono correto da tarefa."""

from __future__ import annotations

import ast
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from tests.conftest import REPO_ROOT, base_plan, load_module, phase, task, write_spec_pair


def _fast_track_plan(spec_id: str) -> dict:
    plan = base_plan(spec_id, ceremony="fast-track")
    plan["triage_assessment"].update(modifies_existing_artifact_only=True, no_new_ml_model_or_gold_table=True,
                                     creates_new_data_product=False, crosses_multiple_domains=False)
    domains = [c["domain"] for c in plan["methodology_coverage"]]
    marker = "src/data_products/analytics/kpi.py"
    exists = "python -c \"import pathlib,sys; sys.exit(0 if pathlib.Path('{}').exists() else 1)\""
    plan["phases"] = [phase(
        "P1", [task("P1-T1", "analytics-bi-engineer", "Data Quality", [marker], exists.format(marker))], domains,
        validation_flow={"base_checks": [exists.format("outputs/validado.json")]},
    )]
    return plan


def test_workflow_runs_in_plugin_mode_and_routes_failures_to_task_owner(tmp_path: Path, monkeypatch) -> None:
    plugin = tmp_path / "plugin"
    subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "warmup.py"), "install", "--source-dir", str(REPO_ROOT),
                    "--target-dir", str(plugin), "--no-mcp"], check=True, capture_output=True, text=True)
    ws = tmp_path / "projeto"
    (ws / "specs" / "schemas").mkdir(parents=True)
    (ws / "specs" / "schemas" / "plan.schema.json").write_text(
        (REPO_ROOT / "specs/schemas/plan.schema.json").read_text(encoding="utf-8"), encoding="utf-8")
    spec_cli = load_module("t_wf_spec_cli", plugin / "workflows" / "spec_cli.py")
    write_spec_pair(spec_cli, ws, _fast_track_plan("SPEC-2026-700"))
    assert not (ws / ".agents").exists()
    monkeypatch.setenv("PLUGIN_ROOT", str(plugin))

    calls: list[str] = []

    async def agent(prompt, schema, role, model):
        calls.append(role)
        if "FALHA DA VALIDAÇÃO DA FASE" in prompt:
            (ws / "outputs").mkdir(exist_ok=True)
            (ws / "outputs" / "validado.json").write_text("{}", encoding="utf-8")
        else:
            target = ws / "src/data_products/analytics/kpi.py"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# kpi\n", encoding="utf-8")
        return {"status": "DONE", "files_modified": [], "evidence_summary": "ok"}

    async def pipeline(items, fn):
        return [await fn(i) for i in items]

    printed: list[str] = []
    runtime = {
        "args": {"spec_id": "SPEC-2026-700", "execute": True, "max_iterations": 10},
        "agent": agent, "pipeline": pipeline, "WORKSPACES": [str(ws)],
        "phase": lambda name: None, "log": lambda msg: None,
        "print": lambda *a, **k: printed.append(" ".join(map(str, a))),
    }
    src = (REPO_ROOT / ".agents/workflows/phased_workflow.py").read_text(encoding="utf-8")
    code = compile(src, "phased_workflow.py", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    coro = eval(code, runtime)  # noqa: S307 - executa o próprio roteiro do repositório
    if coro is not None:
        asyncio.run(coro)

    final = json.loads(printed[-1])
    assert final["spec_status"] == "COMPLETED"
    # Tarefa despachada e falha de validação roteada ao dono da tarefa (nunca a um agente fixo)
    assert calls[0] == "orchestrator-architect: compile"  # SPEC começa em DRAFT
    assert calls[1:] and all(c == "analytics-bi-engineer: P1-T1" for c in calls[1:])
    assert not any(c.startswith("data-engineer") for c in calls)
