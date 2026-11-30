"""Integridade estrutural do harness v2.2: JSON/Python válidos, 7 agentes, skills, orçamento de contexto,
CLIs de skills e Modo Dual (Plugin Global)."""

from __future__ import annotations

import ast
import json
import os
import py_compile
import re
import subprocess
import sys
from pathlib import Path

from data_products.common.config import RuntimeConfig

REPO_ROOT = Path(__file__).resolve().parents[1]
SKIP = {".venv", "node_modules", "__pycache__", ".git"}


def _files(pattern: str) -> list[Path]:
    return [p for p in REPO_ROOT.rglob(pattern) if not SKIP & set(p.relative_to(REPO_ROOT).parts)]


def test_all_json_files_are_valid() -> None:
    files = _files("*.json")
    assert len(files) >= 10
    for jf in files:
        json.loads(jf.read_text(encoding="utf-8"))


def test_all_python_scripts_compile() -> None:
    for pf in _files("*.py"):
        if pf.name == "phased_workflow.py":  # script run_workflow com await no topo do módulo
            compile(pf.read_text(encoding="utf-8"), str(pf), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
        else:
            py_compile.compile(str(pf), doraise=True)


def test_hooks_and_workflows_use_only_stdlib() -> None:
    allowed_third_party: set[str] = set()
    stdlib = set(sys.stdlib_module_names)
    for folder in (".agents/hooks", ".agents/workflows"):
        for pf in (REPO_ROOT / folder).glob("*.py"):
            tree = compile(pf.read_text(encoding="utf-8"), str(pf), "exec",
                           flags=ast.PyCF_ONLY_AST | ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module.split(".")[0]]
                for n in names:
                    assert n in stdlib or n == "__future__" or n in allowed_third_party, f"{pf.name} importa {n}"


def test_notebook_runtime_dependencies_declared() -> None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for dep in ("nbclient", "ipykernel"):
        assert dep in text


def test_rule_files_respect_context_budget() -> None:
    agents_md = REPO_ROOT / "AGENTS.md"
    assert agents_md.stat().st_size < 24_000
    rules = sorted((REPO_ROOT / ".agents" / "rules").glob("*.md"))
    assert [r.name for r in rules] == [
        "00-core-governance.md", "01-statistical-and-data-rigor.md", "02-mcp-auth-and-tls-runtime.md",
    ]
    consolidated = agents_md.stat().st_size + sum(r.stat().st_size for r in rules)
    assert consolidated < 24_000, consolidated


def test_exactly_seven_flat_agents_match_registry_and_skills() -> None:
    agents_dir = REPO_ROOT / ".agents" / "agents"
    cfg = json.loads((REPO_ROOT / ".agents" / "config.json").read_text(encoding="utf-8"))
    files = sorted(agents_dir.glob("*.md"))
    assert len(files) == 7 and not [p for p in agents_dir.iterdir() if p.is_dir()]
    assert {f.stem for f in files} == set(cfg["agents"]["registry"])
    manifest = json.loads((REPO_ROOT / ".agents" / "agents.json").read_text(encoding="utf-8"))
    assert [e["path"] for e in manifest["entries"]] == [".agents/agents"]

    existing_skills = {p.name for p in (REPO_ROOT / ".agents" / "skills").iterdir() if p.is_dir()}
    for af in files:
        text = af.read_text(encoding="utf-8")
        assert re.search(rf"(?m)^name:\s*{re.escape(af.stem)}$", text)
        assert re.search(r"(?m)^model:\s*(pro|flash)$", text)
        m = re.search(r"(?ms)^skills:\n((?:\s+-\s+[a-z0-9-]+\n)+)", text)
        assert m, af.name
        for sk in re.findall(r"-\s+([a-z0-9-]+)", m.group(1)):
            assert sk in existing_skills, f"{af.name} -> skill inexistente {sk}"
            assert (REPO_ROOT / ".agents" / "skills" / sk / "SKILL.md").exists()
        scope = re.search(r"(?ms)^write_scope:\n((?:\s+-\s+\S+\n)+)", text)
        assert scope, f"{af.name} sem write_scope"
        declared = re.findall(r"-\s+(\S+)", scope.group(1))
        assert declared == cfg["agents"]["write_scopes"][af.stem]["allow"]


def test_write_scopes_are_disjoint_between_planner_tester_and_executors() -> None:
    scopes = json.loads((REPO_ROOT / ".agents" / "config.json").read_text(encoding="utf-8"))["agents"]["write_scopes"]
    assert scopes["orchestrator-architect"]["allow"] == ["specs/"]
    assert set(scopes["governance-critic"]["allow"]) == {"tests/specs/*/phase_*/", "specs/active/*/reviews/"}
    assert "specs/active/*/state.json" in scopes["orchestrator-architect"]["exclude"]
    for ex in ("data-engineer", "data-scientist", "analytics-bi-engineer", "mlops-engineer"):
        assert not any(p.startswith(("tests/phase", "specs/")) for p in scopes[ex]["allow"]), ex


def test_runtime_config_blocks_tls_bypass(monkeypatch) -> None:
    for key in ("NODE_TLS_REJECT_UNAUTHORIZED", "AZURE_CLI_DISABLE_CONNECTION_VERIFICATION",
                "REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
        monkeypatch.delenv(key, raising=False)
    assert RuntimeConfig.from_env().tls_verify_arg() is True
    monkeypatch.setenv("NODE_TLS_REJECT_UNAUTHORIZED", "0")
    try:
        RuntimeConfig.from_env()
        raise AssertionError("RuntimeConfig deveria rejeitar bypass TLS")
    except RuntimeError:
        pass


def test_pbip_precheck_passes_on_clean_repo_directory(tmp_path: Path) -> None:
    precheck = REPO_ROOT / ".agents/skills/powerbi-pbip-semantic-ops/scripts/pbip_precheck.py"
    out = tmp_path / "pbip_report.json"
    subprocess.run(
        [sys.executable, str(precheck), "--path", str(REPO_ROOT / "src/data_products/analytics/pbip"),
         "--output", str(out)],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["passed"] is True


def test_skill_clis(tmp_path: Path) -> None:
    odcs_cli = REPO_ROOT / ".agents/skills/odcs-contract-validator/scripts/validate_odcs.py"
    odcs_out = tmp_path / "odcs.json"
    subprocess.run(
        [sys.executable, str(odcs_cli), "--contract", str(REPO_ROOT / "contracts/templates/data-contract.odcs.yaml"),
         "--output", str(odcs_out)],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(odcs_out.read_text(encoding="utf-8"))["passed"] is True

    diag_cli = REPO_ROOT / ".agents/skills/statistical-diagnostics-runner/scripts/run_diagnostics.py"
    train_csv, oot_csv = tmp_path / "train.csv", tmp_path / "oot.csv"
    rows_train = ["x1,x2,y,prob"] + [f"{i},{i * 2},{i % 2},{0.8 if i % 2 else 0.2}" for i in range(1, 31)]
    rows_oot = ["x1,x2,y,prob"] + [f"{i + 50},{i * 2 + 100},{i % 2},{0.8 if i % 2 else 0.2}" for i in range(1, 31)]
    train_csv.write_text("\n".join(rows_train), encoding="utf-8")
    oot_csv.write_text("\n".join(rows_oot), encoding="utf-8")
    diag_out = tmp_path / "diag.json"
    subprocess.run(
        [sys.executable, str(diag_cli), "--train-csv", str(train_csv), "--oot-csv", str(oot_csv),
         "--target-col", "y", "--prob-col", "prob", "--output", str(diag_out)],
        check=True, capture_output=True, text=True,
    )
    diag = json.loads(diag_out.read_text(encoding="utf-8"))
    assert len(diag["highCollinearityPairs"]) >= 1 and len(diag["psiAlerts"]) >= 1
    assert diag["targetSummary"]["brierScore"] == 0.04

    leak_cli = REPO_ROOT / ".agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py"
    bad = tmp_path / "bad_ml"
    bad.mkdir()
    (bad / "pipe.py").write_text("X = scaler.fit_transform(df)\nX_tr, X_te = train_test_split(X, y)\n", encoding="utf-8")
    res = subprocess.run([sys.executable, str(leak_cli), "--path", str(bad), "--output", str(tmp_path / "l.json")],
                         capture_output=True, text=True)
    assert res.returncode == 1

    scaf_cli = REPO_ROOT / ".agents/skills/medallion-pipeline-scaffolder/scripts/scaffold_pipeline.py"
    subprocess.run([sys.executable, str(scaf_cli), "--help"], check=True, capture_output=True, text=True)


def test_dual_mode_global_plugin_install_and_init_workspace(tmp_path: Path) -> None:
    warmup = REPO_ROOT / "scripts" / "warmup.py"
    plugin_dir = tmp_path / "global_plugins" / "analytics-agent"
    plugin_data = tmp_path / "plugin_data"
    external_ws = tmp_path / "external_data_project"
    external_ws.mkdir()

    subprocess.run([sys.executable, str(warmup), "install", "--source-dir", str(REPO_ROOT), "--target-dir",
                    str(plugin_dir)], check=True, capture_output=True, text=True)
    manifest = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "analytics-agent" and manifest["version"] == "2.3.1"
    for rel in ("assets/logo.svg", "mcp_config.json", "hooks.json", "hooks/security_gate.py", "config.json",
                "methodologies/dama-dmbok/methodology.json", "methodologies/crisp-dm/methodology.json",
                "schemas/plan.schema.json", "workflows/data_task_orchestrator.py", "ops/governance/policy.json"):
        assert (plugin_dir / rel).exists(), rel
    assert (plugin_dir / "rules" / "AGENTS.md").stat().st_size < 24_000
    assert len(list((plugin_dir / "agents").glob("*.md"))) == 7

    st = json.loads(subprocess.run([sys.executable, str(warmup), "status", "--target-dir", str(plugin_dir)],
                                   check=True, capture_output=True, text=True).stdout)
    assert st["installed"] is True and st["agentsCount"] == 7

    env = os.environ.copy()
    env["PLUGIN_ROOT"] = str(plugin_dir)
    env["PLUGIN_DATA"] = str(plugin_data)
    payload = {"conversationId": "dual-test", "workspacePaths": [str(external_ws)], "modelName": "pro", "stepIdx": 1,
               "toolCall": {"id": "t1", "name": "run_command",
                            "args": {"CommandLine": "aws s3 rm s3://prod-bucket --recursive"}}}
    hook = subprocess.run([sys.executable, str(plugin_dir / "hooks" / "security_gate.py")], input=json.dumps(payload),
                          env=env, capture_output=True, text=True, check=True)
    assert json.loads(hook.stdout)["decision"] == "deny"
    assert (plugin_data / "telemetry" / "events.jsonl").exists()
    assert not (external_ws / "ops").exists()

    init = json.loads(subprocess.run(
        [sys.executable, str(warmup), "init-workspace", "--workspace", str(external_ws), "--plugin-dir", str(plugin_dir)],
        check=True, capture_output=True, text=True).stdout)
    assert init["dotAgentsCopied"] is False
    assert (external_ws / "specs" / "templates" / "dama-dmbok.spec-template.md").exists()
    assert (external_ws / "specs" / "schemas" / "plan.schema.json").exists()
    assert (external_ws / "contracts" / "templates").exists()
    assert not (external_ws / ".agents").exists()

    # FSM do plugin opera no workspace externo (config/metodologias resolvidas via plugin)
    fsm = plugin_dir / "workflows" / "data_task_orchestrator.py"
    res = subprocess.run([sys.executable, str(fsm), "--root", str(external_ws), "init", "--spec-id", "SPEC-2026-777",
                          "--title", "SPEC em workspace externo"], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert (external_ws / "specs" / "active" / "SPEC-2026-777" / "SPEC.md").exists()
