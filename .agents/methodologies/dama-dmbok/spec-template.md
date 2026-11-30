---
spec_id: SPEC-YYYY-NNN
title: "<Título objetivo da demanda>"
status: DRAFT                       # DRAFT | IN_REVIEW | LOCKED | IN_PROGRESS | COMPLETED | ABORTED
methodology: dama-dmbok             # Padrão: dama-dmbok (substituível por: crisp-dm ou perfis em .agents/methodologies/)
execution_mode: stepped             # stepped (por etapas) | auto (automático com fronteiras de segurança)
ceremony: standard                  # standard | fast-track (validado pelas regras booleanas; fast-track = 1 fase P1)
deliverable_format: notebook        # Para DS/Analytics/Estatística/Preditivo: notebook (padrão .ipynb) | python (.py)
lgpd: false                         # false (padrão opt-out) | true (ativa módulo de privacidade, --check-pii e blindagem auto+lgpd)
owner: "<responsável humano>"
created_at: "YYYY-MM-DD"
---

# <SPEC-ID> — <Título da Demanda>

> **Instrução para o `orchestrator-architect`:** Crie esta SPEC com `python .agents/workflows/data_task_orchestrator.py init --spec-id <SPEC-ID> --title "..."`. Preencha este documento em conjunto com `specs/active/<SPEC-ID>/plan.json` (schema v2.2). Este arquivo é a interface de revisão humana; `plan.json` é o contrato executável pela FSM. Antes do *Spec Lock*, execute obrigatoriamente `python .agents/workflows/spec_cli.py sync --spec-id <SPEC-ID>` para garantir sincronia (SSOT) entre ambos.

---

## 1. Intake, Escopo e *Clarification Gate*

### 1.1. Campos Obrigatórios de Entrada
- **Objetivo mensurável:** `<O que define sucesso técnico e de negócio desta entrega>`
- **Fonte e destino dos dados:** `<Origens: tabelas/arquivos/lakehouses -> Destinos: camadas/modelos/artefatos>`
- **Granularidade esperada:** `<Chave primária, nível de agregação e grão temporal>`
- **Ambiente alvo:** `<local | fabric | aws | powerbi>`
- **Restrições operacionais e de privacidade:** `execution_mode: <stepped|auto>` | `lgpd: <false|true>` | `deliverable_format (DS/Analytics): <notebook|python>`

### 1.2. Escopo
- **Dentro do escopo (In-Scope):**
  - `<Item 1>`
  - `<Item 2>`
- **Fora do escopo (Out-of-Scope):**
  - `<Item explicitamente excluído para evitar scope creep>`

### 1.3. Registro do *Clarification Gate*
> **Regra:** Máximo de **1 rodada** com até **5 perguntas objetivas** se houver lacunas bloqueantes. É proibido inferir silenciosamente regras de negócio, fórmulas de KPI ou base legal de privacidade. Para demandas de DS/Analytics/Estatística/Preditivo sem formato especificado pelo usuário, assumir automaticamente `notebook` (`.ipynb`) sem consumir pergunta.

- **Rodadas de esclarecimento executadas:** `0` ou `1`
- **Perguntas e respostas consolidadas (se aplicável):**
  1. `<Pergunta>` -> `<Resposta do usuário / padrão confirmado>`
- **Premissas explícitas acordadas:**
  - `<Premissa 1>`

---

## 2. Triagem Determinística (`standard` vs. `fast-track`)

> **Regra de validação (`validate_plan.py`):** Toda SPEC usa o contrato único `phases[]`. O modo `fast-track` é simplesmente uma SPEC de fase única (`P1`, `gate_mode: auto`, `require_critic_review: false`) e só é aceito se **todos** os critérios do Bloco A forem `true` e **nenhum** critério do Bloco B for `true`.

### Bloco A — Requisitos para `fast-track` (todos devem ser `true`)
- [ ] `modifies_existing_artifact_only`: Altera apenas artefato já existente? (`true` | `false`)
- [ ] `no_odcs_contract_breaking_change`: Sem quebra de contrato ODCS? (`true` | `false`)
- [ ] `no_new_ml_model_or_gold_table`: Não cria novo modelo estatístico/ML nem nova tabela Gold? (`true` | `false`)
- [ ] `lgpd_disabled`: Conformidade LGPD desativada (`lgpd: false`)? (`true` | `false`)
- [ ] `within_size_limit`: Exatamente 1 fase (`P1`) com no máximo 2 tarefas? (`true` | `false`)

### Bloco B — Gatilhos Obrigatórios de `standard` (qualquer `true` força `standard`)
- [ ] `creates_new_data_product`: Cria novo produto de dados ou pipeline? (`true` | `false`)
- [ ] `changes_gold_schema_or_kpi_formula`: Altera schema Gold ou fórmula de KPI? (`true` | `false`)
- [ ] `involves_statistical_modeling_or_ml`: Envolve modelagem estatística, analítica preditiva ou ML? (`true` | `false`)
- [ ] `lgpd_enabled`: Módulo LGPD ativado (`lgpd: true`)? (`true` | `false`)
- [ ] `crosses_multiple_domains`: Cruza múltiplos domínios ou agentes especialistas? (`true` | `false`)

- **Classificação final:** `<standard | fast-track>`
- **Justificativa (`rationale`):** `<Explicação objetiva em 1 a 2 frases>`

---

## 3. Grounding, Metadados e Referências (`knowledge-researcher`)

> *No modo `fast-track`, esta seção pode ser marcada como `N/A — Fast-Track`.*

- **Artefato de pesquisa:** `specs/active/<SPEC-ID>/research_notes.md`
- **Referências consultadas:**

| Referência (`KB-NNN` / Contrato / Doc) | Artefato / Fonte | Premissa ou Restrição Extraída |
| :--- | :--- | :--- |
| `<KB-001>` | `<arquivo ou nota interna>` | `<Restrição técnica, estatística ou de plataforma>` |
| `<ODCS-REF>` | `<contracts/exemplo.odcs.yaml>` | `<Schema/contrato vigente impactado>` |

---

## 4. Matriz de Proporcionalidade — Domínios Metodológicos (`dama-dmbok`)

> **Regra (`validate_plan.py`):** Os nomes da coluna `Domínio` são validados dinamicamente contra `domains[]` em `.agents/methodologies/dama-dmbok/methodology.json` e espelhados em `methodology_coverage` e `methodology_domains` no `plan.json`. Todo domínio `APPLICABLE` deve estar coberto em pelo menos uma fase/tarefa na Seção 6.

| Domínio (`methodology_domains`) | Status | Fase(s) / Agente(s) | Justificativa / Artefato Esperado |
| :--- | :--- | :--- | :--- |
| **Data Governance** | `APPLICABLE` | `Todas / governance-critic` | Aprovação de SPEC, gates por fase e conformidade metodológica |
| **Data Architecture** | `APPLICABLE` / `N/A` | `<P1 / orchestrator-architect>` | `<Fronteiras do fluxo e desenho de fases>` |
| **Data Modeling & Design** | `APPLICABLE` / `N/A` | `<P1 / data-engineer>` | `<Schema lógico/físico, Star Schema ou contrato ODCS v3>` |
| **Data Storage & Operations** | `APPLICABLE` / `N/A` | `<P1 / data-engineer>` | `<Pipelines Medallion, idempotência e armazenamento>` |
| **Data Security** | `APPLICABLE` / `N/A` | `<Todas / security_gate.py>` | `<Proteção de credenciais/destrutivos (+ LGPD se ativo)>` |
| **Data Integration & Interoperability** | `APPLICABLE` / `N/A` | `<P1 / data-engineer>` | `<Ingestão, conectores e contratos entre camadas>` |
| **Document & Content Management** | `APPLICABLE` / `N/A` | `<Pesquisa / knowledge-researcher>` | `<Documentação, research_notes.md e notebooks narrativos>` |
| **Reference & Master Data** | `APPLICABLE` / `N/A` | `<P1 / data-engineer>` | `<Tabelas de domínio, chaves mestras ou N/A>` |
| **Data Warehousing & BI** | `APPLICABLE` / `N/A` | `<P2 / analytics-bi-engineer>` | `<Camada Gold, modelo .pbip/TMDL e reconciliação de KPIs>` |
| **Metadata Management** | `APPLICABLE` / `N/A` | `<Pesquisa / knowledge-researcher>` | `<Linhagem, citações KB-NNN e catálogo>` |
| **Data Quality** | `APPLICABLE` / `N/A` | `<Todas / validadores CLI>` | `<validate_odcs, check_leakage, verify_notebook, pbip_precheck>` |

---

## 5. Convenção de Entregáveis Analíticos (`.ipynb` Padrão vs. `.py`)

> *Preencher quando a SPEC envolver Ciência de Dados, Analytics, Modelagem Estatística ou Preditiva. Caso contrário, marcar como `N/A — Demanda sem escopo DS/Analytics`.*

- **Formato selecionado:** `notebook` (padrão `.ipynb`) | `python` (escolha explícita do usuário `.py`)
- **Diretório padrão de saída:**
  - Se `notebook`: `notebooks/<SPEC-ID>/<phase_id>_<slug>.ipynb`
  - Se `python`: `src/data_products/<area>/<slug>.py`
- **Contrato de métricas para validação desacoplada:** `outputs/<SPEC-ID>/<phase_id>_metrics.json`
- **Requisitos determinísticos de validação:**
  - Se `.ipynb`: seções narrativas obrigatórias (Contexto + `KB-NNN`, Diagnóstico de Dados, Modelagem/Análise, Validação/Gráficos, Conclusões + exportação de `metrics.json`) e aprovação em kernel zerado via `verify_notebook.py --fresh-kernel --timeout 300` com `ANALYTICS_TEST_MODE=1` (seed fixa / amostra controlada).
  - Se `.py`: funções puras tipadas em `src/data_products/<area>/`, entrypoint determinístico, docstrings com `KB-NNN` e `exit code 0`.
  - Em ambos os formatos: análise de vazamento via `check_leakage.py` (com sanitização automática de *IPython magics* `%`, `%%` e `!` em notebooks).
  - Se houver fase posterior de produtização (`mlops-engineer`), a lógica estável será extraída para `src/serving/` (`src/data_products/mlops/*.py`), mantendo o `.ipynb` como artefato auditável.

---

## 6. Plano de Implementação Faseado (`phases[]` — `P1..PN`)

### 6.1. Mapa Geral de Fases (Stage-Gate)

| Fase | Nome | Especialista(s) | Formato Principal | `handles_personal_data` | `gate_mode` | Regressão Anterior | Checks Base (`base_checks`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1` | `<Nome da Fase 1>` | `<agente>` | `<notebook \| python \| sql_pipeline \| pbip_tmdl>` | `<false \| true>` | `<auto \| human_checkpoint>` | `false` | `<validate_odcs.py / verify_notebook.py>` |
| `P2` | `<Nome da Fase 2>` | `<agente>` | `<formato>` | `<false \| true>` | `<auto \| human_checkpoint>` | `<true \| false>` | `<comandos determinísticos>` |

> *Em `fast-track`, mantenha apenas a Fase `P1` com `gate_mode: auto` e `require_critic_review: false`. Quando `lgpd: true` e `handles_personal_data: true`, a fase exige `gate_mode: human_checkpoint` ou inclusão de `scan_pii_outputs.py` em `base_checks`.*

---

### 6.2. Detalhamento — Fase `P1`: `<Nome da Fase 1>`

- **Domínios metodológicos cobertos (`methodology_domains`):** `<Lista de domínios APPLICABLE>`
- **Formato de entregável da fase (`deliverable_format`):** `<notebook | python | sql_pipeline | pbip_tmdl | mixed>`
- **Manipula dados pessoais (`handles_personal_data`):** `<false | true>`
- **Portão de saída (`gate_mode`):** `<auto | human_checkpoint>`
- **Máximo de retentativas antes do Circuit Breaker localizado (`max_phase_retries`):** `2`
- **Regressão de fases anteriores (`run_prior_phase_regression`):** `false`
- **Revisão do `governance-critic` ao fim da fase (`require_critic_review`):** `<true | false>`

#### Tarefas do Sub-DAG da Fase `P1`

| ID | Título da Tarefa | Agente (`owner_agent`) | Skills | Domínio (`methodology_domain`) | `depends_on` | `artifacts_out` | Comando de Verificação (`verification_cmd`) | Definition of Done (DoD) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P1-T1` | `<Descrição atômica>` | `<agente>` | `<skill-1, skill-2>` | `<Domínio>` | `[]` | `<caminho/artefato>` | `<comando determinístico>` | `<Critério objetivo de conclusão>` |
| `P1-T2` | `<Descrição atômica>` | `<agente>` | `<skill-1>` | `<Domínio>` | `["P1-T1"]` | `<caminho/artefato>` | `<comando determinístico>` | `<Critério objetivo de conclusão>` |

> **Verificação de paralelismo:** Tarefas sem dependência entre si dentro de `P1` não podem compartilhar arquivos em `artifacts_out`.

#### Fluxo de Validação Base da Fase `P1` (`validation_flow.base_checks`)
- [ ] `<Comando 1 — ex.: uv run python .agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py --fresh-kernel --timeout 300 notebooks/<SPEC-ID>/P1_analise.ipynb>`
- [ ] `<Comando 2 — ex.: uv run python .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py notebooks/<SPEC-ID>/P1_analise.ipynb>`
- [ ] `<Comando 3 — ex.: uv run python .agents/skills/odcs-contract-validator/scripts/validate_odcs.py contracts/<arquivo>.odcs.yaml>` *(acrescentar `--check-pii` e incluir `.agents/skills/lgpd-privacy-compliance/scripts/scan_pii_outputs.py` se `lgpd: true` e `gate_mode: auto`)*

#### Cenários de Teste Sugeridos — Fase `P1` (**OPCIONAIS — Modo Sugestão**)

> **Como funciona (Opcionalidade Estrita + SSOT + Independência Adversarial):**
> - Os cenários abaixo são **sugestões geradas durante o desenho da SPEC** (`status: suggested`) e **não bloqueiam** a proposta nem a execução se descartados ou ignorados.
> - Para ativar um cenário, altere `status` para **`accepted`** nesta tabela e rode `python .agents/workflows/spec_cli.py sync --spec-id <SPEC-ID> --from-spec` (ou use `data_task_orchestrator.py accept-scenarios --spec-id <SPEC-ID> --ids TS-P1-01`).
> - Apenas cenários **`accepted`** são materializados pelo **`governance-critic`** em `tests/specs/<SPEC-ID>/phase_p1/` (mantendo independência em relação aos agentes executores) e travados via SHA-256 em `state.json`.
> - No modo `auto`, sugestões não aceitas são ignoradas por padrão (`auto_mode_suggestion_policy: "skip"`).
> - *Categorias válidas:* `contract_and_pii` | `data_invariant` | `statistical_oot` | `semantic_reconciliation` | `adversarial_edge`.

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P1-01` | `suggested` | `<categoria>` | `<Estado inicial ou massa de dados>` | `<Ação executada pelo pipeline/notebook>` | `<Resultado mensurável esperado>` | `tests/specs/<SPEC-ID>/phase_p1/test_<slug>.py::test_<caso_1>` |
| `TS-P1-02` | `suggested` | `adversarial_edge` | `<Caso limite: nulos, tabela vazia ou drift>` | `<Execução do artefato>` | `<Tratamento seguro sem falha silenciosa>` | `tests/specs/<SPEC-ID>/phase_p1/test_<slug>.py::test_<caso_2>` |

---

### 6.3. Detalhamento — Fase `P2`: `<Nome da Fase 2>` *(opcional — remover em fase única / `fast-track`)*

- **Domínios metodológicos cobertos (`methodology_domains`):** `<Lista de domínios APPLICABLE>`
- **Formato de entregável da fase (`deliverable_format`):** `<notebook | python | sql_pipeline | pbip_tmdl | mixed>`
- **Manipula dados pessoais (`handles_personal_data`):** `<false | true>`
- **Portão de saída (`gate_mode`):** `<auto | human_checkpoint>`
- **Máximo de retentativas (`max_phase_retries`):** `2`
- **Regressão de fases anteriores (`run_prior_phase_regression`):** `true`
- **Revisão do `governance-critic` ao fim da fase (`require_critic_review`):** `true`

#### Tarefas do Sub-DAG da Fase `P2`

| ID | Título da Tarefa | Agente (`owner_agent`) | Skills | Domínio (`methodology_domain`) | `depends_on` | `artifacts_out` | Comando de Verificação (`verification_cmd`) | Definition of Done (DoD) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P2-T1` | `<Descrição atômica>` | `<agente>` | `<skill-1>` | `<Domínio>` | `[]` | `<caminho/artefato>` | `<comando determinístico>` | `<Critério objetivo de conclusão>` |

#### Fluxo de Validação Base da Fase `P2` (`validation_flow.base_checks`)
- [ ] `<Comando determinístico da Fase P2>`

#### Cenários de Teste Sugeridos — Fase `P2` (**OPCIONAIS — Modo Sugestão**)

| ID | Status (`suggested` / `accepted` / `dismissed`) | Categoria (`type`) | Dado (*Given*) | Quando (*When*) | Então (*Then*) | Arquivo de Teste (`mapped_test_file`, se `accepted`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TS-P2-01` | `suggested` | `<categoria>` | `<Estado inicial>` | `<Ação>` | `<Resultado esperado>` | `tests/specs/<SPEC-ID>/phase_p2/test_<slug>.py::test_<caso_1>` |

---

## 7. Contratos de Dados (ODCS v3.x) e Linhagem

> *Se a SPEC não criar nem alterar contratos de dados, marcar como `N/A — Sem alteração de contrato ODCS`.*

| Contrato (`contracts/*.odcs.yaml`) | Ação (`CREATE` / `UPDATE` / `READ`) | Camada (`Bronze` / `Silver` / `Gold`) | Quebra Compatibilidade? | Validação (`--check-pii` se `lgpd: true`) |
| :--- | :--- | :--- | :--- | :--- |
| `<contracts/exemplo.odcs.yaml>` | `<CREATE \| UPDATE>` | `<Silver \| Gold>` | `<Não \| Sim>` | `validate_odcs.py` |

---

## 8. Conformidade LGPD (Módulo Opcional — Condicional a `lgpd: true`)

> **Status do módulo nesta SPEC:** `<DESATIVADO (lgpd: false) — Seção N/A | ATIVADO (lgpd: true) — Obrigatório preencher abaixo>`

*(Preencher exclusivamente quando `lgpd: true` no frontmatter ou em `.agents/config.json`)*
- **Finalidade específica do tratamento:** `<Finalidade objetiva>`
- **Base legal (Lei nº 13.709/2018 — Art. 7º / Art. 11):** `<Ex.: Execução de contrato, Legítimo interesse, Consentimento>`
- **Classificação de dados (Art. 5º):**
  - Dados pessoais identificados: `<colunas>`
  - Dados pessoais sensíveis identificados: `<colunas ou Nenhum>`
- **Política de minimização e mascaramento:** `<Colunas descartadas + técnica de pseudonimização/anonimização aplicada antes das camadas analíticas/BI/ML>`
- **Salvaguarda de modo `auto`:** Confirmar que toda fase com `handles_personal_data: true` usa `gate_mode: human_checkpoint` ou inclui `scan_pii_outputs.py` em `base_checks`.
- **Retenção e expurgo:** `<Prazo ou política de retenção>`
- **Garantia de higiene de saída:** Confirmado que nenhum dado pessoal em texto claro será gravado em logs, outputs renderizados de `.ipynb`, `outputs/*_metrics.json`, fixtures de teste ou commits.

---

## 9. Decisões Arquiteturais (ADRs)

| ID | Decisão | Justificativa (`rationale`) | Alternativas Rejeitadas |
| :--- | :--- | :--- | :--- |
| `ADR-001` | `<Ex.: Entrega da Fase P1 em Jupyter Notebook (.ipynb) e P2 em Python (.py)>` | `<Motivo técnico/negócio>` | `<Alternativa A; Alternativa B>` |

---

## 10. Sincronização SSOT, Revisão Adversarial e *Spec Lock*

### 10.1. Pré-Checks Determinísticos Obrigatórios
- [ ] `python .agents/workflows/spec_cli.py sync --spec-id <SPEC-ID> --check` retornou `exit code 0` (zero divergência entre `SPEC.md` e `plan.json`).
- [ ] `python .agents/workflows/validate_plan.py specs/active/<SPEC-ID>/plan.json` retornou `exit code 0`.

### 10.2. Parecer do `governance-critic` *(pulado no `fast-track`)*
- **Veredito:** `<PENDING | APPROVED | REJECTED>` (Ciclo `0/2`)
- **Checklist de Auditoria:**
  - [ ] Domínios `APPLICABLE` em `methodology_coverage` possuem cobertura real em `phases[]`.
  - [ ] Sub-DAGs das fases são acíclicos, sem conflito de escrita paralela e com `base_checks` verificáveis.
  - [ ] Formato de entregáveis DS/Analytics (`.ipynb` padrão ou `.py` escolhido) coerente com `artifacts_out` e validadores.
  - [ ] Cenários com `status: accepted` possuem critérios objetivos e `mapped_test_file` válido (serão materializados pelo `governance-critic` em `tests/specs/*/phase_*/`).
  - [ ] *(Condicional `lgpd: true`)* Checklist LGPD, `--check-pii` e salvaguarda `auto` + `lgpd` conformes.
- **Alertas consultivos não bloqueantes:** `<Ex.: Aviso informativo caso fase com lgpd: true ou escrita Gold tenha 0 cenários accepted — não bloqueia aprovação>`
- **Observações / Motivo de rejeição (se aplicável):** `<Texto>`

### 10.3. Curadoria Humana e Congelamento (*Spec Lock*)
- **Cenários de teste aceitos pelo usuário (sincronizados com `plan.json`):** `<Ex.: TS-P1-01 | Nenhum (execução apenas com base_checks)>`
- **Cenários descartados/ignorados:** `<Ex.: TS-P1-02>`
- **Aprovação para `LOCKED`:** `[ ] Aprovado para início da Fase P1` — Data/Responsável: `<YYYY-MM-DD / nome>`