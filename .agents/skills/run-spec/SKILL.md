---
name: run-spec
description: >-
  Claude Code: conduz o ciclo faseado de uma SPEC v2.2 (compilação, revisão do governance-critic, Spec Lock humano e
  loop de fases) despachando os subagentes do plugin analytics-agent conforme a FSM data_task_orchestrator.py.
  Equivalente ao run_workflow(phased_workflow.py) do Antigravity. Use com um SPEC-ID (ex.: SPEC-2026-002).
argument-hint: "<SPEC-ID> [execute]"
---

# Skill: Run SPEC (Claude Code — hub de despacho)

No Claude Code, a **sessão principal é o hub** do Hub-and-Spoke: ela lê a FSM e despacha os subagentes
`analytics-agent:<papel>` com a ferramenta Agent. Subagentes não despacham outros subagentes. **Toda transição de
estado é da FSM**; você nunca edita `state.json`, `budget.json` nem `*.sync.json`, e nunca decide transições "de cabeça".

Argumentos: `$ARGUMENTS` → `<SPEC-ID>` e, opcionalmente, `execute`. Sem `execute`, pare no Spec Lock.

## Comandos (a partir da raiz do workspace)
```bash
FSM="${CLAUDE_PLUGIN_ROOT}/.agents/workflows/data_task_orchestrator.py"
python3 "$FSM" status --spec-id <ID>        # sempre leia o JSON antes de agir
python3 "$FSM" next   --spec-id <ID>        # devolve action_required.kind
```
O `${CLAUDE_PLUGIN_ROOT}` acima já vem resolvido para o caminho absoluto do plugin. Exit 2 = erro de uso/transição: pare e reporte.

Converse com o humano sempre em **português do Brasil (pt-BR)**: perguntas do Clarification Gate, pedidos de
aprovação, resumos de fase e escalonamentos.

## Roteiro
1. **Estado inicial:** `status`. Se a SPEC não existir, peça ao humano o título e rode `init --spec-id <ID> --title "..."`.
2. **`DRAFT` → compilação:** despache `analytics-agent:orchestrator-architect` para completar `plan.json` e `SPEC.md`,
   rodar `spec_cli.py sync` e `validate_plan.py` até exit 0 (Clarification Gate: no máx. 1 rodada com até 5 perguntas —
   se houver lacuna bloqueante, repasse as perguntas ao humano e pare). Em `standard`, antes disso, despache
   `analytics-agent:knowledge-researcher` para o `research_notes.md`. Depois rode `submit`.
3. **`IN_REVIEW` (standard) → revisão:** despache `analytics-agent:governance-critic` para escrever o parecer em
   `specs/active/<ID>/reviews/` **e registrar ele mesmo** o veredito com
   `review --spec-id <ID> --verdict <APPROVED|REJECTED> --report <caminho>` (o comando é exclusivo da identidade do critic;
   vindo da sessão principal, o `security_gate` pede confirmação humana). `REJECTED` → volte ao passo 2 (máx. 2 ciclos;
   depois escale ao humano).
4. **Spec Lock:** sem `execute`, pare e peça ao humano revisar a SPEC. Com `execute`, rode `approve`; o `security_gate`
   abre o prompt de permissão — é o ato humano, nunca tente contorná-lo.
5. **Loop de fases** (`next` até `COMPLETED`), por `action_required.kind`:
   | kind | Ação |
   | :--- | :--- |
   | `scaffold_tests` | `analytics-agent:governance-critic` + skill `bdd-test-scaffolding`, só no `detail.dir`. |
   | `dispatch_tasks` | Para cada item `ready`, despache o `owner_agent` da tarefa (`analytics-agent:<owner>`) com o JSON da tarefa; tarefas independentes podem ir em paralelo (várias chamadas Agent na mesma mensagem). Concluída = `verification_cmd` com exit 0. |
   | `phase_failed` | Redespache os donos das tarefas da fase com o diagnóstico (`detail`). Respeite `max_phase_retries`. |
   | `phase_review` / `final_audit` | `analytics-agent:governance-critic` revisa e registra `review --phase <pid>` / `review --final`. |
   | `phase_approval` | Gate humano da fase (`WAITING_HUMAN_APPROVAL`; sempre no modo `stepped`): mostre o resumo da fase e peça ao humano para aprovar (`approve`). |
   | `terminal` | Sem ação pendente: se `spec_status` for `COMPLETED`, encerre. |
   | `circuit_breaker`, `lock_required`, `plan_tampered`, `status_tampered`, `final_audit_rejected`, `final_integrity_failed`, `answer_questions` ou outro | Escalonamento humano: pare e mostre o `detail` (ex.: `revise --reopen <fases>` é decisão humana). |
6. **Fim:** `status` e um resumo curto (fases, evidências, pendências).

## Prompt de despacho (modelo)
Escreva o prompt em **português do Brasil** e exija a resposta em pt-BR. Inclua sempre: papel, SPEC-ID, caminhos `specs/active/<ID>/SPEC.md` e `plan.json`, a tarefa em JSON, "respeite seu
write_scope e NUNCA altere `tests/specs/*/phase_*/`", e peça retorno com `status` (DONE|BLOCKED|FAILED),
`files_modified` e `evidence_summary`.

## Modelos
O modelo e o esforço de cada subagente vêm do frontmatter gerado (`config.json → model_tiering.providers.anthropic`):
planejamento/crítica/ciência de dados em `opus`, executores e pesquisa em `sonnet`. **Escalonamento** (circuit breaker
atingido): só com decisão humana, redespache a mesma tarefa passando `model: fable` na ferramenta Agent.
