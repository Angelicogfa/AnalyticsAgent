# AnalyticsAgent v2.2 — Template Aberto (MIT) de Repositório Agêntico Multi-Cloud para Produtos de Dados

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

Harness agêntico para **Google Antigravity** e **Claude Code** (plugin instalável, sem clonar o repositório), estruturado como repositório
template para **Produtos de Dados** (Python `src`-layout + `uv`, Cookiecutter Data Science v2, ODCS v3.x e Power BI
`.pbip`/TMDL/PBIR) em **Microsoft Fabric** e **AWS**.

O que mudou da v1 para a v2.2 está em [`CHANGELOG.md`](./CHANGELOG.md). A análise dos pressupostos da migração está em
[`docs/migration/v2.2-analise-e-ajustes.md`](./docs/migration/v2.2-analise-e-ajustes.md).

---

## 1. Arquitetura

- **7 agentes** em topologia Hub-and-Spoke de 1 nível, com **escopos de escrita disjuntos**: quem planeja (`specs/`), quem testa (`tests/specs/*/phase_*/`) e quem executa (`src/`, `notebooks/`, `contracts/`).
- **Planejamento faseado com SSOT:** `SPEC.md` (revisão humana) ⇄ `plan.json` (contrato executável), sincronizados por `spec_cli.py sync`.
- **FSM determinística** (`data_task_orchestrator.py`) com um único loop sobre `phases[]`. `fast-track` é só uma SPEC de fase única.
- **Metodologia pluggable:** DAMA-DMBOK2 (padrão) ou CRISP-DM, sem alterar agentes.
- **LGPD opt-in**, com trava determinística para a combinação `auto` + `lgpd: true`.
- **Entregáveis DS/Analytics** em `.ipynb` por padrão (ou `.py` por escolha), verificados em kernel limpo.

```mermaid
flowchart TD
    U["Demanda"] --> IN["1. Intake / Clarification Gate\n(máx. 1 rodada, 5 perguntas)"]
    IN --> TR{"2. Triagem booleana"}
    TR -- "fast-track" --> CMP
    TR -- "standard" --> KR["3. knowledge-researcher\nresearch_notes.md (KB-NNN)"]
    KR --> CMP["4. orchestrator-architect\nSPEC.md + plan.json\nspec_cli.py sync"]
    CMP --> VAL["validate_plan.py + sync --check"]
    VAL --> GC{"governance-critic\n(standard)"}
    GC -- "REJECTED (≤ 2 ciclos)" --> CMP
    GC -- "APPROVED" --> LOCK["Spec Lock (approve)"]
    VAL -- "fast-track" --> LOCK
    LOCK --> LOOP["Loop de fases P1..PN"]
    LOOP --> SC["PHASE_TEST_SCAFFOLD\n(cenários accepted → tests/specs/<ID>/phase_pN/ + SHA-256)"]
    SC --> EX["PHASE_EXECUTING\n(verification_cmd = 0)"]
    EX --> PV["PHASE_VALIDATING\nhash + base_checks + pytest + regressão"]
    PV -- "falha ≤ retries" --> EX
    PV -- "falha > retries" --> CB["Circuit Breaker localizado"]
    PV --> PG{"PHASE_GATE\ncritic? gate_mode?"}
    PG -- "human_checkpoint" --> HU["WAITING_HUMAN_APPROVAL"]
    PG -- "auto" --> NX["Próxima fase"]
    HU --> NX
    NX --> FIN["FINAL_INTEGRITY_CHECK determinístico\n(LLM só em exceção)"]
```

---

## 2. Squad (7 agentes)

| Agente | Tier | Responsabilidade | Escreve em |
| :--- | :---: | :--- | :--- |
| `orchestrator-architect` | `pro` | Intake, triagem, compilação `SPEC.md` + `plan.json`, cenários sugeridos, SSOT | `specs/` (exceto `reviews/`, `research_notes.md`) |
| `knowledge-researcher` | `flash` | Base interna FTS5 (`KB-NNN`), literatura, premissas, linhagem | `knowledge/`, `research_notes.md` |
| `governance-critic` | `pro` | Red Team, veto, testes de cenários `accepted`, auditoria metodológica/ODCS/LGPD | `tests/specs/*/phase_*/`, `specs/active/*/reviews/` |
| `data-engineer` | `flash` | Ingestão, ODCS v3, Medallion, dados mestres | `src/data_products/engineering/`, `contracts/`, `tests/unit/` |
| `data-scientist` | `pro` | EDA, features sem leakage, modelagem, OOT/calibração | `notebooks/`, `src/data_products/science/`, `outputs/`, `tests/unit/` |
| `analytics-bi-engineer` | `flash` | Star Schema, `.pbip`/TMDL/PBIR, DAX/VertiPaq, reconciliação de KPIs | `src/data_products/analytics/`, `tests/unit/` |
| `mlops-engineer` | `flash` | Serving, registry, CI/CD, drift, runtime MCP | `src/data_products/mlops/`, `ops/`, `.github/workflows/`, `tests/unit/` |

Os escopos são declarados no frontmatter de cada agente e em `.agents/config.json → agents.write_scopes`. O
`security_gate.py` aplica esses escopos quando a identidade do agente é informada (`ANALYTICS_AGENT_ROLE` ou `agentName`
no payload). A garantia de que um executor não altera testes vem da trava SHA-256 em `PHASE_VALIDATING`, que vale sempre.

---

## 3. Estrutura de Diretórios

```text
AnalyticsAgent/
├── AGENTS.md                         # Regras raiz P0 (AGENTS.md + rules consolidados < 24 KB)
├── CLAUDE.md                         # Claude Code: importa AGENTS.md + .agents/rules/
├── .claude-plugin/                   # Claude Code: plugin.json + marketplace.json (analytics-agent, analytics-agent-mcp)
├── agents/                           # Claude Code: 7 subagentes GERADOS de .agents/agents/ (modelo/effort Anthropic)
├── CHANGELOG.md                      # Histórico de versões (v1 → v2.2)
├── docs/migration/                   # Análise de pressupostos e ajustes da migração
├── .agents/
│   ├── config.json                   # Configuração central v2.2 (agnóstica de organização)
│   ├── lib/org_overlay.py            # Aplica padrões organizacionais opcionais sobre os do projeto
│   ├── org.example/                  # Exemplo de overlay organizacional (não carregado)
│   ├── agents.json + agents/         # 7 agentes (pasta plana)
│   ├── methodologies/                # dama-dmbok (padrão), crisp-dm, README (contrato de extensão)
│   ├── rules/                        # 00-core-governance · 01-statistical-and-data-rigor · 02-mcp-auth-and-tls-runtime
│   ├── skills/                       # Skills sob demanda (inclui lgpd-privacy-compliance, bdd-test-scaffolding…)
│   ├── hooks.json + hooks/           # security_gate.py, telemetry_logger.py, session_bootstrap.py, stop_gate.py
│   ├── claude-code/                  # hooks.json do Claude Code + build_agents.py (gerador dos subagentes)
│   ├── lib/runtime_adapter.py        # Normaliza payloads Antigravity ⇄ Claude Code para os mesmos hooks
│   ├── workflows/                    # data_task_orchestrator.py (FSM), spec_cli.py (SSOT), validate_plan.py,
│   │                                 # phased_workflow.py (run_workflow), workflow.json
│   └── plugins/multicloud-mcp-connectors/
├── specs/
│   ├── schemas/plan.schema.json      # Contrato unificado phases[] v2.2
│   ├── active/<SPEC-ID>/             # SPEC.md, plan.json, state.json, research_notes.md, reviews/
│   ├── internal/                     # SPECs históricas de referência das Earned Rules
│   └── templates/ · archive/
├── notebooks/<SPEC-ID>/              # Entregáveis .ipynb (padrão DS/Analytics)
├── outputs/<SPEC-ID>/                # Contratos <Pn>_metrics.json
├── src/data_products/                # engineering · science · analytics · mlops · common · harness
├── contracts/                        # ODCS v3.x
├── knowledge/                        # Base interna (PDFs destilados + índice FTS5)
├── ops/                              # policy.json, telemetria, check_repo_hygiene.py, curate_lessons.py
└── tests/                            # Suíte pytest + tests/specs/<SPEC-ID>/phase_<pid>/ (cenários accepted) + evals/golden_specs/
```

---

## 4. Quick Start

### Claude Code — Plugin (sem clonar o repositório)
Este repositório é também um **marketplace de plugins do Claude Code**. Em qualquer projeto novo:
```bash
claude plugin marketplace add Angelicogfa/AnalyticsAgent        # uma vez por máquina (ou /plugin marketplace add …)
claude plugin install analytics-agent@analyticsagent             # harness: 7 subagentes, skills, FSM e hooks
claude plugin install analytics-agent-mcp@analyticsagent         # opcional: MCPs Fabric, AWS e Power BI
```
Dentro do projeto, na sessão do Claude Code:
1. `/analytics-agent:project-warmup` — cria `specs/`, `contracts/`, `knowledge/`, `src/data_products/` e `tests/` (sem copiar `.agents/`).
2. Descreva a demanda; o Intake/Triagem segue as regras P0 injetadas pelo hook `SessionStart`.
3. `/analytics-agent:run-spec SPEC-2026-002` — conduz compilação → revisão crítica → Spec Lock (humano) → fases, despachando
   os subagentes `analytics-agent:<papel>` conforme a FSM. Acrescente `execute` para seguir após o Spec Lock.

Atualização: `claude plugin marketplace update analyticsagent && claude plugin update analytics-agent@analyticsagent`.
Para padronizar num repositório de equipe, versione em `.claude/settings.json`:
```json
{
  "extraKnownMarketplaces": { "analyticsagent": { "source": { "source": "github", "repo": "Angelicogfa/AnalyticsAgent" } } },
  "enabledPlugins": { "analytics-agent@analyticsagent": true }
}
```
(Cada pessoa ainda confirma a instalação uma vez por clone.)
No próprio clone deste template, rode `claude --plugin-dir .` (o `CLAUDE.md` importa o `AGENTS.md` e as regras).

**Modelos por agente** (`config.json → model_tiering.providers.anthropic`, aliases que acompanham a versão mais recente):

| Agente | Tier | Claude Code | Effort |
| :--- | :---: | :---: | :---: |
| `orchestrator-architect`, `governance-critic`, `data-scientist` | `pro` | `opus` | `high` |
| `knowledge-researcher`, `data-engineer`, `analytics-bi-engineer`, `mlops-engineer` | `flash` | `sonnet` | `medium` |
| Escalonamento após circuit breaker (decisão humana) | — | `fable` | `high` |

Para mudar, edite o tier ou `agent_overrides` e regenere: `python .agents/claude-code/build_agents.py`
(a CI falha se `agents/` divergir). Detalhes em [`docs/migration/v2.3-claude-code.md`](./docs/migration/v2.3-claude-code.md).

### Modo A — Plugin Global do Antigravity (sem copiar `.agents/` para cada projeto)
```bash
uvx --python 3.12 --from git+https://github.com/Angelicogfa/AnalyticsAgent analytics-agent-warmup install
uvx --python 3.12 --from git+https://github.com/Angelicogfa/AnalyticsAgent analytics-agent-warmup init-workspace --workspace .
uvx --python 3.12 --from git+https://github.com/Angelicogfa/AnalyticsAgent analytics-agent-warmup status
```
O plugin empacota agentes, skills, hooks, `config.json`, metodologias, schema e workflows. Os hooks usam a política do
projeto (`ops/governance/policy.json`) quando ela existe e, se não existir, a política empacotada.

### Modo B — Repositório template
```bash
uv sync --group dev --python 3.12
uv run pytest
uv run python ops/check_repo_hygiene.py
```

### Ciclo de uma demanda
```bash
O=.agents/workflows/data_task_orchestrator.py
python $O init --spec-id SPEC-2026-002 --title "Previsão de demanda por SKU"   # SPEC.md + plan.json + state.json
# orchestrator-architect preenche plan.json/SPEC.md e sincroniza:
python .agents/workflows/spec_cli.py sync --spec-id SPEC-2026-002
python .agents/workflows/validate_plan.py specs/active/SPEC-2026-002/plan.json
python $O accept-scenarios --spec-id SPEC-2026-002 --ids TS-P1-01               # opcional
python $O submit  --spec-id SPEC-2026-002                                       # DRAFT -> IN_REVIEW
python $O review  --spec-id SPEC-2026-002 --verdict APPROVED \
                  --report specs/active/SPEC-2026-002/reviews/plan_review.md    # governance-critic (parecer obrigatório)
python $O approve --spec-id SPEC-2026-002                                       # Spec Lock (ato humano)
python $O next    --spec-id SPEC-2026-002                                       # repita; em stepped, `approve` a cada fase
python $O status  --spec-id SPEC-2026-002
```
No Antigravity, o roteiro com agentes é
`run_workflow(ScriptPath=".agents/workflows/phased_workflow.py", Args={"spec_id": "SPEC-2026-002", "execute": false})`.
Com `execute=false`, ele para no Spec Lock, que depende de aprovação humana; `execute=true` é a autorização humana
explícita para o lock daquela execução.

Regras de transição que a FSM aplica deterministicamente:
- **Spec Lock:** `validate_plan.py` e `sync --check` verdes, Intake sem placeholders, `research_notes.md` (em `standard`),
  Seção 8 preenchida (com LGPD) e veredito do `governance-critic` emitido **sobre o plano atual** (fingerprint).
- **Atos humanos:** `approve`, `revise [--reopen P2]`, `abort` e `submit --human-override` pedem confirmação no `security_gate.py`.
- **Status:** exclusivo da FSM; `sync --from-spec` rejeita mudança de status e divergência `state.json` × `plan.json` bloqueia a execução.
- **Auditoria final rejeitada:** `revise --reopen <fases>` reabre as fases e um novo Spec Lock retoma a execução.

Um exemplo completo está em [`specs/active/SPEC-2026-001/`](./specs/active/SPEC-2026-001/). As SPECs de referência
para regressão ficam em [`tests/evals/golden_specs/`](./tests/evals/golden_specs/).

---

## 5. Chaves de Configuração

Precedência: **frontmatter da SPEC** → **override por fase em `plan.json`** → **overlay organizacional (opcional)** →
**`.agents/config.json`** → fallback interno (`dama-dmbok`, `stepped`, `standard`, `notebook`, `lgpd: false`). Itens
`enforce` do overlay e o piso de segurança do projeto não podem ser contrariados pela SPEC. Se algum gatilho de `standard`
estiver ativo, `validate_plan.py` **rejeita** `fast-track` (erro R5); só `init --lgpd` ajusta `ceremony` automaticamente.

| Quero… | Como |
| :--- | :--- |
| Trocar a metodologia | `methodology: crisp-dm` no frontmatter (ou `methodology.active` no `config.json`). Para criar um perfil novo, veja `.agents/methodologies/README.md` |
| Pausar para aprovação humana a cada fase | `execution_mode: stepped` (padrão): o gate efetivo de toda fase é `human_checkpoint` |
| Rodar sem pausas entre fases | `execution_mode: auto` + `gate_mode: auto` nas fases. Produção, `git push`, operações destrutivas e o orçamento de tool calls (`budget.json`, zerado a cada Spec Lock) continuam exigindo HITL |
| Ativar LGPD | `lgpd: true` (exige `standard`, Seção 8 preenchida, `--check-pii`; no `auto`, `scan_pii_outputs.py`/`human_checkpoint` nas fases com dados pessoais) |
| Entregar em Python | `deliverable_format: python` (SPEC) ou `deliverable_format` por fase/tarefa |
| Promover todas as sugestões no `auto` | `testing.auto_mode_suggestion_policy: "promote_all"` |

---

### Padrões organizacionais (agnóstico por padrão)
Políticas e processos do projeto não pressupõem nenhuma organização. Quando houver padrões organizacionais, declare-os
em um overlay e eles serão aplicados por cima dos do projeto:

```bash
export ANALYTICS_ORG_DIR=/caminho/overlay-da-organizacao      # ou .agents/org/ no workspace
analytics-agent-warmup install --org-dir /caminho/overlay-da-organizacao   # Plugin Global
```

| Arquivo do overlay | Aplicação |
| :--- | :--- |
| `config.json` | Mesclado sobre `.agents/config.json`; bloco `enforce` (LGPD obrigatório, metodologia, revisão crítica em todas as fases, checks obrigatórios) validado por `validate_plan.py` |
| `policy.json` | Mesclado sobre `ops/governance/policy.json` (somente aditivo para listas de bloqueio) |
| `rules/*.md` | Consolidadas após as regras do projeto (orçamento de 24 KB) |

O overlay **endurece, mas nunca afrouxa** o piso de segurança do projeto (allowlists só podem ser restringidas) (HITL do `auto`, trava de testes, Clarification
Gate, veto de PII, regras `deny`). Exemplo completo: [`.agents/org.example/`](./.agents/org.example/).

---

## 6. Entregáveis DS/Analytics: `.ipynb` (padrão) vs. `.py`

| | `notebook` (padrão) | `python` (escolha explícita) |
| :--- | :--- | :--- |
| Local | `notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb` | `src/data_products/<area>/<slug>.py` |
| Estrutura | Contexto + `KB-NNN`, Diagnóstico, Modelagem/Análise, Validação/Gráficos, Conclusões | Funções puras tipadas, entrypoint determinístico, docstrings `KB-NNN` |
| Verificação | `verify_notebook.py --fresh-kernel --timeout 300` (`ANALYTICS_TEST_MODE=1`) + `check_leakage.py` | `pytest` + `check_leakage.py` |
| Métricas | `outputs/<SPEC-ID>/<Pn>_metrics.json` (obrigatório) | `outputs/<SPEC-ID>/<Pn>_metrics.json` (quando aplicável) |

`check_leakage.py` lê notebooks com `json` (stdlib). Antes do `ast.parse()`, ele ignora células `%%sql`/`%%bash`/… e
substitui `%magic`/`!shell` por comentários. A contagem de linhas é preservada, então cada achado vem com
`cell_index`/`cell_line`.

---

## 7. Validação Determinística

| Ferramenta | Função |
| :--- | :--- |
| `validate_plan.py` | Schema, Kahn, conflito de `artifacts_out`, domínios dinâmicos, triagem, cenários, `.ipynb`/`.py`, `auto` + LGPD, allowlist de comandos |
| `spec_cli.py sync --check` | Zero divergência `SPEC.md` ⇄ `plan.json` (pré-requisito do Spec Lock) |
| `security_gate.py` | Segredos, destrutivos, TLS, MCP, fronteiras do `auto`, escopos de escrita |
| `verify_notebook.py` / `check_leakage.py` | Notebooks em kernel limpo / leakage em `.py` e `.ipynb` |
| `validate_odcs.py [--check-pii]` / `scan_pii_outputs.py` | Contratos ODCS / PII em saídas (LGPD) |
| `ops/check_repo_hygiene.py` | Zero referências órfãs, 7 agentes, orçamento de contexto |
| `ops/curate_lessons.py` | Propostas de SKILL/RULE por recorrência (≥ 3), aplicadas só via PR |

---

## 8. Compatibilidade de Sistema Operacional

| Componente | Linux | macOS | Windows |
| :--- | :---: | :---: | :---: |
| Hooks e workflows (stdlib, Python 3.11/3.12) | ✅ | ✅ | ✅ (Claude Code invoca `python3`: garanta o executável no PATH) |
| FSM / `spec_cli.py` / `validate_plan.py` | ✅ | ✅ | ✅ (comandos com `shell=False`; use `python`/`uv run`) |
| `verify_notebook.py` (`nbclient` + `ipykernel`) | ✅ | ✅ | ✅ (kernel `python3` registrado no venv) |
| MCPs Fabric/AWS/Power BI | ✅ | ✅ | ✅ (Power BI Desktop MCP somente no Windows) |

Python **3.11 ou 3.12** (RULE-02: o Python 3.13+ quebra o TLS atrás de proxy corporativo).

---

## 9. Licença e Contribuição
MIT ([`LICENSE`](./LICENSE)). Veja [`CONTRIBUTING.md`](./CONTRIBUTING.md) e [`SECURITY.md`](./SECURITY.md).
