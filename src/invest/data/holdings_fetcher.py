"""
SEC EDGAR 13F Institutional Holdings Fetcher

Fetches and parses 13F-HR filings (quarterly institutional holdings) from SEC EDGAR.
Iterates over a curated list of "smart money" fund CIKs.
Reuses rate limiter and HTTP helpers from insider_fetcher.
"""

import io
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from .insider_fetcher import (
    TokenBucketRateLimiter,
    _sec_get,
    fetch_submissions,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
SMART_MONEY_PATH = PROJECT_ROOT / "data" / "sec_edgar" / "smart_money_funds.json"
CUSIP_MAP_PATH = PROJECT_ROOT / "data" / "sec_edgar" / "cusip_to_ticker.json"

# SEC's fails-to-deliver files pair every CUSIP with its trading symbol. They
# are the only free public source of that mapping.
FTD_PAGE = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
CUSIP_MAP_MAX_AGE_DAYS = 30

# 13F values were reported in thousands of dollars until this filing date.
VALUE_IN_DOLLARS_SINCE = "2023-01-03"

# 13F information table XML namespace
NS_13F = "http://www.sec.gov/edgar/document/thirteenf/informationtable"


def load_smart_money_funds() -> List[Dict[str, str]]:
    """Load curated list of smart money funds from JSON."""
    if not SMART_MONEY_PATH.exists():
        logger.error("Smart money funds file not found: %s", SMART_MONEY_PATH)
        return []
    try:
        return json.loads(SMART_MONEY_PATH.read_text())
    except (json.JSONDecodeError, ValueError) as exc:
        logger.error("Failed to parse smart_money_funds.json: %s", exc)
        return []


def load_cusip_map() -> Dict[str, str]:
    """Load CUSIP -> ticker mapping. Returns empty dict if not built yet."""
    if not CUSIP_MAP_PATH.exists():
        return {}
    try:
        return json.loads(CUSIP_MAP_PATH.read_text())
    except (json.JSONDecodeError, ValueError):
        return {}


def save_cusip_map(cusip_map: Dict[str, str]) -> None:
    """Save CUSIP -> ticker mapping."""
    CUSIP_MAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSIP_MAP_PATH.write_text(json.dumps(cusip_map, indent=2, sort_keys=True))


def symbol_key(symbol: str) -> str:
    """Normalize a symbol so 'BRK-B', 'BRK.B' and 'BRKB' compare equal."""
    return re.sub(r"[^A-Z0-9]", "", symbol.upper())


def build_cusip_map(
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
    max_files: int = 8,
) -> Dict[str, str]:
    """Build a CUSIP -> symbol map from the latest fails-to-deliver files."""
    page = _sec_get(FTD_PAGE, rate_limiter).decode("utf-8", errors="replace")
    paths = re.findall(r'href="([^"]*cnsfails(\d{6}[ab])\.zip)"', page)
    newest = sorted(set(paths), key=lambda p: p[1], reverse=True)[:max_files]
    cusip_map: Dict[str, str] = {}
    for path, _ in reversed(newest):  # oldest first, so the newest symbol wins
        url = path if path.startswith("http") else f"https://www.sec.gov{path}"
        with zipfile.ZipFile(io.BytesIO(_sec_get(url, rate_limiter))) as zf:
            text = zf.read(zf.namelist()[0]).decode("latin-1")
        for line in text.splitlines()[1:]:
            parts = line.split("|")
            if len(parts) >= 3 and len(parts[1]) == 9 and parts[2]:
                cusip_map[parts[1]] = parts[2]
    return cusip_map


def get_cusip_map(
    universe: Iterable[str],
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
) -> Dict[str, str]:
    """Return CUSIP -> ticker, using the universe's own ticker spelling.

    The raw map is cached on disk and rebuilt when older than
    CUSIP_MAP_MAX_AGE_DAYS. Symbols outside the universe are kept as they are.
    Tickers with an exchange suffix ('.DE') are foreign listings that a 13F
    never reports, so they are not matched.
    """
    raw = load_cusip_map()
    fresh = raw and (
        time.time() - CUSIP_MAP_PATH.stat().st_mtime < CUSIP_MAP_MAX_AGE_DAYS * 86400)
    if not fresh:
        try:
            raw = {**raw, **build_cusip_map(rate_limiter)}
            save_cusip_map(raw)
        except Exception as exc:
            logger.warning("Could not refresh the CUSIP map: %s", exc)
    spelling = {symbol_key(t): t for t in universe if "." not in t}
    return {cusip: spelling.get(symbol_key(sym), sym) for cusip, sym in raw.items()}


def extract_13f_filings(
    submissions: Dict[str, Any],
    max_quarters: int = 4,
) -> Dict[str, List[Dict[str, str]]]:
    """Group 13F-HR filings and amendments by quarter end, newest quarter first.

    Within a quarter the filings are in filing order, original first.
    """
    recent = submissions.get("filings", {}).get("recent", {})
    quarters: Dict[str, List[Dict[str, str]]] = {}
    for form, filed, period, acc in zip(
        recent.get("form", []), recent.get("filingDate", []),
        recent.get("reportDate", []), recent.get("accessionNumber", []),
    ):
        if form in ("13F-HR", "13F-HR/A") and period:
            quarters.setdefault(period, []).append(
                {"form": form, "filing_date": filed, "accession_number": acc})
    latest = sorted(quarters, reverse=True)[:max_quarters]
    return {q: sorted(quarters[q], key=lambda f: (f["filing_date"], f["accession_number"]))
            for q in latest}


def _filing_url(cik: str, accession: str, name: str) -> str:
    return (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{accession.replace('-', '')}/{name}")


def fetch_holdings_xml(
    fund_cik: str,
    accession: str,
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
) -> str:
    """Fetch the 13F information table XML.

    Filers choose the table's file name, so it is found by elimination: a 13F
    has two XML documents and the cover page is always primary_doc.xml.
    """
    index = json.loads(_sec_get(_filing_url(fund_cik, accession, "index.json"), rate_limiter))
    names = [item["name"] for item in index.get("directory", {}).get("item", [])]
    tables = [n for n in names if n.lower().endswith(".xml") and n.lower() != "primary_doc.xml"]
    if not tables:
        raise ValueError(f"No information table in 13F {accession}")
    return _sec_get(_filing_url(fund_cik, accession, tables[0]), rate_limiter).decode(
        "utf-8", errors="replace")


def _is_restatement(
    fund_cik: str,
    accession: str,
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
) -> bool:
    """Whether an amendment replaces the original (else it only adds holdings)."""
    cover = _sec_get(_filing_url(fund_cik, accession, "primary_doc.xml"), rate_limiter)
    return b"RESTATEMENT" in cover.upper()


def parse_holdings_xml(
    xml_text: str,
    fund_name: str,
    fund_cik: str,
    filing_date: str,
    cusip_map: Dict[str, str],
    report_date: str,
) -> List[Dict[str, Any]]:
    """
    Parse 13F information table XML into one holding per security.

    A fund lists the same security once per sub-manager, so those lines are
    added up. Options (putCall) and bonds (PRN amounts) are skipped: a put is a
    bearish position and neither is a number of shares held.
    """
    root = ET.fromstring(xml_text)
    quarter = _report_date_to_quarter(report_date)
    value_scale = 1 if filing_date >= VALUE_IN_DOLLARS_SINCE else 1000

    # Try namespaced and non-namespaced paths
    info_tables = root.findall(f".//{{{NS_13F}}}infoTable") or root.findall(".//infoTable")

    holdings: Dict[str, Dict[str, Any]] = {}
    for entry in info_tables:
        if _ns_text(entry, "putCall"):
            continue
        if (_ns_text(entry, "shrsOrPrnAmt/sshPrnamtType") or "SH").upper() != "SH":
            continue
        cusip = (_ns_text(entry, "cusip") or "").upper().zfill(9)
        shares = _safe_float(_ns_text(entry, "shrsOrPrnAmt/sshPrnamt")) or 0.0
        value_usd = (_safe_float(_ns_text(entry, "value")) or 0.0) * value_scale
        if shares <= 0:
            continue
        row = holdings.setdefault(cusip, {
            "fund_name": fund_name,
            "fund_cik": fund_cik,
            "filing_date": filing_date,
            "quarter": quarter,
            "cusip": cusip,
            "ticker": cusip_map.get(cusip, ""),
            "issuer_name": (_ns_text(entry, "nameOfIssuer") or "").strip(),
            "shares": 0.0,
            "value_usd": 0.0,
        })
        row["shares"] += shares
        row["value_usd"] += value_usd

    return list(holdings.values())


def fetch_holdings_for_fund(
    fund_name: str,
    fund_cik: str,
    rate_limiter: Optional[TokenBucketRateLimiter] = None,
    known_filing_dates: Optional[Set[str]] = None,
    cusip_map: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Fetch a fund's last four quarters of holdings, amendments applied.

    Quarters whose latest filing is already stored are skipped. Rows carry the
    date of the quarter's latest filing, so a later amendment is noticed. A
    download error aborts the fund rather than storing part of a quarter.
    """
    known_filing_dates = known_filing_dates or set()
    cusip_map = load_cusip_map() if cusip_map is None else cusip_map

    all_holdings: List[Dict[str, Any]] = []
    quarters = extract_13f_filings(fetch_submissions(fund_cik, rate_limiter))
    if not quarters:
        raise ValueError(f"No 13F filings for {fund_name} (CIK {fund_cik})")

    for report_date, filings in quarters.items():
        latest_date = filings[-1]["filing_date"]
        if latest_date in known_filing_dates:
            continue
        merged: Dict[str, Dict[str, Any]] = {}
        for filing in filings:
            acc = filing["accession_number"]
            rows = parse_holdings_xml(
                fetch_holdings_xml(fund_cik, acc, rate_limiter),
                fund_name, fund_cik, filing["filing_date"], cusip_map, report_date,
            )
            if filing["form"] == "13F-HR/A" and _is_restatement(fund_cik, acc, rate_limiter):
                merged = {}
            for row in rows:
                if row["cusip"] in merged:
                    merged[row["cusip"]]["shares"] += row["shares"]
                    merged[row["cusip"]]["value_usd"] += row["value_usd"]
                else:
                    merged[row["cusip"]] = row
        for row in merged.values():
            row["filing_date"] = latest_date
        all_holdings.extend(merged.values())
    return all_holdings


def _report_date_to_quarter(report_date: str) -> str:
    """Convert a quarter-end date to a label ('2026-09-30' -> '2026Q3')."""
    year, month = report_date.split("-")[:2]
    return f"{year}Q{(int(month) + 2) // 3}"


def _ns_text(element: ET.Element, tag: str) -> Optional[str]:
    """Find text with or without 13F namespace."""
    # Try with namespace
    el = element.find(f"{{{NS_13F}}}{tag}")
    if el is None:
        # Try nested namespace path
        parts = tag.split("/")
        if len(parts) == 2:
            parent = element.find(f"{{{NS_13F}}}{parts[0]}")
            if parent is not None:
                el = parent.find(f"{{{NS_13F}}}{parts[1]}")
    if el is None:
        # Try without namespace
        el = element.find(tag)
    if el is None and "/" in tag:
        parts = tag.split("/")
        parent = element.find(parts[0])
        if parent is not None:
            el = parent.find(parts[1])
    if el is not None and el.text:
        return el.text.strip()
    return None


def _safe_float(val: Optional[str]) -> Optional[float]:
    """Safely convert string to float."""
    if val is None:
        return None
    try:
        return float(val.replace(",", ""))
    except (ValueError, TypeError):
        return None
