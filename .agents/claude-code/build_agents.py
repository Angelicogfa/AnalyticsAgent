#!/usr/bin/env python3
"""Gera os subagentes do Claude Code a partir da fonte única `.agents/agents/*.md` (stdlib pura).

A definição dos agentes (papel, protocolo, escopo de escrita, skills) continua única em `.agents/agents/`, usada
pelo Antigravity. Este script deriva `agents/<nome>.md` (diretório padrão de agentes de plugin do Claude Code;
caminhos customizados no manifest não são carregados) com:
  - frontmatter do Claude Code (`name`, `description`, `model`, `effort`) a partir de
    `config.json -> model_tiering.providers.anthropic` (tier `pro`/`flash` do agente -> alias opus/sonnet/...);
  - caminhos `.agents/...` dos comandos reescritos para `${CLAUDE_PLUGIN_ROOT}/.agents/...` (substituído pelo
    Claude Code no corpo dos agentes do plugin);
  - seção de runtime com escopo de escrita, skills do plugin e política de escalonamento de modelo.
Também garante que `.claude-plugin/plugin.json` não declare `agents` (substituiria o diretório padrão).

Uso:
  python .agents/claude-code/build_agents.py          # (re)gera
  python .agents/claude-code/build_agents.py --check  # exit 1 se houver drift (CI/testes)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENTS_SRC = HERE.parent / "agents"
OUT_DIR = HERE.parents[1] / "agents"  # diretório padrão de agentes de plugin do Claude Code
CONFIG = HERE.parent / "config.json"
REPO_ROOT = HERE.parents[1]
MANIFEST = REPO_ROOT / ".claude-plugin" / "plugin.json"
PLUGIN_NAME = "analytics-agent"
VALID_ALIASES = {"opus", "sonnet", "haiku", "fable", "inherit"}
VALID_EFFORTS = {"low", "medium", "high", "xhigh", "max"}

HEADER = (
    "<!-- GERADO por .agents/claude-code/build_agents.py a partir de .agents/agents/{name}.md e "
    "config.json (model_tiering.providers.anthropic). Não edite à mão: altere a fonte e regenere. -->"
)


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Subconjunto de YAML usado nos agentes: `chave: valor` e listas `  - item`."""
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        raise ValueError("frontmatter ausente")
    meta: dict = {}
    key = None
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        item = re.match(r"^\s+-\s+(.*)$", line)
        if item and key:
            meta.setdefault(key, [])
            if not isinstance(meta[key], list):
                meta[key] = []
            meta[key].append(item.group(1).strip())
            continue
        kv = re.match(r"^([A-Za-z0-9_\-]+):\s*(.*)$", line)
        if kv:
            key, val = kv.group(1), kv.group(2).strip()
            meta[key] = val if val else []
    return meta, m.group(2)


def resolve_model(name: str, meta: dict, config: dict) -> tuple[str, str]:
    tiering = config.get("model_tiering", {})
    provider = tiering.get("providers", {}).get("anthropic", {})
    override = provider.get("agent_overrides", {}).get(name)
    tier = tiering.get("agents", {}).get(name) or meta.get("model") or tiering.get("execution_tier", "flash")
    spec = override or provider.get("tiers", {}).get(tier)
    if not spec:
        raise ValueError(f"{name}: tier '{tier}' sem mapeamento em model_tiering.providers.anthropic.tiers")
    model, effort = spec.get("model", ""), spec.get("effort", "")
    if model not in VALID_ALIASES and not model.startswith("claude-"):
        raise ValueError(f"{name}: modelo inválido '{model}'")
    if effort and effort not in VALID_EFFORTS:
        raise ValueError(f"{name}: effort inválido '{effort}'")
    return model, effort


_CMD_PATH = re.compile(r"\bpython3?\s+\.agents/([^\s`\"']+)")


def rewrite_paths(body: str) -> str:
    """`python .agents/x.py` -> `python3 "${CLAUDE_PLUGIN_ROOT}/.agents/x.py"`."""
    return _CMD_PATH.sub(lambda m: f'python3 "${{CLAUDE_PLUGIN_ROOT}}/.agents/{m.group(1)}"', body)


def yaml_scalar(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def runtime_section(name: str, meta: dict, model: str, effort: str, config: dict) -> str:
    scopes = config.get("agents", {}).get("write_scopes", {}).get(name, {})
    allow = scopes.get("allow") or meta.get("write_scope") or []
    exclude = scopes.get("exclude") or meta.get("write_scope_exclude") or []
    skills = meta.get("skills") or []
    esc = config.get("model_tiering", {}).get("providers", {}).get("anthropic", {}).get("escalation", {})
    comm = config.get("communication", {})
    language = comm.get("language", "pt-BR")
    instruction = comm.get("instruction", "Responda sempre em português do Brasil.")
    lines = [
        "## Runtime Claude Code",
        f"- **Idioma ({language}):** {instruction}",
        f"- Modelo: `{model}`" + (f" · effort `{effort}`" if effort else ""),
        f"- Escreve somente em: {', '.join(f'`{p}`' for p in allow) or '—'}"
        + (f" (exceto {', '.join(f'`{p}`' for p in exclude)})" if exclude else "")
        + ". O `security_gate.py` aplica o escopo pela identidade deste subagente.",
    ]
    if skills:
        lines.append(
            "- Skills (carregue sob demanda com a ferramenta Skill): "
            + ", ".join(f"`{PLUGIN_NAME}:{s}`" for s in skills)
            + "."
        )
    lines.append(
        "- Scripts do harness: os caminhos `.agents/...` citados abaixo ficam em `${CLAUDE_PLUGIN_ROOT}/.agents/...`; "
        "execute-os a partir da raiz do workspace (onde ficam `specs/`, `src/`, `notebooks/`)."
    )
    if esc.get("model"):
        lines.append(
            f"- Escalonamento: {esc.get('when', 'circuit breaker')} → o orquestrador pode redespachar a tarefa com "
            f"`model: {esc['model']}`. Nunca escale por conta própria."
        )
    lines.append(
        f"- Topologia de 1 nível: no Claude Code o hub de despacho é a sessão principal (skill `{PLUGIN_NAME}:run-spec`); "
        "subagentes não despacham outros subagentes — devolva ao hub o que precisa ser despachado."
    )
    return "\n".join(lines)


def render(src: Path, config: dict) -> tuple[str, str]:
    meta, body = parse_frontmatter(src.read_text(encoding="utf-8"))
    name = str(meta.get("name") or src.stem)
    model, effort = resolve_model(name, meta, config)
    fm = [
        "---",
        f"name: {name}",
        f"description: {yaml_scalar(str(meta.get('description', '')))}",
        f"model: {model}",
    ]
    if effort:
        fm.append(f"effort: {effort}")
    fm.append("---")
    body = rewrite_paths(body.strip())
    title, _, rest = body.partition("\n")
    content = "\n".join(fm) + "\n\n" + HEADER.format(name=name) + "\n\n" + title + "\n\n"
    content += runtime_section(name, meta, model, effort, config) + "\n" + rest.rstrip() + "\n"
    return name, content


def build(check: bool) -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    expected: dict[str, str] = {}
    for src in sorted(AGENTS_SRC.glob("*.md")):
        name, content = render(src, config)
        expected[f"{name}.md"] = content

    drift: list[str] = []
    existing = {p.name for p in OUT_DIR.glob("*.md")} if OUT_DIR.exists() else set()
    for fname, content in expected.items():
        target = OUT_DIR / fname
        if not target.exists() or target.read_text(encoding="utf-8") != content:
            drift.append(fname)
    stale = sorted(existing - set(expected))
    drift += [f"{s} (obsoleto)" for s in stale]

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if "agents" in manifest:
        drift.append(".claude-plugin/plugin.json (remova `agents`: use o diretório padrão agents/)")

    if check:
        if drift:
            print("Drift nos subagentes do Claude Code: " + ", ".join(drift))
            print("Regenere com: python .agents/claude-code/build_agents.py")
            return 1
        print(f"OK: {len(expected)} subagentes do Claude Code em sincronia.")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for fname, content in expected.items():
        (OUT_DIR / fname).write_text(content, encoding="utf-8")
    for s in stale:
        (OUT_DIR / s).unlink()
    manifest.pop("agents", None)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Gerados {len(expected)} subagentes em {OUT_DIR.relative_to(REPO_ROOT)}; manifest atualizado.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Falha (exit 1) se os arquivos gerados divergirem")
    return build(parser.parse_args().check)


if __name__ == "__main__":
    sys.exit(main())
