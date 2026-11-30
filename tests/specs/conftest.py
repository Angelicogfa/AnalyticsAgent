"""Coleta dos testes de cenários `accepted` (tests/specs/<SPEC-ID>/phase_<pid>/).

Esses testes são escritos pelo governance-critic ANTES da implementação (nascem vermelhos por desenho). Por isso:
  * no `pytest` geral (CI), só entram testes de fases já concluídas (`PHASE_COMPLETED` no state.json) ou de SPECs
    arquivadas — viram regressão permanente;
  * a FSM executa a fase em andamento com `ANALYTICS_FSM_PHASE_RUN=1`, que desliga este filtro.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE_DIR_RX = re.compile(r"(SPEC-[0-9]{4}-[0-9]{3,})/phase_(p[0-9]+)")


def _phase_completed(spec_id: str, pid: str) -> bool:
    if (ROOT / "specs" / "archive" / spec_id).exists():
        return True
    state_file = ROOT / "specs" / "active" / spec_id / "state.json"
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return state.get("phases", {}).get(pid.upper(), {}).get("state") == "PHASE_COMPLETED"


def pytest_ignore_collect(collection_path: Path, config):  # noqa: ARG001
    if os.environ.get("ANALYTICS_FSM_PHASE_RUN") == "1":
        return None
    m = PHASE_DIR_RX.search(collection_path.as_posix())
    if m and not _phase_completed(m.group(1), m.group(2)):
        return True
    return None
