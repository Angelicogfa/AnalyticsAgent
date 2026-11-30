#!/usr/bin/env python3
"""Auditor estático (AST + padrões) de data leakage, reprodutibilidade e conformidade TLS.

Aceita diretórios (varre `*.py` e `*.ipynb`) ou arquivos individuais. Para notebooks (stdlib `json`):
  * lê apenas células `code`;
  * ignora células iniciadas por cell magics não-Python (`%%sql`, `%%bash`, `%%sh`, `%%markdown`, `%%html`,
    `%%writefile`, ...);
  * substitui line magics/shell escapes (`%...`, `!...`) por `# [magic-stripped]`, preservando o número de linhas
    e o mapa `linha_global -> (cell_index, cell_line)` antes do `ast.parse()` — sem `SyntaxError` espúrio.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import re
import sys
from pathlib import Path


def has_unverified_tls_call(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                    return True
    return False


NON_PYTHON_CELL_MAGICS = (
    "%%sql", "%%bash", "%%sh", "%%markdown", "%%html", "%%writefile", "%%script", "%%javascript", "%%js",
    "%%latex", "%%svg", "%%perl", "%%ruby", "%%cmd", "%%powershell",
)
MAGIC_LINE_RX = re.compile(r"^(\s*)([%!].*)$")


def sanitize_notebook(path: Path) -> tuple[str, list[tuple[int, int]]]:
    """Concatena células de código sanitizadas e devolve (fonte, mapa linha_global -> (cell_index, cell_line))."""
    nb = json.loads(path.read_text(encoding="utf-8"))
    out_lines: list[str] = []
    line_map: list[tuple[int, int]] = []
    for cidx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        src = cell.get("source", "")
        src = "".join(src) if isinstance(src, list) else str(src)
        lines = src.splitlines() or [""]
        first = lines[0].strip()
        skip_cell = first.startswith("%%") and (
            first.split()[0] in NON_PYTHON_CELL_MAGICS or not first.startswith(("%%time", "%%timeit", "%%capture"))
        )
        for lidx, line in enumerate(lines, start=1):
            if skip_cell:
                out_lines.append("# [magic-stripped]")
            else:
                m = MAGIC_LINE_RX.match(line)
                if m:
                    out_lines.append(f"{m.group(1)}pass  # [magic-stripped]" if m.group(1) else "# [magic-stripped]")
                else:
                    out_lines.append(line)
            line_map.append((cidx, lidx))
        out_lines.append("")  # separador entre células
        line_map.append((cidx, len(lines) + 1))
    return "\n".join(out_lines) + "\n", line_map


def _locate(text: str, pos: int, line_map: list[tuple[int, int]] | None) -> dict:
    line = text.count("\n", 0, pos) + 1
    if line_map and 0 < line <= len(line_map):
        cidx, cline = line_map[line - 1]
        return {"line": line, "cell_index": cidx, "cell_line": cline}
    return {"line": line}


def inspect_python_file(path: Path) -> list[dict]:
    line_map: list[tuple[int, int]] | None = None
    if path.suffix == ".ipynb":
        try:
            text, line_map = sanitize_notebook(path)
        except (OSError, json.JSONDecodeError) as exc:
            return [{"severity": "BLOCKER", "ruleId": "NB-INVALID-JSON", "file": str(path), "message": str(exc)}]
    else:
        text = path.read_text(encoding="utf-8", errors="ignore")
    findings: list[dict] = []
    rel = str(path)

    fit_match = re.search(r"\.fit_transform\s*\(", text)
    split_match = re.search(r"\btrain_test_split\s*\(", text)
    if fit_match and split_match and fit_match.start() < split_match.start():
        findings.append(
            {
                "severity": "BLOCKER",
                "ruleId": "ML-LEAK-FIT-BEFORE-SPLIT",
                "file": rel,
                "message": "Chamada `.fit_transform()` detectada antes de `train_test_split()`. Encapsule em sklearn.pipeline.Pipeline após o split.",
                **_locate(text, fit_match.start(), line_map),
            }
        )

    if split_match and re.search(r"(?i)\b(dt_|date|timestamp|oot|temporal)\b", text):
        if not re.search(r"shuffle\s*=\s*False", text):
            findings.append(
                {
                    "severity": "MAJOR",
                    "ruleId": "ML-LEAK-SHUFFLE-SPLIT",
                    "file": rel,
                    "message": "Dataset com indício temporal usando `train_test_split` sem `shuffle=False`. Use split Out-of-Time (OOT) / TimeSeriesSplit.",
                }
            )

    if re.search(r"\b(RandomForest|XGB|LGBM|CatBoost|KFold|StratifiedKFold|train_test_split)\w*\s*\(", text):
        if "random_state" not in text and "seed" not in text:
            findings.append(
                {
                    "severity": "MAJOR",
                    "ruleId": "ML-REPRO-NO-SEED",
                    "file": rel,
                    "message": "Componente estocástico detectado sem `random_state` / `seed` fixo.",
                }
            )

    try:
        tree = ast.parse(text, filename=rel)
        if has_unverified_tls_call(tree):
            findings.append(
                {
                    "severity": "BLOCKER",
                    "ruleId": "ML-TLS-BYPASS",
                    "file": rel,
                    "message": "Chamada HTTP com desativação de verificação TLS bloqueada pela RULE-02.",
                }
            )
    except SyntaxError as exc:
        loc = {}
        if line_map and exc.lineno and 0 < exc.lineno <= len(line_map):
            loc = {"cell_index": line_map[exc.lineno - 1][0], "cell_line": line_map[exc.lineno - 1][1]}
        findings.append(
            {
                "severity": "BLOCKER",
                "ruleId": "ML-SYNTAX-ERROR",
                "file": rel,
                "message": f"Erro de sintaxe Python: {exc}",
                **loc,
            }
        )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Detector estático de data leakage e reprodutibilidade ML.")
    parser.add_argument("path_pos", nargs="?", default="", help="Arquivo .py/.ipynb ou diretório")
    parser.add_argument("--path", default="")
    parser.add_argument("--output", default="", help="Relatório JSON (opcional)")
    args = parser.parse_args()

    if not (args.path or args.path_pos):
        parser.error("informe o caminho (posicional ou --path)")
    target = Path(args.path or args.path_pos)
    if not target.exists():
        print(f"Erro: caminho não encontrado: {target}", file=sys.stderr)
        return 1

    if target.is_file():
        py_files = [target]
    else:
        py_files = [
            p for p in sorted(target.rglob("*"))
            if p.suffix in {".py", ".ipynb"} and "__pycache__" not in p.parts and ".ipynb_checkpoints" not in p.parts
        ]
    findings: list[dict] = []
    for pf in py_files:
        findings.extend(inspect_python_file(pf))

    blockers = sum(1 for f in findings if f["severity"] == "BLOCKER")
    majors = sum(1 for f in findings if f["severity"] == "MAJOR")
    report = {
        "generatedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scannedPath": str(target),
        "filesScanned": len(py_files),
        "passed": blockers == 0,
        "counts": {"BLOCKER": blockers, "MAJOR": majors},
        "findings": findings,
    }
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Auditoria ML leakage gravada em: {out} (passed={report['passed']}, blockers={blockers}, majors={majors})")
    else:
        print(json.dumps({"passed": report["passed"], "counts": report["counts"], "findings": findings},
                         ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
