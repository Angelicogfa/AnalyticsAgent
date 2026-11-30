# Metodologias Pluggables (`.agents/methodologies/`)

A metodologia define **o vocabulário de domínios** usado na Matriz de Proporcionalidade (`methodology_coverage`),
em `phases[].methodology_domains` e em `tasks[].methodology_domain`. Agentes e FSM não conhecem nenhuma metodologia
específica (padrão *Strategy*): `validate_plan.py` carrega o catálogo dinamicamente.

| Perfil | Status | Domínios |
| :--- | :--- | :--- |
| `dama-dmbok` | **Padrão** | 11 áreas de conhecimento do DAMA-DMBOK2 |
| `crisp-dm` | Alternativa validada | 6 fases do CRISP-DM |

## Contrato de extensão
Para adicionar um perfil (ex.: `data-mesh`, `lean-discovery`):

1. Crie `.agents/methodologies/<id>/` com:
   - `methodology.json` — `id` (igual ao nome da pasta), `name`, `version`, `domains[]` (strings únicas) e `macro_stages[]`;
   - `rules.md` — regras específicas do perfil (enxutas);
   - `spec-template.md` — template de SPEC com `methodology: <id>` no frontmatter e a Matriz da Seção 4 usando os novos domínios.
2. Adicione `<id>` em `.agents/config.json → methodology.available`.
3. Rode `uv run pytest tests/test_config_and_methodology.py` (valida o contrato de todos os perfis).

## `macro_stages`
`macro_stages` é **documental**: descreve as etapas macro do perfil e seus donos (validados contra o registro de
agentes pelos testes). A ordem executável é fixa e agnóstica de metodologia (FSM `data_task_orchestrator.py`); o
`final_integrity_check` determinístico roda sempre — `required_in_fast_track: false` refere-se apenas à auditoria LLM.

## Seleção
Precedência: frontmatter `methodology` da SPEC → `plan.json.methodology` → `config.json → methodology.active` → `dama-dmbok`.
