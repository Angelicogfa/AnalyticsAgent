#!/usr/bin/env python3
"""Scanner determinístico de PII em saídas analíticas (LGPD, stdlib pura).

Varre arquivos de texto (`.json`, `.csv`, `.md`, `.txt`, `.log`, `.tsv`, `.html`) e as **células de output** de
notebooks `.ipynb` em busca de CPF/CNPJ válidos (dígitos verificadores), e-mails e telefones brasileiros.
Os valores encontrados nunca são reproduzidos no relatório (sempre `[REDACTED]`).

Uso: scan_pii_outputs.py <caminho> [<caminho> ...] [--output relatorio.json]
Exit 0 = nenhum achado; 1 = PII detectada; 2 = erro de uso.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

TEXT_SUFFIXES = {".json", ".csv", ".tsv", ".md", ".txt", ".log", ".html"}
CPF_RX = re.compile(r"(?<!\d)(\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?!\d)")
CPF_FORMATTED_RX = re.compile(r"^\d{3}\.\d{3}\.\d{3}-\d{2}$")
# 11 dígitos crus passam no dígito verificador ~1% das vezes (IDs, códigos): exigem contexto próximo
CPF_CONTEXT_RX = re.compile(r"(?i)\bc\.?p\.?f\b|cadastro\s+de\s+pessoa")
CONTEXT_WINDOW = 40
CNPJ_RX = re.compile(r"(?<!\d)(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})(?!\d)")
EMAIL_RX = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}\b")
PHONE_RX = re.compile(r"(?<!\d)(?:\+55\s?)?\(?\d{2}\)?\s?(?:9\d{4}|[2-5]\d{3})-?\d{4}(?!\d)")
# Domínios reservados para documentação (RFC 2606) não são dados pessoais
SAFE_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "exemplo.com")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def valid_cpf(value: str) -> bool:
    d = _digits(value)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for size in (9, 10):
        total = sum(int(d[i]) * (size + 1 - i) for i in range(size))
        check = (total * 10) % 11 % 10
        if check != int(d[size]):
            return False
    return True


def valid_cnpj(value: str) -> bool:
    d = _digits(value)
    if len(d) != 14 or d == d[0] * 14:
        return False
    weights = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for size in (12, 13):
        w = weights if size == 12 else [6, *weights]
        total = sum(int(d[i]) * w[i] for i in range(size))
        rest = total % 11
        check = 0 if rest < 2 else 11 - rest
        if check != int(d[size]):
            return False
    return True


def scan_text(text: str) -> list[str]:
    kinds: list[str] = []
    for m in CPF_RX.finditer(text):
        if not valid_cpf(m.group(1)):
            continue
        window = text[max(0, m.start() - CONTEXT_WINDOW): m.end() + CONTEXT_WINDOW]
        if CPF_FORMATTED_RX.match(m.group(1)) or CPF_CONTEXT_RX.search(window):
            kinds.append("CPF")
    for m in CNPJ_RX.finditer(text):
        if valid_cnpj(m.group(1)):
            kinds.append("CNPJ")
    for m in EMAIL_RX.finditer(text):
        if not m.group(0).lower().endswith(SAFE_EMAIL_DOMAINS):
            kinds.append("EMAIL")
    kinds.extend("TELEFONE" for _ in PHONE_RX.finditer(text))
    return kinds


def notebook_output_texts(path: Path):
    nb = json.loads(path.read_text(encoding="utf-8"))
    for idx, cell in enumerate(nb.get("cells", [])):
        for out in cell.get("outputs", []) or []:
            chunks: list[str] = []
            if "text" in out:
                chunks.append("".join(out["text"]) if isinstance(out["text"], list) else str(out["text"]))
            for mime, payload in (out.get("data") or {}).items():
                if mime.startswith("text/") or mime == "application/json":
                    chunks.append("".join(payload) if isinstance(payload, list) else json.dumps(payload))
            if out.get("traceback"):
                chunks.append("\n".join(out["traceback"]))
            yield f"cell[{idx}]", "\n".join(chunks)


def scan_path(target: Path) -> list[dict]:
    findings: list[dict] = []
    files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
    for f in files:
        if ".ipynb_checkpoints" in f.parts:
            continue
        if f.suffix == ".ipynb":
            try:
                for where, text in notebook_output_texts(f):
                    for kind in scan_text(text):
                        findings.append({"file": str(f), "location": where, "type": kind, "value": "[REDACTED]"})
            except (OSError, json.JSONDecodeError):
                findings.append({"file": str(f), "location": "-", "type": "INVALID_NOTEBOOK", "value": "-"})
        elif f.suffix.lower() in TEXT_SUFFIXES:
            for lineno, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                for kind in scan_text(line):
                    findings.append({"file": str(f), "location": f"line {lineno}", "type": kind, "value": "[REDACTED]"})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Scanner determinístico de PII (LGPD) em saídas analíticas.")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    findings: list[dict] = []
    for raw in args.paths:
        p = Path(raw)
        if not p.exists():
            print(f"Erro: caminho não encontrado: {p}", file=sys.stderr)
            return 2
        findings.extend(scan_path(p))
    report = {
        "generatedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "scanned": args.paths,
        "passed": not findings,
        "counts": {k: sum(1 for f in findings if f["type"] == k) for k in sorted({f["type"] for f in findings})},
        "findings": findings,
    }
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
