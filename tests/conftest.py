"""Fixtures compartilhadas da suíte v2.2 (sem dados pessoais reais: PII sintética é gerada em runtime)."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO_ROOT / ".agents" / "workflows"
DAMA_DOMAINS = json.loads(
    (REPO_ROOT / ".agents" / "methodologies" / "dama-dmbok" / "methodology.json").read_text(encoding="utf-8")
)["domains"]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def fsm():
    return load_module("t_fsm", WORKFLOWS / "data_task_orchestrator.py")


@pytest.fixture(scope="session")
def spec_cli():
    return load_module("t_spec_cli", WORKFLOWS / "spec_cli.py")


@pytest.fixture(scope="session")
def validator():
    return load_module("t_validate_plan", WORKFLOWS / "validate_plan.py")


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    """Workspace isolado com o harness (.agents/, schema, política) copiado do repositório."""
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(REPO_ROOT / ".agents", ws / ".agents", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(REPO_ROOT / "specs" / "schemas", ws / "specs" / "schemas")
    (ws / "ops" / "governance").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "ops" / "governance" / "policy.json", ws / "ops" / "governance" / "policy.json")
    (ws / "ops" / "telemetry").mkdir(parents=True)
    return ws


def task(tid: str, owner: str, domain: str, outs: list[str], cmd: str, deps: list[str] | None = None, **extra) -> dict:
    return {
        "id": tid,
        "title": f"Tarefa {tid} do plano de teste",
        "owner_agent": owner,
        "skills": [],
        "methodology_domain": domain,
        "depends_on": deps or [],
        "artifacts_out": outs,
        "verification_cmd": cmd,
        "definition_of_done": "Comando de verificação retorna exit code 0.",
        **extra,
    }


def phase(pid: str, tasks: list[dict], domains: list[str], **extra) -> dict:
    base = {
        "phase_id": pid,
        "name": f"Fase {pid} de teste",
        "methodology_domains": domains,
        "handles_personal_data": False,
        "deliverable_format": "sql_pipeline",
        "gate_mode": "auto",
        "max_phase_retries": 2,
        "tasks": tasks,
        "test_scenarios": [],
        "validation_flow": {
            "base_checks": ['python -c "print(1)"'],
            "run_accepted_scenarios_only": True,
            "run_prior_phase_regression": False,
            "require_critic_review": False,
        },
    }
    vf = extra.pop("validation_flow", {})
    base.update(extra)
    base["validation_flow"].update(vf)
    return base


def base_plan(spec_id: str = "SPEC-2026-101", **overrides) -> dict:
    """Plano standard válido de 2 fases (DAMA-DMBOK) com todos os domínios cobertos."""
    ok = 'python -c "print(0)"'
    p1_domains = DAMA_DOMAINS[:6]
    p2_domains = DAMA_DOMAINS[6:]
    plan = {
        "schema_version": "2.2",
        "spec_id": spec_id,
        "title": "Plano de teste automatizado",
        "status": "DRAFT",
        "methodology": "dama-dmbok",
        "execution_mode": "stepped",
        "ceremony": "standard",
        "default_ds_deliverable_format": "notebook",
        "lgpd_enabled": False,
        "intake_summary": {"clarification_rounds": 0, "assumptions": ["Premissa de teste"]},
        "triage_assessment": {
            "modifies_existing_artifact_only": False,
            "no_odcs_contract_breaking_change": True,
            "no_new_ml_model_or_gold_table": False,
            "creates_new_data_product": True,
            "changes_gold_schema_or_kpi_formula": False,
            "involves_statistical_modeling_or_ml": False,
            "crosses_multiple_domains": True,
            "rationale": "Cria novo produto de dados em múltiplos domínios.",
        },
        "methodology_coverage": [
            {"domain": d, "status": "APPLICABLE", "justification": "Coberto pelo plano de teste."} for d in DAMA_DOMAINS
        ],
        "adrs": [],
        "phases": [
            phase("P1", [
                task("P1-T1", "data-engineer", p1_domains[0], ["src/data_products/engineering/a.py"], ok),
                task("P1-T2", "data-engineer", p1_domains[1], ["contracts/a.odcs.yaml"], ok, ["P1-T1"]),
            ], p1_domains),
            phase("P2", [
                task("P2-T1", "analytics-bi-engineer", p2_domains[0], ["src/data_products/analytics/kpi.py"], ok,
                     ["P1-T2"]),
            ], p2_domains, validation_flow={"run_prior_phase_regression": True}),
        ],
    }
    plan.update(overrides)
    return copy.deepcopy(plan)


@pytest.fixture()
def plan_factory():
    return base_plan


def generate_valid_cpf(seed: str = "123456789") -> str:
    """Gera um CPF sintético com dígitos verificadores válidos (nunca versionado como literal)."""
    digits = [int(c) for c in seed]
    for size in (9, 10):
        total = sum(d * (size + 1 - i) for i, d in enumerate(digits[:size]))
        digits.append((total * 10) % 11 % 10)
    s = "".join(map(str, digits))
    return f"{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}"


FILLED_LABELS = (
    "Objetivo mensurável", "Fonte e destino dos dados", "Granularidade esperada", "Ambiente alvo",
    "Restrições operacionais e de privacidade", "Base legal", "Política de minimização e mascaramento",
)


def fill_spec_content(text: str) -> str:
    """Preenche os campos obrigatórios do template (Intake e Seção 8) com valores sintéticos."""
    for label in FILLED_LABELS:
        text = re.sub(rf"(?m)^(\s*-\s*\*\*{re.escape(label)}[^*]*\*\*:?\s*).*$",
                      lambda m: m.group(1) + "Valor definido no intake de teste.", text, count=1)
    return text


def write_spec_pair(spec_cli, ws: Path, plan: dict, *, complete: bool = True) -> tuple[Path, Path]:
    """Cria specs/active/<id>/ com plan.json e SPEC.md renderizado a partir do template da metodologia.

    `complete=True` preenche o Intake/Seção 8 e grava research_notes.md (grounding exigido em `standard`).
    """
    d = ws / "specs" / "active" / plan["spec_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "reviews").mkdir(exist_ok=True)
    plan_path = d / "plan.json"
    spec_path = d / "SPEC.md"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    tpl = (REPO_ROOT / ".agents" / "methodologies" / plan["methodology"] / "spec-template.md").read_text(encoding="utf-8")
    spec_path.write_text(fill_spec_content(tpl) if complete else tpl, encoding="utf-8")
    if complete:
        (d / "research_notes.md").write_text("# Research notes de teste\n\n" + "Premissa KB-001 validada. " * 12,
                                             encoding="utf-8")
    spec_cli.sync_from_plan(spec_path, plan_path)
    return spec_path, plan_path


def write_report(ws: Path, spec_id: str, name: str = "plan_review.md") -> str:
    rel = f"specs/active/{spec_id}/reviews/{name}"
    path = ws / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Parecer do governance-critic\n", encoding="utf-8")
    return rel
