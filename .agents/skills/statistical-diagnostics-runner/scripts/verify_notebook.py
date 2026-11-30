#!/usr/bin/env python3
"""Verificação determinística de notebooks entregáveis (v2.2).

Etapas:
  1. Validação estrutural (stdlib `json`): nbformat 4, células, seções narrativas obrigatórias
     (Contexto + KB-NNN, Diagnóstico de Dados, Modelagem/Análise, Validação/Gráficos, Conclusões).
  2. Execução ponta a ponta em **kernel zerado** (`nbclient` + `ipykernel`) com `ANALYTICS_TEST_MODE=1`
     (seed fixa / amostra controlada) e `--timeout` por célula. O notebook versionado não é sobrescrito.
  3. Contrato de métricas: `outputs/<SPEC-ID>/<Pn>_metrics.json` precisa ser (re)gerado pela execução (mtime
     posterior ao início) e ser um objeto JSON válido. O arquivo anterior nunca é apagado.

Padrões de `--timeout` e `--test-env` vêm de `.agents/config.json → deliverables.analytics_ds_format`
(`notebook_execution_timeout_seconds`, `inject_test_mode_env_var`); a CLI só os sobrescreve se informados.

Uso:
  verify_notebook.py notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb [--fresh-kernel] [--timeout 300]
                     [--metrics outputs/<SPEC-ID>/<Pn>_metrics.json] [--no-execute] [--output relatorio.json]
Exit: 0 aprovado | 1 reprovado | 3 dependências de execução ausentes (nbclient/ipykernel).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

REQUIRED_SECTIONS = {
    "contexto": r"contexto",
    "diagnostico": r"diagn[oó]stico",
    "modelagem_analise": r"modelagem|an[aá]lise",
    "validacao_graficos": r"valida[cç][aã]o|gr[aá]fico",
    "conclusoes": r"conclus",
}
KB_RX = re.compile(r"KB-[0-9]{3,}")
NB_NAME_RX = re.compile(r"(P[0-9]+)_[^/\\]+\.ipynb$")


def load_ds_config() -> dict:
    """Padrões do config efetivo do projeto (workspace atual ou harness do script)."""
    for cand in (Path.cwd() / ".agents" / "config.json", Path(__file__).resolve().parents[3] / "config.json"):
        try:
            return json.loads(cand.read_text(encoding="utf-8")).get("deliverables", {}).get("analytics_ds_format", {})
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def derive_metrics_path(nb_path: Path) -> Path | None:
    """notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb -> outputs/<SPEC-ID>/<Pn>_metrics.json (relativo ao cwd)."""
    m = NB_NAME_RX.search(nb_path.name)
    if not m:
        return None
    return Path("outputs") / nb_path.parent.name / f"{m.group(1)}_metrics.json"


def _md_text(cell: dict) -> str:
    src = cell.get("source", "")
    return "".join(src) if isinstance(src, list) else str(src)


def structural_check(nb: dict, check_sections: bool) -> list[str]:
    errors: list[str] = []
    if nb.get("nbformat") != 4:
        errors.append("nbformat deve ser 4")
    cells = nb.get("cells")
    if not isinstance(cells, list) or not cells:
        return errors + ["notebook sem células"]
    if not any(c.get("cell_type") == "code" for c in cells):
        errors.append("notebook sem células de código")
    if check_sections:
        headings = [
            line.lower()
            for c in cells if c.get("cell_type") == "markdown"
            for line in _md_text(c).splitlines() if line.lstrip().startswith("#")
        ]
        for key, rx in REQUIRED_SECTIONS.items():
            if not any(re.search(rx, h) for h in headings):
                errors.append(f"seção narrativa obrigatória ausente: {key}")
        markdown = "\n".join(_md_text(c) for c in cells if c.get("cell_type") == "markdown")
        if not KB_RX.search(markdown):
            errors.append("seção de Contexto deve citar ao menos uma referência KB-NNN")
    return errors


def execute(nb: dict, timeout: int, cwd: Path, test_env: str) -> list[str]:
    try:
        import nbformat  # noqa: F401  (dependência transitiva do nbclient)
        from nbclient import NotebookClient
        from nbclient.exceptions import CellExecutionError, CellTimeoutError
    except ImportError as exc:  # pragma: no cover - depende do ambiente
        raise RuntimeError(f"nbclient/ipykernel ausentes ({exc}); instale `uv sync --group dev`.") from exc

    import nbformat as nbf

    key, _, value = test_env.partition("=")
    previous = os.environ.get(key)
    os.environ[key] = value or "1"
    try:
        node = nbf.from_dict(nb)
        client = NotebookClient(
            node, timeout=timeout, kernel_name="python3", allow_errors=False,
            resources={"metadata": {"path": str(cwd)}},
        )
        client.execute()
    except CellTimeoutError as exc:
        return [f"timeout de {timeout}s excedido: {str(exc)[:300]}"]
    except CellExecutionError as exc:
        return [f"erro de execução: {str(exc)[-600:]}"]
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Verificador determinístico de notebooks (.ipynb).")
    parser.add_argument("notebook")
    parser.add_argument("--fresh-kernel", action="store_true", help="Executa em kernel novo (sempre verdadeiro).")
    parser.add_argument("--timeout", type=int, default=None)
    parser.add_argument("--metrics", default="", help="Caminho do metrics.json (padrão: derivado do nome)")
    parser.add_argument("--no-execute", action="store_true", help="Somente validação estrutural.")
    parser.add_argument("--no-section-check", action="store_true")
    parser.add_argument("--test-env", default=None)
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    ds_cfg = load_ds_config()
    if args.timeout is None:
        args.timeout = int(ds_cfg.get("notebook_execution_timeout_seconds", 300))
    if args.test_env is None:
        args.test_env = str(ds_cfg.get("inject_test_mode_env_var", "ANALYTICS_TEST_MODE=1"))

    nb_path = Path(args.notebook)
    cwd = Path.cwd()
    report: dict = {"generatedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(), "notebook": str(nb_path),
                    "timeoutSeconds": args.timeout, "testEnv": args.test_env, "errors": []}
    exit_code = 0
    try:
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        nb = None
        report["errors"].append(f"notebook ilegível/JSON inválido: {exc}")

    metrics_path = Path(args.metrics) if args.metrics else derive_metrics_path(nb_path)
    report["metrics"] = str(metrics_path) if metrics_path else None
    if nb is not None:
        report["errors"].extend(structural_check(nb, not args.no_section_check))
    if nb is not None and not report["errors"] and not args.no_execute:
        started = time.time()
        try:
            report["errors"].extend(execute(nb, args.timeout, cwd, args.test_env))
        except RuntimeError as exc:
            report["errors"].append(str(exc))
            exit_code = 3
        if not report["errors"]:
            if not metrics_path:
                report["errors"].append("nome fora do padrão <Pn>_<slug>.ipynb e --metrics não informado")
            elif not metrics_path.exists() or metrics_path.stat().st_mtime < started - 0.05:
                report["errors"].append(f"contrato de métricas não gerado por esta execução: {metrics_path}")
            else:
                try:
                    data = json.loads(metrics_path.read_text(encoding="utf-8"))
                    if not isinstance(data, dict) or not data:
                        report["errors"].append("metrics.json deve ser um objeto JSON não vazio")
                except json.JSONDecodeError as exc:
                    report["errors"].append(f"metrics.json inválido: {exc}")
    report["passed"] = not report["errors"]
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "errors": report["errors"][:10]}, ensure_ascii=False))
    if exit_code:
        return exit_code
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
