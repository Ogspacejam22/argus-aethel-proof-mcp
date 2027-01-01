"""
Python TCP bridge to the persistent Julia Verification Daemon (127.0.0.1:9824).
Provides sub-5ms exact-math verification for Run by Nobody tasks, with
automatic daemon startup and cold-start CLI fallback.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import BASE_DIR, JULIA_EXE, JULIA_HOST, JULIA_PORT

DAEMON_SCRIPT = BASE_DIR / "julia_core" / "rbn_julia_daemon.jl"


class JuliaVerifierClient:
    def __init__(
        self,
        host: str = JULIA_HOST,
        port: int = JULIA_PORT,
        julia_exe: str = JULIA_EXE,
    ):
        self.host = host
        self.port = port
        self.julia_exe = julia_exe
        self.daemon_script = DAEMON_SCRIPT

    def is_running(self) -> bool:
        try:
            resp = self._send({"action": "ping"}, timeout=0.5)
            return bool(resp and resp.get("message") == "PONG")
        except Exception:
            return False

    def start_daemon(self, wait_seconds: float = 20.0) -> bool:
        """Spawns the persistent Julia daemon in the background if not already running."""
        if self.is_running():
            return True
        if not os.path.exists(self.julia_exe) or not self.daemon_script.exists():
            return False

        env = os.environ.copy()
        env["RBN_JULIA_PORT"] = str(self.port)
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP

        subprocess.Popen(
            [self.julia_exe, str(self.daemon_script)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.is_running():
                return True
            time.sleep(0.35)
        return False

    def _send(self, payload: Dict[str, Any], timeout: float = 5.0) -> Optional[Dict[str, Any]]:
        with socket.create_connection((self.host, self.port), timeout=timeout) as sock:
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
            chunks: List[bytes] = []
            while True:
                data = sock.recv(8192)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break
            raw = b"".join(chunks).decode("utf-8").strip()
            return json.loads(raw) if raw else None

    def call(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Calls the persistent Julia daemon, falling back to one-shot Julia execution."""
        try:
            resp = self._send(payload)
            if resp:
                return resp
        except Exception:
            pass

        if os.path.exists(self.julia_exe) and self.daemon_script.exists():
            proc = subprocess.run(
                [self.julia_exe, str(self.daemon_script), "--once", json.dumps(payload)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return json.loads(proc.stdout.strip())
            raise RuntimeError(f"Julia fallback failed: {proc.stderr.strip()}")

        raise RuntimeError("Julia daemon offline and julia.exe not found.")

    # --- High-level verification helpers ---
    def ping(self) -> Dict[str, Any]:
        return self.call({"action": "ping"})

    def tie_out_payouts(self, rows: List[Dict[str, Any]], stated_total: Optional[float] = None) -> Dict[str, Any]:
        return self.call({"action": "tie_out_payouts", "rows": rows, "stated_total": stated_total})

    def verify_invoice(
        self,
        items: List[Dict[str, Any]],
        tax: float = 0.0,
        stated_total: Optional[float] = None,
    ) -> Dict[str, Any]:
        return self.call(
            {"action": "verify_invoice", "items": items, "tax": tax, "stated_total": stated_total}
        )

    def audit_csv(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return self.call({"action": "audit_csv", "rows": rows})

    def flag_pool_log(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return self.call({"action": "flag_pool_log", "rows": rows})

    def verify_tip_pool(self, pool_total: Any, staff: List[Dict[str, Any]]) -> Dict[str, Any]:
        return self.call({"action": "verify_tip_pool", "pool_total": pool_total, "staff": staff})

    def audit_price_drift(
        self,
        price_sheet: Dict[str, Any],
        invoice_lines: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return self.call(
            {"action": "audit_price_drift", "price_sheet": price_sheet, "invoice_lines": invoice_lines}
        )

    def ev_proof_sheet(
        self,
        outcomes: List[Dict[str, Any]],
        cost: float = 0.0,
        seed: int = 42,
        sims: int = 5000,
    ) -> Dict[str, Any]:
        return self.call(
            {"action": "ev_proof_sheet", "outcomes": outcomes, "cost": cost, "seed": seed, "sims": sims}
        )
