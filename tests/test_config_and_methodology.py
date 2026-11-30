"""Marco 2 — config.json v2.2 e metodologias pluggables (Strategy sem vazamento de abstração)."""

from __future__ import annotations

import json
import re

from tests.conftest import REPO_ROOT, base_plan

CONFIG = json.loads((REPO_ROOT / ".agents" / "config.json").read_text(encoding="utf-8"))
METH_DIR = REPO_ROOT / ".agents" / "methodologies"


def test_config_contract_and_safe_defaults() -> None:
    assert CONFIG["schema_version"] == "2.2"
    for key in ("methodology", "intake", "triage_rules", "deliverables", "testing", "execution", "compliance",
                "model_tiering", "curation", "agents"):
        assert key in CONFIG
    assert CONFIG["methodology"]["active"] == "dama-dmbok"
    assert CONFIG["execution"]["default_mode"] == "stepped"
    assert CONFIG["execution"]["default_ceremony"] == "standard"
    assert CONFIG["deliverables"]["analytics_ds_format"]["default"] == "notebook"
    assert CONFIG["compliance"]["lgpd"]["enabled"] is False
    assert CONFIG["intake"]["max_clarification_rounds"] == 1 and CONFIG["intake"]["max_questions_per_round"] == 5
    assert CONFIG["testing"]["scenarios_optional"] is True
    assert CONFIG["testing"]["auto_mode_suggestion_policy"] in CONFIG["testing"]["allowed_auto_suggestion_policies"]
    assert CONFIG["curation"]["min_recurrence_threshold"] == 3
    assert ("fin" + "ops") not in json.dumps(CONFIG).lower()


def test_every_available_methodology_honours_extension_contract() -> None:
    available = CONFIG["methodology"]["available"]
    assert available[:2] == ["dama-dmbok", "crisp-dm"]
    for mid in available:
        folder = METH_DIR / mid
        for f in ("methodology.json", "rules.md", "spec-template.md"):
            assert (folder / f).exists(), f"{mid}/{f}"
        meta = json.loads((folder / "methodology.json").read_text(encoding="utf-8"))
        assert meta["id"] == mid
        assert meta["domains"] and len(meta["domains"]) == len(set(meta["domains"]))
        assert "dama_knowledge_areas" not in meta  # chave genérica `domains`
        tpl = (folder / "spec-template.md").read_text(encoding="utf-8")
        assert re.search(rf"(?m)^methodology:\s*{re.escape(mid)}\b", tpl)
        for d in meta["domains"]:
            assert f"**{d}**" in tpl, f"{mid}: domínio {d} ausente da Matriz do template"
    assert (METH_DIR / "README.md").exists()


def test_dama_has_eleven_domains() -> None:
    meta = json.loads((METH_DIR / "dama-dmbok" / "methodology.json").read_text(encoding="utf-8"))
    assert len(meta["domains"]) == 11 and "Data Governance" in meta["domains"]


def test_domains_are_validated_dynamically_against_active_methodology(validator) -> None:
    plan = base_plan()
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert errors == []

    # Mesmo plano declarado como CRISP-DM: os nomes DAMA deixam de existir no catálogo
    plan["methodology"] = "crisp-dm"
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert any(e.startswith("[R4]") and "não existe em crisp-dm" in e for e in errors)


def test_crisp_dm_plan_is_valid(validator) -> None:
    crisp = json.loads((METH_DIR / "crisp-dm" / "methodology.json").read_text(encoding="utf-8"))["domains"]
    plan = base_plan(methodology="crisp-dm")
    plan["methodology_coverage"] = [{"domain": d, "status": "APPLICABLE", "justification": "Coberto."} for d in crisp]
    plan["phases"][0]["methodology_domains"] = crisp[:3]
    for i, t in enumerate(plan["phases"][0]["tasks"]):
        t["methodology_domain"] = crisp[i]
    plan["phases"][1]["methodology_domains"] = crisp[3:]
    plan["phases"][1]["tasks"][0]["methodology_domain"] = crisp[3]
    assert validator.validate(plan, REPO_ROOT)[0] == []


def test_applicable_domain_without_coverage_and_unknown_methodology(validator) -> None:
    plan = base_plan()
    plan["phases"][1]["methodology_domains"] = plan["phases"][1]["methodology_domains"][:1]
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert any("APPLICABLE sem cobertura" in e for e in errors)
    plan = base_plan(methodology="data-mesh")
    errors, _ = validator.validate(plan, REPO_ROOT)
    assert any("data-mesh" in e for e in errors)
