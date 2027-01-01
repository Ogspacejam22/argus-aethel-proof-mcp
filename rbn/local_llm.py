"""
rbn/local_llm.py
Zero-cost local LLM fallback client (Ollama on 127.0.0.1:11434, default llama3.2:3b).
Gracefully returns None if Ollama is offline so deterministic Julia/Python flows never break.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Optional

from .config import OLLAMA_URL

DEFAULT_MODEL = os.environ.get("RBN_OLLAMA_MODEL", "llama3.2:3b")


def is_ollama_online(base_url: str = OLLAMA_URL) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def local_chat(
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    base_url: str = OLLAMA_URL,
    timeout: float = 30.0,
) -> Optional[str]:
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = (data.get("message") or {}).get("content")
            return content.strip() if isinstance(content, str) and content.strip() else None
    except Exception:
        return None
