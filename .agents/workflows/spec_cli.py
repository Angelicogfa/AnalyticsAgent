#!/usr/bin/env python3
"""SSOT entre `SPEC.md` (revisão humana) e `plan.json` (contrato da FSM) — v2.2, Python stdlib pura.

Escopo estrutural sincronizado (ADJ-10):
  * frontmatter: spec_id, title, status, methodology, execution_mode, ceremony, lgpd, deliverable_format;
  * tabela 6.1 "Mapa Geral de Fases": name, deliverable_format, handles_personal_data, gate_mode,
    run_prior_phase_regression (colunas "Especialista(s)" e "Checks Base" são derivadas do plano);
  * tabelas "Cenários de Teste Sugeridos — Fase `Pn`": status, type, given, when, then, mapped_test_file.

O campo `status` é exclusivo da FSM (`data_task_orchestrator.py`): `--from-spec` rejeita mudanças de status.

Direção do `sync` sem flag: decidida pelo registro de hashes do último sync (`<plan>.sync.json`), nunca por mtime.
Só um lado alterado desde o último sync => ele é a origem; ambos alterados ou sem registro => exige flag explícita.

Comandos:
  sync     --spec-id <ID> [--from-spec | --from-plan | --check]
  validate --spec-id <ID>   (estrutura mínima + conteúdo obrigatório: intake e, com LGPD, base legal/mascaramento)
Caminhos explícitos: --spec-path <SPEC.md> --plan-path <plan.json> (ex.: golden SPECs). --root = workspace.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FRONTMATTER_TO_PLAN = {
    "spec_id": "spec_id",
    "title": "title",
    "status": "status",
    "methodology": "methodology",
    "execution_mode": "execution_mode",
    "ceremony": "ceremony",
    "lgpd": "lgpd_enabled",
    "deliverable_format": "default_ds_deliverable_format",
}
PHASE_FIELDS = ("name", "deliverable_format", "handles_personal_data", "gate_mode", "run_prior_phase_regression")
SCENARIO_FIELDS = ("status", "type", "given", "when", "then", "mapped_test_file")
ENUMS = {
    "status": {"DRAFT", "IN_REVIEW", "LOCKED", "IN_PROGRESS", "COMPLETED", "ABORTED"},
    "execution_mode": {"stepped", "auto"},
    "ceremony": {"standard", "fast-track"},
    "deliverable_format": {"notebook", "python"},
    "phase.deliverable_format": {"notebook", "python", "sql_pipeline", "pbip_tmdl", "mixed"},
    "phase.gate_mode": {"auto", "human_checkpoint"},
    "scenario.status": {"suggested", "accepted", "dismissed"},
    "scenario.type": {
        "contract_and_pii", "data_invariant", "statistical_oot", "semantic_reconciliation", "adversarial_edge",
    },
}
PHASE_MAP_HEADERS = [
    "Fase", "Nome", "Especialista(s)", "Formato Principal", "`handles_personal_data`", "`gate_mode`",
    "Regressão Anterior", "Checks Base (`base_checks`)",
]
SCENARIO_HEADERS = [
    "ID", "Status (`suggested` / `accepted` / `dismissed`)", "Categoria (`type`)", "Dado (*Given*)",
    "Quando (*When*)", "Então (*Then*)", "Arquivo de Teste (`mapped_test_file`, se `accepted`)",
]
SCENARIO_HEADING_RX = re.compile(r"^#{2,6}\s.*Cenários de Teste Sugeridos\s*—\s*Fase\s*`?(P[0-9]+)`?", re.M)
EMPTY_CELL = {"", "—", "-", "n/a", "N/A"}


class SyncError(Exception):
    pass


# ---------------------------------------------------------------------------
# Resolução de caminhos
# ---------------------------------------------------------------------------
def resolve_paths(args: argparse.Namespace) -> tuple[Path, Path]:
    root = Path(args.root).resolve() if getattr(args, "root", "") else Path.cwd()
    if getattr(args, "spec_path", "") and getattr(args, "plan_path", ""):
        return Path(args.spec_path), Path(args.plan_path)
    if not getattr(args, "spec_id", ""):
        raise SyncError("Informe --spec-id ou --spec-path + --plan-path.")
    base = root / "specs" / "active" / args.spec_id
    return base / "SPEC.md", base / "plan.json"


# ---------------------------------------------------------------------------
# Parsing de SPEC.md
# ---------------------------------------------------------------------------
def split_frontmatter(text: str) -> tuple[list[str], str]:
    if not text.startswith("---"):
        raise SyncError("SPEC.md sem frontmatter YAML.")
    lines = text.splitlines(keepends=True)
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], "".join(lines[i + 1 :])
    raise SyncError("Frontmatter YAML não fechado.")


def _fm_value(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith('"'):
        end = raw.find('"', 1)
        return raw[1:end] if end > 0 else raw.strip('"')
    if raw.startswith("'"):
        end = raw.find("'", 1)
        return raw[1:end] if end > 0 else raw.strip("'")
    return raw.split("#", 1)[0].strip()


def parse_frontmatter(text: str) -> dict:
    fm_lines, _ = split_frontmatter(text)
    data: dict[str, str] = {}
    for line in fm_lines:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line.rstrip("\n"))
        if m:
            data[m.group(1)] = _fm_value(m.group(2))
    return data


def split_row(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    cells = re.split(r"(?<!\\)\|", body)
    return [c.strip().replace("\\|", "|") for c in cells]


def clean_cell(cell: str) -> str:
    cell = cell.strip()
    if cell.startswith("`") and cell.endswith("`") and len(cell) >= 2 and cell.count("`") == 2:
        cell = cell[1:-1]
    cell = cell.replace("**", "")
    return cell.strip()


def find_tables(text: str) -> list[dict]:
    """Retorna tabelas markdown: {start, end (linhas), header, rows, offset_line}."""
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith("|") and re.match(r"^\s*\|\s*:?-{3,}", lines[i + 1]):
            start = i
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            tables.append(
                {"start": start, "end": j, "header": [clean_cell(c) for c in split_row(lines[i])],
                 "rows": [split_row(r) for r in lines[i + 2 : j]]}
            )
            i = j
        else:
            i += 1
    return tables


def _is_phase_map(header: list[str]) -> bool:
    return bool(header) and header[0] == "Fase" and any("gate_mode" in h for h in header)


def _is_scenario_table(header: list[str]) -> bool:
    return bool(header) and header[0] == "ID" and any(h.startswith("Status") for h in header) and any(
        h.startswith("Categoria") for h in header
    )


def _col(header: list[str], key: str) -> int:
    for i, h in enumerate(header):
        if key in h:
            return i
    raise SyncError(f"Coluna '{key}' ausente na tabela {header}")


def _bool_cell(value: str, where: str) -> bool:
    v = value.lower()
    if v in {"true", "sim", "yes"}:
        return True
    if v in {"false", "não", "nao", "no"}:
        return False
    raise SyncError(f"{where}: booleano inválido {value!r}")


def scenario_table_phases(text: str) -> dict[int, str]:
    """Mapeia o índice de linha de início de cada tabela de cenários para a fase do heading anterior."""
    lines = text.splitlines()
    result: dict[int, str] = {}
    current = None
    heading_at: dict[int, str] = {}
    for idx, line in enumerate(lines):
        m = SCENARIO_HEADING_RX.match(line)
        if m:
            heading_at[idx] = m.group(1)
    for t in find_tables(text):
        current = None
        for h_idx in sorted(heading_at):
            if h_idx < t["start"]:
                current = heading_at[h_idx]
        if _is_scenario_table(t["header"]) and current:
            result[t["start"]] = current
    return result


def extract_from_spec(text: str) -> dict:
    fm = parse_frontmatter(text)
    front = {}
    for key in FRONTMATTER_TO_PLAN:
        if key in fm:
            val: object = fm[key]
            if key == "lgpd":
                val = _bool_cell(str(val), "frontmatter.lgpd")
            front[key] = val
    phases: dict[str, dict] = {}
    scenarios: dict[str, dict] = {}
    scen_phase = scenario_table_phases(text)
    for t in find_tables(text):
        h = t["header"]
        if _is_phase_map(h):
            ci = {
                "phase_id": 0,
                "name": _col(h, "Nome"),
                "deliverable_format": _col(h, "Formato"),
                "handles_personal_data": _col(h, "handles_personal_data"),
                "gate_mode": _col(h, "gate_mode"),
                "run_prior_phase_regression": _col(h, "Regressão"),
            }
            for row in t["rows"]:
                pid = clean_cell(row[0]) if row else ""
                if not re.fullmatch(r"P[0-9]+", pid):
                    continue
                cell = {k: clean_cell(row[i]) if i < len(row) else "" for k, i in ci.items()}
                phases[pid] = {
                    "name": cell["name"],
                    "deliverable_format": None if cell["deliverable_format"] in EMPTY_CELL else cell["deliverable_format"],
                    "handles_personal_data": _bool_cell(cell["handles_personal_data"], f"{pid}.handles_personal_data"),
                    "gate_mode": cell["gate_mode"],
                    "run_prior_phase_regression": _bool_cell(
                        cell["run_prior_phase_regression"], f"{pid}.run_prior_phase_regression"
                    ),
                }
        elif _is_scenario_table(h) and t["start"] in scen_phase:
            ci = {
                "id": 0, "status": _col(h, "Status"), "type": _col(h, "Categoria"), "given": _col(h, "Given"),
                "when": _col(h, "When"), "then": _col(h, "Then"), "mapped_test_file": _col(h, "mapped_test_file"),
            }
            for row in t["rows"]:
                sid = clean_cell(row[0]) if row else ""
                if not re.fullmatch(r"TS-P[0-9]+-[0-9]{2,}", sid):
                    continue
                cell = {k: clean_cell(row[i]) if i < len(row) else "" for k, i in ci.items()}
                entry = {f: cell[f] for f in SCENARIO_FIELDS if f != "mapped_test_file"}
                mtf = cell["mapped_test_file"]
                entry["mapped_test_file"] = None if mtf in EMPTY_CELL else mtf
                entry["_phase"] = scen_phase[t["start"]]
                scenarios[sid] = entry
    return {"frontmatter": front, "phases": phases, "scenarios": scenarios}


def extract_from_plan(plan: dict) -> dict:
    front = {fk: plan.get(pk) for fk, pk in FRONTMATTER_TO_PLAN.items() if plan.get(pk) is not None}
    phases, scenarios = {}, {}
    for ph in plan.get("phases", []):
        vf = ph.get("validation_flow", {})
        phases[ph["phase_id"]] = {
            "name": ph.get("name", ""),
            "deliverable_format": ph.get("deliverable_format"),
            "handles_personal_data": bool(ph.get("handles_personal_data", False)),
            "gate_mode": ph.get("gate_mode", ""),
            "run_prior_phase_regression": bool(vf.get("run_prior_phase_regression", False)),
        }
        for sc in ph.get("test_scenarios", []):
            scenarios[sc["id"]] = {f: sc.get(f) for f in SCENARIO_FIELDS}
            scenarios[sc["id"]]["_phase"] = ph["phase_id"]
    return {"frontmatter": front, "phases": phases, "scenarios": scenarios}


def diff(spec_view: dict, plan_view: dict) -> list[str]:
    out: list[str] = []
    for key in sorted(set(spec_view["frontmatter"]) | set(plan_view["frontmatter"])):
        a, b = spec_view["frontmatter"].get(key), plan_view["frontmatter"].get(key)
        if a != b:
            out.append(f"frontmatter.{key}: SPEC.md={a!r} plan.json={b!r}")
    for pid in sorted(set(spec_view["phases"]) | set(plan_view["phases"])):
        a, b = spec_view["phases"].get(pid), plan_view["phases"].get(pid)
        if a is None or b is None:
            out.append(f"fase {pid}: presente só em {'plan.json' if a is None else 'SPEC.md'}")
            continue
        for f in PHASE_FIELDS:
            if a.get(f) != b.get(f):
                out.append(f"fase {pid}.{f}: SPEC.md={a.get(f)!r} plan.json={b.get(f)!r}")
    for sid in sorted(set(spec_view["scenarios"]) | set(plan_view["scenarios"])):
        a, b = spec_view["scenarios"].get(sid), plan_view["scenarios"].get(sid)
        if a is None or b is None:
            out.append(f"cenário {sid}: presente só em {'plan.json' if a is None else 'SPEC.md'}")
            continue
        for f in (*SCENARIO_FIELDS, "_phase"):
            if (a.get(f) or None) != (b.get(f) or None):
                out.append(f"cenário {sid}.{f}: SPEC.md={a.get(f)!r} plan.json={b.get(f)!r}")
    return out


# ---------------------------------------------------------------------------
# Aplicação SPEC.md -> plan.json
# ---------------------------------------------------------------------------
def _check_enum(kind: str, value, where: str) -> None:
    if value is not None and value not in ENUMS[kind]:
        raise SyncError(f"{where}: valor {value!r} inválido; permitidos {sorted(ENUMS[kind])}")


def apply_spec_to_plan(view: dict, plan: dict) -> dict:
    fm_status = view["frontmatter"].get("status")
    if fm_status is not None and fm_status != plan.get("status"):
        raise SyncError(
            f"status é gerido exclusivamente pela FSM (SPEC.md={fm_status!r}, plan.json={plan.get('status')!r}); "
            "use data_task_orchestrator.py (submit/approve/revise/abort) ou sincronize com --from-plan."
        )
    for fk, val in view["frontmatter"].items():
        if fk == "status":
            continue
        if fk in ENUMS:
            _check_enum(fk, val, f"frontmatter.{fk}")
        plan[FRONTMATTER_TO_PLAN[fk]] = val
    by_id = {ph["phase_id"]: ph for ph in plan.get("phases", [])}
    unknown = set(view["phases"]) - set(by_id)
    if unknown:
        raise SyncError(
            f"Fases {sorted(unknown)} existem só no SPEC.md: mudanças estruturais (novas fases/tarefas) são feitas no plan.json."
        )
    for pid, ph_view in view["phases"].items():
        ph = by_id[pid]
        _check_enum("phase.deliverable_format", ph_view["deliverable_format"], f"{pid}.deliverable_format")
        _check_enum("phase.gate_mode", ph_view["gate_mode"], f"{pid}.gate_mode")
        ph["name"] = ph_view["name"]
        if ph_view["deliverable_format"]:
            ph["deliverable_format"] = ph_view["deliverable_format"]
        ph["handles_personal_data"] = ph_view["handles_personal_data"]
        ph["gate_mode"] = ph_view["gate_mode"]
        ph.setdefault("validation_flow", {})["run_prior_phase_regression"] = ph_view["run_prior_phase_regression"]
    for ph in plan.get("phases", []):
        new_list = []
        for sid, sc in sorted(view["scenarios"].items()):
            if sc["_phase"] != ph["phase_id"]:
                continue
            _check_enum("scenario.status", sc["status"], f"{sid}.status")
            _check_enum("scenario.type", sc["type"], f"{sid}.type")
            item = {"id": sid, **{f: sc[f] for f in SCENARIO_FIELDS if f != "mapped_test_file"}}
            if sc.get("mapped_test_file"):
                item["mapped_test_file"] = sc["mapped_test_file"]
            new_list.append(item)
        ph["test_scenarios"] = new_list
    unknown_sc = {sid for sid, sc in view["scenarios"].items() if sc["_phase"] not in by_id}
    if unknown_sc:
        raise SyncError(f"Cenários {sorted(unknown_sc)} referenciam fases inexistentes no plan.json.")
    return plan


# ---------------------------------------------------------------------------
# Renderização plan.json -> SPEC.md
# ---------------------------------------------------------------------------
def _esc(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _code(value) -> str:
    return f"`{_esc(value)}`" if value not in (None, "") else "—"


def _fm_render(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render_frontmatter(text: str, plan: dict) -> str:
    fm_lines, body = split_frontmatter(text)
    present = set()
    out = []
    for line in fm_lines:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):(\s*)(.*?)(\s+#.*)?$", line.rstrip("\n"))
        if m and m.group(1) in FRONTMATTER_TO_PLAN and plan.get(FRONTMATTER_TO_PLAN[m.group(1)]) is not None:
            key = m.group(1)
            present.add(key)
            val = plan[FRONTMATTER_TO_PLAN[key]]
            rendered = f'"{val}"' if key == "title" else _fm_render(val)
            comment = m.group(4) or ""
            pad = m.group(2) or " "
            out.append(f"{key}:{pad}{rendered}{comment}\n")
        else:
            out.append(line if line.endswith("\n") else line + "\n")
    for key, pk in FRONTMATTER_TO_PLAN.items():
        if key not in present and plan.get(pk) is not None:
            val = plan[pk]
            out.append(f"{key}: {chr(34) + str(val) + chr(34) if key == 'title' else _fm_render(val)}\n")
    return "---\n" + "".join(out) + "---\n" + body


def phase_map_rows(plan: dict) -> list[str]:
    rows = []
    for ph in plan.get("phases", []):
        owners = sorted({t.get("owner_agent", "") for t in ph.get("tasks", []) if t.get("owner_agent")})
        base_checks = ph.get("validation_flow", {}).get("base_checks", [])
        scripts = sorted({Path(tok).name for c in base_checks for tok in c.split() if tok.endswith(".py")})
        scripts = scripts or [c.split()[0] for c in base_checks if c.split()]
        vf = ph.get("validation_flow", {})
        rows.append(
            "| " + " | ".join([
                _code(ph["phase_id"]), _code(ph.get("name", "")), _code(", ".join(owners)) if owners else "—",
                _code(ph.get("deliverable_format")),
                _code(_fm_render(bool(ph.get("handles_personal_data", False)))), _code(ph.get("gate_mode")),
                _code(_fm_render(bool(vf.get("run_prior_phase_regression", False)))),
                _code(" / ".join(scripts)) if scripts else "—",
            ]) + " |"
        )
    return rows


def scenario_rows(phase: dict) -> list[str]:
    rows = []
    for sc in phase.get("test_scenarios", []):
        rows.append(
            "| " + " | ".join([
                _code(sc["id"]), _code(sc["status"]), _code(sc["type"]), _esc(sc["given"]), _esc(sc["when"]),
                _esc(sc["then"]), _code(sc.get("mapped_test_file")),
            ]) + " |"
        )
    return rows


def _table_header(headers: list[str]) -> list[str]:
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join([":---"] * len(headers)) + " |"]


def render_tables(text: str, plan: dict) -> str:
    phases = {ph["phase_id"]: ph for ph in plan.get("phases", [])}
    scen_phase = scenario_table_phases(text)
    lines = text.splitlines()
    replacements: list[tuple[int, int, list[str]]] = []
    seen_scen_phases: set[str] = set()
    for t in find_tables(text):
        if _is_phase_map(t["header"]):
            replacements.append((t["start"] + 2, t["end"], phase_map_rows(plan)))
        elif _is_scenario_table(t["header"]) and t["start"] in scen_phase:
            pid = scen_phase[t["start"]]
            seen_scen_phases.add(pid)
            rows = scenario_rows(phases[pid]) if pid in phases else []
            replacements.append((t["start"] + 2, t["end"], rows))
    for start, end, rows in sorted(replacements, reverse=True):
        lines[start:end] = rows
    missing = [pid for pid, ph in phases.items() if ph.get("test_scenarios") and pid not in seen_scen_phases]
    if missing:
        block: list[str] = []
        for pid in missing:
            block += ["", f"#### Cenários de Teste Sugeridos — Fase `{pid}` (**OPCIONAIS — Modo Sugestão**)", ""]
            block += _table_header(SCENARIO_HEADERS) + scenario_rows(phases[pid])
        anchor = next((i for i, ln in enumerate(lines) if ln.startswith("## 7.")), len(lines))
        lines[anchor:anchor] = block + [""]
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def render_spec_from_plan(text: str, plan: dict) -> str:
    return render_tables(render_frontmatter(text, plan), plan)


# ---------------------------------------------------------------------------
# API pública (usada pela FSM)
# ---------------------------------------------------------------------------
def check(spec_path: Path, plan_path: Path) -> list[str]:
    text = spec_path.read_text(encoding="utf-8")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    return diff(extract_from_spec(text), extract_from_plan(plan))


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def sync_record_path(plan_path: Path) -> Path:
    return plan_path.with_name(plan_path.name.removesuffix(".json") + ".sync.json")


def record_sync(spec_path: Path, plan_path: Path) -> None:
    """Grava os hashes do par sincronizado (base para decidir a direção do próximo sync)."""
    write_json(sync_record_path(plan_path), {"spec_sha256": _sha(spec_path), "plan_sha256": _sha(plan_path)})


def auto_direction(spec_path: Path, plan_path: Path) -> str:
    rec_path = sync_record_path(plan_path)
    if not rec_path.exists():
        raise SyncError("Sem registro de sync anterior: informe --from-spec ou --from-plan explicitamente.")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    spec_changed = _sha(spec_path) != rec.get("spec_sha256")
    plan_changed = _sha(plan_path) != rec.get("plan_sha256")
    if spec_changed and not plan_changed:
        return "from-spec"
    if plan_changed and not spec_changed:
        return "from-plan"
    raise SyncError("SPEC.md e plan.json mudaram desde o último sync: escolha --from-spec ou --from-plan.")


def sync_from_plan(spec_path: Path, plan_path: Path) -> None:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    spec_path.write_text(render_spec_from_plan(spec_path.read_text(encoding="utf-8"), plan), encoding="utf-8")
    record_sync(spec_path, plan_path)


def sync_from_spec(spec_path: Path, plan_path: Path) -> None:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    view = extract_from_spec(spec_path.read_text(encoding="utf-8"))
    write_json(plan_path, apply_spec_to_plan(view, plan))
    # Normaliza o SPEC.md (formatação canônica das tabelas) sem alterar conteúdo
    sync_from_plan(spec_path, plan_path)


def sync(spec_path: Path, plan_path: Path, direction: str = "auto") -> dict:
    divergences = check(spec_path, plan_path)
    if not divergences:
        record_sync(spec_path, plan_path)
        return {"synced": True, "direction": "none", "divergences": []}
    if direction == "auto":
        direction = auto_direction(spec_path, plan_path)
    if direction == "from-spec":
        sync_from_spec(spec_path, plan_path)
    else:
        sync_from_plan(spec_path, plan_path)
    remaining = check(spec_path, plan_path)
    return {"synced": not remaining, "direction": direction, "divergences": divergences, "remaining": remaining}


REQUIRED_SPEC_SECTIONS = ("## 1.", "## 2.", "## 4.", "## 6.", "## 10.")


def validate_spec(spec_path: Path) -> dict:
    text = spec_path.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    missing_fm = [k for k in ("spec_id", "title", "status", "methodology", "execution_mode", "ceremony", "lgpd") if k not in fm]
    missing_sec = [s for s in REQUIRED_SPEC_SECTIONS if not re.search(rf"(?m)^{re.escape(s)}", text)]
    status_ok = fm.get("status") in ENUMS["status"]
    return {
        "spec": str(spec_path), "status": fm.get("status"), "validStatus": status_ok,
        "missingFrontmatter": missing_fm, "missingSections": missing_sec,
        "valid": status_ok and not missing_fm and not missing_sec,
    }


INTAKE_LABELS = {
    "measurable_objective": "Objetivo mensurável",
    "data_source_and_target": "Fonte e destino dos dados",
    "expected_granularity": "Granularidade esperada",
    "target_environment": "Ambiente alvo",
    "execution_and_privacy_constraints": "Restrições operacionais e de privacidade",
}
LGPD_LABELS = {
    "require_legal_basis_in_spec": "Base legal",
    "require_masking_policy_for_analytics": "Política de minimização e mascaramento",
}
PLACEHOLDER_RX = re.compile(r"<[^>`]{2,}>")


def _labeled_value(text: str, label: str) -> str | None:
    m = re.search(rf"(?m)^\s*-\s*\*\*{re.escape(label)}[^*]*\*\*:?\s*(.*)$", text)
    return m.group(1).strip() if m else None


def validate_spec_content(text: str, plan: dict, config: dict) -> list[str]:
    """Conteúdo obrigatório do SPEC.md (determinístico): campos do Intake e, com LGPD, Seção 8."""
    errors: list[str] = []
    intake = config.get("intake", {})
    for field in intake.get("required_intake_fields", []):
        label = INTAKE_LABELS.get(field)
        if not label:
            continue
        val = _labeled_value(text, label)
        if not val or PLACEHOLDER_RX.search(val):
            errors.append(f"[INTAKE] campo obrigatório '{label}' ausente ou com placeholder no SPEC.md")
    lgpd_cfg = config.get("compliance", {}).get("lgpd", {})
    if plan.get("lgpd_enabled"):
        for key, label in LGPD_LABELS.items():
            if lgpd_cfg.get(key, True):
                val = _labeled_value(text, label)
                if not val or PLACEHOLDER_RX.search(val):
                    errors.append(f"[LGPD] '{label}' ausente ou com placeholder na Seção 8 do SPEC.md")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="SSOT SPEC.md <-> plan.json (v2.2).")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("sync", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--spec-id", default="")
        p.add_argument("--spec-path", default="")
        p.add_argument("--plan-path", default="")
        p.add_argument("--root", default="")
        if name == "sync":
            g = p.add_mutually_exclusive_group()
            g.add_argument("--from-spec", action="store_true")
            g.add_argument("--from-plan", action="store_true")
            g.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        spec_path, plan_path = resolve_paths(args)
        if args.command == "validate":
            res = validate_spec(spec_path)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["valid"] else 1
        if not spec_path.exists() or not plan_path.exists():
            raise SyncError(f"Arquivos ausentes: {spec_path} / {plan_path}")
        if args.check:
            divergences = check(spec_path, plan_path)
            print(json.dumps({"inSync": not divergences, "divergences": divergences}, ensure_ascii=False, indent=2))
            return 0 if not divergences else 1
        direction = "from-spec" if args.from_spec else "from-plan" if args.from_plan else "auto"
        res = sync(spec_path, plan_path, direction)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["synced"] else 1
    except (SyncError, json.JSONDecodeError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
