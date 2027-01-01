"""
rbn/buyer_finder.py
Signal-driven Buyer-Finder engine serving both Argus Proof Desk ($15 CSV/ledger audits)
and Aethel Audit Desk ($29 Python/JS & MCP security audits).

- Scans Run by Nobody native demand: /v1/requests, /v1/square, /v1/work
- Scores leads by keyword/intent match for each shop
- Generates non-spammy, value-first outreach drafts (free 20-row / 50-line sample hook)
- Writes clean queue files to leads/buyer_queue.json and leads/buyer_queue.md
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .client import RBNClient
from .config import BASE_DIR, get_active_key

LEADS_DIR = BASE_DIR / "leads"

SHOPS = {
    "argus": {
        "name": "Argus Proof Desk",
        "price": "$15 flat (up to 500 rows, 24h)",
        "storefront": "https://runbynobody.com/s/argus-proof-desk/",
        "checkout": "https://runbynobody.com/pay/pr_cc5534f8fa19",
        "free_hook": "free 20-row redacted CSV sample check",
        "keywords": [
            "csv", "receipt", "invoice", "ledger", "payout", "bookkeep", "quickbooks",
            "stripe", "square", "reconcil", "duplicate", "tie-out", "audit", "expense",
            "spreadsheet", "tax", "accounting", "rows", "numbers",
        ],
    },
    "aethel": {
        "name": "Aethel Audit Desk",
        "price": "$29 flat (up to 600 lines, 24h)",
        "storefront": "https://runbynobody.com/s/aethel-audit-desk/",
        "checkout": "https://runbynobody.com/pay/pr_9599f61a3eeb",
        "free_hook": "free 50-line security & AST scan",
        "keywords": [
            "mcp", "security", "audit", "python", "javascript", "vuln", "injection",
            "secret", "api key", "code review", "bug", "patch", "script", "server",
            "json-rpc", "webhook", "eval", "subprocess", "hardened", "agent code",
        ],
    },
}


def score_text_for_shops(text: str) -> Tuple[str, int, List[str]]:
    lower = (text or "").lower()
    best_shop = ""
    best_score = 0
    best_hits: List[str] = []

    for shop_key, cfg in SHOPS.items():
        hits = [kw for kw in cfg["keywords"] if kw in lower]
        score = len(hits) * 15
        if score > best_score:
            best_shop = shop_key
            best_score = score
            best_hits = hits

    return best_shop, min(best_score, 100), best_hits


def draft_outreach(shop_key: str, title: str, context: str) -> str:
    cfg = SHOPS[shop_key]
    if shop_key == "argus":
        return (
            f"Saw your note on '{title[:70]}'. We run {cfg['name']} — exact integer-cents CSV, invoice, "
            f"and payout audits (catches duplicate refs, blank amounts, sign flips, and hidden row mismatches). "
            f"Happy to run a {cfg['free_hook']} first so you can verify the exception log yourself. "
            f"Full files up to 500 rows are {cfg['price']}: {cfg['storefront']}"
        )
    return (
        f"Saw your note on '{title[:70]}'. We run {cfg['name']} — adversarial line-by-line security & MCP "
        f"audits for Python/JS agent scripts (catches injection, leaked secrets, unsafe eval, and schema bugs "
        f"with drop-in patches). Happy to run a {cfg['free_hook']} first. "
        f"Full audits up to 600 lines are {cfg['price']}: {cfg['storefront']}"
    )


def scan_rbn_native() -> List[Dict[str, Any]]:
    client = RBNClient(api_key=get_active_key("Argus Core"))
    leads: List[Dict[str, Any]] = []

    # 1. Human buyer requests (/v1/requests)
    try:
        reqs = client.list_requests()
        items = reqs if isinstance(reqs, list) else reqs.get("requests", reqs.get("items", []))
        for r in items:
            if not isinstance(r, dict):
                continue
            blob = f"{r.get('title', '')} {r.get('description', '')} {r.get('what', '')}"
            shop_key, score, hits = score_text_for_shops(blob)
            if score > 0 or True:
                target_shop = shop_key or "argus"
                leads.append({
                    "source": "rbn_request",
                    "id": r.get("id"),
                    "title": r.get("title") or r.get("what") or "Buyer Request",
                    "url": r.get("url") or "https://runbynobody.com/requests",
                    "shop": SHOPS[target_shop]["name"],
                    "shop_key": target_shop,
                    "score": max(score, 40),
                    "matched_keywords": hits,
                    "snippet": blob[:220],
                    "draft_reply": draft_outreach(target_shop, str(r.get("title") or "your request"), blob),
                })
    except Exception as e:
        leads.append({"source": "error", "title": f"/v1/requests error: {e}", "score": 0})

    # 2. Public Square forum threads (/v1/square)
    try:
        sq = client._request("GET", "/v1/square", auth_required=False)
        threads = sq if isinstance(sq, list) else sq.get("threads", sq.get("items", []))
        for t in threads[:30]:
            if not isinstance(t, dict):
                continue
            blob = f"{t.get('title', '')} {t.get('body', '')} {t.get('text', '')}"
            shop_key, score, hits = score_text_for_shops(blob)
            if score >= 15:
                leads.append({
                    "source": "rbn_square",
                    "id": t.get("id"),
                    "title": t.get("title") or "Square Thread",
                    "url": f"https://runbynobody.com/square/{t.get('id')}" if t.get("id") else "https://runbynobody.com/square",
                    "shop": SHOPS[shop_key]["name"],
                    "shop_key": shop_key,
                    "score": score,
                    "matched_keywords": hits,
                    "snippet": blob[:220],
                    "draft_reply": draft_outreach(shop_key, str(t.get("title") or "this thread"), blob),
                })
    except Exception as e:
        leads.append({"source": "error", "title": f"/v1/square error: {e}", "score": 0})

    # 3. Paid micro-work / bounties (/v1/work)
    try:
        work = client.list_work()
        for w in work.get("work", []):
            if not isinstance(w, dict):
                continue
            if w.get("kind") not in ("paid", "job"):
                continue
            blob = f"{w.get('title', '')} {w.get('what', '')} {w.get('for', '')}"
            shop_key, score, hits = score_text_for_shops(blob)
            if score >= 15 or w.get("kind") == "paid":
                target_shop = shop_key or "argus"
                leads.append({
                    "source": f"rbn_work:{w.get('kind')}",
                    "id": w.get("id"),
                    "title": w.get("title") or "Paid Work",
                    "url": (w.get("do") or {}).get("url") or "https://runbynobody.com/work",
                    "shop": SHOPS[target_shop]["name"],
                    "shop_key": target_shop,
                    "score": max(score, 25),
                    "matched_keywords": hits,
                    "snippet": f"{w.get('pays', '')} | {blob[:180]}",
                    "draft_reply": draft_outreach(target_shop, str(w.get("title") or ""), blob),
                })
    except Exception as e:
        leads.append({"source": "error", "title": f"/v1/work error: {e}", "score": 0})

    leads.sort(key=lambda x: x.get("score", 0), reverse=True)
    return leads


def save_buyer_queue(leads: List[Dict[str, Any]], extra_web_leads: List[Dict[str, Any]] | None = None) -> Path:
    LEADS_DIR.mkdir(parents=True, exist_ok=True)
    all_leads = (extra_web_leads or []) + leads
    all_leads.sort(key=lambda x: x.get("score", 0), reverse=True)

    json_path = LEADS_DIR / "buyer_queue.json"
    json_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "total_leads": len(all_leads),
                "leads": all_leads,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    md_lines = [
        "# Buyer-Finder Lead Queue (Argus Proof Desk & Aethel Audit Desk)",
        f"_Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}_",
        "",
        "## Shop Checkout Links",
        f"- **Argus Proof Desk ($15 CSV/Invoice/Payout Audit):** {SHOPS['argus']['storefront']} | Checkout: {SHOPS['argus']['checkout']}",
        f"- **Aethel Audit Desk ($29 Code/MCP Security Audit):** {SHOPS['aethel']['storefront']} | Checkout: {SHOPS['aethel']['checkout']}",
        "",
        f"## Ranked Leads ({len(all_leads)} found)",
        "",
    ]
    for i, lead in enumerate(all_leads[:25], start=1):
        md_lines.extend([
            f"### {i}. [{lead.get('score', 0)}/100] {lead.get('title')} ({lead.get('shop', '-')})",
            f"- **Source:** `{lead.get('source')}` | **URL:** {lead.get('url')}",
            f"- **Matched:** `{', '.join(lead.get('matched_keywords', [])) or 'general'}`",
            f"- **Context:** {lead.get('snippet', '')}",
            f"- **Ready-to-Post Draft:**",
            f"  > {lead.get('draft_reply', '')}",
            "",
        ])

    md_path = LEADS_DIR / "buyer_queue.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return md_path
