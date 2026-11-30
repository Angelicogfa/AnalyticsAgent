#!/usr/bin/env python3
"""Validador determinístico do contrato `plan.json` v2.2 (Python stdlib pura).

Camadas de validação:
  0. JSON Schema (`specs/schemas/plan.schema.json`) via mini-validador stdlib (subconjunto draft 2020-12).
  1. Unicidade de `phase_id`/`tasks[].id` e `depends_on` apenas para a mesma fase ou fases anteriores.
  2. Aciclicidade por fase (algoritmo de Kahn).
  3. Conflito de escrita paralela: tarefas sem ancestralidade na mesma fase têm `artifacts_out` disjuntos.
  4. Domínios validados dinamicamente contra `.agents/methodologies/<methodology>/methodology.json`
     e cobertura real de todo domínio `APPLICABLE`.
  5. Coerência da triagem booleana (`fast-track` = 1 fase, <= 2 tarefas, gate auto, sem revisão crítica).
  6. Opcionalidade estrita de cenários (só `accepted` exige `mapped_test_file`).
  7. Coerência DS/Analytics (`.ipynb` padrão vs. `.py`).
  8. Blindagem `auto` + `lgpd: true` (human_checkpoint ou `scan_pii_outputs.py`; `--check-pii` no ODCS).
  +  Allowlist de prefixos de comando (`execution.allowed_check_prefixes`) — ADJ-11.

Uso: python .agents/workflows/validate_plan.py specs/active/<SPEC-ID>/plan.json [--root <workspace>]
Saída: JSON {"valid", "errors", "warnings"} no stdout; exit 0 se válido.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from collections import deque
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
FALLBACK_CONFIG = {
    "methodology": {"active": "dama-dmbok", "available": ["dama-dmbok", "crisp-dm"]},
    "deliverables": {"analytics_ds_format": {"default": "notebook"}},
    "triage_rules": {
        "fast_track_requires_all": {"max_phases": 1, "max_estimated_tasks": 2},
        "force_standard_if_any": {},
    },
    "execution": {"allowed_check_prefixes": ["uv run", "python", "python3", "pytest", "ruff"]},
}
FORCE_STANDARD_FLAGS = (
    "creates_new_data_product",
    "changes_gold_schema_or_kpi_formula",
    "involves_statistical_modeling_or_ml",
    "crosses_multiple_domains",
)
FAST_TRACK_FLAGS = (
    "modifies_existing_artifact_only",
    "no_odcs_contract_breaking_change",
    "no_new_ml_model_or_gold_table",
)
# Testes de cenários accepted são namespaced por SPEC para evitar colisão entre SPECs com a mesma fase.
MAPPED_TEST_RX = re.compile(
    r"^tests/specs/(SPEC-[0-9]{4}-[0-9]{3,})/phase_(p[0-9]+)/[A-Za-z0-9_./-]+\.py(::[A-Za-z_][A-Za-z0-9_]*)?$"
)


def phase_tests_dir(spec_id: str, phase_id: str) -> str:
    return f"tests/specs/{spec_id}/phase_{phase_id.lower()}"


def effective_gate(plan: dict, phase: dict) -> str:
    """`stepped` pausa para aprovação humana em toda fase (exceto fast-track); `auto` respeita o gate declarado."""
    if plan.get("execution_mode") == "auto" or plan.get("ceremony") == "fast-track":
        return phase.get("gate_mode", "human_checkpoint")
    return "human_checkpoint"


# ---------------------------------------------------------------------------
# Localização de recursos (workspace -> plugin -> script)
# ---------------------------------------------------------------------------
def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _org_overlay():
    """Camada organizacional opcional (`.agents/lib/org_overlay.py`)."""
    import importlib.util

    path = SCRIPT_DIR.parent / "lib" / "org_overlay.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("aa_org_overlay", path)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_config(root: Path) -> dict:
    """Configuração efetiva = padrões do projeto + overlay organizacional (se houver)."""
    config = FALLBACK_CONFIG
    for cand in (root / ".agents" / "config.json", SCRIPT_DIR.parent / "config.json"):
        data = _read_json(cand)
        if data is not None:
            config = data
            break
    org = _org_overlay()
    return org.effective_config(config, root) if org else config


def methodology_path(root: Path, methodology: str, config: dict | None = None) -> Path | None:
    cfg_dir = ((config or load_config(root)).get("methodology", {}) or {}).get("methodologies_dir", ".agents/methodologies")
    for base in (root / cfg_dir, root / ".agents" / "methodologies", SCRIPT_DIR.parent / "methodologies"):
        cand = base / methodology / "methodology.json"
        if cand.exists():
            return cand
    return None


def schema_path(root: Path) -> Path | None:
    for cand in (
        root / "specs" / "schemas" / "plan.schema.json",
        SCRIPT_DIR.parents[1] / "specs" / "schemas" / "plan.schema.json",
        SCRIPT_DIR.parent / "schemas" / "plan.schema.json",
    ):
        if cand.exists():
            return cand
    return None


# ---------------------------------------------------------------------------
# Mini-validador JSON Schema (subconjunto usado por plan.schema.json)
# ---------------------------------------------------------------------------
_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
}


def _type_ok(value, expected: str) -> bool:
    if expected in {"integer", "number"} and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[expected])


def schema_errors(value, schema: dict, path: str = "$") -> list[str]:
    errs: list[str] = []
    expected = schema.get("type")
    if expected and not _type_ok(value, expected):
        return [f"{path}: tipo esperado '{expected}'"]
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: valor deve ser {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: valor {value!r} fora de {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errs.append(f"{path}: menor que minLength={schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: maior que maxLength={schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: não casa com o padrão {schema['pattern']}")
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: menor que {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: maior que {schema['maximum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errs.append(f"{path}: requer ao menos {schema['minItems']} item(ns)")
        if schema.get("uniqueItems"):
            seen = [json.dumps(v, sort_keys=True) for v in value]
            if len(seen) != len(set(seen)):
                errs.append(f"{path}: itens duplicados")
        if "items" in schema:
            for i, item in enumerate(value):
                errs.extend(schema_errors(item, schema["items"], f"{path}[{i}]"))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in value:
                errs.append(f"{path}: campo obrigatório ausente '{req}'")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errs.append(f"{path}: campo não permitido '{key}'")
        for key, sub in props.items():
            if key in value:
                errs.extend(schema_errors(value[key], sub, f"{path}.{key}"))
    return errs


# ---------------------------------------------------------------------------
# Utilidades semânticas
# ---------------------------------------------------------------------------
def all_commands(plan: dict) -> list[tuple[str, str]]:
    cmds: list[tuple[str, str]] = []
    for ph in plan.get("phases", []):
        for c in ph.get("validation_flow", {}).get("base_checks", []):
            cmds.append((f"{ph.get('phase_id')}.base_checks", c))
        for t in ph.get("tasks", []):
            cmds.append((f"{t.get('id')}.verification_cmd", t.get("verification_cmd", "")))
    return cmds


def command_prefix_ok(cmd: str, prefixes: list[str]) -> bool:
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return False
    if not tokens:
        return False
    for pref in prefixes:
        ptoks = pref.split()
        if tokens[: len(ptoks)] == ptoks:
            return True
    return False


def ancestors_map(tasks: list[dict]) -> dict[str, set[str]]:
    deps = {t["id"]: set(t.get("depends_on", [])) for t in tasks}
    memo: dict[str, set[str]] = {}

    def visit(tid: str, stack: set[str]) -> set[str]:
        if tid in memo:
            return memo[tid]
        if tid in stack:
            return set()
        stack.add(tid)
        acc: set[str] = set()
        for d in deps.get(tid, set()):
            acc.add(d)
            acc |= visit(d, stack)
        stack.discard(tid)
        memo[tid] = acc
        return acc

    for tid in deps:
        visit(tid, set())
    return memo


def has_cycle(tasks: list[dict]) -> bool:
    """Kahn restrito às arestas intra-fase."""
    ids = {t["id"] for t in tasks}
    indeg = {tid: 0 for tid in ids}
    adj: dict[str, list[str]] = {tid: [] for tid in ids}
    for t in tasks:
        for d in t.get("depends_on", []):
            if d in ids:
                adj[d].append(t["id"])
                indeg[t["id"]] += 1
    queue = deque(tid for tid, n in indeg.items() if n == 0)
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    return visited != len(ids)


def effective_ds_format(plan: dict, phase: dict, task: dict, config: dict) -> str:
    for fmt in (task.get("deliverable_format"), phase.get("deliverable_format")):
        if fmt in {"notebook", "python"}:
            return fmt
    return plan.get("default_ds_deliverable_format") or config.get("deliverables", {}).get(
        "analytics_ds_format", {}
    ).get("default", "notebook")


# ---------------------------------------------------------------------------
# Validação principal
# ---------------------------------------------------------------------------
def validate(plan: dict, root: Path, config: dict | None = None) -> tuple[list[str], list[str]]:
    config = config or load_config(root)
    errors: list[str] = []
    warnings: list[str] = []

    sp = schema_path(root)
    if sp:
        errors.extend(schema_errors(plan, json.loads(sp.read_text(encoding="utf-8"))))
    else:
        warnings.append("plan.schema.json não encontrado; validação estrutural de schema ignorada.")
    if errors:
        return errors, warnings  # semântica só faz sentido sobre estrutura válida

    spec_id = plan["spec_id"]
    phases = plan["phases"]
    triage = plan["triage_assessment"]
    lgpd = bool(plan["lgpd_enabled"])

    # (1) Unicidade e dependências
    phase_order: dict[str, int] = {}
    task_phase: dict[str, int] = {}
    for idx, ph in enumerate(phases):
        pid = ph["phase_id"]
        if pid in phase_order:
            errors.append(f"[R1] phase_id duplicado: {pid}")
        phase_order[pid] = idx
        for t in ph["tasks"]:
            if t["id"] in task_phase:
                errors.append(f"[R1] task id duplicado: {t['id']}")
            if not t["id"].startswith(pid + "-"):
                errors.append(f"[R1] tarefa {t['id']} não pertence ao prefixo da fase {pid}")
            task_phase[t["id"]] = idx
    for idx, ph in enumerate(phases):
        for t in ph["tasks"]:
            for dep in t["depends_on"]:
                if dep not in task_phase:
                    errors.append(f"[R1] {t['id']} depende de tarefa inexistente {dep}")
                elif task_phase[dep] > idx:
                    errors.append(f"[R1] {t['id']} depende de {dep} de fase posterior")
                elif dep == t["id"]:
                    errors.append(f"[R1] {t['id']} depende de si mesma")

    # (2) Aciclicidade e (3) conflito de escrita paralela
    for ph in phases:
        tasks = ph["tasks"]
        if has_cycle(tasks):
            errors.append(f"[R2] ciclo detectado no sub-DAG da fase {ph['phase_id']}")
            continue
        anc = ancestors_map(tasks)
        for i, a in enumerate(tasks):
            for b in tasks[i + 1 :]:
                related = a["id"] in anc.get(b["id"], set()) or b["id"] in anc.get(a["id"], set())
                overlap = set(a["artifacts_out"]) & set(b["artifacts_out"])
                if not related and overlap:
                    errors.append(
                        f"[R3] conflito de escrita paralela {a['id']} x {b['id']} em {sorted(overlap)}"
                    )

    # (4) Metodologia dinâmica
    meth = plan["methodology"]
    available = config.get("methodology", {}).get("available", [])
    mp = methodology_path(root, meth, config)
    if available and meth not in available:
        errors.append(f"[R4] metodologia '{meth}' não está em config.methodology.available {available}")
    if not mp:
        errors.append(f"[R4] methodology.json não encontrado para '{meth}'")
    else:
        domains = set(json.loads(mp.read_text(encoding="utf-8")).get("domains", []))
        cov_names = [c["domain"] for c in plan["methodology_coverage"]]
        for name in cov_names:
            if name not in domains:
                errors.append(f"[R4] domínio '{name}' (methodology_coverage) não existe em {meth}")
        missing = domains - set(cov_names)
        if missing:
            errors.append(f"[R4] methodology_coverage incompleta; faltam: {sorted(missing)}")
        covered: set[str] = set()
        for ph in phases:
            for name in ph["methodology_domains"]:
                if name not in domains:
                    errors.append(f"[R4] domínio '{name}' ({ph['phase_id']}) não existe em {meth}")
                covered.add(name)
            for t in ph["tasks"]:
                if t["methodology_domain"] not in domains:
                    errors.append(f"[R4] domínio '{t['methodology_domain']}' ({t['id']}) não existe em {meth}")
                covered.add(t["methodology_domain"])
        for c in plan["methodology_coverage"]:
            if c["status"] == "APPLICABLE" and c["domain"] not in covered:
                errors.append(f"[R4] domínio APPLICABLE sem cobertura em phases[]: {c['domain']}")

    # (5) Triagem booleana
    forced = [f for f in FORCE_STANDARD_FLAGS if triage.get(f)]
    if lgpd:
        forced.append("lgpd_enabled")
    if plan["ceremony"] == "fast-track":
        ft = config.get("triage_rules", {}).get("fast_track_requires_all", {})
        max_phases = int(ft.get("max_phases", 1))
        max_tasks = int(ft.get("max_estimated_tasks", 2))
        n_tasks = sum(len(ph["tasks"]) for ph in phases)
        if forced:
            errors.append(f"[R5] fast-track proibido: gatilhos de standard ativos {forced} (ceremony forçada: standard)")
        for f in FAST_TRACK_FLAGS:
            if not triage.get(f):
                errors.append(f"[R5] fast-track exige {f}=true")
        if len(phases) != max_phases or phases[0]["phase_id"] != "P1":
            errors.append(f"[R5] fast-track exige exatamente {max_phases} fase (P1)")
        if n_tasks > max_tasks:
            errors.append(f"[R5] fast-track permite no máximo {max_tasks} tarefas (atual: {n_tasks})")
        if phases[0]["gate_mode"] != "auto":
            errors.append("[R5] fast-track exige gate_mode='auto' na fase P1")
        if phases[0]["validation_flow"]["require_critic_review"]:
            errors.append("[R5] fast-track exige require_critic_review=false na fase P1")

    # (6) Cenários opcionais
    testing = config.get("testing", {})
    lo, hi = (testing.get("suggested_scenarios_per_phase_range") or [0, 99])[:2]
    for ph in phases:
        pid = ph["phase_id"]
        accepted = 0
        n_scen = len([s for s in ph.get("test_scenarios", []) if s["status"] != "dismissed"])
        if testing.get("suggest_scenarios_on_spec") and plan["ceremony"] == "standard" and not lo <= n_scen <= hi:
            warnings.append(f"[ADVISORY] fase {pid} com {n_scen} cenário(s) propostos; recomendado entre {lo} e {hi}")
        freeze_default = testing.get("freeze_accepted_tests_before_exec", True)
        if not ph.get("freeze_accepted_tests_before_exec", freeze_default) and any(
            s["status"] == "accepted" for s in ph.get("test_scenarios", [])
        ):
            errors.append(f"[R6] fase {pid}: a trava SHA-256 dos testes accepted não pode ser desativada")
        for sc in ph.get("test_scenarios", []):
            if not sc["id"].startswith(f"TS-{pid}-"):
                errors.append(f"[R6] cenário {sc['id']} não pertence à fase {pid}")
            if sc["status"] != "accepted":
                continue
            accepted += 1
            mtf = sc.get("mapped_test_file", "")
            m = MAPPED_TEST_RX.match(mtf)
            expected_dir = phase_tests_dir(spec_id, pid)
            if not m:
                errors.append(f"[R6] {sc['id']} accepted exige mapped_test_file válido em {expected_dir}/ (atual: {mtf!r})")
            elif m.group(1) != spec_id or m.group(2) != pid.lower():
                errors.append(f"[R6] {sc['id']} deve mapear para {expected_dir}/")
        if not testing.get("scenarios_optional", True) and plan["ceremony"] == "standard" and accepted == 0:
            errors.append(f"[R6] testing.scenarios_optional=false: fase {pid} exige ao menos 1 cenário accepted")
        high_risk = ph.get("handles_personal_data") or any(
            "gold" in a.lower() for t in ph["tasks"] for a in t["artifacts_out"]
        )
        if high_risk and accepted == 0 and testing.get("advisory_warning_on_empty_high_risk_phase", True):
            warnings.append(f"[ADVISORY] fase {pid} de alto risco (PII/Gold) sem cenários accepted")

    # (7) DS/Analytics
    ds_cfg = config.get("deliverables", {}).get("analytics_ds_format", {})
    strict_nb = ds_cfg.get("enforce_clean_notebook_execution", True)
    strict_metrics = ds_cfg.get("export_metrics_contract", True)
    nb_dir = ds_cfg.get("notebook_dir", "notebooks").rstrip("/")
    py_dir = ds_cfg.get("python_dir", "src").rstrip("/")
    metrics_dir = ds_cfg.get("metrics_dir", "outputs").rstrip("/")
    for ph in phases:
        base = " ".join(ph["validation_flow"]["base_checks"])
        for t in ph["tasks"]:
            explicit = t.get("deliverable_format") in {"notebook", "python"}
            if t["owner_agent"] != "data-scientist" and not explicit:
                continue
            fmt = effective_ds_format(plan, ph, t, config)
            outs = t["artifacts_out"]
            if fmt == "notebook":
                if not any(a.endswith(".ipynb") and a.startswith(f"{nb_dir}/{spec_id}/") for a in outs):
                    errors.append(f"[R7] {t['id']} (notebook) exige .ipynb em {nb_dir}/{spec_id}/")
                if "verify_notebook.py" not in t["verification_cmd"] and "verify_notebook.py" not in base:
                    (errors if strict_nb else warnings).append(
                        f"[R7] {t['id']} (notebook) exige verify_notebook.py em verification_cmd ou base_checks")
                metrics = f"{metrics_dir}/{spec_id}/{ph['phase_id']}_metrics.json"
                if metrics not in outs:
                    (errors if strict_metrics else warnings).append(
                        f"[R7] {t['id']} (notebook) exige {metrics} em artifacts_out")
            else:
                if not any(a.endswith(".py") and a.startswith(f"{py_dir}/") for a in outs):
                    errors.append(f"[R7] {t['id']} (python) exige .py em {py_dir}/")
            if "check_leakage.py" not in t["verification_cmd"] and "check_leakage.py" not in base:
                warnings.append(f"[R7] {t['id']} sem check_leakage.py (recomendado para DS/Analytics)")

    # (8) Blindagem auto + LGPD (gate efetivo: stepped => human_checkpoint)
    strict_pii = config.get("compliance", {}).get("lgpd", {}).get("strict_pii_veto", True)
    if lgpd:
        for ph in phases:
            checks = ph["validation_flow"]["base_checks"]
            if ph.get("handles_personal_data") and effective_gate(plan, ph) != "human_checkpoint":
                if not any("scan_pii_outputs.py" in c for c in checks):
                    errors.append(
                        f"[R8] fase {ph['phase_id']} com dados pessoais e gate auto exige scan_pii_outputs.py em base_checks"
                    )
            phase_cmds = checks + [t["verification_cmd"] for t in ph["tasks"]]
            for c in phase_cmds:
                if "validate_odcs.py" in c and "--check-pii" not in c:
                    (errors if strict_pii else warnings).append(
                        f"[R8] {ph['phase_id']}: validate_odcs.py exige --check-pii quando lgpd_enabled=true")
    elif any(ph.get("handles_personal_data") for ph in phases):
        warnings.append("[R8] fases com handles_personal_data=true mas lgpd_enabled=false (módulo LGPD desativado)")

    # (+) Semântica dos modos: em stepped, gate `auto` declarado é tratado como human_checkpoint
    if plan["execution_mode"] == "stepped" and plan["ceremony"] == "standard":
        auto_gates = [ph["phase_id"] for ph in phases if ph["gate_mode"] == "auto"]
        if auto_gates:
            warnings.append(f"[MODE] execution_mode=stepped: gate_mode=auto em {auto_gates} será human_checkpoint")

    # (+) Valores permitidos pela configuração efetiva (projeto + overlay organizacional)
    exec_cfg = config.get("execution", {})
    if exec_cfg.get("allowed_modes") and plan["execution_mode"] not in exec_cfg["allowed_modes"]:
        errors.append(f"[CFG] execution_mode '{plan['execution_mode']}' fora de {exec_cfg['allowed_modes']}")
    if exec_cfg.get("allowed_ceremonies") and plan["ceremony"] not in exec_cfg["allowed_ceremonies"]:
        errors.append(f"[CFG] ceremony '{plan['ceremony']}' fora de {exec_cfg['allowed_ceremonies']}")
    allowed_fmt = config.get("deliverables", {}).get("analytics_ds_format", {}).get("allowed")
    if allowed_fmt and plan.get("default_ds_deliverable_format", allowed_fmt[0]) not in allowed_fmt:
        errors.append(f"[CFG] default_ds_deliverable_format fora de {allowed_fmt}")

    # (+) Padrões organizacionais obrigatórios (`enforce` do overlay; ausente = nada a impor)
    enforce = config.get("enforce", {}) or {}
    if enforce.get("lgpd_enabled") is True and not lgpd:
        errors.append("[ORG] a organização exige lgpd_enabled=true")
    if enforce.get("methodology") and plan["methodology"] != enforce["methodology"]:
        errors.append(f"[ORG] a organização exige methodology='{enforce['methodology']}'")
    if enforce.get("require_critic_review_all_phases"):
        for ph in phases:
            if not ph["validation_flow"]["require_critic_review"]:
                errors.append(f"[ORG] a organização exige require_critic_review=true (fase {ph['phase_id']})")
    for needle in enforce.get("required_base_checks", []) or []:
        for ph in phases:
            if not any(needle in c for c in ph["validation_flow"]["base_checks"]):
                errors.append(f"[ORG] fase {ph['phase_id']} sem base_check obrigatório da organização: {needle}")
    for w in (config.get("_org") or {}).get("warnings", []):
        warnings.append(f"[ORG] {w}")

    # (+) Allowlist de comandos (ADJ-11)
    prefixes = config.get("execution", {}).get("allowed_check_prefixes", FALLBACK_CONFIG["execution"]["allowed_check_prefixes"])
    for where, cmd in all_commands(plan):
        if not command_prefix_ok(cmd, prefixes):
            errors.append(f"[CMD] {where}: comando fora da allowlist {prefixes}: {cmd!r}")

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validador determinístico de plan.json v2.2.")
    parser.add_argument("plan", help="Caminho para plan.json")
    parser.add_argument("--root", default="", help="Raiz do workspace (padrão: diretório atual)")
    args = parser.parse_args()

    plan_path = Path(args.plan)
    root = Path(args.root).resolve() if args.root else Path.cwd()
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "errors": [f"plan.json ilegível: {exc}"], "warnings": []}, ensure_ascii=False))
        return 1
    errors, warnings = validate(plan, root)
    print(json.dumps({"plan": str(plan_path), "valid": not errors, "errors": errors, "warnings": warnings},
                     ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
