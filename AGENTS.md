# AnalyticsAgent v2.2 — Operador Agêntico Multi-Cloud de Dados (Regras Raiz P0)

Harness agêntico (Google Antigravity / Claude Code) para Engenharia de Dados, Ciência de Dados, Estatística e
Analytics em **Microsoft Fabric** e **AWS**. Código, queries, notebooks e modelos são artefatos compilados a partir de
**SPECs travadas** (`LOCKED`). Configuração central: `.agents/config.json`.

## 1. Regras Invioláveis (P0)
1. **Spec-First:** demanda não trivial nasce em `specs/active/<SPEC-ID>/` (`SPEC.md` + `plan.json`, schema v2.2). Sem `LOCKED`, nenhum executor escreve.
2. **Determinismo:** cálculos, agregações, validações de schema e decisões de transição são feitos por scripts (FSM, validadores), nunca "de cabeça" no LLM.
3. **Segurança sempre ativa:** zero segredos/credenciais; destrutivos bloqueados; no modo `auto`, produção, `git push` e destrutivos exigem HITL (`security_gate.py`). Nunca contorne um hook.
4. **Privacidade:** nunca imprima dados pessoais. Módulo LGPD formal é *opt-in* (`lgpd: true`).
5. **Rigor estatístico:** premissas fundamentadas (`KB-NNN`/literatura) e diagnósticos em código antes de modelar (RULE-01).
6. **Circuit Breaker:** revisão do plano máx. `2` ciclos; falhas por fase máx. `max_phase_retries` (padrão 2). Depois, escale ao humano.
7. **Idioma pt-BR:** todo agente responde, pergunta, relata e documenta em português do Brasil (SPECs, pareceres, mensagens entre agentes, comentários, docstrings). Código, comandos, caminhos e chaves ficam no original (`config.json → communication`).

## 2. Squad (7 agentes, Hub-and-Spoke, 1 nível, permissões disjuntas)
| Agente | Tier | Escreve em |
| :--- | :---: | :--- |
| `orchestrator-architect` | pro | `specs/` (exceto `reviews/`, `research_notes.md`) |
| `knowledge-researcher` | flash | `knowledge/`, `specs/active/*/research_notes.md` |
| `governance-critic` | pro | `tests/specs/*/phase_*/`, `specs/active/*/reviews/` (veto) |
| `data-engineer` | flash | `src/data_products/engineering/`, `contracts/`, `tests/unit/` |
| `data-scientist` | pro | `notebooks/`, `src/data_products/science/`, `outputs/`, `tests/unit/` |
| `analytics-bi-engineer` | flash | `src/data_products/analytics/`, `tests/unit/` |
| `mlops-engineer` | flash | `src/data_products/mlops/`, `ops/`, `.github/workflows/`, `tests/unit/` |

Executores **nunca** alteram `tests/specs/*/phase_*/` (trava SHA-256). Conhecimento especializado vive em *Skills* sob demanda.

## 3. Protocolo de Planejamento (5 etapas antes de código)
1. **Intake / Clarification Gate:** 5 campos obrigatórios; no máx. **1 rodada com até 5 perguntas**. Proibido inferir regra de negócio, fórmula de KPI ou base legal LGPD.
2. **Triagem booleana:** `fast-track` (1 fase `P1`, ≤ 2 tarefas, gate `auto`, sem revisão crítica) só se todos os requisitos forem verdadeiros e nenhum gatilho de `standard` (novo produto, Gold/KPI, ML, LGPD, multidomínio); com gatilho ativo, `validate_plan.py` rejeita o fast-track.
3. **Grounding** (`standard`): `knowledge-researcher` → `research_notes.md`.
4. **Compilação dupla + SSOT:** `SPEC.md` (humano) ⇄ `plan.json` (FSM) via `python .agents/workflows/spec_cli.py sync --spec-id <ID>` (direção pelo lado alterado desde o último sync; ambos alterados exigem `--from-spec`/`--from-plan`); o *Spec Lock* falha se `sync --check` divergir, se o Intake tiver placeholders ou, em `standard`, sem `research_notes.md`.
5. **Matriz de Proporcionalidade:** domínios da metodologia ativa (`dama-dmbok` padrão; `crisp-dm` alternativa) marcados `APPLICABLE`/`N/A`; todo `APPLICABLE` coberto em `phases[]`.

## 4. Execução Faseada (FSM `data_task_orchestrator.py`)
```
init → [clarify] → submit (DRAFT→IN_REVIEW) → review (governance-critic) → approve (LOCKED) → next …
Fase: PENDING → [TEST_SCAFFOLD] → EXECUTING → VALIDATING → GATE → [WAITING_HUMAN_APPROVAL] → COMPLETED
Fim:  FINAL_INTEGRITY_CHECK determinístico (LLM só em exceção) → COMPLETED
```
- **Modos (mesmo contrato `phases[]`):** `stepped` (padrão) pausa para aprovação humana ao fim de **toda** fase; `auto` respeita o `gate_mode` de cada fase (`auto` | `human_checkpoint`). Fast-track (fase única) segue o gate declarado.
- **HITL determinístico:** `approve`, `revise`, `abort` e `--human-override` são atos humanos (o `security_gate.py` pede confirmação); `review` é exclusivo do `governance-critic` e exige `--report` em `reviews/`. O veredito vale só para o plano revisado. `status` e `state.json` são exclusivos da FSM.
- **Cenários de teste opcionais:** propostos como `suggested`; só `accepted` viram testes em `tests/specs/<SPEC-ID>/phase_<pid>/`, escritos pelo `governance-critic` e travados por SHA-256. Fases sem cenários usam só `base_checks`. No `auto`, sugestões não aceitas são ignoradas.
- Tarefa concluída = `verification_cmd` com exit 0 (allowlist `uv run`/`python`/`pytest`/`ruff`, `shell=False`).

## 5. Entregáveis DS/Analytics
- **Padrão `.ipynb`:** `notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb` com seções Contexto + `KB-NNN`, Diagnóstico, Modelagem/Análise, Validação/Gráficos, Conclusões; exporta `outputs/<SPEC-ID>/<Pn>_metrics.json`; aprovado por `verify_notebook.py --fresh-kernel --timeout 300` (`ANALYTICS_TEST_MODE=1`) + `check_leakage.py`.
- **`.py` (escolha explícita):** `src/data_products/<area>/<slug>.py`, funções puras tipadas, entrypoint determinístico.

## 6. LGPD (opt-in)
`lgpd: true` exige `standard` (fast-track é rejeitado; `init --lgpd` já cria `standard`), carrega `lgpd-privacy-compliance`, exige base legal e mascaramento, ativa `validate_odcs.py --check-pii` e o veto de privacidade. Fase com `handles_personal_data: true` precisa de `gate_mode: human_checkpoint` **ou** `scan_pii_outputs.py` em `base_checks`.

## 7. Padrões Organizacionais (overlay opcional)
O projeto é agnóstico de organização. Padrões de uma organização são aplicados **por cima** dos do projeto via overlay
(`$ANALYTICS_ORG_DIR`, `.agents/org/` ou `<plugin>/org/`): `config.json` (+ `enforce`), `policy.json`, `rules/*.md`.
O overlay pode endurecer, nunca afrouxar o piso de segurança do projeto. Sem overlay, valem só os padrões do projeto.
Se o bootstrap da sessão listar regras da organização, leia-as antes de planejar. Guia: `.agents/org.example/README.md`.

## 8. Curadoria e Contexto
- Lições recorrentes (≥ 3 ocorrências) → `python ops/curate_lessons.py` gera **propostas**; promoção a SKILL/RULE só via PR humano.
- `AGENTS.md` + `.agents/rules/*.md` (+ regras da organização) consolidados < 24 KB. Higiene: `python ops/check_repo_hygiene.py`.

## 9. Mapa do Harness
| Camada | Caminho |
| :--- | :--- |
| Configuração | `.agents/config.json` (metodologia, intake, triagem, modos, testes, LGPD, escopos) + overlay org. opcional |
| Regras | `.agents/rules/` (00 governança · 01 rigor estatístico · 02 MCP/TLS/runtime) |
| Agentes / Skills | `.agents/agents/` (7, plano) · `.agents/skills/` |
| Metodologias | `.agents/methodologies/<id>/` (`methodology.json`, `rules.md`, `spec-template.md`) |
| Workflows | `.agents/workflows/` (`data_task_orchestrator.py`, `spec_cli.py`, `validate_plan.py`, `phased_workflow.py`) |
| Hooks | `.agents/hooks.json` + `.agents/hooks/` (`security_gate.py`, telemetria, bootstrap, stop) |
| SPECs | `specs/active/<SPEC-ID>/`, `specs/schemas/plan.schema.json` |
| Nuvens | `clouds/azure-fabric/AGENTS.md`, `clouds/aws/AGENTS.md` |
| Claude Code | `.claude-plugin/` (plugin + marketplace), `agents/` (gerados por `.agents/claude-code/build_agents.py`), `.agents/claude-code/hooks.json`, skill `run-spec` |
