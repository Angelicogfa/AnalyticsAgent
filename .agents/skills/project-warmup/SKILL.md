---
name: project-warmup
description: >-
  Inicializa e aquece qualquer workspace externo com o Plugin Global AnalyticsAgent instalado (Claude Code ou
  Antigravity): cria specs/, contracts/, knowledge/, src/data_products/ e tests/ sem copiar .agents/ e valida runtimes
  MCP/TLS/Python 3.12 em modo read-only. Use ao abrir um projeto novo ou existente sem o harness local.
---

# Skill: Project Warmup (Modo Plugin Global — Zero Cópia de `.agents/`)

## Quando Ativar
Quando o harness `analytics-agent` estiver instalado como **plugin** e o usuário abrir um projeto/repositório externo
que ainda não possui as pastas operacionais (`specs/`, `contracts/`, `knowledge/`, `src/data_products/`):
- **Claude Code:** plugin `analytics-agent@analyticsagent` (cache em `~/.claude/plugins/`; raiz em `${CLAUDE_PLUGIN_ROOT}`).
- **Antigravity:** `~/.gemini/config/plugins/analytics-agent/`.

## Fluxo em 3 Passos
1. **Preparar a estrutura leve de trabalho (sem copiar `.agents/`):**
   - Claude Code (usa o próprio plugin instalado, sem rede):
     ```bash
     python3 "${CLAUDE_PLUGIN_ROOT}/scripts/warmup.py" init-workspace --workspace .
     ```
   - Antigravity:
     ```powershell
     uvx --python 3.12 --from git+https://github.com/Angelicogfa/AnalyticsAgent analytics-agent-warmup init-workspace --workspace .
     ```
2. **Validar ambiente MCP, Python 3.11/3.12 e TLS (`RULE-02`):** execute `multicloud-mcp-runtime`
   (`verify_mcp_env.py --output ops/telemetry/mcp_env_check.json`). No Claude Code, os conectores MCP vêm do plugin
   opt-in `analytics-agent-mcp@analyticsagent`.
3. **Abrir a primeira SPEC (`spec-lifecycle`):** `data_task_orchestrator.py init --spec-id SPEC-YYYY-NNN --title "..."`
   (no Claude Code: `python3 "${CLAUDE_PLUGIN_ROOT}/.agents/workflows/data_task_orchestrator.py" ...`; no Antigravity:
   `python <plugin>/workflows/data_task_orchestrator.py ...`). No Claude Code, conduza o ciclo com a skill `run-spec`.

## Atualização do Plugin Global
- **Claude Code:** `claude plugin marketplace update analyticsagent` e `claude plugin update analytics-agent@analyticsagent`
  (ou `/plugin` → Marketplaces). Seus projetos não são tocados.
- **Antigravity:**
  ```powershell
  uvx --python 3.12 --from git+https://github.com/Angelicogfa/AnalyticsAgent analytics-agent-warmup install
  ```
