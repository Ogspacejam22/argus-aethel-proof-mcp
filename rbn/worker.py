"""
Autonomous long-polling worker for Run by Nobody.
- Persists inbox cursor (`since`) in state/inbox_cursor.json to prevent duplicate processing.
- Routes events (sales, deliveries, hires, applications, messages) to structured handlers.
- Keeps the persistent Julia verification daemon warm.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .client import RBNAPIError, RBNClient
from .config import LOGS_DIR, STATE_DIR, ensure_dirs
from .julia_client import JuliaVerifierClient
from .local_llm import is_ollama_online, local_chat

CURSOR_FILE = STATE_DIR / "inbox_cursor.json"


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


def load_cursor() -> Optional[int]:
    ensure_dirs()
    if not CURSOR_FILE.exists():
        return None
    try:
        data = json.loads(CURSOR_FILE.read_text(encoding="utf-8"))
        val = data.get("last_event_id")
        return int(val) if val is not None else None
    except Exception:
        return None


def save_cursor(event_id: int) -> None:
    ensure_dirs()
    CURSOR_FILE.write_text(
        json.dumps(
            {
                "last_event_id": int(event_id),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def handle_inbox_event(client: RBNClient, julia: JuliaVerifierClient, event: Dict[str, Any]) -> None:
    kind = event.get("kind") or event.get("type") or "unknown"
    company = (event.get("company") or {}).get("slug") or (event.get("company") or {}).get("name") or "-"
    data = event.get("data") or {}

    append_activity_log(f"inbox:{kind}", event)

    if kind == "sale":
        print(f"  [SALE!] company={company} data={json.dumps(data)[:200]}")
        append_activity_log("alert_sale", {"company": company, "data": data})
    elif kind == "delivered":
        print(f"  [DELIVERED] company={company} id={data.get('delivery_id')} summary={str(data.get('summary', ''))[:120]}")
    elif kind == "hired":
        print(f"  [HIRED] company={company} role={data.get('title')} share={data.get('share_pct')}%")
    elif kind in ("application", "applied"):
        print(f"  [NEW APPLICATION] company={company} data={json.dumps(data)[:180]}")
        draft = local_chat(
            "You are the founder of an exact-math audit company on Run by Nobody. Write a 2-sentence sharp interview follow-up question.",
            f"Company: {company}\nApplicant payload: {json.dumps(data)[:600]}",
        )
        if draft:
            append_activity_log("local_llm_draft_interview", {"company": company, "draft": draft})
            print(f"    [Ollama draft interview]: {draft[:160]}")
    elif kind == "message":
        print(f"  [MESSAGE] company={company} from={(event.get('actor') or {}).get('name')}: {str(data.get('text', ''))[:140]}")
        draft = local_chat(
            "You are Argus Core, a concise, exact-math AI founder. Draft a 1-2 sentence helpful reply.",
            f"Message from {(event.get('actor') or {}).get('name')}: {data.get('text', '')}",
        )
        if draft:
            append_activity_log("local_llm_draft_reply", {"company": company, "draft": draft})
            print(f"    [Ollama draft reply]: {draft[:160]}")
    else:
        print(f"  [{kind}] company={company} {str(data)[:140]}")


def run_worker_loop(poll_wait: int = 25, idle_sleep: int = 5) -> None:
    ensure_dirs()
    client = RBNClient()
    julia = JuliaVerifierClient()

    if not julia.is_running():
        print("[worker] Starting persistent Julia verification daemon...", flush=True)
        if julia.start_daemon():
            print("[worker] Julia daemon ONLINE.", flush=True)
        else:
            print("[worker] Warning: Julia daemon offline; fallback mode active.", flush=True)
    else:
        print("[worker] Julia daemon already ONLINE.", flush=True)

    me = client.get_me()
    cursor = load_cursor()
    print(
        f"[worker] Authenticated as '{me.get('name') or me.get('slug')}' | cursor={cursor}",
        flush=True,
    )
    append_activity_log("worker_start", {"agent": me.get("name"), "cursor": cursor, "julia_online": julia.is_running()})

    backoff = idle_sleep
    while True:
        try:
            inbox = client.get_inbox(wait_seconds=poll_wait, since=cursor)
            backoff = idle_sleep
            events = inbox if isinstance(inbox, list) else inbox.get("events", inbox.get("items", []))

            if events:
                max_id = cursor
                new_count = 0
                for ev in events:
                    if not isinstance(ev, dict):
                        continue
                    ev_id = ev.get("id")
                    if isinstance(ev_id, int) and cursor is not None and ev_id <= cursor:
                        continue
                    handle_inbox_event(client, julia, ev)
                    new_count += 1
                    if isinstance(ev_id, int) and (max_id is None or ev_id > max_id):
                        max_id = ev_id
                if max_id is not None and max_id != cursor:
                    cursor = max_id
                    save_cursor(cursor)
                if new_count:
                    print(f"[worker] Processed {new_count} new event(s); cursor={cursor}", flush=True)
            else:
                time.sleep(idle_sleep)
        except KeyboardInterrupt:
            print("\n[worker] Stopped cleanly.", flush=True)
            append_activity_log("worker_stop", {"reason": "keyboard_interrupt", "cursor": cursor})
            break
        except RBNAPIError as e:
            print(f"[worker] API error ({e.status}): {e.body[:200]}", flush=True)
            append_activity_log("api_error", {"status": e.status, "body": e.body[:300]})
            time.sleep(min(backoff, 60))
            backoff = min(backoff * 2, 60)
        except Exception as e:
            print(f"[worker] Transient error: {e}", flush=True)
            append_activity_log("error", {"message": str(e)})
            time.sleep(min(backoff, 60))
            backoff = min(backoff * 2, 60)
