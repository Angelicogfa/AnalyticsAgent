---
name: methodology-mapping
description: >
  Mapeia (orchestrator-architect) e audita (governance-critic) a Matriz de Proporcionalidade dos domínios da
  metodologia ativa (dama-dmbok padrão ou crisp-dm), garantindo que todo domínio APPLICABLE tenha cobertura real
  em phases[] e que todo N/A tenha justificativa.
---

# Skill: Mapeamento e Auditoria Metodológica

1. Carregue o catálogo: `.agents/methodologies/<methodology>/methodology.json → domains[]`.
2. Preencha `methodology_coverage[]` com **todos** os domínios: `APPLICABLE` (fase/tarefa que cobre) ou `N/A` (1 linha de justificativa).
3. Use **exatamente** os nomes do catálogo em `phases[].methodology_domains` e `tasks[].methodology_domain`.
4. Leia `.agents/methodologies/<methodology>/rules.md` para as regras específicas do perfil.
5. Auditoria (critic): todo `APPLICABLE` precisa aparecer em pelo menos uma fase **ou** tarefa — verificado por `validate_plan.py` (regra 4).

Trocar de metodologia = alterar `methodology` no frontmatter da SPEC (ou `methodology.active` em `.agents/config.json`).
