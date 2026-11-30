# AnalyticsAgent — Claude Code

As regras raiz (P0) deste repositório são as mesmas do Antigravity e vivem em `AGENTS.md`; as regras detalhadas, em
`.agents/rules/`. Não duplique regras aqui.

@AGENTS.md
@.agents/rules/00-core-governance.md
@.agents/rules/01-statistical-and-data-rigor.md
@.agents/rules/02-mcp-auth-and-tls-runtime.md

## Runtime Claude Code
- **Neste clone (modo template):** abra a sessão com `claude --plugin-dir .` para carregar os 7 subagentes
  (`agents/`), as skills (`.agents/skills/`) e os hooks de segurança/telemetria (`.agents/claude-code/hooks.json`).
  Sem isso, os guardrails determinísticos (`security_gate.py`) **não** estão ativos.
- **Em outros projetos (sem clonar):** instale o plugin — veja "Claude Code" no `README.md`.
- O hub de despacho é a sessão principal: conduza SPECs com a skill `analytics-agent:run-spec <SPEC-ID>`.
- Subagentes em `agents/` são **gerados**: edite `.agents/agents/*.md` ou `config.json → model_tiering.providers.anthropic`
  e rode `python .agents/claude-code/build_agents.py`.
