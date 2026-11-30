---
name: bdd-test-scaffolding
description: >
  Materializa, de forma independente dos executores, os cenários de teste com status accepted de uma fase em
  tests/specs/<SPEC-ID>/phase_<pid>/ (Given/When/Then -> pytest) durante PHASE_TEST_SCAFFOLD. Uso exclusivo do governance-critic.
---

# Skill: Scaffolding BDD de Cenários Aceitos

## Quando
Somente na transição `PHASE_PENDING → PHASE_TEST_SCAFFOLD`, para cenários `status: accepted`. Sem cenários aceitos, a fase segue só com `base_checks`.

## Como
1. Liste os cenários: `python .agents/workflows/data_task_orchestrator.py status --spec-id <SPEC-ID>`.
2. Para cada cenário, escreva em `mapped_test_file` (sempre `tests/specs/<SPEC-ID>/phase_<pid>/...`) uma função `test_<caso>` com docstring `Given/When/Then` e asserções objetivas sobre **artefatos** (`outputs/*_metrics.json`, contratos, tabelas de amostra sintética) — nunca sobre a implementação interna.
3. Sem PII real em fixtures: gere dados sintéticos em runtime.
4. Ao terminar, rode `data_task_orchestrator.py next --spec-id <SPEC-ID>`: a FSM grava o SHA-256 de `tests/specs/<SPEC-ID>/phase_<pid>/` em `state.json`. Qualquer alteração posterior por executores reprova a fase em `PHASE_VALIDATING`.

## Independência
O `orchestrator-architect` e os agentes executores **não** escrevem em `tests/specs/*/phase_*/`.
