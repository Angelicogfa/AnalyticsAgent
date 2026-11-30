# RULE-00: Governança Central, Segurança e Ciclo Faseado (P0 — Obrigatório)

- **Classificação:** `P0 — MANDATORY`
- **Auditoria:** `governance-critic` + hooks determinísticos (`.agents/hooks/security_gate.py`)

## 1. Ciclo Governado (FSM `phases[]`)
- Demanda não trivial → `specs/active/<SPEC-ID>/SPEC.md` + `plan.json` (schema `specs/schemas/plan.schema.json` v2.2).
- Status do plano: `DRAFT → IN_REVIEW → LOCKED → IN_PROGRESS → COMPLETED` (ou `ABORTED`). Nenhum executor escreve antes de `LOCKED`.
- *Spec Lock* exige `validate_plan.py` e `spec_cli.py sync --check` com exit 0, Intake preenchido e, em `standard`, `research_notes.md` e veredito `APPROVED` do `governance-critic` sobre o plano atual (fingerprint).
- Atos humanos (`approve`, `revise`, `abort`, `--human-override`) pedem confirmação no hook; `review` exige `--report` do critic. `status`, `state.json` e `budget.json` são exclusivos da FSM/hooks.
- `stepped`: aprovação humana ao fim de toda fase; `auto`: vale o `gate_mode` da fase.
- Cada fase: `PHASE_PENDING → [PHASE_TEST_SCAFFOLD] → PHASE_EXECUTING → PHASE_VALIDATING → PHASE_GATE → PHASE_COMPLETED`.
- *Circuit Breaker* localizado: `max_phase_retries` (padrão 2) por fase; fases anteriores permanecem intactas.
- Consultas conceituais ou inspeções somente leitura não exigem SPEC, mas seguem as regras de segurança abaixo.

## 2. Fronteiras de Permissão
- `orchestrator-architect` escreve só em `specs/` (exceto `reviews/` e `research_notes.md`).
- `governance-critic` escreve só em `tests/specs/*/phase_*/` e `specs/active/*/reviews/`.
- Executores (`data-engineer`, `data-scientist`, `analytics-bi-engineer`, `mlops-engineer`) **nunca** alteram `tests/specs/*/phase_*/`; a FSM confere o SHA-256 desses testes antes de validar a fase.

## 3. Segurança (sempre ativa, independente de modo)
- Zero segredos, tokens, chaves ou connection strings em código, logs, prompts ou commits.
- Comandos destrutivos (DROP, `rm` recursivo em buckets, `terraform destroy`, delete de recursos) bloqueados ou sujeitos a confirmação humana.
- Modo `auto`: escrita em produção, `git push` e operações destrutivas exigem HITL (`execution.auto_mode_boundaries`).
- Bloqueio de hook = violação real: revise a SPEC ou peça aprovação humana; nunca reformule o comando para escapar do regex.

## 4. Privacidade
- Nunca imprima registros com dados pessoais em `stdout`, outputs de notebook, Markdown ou mensagens entre agentes (sempre ativo).
- Módulo LGPD formal (*opt-in*, `lgpd: true`): base legal, minimização/mascaramento, `--check-pii`, `scan_pii_outputs.py` e veto de privacidade do `governance-critic`.

## 5. Padrões Organizacionais
- Regras e políticas deste projeto são neutras de organização. Padrões de uma organização entram apenas pelo overlay
  (`.agents/lib/org_overlay.py`) e prevalecem sobre os do projeto, exceto onde afrouxariam o piso de segurança.

## 6. Rastreabilidade
- Referencie o `SPEC-ID` em commits, módulos, contratos, experimentos e relatórios. Telemetria em `ops/telemetry/events.jsonl`.
- Cálculos estatísticos, agregações e validações sempre por scripts determinísticos, nunca "de cabeça" no LLM.
