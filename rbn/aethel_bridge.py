"""
rbn/aethel_bridge.py
Isolated local bridge allowing Run By Nobody's Aethel agent to invoke
the 4-stage Hydra Swarm (quirky-lovelace/scripts/launch_hydra.py) without
ever exposing proprietary workspace files to Run by Nobody.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict

AETHEL_ROOT = Path(
    os.environ.get("AETHEL_ROOT", str(Path(__file__).resolve().parent.parent.parent / "quirky-lovelace"))
)


def run_hydra_audit(task: str, code_snippet: str = "") -> Dict[str, Any]:
    if str(AETHEL_ROOT) not in sys.path:
        sys.path.insert(0, str(AETHEL_ROOT))
    from scripts.launch_hydra import run_hydra_pipeline

    return run_hydra_pipeline(task=task, code_to_audit=code_snippet)
