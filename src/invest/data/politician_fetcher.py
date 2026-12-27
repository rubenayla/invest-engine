"""
US House Periodic Transaction Report (PTR) Fetcher.

Pipeline:
  1. Download bulk-year ZIP from disclosures-clerk.house.gov
  2. Parse XML index to get (politician, FilingType=P, DocID) tuples
  3. For each new DocID, fetch the PDF and extract trade rows

PDFs are issued by the House Clerk under
https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/<year>/<doc_id>.pdf

Senate eFD requires session/JS handling and is intentionally not covered here.
"""

from __future__ import annotations

import io
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen

import pypdf

logger = logging.getLogger(__name__)

USER_AGENT = 'InvestAnalyzer admin@example.com'
HOUSE_BULK_URL = 'https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{year}FD.zip'
HOUSE_PDF_URL = 'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{doc_id}.pdf'

# One transaction in the extracted PDF text, e.g.
#   Common Stock (AVGO) [ST] S (partial) 09/24/202610/02/2026$1,001 - $15,000
TRADE_RE = re.compile(
    r'\((?P<ticker>[A-Z]{1,5}(?:[./-][A-Z]{1,2})?)\)\s*'
    r'\[(?P<asset>[A-Z]{2})\]\s*'
    r'(?P<type>[PSE])(?:\s*\(partial\))?\s*'
    r'(?P<traded>\d{2}/\d{2}/\d{4})\s*(?P<notified>\d{2}/\d{2}/\d{4})\s*'
    r'(?P<over>Over\s*)?\$(?P<low>[\d,]+)(?:\s*-\s*\$(?P<high>[\d,]+))?'
)
# Page footers and headers can fall in the middle of a transaction.
PAGE_BREAK_RE = re.compile(
    r'Filing ID #\d+|ID Owner Asset Transaction\s*Type\s*Date Notification\s*Date\s*'
    r'Amount Cap\.\s*Gains >\s*\$200\?'
)
# Asset codes that are not a position in the company's shares: corporate bonds
# and government securities.
NON_EQUITY_ASSETS = {'CS', 'GS'}


class TokenBucketRateLimiter:
    """Thread-safe token bucket rate limiter (mirrors insider_fetcher.py)."""

    def __init__(self, rate: float = 4.0, burst: int = 4):
        self.rate = rate
        self.burst = burst
        self._tokens = float(burst)
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                elapsed = now - self._last_refill
                self._tokens = min(self.burst, self._tokens + elapsed * self.rate)
                self._last_refill = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
            time.sleep(0.05)


class ScannedPtrError(Exception):
    """The PTR was filed on paper, so its PDF holds images and no text."""


@dataclass
class PtrIndexEntry:
    doc_id: str
    politician_name: str
    state_district: Optional[str]
    year: int
    filing_date: str  # MM/DD/YYYY


def fetch_ptr_index(year: int, rate_limiter: TokenBucketRateLimiter) -> List[PtrIndexEntry]:
    """Download and parse the bulk-year XML index, returning only PTR entries."""
    rate_limiter.acquire()
    url = HOUSE_BULK_URL.format(year=year)
    req = Request(url, headers={'User-Agent': USER_AGENT})
    with urlopen(req, timeout=60) as resp:
        zip_bytes = resp.read()

    entries: List[PtrIndexEntry] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        xml_name = next((n for n in zf.namelist() if n.lower().endswith('.xml')), None)
        if not xml_name:
            logger.warning('No XML file in %s', url)
            return entries
        xml_bytes = zf.read(xml_name)

    root = ET.fromstring(xml_bytes)
    for member in root.findall('Member'):
        filing_type = (member.findtext('FilingType') or '').strip()
        if filing_type != 'P':  # P = Periodic Transaction Report
            continue
        doc_id = (member.findtext('DocID') or '').strip()
        if not doc_id:
            continue
        last = (member.findtext('Last') or '').strip()
        first = (member.findtext('First') or '').strip()
        suffix = (member.findtext('Suffix') or '').strip()
        name = f"{last}, {first}".strip(', ')
        if suffix:
            name = f'{name} {suffix}'
        entries.append(
            PtrIndexEntry(
                doc_id=doc_id,
                politician_name=name,
                state_district=(member.findtext('StateDst') or '').strip() or None,
                year=year,
                filing_date=(member.findtext('FilingDate') or '').strip(),
            )
        )
    return entries


def fetch_and_parse_ptr_pdf(
    entry: PtrIndexEntry,
    rate_limiter: TokenBucketRateLimiter,
) -> List[Dict[str, Any]]:
    """Download a single PTR PDF and extract trade rows."""
    rate_limiter.acquire()
    url = HOUSE_PDF_URL.format(year=entry.year, doc_id=entry.doc_id)
    req = Request(url, headers={'User-Agent': USER_AGENT})
    # Errors propagate so the caller logs the document as failed and retries it.
    with urlopen(req, timeout=60) as resp:
        pdf_bytes = resp.read()

    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    text = '\n'.join(page.extract_text() or '' for page in reader.pages)
    if not text.strip():
        raise ScannedPtrError(entry.doc_id)

    return _extract_trades_from_text(text, entry)


def _extract_trades_from_text(text: str, entry: PtrIndexEntry) -> List[Dict[str, Any]]:
    """Extract every listed-equity transaction from a PTR's text.

    Each transaction is matched as one unit, so a date, type or amount can never
    be taken from a neighbouring row.
    """
    text = PAGE_BREAK_RE.sub(' ', text.replace('\x00', ''))
    text = re.sub(r'\s+', ' ', text)
    matches = list(TRADE_RE.finditer(text))

    trades: List[Dict[str, Any]] = []
    for i, m in enumerate(matches):
        if m['asset'] in NON_EQUITY_ASSETS:
            continue
        next_start = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        note = text[m.end():min(next_start, m.end() + 300)]
        # Buying puts is a bearish bet, so neither side of a put trade can be
        # counted as buying or selling the stock.
        if m['asset'] == 'OP' and re.search(r'\bputs?\b', note, re.IGNORECASE):
            continue

        tx_date = _normalize_date(m['traded'])
        disc_date = _normalize_date(m['notified'])
        # Sanity rewind: PDFs occasionally have transaction year typo'd to
        # match the disclosure year. Disclosure must be on/after the trade.
        if tx_date > disc_date:
            tx_date = _rewind_year(tx_date)

        low = float(m['low'].replace(',', ''))
        trades.append({
            'ticker': re.sub(r'[./]', '-', m['ticker']),
            'politician_name': entry.politician_name,
            'party': None,  # Not in House XML; could enrich later
            'chamber': 'House',
            'state_district': entry.state_district,
            'transaction_date': tx_date,
            'disclosure_date': disc_date,
            'transaction_type': m['type'],
            'amount_min': low + 1 if m['over'] else low,
            'amount_max': float(m['high'].replace(',', '')) if m['high'] else None,
            'asset_description': text[max(0, m.start() - 60):m.end()][:200],
            'doc_id': entry.doc_id,
            'source': 'house_clerk',
        })

    return _dedupe_trades(trades)


def _normalize_date(mdY: str) -> str:
    """Convert MM/DD/YYYY to YYYY-MM-DD."""
    try:
        m, d, y = mdY.split('/')
        return f'{int(y):04d}-{int(m):02d}-{int(d):02d}'
    except (ValueError, AttributeError):
        return mdY


def _rewind_year(iso_date: str) -> str:
    """Subtract 1 year from a YYYY-MM-DD string. Returns input on error."""
    try:
        y, m, d = iso_date.split('-')
        return f'{int(y) - 1:04d}-{m}-{d}'
    except (ValueError, AttributeError):
        return iso_date


def _dedupe_trades(trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    unique = []
    for t in trades:
        key = (t['ticker'], t['transaction_date'], t['transaction_type'], t['amount_min'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(t)
    return unique
