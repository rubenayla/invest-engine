"""
Institutional Holdings Database — schema, storage, and signal computation.

Stores 13F-HR quarterly institutional holdings from "smart money" funds
and computes aggregate holdings signals.
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Set

import psycopg2.extensions
from psycopg2.extras import execute_values

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "stock_data.db"


def ensure_schema(conn) -> None:
    """Create holdings tables if they don't exist."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS fund_holdings (
            id SERIAL PRIMARY KEY,
            fund_name TEXT NOT NULL,
            fund_cik TEXT NOT NULL,
            filing_date TEXT NOT NULL,
            quarter TEXT NOT NULL,
            cusip TEXT NOT NULL,
            ticker TEXT,
            issuer_name TEXT,
            shares REAL,
            value_usd REAL,
            UNIQUE(fund_cik, filing_date, cusip)
        )
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_holdings_ticker
            ON fund_holdings(ticker)
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_holdings_fund_quarter
            ON fund_holdings(fund_cik, quarter)
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_holdings_quarter
            ON fund_holdings(quarter)
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS holdings_fetch_log (
            fund_cik TEXT PRIMARY KEY,
            fund_name TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            filing_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'ok'
        )
    """)
    conn.commit()


def insert_holdings(conn, holdings: List[Dict[str, Any]]) -> int:
    """Store holdings, replacing each fund quarter as a whole. Returns row count."""
    if not holdings:
        return 0
    cur = conn.cursor()
    execute_values(cur, """
        DELETE FROM fund_holdings h USING (VALUES %s) AS q(fund_cik, quarter)
        WHERE h.fund_cik = q.fund_cik AND h.quarter = q.quarter
    """, sorted({(h["fund_cik"], h["quarter"]) for h in holdings}))
    execute_values(cur, """
        INSERT INTO fund_holdings
        (fund_name, fund_cik, filing_date, quarter, cusip,
         ticker, issuer_name, shares, value_usd)
        VALUES %s
    """, [(
        h["fund_name"], h["fund_cik"], h["filing_date"], h["quarter"], h["cusip"],
        h.get("ticker", ""), h.get("issuer_name", ""), h.get("shares"), h.get("value_usd"),
    ) for h in holdings], page_size=5000)
    conn.commit()
    return len(holdings)


def log_fetch(conn, fund_cik: str, fund_name: str,
              filing_count: int, status: str = "ok") -> None:
    """Record that we fetched holdings for a fund."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO holdings_fetch_log
        (fund_cik, fund_name, fetched_at, filing_count, status)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (fund_cik) DO UPDATE SET
            fund_name = EXCLUDED.fund_name,
            fetched_at = EXCLUDED.fetched_at,
            filing_count = EXCLUDED.filing_count,
            status = EXCLUDED.status
    """, (fund_cik, fund_name, datetime.utcnow().isoformat(), filing_count, status))
    conn.commit()


def get_known_filing_dates(conn, fund_cik: str) -> Set[str]:
    """Get the filing dates already stored for a fund."""
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT DISTINCT filing_date FROM fund_holdings WHERE fund_cik = %s",
            (fund_cik,),
        )
        rows = cur.fetchall()
        return {r[0] for r in rows}
    except Exception:
        conn.rollback()
        return set()


def _no_holdings_data() -> Dict[str, Any]:
    """Fresh "not held" signal dict (one per ticker, never shared)."""
    return {
        "has_data": False,
        "smart_money_holders": 0,
        "total_smart_money_shares": 0,
        "total_smart_money_value_usd": 0,
        "quarter_change": None,
        "notable_holders": [],
        "new_positions": [],
        "exited_positions": [],
    }


def _aggregate_holding_rows(rows) -> Dict[str, Any]:
    """Aggregate one ticker's rows into a signal dict.

    ``rows`` are (fund_name, shares, value_usd, period, has_previous), where
    period 1 is the fund's own latest quarter and 2 the one before. Each fund is
    compared with itself, so a fund that sold out counts as an exit instead of
    its old position being reported as current.
    """
    latest: Dict[str, float] = {}
    previous: Dict[str, float] = {}
    comparable = set()
    total_value = 0.0
    for fund, shares, value_usd, period, has_previous in rows:
        side = latest if period == 1 else previous
        side[fund] = side.get(fund, 0.0) + (shares or 0.0)
        if has_previous:
            comparable.add(fund)
        if period == 1:
            total_value += value_usd or 0.0

    change = None
    if comparable:
        change = round(sum(latest.get(f, 0.0) - previous.get(f, 0.0) for f in comparable))
    return {
        "has_data": True,
        "smart_money_holders": len(latest),
        "total_smart_money_shares": round(sum(latest.values())),
        "total_smart_money_value_usd": round(total_value),
        "quarter_change": change,
        # Largest position first: the dashboard names the first two.
        "notable_holders": sorted(latest, key=lambda f: -latest[f]),
        "new_positions": sorted((latest.keys() - previous.keys()) & comparable),
        "exited_positions": sorted(previous.keys() - latest.keys()),
    }


def compute_all_holdings_signals(conn, ticker: str | None = None) -> Dict[str, Dict[str, Any]]:
    """Compute {ticker: signal} in one query, for all tickers or just one.

    Tickers no tracked fund held in its last two quarters are omitted; callers
    should default those to _no_holdings_data().
    """
    cur = conn.cursor(cursor_factory=psycopg2.extensions.cursor)
    try:
        cur.execute("""
            WITH periods AS (
                SELECT fund_cik, quarter,
                       ROW_NUMBER() OVER (PARTITION BY fund_cik ORDER BY quarter DESC) AS period,
                       COUNT(*) OVER (PARTITION BY fund_cik) > 1 AS has_previous
                FROM (SELECT DISTINCT fund_cik, quarter FROM fund_holdings) q
            )
            SELECT h.ticker, h.fund_name, h.shares, h.value_usd, p.period, p.has_previous
            FROM fund_holdings h JOIN periods p USING (fund_cik, quarter)
            WHERE p.period <= 2 AND h.ticker <> '' AND (%s::text IS NULL OR h.ticker = %s)
        """, (ticker, ticker))
    except Exception:
        conn.rollback()
        return {}
    by_ticker: Dict[str, list] = {}
    for row in cur.fetchall():
        by_ticker.setdefault(row[0], []).append(row[1:])
    return {t: _aggregate_holding_rows(rows) for t, rows in by_ticker.items()}


def compute_holdings_signal(conn, ticker: str) -> Dict[str, Any]:
    """Compute the institutional holdings signal for one ticker."""
    return compute_all_holdings_signals(conn, ticker).get(ticker) or _no_holdings_data()
