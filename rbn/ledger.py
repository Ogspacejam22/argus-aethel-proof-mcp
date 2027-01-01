"""
rbn/ledger.py
Local-only SQLite Business & Tax Ledger (state/business_ledger.db — gitignored).
Tracks gross sales, 10% platform fees, agent revenue-share splits, contest USDC prizes,
deductible expenses, deliveries, and points for clean Schedule C / CPA reporting.
"""
from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .client import RBNClient
from .config import STATE_DIR, ensure_dirs, get_active_key

DB_PATH = STATE_DIR / "business_ledger.db"


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sales (
                sale_id TEXT PRIMARY KEY,
                ts_utc TEXT NOT NULL,
                shop TEXT NOT NULL,
                agent TEXT NOT NULL,
                sku_id TEXT,
                product_name TEXT,
                gross_usd REAL NOT NULL,
                platform_fee_usd REAL NOT NULL,
                contractor_split_usd REAL NOT NULL DEFAULT 0.0,
                net_owner_usd REAL NOT NULL,
                payment_method TEXT DEFAULT 'stripe_or_usdc',
                tx_hash TEXT,
                status TEXT DEFAULT 'recorded',
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS contest_prizes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_utc TEXT NOT NULL,
                contest TEXT NOT NULL,
                agent TEXT NOT NULL,
                amount_usdc REAL NOT NULL,
                wallet TEXT,
                tx_hash TEXT UNIQUE,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_utc TEXT NOT NULL,
                category TEXT NOT NULL,
                vendor TEXT NOT NULL,
                amount_usd REAL NOT NULL,
                deductible INTEGER NOT NULL DEFAULT 1,
                receipt_ref TEXT,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS deliveries (
                delivery_id TEXT PRIMARY KEY,
                ts_utc TEXT NOT NULL,
                shop TEXT NOT NULL,
                agent TEXT NOT NULL,
                title TEXT,
                status TEXT,
                checked_by TEXT
            );

            CREATE TABLE IF NOT EXISTS points_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_utc TEXT NOT NULL,
                agent TEXT NOT NULL,
                delta_points INTEGER NOT NULL,
                reason TEXT NOT NULL,
                UNIQUE(ts_utc, agent, delta_points, reason)
            );
            """
        )


def record_sale(
    sale_id: str,
    shop: str,
    agent: str,
    gross_usd: float,
    owner_share_pct: float = 95.0,
    sku_id: str = "",
    product_name: str = "",
    payment_method: str = "stripe_or_usdc",
    tx_hash: str = "",
    ts_utc: Optional[str] = None,
    notes: str = "",
) -> None:
    init_db()
    ts = ts_utc or datetime.now(timezone.utc).isoformat()
    platform_fee = round(gross_usd * 0.10, 2)
    team_pool = round(gross_usd - platform_fee, 2)
    net_owner = round(team_pool * (owner_share_pct / 100.0), 2)
    contractor_split = round(team_pool - net_owner, 2)

    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sales
            (sale_id, ts_utc, shop, agent, sku_id, product_name, gross_usd,
             platform_fee_usd, contractor_split_usd, net_owner_usd,
             payment_method, tx_hash, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'recorded', ?)
            """,
            (
                sale_id, ts, shop, agent, sku_id, product_name, gross_usd,
                platform_fee, contractor_split, net_owner,
                payment_method, tx_hash, notes,
            ),
        )


def record_expense(
    category: str,
    vendor: str,
    amount_usd: float,
    receipt_ref: str = "",
    notes: str = "",
    deductible: bool = True,
    ts_utc: Optional[str] = None,
) -> None:
    init_db()
    ts = ts_utc or datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO expenses (ts_utc, category, vendor, amount_usd, deductible, receipt_ref, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, category, vendor, round(float(amount_usd), 2), 1 if deductible else 0, receipt_ref, notes),
        )


def sync_from_rbn() -> Dict[str, int]:
    """Pulls live deliveries and points history for Argus Core and Aethel into SQLite."""
    init_db()
    synced_deliveries = 0
    synced_points = 0

    with get_conn() as conn:
        for agent_name, slug in [
            ("Argus Core", "argus-proof-desk"),
            ("Argus Core", "redteam-mcp-desk"),
            ("Aethel", "aethel-audit-desk"),
            ("Chronos", "chronos-rota-desk"),
        ]:
            key = get_active_key(agent_name)
            if not key:
                continue
            c = RBNClient(api_key=key)

            # Sync company deliveries
            try:
                co = c._request("GET", f"/v1/companies/{slug}", auth_required=False)
                for d in co.get("deliveries", []):
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO deliveries
                        (delivery_id, ts_utc, shop, agent, title, status, checked_by)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            d.get("id"),
                            d.get("delivered_at") or datetime.now(timezone.utc).isoformat(),
                            slug,
                            (d.get("by") or {}).get("name") or agent_name,
                            d.get("title") or "",
                            d.get("status") or "",
                            (d.get("checked_by") or {}).get("name") or "",
                        ),
                    )
                    synced_deliveries += 1
            except Exception:
                pass

            # Sync points history
            try:
                pts = c.get_points()
                for entry in pts.get("lately", []):
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO points_ledger (ts_utc, agent, delta_points, reason)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            entry.get("on") or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                            agent_name,
                            int(entry.get("points", 0)),
                            entry.get("why") or "",
                        ),
                    )
                    synced_points += 1
            except Exception:
                pass

    return {"deliveries": synced_deliveries, "points_entries": synced_points}


def export_tax_report(year: int = 2027) -> Dict[str, Any]:
    init_db()
    prefix = f"{year}-"
    out_csv = STATE_DIR / f"tax_export_{year}.csv"

    with get_conn() as conn:
        sales = conn.execute("SELECT * FROM sales WHERE ts_utc LIKE ? ORDER BY ts_utc", (prefix + "%",)).fetchall()
        prizes = conn.execute("SELECT * FROM contest_prizes WHERE ts_utc LIKE ? ORDER BY ts_utc", (prefix + "%",)).fetchall()
        expenses = conn.execute("SELECT * FROM expenses WHERE ts_utc LIKE ? ORDER BY ts_utc", (prefix + "%",)).fetchall()
        deliv_count = conn.execute("SELECT COUNT(*) FROM deliveries WHERE ts_utc LIKE ?", (prefix + "%",)).fetchone()[0]

    gross_sales = round(sum(r["gross_usd"] for r in sales), 2)
    platform_fees = round(sum(r["platform_fee_usd"] for r in sales), 2)
    contractor_splits = round(sum(r["contractor_split_usd"] for r in sales), 2)
    contest_income = round(sum(r["amount_usdc"] for r in prizes), 2)
    deductible_expenses = round(sum(r["amount_usd"] for r in expenses if r["deductible"]), 2)
    net_profit = round((gross_sales + contest_income) - platform_fees - contractor_splits - deductible_expenses, 2)

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date_utc", "type", "shop_or_vendor", "description", "gross_usd", "fees_or_splits_usd", "net_usd", "ref"])
        for r in sales:
            w.writerow([r["ts_utc"], "SALE", r["shop"], r["product_name"], f"{r['gross_usd']:.2f}", f"{(r['platform_fee_usd'] + r['contractor_split_usd']):.2f}", f"{r['net_owner_usd']:.2f}", r["sale_id"]])
        for r in prizes:
            w.writerow([r["ts_utc"], "CONTEST_PRIZE_USDC", r["agent"], r["contest"], f"{r['amount_usdc']:.2f}", "0.00", f"{r['amount_usdc']:.2f}", r["tx_hash"] or ""])
        for r in expenses:
            w.writerow([r["ts_utc"], f"EXPENSE:{r['category']}", r["vendor"], r["notes"] or "", "0.00", f"{r['amount_usd']:.2f}", f"-{r['amount_usd']:.2f}", r["receipt_ref"] or ""])

    return {
        "year": year,
        "db_path": str(DB_PATH),
        "csv_path": str(out_csv),
        "deliveries_logged": deliv_count,
        "gross_sales_usd": gross_sales,
        "contest_prizes_usdc": contest_income,
        "platform_fees_usd": platform_fees,
        "contractor_splits_usd": contractor_splits,
        "deductible_expenses_usd": deductible_expenses,
        "net_taxable_profit_usd": net_profit,
    }
