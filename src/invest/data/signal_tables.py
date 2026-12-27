"""Schema and incremental-fetch helpers shared by the SEC signal tables."""

from __future__ import annotations

from datetime import datetime, timedelta


def replace_unique_key(cur, table: str, index_name: str, columns: str) -> None:
    """Swap a table's original UNIQUE constraint for a named unique index.

    The first versions of these tables keyed rows too narrowly and dropped valid
    ones. Existing databases are migrated once; afterwards this only reads the
    catalogue, so it takes no table lock.
    """
    cur.execute("SELECT to_regclass(%s)", (index_name,))
    if cur.fetchone()[0]:
        return
    cur.execute(
        "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'u'",
        (table,),
    )
    for (name,) in cur.fetchall():
        cur.execute(f'ALTER TABLE {table} DROP CONSTRAINT "{name}"')
    cur.execute(f"CREATE UNIQUE INDEX {index_name} ON {table}({columns})")


def load_fetch_log(conn, table: str) -> dict[str, str]:
    """Return {ticker: last successful fetch date} from a fetch-log table."""
    cur = conn.cursor()
    cur.execute(f"SELECT ticker, fetched_at FROM {table} WHERE status = 'ok'")
    return {ticker: fetched_at[:10] for ticker, fetched_at in cur.fetchall()}


def incremental_since(last_ok: str | None, lookback_start: str, overlap_days: int = 7) -> str:
    """Start date for a ticker: shortly before its last clean fetch, if any.

    The overlap covers filings that EDGAR publishes with an earlier filing date.
    """
    if not last_ok:
        return lookback_start
    start = datetime.strptime(last_ok, "%Y-%m-%d") - timedelta(days=overlap_days)
    return max(start.strftime("%Y-%m-%d"), lookback_start)
