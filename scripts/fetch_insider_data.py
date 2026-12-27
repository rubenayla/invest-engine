#!/usr/bin/env python3
"""
Fetch SEC Form 4 insider transaction data for all tickers with CIK mappings.

Usage:
    uv run python scripts/fetch_insider_data.py
    uv run python scripts/fetch_insider_data.py --tickers AAPL,MSFT,JPM
    uv run python scripts/fetch_insider_data.py --lookback-days 365 --force-refresh
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from invest.config.logging_config import setup_logging
from invest.data.db import get_connection
from invest.data.insider_fetcher import (
    TokenBucketRateLimiter,
    _sec_get,
    fetch_insider_data_for_ticker,
    list_insider_bulk_quarters,
    load_cik_map,
    parse_insider_bulk_zip,
    quarter_end,
)
from invest.data.insider_db import (
    ensure_schema,
    get_known_accessions,
    insert_transactions,
    log_fetch,
)
from invest.data.signal_tables import incremental_since, load_fetch_log

# Below this many never-fetched tickers, per-company requests are quicker than
# downloading the quarterly data sets.
BULK_MIN_NEW_TICKERS = 25

logger = logging.getLogger(__name__)


def fetch_one_ticker(
    ticker: str,
    cik: str,
    rate_limiter: TokenBucketRateLimiter,
    since_date: str,
    force_refresh: bool,
) -> dict:
    """Fetch insider data for a single ticker. Returns summary dict."""
    conn = get_connection()
    try:
        known = set() if force_refresh else get_known_accessions(conn, ticker)

        failures: list[str] = []
        txns = fetch_insider_data_for_ticker(
            ticker, cik,
            rate_limiter=rate_limiter,
            since_date=since_date,
            known_accessions=known,
            failures=failures,
        )

        inserted = 0
        if txns:
            inserted = insert_transactions(conn, txns)

        # Anything but 'ok' makes the next run repeat this ticker's full window.
        status = f"partial: {len(failures)} filings failed" if failures else "ok"
        log_fetch(conn, ticker, cik, form4_count=len(txns), status=status)
        return {"ticker": ticker, "transactions": len(txns), "inserted": inserted}
    except Exception as exc:
        logger.warning("Failed %s: %s", ticker, exc)
        try:
            conn.rollback()
            log_fetch(conn, ticker, cik, form4_count=0, status=f"error: {exc}")
        except Exception:
            pass
        return {"ticker": ticker, "error": str(exc)}
    finally:
        conn.close()


def load_bulk_history(
    ticker_cik: dict[str, str],
    since_date: str,
    rate_limiter: TokenBucketRateLimiter,
) -> str | None:
    """Load SEC's quarterly data sets covering ``since_date`` onwards.

    Returns the last day covered, or None when nothing was loaded, so the
    per-company fetch only has to add filings made after it.
    """
    cik_to_tickers: dict[str, list[str]] = {}
    for ticker, cik in ticker_cik.items():
        cik_to_tickers.setdefault(cik.lstrip("0"), []).append(ticker)

    quarters = [(q, url) for q, url in list_insider_bulk_quarters(rate_limiter)
                if quarter_end(q) >= since_date]
    if not quarters:
        return None

    conn = get_connection()
    try:
        for quarter, url in quarters:
            txns = parse_insider_bulk_zip(_sec_get(url, rate_limiter), cik_to_tickers)
            txns = [t for t in txns if t["filing_date"] >= since_date]
            insert_transactions(conn, txns)
            logger.info("Bulk %s: %d transactions", quarter, len(txns))
    finally:
        conn.close()
    return quarter_end(quarters[0][0])


def main() -> int:
    setup_logging(log_file_path="logs/fetch_insider_data.log")

    parser = argparse.ArgumentParser(description="Fetch SEC Form 4 insider data")
    parser.add_argument("--tickers", help="Comma-separated tickers (default: all with CIK)")
    parser.add_argument("--lookback-days", type=int, default=730,
                        help="How far back to look for filings (default: 730)")
    parser.add_argument("--force-refresh", action="store_true",
                        help="Re-fetch even if accessions are already known")
    parser.add_argument("--max-workers", type=int, default=8,
                        help="Max concurrent ticker fetches (default: 8)")
    parser.add_argument("--no-bulk", action="store_true",
                        help="Never use SEC's quarterly data sets for history")
    parser.add_argument("--rate", type=float, default=8.0,
                        help="Requests per second (SEC allows 10 in total; default: 8)")
    args = parser.parse_args()

    cik_map = load_cik_map()
    if not cik_map:
        logger.error("No CIK mappings found. Cannot fetch insider data.")
        return 1

    if args.tickers:
        tickers = [t.strip().upper() for t in args.tickers.split(",")]
        # Filter to those with CIK mappings
        ticker_cik = {t: cik_map[t] for t in tickers if t in cik_map}
        missing = [t for t in tickers if t not in cik_map]
        if missing:
            logger.warning("No CIK mapping for: %s", ", ".join(missing))
    else:
        # Scope to tickers in our DB universe (not the entire SEC CIK map)
        from invest.data.stock_data_reader import StockDataReader
        try:
            universe = set(StockDataReader().get_all_tickers())
            ticker_cik = {t: cik_map[t] for t in universe if t in cik_map}
            logger.info("Scoped to %d tickers in DB universe (of %d in CIK map)",
                        len(ticker_cik), len(cik_map))
        except Exception as exc:
            logger.error("Cannot read the ticker universe: %s", exc)
            return 1

    logger.info("Fetching insider data for %d tickers (lookback=%d days)",
                len(ticker_cik), args.lookback_days)

    from datetime import datetime, timedelta
    since_date = (datetime.utcnow() - timedelta(days=args.lookback_days)).strftime("%Y-%m-%d")

    rate_limiter = TokenBucketRateLimiter(rate=args.rate, burst=8)
    start_time = time.time()

    conn = get_connection()
    try:
        ensure_schema(conn)
        last_ok = {} if args.force_refresh else load_fetch_log(conn, "insider_fetch_log")
    finally:
        conn.close()

    new_tickers = {t: c for t, c in ticker_cik.items() if t not in last_ok}
    new_since = since_date
    if len(new_tickers) >= BULK_MIN_NEW_TICKERS and not args.no_bulk:
        try:
            new_since = load_bulk_history(new_tickers, since_date, rate_limiter) or since_date
        except Exception as exc:
            logger.warning("Bulk history unavailable, fetching per company: %s", exc)
    since_by_ticker = {
        t: incremental_since(last_ok[t], since_date) if t in last_ok else new_since
        for t in ticker_cik
    }
    results = []

    with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        future_to_ticker = {
            executor.submit(
                fetch_one_ticker, ticker, cik, rate_limiter, since_by_ticker[ticker],
                args.force_refresh
            ): ticker
            for ticker, cik in ticker_cik.items()
        }

        for i, future in enumerate(as_completed(future_to_ticker), 1):
            ticker = future_to_ticker[future]
            try:
                result = future.result(timeout=300)
                results.append(result)
            except Exception as exc:
                logger.error("Unexpected error for %s: %s", ticker, exc)
                results.append({"ticker": ticker, "error": str(exc)})

            if i % 25 == 0 or i == len(future_to_ticker):
                elapsed = time.time() - start_time
                logger.info("Progress: %d/%d tickers (%.1fs elapsed)",
                            i, len(future_to_ticker), elapsed)

    elapsed = time.time() - start_time
    successful = sum(1 for r in results if "error" not in r)
    total_txns = sum(r.get("transactions", 0) for r in results)
    failed = len(results) - successful

    logger.info(
        "Insider data fetch complete: %d/%d tickers successful, "
        "%d total transactions, %d failed, %.1fs elapsed",
        successful, len(results), total_txns, failed, elapsed
    )

    if failed > 0:
        failed_tickers = [r["ticker"] for r in results if "error" in r]
        logger.info("Failed tickers: %s", ", ".join(failed_tickers[:20]))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
