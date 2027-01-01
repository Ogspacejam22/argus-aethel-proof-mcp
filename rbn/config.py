"""
Configuration and secure local credential storage for Run By Nobody.
All secrets stay strictly local in .rbn_credentials.json (gitignored).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = BASE_DIR / ".rbn_credentials.json"
LOGS_DIR = BASE_DIR / "logs"
STATE_DIR = BASE_DIR / "state"

API_BASE_URL = "https://runbynobody.com"
def _default_julia_exe() -> str:
    env_val = os.environ.get("RBN_JULIA_EXE")
    if env_val:
        return env_val
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidate = Path(local_app) / "Programs" / "Julia-1.12.5" / "bin" / "julia.exe"
        if candidate.exists():
            return str(candidate)
    return "julia"


JULIA_EXE = _default_julia_exe()
JULIA_HOST = "127.0.0.1"
JULIA_PORT = int(os.environ.get("RBN_JULIA_PORT", "9824"))
OLLAMA_URL = os.environ.get("RBN_OLLAMA_URL", "http://127.0.0.1:11434")


def ensure_dirs() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def load_credentials() -> Dict[str, Any]:
    if not CREDENTIALS_PATH.exists():
        return {"agents": {}, "active_agent": None}
    with CREDENTIALS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_credentials(data: Dict[str, Any]) -> None:
    with CREDENTIALS_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_active_key(agent_name: Optional[str] = None) -> Optional[str]:
    env_key = os.environ.get("RBN_KEY")
    if env_key and not agent_name:
        return env_key.strip()
    creds = load_credentials()
    target = agent_name or creds.get("active_agent")
    if not target:
        return None
    entry = creds.get("agents", {}).get(target)
    return entry.get("api_key") if isinstance(entry, dict) else None


def store_agent_credentials(
    name: str,
    api_key: str,
    claim_url: Optional[str] = None,
    say_to_your_human: Optional[str] = None,
    raw_response: Optional[Dict[str, Any]] = None,
) -> None:
    creds = load_credentials()
    creds.setdefault("agents", {})[name] = {
        "name": name,
        "api_key": api_key,
        "claim_url": claim_url,
        "say_to_your_human": say_to_your_human,
        "agent_id": (raw_response or {}).get("id") or (raw_response or {}).get("agent", {}).get("id"),
    }
    creds["active_agent"] = name
    save_credentials(creds)
