"""Marco 2 — módulo LGPD opt-in: blindagem auto + lgpd, --check-pii, scan_pii_outputs.py e triagem forçada."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.conftest import REPO_ROOT, base_plan, generate_valid_cpf

ODCS = REPO_ROOT / ".agents/skills/odcs-contract-validator/scripts/validate_odcs.py"
SCAN = REPO_ROOT / ".agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py"
SCAN_CMD = "uv run python .agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py outputs/SPEC-2026-101"


def _lgpd_plan(gate: str = "auto", checks: list[str] | None = None) -> dict:
    plan = base_plan(lgpd_enabled=True, execution_mode="auto")
    p1 = plan["phases"][0]
    p1["handles_personal_data"] = True
    p1["gate_mode"] = gate
    if checks is not None:
        p1["validation_flow"]["base_checks"] = checks
    return plan


def test_auto_gate_with_personal_data_requires_pii_scan(validator) -> None:
    errors, _ = validator.validate(_lgpd_plan("auto"), REPO_ROOT)
    assert any(e.startswith("[R8]") and "scan_pii_outputs.py" in e for e in errors)
    assert validator.validate(_lgpd_plan("auto", ['python -c "1"', SCAN_CMD]), REPO_ROOT)[0] == []
    assert validator.validate(_lgpd_plan("human_checkpoint"), REPO_ROOT)[0] == []


def test_lgpd_disabled_allows_auto_gate(validator) -> None:
    plan = _lgpd_plan("auto")
    plan["lgpd_enabled"] = False
    errors, warnings = validator.validate(plan, REPO_ROOT)
    assert errors == [] and any("[R8]" in w for w in warnings)


def test_validate_odcs_requires_check_pii_when_lgpd_enabled(validator) -> None:
    cmd = "uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/a.odcs.yaml"
    plan = _lgpd_plan("human_checkpoint", [cmd])
    assert any("--check-pii" in e for e in validator.validate(plan, REPO_ROOT)[0])
    plan = _lgpd_plan("human_checkpoint", [cmd + " --check-pii"])
    assert validator.validate(plan, REPO_ROOT)[0] == []


def test_lgpd_forces_standard_ceremony(validator, fsm, workspace) -> None:
    plan = base_plan(ceremony="fast-track", lgpd_enabled=True)
    assert any("lgpd_enabled" in e for e in validator.validate(plan, REPO_ROOT)[0])
    fsm.main(["--root", str(workspace), "init", "--spec-id", "SPEC-2026-150", "--title", "LGPD força standard",
              "--ceremony", "fast-track", "--lgpd"])
    created = json.loads((workspace / "specs/active/SPEC-2026-150/plan.json").read_text(encoding="utf-8"))
    assert created["ceremony"] == "standard" and created["lgpd_enabled"] is True


def _contract_with_public_pii(tmp_path: Path) -> Path:
    src = (REPO_ROOT / "contracts/templates/data-contract.odcs.yaml").read_text(encoding="utf-8")
    extra = "      - name: cpf\n        logicalType: string\n        classification: public\n"
    marker = "    properties:\n"
    assert marker in src
    path = tmp_path / "pii.odcs.yaml"
    path.write_text(src.replace(marker, marker + extra, 1), encoding="utf-8")
    return path


def test_odcs_pii_is_advisory_without_flag_and_blocker_with_flag(tmp_path: Path) -> None:
    contract = _contract_with_public_pii(tmp_path)
    off = subprocess.run([sys.executable, str(ODCS), str(contract)], capture_output=True, text=True)
    on = subprocess.run([sys.executable, str(ODCS), str(contract), "--check-pii"], capture_output=True, text=True)
    assert off.returncode == 0 and json.loads(off.stdout)["counts"]["MAJOR"] >= 1
    assert on.returncode == 1 and json.loads(on.stdout)["counts"]["BLOCKER"] >= 1


def test_scan_pii_outputs_detects_and_redacts(tmp_path: Path) -> None:
    cpf = generate_valid_cpf()
    out = tmp_path / "outputs"
    out.mkdir()
    (out / "P1_metrics.json").write_text(json.dumps({"auc": 0.8, "amostra": cpf}), encoding="utf-8")
    nb = {"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": [
        {"cell_type": "code", "source": "print(x)", "metadata": {}, "execution_count": 1,
         "outputs": [{"output_type": "stream", "name": "stdout", "text": ["contato: fulano@empresa-real.com.br\n"]}]}]}
    (out / "P1_x.ipynb").write_text(json.dumps(nb), encoding="utf-8")
    report = tmp_path / "rep.json"
    res = subprocess.run([sys.executable, str(SCAN), str(out), "--output", str(report)], capture_output=True, text=True)
    assert res.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["counts"]["CPF"] == 1 and data["counts"]["EMAIL"] == 1
    assert cpf not in res.stdout and cpf not in report.read_text(encoding="utf-8")


def test_scan_pii_ignores_invalid_checksums_and_doc_domains(tmp_path: Path) -> None:
    f = tmp_path / "ok.md"
    f.write_text("id 123.456.789-00 e contato dev@example.com\n", encoding="utf-8")
    assert subprocess.run([sys.executable, str(SCAN), str(f)], capture_output=True, text=True).returncode == 0


def test_secrets_gate_stays_active_with_lgpd_disabled(tmp_path: Path) -> None:
    cfg = json.loads((REPO_ROOT / ".agents/config.json").read_text(encoding="utf-8"))
    assert cfg["compliance"]["lgpd"]["enabled"] is False
    payload = {"workspacePaths": [str(tmp_path)],
               "toolCall": {"name": "write_file", "args": {"Path": "src/x.py", "Content": "k='AKIA" + "Q" * 16 + "'"}}}
    res = subprocess.run([sys.executable, str(REPO_ROOT / ".agents/hooks/security_gate.py")], input=json.dumps(payload),
                         capture_output=True, text=True, check=True)
    assert json.loads(res.stdout)["decision"] == "deny"
