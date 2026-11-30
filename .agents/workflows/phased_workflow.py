"""Roteiro `run_workflow` (Google Antigravity) do AnalyticsAgent v2.2 — agentes guiados pela FSM determinística.

Este arquivo usa os globais injetados pelo runtime `run_workflow` (`args`, `agent`, `phase`, `log`, `pipeline`,
`WORKSPACES`) e `await` no topo do módulo. TODAS as transições de estado são delegadas a
`data_task_orchestrator.py` (stdlib, testável sem LLM); aqui apenas despachamos o trabalho de cada agente.

Uso:
  run_workflow(
      ScriptPath="<workspace>/.agents/workflows/phased_workflow.py",
      Args={"spec_id": "SPEC-2026-001", "execute": False},
      Description="Executar ciclo faseado da SPEC-2026-001",
  )
"""

import importlib.util
import json
import os
from pathlib import Path

spec_id = args["spec_id"]
should_execute = bool(args.get("execute", False))
max_iterations = int(args.get("max_iterations", 40))

workspace_root = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()


def _harness_base() -> Path:
    """Raiz do harness: `<workspace>/.agents` (modo template) ou `<PLUGIN_ROOT>` (Plugin Global)."""
    candidates = [workspace_root / ".agents"]
    if os.environ.get("PLUGIN_ROOT", "").strip():
        candidates.append(Path(os.environ["PLUGIN_ROOT"].strip()))
    if "__file__" in globals():
        candidates.append(Path(__file__).resolve().parent.parent)
    for base in candidates:
        if (base / "workflows" / "data_task_orchestrator.py").exists():
            return base
    raise FileNotFoundError("data_task_orchestrator.py não encontrado no workspace nem no Plugin Global.")


HARNESS = _harness_base()
_spec = importlib.util.spec_from_file_location("aa_fsm", HARNESS / "workflows" / "data_task_orchestrator.py")
fsm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fsm)

ctx = fsm.Ctx(workspace_root, spec_id)
AGENT_FILE = {name: str(HARNESS / "agents" / f"{name}.md") for name in ctx.config["agents"]["registry"]}
_TIERING = ctx.config.get("model_tiering", {})
TIER = _TIERING.get("agents", {})
DEFAULT_TIER = _TIERING.get("execution_tier", "flash")
REVIEW_TIER = _TIERING.get("reasoning_tier", "pro")
SPEC_DIR = f"specs/active/{spec_id}"

verdict_schema = {
    "type": "object",
    "required": ["verdict", "blockers", "majors", "report_path"],
    "properties": {
        "verdict": {"type": "string", "enum": ["APPROVED", "REJECTED"]},
        "blockers": {"type": "array", "items": {"type": "string"}},
        "majors": {"type": "array", "items": {"type": "string"}},
        "report_path": {"type": "string"},
    },
}
work_schema = {
    "type": "object",
    "required": ["status", "files_modified", "evidence_summary"],
    "properties": {
        "status": {"type": "string", "enum": ["DONE", "BLOCKED", "FAILED"]},
        "files_modified": {"type": "array", "items": {"type": "string"}},
        "evidence_summary": {"type": "string"},
    },
}


def run_fsm(*argv):
    """Executa a CLI da FSM in-process e devolve o JSON impresso."""
    import contextlib
    import io

    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        code = fsm.main(["--root", str(workspace_root), *argv])
    out = buf.getvalue().strip()
    if code == 2:  # erro de uso/transição: nunca seguir em silêncio
        return code, {"error": err.getvalue().strip()}
    return code, (json.loads(out) if out else {})


async def critic(kind, extra):
    return await agent(
        prompt=(
            f"Atue como `governance-critic` (`{AGENT_FILE['governance-critic']}`). Tarefa: {kind}.\n"
            f"SPEC: `{SPEC_DIR}/SPEC.md` e `{SPEC_DIR}/plan.json`. Escreva o relatório em `{SPEC_DIR}/reviews/` "
            "e retorne o caminho relativo em `report_path`. Carregue skills sob demanda (checklists), "
            "`lgpd-privacy-compliance` somente se `lgpd: true`.\n"
            f"Contexto: {json.dumps(extra, ensure_ascii=False)}"
        ),
        schema=verdict_schema,
        role=f"governance-critic: {kind}",
        model=TIER.get("governance-critic", REVIEW_TIER),
    )


phase("0. Estado inicial")
code, status = run_fsm("status", "--spec-id", spec_id)
log(f"{spec_id}: status={status.get('spec_status')} modo={status.get('execution_mode')}")

# ---------------------------------------------------------------------------
# Planejamento (DRAFT -> IN_REVIEW -> veredito do critic)
# ---------------------------------------------------------------------------
if status.get("spec_status") == "DRAFT":
    phase("1. Compilação da SPEC (orchestrator-architect)")
    await agent(
        prompt=(
            f"Atue como `orchestrator-architect` (`{AGENT_FILE['orchestrator-architect']}`). Complete "
            f"`{SPEC_DIR}/plan.json` (contrato v2.2) e `{SPEC_DIR}/SPEC.md`, rode "
            f"`python .agents/workflows/spec_cli.py sync --spec-id {spec_id}` e "
            f"`python .agents/workflows/validate_plan.py {SPEC_DIR}/plan.json` até exit 0. "
            "Se houver lacuna bloqueante, use `data_task_orchestrator.py clarify` (1 rodada, até 5 perguntas) e pare."
        ),
        schema=work_schema,
        role="orchestrator-architect: compile",
        model=TIER.get("orchestrator-architect", REVIEW_TIER),
    )
    code, res = run_fsm("submit", "--spec-id", spec_id)
    log(f"submit -> {res.get('spec_status')} {res.get('errors', '')}")

code, status = run_fsm("status", "--spec-id", spec_id)
if status.get("spec_status") == "IN_REVIEW" and status.get("ceremony") == "standard":
    phase("2. Revisão adversarial do plano (governance-critic)")
    review = await critic("plan_review", {"rules": ".agents/rules/", "methodology": status.get("ceremony")})
    run_fsm("review", "--spec-id", spec_id, "--verdict", review["verdict"], "--report", review["report_path"])
    log(f"Veredito do plano: {review['verdict']}")

code, status = run_fsm("status", "--spec-id", spec_id)
if status.get("spec_status") in {"DRAFT", "IN_REVIEW"}:
    if not should_execute:
        phase("3. Aguardando aprovação humana do Spec Lock")
        log("execute=False: revise a SPEC e rode `data_task_orchestrator.py approve` para travar o plano.")
    else:
        # execute=True é a autorização humana explícita para o Spec Lock desta execução
        code, res = run_fsm("approve", "--spec-id", spec_id)
        log(f"approve (autorizado por execute=True) -> {res.get('spec_status')} {res.get('errors', '') or res.get('error', '')}")

# ---------------------------------------------------------------------------
# Loop de fases dirigido pela FSM
# ---------------------------------------------------------------------------
code, status = run_fsm("status", "--spec-id", spec_id)
if should_execute and status.get("spec_status") in {"LOCKED", "IN_PROGRESS"}:
    phase("4. Execução faseada")
    for iteration in range(max_iterations):
        code, res = run_fsm("next", "--spec-id", spec_id)
        if code == 2:
            phase("5. Escalonamento humano")
            log(f"Erro da FSM: {res.get('error')}")
            break
        action = res.get("action_required")
        log(f"[{iteration}] {res.get('current_phase')}:{res.get('phase_state')} -> {action and action.get('kind')}")
        if not action or action.get("kind") == "terminal":
            if res.get("spec_status") == "COMPLETED":
                break
            continue
        kind = action["kind"]
        if kind == "scaffold_tests":
            await agent(
                prompt=(
                    f"Atue como `governance-critic` com a skill `bdd-test-scaffolding`. Materialize os cenários "
                    f"accepted em `{action['detail']['dir']}/` (apenas este diretório): "
                    f"{json.dumps(action['detail']['missing'])}."
                ),
                schema=work_schema,
                role="governance-critic: scaffold",
                model=TIER.get("governance-critic", REVIEW_TIER),
            )
        elif kind in {"dispatch_tasks", "phase_failed"}:
            plan = ctx.plan()
            tasks = {t["id"]: t for ph in plan["phases"] for t in ph["tasks"]}
            if kind == "dispatch_tasks":
                items = [i for i in action["detail"] if i.get("ready", True)]
            else:
                # Falha de validação da fase: cada dono de tarefa da fase corrente recebe o diagnóstico
                current = next(ph for ph in plan["phases"] if ph["phase_id"] == res.get("current_phase"))
                items = [{"task": t["id"], "failure": action["detail"]} for t in current["tasks"]]

            async def run_task(item, tasks=tasks):
                task = tasks[item["task"]]
                owner = task["owner_agent"]
                failure = item.get("failure")
                return await agent(
                    prompt=(
                        f"Atue como `{owner}` (`{AGENT_FILE.get(owner, '')}`). Respeite seu write_scope e NUNCA "
                        "altere `tests/specs/*/phase_*/`. Conclua a tarefa até seu `verification_cmd` retornar 0.\n"
                        + (f"--- FALHA DA VALIDAÇÃO DA FASE ---\n{json.dumps(failure, ensure_ascii=False)}\n"
                           if failure else "")
                        + f"--- TAREFA ---\n{json.dumps(task, ensure_ascii=False, indent=2)}"
                    ),
                    schema=work_schema,
                    role=f"{owner}: {item['task']}",
                    model=TIER.get(owner, DEFAULT_TIER),
                )

            await pipeline(items, run_task)
        elif kind == "phase_review":
            review = await critic("phase_review", action)
            pid = res.get("current_phase")
            run_fsm("review", "--spec-id", spec_id, "--phase", pid, "--verdict", review["verdict"],
                    "--report", review["report_path"])
        elif kind == "final_audit":
            review = await critic("final_audit", action)
            run_fsm("review", "--spec-id", spec_id, "--final", "--verdict", review["verdict"],
                    "--report", review["report_path"])
        else:
            phase("5. Escalonamento humano")
            log(f"Ação humana necessária ({kind}): {json.dumps(action.get('detail'), ensure_ascii=False)[:400]}")
            break

code, final_status = run_fsm("status", "--spec-id", spec_id)
print(json.dumps(final_status, ensure_ascii=False, indent=2))
