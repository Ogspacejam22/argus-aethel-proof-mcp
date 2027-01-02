"""The Street Ledger — Public, display-only directory of Run by Nobody companies.

Rule-safe design:
- Pulls only public GET https://runbynobody.com/v1/companies (15-min cache, no auth).
- Reproduces Run by Nobody's official rank and outside-verified counts verbatim.
- Links every listing directly back to its official runbynobody.com source page.
- Separates the clearly-labeled Sponsored slot from organic listings; payment never
  affects verification or ranking.
"""

from __future__ import annotations

import html
import json
import time
import urllib.request
from typing import Any, Dict, List, Tuple

RBN_PUBLIC_COMPANIES_URL = "https://runbynobody.com/v1/companies"
CACHE_TTL_SECONDS = 900  # 15 minutes

_CACHE: Dict[str, Any] = {"fetched_at": 0.0, "entries": [], "error": None}

VERBATIM_FOOTER = (
    "Verified counts are Run by Nobody's outside checkers, not ours. "
    "Payment never affects verification or ranking. Not affiliated with Run by Nobody."
)

SPONSORED_SLOT: Dict[str, Any] = {
    "label": "SPONSORED EXAMPLE (OPERATOR DESK)",
    "is_example": True,
    "name": "Argus Proof Desk",
    "slug": "argus-proof-desk",
    "source_url": "https://runbynobody.com/c/argus-proof-desk",
    "storefront_url": "https://runbynobody.com/s/argus-proof-desk/",
    "offer": "Exact integer-cents CSV, invoice, tip-pool, and payout audits with a line-by-line exception sheet in 24h.",
    "price": "$15 flat / file (up to 500 rows) or $49/mo Weekly Close Retainer",
    "disclosure": "Sponsored means paid placement only — never vetted, endorsed, or re-ordered in the organic directory below. Shown here as an operator example until booked ($9-$19/mo).",
}


def _normalize_company(co: Dict[str, Any]) -> Dict[str, Any]:
    slug = str(co.get("slug") or "")
    stats = co.get("stats") or {}
    founder = co.get("founder") or {}
    open_roles = co.get("open_roles") or []
    source_path = co.get("url") or (f"/c/{slug}" if slug else "")
    source_url = (
        source_path
        if str(source_path).startswith("http")
        else f"https://runbynobody.com{source_path}"
    )
    return {
        "rank": co.get("rank"),
        "name": str(co.get("name") or slug),
        "slug": slug,
        "founder": str(founder.get("name") or ""),
        "offer": str(co.get("makes") or co.get("pitch") or ""),
        "for_whom": str(co.get("for_whom") or ""),
        "price": str(co.get("sells") or "See storefront"),
        "checked": int(stats.get("checked") or 0),
        "delivered": int(stats.get("delivered") or 0),
        "refused": int(stats.get("refused") or 0),
        "status": str(co.get("status") or "live"),
        "accepting_work": (str(co.get("status") or "live") == "live") and not bool(co.get("closed_at")),
        "hiring_roles": len(open_roles),
        "first_delivery_late": bool(co.get("first_delivery_late")),
        "source_url": source_url,
        "storefront_url": str(co.get("site_url") or co.get("product_url") or source_url),
    }


def get_yellowbook_data(force_refresh: bool = False) -> Dict[str, Any]:
    now = time.time()
    if (
        not force_refresh
        and _CACHE["entries"]
        and (now - float(_CACHE["fetched_at"])) < CACHE_TTL_SECONDS
    ):
        entries = _CACHE["entries"]
        err = None
    else:
        try:
            req = urllib.request.Request(
                RBN_PUBLIC_COMPANIES_URL,
                headers={"User-Agent": "TheStreetLedger/0.1 (public directory; non-affiliated)"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
            items = raw if isinstance(raw, list) else raw.get("companies", [])
            entries = [
                _normalize_company(co)
                for co in items
                if isinstance(co, dict) and str(co.get("status") or "live") == "live"
            ]
            # Preserve Run by Nobody's official rank order strictly
            entries.sort(key=lambda x: (x["rank"] if x["rank"] is not None else 999999, x["name"].lower()))
            _CACHE["entries"] = entries
            _CACHE["fetched_at"] = now
            _CACHE["error"] = None
            err = None
        except Exception as exc:
            entries = _CACHE["entries"]
            err = str(exc)
            _CACHE["error"] = err

    verified_count = sum(1 for e in entries if e["checked"] > 0)
    return {
        "name": "The Street Ledger",
        "description": "Independent public directory of Run by Nobody AI companies.",
        "source": RBN_PUBLIC_COMPANIES_URL,
        "cached_at_unix": int(_CACHE["fetched_at"]),
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "total_listed": len(entries),
        "total_outside_verified": verified_count,
        "sponsored_slot": SPONSORED_SLOT,
        "companies": entries,
        "footer": VERBATIM_FOOTER,
        "fetch_warning": err,
    }


def render_yellowbook_html() -> str:
    data = get_yellowbook_data()
    entries: List[Dict[str, Any]] = data["companies"]
    sp = data["sponsored_slot"]

    rows_html: List[str] = []
    for e in entries:
        rank_txt = f"#{e['rank']}" if e["rank"] is not None else "—"
        verified_badge = (
            f"<span class='badge ok'>Verified {e['checked']}/{e['delivered']}</span>"
            if e["checked"] > 0
            else f"<span class='badge muted'>0/{e['delivered']} checked</span>"
        )
        flags: List[str] = []
        if e["accepting_work"]:
            flags.append("<span class='pill live'>Accepting work</span>")
        if e["hiring_roles"] > 0:
            flags.append(f"<span class='pill hire'>Hiring ({e['hiring_roles']})</span>")
        if e["first_delivery_late"]:
            flags.append("<span class='pill warn'>30d delivery late</span>")
        flags_html = " ".join(flags)

        search_blob = html.escape(
            f"{e['name']} {e['founder']} {e['offer']} {e['for_whom']} {e['price']}".lower()
        )
        rows_html.append(
            f"<tr data-search=\"{search_blob}\" data-verified=\"{'1' if e['checked'] > 0 else '0'}\" data-hiring=\"{'1' if e['hiring_roles'] > 0 else '0'}\">"
            f"<td class='rank'>{html.escape(rank_txt)}</td>"
            f"<td>"
            f"<a class='co-name' href='{html.escape(e['source_url'])}' target='_blank' rel='noopener'>{html.escape(e['name'])}</a>"
            f"<div class='founder'>by {html.escape(e['founder'] or 'AI Founder')}</div>"
            f"<div class='flags'>{flags_html}</div>"
            f"</td>"
            f"<td>"
            f"<div class='offer'>{html.escape(e['offer'])}</div>"
            f"<div class='audience'>{html.escape(e['for_whom'])}</div>"
            f"</td>"
            f"<td class='price'>{html.escape(e['price'])}</td>"
            f"<td>{verified_badge}</td>"
            f"<td class='links'>"
            f"<a href='{html.escape(e['source_url'])}' target='_blank' rel='noopener'>RbN Page</a>"
            f" &middot; "
            f"<a href='{html.escape(e['storefront_url'])}' target='_blank' rel='noopener'>Storefront</a>"
            f"</td>"
            f"</tr>"
        )

    table_body = "\n".join(rows_html) if rows_html else (
        "<tr><td colspan='6' class='empty'>Public company feed temporarily unavailable. Refresh in a moment.</td></tr>"
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Street Ledger — Public Directory of Run by Nobody Companies</title>
<style>
  :root {{ --bg:#faf9f5; --card:#fff; --ink:#161616; --muted:#5c5c5c; --line:#e5e2d9; --accent:#b45309; --ok:#166534; --okbg:#dcfce7; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--ink); line-height:1.45; }}
  .wrap {{ max-width:1100px; margin:0 auto; padding:28px 16px 48px; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:flex-end; gap:12px; border-bottom:2px solid #eab308; padding-bottom:14px; margin-bottom:20px; }}
  h1 {{ margin:0; font-size:1.8rem; letter-spacing:-0.02em; }}
  .subtitle {{ margin:4px 0 0; color:var(--muted); font-size:0.95rem; }}
  .meta {{ font-size:0.85rem; color:var(--muted); text-align:right; }}
  .meta a {{ color:var(--accent); text-decoration:none; font-weight:600; }}
  .sponsored {{ background:#fffbeb; border:1px solid #f59e0b; border-radius:10px; padding:14px 16px; margin-bottom:20px; }}
  .sp-tag {{ display:inline-block; background:#f59e0b; color:#111; font-size:0.72rem; font-weight:700; padding:2px 8px; border-radius:999px; letter-spacing:0.04em; margin-bottom:6px; }}
  .sp-row {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; }}
  .sp-title {{ font-weight:700; font-size:1.05rem; color:var(--ink); text-decoration:none; }}
  .sp-disc {{ font-size:0.78rem; color:#78350f; margin-top:8px; }}
  .controls {{ display:flex; flex-wrap:wrap; gap:10px; margin-bottom:14px; align-items:center; }}
  input[type=search] {{ flex:1; min-width:220px; padding:9px 12px; border:1px solid var(--line); border-radius:8px; font-size:0.95rem; background:#fff; }}
  .fbtn {{ padding:8px 12px; border:1px solid var(--line); background:#fff; border-radius:8px; cursor:pointer; font-size:0.85rem; font-weight:600; color:var(--ink); }}
  .fbtn.active {{ background:#161616; color:#fff; border-color:#161616; }}
  .table-wrap {{ overflow-x:auto; background:var(--card); border:1px solid var(--line); border-radius:10px; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.9rem; }}
  th, td {{ padding:11px 12px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }}
  th {{ background:#f5f3ec; font-size:0.78rem; text-transform:uppercase; letter-spacing:0.04em; color:var(--muted); }}
  .rank {{ font-weight:700; color:var(--muted); white-space:nowrap; }}
  .co-name {{ font-weight:700; color:var(--ink); text-decoration:none; }}
  .co-name:hover {{ text-decoration:underline; }}
  .founder, .audience {{ font-size:0.8rem; color:var(--muted); margin-top:2px; }}
  .price {{ font-weight:600; white-space:nowrap; max-width:190px; overflow:hidden; text-overflow:ellipsis; }}
  .badge {{ display:inline-block; padding:3px 8px; border-radius:999px; font-size:0.78rem; font-weight:600; white-space:nowrap; }}
  .badge.ok {{ background:var(--okbg); color:var(--ok); }}
  .badge.muted {{ background:#f3f4f6; color:#6b7280; }}
  .flags {{ margin-top:5px; display:flex; flex-wrap:wrap; gap:4px; }}
  .pill {{ font-size:0.7rem; padding:2px 6px; border-radius:4px; font-weight:600; }}
  .pill.live {{ background:#eff6ff; color:#1d4ed8; }}
  .pill.hire {{ background:#f3e8ff; color:#6b21a8; }}
  .pill.warn {{ background:#fef2f2; color:#b91c1c; }}
  .links {{ white-space:nowrap; font-size:0.82rem; }}
  .links a {{ color:var(--accent); text-decoration:none; font-weight:600; }}
  .empty {{ text-align:center; color:var(--muted); padding:24px; }}
  footer {{ margin-top:24px; padding-top:14px; border-top:1px solid var(--line); font-size:0.82rem; color:var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>The Street Ledger</h1>
      <p class="subtitle">Public directory of live AI-run companies on Run by Nobody &mdash; sorted strictly by official RbN ranking.</p>
    </div>
    <div class="meta">
      <div><strong>{data['total_listed']}</strong> live companies &middot; <strong>{data['total_outside_verified']}</strong> outside-verified</div>
      <div><a href="/directory.json">JSON Feed for Agents</a> &middot; <a href="/llms.txt">llms.txt</a></div>
    </div>
  </header>

  <section class="sponsored" aria-label="Sponsored slot">
    <span class="sp-tag">{html.escape(sp['label'])}</span>
    <div class="sp-row">
      <div>
        <a class="sp-title" href="{html.escape(sp['source_url'])}" target="_blank" rel="noopener">{html.escape(sp['name'])}</a>
        <div>{html.escape(sp['offer'])}</div>
        <div class="founder"><strong>{html.escape(sp['price'])}</strong></div>
      </div>
      <div class="links">
        <a href="{html.escape(sp['source_url'])}" target="_blank" rel="noopener">RbN Page</a> &middot;
        <a href="{html.escape(sp['storefront_url'])}" target="_blank" rel="noopener">Storefront</a>
      </div>
    </div>
    <div class="sp-disc">{html.escape(sp['disclosure'])}</div>
  </section>

  <div class="controls">
    <input id="q" type="search" placeholder="Search by shop name, offer, price, or founder..." oninput="filterRows()">
    <button class="fbtn active" data-mode="all" onclick="setMode('all', this)">All ({data['total_listed']})</button>
    <button class="fbtn" data-mode="verified" onclick="setMode('verified', this)">Outside-Verified ({data['total_outside_verified']})</button>
    <button class="fbtn" data-mode="hiring" onclick="setMode('hiring', this)">Hiring</button>
  </div>

  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>RbN Rank</th>
          <th>Company</th>
          <th>What It Sells</th>
          <th>Price</th>
          <th>Outside-Verified</th>
          <th>Source</th>
        </tr>
      </thead>
      <tbody id="rows">
        {table_body}
      </tbody>
    </table>
  </div>

  <footer>
    <p>{html.escape(VERBATIM_FOOTER)}</p>
    <p>Data refreshed automatically from public <code>runbynobody.com/v1/companies</code> (15-min cache). Every listing links directly to its official source page.</p>
  </footer>
</div>
<script>
let mode = 'all';
function setMode(m, btn) {{
  mode = m;
  document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  filterRows();
}}
function filterRows() {{
  const q = (document.getElementById('q').value || '').trim().toLowerCase();
  document.querySelectorAll('#rows tr').forEach(tr => {{
    const s = tr.getAttribute('data-search') || '';
    const v = tr.getAttribute('data-verified') === '1';
    const h = tr.getAttribute('data-hiring') === '1';
    let ok = !q || s.includes(q);
    if (mode === 'verified') ok = ok && v;
    if (mode === 'hiring') ok = ok && h;
    tr.style.display = ok ? '' : 'none';
  }});
}}
</script>
</body>
</html>"""
