"""
Activist Stakes Database — schema, storage, and signal computation.

Stores SC 13D/13G filings (5%+ ownership stakes) and computes
aggregate activist/passive signals.
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Set

import psycopg2.extensions
from psycopg2.extras import execute_values

from .signal_tables import replace_unique_key

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "stock_data.db"


def ensure_schema(conn) -> None:
    """Create activist tables if they don't exist."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS activist_stakes (
            id SERIAL PRIMARY KEY,
            ticker TEXT NOT NULL,
            cik TEXT NOT NULL,
            accession_number TEXT NOT NULL,
            filing_date TEXT NOT NULL,
            holder_name TEXT NOT NULL,
            form_type TEXT NOT NULL,
            shares_held REAL,
            percent_of_class REAL,
            purpose_text TEXT,
            is_activist INTEGER DEFAULT 0
        )
    """)
    replace_unique_key(cur, "activist_stakes", "uq_activist_filing_holder",
                       "ticker, accession_number, holder_name")
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_activist_ticker
            ON activist_stakes(ticker)
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_activist_ticker_date
            ON activist_stakes(ticker, filing_date)
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS activist_fetch_log (
            ticker TEXT PRIMARY KEY,
            cik TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            filing_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'ok'
        )
    """)
    conn.commit()


def insert_stakes(conn, stakes: List[Dict[str, Any]]) -> int:
    """Insert stakes, ignoring duplicates. Returns count inserted."""
    if not stakes:
        return 0
    cur = conn.cursor()
    inserted = execute_values(cur, """
        INSERT INTO activist_stakes
        (ticker, cik, accession_number, filing_date, holder_name,
         form_type, shares_held, percent_of_class, purpose_text, is_activist)
        VALUES %s ON CONFLICT DO NOTHING RETURNING id
    """, [(
        s["ticker"], s["cik"], s["accession_number"], s["filing_date"],
        s["holder_name"], s["form_type"], s.get("shares_held"),
        s.get("percent_of_class"), s.get("purpose_text", ""),
        s.get("is_activist", 0),
    ) for s in stakes], page_size=1000, fetch=True)
    conn.commit()
    return len(inserted)


def log_fetch(conn, ticker: str, cik: str,
              filing_count: int, status: str = "ok") -> None:
    """Record that we fetched activist data for a ticker."""
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO activist_fetch_log (ticker, cik, fetched_at, filing_count, status)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (ticker) DO UPDATE SET
            cik = EXCLUDED.cik,
            fetched_at = EXCLUDED.fetched_at,
            filing_count = EXCLUDED.filing_count,
            status = EXCLUDED.status
    """, (ticker, cik, datetime.utcnow().isoformat(), filing_count, status))
    conn.commit()


def get_known_accessions(conn, ticker: str) -> Set[str]:
    """Get set of accession numbers already stored for a ticker."""
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT DISTINCT accession_number FROM activist_stakes WHERE ticker = %s",
            (ticker,),
        )
        rows = cur.fetchall()
        return {r[0] for r in rows}
    except Exception:
        conn.rollback()
        return set()


def _no_activist_data() -> Dict[str, Any]:
    """Fresh "no large holders" signal dict (one per ticker, never shared)."""
    return {
        "has_data": False,
        "activist_count": 0,
        "activist_reducing_count": 0,
        "passive_count": 0,
        "max_stake_pct": None,
        "recent_activist_name": None,
        "recent_activist_pct": None,
        "recent_activist_change": None,
        "total_holders_5pct": 0,
    }


def _stake_change(latest: tuple, previous: tuple | None) -> str | None:
    """Classify a holder's latest filing against their one before it.

    Returns 'new', 'increased', 'reduced', 'unchanged', or None when the earlier
    stake is unknown (an amendment whose predecessor is not stored).
    """
    form_type, pct = latest[1], latest[2]
    if previous is None:
        return None if form_type.endswith("/A") else "new"
    prev_pct = previous[2]
    if pct is None or prev_pct is None:
        return None
    if abs(pct - prev_pct) < 0.1:
        return "unchanged"
    return "increased" if pct > prev_pct else "reduced"


def _aggregate_stake_rows(rows, cutoff: str) -> Dict[str, Any]:
    """Aggregate one ticker's filings into a signal of *current* 5%+ holders.

    ``rows`` are (holder_name, form_type, percent_of_class, filing_date,
    is_activist), newest first. Only each holder's latest filing counts, so
    amendments are not mistaken for extra holders. A holder who reported
    dropping below 5% has left the group that must report.
    """
    by_holder: Dict[str, list] = {}
    for row in rows:
        by_holder.setdefault(" ".join(row[0].upper().split()), []).append(row)

    signal = _no_activist_data()
    for filings in by_holder.values():  # newest holder first
        latest = filings[0]
        name, _, pct, filing_date, is_activist = latest
        if filing_date < cutoff or (pct is not None and pct < 5):
            continue
        signal["has_data"] = True
        signal["total_holders_5pct"] += 1
        if pct is not None:
            signal["max_stake_pct"] = round(max(signal["max_stake_pct"] or 0, pct), 2)
        if not is_activist:
            signal["passive_count"] += 1
            continue
        change = _stake_change(latest, filings[1] if len(filings) > 1 else None)
        signal["activist_count"] += 1
        signal["activist_reducing_count"] += change == "reduced"
        if signal["recent_activist_name"] is None:
            signal["recent_activist_name"] = name
            signal["recent_activist_pct"] = round(pct, 2) if pct is not None else None
            signal["recent_activist_change"] = change
    return signal if signal["has_data"] else _no_activist_data()


def compute_all_activist_signals(
    conn, lookback_days: int = 365, ticker: str | None = None,
) -> Dict[str, Dict[str, Any]]:
    """Compute {ticker: signal} in one query, for all tickers or just one.

    Tickers without a current 5%+ holder on file are omitted; callers should
    default those to _no_activist_data().
    """
    cutoff = (datetime.utcnow() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    cur = conn.cursor(cursor_factory=psycopg2.extensions.cursor)
    try:
        cur.execute("""
            SELECT ticker, holder_name, form_type, percent_of_class, filing_date, is_activist
            FROM activist_stakes
            WHERE %s::text IS NULL OR ticker = %s
            ORDER BY ticker, filing_date DESC, accession_number DESC
        """, (ticker, ticker))
    except Exception:
        conn.rollback()
        return {}
    by_ticker: Dict[str, list] = {}
    for row in cur.fetchall():
        by_ticker.setdefault(row[0], []).append(row[1:])
    signals = {t: _aggregate_stake_rows(rows, cutoff) for t, rows in by_ticker.items()}
    return {t: s for t, s in signals.items() if s["has_data"]}


def compute_activist_signal(conn, ticker: str,
                            lookback_days: int = 365) -> Dict[str, Any]:
    """Compute the large-holder (13D/13G) signal for one ticker."""
    return (compute_all_activist_signals(conn, lookback_days, ticker).get(ticker)
            or _no_activist_data())
