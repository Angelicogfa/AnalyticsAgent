#!/usr/bin/env python3
"""FSM faseada determinística do AnalyticsAgent v2.2 (Python stdlib pura).

Um único loop sobre `phases[]` serve `standard` e `fast-track` (fase única P1). Estado persistido em
`specs/active/<SPEC-ID>/state.json`. O roteiro LLM (`run_workflow`) vive em `phased_workflow.py` e delega
todas as transições a esta CLI (ADJ-03).

Status da SPEC:  DRAFT -> IN_REVIEW -> LOCKED -> IN_PROGRESS -> COMPLETED   (ABORTED a qualquer momento)
Estados da fase: PHASE_PENDING -> [PHASE_TEST_SCAFFOLD] -> PHASE_EXECUTING -> PHASE_VALIDATING -> PHASE_GATE
                 -> [WAITING_HUMAN_APPROVAL] -> PHASE_COMPLETED      (falhas > max_phase_retries -> CIRCUIT_BREAKER_TRIGGERED)
Encerramento:    FINAL_INTEGRITY_CHECK determinístico (LLM `governance-critic` apenas em modo exceção).

Invariantes (revisão sistêmica):
  * `status` é exclusivo da FSM: divergência entre state.json e plan.json bloqueia lock e execução.
  * O veredito do critic vale só para o plano revisado (fingerprint); qualquer edição posterior exige nova revisão.
  * Gate efetivo: `stepped` pausa para aprovação humana ao fim de toda fase (exceto fast-track); `auto` usa o gate_mode.
  * Testes de cenários accepted vivem em `tests/specs/<SPEC-ID>/phase_<pid>/` (isolados por SPEC, trava SHA-256).
  * Comandos internos (pytest dos cenários, scanner de PII) não dependem da allowlist do plano.

Comandos: init | clarify | validate-plan | accept-scenarios | dismiss-scenarios | submit | review | approve |
          next | status | revise | abort
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

SPEC_STATUSES = ("DRAFT", "IN_REVIEW", "LOCKED", "IN_PROGRESS", "COMPLETED", "ABORTED")
P_PENDING = "PHASE_PENDING"
P_SCAFFOLD = "PHASE_TEST_SCAFFOLD"
P_EXECUTING = "PHASE_EXECUTING"
P_VALIDATING = "PHASE_VALIDATING"
P_GATE = "PHASE_GATE"
P_WAITING = "WAITING_HUMAN_APPROVAL"
P_COMPLETED = "PHASE_COMPLETED"
P_BREAKER = "CIRCUIT_BREAKER_TRIGGERED"
FINAL_CHECK = "FINAL_INTEGRITY_CHECK"
FINAL_AUDIT = "FINAL_AUDIT_PENDING"


class FsmError(Exception):
    """Erro de uso ou transição inválida (exit 2)."""


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise FsmError(f"Módulo não encontrado: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


spec_cli = _load_module("aa_spec_cli", SCRIPT_DIR / "spec_cli.py")
validate_plan = _load_module("aa_validate_plan", SCRIPT_DIR / "validate_plan.py")


def _hooks_module(name: str):
    path = SCRIPT_DIR.parent / "hooks" / f"{name}.py"
    return _load_module(f"aa_{name}", path) if path.exists() else None


# ---------------------------------------------------------------------------
# Infraestrutura
# ---------------------------------------------------------------------------
def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class Ctx:
    def __init__(self, root: Path, spec_id: str):
        if not re.fullmatch(r"SPEC-[0-9]{4}-[0-9]{3,}", spec_id):
            raise FsmError(f"spec_id inválido '{spec_id}' (esperado SPEC-YYYY-NNN).")
        self.root = root
        self.spec_id = spec_id
        self.dir = root / "specs" / "active" / spec_id
        self.spec_md = self.dir / "SPEC.md"
        self.plan_path = self.dir / "plan.json"
        self.state_path = self.dir / "state.json"
        self.budget_path = self.dir / "budget.json"
        self.config = validate_plan.load_config(root)

    # -- IO ------------------------------------------------------------------
    def plan(self) -> dict:
        if not self.plan_path.exists():
            raise FsmError(f"plan.json não encontrado: {self.plan_path}")
        return json.loads(self.plan_path.read_text(encoding="utf-8"))

    def save_plan(self, plan: dict) -> None:
        spec_cli.write_json(self.plan_path, plan)

    def state(self) -> dict:
        if not self.state_path.exists():
            if not self.plan_path.exists():
                raise FsmError(f"SPEC não inicializada (rode `init`): {self.dir}")
            # SPEC escrita à mão (ex.: exemplo versionado): estado inicial derivado do plano
            plan = self.plan()
            if plan.get("status", "DRAFT") not in {"DRAFT", "IN_REVIEW"}:
                raise FsmError("state.json ausente para SPEC já travada; restaure-o do histórico.")
            state = initial_state(plan)
            self.save_state(state)
            return state
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def save_state(self, state: dict) -> None:
        state["updated_at"] = now()
        spec_cli.write_json(self.state_path, state)

    def sync_spec_from_plan(self) -> None:
        if self.spec_md.exists():
            spec_cli.sync_from_plan(self.spec_md, self.plan_path)

    def reset_budget(self) -> None:
        """Novo Spec Lock = novo orçamento de tool calls do modo auto (contador mantido pelo telemetry_logger)."""
        spec_cli.write_json(self.budget_path, {"tool_calls": 0, "reset_at": now()})

    def require_in_sync(self) -> None:
        """Nunca sobrescreve edições humanas não sincronizadas do SPEC.md."""
        if self.spec_md.exists():
            divergences = spec_cli.check(self.spec_md, self.plan_path)
            if divergences:
                raise FsmError(
                    "SPEC.md e plan.json divergem; rode `spec_cli.py sync --spec-id "
                    f"{self.spec_id}` antes: {divergences[:5]}"
                )

    def set_status(self, state: dict, plan: dict, status: str) -> None:
        """Atualiza status no state/plan e somente a linha `status:` do frontmatter do SPEC.md."""
        state["spec_status"] = status
        plan["status"] = status
        in_sync = self.spec_md.exists() and not spec_cli.check(self.spec_md, self.plan_path)
        self.save_plan(plan)
        if self.spec_md.exists():
            text = self.spec_md.read_text(encoding="utf-8")
            text = re.sub(r"(?m)^(status:\s*)([A-Z_]+)", lambda m: m.group(1) + status, text, count=1)
            self.spec_md.write_text(text, encoding="utf-8")
            if in_sync:  # só registra o par como sincronizado se ele já estava sincronizado
                spec_cli.record_sync(self.spec_md, self.plan_path)

    # -- Telemetria ------------------------------------------------------------
    def event(self, state: dict, name: str, **detail) -> None:
        rec = {"ts": now(), "event": name, **detail}
        state.setdefault("history", []).append(rec)
        tel = self.root / "ops" / "telemetry"
        if tel.exists():
            with (tel / "events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"timestampUtc": rec["ts"], "eventType": name, "specId": self.spec_id, **detail},
                                    ensure_ascii=False) + "\n")


def plan_fingerprint(plan: dict) -> str:
    frozen = {k: v for k, v in plan.items() if k != "status"}
    return hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def hash_dir(root: Path, rel_dir: str) -> dict[str, str]:
    base = root / rel_dir
    out: dict[str, str] = {}
    if not base.exists():
        return out
    for f in sorted(base.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def phase_by_id(plan: dict, pid: str) -> dict:
    for ph in plan["phases"]:
        if ph["phase_id"] == pid:
            return ph
    raise FsmError(f"Fase {pid} inexistente no plano.")


def tests_dir(spec_id: str, pid: str) -> str:
    return validate_plan.phase_tests_dir(spec_id, pid)


def default_mapped_test(spec_id: str, pid: str, scenario_id: str) -> str:
    slug = scenario_id.lower().replace("-", "_")
    return f"{tests_dir(spec_id, pid)}/test_{slug}.py::test_{slug}"


def accepted(phase: dict) -> list[dict]:
    return [s for s in phase.get("test_scenarios", []) if s.get("status") == "accepted"]


def _execute(ctx: Ctx, argv: list[str], extra_env: dict | None = None) -> tuple[int, str]:
    timeout = int(ctx.config.get("execution", {}).get("command_timeout_seconds", 900))
    env = {**os.environ, **(extra_env or {})}
    try:
        proc = subprocess.run(argv, cwd=ctx.root, capture_output=True, text=True, timeout=timeout, check=False,
                              env=env)
    except FileNotFoundError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, f"timeout ({timeout}s): {shlex.join(argv)}"
    return proc.returncode, (proc.stdout + proc.stderr)[-1500:]


def _gate_check(ctx: Ctx, cmd: str) -> str | None:
    gate = _hooks_module("security_gate")
    if gate:
        decision, rule_id, reason = gate.evaluate_command(cmd, gate.load_policy(ctx.root))
        if decision != "allow":
            return f"bloqueado pelo security_gate [{rule_id}]: {reason}"
    return None


def run_cmd(ctx: Ctx, cmd: str) -> tuple[int, str]:
    """Comando vindo do PLANO: shell=False, allowlist de prefixos e avaliação do security_gate (ADJ-11)."""
    prefixes = ctx.config.get("execution", {}).get("allowed_check_prefixes", [])
    if not validate_plan.command_prefix_ok(cmd, prefixes):
        return 126, f"comando fora da allowlist: {cmd}"
    blocked = _gate_check(ctx, cmd)
    if blocked:
        return 126, blocked
    argv = shlex.split(cmd)
    if argv[0] in {"python", "python3"}:
        argv[0] = sys.executable
    elif argv[0] == "pytest":
        argv = [sys.executable, "-m", "pytest", *argv[1:]]
    return _execute(ctx, argv)


def run_internal(ctx: Ctx, argv: list[str], extra_env: dict | None = None) -> tuple[int, str]:
    """Comando INTERNO da FSM (argv fixo, sem interpolação do plano): independe da allowlist do plano,
    mas continua sujeito ao security_gate."""
    blocked = _gate_check(ctx, shlex.join(argv))
    if blocked:
        return 126, blocked
    return _execute(ctx, argv, extra_env)


def run_phase_tests(ctx: Ctx, rel_dir: str) -> tuple[int, str]:
    return run_internal(
        ctx,
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--import-mode=importlib", rel_dir],
        {"ANALYTICS_FSM_PHASE_RUN": "1"},
    )


# ---------------------------------------------------------------------------
# init / clarify / cenários / submit / review / approve
# ---------------------------------------------------------------------------
def find_template(root: Path, methodology: str, config: dict | None = None) -> Path:
    mp = validate_plan.methodology_path(root, methodology, config)
    if mp and (mp.parent / "spec-template.md").exists():
        return mp.parent / "spec-template.md"
    raise FsmError(f"spec-template.md não encontrado para a metodologia '{methodology}'.")


def skeleton_plan(args: argparse.Namespace, config: dict, domains: list[str]) -> dict:
    fast = args.ceremony == "fast-track"
    gate_default = config.get("execution", {}).get("default_phase_gate_mode", "human_checkpoint")
    return {
        "schema_version": "2.2",
        "spec_id": args.spec_id,
        "title": args.title,
        "status": "DRAFT",
        "methodology": args.methodology,
        "execution_mode": args.execution_mode,
        "ceremony": args.ceremony,
        "default_ds_deliverable_format": args.deliverable_format,
        "lgpd_enabled": bool(args.lgpd),
        "intake_summary": {"clarification_rounds": 0, "assumptions": []},
        "triage_assessment": {
            "modifies_existing_artifact_only": False,
            "no_odcs_contract_breaking_change": True,
            "no_new_ml_model_or_gold_table": True,
            "creates_new_data_product": False,
            "changes_gold_schema_or_kpi_formula": False,
            "involves_statistical_modeling_or_ml": False,
            "crosses_multiple_domains": False,
            "rationale": "A preencher pelo orchestrator-architect na triagem booleana.",
        },
        "methodology_coverage": [
            {"domain": d, "status": "N/A", "justification": "A classificar na Matriz de Proporcionalidade."}
            for d in domains
        ],
        "adrs": [],
        "phases": [
            {
                "phase_id": "P1",
                "name": "Fase 1 — a definir",
                "methodology_domains": domains[:1],
                "handles_personal_data": False,
                "deliverable_format": args.deliverable_format,
                "gate_mode": "auto" if fast else gate_default,
                "max_phase_retries": 2,
                "tasks": [],
                "test_scenarios": [],
                "validation_flow": {
                    "base_checks": [],
                    "run_accepted_scenarios_only": True,
                    "run_prior_phase_regression": False,
                    "require_critic_review": not fast,
                },
            }
        ],
    }


def initial_state(plan: dict) -> dict:
    return {
        "spec_id": plan["spec_id"],
        "spec_status": plan.get("status", "DRAFT"),
        "org_overlay": None,
        "execution_mode": plan.get("execution_mode", "stepped"),
        "ceremony": plan.get("ceremony", "standard"),
        "methodology": plan.get("methodology", "dama-dmbok"),
        "lgpd_enabled": bool(plan.get("lgpd_enabled", False)),
        "intake_state": "OPEN",
        "plan_review": {"verdict": None, "cycles": 0, "escalated": False},
        "plan_fingerprint": None,
        "current_phase": None,
        "phases": {},
        "final": {},
        "created_at": now(),
    }


def cmd_init(ctx: Ctx, args: argparse.Namespace) -> dict:
    if ctx.dir.exists() and any(ctx.dir.iterdir()):
        raise FsmError(f"SPEC já existe: {ctx.dir}")
    cfg = ctx.config
    enforce = cfg.get("enforce", {}) or {}
    args.methodology = (args.methodology or enforce.get("methodology")
                        or cfg.get("methodology", {}).get("active", "dama-dmbok"))
    args.execution_mode = args.execution_mode or cfg.get("execution", {}).get("default_mode", "stepped")
    args.ceremony = args.ceremony or cfg.get("execution", {}).get("default_ceremony", "standard")
    args.deliverable_format = args.deliverable_format or cfg.get("deliverables", {}).get(
        "analytics_ds_format", {}).get("default", "notebook")
    if args.lgpd is None:
        args.lgpd = bool(cfg.get("compliance", {}).get("lgpd", {}).get("enabled", False))
    if enforce.get("lgpd_enabled") is True:
        args.lgpd = True  # padrão organizacional obrigatório
    if args.lgpd and args.ceremony == "fast-track":
        args.ceremony = "standard"  # trava determinística de triagem
    mp = validate_plan.methodology_path(ctx.root, args.methodology, cfg)
    if not mp:
        raise FsmError(f"Metodologia desconhecida: {args.methodology}")
    domains = json.loads(mp.read_text(encoding="utf-8"))["domains"]

    ctx.dir.mkdir(parents=True, exist_ok=True)
    (ctx.dir / "reviews").mkdir(exist_ok=True)
    plan = skeleton_plan(args, cfg, domains)
    ctx.save_plan(plan)

    tpl = find_template(ctx.root, args.methodology, cfg).read_text(encoding="utf-8")
    tpl = (tpl.replace("<SPEC-ID>", args.spec_id).replace("SPEC-YYYY-NNN", args.spec_id)
              .replace("<Título da Demanda>", args.title).replace('"<responsável humano>"', f'"{args.owner}"')
              .replace('created_at: "YYYY-MM-DD"', f'created_at: "{dt.date.today().isoformat()}"'))
    ctx.spec_md.write_text(tpl, encoding="utf-8")
    ctx.sync_spec_from_plan()

    state = initial_state(plan)
    state["org_overlay"] = (cfg.get("_org") or {}).get("id")
    ctx.event(state, "SPEC_INITIALIZED", methodology=plan["methodology"], mode=plan["execution_mode"])
    ctx.save_state(state)
    return {"message": f"SPEC criada em {ctx.dir}", "files": ["SPEC.md", "plan.json", "state.json"]}


def cmd_clarify(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    intake = ctx.config.get("intake", {})
    if state["spec_status"] != "DRAFT":
        raise FsmError(f"Clarification Gate só existe em DRAFT (atual {state['spec_status']}).")
    if not intake.get("clarification_gate_enabled", True):
        raise FsmError("Clarification Gate desabilitado em intake.clarification_gate_enabled.")
    if args.resolve:
        if state["intake_state"] != "WAITING_CLARIFICATION":
            raise FsmError("Nenhuma rodada de esclarecimento aberta.")
        state["intake_state"] = "CLARIFIED"
        ctx.event(state, "CLARIFICATION_RESOLVED")
        ctx.save_state(state)
        return {"message": "Esclarecimento registrado; siga com a compilação da SPEC."}
    rounds = plan.get("intake_summary", {}).get("clarification_rounds", 0)
    if rounds >= int(intake.get("max_clarification_rounds", 1)):
        raise FsmError("Limite de rodadas do Clarification Gate atingido (máx. 1).")
    if not 1 <= args.questions <= int(intake.get("max_questions_per_round", 5)):
        raise FsmError("Número de perguntas deve estar entre 1 e max_questions_per_round (5).")
    plan.setdefault("intake_summary", {"assumptions": []})["clarification_rounds"] = rounds + 1
    ctx.save_plan(plan)
    state["intake_state"] = "WAITING_CLARIFICATION"
    ctx.event(state, "WAITING_CLARIFICATION", questions=args.questions)
    ctx.save_state(state)
    return {"message": "WAITING_CLARIFICATION", "action_required": {"owner": "human", "kind": "answer_questions"}}


def _require_editable(state: dict) -> None:
    if state["spec_status"] not in {"DRAFT", "IN_REVIEW"}:
        raise FsmError(f"Plano {state['spec_status']}: use `revise` antes de alterar cenários.")


def cmd_set_scenarios(ctx: Ctx, args: argparse.Namespace, status: str) -> dict:
    state, plan = ctx.state(), ctx.plan()
    _require_editable(state)
    ctx.require_in_sync()
    ids = {i.strip() for i in args.ids.split(",") if i.strip()}
    found = set()
    for ph in plan["phases"]:
        for sc in ph.get("test_scenarios", []):
            if sc["id"] in ids:
                sc["status"] = status
                if status == "accepted" and not sc.get("mapped_test_file"):
                    sc["mapped_test_file"] = default_mapped_test(plan["spec_id"], ph["phase_id"], sc["id"])
                found.add(sc["id"])
    missing = ids - found
    if missing:
        raise FsmError(f"Cenários inexistentes: {sorted(missing)}")
    ctx.save_plan(plan)
    ctx.sync_spec_from_plan()
    ctx.event(state, f"SCENARIOS_{status.upper()}", ids=sorted(found))
    ctx.save_state(state)
    msg = f"{len(found)} cenário(s) -> {status}; SPEC.md sincronizado."
    if state["spec_status"] == "IN_REVIEW" and state["plan_review"].get("verdict") == "APPROVED":
        msg += " O plano mudou após o veredito: nova revisão do governance-critic será exigida no lock."
    return {"message": msg}


def status_mismatch(state: dict, plan: dict) -> str | None:
    if plan.get("status") != state.get("spec_status"):
        return (f"[STATUS] plan.json={plan.get('status')!r} diverge da FSM ({state.get('spec_status')!r}); "
                "status é exclusivo da FSM")
    return None


def grounding_errors(ctx: Ctx, plan: dict) -> list[str]:
    g = ctx.config.get("grounding", {})
    if plan.get("ceremony") != "standard" or not g.get("required_in_standard", True):
        return []
    art = ctx.dir / g.get("artifact", "research_notes.md")
    if not art.exists() or art.stat().st_size < int(g.get("min_bytes", 200)):
        return [f"[GROUNDING] ceremony standard exige {art.name} do knowledge-researcher (>= {g.get('min_bytes', 200)} bytes)"]
    return []


def precheck_lock(ctx: Ctx, plan: dict, state: dict | None = None) -> list[str]:
    errors, _ = validate_plan.validate(plan, ctx.root, ctx.config)
    if ctx.spec_md.exists():
        divergences = spec_cli.check(ctx.spec_md, ctx.plan_path)
        content = spec_cli.validate_spec_content(ctx.spec_md.read_text(encoding="utf-8"), plan, ctx.config)
    else:
        divergences, content = ["SPEC.md ausente"], []
    extra = grounding_errors(ctx, plan)
    if state is not None:
        mismatch = status_mismatch(state, plan)
        extra += [mismatch] if mismatch else []
    return errors + [f"[SSOT] {d}" for d in divergences] + content + extra


def cmd_validate(ctx: Ctx, args: argparse.Namespace) -> dict:
    errors, warnings = validate_plan.validate(ctx.plan(), ctx.root, ctx.config)
    return {"valid": not errors, "errors": errors, "warnings": warnings, "_exit": 0 if not errors else 1}


def cmd_submit(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    if state["spec_status"] != "DRAFT":
        raise FsmError(f"submit exige DRAFT (atual {state['spec_status']}).")
    if state["intake_state"] == "WAITING_CLARIFICATION":
        raise FsmError("Clarification Gate aberto: resolva com `clarify --resolve`.")
    if state["plan_review"].get("escalated") and not args.human_override:
        raise FsmError("Circuit breaker de revisão acionado: exige `--human-override` explícito.")
    problems = precheck_lock(ctx, plan, state)
    if problems:
        return {"message": "Pré-checks falharam; SPEC permanece DRAFT.", "errors": problems, "_exit": 1}
    if _promote_all_if_auto(ctx, plan):  # antes da revisão: o critic avalia os cenários promovidos
        ctx.save_plan(plan)
        ctx.sync_spec_from_plan()
    ctx.set_status(state, plan, "IN_REVIEW")
    ctx.event(state, "SUBMITTED_FOR_REVIEW")
    ctx.save_state(state)
    action = None
    if plan["ceremony"] == "standard":
        action = {"owner": "governance-critic", "kind": "plan_review",
                  "detail": f"Revisar SPEC.md/plan.json e registrar `review --spec-id {ctx.spec_id} --verdict ...`"}
    return {"message": "IN_REVIEW", "action_required": action}


def _check_report(ctx: Ctx, report: str) -> None:
    if not report:
        raise FsmError("Todo veredito exige --report com o parecer do governance-critic em reviews/.")
    path = (ctx.root / report).resolve()
    reviews = (ctx.dir / "reviews").resolve()
    if reviews not in path.parents or not path.exists():
        raise FsmError(f"Relatório deve existir em {ctx.dir / 'reviews'}: {report}")


def cmd_review(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    verdict = args.verdict
    _check_report(ctx, args.report)
    max_cycles = int(ctx.config.get("execution", {}).get("circuit_breaker_max_cycles", 2))
    if args.final:
        if state["final"].get("state") != FINAL_AUDIT:
            raise FsmError("Nenhuma auditoria final pendente.")
        state["final"]["llm_verdict"] = verdict
        state["final"]["report"] = args.report
        ctx.event(state, "FINAL_AUDIT_VERDICT", verdict=verdict)
        if verdict == "APPROVED":
            state["final"]["state"] = "PASSED"
            ctx.set_status(state, plan, "COMPLETED")
        else:
            state["final"]["state"] = "REJECTED"
        ctx.save_state(state)
        return {"message": f"Auditoria final: {verdict}"}
    if args.phase:
        ph_state = state["phases"].get(args.phase)
        if not ph_state or ph_state["state"] != P_GATE:
            raise FsmError(f"Fase {args.phase} não está em {P_GATE}.")
        ph_state["review_verdict"] = verdict
        ph_state["review_report"] = args.report or None
        ctx.event(state, "PHASE_REVIEW", phase=args.phase, verdict=verdict)
        if verdict == "REJECTED":
            _register_failure(ctx, state, plan, args.phase, "critic_review_rejected", "governance-critic REJECTED")
        ctx.save_state(state)
        return {"message": f"Revisão da fase {args.phase}: {verdict}"}
    if state["spec_status"] != "IN_REVIEW":
        raise FsmError("Revisão do plano exige status IN_REVIEW.")
    state["plan_review"]["verdict"] = verdict
    state["plan_review"]["report"] = args.report
    state["plan_review"]["fingerprint"] = plan_fingerprint(plan)  # veredito vale só para ESTE plano
    if verdict == "REJECTED":
        state["plan_review"]["cycles"] += 1
        if state["plan_review"]["cycles"] >= max_cycles:
            state["plan_review"]["escalated"] = True
        ctx.set_status(state, plan, "DRAFT")
    ctx.event(state, "PLAN_REVIEW", verdict=verdict, cycle=state["plan_review"]["cycles"])
    ctx.save_state(state)
    msg = f"Revisão do plano: {verdict}"
    if state["plan_review"].get("escalated"):
        msg += " — CIRCUIT BREAKER: limite de ciclos atingido, escalado ao humano."
    return {"message": msg}


def _promote_all_if_auto(ctx: Ctx, plan: dict) -> bool:
    policy = ctx.config.get("testing", {}).get("auto_mode_suggestion_policy", "skip")
    if plan["execution_mode"] != "auto" or policy != "promote_all":
        return False
    changed = False
    for ph in plan["phases"]:
        for sc in ph.get("test_scenarios", []):
            if sc["status"] == "suggested":
                sc["status"] = "accepted"
                changed = True
                if not sc.get("mapped_test_file"):
                    sc["mapped_test_file"] = default_mapped_test(plan["spec_id"], ph["phase_id"], sc["id"])
    return changed


def cmd_approve(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    # (a) Aprovação humana de fase
    cur = state.get("current_phase")
    if state["spec_status"] == "IN_PROGRESS" and cur and state["phases"][cur]["state"] == P_WAITING:
        _complete_phase(ctx, state, plan, cur)
        ctx.save_state(state)
        return {"message": f"Fase {cur} aprovada pelo humano."}
    # (b) Spec Lock
    if state["spec_status"] not in {"DRAFT", "IN_REVIEW"}:
        raise FsmError(f"Nada a aprovar no status {state['spec_status']}.")
    if state["intake_state"] == "WAITING_CLARIFICATION":
        raise FsmError("Clarification Gate aberto.")
    if plan["ceremony"] == "standard":
        if state["spec_status"] != "IN_REVIEW" or state["plan_review"].get("verdict") != "APPROVED":
            raise FsmError("Ceremony standard exige `submit` e veredito APPROVED do governance-critic.")
        if state["plan_review"].get("fingerprint") != plan_fingerprint(plan):
            raise FsmError("O plano mudou depois do veredito do governance-critic: nova revisão é obrigatória "
                           "(`review --verdict ... --report ...`).")
    problems = precheck_lock(ctx, plan, state)
    if problems:
        return {"message": "Spec Lock bloqueado.", "errors": problems, "_exit": 1}
    if plan["ceremony"] == "fast-track" and _promote_all_if_auto(ctx, plan):
        ctx.save_plan(plan)
        ctx.sync_spec_from_plan()
    state["plan_fingerprint"] = plan_fingerprint(plan)
    for ph in plan["phases"]:
        if state["phases"].get(ph["phase_id"], {}).get("state") == P_COMPLETED:
            continue
        state["phases"][ph["phase_id"]] = {
            "state": P_PENDING, "failures": 0, "tasks": {t["id"]: "PENDING" for t in ph["tasks"]},
            "test_hashes": {}, "review_verdict": None, "last_failure": None,
        }
    state["final"] = {}
    ctx.reset_budget()
    ctx.set_status(state, plan, "LOCKED")
    ctx.event(state, "SPEC_LOCKED", fingerprint=state["plan_fingerprint"])
    ctx.save_state(state)
    return {"message": "SPEC LOCKED; use `next` para iniciar a execução faseada."}


def cmd_revise(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    if state["spec_status"] in {"DRAFT", "COMPLETED", "ABORTED"}:
        raise FsmError(f"revise não se aplica ao status {state['spec_status']}.")
    reopen = {p.strip() for p in (args.reopen or "").split(",") if p.strip()}
    unknown = reopen - set(state["phases"])
    if unknown:
        raise FsmError(f"Fases inexistentes para reabrir: {sorted(unknown)}")
    for pid, ph in state["phases"].items():
        if ph["state"] != P_COMPLETED or pid in reopen:
            tasks = {tid: "PENDING" for tid in ph.get("tasks", {})}
            state["phases"][pid] = {**ph, "state": P_PENDING, "failures": 0, "test_hashes": {},
                                    "review_verdict": None, "tasks": tasks}
    state["final"] = {}
    state["current_phase"] = None
    state["plan_review"] = {"verdict": None, "cycles": state["plan_review"]["cycles"],
                            "escalated": state["plan_review"].get("escalated", False)}
    state["plan_fingerprint"] = None
    ctx.set_status(state, plan, "DRAFT")
    ctx.event(state, "SPEC_REVISED", reason=args.reason or "", reopened=sorted(reopen))
    ctx.save_state(state)
    kept = sorted(pid for pid, ph in state["phases"].items() if ph["state"] == P_COMPLETED)
    return {"message": f"SPEC de volta a DRAFT; fases concluídas preservadas: {kept}; reabertas: {sorted(reopen)}."}


def cmd_abort(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    ctx.set_status(state, plan, "ABORTED")
    ctx.event(state, "SPEC_ABORTED", reason=args.reason or "")
    ctx.save_state(state)
    return {"message": "SPEC ABORTED."}


# ---------------------------------------------------------------------------
# Loop de fases
# ---------------------------------------------------------------------------
def _register_failure(ctx: Ctx, state: dict, plan: dict, pid: str, check: str, detail: str) -> None:
    ph_state = state["phases"][pid]
    ph_state["failures"] += 1
    ph_state["last_failure"] = {"check": check, "detail": detail[-800:], "ts": now()}
    max_retries = int(phase_by_id(plan, pid).get("max_phase_retries", 2))
    if ph_state["failures"] > max_retries:
        ph_state["state"] = P_BREAKER
        ctx.event(state, "CIRCUIT_BREAKER_TRIGGERED", phase=pid, failedCheck=check)
    else:
        ph_state["state"] = P_EXECUTING
        ctx.event(state, "PHASE_FAILED", phase=pid, failedCheck=check, attempt=ph_state["failures"])


def _complete_phase(ctx: Ctx, state: dict, plan: dict, pid: str) -> None:
    state["phases"][pid]["state"] = P_COMPLETED
    ctx.event(state, "PHASE_COMPLETED", phase=pid)
    ids = [ph["phase_id"] for ph in plan["phases"]]
    nxt = ids.index(pid) + 1
    if nxt < len(ids):
        state["current_phase"] = ids[nxt]
    else:
        state["current_phase"] = None
        state["final"] = {"state": FINAL_CHECK}


def _verify_hashes(ctx: Ctx, ph_state: dict, pid: str) -> str | None:
    expected = ph_state.get("test_hashes") or {}
    if not expected:
        return None
    rel = tests_dir(ctx.spec_id, pid)
    actual = hash_dir(ctx.root, rel)
    if actual != expected:
        changed = sorted(set(actual.items()) ^ set(expected.items()))
        return f"testes de {rel} alterados após o scaffold: {sorted({c[0] for c in changed})}"
    return None


def _phase_checks(ctx: Ctx, state: dict, plan: dict, pid: str) -> tuple[str, str] | None:
    """Executa a validação completa de uma fase; retorna (check, detalhe) da primeira falha."""
    phase = phase_by_id(plan, pid)
    ph_state = state["phases"][pid]
    tamper = _verify_hashes(ctx, ph_state, pid)
    if tamper:
        return "test_hash_mismatch", tamper
    for cmd in phase["validation_flow"]["base_checks"]:
        rc, out = run_cmd(ctx, cmd)
        if rc != 0:
            return f"base_check:{cmd}", out
    rel = tests_dir(ctx.spec_id, pid)
    if accepted(phase) and (ctx.root / rel).exists():
        rc, out = run_phase_tests(ctx, rel)
        if rc != 0:
            return "accepted_scenarios", out
    return None


def _validate_phase(ctx: Ctx, state: dict, plan: dict, pid: str) -> tuple[str, str] | None:
    failure = _phase_checks(ctx, state, plan, pid)
    if failure:
        return failure
    phase = phase_by_id(plan, pid)
    if phase["validation_flow"].get("run_prior_phase_regression"):
        for prior in plan["phases"]:
            if prior["phase_id"] == pid:
                break
            fail = _phase_checks(ctx, state, plan, prior["phase_id"])
            if fail:
                return f"regression:{prior['phase_id']}:{fail[0]}", fail[1]
    return None


def _ready_tasks(state: dict, plan: dict, phase: dict) -> list[dict]:
    done = {tid for p in state["phases"].values() for tid, st in p["tasks"].items() if st == "DONE"}
    ph_tasks = state["phases"][phase["phase_id"]]["tasks"]
    return [t for t in phase["tasks"] if ph_tasks.get(t["id"]) != "DONE" and set(t["depends_on"]) <= done]


def _scaffold_missing(ctx: Ctx, phase: dict) -> list[str]:
    missing = []
    for sc in accepted(phase):
        file_part, _, func = sc["mapped_test_file"].partition("::")
        path = ctx.root / file_part
        if not path.exists():
            missing.append(sc["mapped_test_file"])
        elif func and not re.search(rf"(?m)^\s*def\s+{re.escape(func)}\s*\(", path.read_text(encoding="utf-8")):
            missing.append(sc["mapped_test_file"])
    return missing


def _final_integrity(ctx: Ctx, state: dict, plan: dict) -> dict:
    problems: list[str] = []
    for ph in plan["phases"]:
        tamper = _verify_hashes(ctx, state["phases"][ph["phase_id"]], ph["phase_id"])
        if tamper:
            problems.append(tamper)
    stop_gate = _hooks_module("stop_gate")
    if stop_gate:
        rep = stop_gate.integrity_check(ctx.root, ctx.spec_id)
        if not rep["passed"]:
            problems.append(f"artefatos temporários: {rep['temporaryArtifacts']}")
    if plan["lgpd_enabled"]:
        scanner = next((p for p in (
            ctx.root / ".agents" / "skills" / "lgpd-privacy-compliance" / "scripts" / "scan_pii_outputs.py",
            SCRIPT_DIR.parent / "skills" / "lgpd-privacy-compliance" / "scripts" / "scan_pii_outputs.py",
        ) if p.exists()), None)
        targets = [t for t in (f"outputs/{ctx.spec_id}", f"notebooks/{ctx.spec_id}") if (ctx.root / t).exists()]
        if scanner and targets:
            rc, out = run_internal(ctx, [sys.executable, str(scanner), *targets])
            if rc != 0:
                problems.append(f"PII detectada em saídas: {out[-400:]}")
    exec_cfg = ctx.config.get("execution", {})
    multi = len(plan["phases"]) > 1
    all_reviewed = all(ph["validation_flow"]["require_critic_review"] for ph in plan["phases"])
    regression_ok = not multi or plan["phases"][-1]["validation_flow"].get("run_prior_phase_regression", False)
    needs_llm = plan["ceremony"] == "standard" and (
        not exec_cfg.get("skip_final_llm_audit_if_all_phases_critic_reviewed", True)
        or not all_reviewed
        or not regression_ok
    )
    return {"problems": problems, "needs_llm": needs_llm}


def _failure_action(ph_state: dict) -> dict:
    if ph_state["state"] == P_BREAKER:
        return {"owner": "human", "kind": "circuit_breaker", "detail": ph_state["last_failure"]}
    return {"owner": "executors", "kind": "phase_failed", "detail": ph_state["last_failure"]}


def step(ctx: Ctx, state: dict, plan: dict) -> dict | None:
    """Executa uma transição. Retorna `action_required` quando precisa de agente/humano; None para continuar."""
    status = state["spec_status"]
    if status in {"DRAFT", "IN_REVIEW"}:
        return {"owner": "orchestrator-architect", "kind": "lock_required", "detail": "Use submit/review/approve."}
    if status in {"COMPLETED", "ABORTED"}:
        return {"owner": "none", "kind": "terminal", "detail": status}
    mismatch = status_mismatch(state, plan)
    if mismatch:
        return {"owner": "human", "kind": "status_tampered", "detail": mismatch}
    if state.get("plan_fingerprint") and plan_fingerprint(plan) != state["plan_fingerprint"]:
        return {"owner": "human", "kind": "plan_tampered",
                "detail": "plan.json alterado após o Spec Lock; use `revise` para replanejar."}
    if status == "LOCKED":
        state["current_phase"] = next(
            (ph["phase_id"] for ph in plan["phases"] if state["phases"][ph["phase_id"]]["state"] != P_COMPLETED), None)
        ctx.set_status(state, plan, "IN_PROGRESS")
        ctx.event(state, "EXECUTION_STARTED", phase=state["current_phase"])
        if state["current_phase"] is None:
            state["final"] = {"state": FINAL_CHECK}
        return None

    # IN_PROGRESS
    pid = state.get("current_phase")
    if pid is None:
        final = state.get("final", {})
        if final.get("state") == "REJECTED":
            return {"owner": "human", "kind": "final_audit_rejected",
                    "detail": f"Auditoria final REJECTED ({final.get('report')}): `revise --spec-id {ctx.spec_id} "
                              "--reopen <fases>` e novo Spec Lock."}
        if final.get("state") == FINAL_AUDIT:
            return {"owner": "governance-critic", "kind": "final_audit",
                    "detail": f"Auditoria final em modo exceção: `review --spec-id {ctx.spec_id} --final --verdict ...`"}
        res = _final_integrity(ctx, state, plan)
        state["final"].update(problems=res["problems"], needs_llm=res["needs_llm"], checked_at=now())
        if res["problems"]:
            ctx.event(state, "FINAL_INTEGRITY_FAILED", problems=len(res["problems"]))
            return {"owner": "human", "kind": "final_integrity_failed", "detail": res["problems"]}
        if res["needs_llm"]:
            state["final"]["state"] = FINAL_AUDIT
            ctx.event(state, "FINAL_AUDIT_REQUIRED")
            return None
        state["final"].update(state="PASSED", llm_audit_skipped=True)
        ctx.event(state, "FINAL_INTEGRITY_PASSED", llm_audit_skipped=True)
        ctx.set_status(state, plan, "COMPLETED")
        return None

    phase = phase_by_id(plan, pid)
    ph_state = state["phases"][pid]
    cur = ph_state["state"]

    if cur == P_PENDING:
        if accepted(phase):
            ph_state["state"] = P_SCAFFOLD
            ctx.event(state, "PHASE_TEST_SCAFFOLD", phase=pid, scenarios=[s["id"] for s in accepted(phase)])
        else:
            ph_state["state"] = P_EXECUTING
            ctx.event(state, "PHASE_EXECUTING", phase=pid)
        return None

    if cur == P_SCAFFOLD:
        missing = _scaffold_missing(ctx, phase)
        if missing:
            owner = ctx.config.get("testing", {}).get("test_scaffold_owner", "governance-critic")
            return {"owner": owner, "kind": "scaffold_tests", "skill": "bdd-test-scaffolding",
                    "detail": {"phase": pid, "missing": missing, "dir": tests_dir(ctx.spec_id, pid)}}
        ph_state["test_hashes"] = hash_dir(ctx.root, tests_dir(ctx.spec_id, pid))
        ph_state["state"] = P_EXECUTING
        ctx.event(state, "TESTS_FROZEN", phase=pid, files=len(ph_state["test_hashes"]))
        return None

    if cur == P_EXECUTING:
        tamper = _verify_hashes(ctx, ph_state, pid)
        if tamper:
            _register_failure(ctx, state, plan, pid, "test_hash_mismatch", tamper)
            return _failure_action(ph_state)
        progressed = True
        failures: dict[str, str] = {}
        while progressed:
            progressed = False
            for task in _ready_tasks(state, plan, phase):
                if task["id"] in failures:
                    continue
                rc, out = run_cmd(ctx, task["verification_cmd"])
                if rc == 0:
                    ph_state["tasks"][task["id"]] = "DONE"
                    ctx.event(state, "TASK_DONE", phase=pid, task=task["id"])
                    progressed = True
                else:
                    failures[task["id"]] = out[-300:]
        pending = [t for t in phase["tasks"] if ph_state["tasks"].get(t["id"]) != "DONE"]
        if pending:
            ready = {t["id"] for t in _ready_tasks(state, plan, phase)}
            return {"owner": "executors", "kind": "dispatch_tasks",
                    "detail": [{"task": t["id"], "owner_agent": t["owner_agent"], "skills": t["skills"],
                                "ready": t["id"] in ready, "last_check": failures.get(t["id"])} for t in pending]}
        ph_state["state"] = P_VALIDATING
        return None

    if cur == P_VALIDATING:
        failure = _validate_phase(ctx, state, plan, pid)
        if failure:
            _register_failure(ctx, state, plan, pid, *failure)
            return _failure_action(ph_state)
        ph_state["state"] = P_GATE
        ctx.event(state, "PHASE_VALIDATED", phase=pid)
        return None

    if cur == P_GATE:
        if phase["validation_flow"]["require_critic_review"] and ph_state.get("review_verdict") != "APPROVED":
            return {"owner": "governance-critic", "kind": "phase_review",
                    "detail": f"Gerar reviews/phase_{pid}_report.md e `review --spec-id {ctx.spec_id} --phase {pid} --verdict ...`"}
        if validate_plan.effective_gate(plan, phase) == "human_checkpoint":
            ph_state["state"] = P_WAITING
            ctx.event(state, "WAITING_HUMAN_APPROVAL", phase=pid)
            return None
        _complete_phase(ctx, state, plan, pid)
        return None

    if cur == P_WAITING:
        return {"owner": "human", "kind": "phase_approval", "detail": f"`approve --spec-id {ctx.spec_id}`"}
    if cur == P_BREAKER:
        return {"owner": "human", "kind": "circuit_breaker", "detail": ph_state.get("last_failure")}
    raise FsmError(f"Estado desconhecido: {cur}")


def cmd_next(ctx: Ctx, args: argparse.Namespace) -> dict:
    state, plan = ctx.state(), ctx.plan()
    action = None
    for _ in range(max(1, args.max_steps)):
        action = step(ctx, state, plan)
        ctx.save_state(state)
        if action is not None:
            break
    exit_code = 1 if action and action.get("kind") in {"phase_failed", "circuit_breaker", "plan_tampered",
                                                         "status_tampered", "final_integrity_failed",
                                                         "final_audit_rejected"} else 0
    return {"action_required": action, "_exit": exit_code}


def summarize(ctx: Ctx) -> dict:
    state = ctx.state()
    cur = state.get("current_phase")
    return {
        "spec_id": ctx.spec_id,
        "spec_status": state["spec_status"],
        "execution_mode": state["execution_mode"],
        "ceremony": state["ceremony"],
        "current_phase": cur,
        "phase_state": state["phases"].get(cur, {}).get("state") if cur else None,
        "phases": {pid: {"state": p["state"], "failures": p["failures"]} for pid, p in state["phases"].items()},
        "final": state.get("final", {}),
    }


def cmd_status(ctx: Ctx, args: argparse.Namespace) -> dict:
    out = summarize(ctx)
    plan = ctx.plan()
    out["scenarios"] = {ph["phase_id"]: [{"id": s["id"], "status": s["status"], "mapped_test_file": s.get("mapped_test_file")}
                                         for s in ph.get("test_scenarios", [])] for ph in plan["phases"]}
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FSM faseada determinística do AnalyticsAgent v2.2.")
    parser.add_argument("--root", default="", help="Raiz do workspace (padrão: diretório atual)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, **kw):
        p = sub.add_parser(name, **kw)
        p.add_argument("--spec-id", required=True)
        return p

    p = add("init", help="Cria SPEC.md + plan.json + state.json a partir do template da metodologia")
    p.add_argument("--title", required=True)
    p.add_argument("--methodology", default="")
    p.add_argument("--execution-mode", choices=["stepped", "auto"], default="")
    p.add_argument("--ceremony", choices=["standard", "fast-track"], default="")
    p.add_argument("--deliverable-format", choices=["notebook", "python"], default="")
    p.add_argument("--lgpd", action="store_true", default=None)
    p.add_argument("--owner", default="<responsável humano>")
    p = add("clarify", help="Abre/resolve a rodada única do Clarification Gate")
    p.add_argument("--questions", type=int, default=0)
    p.add_argument("--resolve", action="store_true")
    add("validate-plan")
    for name in ("accept-scenarios", "dismiss-scenarios"):
        add(name).add_argument("--ids", required=True)
    add("submit").add_argument("--human-override", action="store_true")
    p = add("review", help="Registra veredito do governance-critic (plano, fase ou final)")
    p.add_argument("--verdict", choices=["APPROVED", "REJECTED"], required=True)
    p.add_argument("--phase", default="")
    p.add_argument("--final", action="store_true")
    p.add_argument("--report", default="")
    add("approve")
    add("next").add_argument("--max-steps", type=int, default=50)
    add("status")
    p = add("revise", help="Volta a DRAFT para replanejar (ato humano); --reopen reabre fases concluídas")
    p.add_argument("--reason", default="")
    p.add_argument("--reopen", default="", help="Fases concluídas a reabrir, ex.: P2,P3")
    add("abort").add_argument("--reason", default="")
    return parser


HANDLERS = {
    "init": cmd_init,
    "clarify": cmd_clarify,
    "validate-plan": cmd_validate,
    "accept-scenarios": lambda c, a: cmd_set_scenarios(c, a, "accepted"),
    "dismiss-scenarios": lambda c, a: cmd_set_scenarios(c, a, "dismissed"),
    "submit": cmd_submit,
    "review": cmd_review,
    "approve": cmd_approve,
    "next": cmd_next,
    "status": cmd_status,
    "revise": cmd_revise,
    "abort": cmd_abort,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(os.getcwd())
    try:
        ctx = Ctx(root, args.spec_id)
        result = HANDLERS[args.command](ctx, args)
        exit_code = int(result.pop("_exit", 0))
        if args.command not in {"init", "status", "validate-plan"} and ctx.state_path.exists():
            result = {**summarize(ctx), **result}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return exit_code
    except FsmError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
