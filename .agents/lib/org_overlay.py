#!/usr/bin/env python3
"""Camada organizacional opcional (overlay) aplicada sobre os padrões agnósticos do projeto (stdlib pura).

O projeto define políticas e processos neutros de organização (`.agents/config.json`,
`ops/governance/policy.json`, `.agents/rules/`). Quando uma organização possui padrões próprios, eles são
declarados em um diretório de overlay e **aplicados por cima** dos padrões do projeto — sem editar o projeto.

Descoberta (o primeiro existente vence):
  1. `$ANALYTICS_ORG_DIR`
  2. `<workspace>/.agents/org/`
  3. `<PLUGIN_ROOT>/org/` (overlay empacotado no Plugin Global via `warmup install --org-dir`)

Arquivos do overlay (todos opcionais):
  org.json      — manifesto {id, name, version, description}
  config.json   — sobreposição parcial de `.agents/config.json` (+ bloco `enforce`)
  policy.json   — sobreposição parcial de `ops/governance/policy.json`
  rules/*.md    — regras adicionais da organização (consolidadas no contexto dos agentes)

Semântica de mesclagem (determinística):
  * dicionários: mesclagem recursiva; escalares: o valor da organização prevalece;
  * listas de objetos com `id`: item da organização com mesmo `id` substitui, novos são acrescentados;
  * demais listas: união preservando a ordem (projeto primeiro);
  * allowlists de configuração (NARROW_ONLY_CONFIG_LISTS): o overlay só restringe (interseção), nunca amplia.
Piso de segurança do projeto: chaves em SECURITY_FLOOR não podem ser afrouxadas pelo overlay; tentativas são
ignoradas e reportadas em `warnings`.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

# Caminho da chave -> valor mínimo exigido (o overlay só pode manter ou endurecer).
SECURITY_FLOOR_TRUE = (
    ("execution", "auto_mode_boundaries", "require_hitl_for_production_writes"),
    ("execution", "auto_mode_boundaries", "require_hitl_for_git_push"),
    ("execution", "auto_mode_boundaries", "require_hitl_for_destructive_ops"),
    ("testing", "freeze_accepted_tests_before_exec"),
    ("grounding", "required_in_standard"),
    ("intake", "clarification_gate_enabled"),
    ("compliance", "lgpd", "strict_pii_veto"),
    ("compliance", "lgpd", "auto_mode_requires_human_checkpoint_or_pii_scan"),
)
# Allowlists de configuração que o overlay só pode restringir (interseção com o projeto, nunca ampliar).
NARROW_ONLY_CONFIG_LISTS = (
    ("execution", "allowed_modes"),
    ("execution", "allowed_ceremonies"),
    ("execution", "allowed_check_prefixes"),
    ("deliverables", "analytics_ds_format", "allowed"),
    ("testing", "allowed_auto_suggestion_policies"),
)
# Listas de política que o overlay só pode ampliar (nunca remover itens do projeto).
ADDITIVE_ONLY_POLICY_LISTS = (
    ("security", "blockedCommandPatterns"),
    ("security", "blockedCodePatterns"),
    ("security", "secretPatterns"),
    ("security", "piiFieldKeywords"),
    ("mcpGovernance", "destructiveToolPatterns"),
    ("fsmGovernance", "hitlCommandPatterns"),
    ("fsmGovernance", "criticOnlyCommandPatterns"),
    ("fsmGovernance", "protectedStatePathPatterns"),
    ("autoModeBoundaries", "destructiveCommandPatterns"),
)


def find_org_dir(workspace_root: Path | None = None) -> Path | None:
    candidates: list[Path] = []
    env = os.environ.get("ANALYTICS_ORG_DIR", "").strip()
    if env:
        candidates.append(Path(env))
    if workspace_root is not None:
        candidates.append(workspace_root / ".agents" / "org")
    plugin_root = os.environ.get("PLUGIN_ROOT", "").strip()
    if plugin_root:
        candidates.append(Path(plugin_root) / "org")
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _merge_list(base: list, over: list) -> list:
    if all(isinstance(i, dict) and "id" in i for i in base + over) and (base or over):
        out = [copy.deepcopy(i) for i in base]
        index = {i["id"]: n for n, i in enumerate(out)}
        for item in over:
            if item["id"] in index:
                out[index[item["id"]]] = copy.deepcopy(item)
            else:
                out.append(copy.deepcopy(item))
        return out
    out = list(base)
    for item in over:
        if item not in out:
            out.append(copy.deepcopy(item))
    return out


def deep_merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = copy.deepcopy(base)
        for key, val in over.items():
            out[key] = deep_merge(base[key], val) if key in base else copy.deepcopy(val)
        return out
    if isinstance(base, list) and isinstance(over, list):
        return _merge_list(base, over)
    return copy.deepcopy(over)


def _get(d: dict, path: tuple):
    for key in path:
        if not isinstance(d, dict) or key not in d:
            return None
        d = d[key]
    return d


def _set(d: dict, path: tuple, value) -> None:
    for key in path[:-1]:
        d = d.setdefault(key, {})
    d[path[-1]] = value


def apply_config_overlay(project_cfg: dict, org_cfg: dict) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    merged = deep_merge(project_cfg, {k: v for k, v in org_cfg.items() if k != "enforce"})
    for path in NARROW_ONLY_CONFIG_LISTS:
        base, over = _get(project_cfg, path), _get(org_cfg, path)
        if not isinstance(base, list) or not isinstance(over, list):
            continue
        narrowed = [x for x in base if x in over]
        extras = [x for x in over if x not in base]
        if extras:
            warnings.append(f"overlay tentou ampliar a allowlist {'.'.join(path)} com {extras}; ignorado")
        if not narrowed:
            narrowed = list(base)
            warnings.append(f"overlay esvaziaria a allowlist {'.'.join(path)}; mantida a do projeto")
        _set(merged, path, narrowed)
    for path in SECURITY_FLOOR_TRUE:
        if _get(project_cfg, path) is True and _get(merged, path) is not True:
            _set(merged, path, True)
            warnings.append(f"overlay tentou afrouxar {'.'.join(path)}; piso de segurança do projeto mantido")
    if "enforce" in org_cfg:
        merged["enforce"] = copy.deepcopy(org_cfg["enforce"])
    return merged, warnings


def apply_policy_overlay(project_pol: dict, org_pol: dict) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    merged = deep_merge(project_pol, org_pol)
    for path in ADDITIVE_ONLY_POLICY_LISTS:
        base = _get(project_pol, path) or []
        cur = _get(merged, path) or []
        base_ids = [i["id"] if isinstance(i, dict) and "id" in i else json.dumps(i, sort_keys=True) for i in base]
        cur_ids = [i["id"] if isinstance(i, dict) and "id" in i else json.dumps(i, sort_keys=True) for i in cur]
        missing = [b for b in base_ids if b not in cur_ids]
        if missing:  # nunca deveria ocorrer com mesclagem aditiva, mas garante o invariante
            _set(merged, path, _merge_list(cur, base))
            warnings.append(f"overlay removeria itens de {'.'.join(path)}; mantidos")
        # Regras do projeto com mesmo id não podem ser rebaixadas de deny
        for item in base:
            if isinstance(item, dict) and item.get("decision", "deny") == "deny":
                for n, new in enumerate(_get(merged, path) or []):
                    if isinstance(new, dict) and new.get("id") == item.get("id") and new.get("decision", "deny") != "deny":
                        (_get(merged, path))[n] = copy.deepcopy(item)
                        warnings.append(f"overlay tentou rebaixar a regra {item['id']} de deny; mantida")
    return merged, warnings


def org_manifest(org_dir: Path | None) -> dict:
    if not org_dir:
        return {}
    man = _read(org_dir / "org.json")
    man.setdefault("id", org_dir.name)
    return man


def org_rule_files(org_dir: Path | None) -> list[Path]:
    if not org_dir or not (org_dir / "rules").is_dir():
        return []
    return sorted((org_dir / "rules").glob("*.md"))


def effective_config(project_cfg: dict, workspace_root: Path | None) -> dict:
    org_dir = find_org_dir(workspace_root)
    if not org_dir or not (org_dir / "config.json").exists():
        return project_cfg
    merged, warnings = apply_config_overlay(project_cfg, _read(org_dir / "config.json"))
    merged["_org"] = {"id": org_manifest(org_dir).get("id"), "dir": str(org_dir), "warnings": warnings}
    return merged


def effective_policy(project_pol: dict, workspace_root: Path | None) -> dict:
    org_dir = find_org_dir(workspace_root)
    if not org_dir or not (org_dir / "policy.json").exists():
        return project_pol
    merged, warnings = apply_policy_overlay(project_pol, _read(org_dir / "policy.json"))
    merged["_org"] = {"id": org_manifest(org_dir).get("id"), "dir": str(org_dir), "warnings": warnings}
    return merged
