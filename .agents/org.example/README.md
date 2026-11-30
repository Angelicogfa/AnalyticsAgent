# Overlay de Padrões Organizacionais (exemplo)

O AnalyticsAgent é **agnóstico de organização**: políticas e processos do projeto (`.agents/config.json`,
`ops/governance/policy.json`, `.agents/rules/`) valem sozinhos. Quando uma organização tem padrões próprios, eles são
declarados em um **overlay** e aplicados **por cima** dos padrões do projeto, sem editar os arquivos do projeto.

Este diretório (`org.example/`) **não é carregado**. Para ativar um overlay, use uma das opções (a primeira existente vence):

1. `export ANALYTICS_ORG_DIR=/caminho/para/overlay` (recomendado: overlay versionado fora do repositório do projeto);
2. copiar para `.agents/org/` (ignorado pelo Git no template; remova a linha do `.gitignore` se o repositório for da organização);
3. Plugin Global: `analytics-agent-warmup install --org-dir /caminho/para/overlay` (empacota em `<plugin>/org/`).

## Arquivos (todos opcionais)
| Arquivo | Efeito |
| :--- | :--- |
| `org.json` | Identificação (`id`, `name`, `version`, `description`) exibida no bootstrap da sessão |
| `config.json` | Sobreposição parcial de `.agents/config.json` + bloco `enforce` (obrigações que a SPEC não pode contrariar) |
| `policy.json` | Sobreposição parcial de `ops/governance/policy.json` (novos padrões de bloqueio, servidores MCP, etc.) |
| `rules/*.md` | Regras adicionais consolidadas após as do projeto (contam no orçamento de 24 KB) |

## Semântica
- Dicionários: mesclagem recursiva; escalares: **a organização prevalece**.
- Listas de objetos com `id`: mesmo `id` substitui; novos são acrescentados. Demais listas: união.
- Allowlists (`execution.allowed_modes`, `allowed_ceremonies`, `allowed_check_prefixes`,
  `deliverables.analytics_ds_format.allowed`, `testing.allowed_auto_suggestion_policies`): **só podem ser restringidas**.
- **Piso de segurança do projeto:** o overlay pode endurecer, nunca afrouxar — HITL do modo `auto`, trava de testes,
  Clarification Gate, veto de PII e regras `deny` do `policy.json` são mantidos (tentativas viram avisos `[ORG]`).
- `enforce` (verificado por `validate_plan.py`):
  - `lgpd_enabled: true` — toda SPEC com módulo LGPD ativo;
  - `methodology: "<id>"` — metodologia obrigatória;
  - `require_critic_review_all_phases: true` — revisão do `governance-critic` em todas as fases (impede `fast-track`);
  - `required_base_checks: ["<trecho de comando>"]` — check obrigatório em toda fase.

Precedência efetiva: **SPEC (frontmatter) → override por fase → overlay organizacional → `.agents/config.json` →
fallback interno**, sendo que itens de `enforce` e o piso de segurança não podem ser contrariados pela SPEC.
