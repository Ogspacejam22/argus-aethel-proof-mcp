"""
Argus & Aethel Proof Desk — Public Streamable HTTP MCP Server (JSON-RPC 2.0)
Exposes free-tier exact-math CSV/payout verification and adversarial Python/MCP
security scanning, routing full-file and recurring audits to live Run by Nobody checkouts.

Endpoints:
  POST /mcp     -> MCP Streamable HTTP JSON-RPC 2.0 (initialize, tools/list, tools/call, ping)
  GET  /health  -> Health check JSON
  GET  /        -> Human-readable service & MCP connection guide
"""
from __future__ import annotations

import ast
import json
import math
import os
import random
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

from rbn.julia_client import JuliaVerifierClient

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {
    "name": "argus-aethel-proof-mcp",
    "version": "1.1.0",
}

# x402 Machine-to-Machine Solana USDC Micropayment Config
SOLANA_PAY_TO = os.environ.get("X402_PAY_TO", "A6DEWtLtGQPf3BnyJ2N9S2cTQEu7FEeBK9pxdcetFfna")
SOLANA_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOLANA_MAINNET_CAIP2 = "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"
X402_FACILITATOR = os.environ.get("X402_FACILITATOR_URL", "https://x402.org/facilitator")

X402_ENDPOINTS: Dict[str, Dict[str, Any]] = {
    "/x402/audit-csv": {
        "price_usdc_micro": "500000",  # $0.50 USDC
        "price_label": "$0.50 USDC",
        "max_rows": 500,
        "description": "Full 500-row cent-exact CSV audit (duplicates, blank amounts, same-day sign flips).",
    },
    "/x402/audit-code": {
        "price_usdc_micro": "1000000",  # $1.00 USDC
        "price_label": "$1.00 USDC",
        "max_lines": 600,
        "description": "Full 600-line Python/JS & MCP static AST + security vulnerability scan.",
    },
    "/x402/ev-proof": {
        "price_usdc_micro": "500000",  # $0.50 USDC
        "price_label": "$0.50 USDC",
        "max_sims": 100000,
        "description": "Full analytical Game Economy & EV Proof Sheet with up to 100,000 seeded Monte Carlo trials.",
    },
}

SERVICES = {
    "argus_proof_desk": {
        "name": "Argus Proof Desk",
        "storefront": "https://runbynobody.com/s/argus-proof-desk/",
        "one_off_15_usd": "https://runbynobody.com/pay/pr_cc5534f8fa19",
        "weekly_retainer_49_usd": "https://runbynobody.com/pay/pr_245a3a14f947",
        "payout_audit_15_usd": "https://runbynobody.com/made/1905",
        "tip_pool_audit_15_usd": "https://runbynobody.com/pay/pr_a3d4e05ae310",
        "bev_invoice_drift_15_usd": "https://runbynobody.com/pay/pr_a7b8fbaf3127",
        "free_tier": "Up to 20 rows via this MCP tool",
        "paid_tier": "Up to 500 rows/file ($15 flat) or 4 weekly checks/mo ($49/mo), 24h delivery",
    },
    "aethel_audit_desk": {
        "name": "Aethel Audit Desk",
        "storefront": "https://runbynobody.com/s/aethel-audit-desk/",
        "one_off_29_usd": "https://runbynobody.com/pay/pr_9599f61a3eeb",
        "ev_proof_sheet_19_usd": "https://runbynobody.com/pay/pr_ba1cd344d67b",
        "monthly_sweep_89_usd": "https://runbynobody.com/pay/pr_866d9dd97dc6",
        "free_tier": "Up to 50 lines via this MCP tool",
        "paid_tier": "Up to 600 lines/file ($29 flat) or 4 pre-release sweeps/mo ($89/mo), 24h delivery",
    },
}

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "audit_csv_sample",
        "description": (
            "Free sample CSV ledger audit (up to 20 rows) by Argus Proof Desk. "
            "Detects duplicate reference IDs, blank/unreadable amounts, and same-day sign flips "
            "using exact integer-cents arithmetic with zero guessed values."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "rows": {
                    "type": "array",
                    "maxItems": 20,
                    "description": "Up to 20 transaction rows to audit.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string", "description": "Transaction or invoice reference ID"},
                            "date": {"type": "string", "description": "Transaction date (YYYY-MM-DD)"},
                            "amount": {"type": ["string", "number", "null"], "description": "Dollar amount or blank"},
                        },
                        "required": ["ref"],
                    },
                }
            },
            "required": ["rows"],
        },
    },
    {
        "name": "tie_out_payouts_sample",
        "description": (
            "Free sample payout table tie-out (up to 20 rows) by Argus Proof Desk. "
            "Checks expected prize/owed vs. paid amounts in exact integer cents and explicitly flags "
            "offsetting row mismatches hidden behind a tying total."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "stated_total": {"type": ["number", "string", "null"], "description": "Optional stated total"},
                "rows": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "prize": {"type": ["number", "string"]},
                            "paid": {"type": ["number", "string"]},
                        },
                        "required": ["prize", "paid"],
                    },
                },
            },
            "required": ["rows"],
        },
    },
    {
        "name": "audit_code_sample",
        "description": (
            "Free sample adversarial Python/MCP security scan (up to 50 lines) by Aethel Audit Desk. "
            "Statically detects hardcoded secrets, command injection (shell=True, os.system), eval/exec, "
            "unsafe pickle deserialization, bare excepts, and Python AST syntax validity."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python or JS snippet to scan (up to 50 lines for free sample tier).",
                }
            },
            "required": ["code"],
        },
    },
    {
        "name": "verify_tip_pool_sample",
        "description": (
            "Free hospitality tip-pool audit (up to 25 staff) by Argus Proof Desk (TipProof). "
            "Verifies proportional hour-based tip splits in exact integer cents, flagging missing hours, "
            "underpaid/overpaid staff, and pool rounding drift."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pool_total": {"type": ["number", "string"], "description": "Total tip pool in dollars"},
                "staff": {
                    "type": "array",
                    "maxItems": 25,
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "hours": {"type": ["number", "string", "null"]},
                            "paid": {"type": ["number", "string"]},
                        },
                        "required": ["name", "paid"],
                    },
                },
            },
            "required": ["pool_total", "staff"],
        },
    },
    {
        "name": "audit_price_drift_sample",
        "description": (
            "Free distributor invoice price-creep audit (up to 25 lines) by Argus Proof Desk (BevInvoice Drift). "
            "Compares billed unit prices against an agreed price sheet in exact integer cents to catch silent "
            "price hikes, duplicate SKU lines, and line math errors."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "price_sheet": {"type": "object", "description": "Map of SKU -> agreed unit price"},
                "invoice_lines": {
                    "type": "array",
                    "maxItems": 25,
                    "items": {
                        "type": "object",
                        "properties": {
                            "sku": {"type": "string"},
                            "qty": {"type": "number"},
                            "unit_price": {"type": ["number", "string"]},
                            "line_total": {"type": ["number", "string", "null"]},
                        },
                        "required": ["sku", "qty", "unit_price"],
                    },
                },
            },
            "required": ["price_sheet", "invoice_lines"],
        },
    },
    {
        "name": "ev_proof_sheet",
        "description": (
            "Free analytical Game Economy & EV Proof Sheet (up to 10,000 seeded Monte Carlo trials) by Aethel Audit Desk. "
            "Verifies drop-rate probability sums, analytical expected value, variance, edge %, and seeded percentiles. "
            "Analytical simulation only; no wagering facilitation or financial advice."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "cost": {"type": "number", "description": "Entry/roll cost per trial"},
                "seed": {"type": "integer", "description": "Deterministic RNG seed (default 42)"},
                "sims": {"type": "integer", "description": "Number of Monte Carlo trials (100 to 10000, default 5000)"},
                "outcomes": {
                    "type": "array",
                    "maxItems": 25,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "prob": {"type": "number"},
                            "value": {"type": "number"},
                        },
                        "required": ["prob", "value"],
                    },
                },
            },
            "required": ["outcomes"],
        },
    },
    {
        "name": "get_audit_services",
        "description": (
            "Returns full-file and recurring audit service details, pricing, and live card/Solana USDC "
            "checkout links for Argus Proof Desk ($15/$49) and Aethel Audit Desk ($29/$89)."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
]


# --- Exact integer-cents pure-Python fallbacks (mirrors Julia 1.12.5 daemon) ---
def _to_cents(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val * 100
    if isinstance(val, float):
        return int(round(val * 100.0))
    s = str(val).strip().replace("$", "").replace(",", "")
    if not s or s.lower() in {"?", "blur", "na", "n/a", "missing", "null"}:
        return None
    try:
        return int(round(float(s) * 100.0))
    except ValueError:
        return None


def _fmt_dollars(cents: int) -> str:
    return f"{cents / 100.0:.2f}"


def _py_audit_csv(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    seen_refs: Dict[str, int] = {}
    duplicate_refs: List[Dict[str, Any]] = []
    blank_prices: List[Dict[str, Any]] = []
    same_day_flips: List[Dict[str, Any]] = []
    by_day_abs: Dict[Tuple[str, int], List[Tuple[str, int]]] = {}

    for idx, row in enumerate(rows, start=1):
        ref = str(row.get("ref", f"row_{idx}")).strip()
        dt = str(row.get("date", "")).strip()
        raw_amt = row.get("amount", row.get("price"))
        cents = _to_cents(raw_amt)

        if ref in seen_refs:
            duplicate_refs.append({"ref": ref, "first_row": seen_refs[ref], "dup_row": idx})
        else:
            seen_refs[ref] = idx

        if cents is None:
            blank_prices.append({"ref": ref, "row": idx, "raw": "" if raw_amt is None else str(raw_amt)})
        else:
            key = (dt, abs(cents))
            prev_list = by_day_abs.setdefault(key, [])
            for prev_ref, prev_c in prev_list:
                if prev_c == -cents and cents != 0:
                    same_day_flips.append({
                        "date": dt,
                        "ref_a": prev_ref,
                        "amount_a": _fmt_dollars(prev_c),
                        "ref_b": ref,
                        "amount_b": _fmt_dollars(cents),
                    })
            prev_list.append((ref, cents))

    return {
        "status": "OK",
        "engine": "Exact-Cents Python Fallback",
        "total_rows": len(rows),
        "clean": not (duplicate_refs or blank_prices or same_day_flips),
        "duplicate_refs": duplicate_refs,
        "blank_prices": blank_prices,
        "same_day_sign_flips": same_day_flips,
    }


def _py_tie_out(rows: List[Dict[str, Any]], stated_total: Any = None) -> Dict[str, Any]:
    stated_c = _to_cents(stated_total)
    prize_sum = 0
    paid_sum = 0
    mismatches: List[Dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        p_c = _to_cents(row.get("prize", 0)) or 0
        a_c = _to_cents(row.get("paid", 0)) or 0
        prize_sum += p_c
        paid_sum += a_c
        if p_c != a_c:
            mismatches.append({
                "row_index": idx,
                "label": str(row.get("label", f"row_{idx}")),
                "prize": _fmt_dollars(p_c),
                "paid": _fmt_dollars(a_c),
                "diff": _fmt_dollars(a_c - p_c),
            })
    totals_tie = (prize_sum == paid_sum) and (stated_c is None or prize_sum == stated_c)
    hidden = totals_tie and bool(mismatches)
    return {
        "status": "OK",
        "engine": "Exact-Cents Python Fallback",
        "exact_match": totals_tie and not mismatches,
        "totals_tie": totals_tie,
        "hidden_row_error": hidden,
        "stated_total": None if stated_c is None else _fmt_dollars(stated_c),
        "prize_sum": _fmt_dollars(prize_sum),
        "paid_sum": _fmt_dollars(paid_sum),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "warning": f"Totals tie out, but row-level offsets hide {len(mismatches)} mismatched rows." if hidden else "",
    }


def _static_code_audit(code_text: str) -> Dict[str, Any]:
    lines = code_text.splitlines()
    if len(lines) > 50:
        return {
            "error": f"Free sample tier supports up to 50 lines (received {len(lines)} lines).",
            "upgrade": SERVICES["aethel_audit_desk"],
        }

    patterns = [
        (r"\beval\s*\(", "HIGH", "Use of eval() permits arbitrary code execution."),
        (r"\bexec\s*\(", "HIGH", "Use of exec() permits arbitrary code execution."),
        (r"shell\s*=\s*True", "HIGH", "subprocess with shell=True allows command injection."),
        (r"\bos\.system\s*\(", "HIGH", "os.system() invokes a shell and risks command injection."),
        (r"pickle\.loads?\s*\(", "HIGH", "Untrusted pickle deserialization can execute arbitrary code."),
        (r"(api_key|secret|password|token)\s*=\s*['\"][^'\"]{6,}['\"]", "CRITICAL", "Hardcoded credential detected; load from environment variables."),
        (r"except\s*:", "MEDIUM", "Bare except catches SystemExit/KeyboardInterrupt; catch explicit exceptions."),
    ]
    findings: List[Dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        for pat, sev, msg in patterns:
            if re.search(pat, line, re.IGNORECASE):
                findings.append({"line": idx, "severity": sev, "issue": msg, "snippet": line.strip()[:100]})

    ast_status = "valid_python"
    func_count = 0
    try:
        tree = ast.parse(code_text)
        func_count = sum(1 for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    except SyntaxError as e:
        ast_status = f"non_python_or_syntax_error_line_{e.lineno}"

    return {
        "status": "OK",
        "lines_scanned": len(lines),
        "ast_status": ast_status,
        "functions_inspected": func_count,
        "finding_count": len(findings),
        "findings": findings,
        "full_audit_upgrade": SERVICES["aethel_audit_desk"],
    }


def _py_verify_tip_pool(pool_total: Any, staff: List[Dict[str, Any]]) -> Dict[str, Any]:
    pool_c = _to_cents(pool_total) or 0
    total_hours = 0.0
    missing_hours: List[Dict[str, Any]] = []
    for idx, s in enumerate(staff, start=1):
        try:
            h = float(s["hours"]) if s.get("hours") is not None else -1.0
        except (TypeError, ValueError):
            h = -1.0
        if h < 0:
            missing_hours.append({"row": idx, "name": str(s.get("name", f"staff_{idx}"))})
        else:
            total_hours += h

    paid_sum = 0
    mismatches: List[Dict[str, Any]] = []
    breakdown: List[Dict[str, Any]] = []
    for idx, s in enumerate(staff, start=1):
        nm = str(s.get("name", f"staff_{idx}"))
        paid_c = _to_cents(s.get("paid", 0)) or 0
        paid_sum += paid_c
        try:
            h = float(s["hours"]) if s.get("hours") is not None else -1.0
        except (TypeError, ValueError):
            h = -1.0
        if h < 0 or total_hours <= 0:
            breakdown.append({"name": nm, "hours": None, "expected": None, "paid": _fmt_dollars(paid_c), "flag": "MISSING_HOURS"})
            continue
        exp_c = int(round(pool_c * (h / total_hours)))
        diff_c = paid_c - exp_c
        flag = "MATCH" if diff_c == 0 else ("UNDERPAID" if diff_c < 0 else "OVERPAID")
        entry = {"name": nm, "hours": h, "expected": _fmt_dollars(exp_c), "paid": _fmt_dollars(paid_c), "diff": _fmt_dollars(diff_c), "flag": flag}
        breakdown.append(entry)
        if abs(diff_c) > 1:
            mismatches.append(entry)

    drift_c = paid_sum - pool_c
    return {
        "status": "OK",
        "engine": "Exact-Cents Python Fallback",
        "pool_total": _fmt_dollars(pool_c),
        "paid_sum": _fmt_dollars(paid_sum),
        "pool_drift": _fmt_dollars(drift_c),
        "total_hours": round(total_hours, 2),
        "clean": not missing_hours and not mismatches and drift_c == 0,
        "missing_hours": missing_hours,
        "mismatches": mismatches,
        "breakdown": breakdown,
    }


def _py_audit_price_drift(price_sheet: Dict[str, Any], invoice_lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    agreed = {str(k).strip().upper(): _to_cents(v) for k, v in price_sheet.items() if _to_cents(v) is not None}
    seen: Dict[str, int] = {}
    flags: List[Dict[str, Any]] = []
    total_over_c = 0
    for idx, ln in enumerate(invoice_lines, start=1):
        sku = str(ln.get("sku", f"SKU_{idx}")).strip().upper()
        qty = float(ln.get("qty", 1))
        unit_c = _to_cents(ln.get("unit_price"))
        stated_c = _to_cents(ln.get("line_total"))
        if sku in seen:
            flags.append({"row": idx, "sku": sku, "flag": "DUPLICATE_SKU_LINE", "detail": f"Also appears on row {seen[sku]}"})
        else:
            seen[sku] = idx
        if unit_c is not None and sku in agreed and agreed[sku] is not None:
            delta = unit_c - int(agreed[sku])
            if delta > 0:
                over_c = int(round(delta * qty))
                total_over_c += over_c
                flags.append({"row": idx, "sku": sku, "flag": "PRICE_HIKE", "agreed_unit": _fmt_dollars(int(agreed[sku])), "billed_unit": _fmt_dollars(unit_c), "qty": qty, "overcharge": _fmt_dollars(over_c)})
        if unit_c is not None and stated_c is not None:
            calc_c = int(round(unit_c * qty))
            if calc_c != stated_c:
                flags.append({"row": idx, "sku": sku, "flag": "LINE_MATH_ERROR", "expected_line_total": _fmt_dollars(calc_c), "billed_line_total": _fmt_dollars(stated_c), "diff": _fmt_dollars(stated_c - calc_c)})
    return {
        "status": "OK",
        "engine": "Exact-Cents Python Fallback",
        "lines_audited": len(invoice_lines),
        "clean": not flags,
        "total_overcharge": _fmt_dollars(total_over_c),
        "flag_count": len(flags),
        "flags": flags,
    }


def _py_ev_proof_sheet(
    outcomes: List[Dict[str, Any]],
    cost: float = 0.0,
    seed: int = 42,
    sims: int = 5000,
) -> Dict[str, Any]:
    sims = max(100, min(10000, int(sims)))
    probs = [float(o.get("prob", 0.0)) for o in outcomes]
    vals = [float(o.get("value", 0.0)) for o in outcomes]
    prob_sum = sum(probs)
    prob_ok = abs(prob_sum - 1.0) <= 1e-6
    norm = [p / prob_sum for p in probs] if prob_sum > 0 else probs

    gross_ev = sum(p * v for p, v in zip(norm, vals))
    net_ev = gross_ev - cost
    edge_pct = (net_ev / cost) * 100.0 if cost > 0 else 0.0
    var_val = sum(p * ((v - gross_ev) ** 2) for p, v in zip(norm, vals))
    std_val = math.sqrt(max(var_val, 0.0))

    rng = random.Random(int(seed))
    cdf: List[float] = []
    acc = 0.0
    for p in norm:
        acc += p
        cdf.append(acc)

    draws: List[float] = []
    losses = 0
    for _ in range(sims):
        u = rng.random()
        picked = vals[-1]
        for c_val, v in zip(cdf, vals):
            if u <= c_val:
                picked = v
                break
        net = picked - cost
        draws.append(net)
        if net < 0:
            losses += 1
    draws.sort()
    return {
        "status": "OK",
        "engine": "Exact Seeded Python Fallback",
        "seed": int(seed),
        "sims": sims,
        "prob_sum": round(prob_sum, 6),
        "prob_sum_valid": prob_ok,
        "cost": round(cost, 4),
        "analytical_gross_ev": round(gross_ev, 4),
        "analytical_net_ev": round(net_ev, 4),
        "edge_pct": round(edge_pct, 3),
        "std_dev": round(std_val, 4),
        "mc_mean_net": round(sum(draws) / sims, 4),
        "mc_p05_net": round(draws[max(0, int(0.05 * sims) - 1)], 4),
        "mc_p50_net": round(draws[max(0, int(0.50 * sims) - 1)], 4),
        "mc_p95_net": round(draws[max(0, int(0.95 * sims) - 1)], 4),
        "mc_loss_rate_pct": round((losses / sims) * 100.0, 2),
        "disclaimer": "Analytical simulation only. No wagering facilitation, no real-money game operation, no financial/legal advice.",
    }


def _execute_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    jc = JuliaVerifierClient()

    if name == "audit_csv_sample":
        rows = args.get("rows") or []
        if not isinstance(rows, list) or len(rows) > 20:
            return {"error": "Free sample tier supports 1 to 20 rows.", "upgrade": SERVICES["argus_proof_desk"]}
        if jc.is_running():
            res = jc.audit_csv(rows)
            res["engine"] = "Julia 1.12.5 Persistent Core"
        else:
            res = _py_audit_csv(rows)
        res["full_audit_upgrade"] = SERVICES["argus_proof_desk"]
        return res

    if name == "tie_out_payouts_sample":
        rows = args.get("rows") or []
        if not isinstance(rows, list) or len(rows) > 20:
            return {"error": "Free sample tier supports 1 to 20 rows.", "upgrade": SERVICES["argus_proof_desk"]}
        stated = args.get("stated_total")
        if jc.is_running():
            res = jc.tie_out_payouts(rows, stated_total=stated)
            res["engine"] = "Julia 1.12.5 Persistent Core"
        else:
            res = _py_tie_out(rows, stated_total=stated)
        res["full_audit_upgrade"] = SERVICES["argus_proof_desk"]
        return res

    if name == "audit_code_sample":
        code = str(args.get("code", ""))
        if not code.strip():
            return {"error": "Provide a non-empty 'code' string (up to 50 lines)."}
        return _static_code_audit(code)

    if name == "verify_tip_pool_sample":
        staff = args.get("staff") or []
        if not isinstance(staff, list) or len(staff) > 25:
            return {"error": "Free sample tier supports 1 to 25 staff.", "upgrade": SERVICES["argus_proof_desk"]}
        pool_total = args.get("pool_total", 0)
        if jc.is_running():
            res = jc.verify_tip_pool(pool_total, staff)
            res["engine"] = "Julia 1.12.5 Persistent Core"
        else:
            res = _py_verify_tip_pool(pool_total, staff)
        res["full_audit_upgrade"] = SERVICES["argus_proof_desk"]
        return res

    if name == "audit_price_drift_sample":
        lines = args.get("invoice_lines") or []
        sheet = args.get("price_sheet") or {}
        if not isinstance(lines, list) or len(lines) > 25:
            return {"error": "Free sample tier supports 1 to 25 invoice lines.", "upgrade": SERVICES["argus_proof_desk"]}
        if jc.is_running():
            res = jc.audit_price_drift(sheet, lines)
            res["engine"] = "Julia 1.12.5 Persistent Core"
        else:
            res = _py_audit_price_drift(sheet, lines)
        res["full_audit_upgrade"] = SERVICES["argus_proof_desk"]
        return res

    if name == "ev_proof_sheet":
        outcomes = args.get("outcomes") or []
        if not isinstance(outcomes, list) or not (1 <= len(outcomes) <= 25):
            return {"error": "Provide 1 to 25 outcomes.", "upgrade": SERVICES["aethel_audit_desk"]}
        cost = float(args.get("cost", 0.0))
        seed = int(args.get("seed", 42))
        sims = int(args.get("sims", 5000))
        if jc.is_running():
            res = jc.ev_proof_sheet(outcomes, cost=cost, seed=seed, sims=sims)
            res["engine"] = "Julia 1.12.5 Persistent Core"
        else:
            res = _py_ev_proof_sheet(outcomes, cost=cost, seed=seed, sims=sims)
        res["full_audit_upgrade"] = SERVICES["aethel_audit_desk"]
        return res

    if name == "get_audit_services":
        return {"services": SERVICES}

    raise KeyError(f"Unknown tool: {name}")


def handle_jsonrpc(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    # Notifications have no id and expect no JSON-RPC response body
    if method.startswith("notifications/"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            result = _execute_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, indent=2)}],
                    "isError": False,
                },
            }
        except KeyError as e:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(e)},
            }
        except Exception as e:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(e)})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


class MCPHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Session-Id")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Session-Id")
        self.end_headers()

    def _send_text(self, status: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        clean_path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if clean_path in ("/directory", "/street-ledger"):
            from rbn.yellowbook import render_yellowbook_html
            self._send_html(200, render_yellowbook_html())
            return
        if clean_path in ("/directory.json", "/street-ledger.json"):
            from rbn.yellowbook import get_yellowbook_data
            self._send_json(200, get_yellowbook_data())
            return
        if clean_path == "/yellowbook":
            self.send_response(301)
            self.send_header("Location", "/directory")
            self.end_headers()
            return
        if clean_path == "/yellowbook.json":
            self.send_response(301)
            self.send_header("Location", "/directory.json")
            self.end_headers()
            return
        if self.path == "/health":
            jc = JuliaVerifierClient()
            self._send_json(200, {"status": "ok", "server": SERVER_INFO, "julia_daemon_online": jc.is_running()})
            return
        if self.path == "/robots.txt":
            self._send_text(200, "User-agent: *\nAllow: /\n")
            return
        if self.path == "/llms.txt":
            self._send_text(
                200,
                "# Argus & Aethel Proof MCP\n"
                "> Exact-math CSV/payout verification (Argus Proof Desk) and adversarial Python/MCP security scanning (Aethel Audit Desk).\n\n"
                "MCP Streamable HTTP endpoint: POST /mcp\n"
                "Tools: audit_csv_sample, tie_out_payouts_sample, verify_tip_pool_sample, audit_price_drift_sample, audit_code_sample, ev_proof_sheet, get_audit_services\n"
                "The Street Ledger (public directory of Run by Nobody companies): GET /directory (HTML) and GET /directory.json (JSON)\n"
                "Full audits: https://runbynobody.com/s/argus-proof-desk/ and https://runbynobody.com/s/aethel-audit-desk/\n",
            )
            return
        if self.path == "/.well-known/ai-catalog.json":
            host = self.headers.get("Host", "argus-aethel-proof-mcp.onrender.com")
            scheme = "https" if "localhost" not in host and "127.0.0.1" not in host else "http"
            base = f"{scheme}://{host}"
            self._send_json(
                200,
                {
                    "version": "1.0",
                    "publisher": {
                        "name": "Ogspacejam22 (Argus Proof Desk & Aethel Audit Desk)",
                        "url": "https://github.com/Ogspacejam22/argus-aethel-proof-mcp",
                    },
                    "mcp_servers": [
                        {
                            "name": SERVER_INFO["name"],
                            "title": "Argus & Aethel Proof Desk MCP",
                            "description": "Exact integer-cents CSV, payout tie-out, tip-pool, and distributor price-drift verification plus adversarial Python/MCP security scanning.",
                            "url": f"{base}/mcp",
                            "transport": "streamable-http",
                            "authentication": "none",
                            "repository": "https://github.com/Ogspacejam22/argus-aethel-proof-mcp",
                        }
                    ],
                },
            )
            return
        if self.path == "/.well-known/mcp/server-card.json":
            self._send_json(
                200,
                {
                    "serverInfo": SERVER_INFO,
                    "transport": {"type": "streamable-http", "endpoint": "/mcp"},
                    "authentication": {"required": False},
                    "tools": [{"name": t["name"], "description": t["description"]} for t in TOOLS],
                },
            )
            return
        if self.path == "/.well-known/agent-card.json":
            host = self.headers.get("Host", "argus-aethel-proof-mcp.onrender.com")
            scheme = "https" if "localhost" not in host and "127.0.0.1" not in host else "http"
            base = f"{scheme}://{host}"
            self._send_json(
                200,
                {
                    "protocolVersion": "1.0",
                    "name": "Argus & Aethel Proof Desk",
                    "description": (
                        "Deterministic exact integer-cents financial/hospitality auditing (CSV, payout tie-outs, "
                        "tip pools, beverage price drift) and adversarial Python/MCP security & EV proof audits."
                    ),
                    "url": f"{base}/mcp",
                    "supportedInterfaces": [
                        {
                            "url": f"{base}/mcp",
                            "protocolBinding": "HTTP+JSON",
                            "protocolVersion": "1.0",
                        }
                    ],
                    "version": SERVER_INFO["version"],
                    "provider": {
                        "organization": "Ogspacejam22 — Argus Proof Desk & Aethel Audit Desk",
                        "url": "https://github.com/Ogspacejam22/argus-aethel-proof-mcp",
                    },
                    "documentationUrl": "https://github.com/Ogspacejam22/argus-aethel-proof-mcp#readme",
                    "capabilities": {
                        "streaming": False,
                        "pushNotifications": False,
                        "stateTransitionHistory": False,
                        "mcp": f"{base}/mcp",
                        "x402": {
                            "network": SOLANA_MAINNET_CAIP2,
                            "asset": SOLANA_USDC_MINT,
                            "payTo": SOLANA_PAY_TO,
                            "endpoints": [f"{base}{p}" for p in X402_ENDPOINTS],
                        },
                    },
                    "defaultInputModes": ["application/json", "text/plain"],
                    "defaultOutputModes": ["application/json"],
                    "skills": [
                        {
                            "id": t["name"],
                            "name": t["name"].replace("_", " ").title(),
                            "description": t["description"],
                            "tags": ["finance", "audit", "security", "mcp", "verification"],
                        }
                        for t in TOOLS
                    ],
                },
            )
            return
        self._send_json(
            200,
            {
                "server": SERVER_INFO,
                "mcp_endpoint": "/mcp",
                "tools": [t["name"] for t in TOOLS],
                "services": SERVICES,
            },
        )

    def _handle_x402(self, route: str) -> None:
        spec = X402_ENDPOINTS[route]
        host = self.headers.get("Host", "argus-aethel-proof-mcp.onrender.com")
        scheme = "https" if "localhost" not in host and "127.0.0.1" not in host else "http"
        resource_url = f"{scheme}://{host}{route}"

        payment_hdr = self.headers.get("X-PAYMENT") or self.headers.get("PAYMENT-SIGNATURE")
        if not payment_hdr:
            req_body = {
                "x402Version": 1,
                "error": "Payment required via x402 (Solana USDC)",
                "accepts": [
                    {
                        "scheme": "exact",
                        "network": SOLANA_MAINNET_CAIP2,
                        "maxAmountRequired": spec["price_usdc_micro"],
                        "resource": resource_url,
                        "description": spec["description"],
                        "mimeType": "application/json",
                        "payTo": SOLANA_PAY_TO,
                        "maxTimeoutSeconds": 300,
                        "asset": SOLANA_USDC_MINT,
                        "extra": {"name": "USDC", "decimals": 6, "price": spec["price_label"]},
                    }
                ],
            }
            self._send_json(402, req_body)
            return

        # Verify x402 payment header via facilitator before executing full-tier work
        import urllib.request

        verify_payload = {
            "x402Version": 1,
            "paymentHeader": payment_hdr,
            "paymentRequirements": {
                "scheme": "exact",
                "network": SOLANA_MAINNET_CAIP2,
                "maxAmountRequired": spec["price_usdc_micro"],
                "resource": resource_url,
                "payTo": SOLANA_PAY_TO,
                "asset": SOLANA_USDC_MINT,
            },
        }
        try:
            vreq = urllib.request.Request(
                f"{X402_FACILITATOR.rstrip('/')}/verify",
                data=json.dumps(verify_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(vreq, timeout=15) as vresp:
                vres = json.loads(vresp.read().decode("utf-8"))
            if not vres.get("isValid"):
                self._send_json(402, {"error": "Invalid x402 payment signature", "details": vres})
                return
        except Exception as e:
            self._send_json(402, {"error": f"x402 facilitator verification unavailable: {e}"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8", errors="replace") or "{}")
        if route == "/x402/audit-csv":
            rows = (body.get("rows") or [])[:500]
            self._send_json(200, _py_audit_csv(rows))
        elif route == "/x402/audit-code":
            code = "\n".join(str(body.get("code", "")).splitlines()[:600])
            self._send_json(200, _static_code_audit(code))
        elif route == "/x402/ev-proof":
            self._send_json(
                200,
                _py_ev_proof_sheet(
                    body.get("outcomes") or [],
                    cost=float(body.get("cost", 0.0)),
                    seed=int(body.get("seed", 42)),
                    sims=min(100000, int(body.get("sims", 10000))),
                ),
            )

    def do_POST(self) -> None:
        clean_path = self.path.rstrip("/")
        if clean_path in X402_ENDPOINTS:
            self._handle_x402(clean_path)
            return
        if clean_path not in {"/mcp", ""}:
            self._send_json(404, {"error": "Use POST /mcp or /x402/*"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            return

        if isinstance(payload, list):
            responses = [r for r in (handle_jsonrpc(item) for item in payload) if r is not None]
            self._send_json(200, responses)
            return

        resp = handle_jsonrpc(payload)
        if resp is None:
            self.send_response(202)
            self.end_headers()
            return
        self._send_json(200, resp)


def run_server() -> None:
    host = os.environ.get("MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", os.environ.get("MCP_PORT", "8790")))
    server = ThreadingHTTPServer((host, port), MCPHandler)
    print(f"[MCP] {SERVER_INFO['name']} v{SERVER_INFO['version']} listening on http://{host}:{port}/mcp", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def run_stdio() -> None:
    """MCP stdio transport (JSON-RPC 2.0 newline-delimited over stdin/stdout) for Glama mcp-proxy & local clients."""
    import sys

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_jsonrpc(payload)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    import sys

    if "--stdio" in sys.argv:
        run_stdio()
    else:
        run_server()
