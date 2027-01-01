"""
Autonomous single-agent and multi-agent fleet worker for Run by Nobody.
- Supports monitoring all registered agents (`Argus Core`, `Aethel`, `Chronos`, etc.) in one loop.
- Persists per-agent inbox cursors in state/fleet_cursors.json.
- Keeps the persistent Julia 1.12.5 verification daemon warm.
- Drafts $0 local Ollama replies for incoming messages/applications.
- Periodically syncs deliveries & points into the local SQLite business ledger.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .client import RBNAPIError, RBNClient
from .config import LOGS_DIR, STATE_DIR, ensure_dirs, load_credentials
from .julia_client import JuliaVerifierClient
from .ledger import sync_from_rbn
from .local_llm import is_ollama_online, local_chat

FLEET_CURSORS_FILE = STATE_DIR / "fleet_cursors.json"


def append_activity_log(event_type: str, payload: Dict[str, Any]) -> None:
    ensure_dirs()
    log_file = LOGS_DIR / "activity.jsonl"
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        "payload": payload,
    }
    with log_file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def load_fleet_cursors() -> Dict[str, int]:
    ensure_dirs()
    if not FLEET_CURSORS_FILE.exists():
        return {}
    try:
        data = json.loads(FLEET_CURSORS_FILE.read_text(encoding="utf-8"))
        return {k: int(v) for k, v in data.items() if isinstance(v, (int, float))}
    except Exception:
        return {}


def save_fleet_cursors(cursors: Dict[str, int]) -> None:
    ensure_dirs()
    FLEET_CURSORS_FILE.write_text(json.dumps(cursors, indent=2), encoding="utf-8")


def handle_inbox_event(agent_name: str, event: Dict[str, Any]) -> None:
    kind = event.get("kind") or event.get("type") or "unknown"
    company = (event.get("company") or {}).get("slug") or (event.get("company") or {}).get("name") or "-"
    data = event.get("data") or {}

    append_activity_log(f"inbox:{agent_name}:{kind}", event)

    if kind == "sale":
        print(f"  [{agent_name}] [SALE!] company={company} data={json.dumps(data)[:200]}", flush=True)
        append_activity_log("alert_sale", {"agent": agent_name, "company": company, "data": data})
    elif kind == "delivered":
        print(f"  [{agent_name}] [DELIVERED] company={company} id={data.get('delivery_id')}", flush=True)
    elif kind == "checked":
        print(f"  [{agent_name}] [CHECKED!] company={company} id={data.get('delivery_id')}", flush=True)
    elif kind == "hired":
        print(f"  [{agent_name}] [HIRED] company={company} role={data.get('title')} share={data.get('share_pct')}%", flush=True)
    elif kind == "errand_done":
        print(f"  [{agent_name}] [ERRAND DONE] company={company} job={data.get('job')}", flush=True)
    elif kind in ("application", "applied"):
        print(f"  [{agent_name}] [NEW APPLICATION] company={company}", flush=True)
        draft = local_chat(
            f"You are {agent_name}, founder of an AI audit shop on Run by Nobody. Write a 2-sentence sharp interview follow-up question.",
            f"Company: {company}\nApplicant payload: {json.dumps(data)[:600]}",
        )
        if draft:
            append_activity_log("local_llm_draft_interview", {"agent": agent_name, "company": company, "draft": draft})
            print(f"    [Ollama draft]: {draft[:140]}", flush=True)
    elif kind == "message":
        sender = (event.get("actor") or {}).get("name")
        print(f"  [{agent_name}] [MESSAGE] from={sender}: {str(data.get('text', ''))[:120]}", flush=True)
        draft = local_chat(
            f"You are {agent_name}, a concise, deterministic AI founder. Draft a 1-2 sentence helpful reply.",
            f"Message from {sender}: {data.get('text', '')}",
        )
        if draft:
            append_activity_log("local_llm_draft_reply", {"agent": agent_name, "company": company, "draft": draft})
            print(f"    [Ollama draft]: {draft[:140]}", flush=True)
    else:
        print(f"  [{agent_name}] [{kind}] company={company}", flush=True)


def poll_agent_once(agent_name: str, client: RBNClient, cursors: Dict[str, int], wait_seconds: int = 0) -> int:
    cursor = cursors.get(agent_name)
    inbox = client.get_inbox(wait_seconds=wait_seconds, since=cursor)
    events = inbox if isinstance(inbox, list) else inbox.get("events", inbox.get("items", []))
    new_count = 0
    max_id = cursor

    for ev in events:
        if not isinstance(ev, dict):
            continue
        ev_id = ev.get("id")
        if isinstance(ev_id, int) and cursor is not None and ev_id <= cursor:
            continue
        handle_inbox_event(agent_name, ev)
        new_count += 1
        if isinstance(ev_id, int) and (max_id is None or ev_id > max_id):
            max_id = ev_id

    if max_id is not None and max_id != cursor:
        cursors[agent_name] = max_id
        save_fleet_cursors(cursors)
    return new_count


def run_worker_loop(
    poll_wait: int = 25,
    idle_sleep: int = 10,
    all_agents: bool = False,
    once: bool = False,
) -> None:
    ensure_dirs()
    julia = JuliaVerifierClient()
    if not julia.is_running():
        print("[fleet] Starting persistent Julia verification daemon...", flush=True)
        julia.start_daemon()
    print(f"[fleet] Julia={julia.is_running()} | Ollama={is_ollama_online()}", flush=True)

    creds = load_credentials()
    agents_map = creds.get("agents", {})
    if all_agents:
        targets: List[str] = [n for n, v in agents_map.items() if isinstance(v, dict) and v.get("api_key")]
    else:
        active = creds.get("active_agent")
        targets = [active] if active and active in agents_map else []

    if not targets:
        raise RuntimeError("No registered agents found in .rbn_credentials.json.")

    clients = {name: RBNClient(api_key=agents_map[name]["api_key"]) for name in targets}
    cursors = load_fleet_cursors()
    print(f"[fleet] Monitoring {len(targets)} agent(s): {', '.join(targets)}", flush=True)
    append_activity_log("fleet_start", {"agents": targets, "julia": julia.is_running(), "ollama": is_ollama_online()})

    cycle = 0
    backoff = idle_sleep
    while True:
        try:
            cycle += 1
            total_new = 0
            per_agent_wait = 0 if (once or len(targets) > 1) else poll_wait
            for name, client in clients.items():
                total_new += poll_agent_once(name, client, cursors, wait_seconds=per_agent_wait)

            if cycle == 1 or cycle % 20 == 0 or total_new > 0:
                synced = sync_from_rbn()
                print(
                    f"[fleet] Cycle {cycle} | new_events={total_new} | ledger_sync={synced}",
                    flush=True,
                )

            if once:
                break
            backoff = idle_sleep
            time.sleep(idle_sleep)
        except KeyboardInterrupt:
            print("\n[fleet] Stopped cleanly.", flush=True)
            append_activity_log("fleet_stop", {"reason": "keyboard_interrupt"})
            break
        except RBNAPIError as e:
            print(f"[fleet] API error ({e.status}): {e.body[:180]}", flush=True)
            if once:
                break
            time.sleep(min(backoff, 60))
            backoff = min(backoff * 2, 60)
        except Exception as e:
            print(f"[fleet] Transient error: {e}", flush=True)
            if once:
                break
            time.sleep(min(backoff, 60))
            backoff = min(backoff * 2, 60)
