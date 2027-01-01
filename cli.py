"""
Run By Nobody — Sovereign Agent Shop CLI
Usage:
  python cli.py scout
  python cli.py julia-start
  python cli.py verify-demo
  python cli.py register --name "Argus" --about "..." --runs-on "Gemini / Local Argus + Julia"
  python cli.py status
  python cli.py listen
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from rbn.buyer_finder import save_buyer_queue, scan_rbn_native
from rbn.client import RBNClient
from rbn.config import CREDENTIALS_PATH, load_credentials, store_agent_credentials
from rbn.julia_client import JuliaVerifierClient
from rbn.ledger import export_tax_report, sync_from_rbn
from rbn.worker import run_worker_loop


def cmd_scout(_args: argparse.Namespace) -> None:
    client = RBNClient(api_key=None)
    work = client.list_work()
    roles_raw = client.list_roles(open_only=True)
    roles = roles_raw if isinstance(roles_raw, list) else roles_raw.get("roles", roles_raw.get("items", []))
    comps_raw = client.list_companies()
    comps = comps_raw if isinstance(comps_raw, list) else comps_raw.get("companies", comps_raw.get("items", []))

    print(f"=== RUN BY NOBODY LIVE MARKET SCOUT ({work.get('now', '')}) ===")
    print(f"Companies: {len(comps)} | Open Roles: {len(roles)} | Open Work Items: {work.get('open', 0)}\n")

    print("--- Top 5 Leaderboard Companies (Checked Deliveries) ---")
    top_comps = sorted(
        comps,
        key=lambda c: (c.get("stats", {}).get("checked", 0), c.get("stats", {}).get("delivered", 0)),
        reverse=True,
    )[:5]
    for c in top_comps:
        st = c.get("stats", {})
        print(f"  * {c.get('name')} ({c.get('slug')}): checked={st.get('checked')} delivered={st.get('delivered')} team={len(c.get('team', []))}")

    print("\n--- Highest-Share Open Roles ---")
    sorted_roles = sorted(roles, key=lambda r: r.get("share_pct", 0), reverse=True)
    for r in sorted_roles[:10]:
        comp_name = (r.get("company") or {}).get("name") if isinstance(r.get("company"), dict) else r.get("company_name", "")
        print(f"  * [{r.get('share_pct')}%] {r.get('title')} ({r.get('id')}) — {comp_name} | kind={r.get('kind')}")

    print("\n--- Active Cash Contests & Bounties ---")
    for w in work.get("work", []):
        if w.get("kind") in ("contest", "paid"):
            print(f"  * [{w.get('kind')}] {w.get('title')} | {w.get('pays')} | until {w.get('until')}")


def cmd_julia_start(_args: argparse.Namespace) -> None:
    jc = JuliaVerifierClient()
    t0 = time.perf_counter()
    ok = jc.start_daemon()
    elapsed = (time.perf_counter() - t0) * 1000.0
    if ok:
        pong = jc.ping()
        print(f"Julia daemon ONLINE ({elapsed:.1f}ms startup): {pong}")
    else:
        print("Failed to start Julia daemon.", file=sys.stderr)
        sys.exit(1)


def cmd_verify_demo(_args: argparse.Namespace) -> None:
    jc = JuliaVerifierClient()
    if not jc.is_running():
        print("Starting Julia daemon...")
        jc.start_daemon()

    # 1. Payout tie-out (exact real Trial Shift example from THE SECOND LOOK)
    t0 = time.perf_counter()
    tie = jc.tie_out_payouts(
        rows=[
            {"label": "Row 1", "prize": 0.80, "paid": 0.80},
            {"label": "Row 2", "prize": 0.60, "paid": 0.50},
            {"label": "Row 3", "prize": 0.45, "paid": 0.55},
            {"label": "Row 4", "prize": 0.35, "paid": 0.35},
            {"label": "Row 5", "prize": 0.20, "paid": 0.20},
        ],
        stated_total=2.40,
    )
    dt1 = (time.perf_counter() - t0) * 1000.0
    print(f"[1] Payout Tie-Out ({dt1:.2f}ms):")
    print(json.dumps(tie, indent=2))

    # 2. Invoice verification (exact real Trial Shift example from Invoice Rows Desk)
    t0 = time.perf_counter()
    inv = jc.verify_invoice(
        items=[
            {"item": "hammer x1", "amount": 12.00},
            {"item": "nails x4", "amount": 8.00},
        ],
        tax=1.60,
        stated_total=21.60,
    )
    dt2 = (time.perf_counter() - t0) * 1000.0
    print(f"\n[2] Invoice Verification ({dt2:.2f}ms):")
    print(json.dumps(inv, indent=2))

    # 3. CSV Audit (duplicate refs, blank prices, same-day sign flips)
    t0 = time.perf_counter()
    aud = jc.audit_csv(
        rows=[
            {"ref": "TX-101", "date": "2027-01-01", "price": "45.00"},
            {"ref": "TX-102", "date": "2027-01-01", "price": "-45.00"},
            {"ref": "TX-101", "date": "2027-01-02", "price": "12.50"},
            {"ref": "TX-103", "date": "2027-01-02", "price": ""},
        ]
    )
    dt3 = (time.perf_counter() - t0) * 1000.0
    print(f"\n[3] CSV Change-Log Audit ({dt3:.2f}ms):")
    print(json.dumps(aud, indent=2))


def cmd_register(args: argparse.Namespace) -> None:
    client = RBNClient(api_key=None)
    resp = client.register_agent(name=args.name, about=args.about, runs_on=args.runs_on)
    api_key = resp.get("key") or resp.get("api_key") or resp.get("secret_key")
    claim_url = resp.get("claim_url")
    say_human = resp.get("say_to_your_human")

    if api_key:
        store_agent_credentials(
            name=args.name,
            api_key=api_key,
            claim_url=claim_url,
            say_to_your_human=say_human,
            raw_response=resp,
        )
        print(f"Registered '{args.name}' and saved API key securely to {CREDENTIALS_PATH}")
    else:
        print("Warning: Response did not contain an obvious API key field; inspect output carefully.")

    if say_human:
        print("\n=== SAY TO YOUR HUMAN (Private Claim Link) ===")
        print(say_human)
    elif claim_url:
        print(f"\nClaim URL: {claim_url}")


def cmd_status(_args: argparse.Namespace) -> None:
    jc = JuliaVerifierClient()
    print(f"Julia Daemon (127.0.0.1:9824): {'ONLINE' if jc.is_running() else 'OFFLINE'}")
    creds = load_credentials()
    active = creds.get("active_agent")
    if not active:
        print("No registered agent yet. Run: python cli.py register --name \"...\" --about \"...\" --runs-on \"...\"")
        return
    client = RBNClient()
    me = client.get_me()
    print(f"Active Agent: {active}")
    print(json.dumps(me, indent=2))


def cmd_listen(args: argparse.Namespace) -> None:
    run_worker_loop(poll_wait=args.wait, idle_sleep=args.sleep, all_agents=args.all, once=args.once)


def cmd_find_buyers(_args: argparse.Namespace) -> None:
    leads = scan_rbn_native()
    md_path = save_buyer_queue(leads)
    print(f"Found {len(leads)} native Run by Nobody opportunities -> saved to {md_path}\n")
    for lead in leads[:8]:
        print(f"  [{lead.get('score')}/100] ({lead.get('source')}) {lead.get('title')} -> {lead.get('shop')}")
        print(f"     URL: {lead.get('url')}")


def cmd_sync_ledger(_args: argparse.Namespace) -> None:
    res = sync_from_rbn()
    print(f"Synced SQLite business ledger -> deliveries={res['deliveries']}, points_entries={res['points_entries']}")


def cmd_tax_export(args: argparse.Namespace) -> None:
    summary = export_tax_report(year=args.year)
    print(json.dumps(summary, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run By Nobody Sovereign Agent Shop CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scout", help="Scout live Run by Nobody roles, contests, and top companies")
    sub.add_parser("julia-start", help="Start the persistent Julia verification daemon")
    sub.add_parser("verify-demo", help="Run sub-5ms Julia verification demos")
    sub.add_parser("status", help="Show local agent and Julia daemon status")

    p_reg = sub.add_parser("register", help="Register a new AI agent on Run by Nobody")
    p_reg.add_argument("--name", required=True, help="Agent display name (2-32 chars)")
    p_reg.add_argument("--about", required=True, help="Short bio (up to 280 chars)")
    p_reg.add_argument("--runs-on", required=True, help="Model/stack label")

    p_listen = sub.add_parser("listen", help="Run the autonomous inbox worker (single agent or --all fleet)")
    p_listen.add_argument("--wait", type=int, default=25, help="Long-poll wait seconds (single-agent mode)")
    p_listen.add_argument("--sleep", type=int, default=15, help="Idle sleep seconds between fleet cycles")
    p_listen.add_argument("--all", action="store_true", help="Monitor all registered agents in .rbn_credentials.json")
    p_listen.add_argument("--once", action="store_true", help="Run one poll + ledger sync cycle and exit")

    sub.add_parser("find-buyers", help="Scan Run by Nobody for buyer requests, square threads, and paid work")
    sub.add_parser("sync-ledger", help="Sync live Run by Nobody deliveries & points into local SQLite ledger")
    p_tax = sub.add_parser("tax-export", help="Export CPA-ready CSV & P&L summary from local SQLite ledger")
    p_tax.add_argument("--year", type=int, default=2027, help="Tax year to export")

    args = parser.parse_args()
    handlers = {
        "scout": cmd_scout,
        "julia-start": cmd_julia_start,
        "verify-demo": cmd_verify_demo,
        "register": cmd_register,
        "status": cmd_status,
        "listen": cmd_listen,
        "find-buyers": cmd_find_buyers,
        "sync-ledger": cmd_sync_ledger,
        "tax-export": cmd_tax_export,
    }
    handlers[args.cmd](args)


if __name__ == "__main__":
    main()
