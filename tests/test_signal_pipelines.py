"""Regression tests for the insider, 13D/13G, 13F and House PTR pipelines."""

import io
import os
import zipfile
from datetime import date

import pytest

from invest.dashboard_components.html_generator import HTMLGenerator
from invest.data import holdings_fetcher
from invest.data.activist_db import _aggregate_stake_rows
from invest.data.activist_fetcher import extract_13d_filings, parse_13d_xml
from invest.data.holdings_db import _aggregate_holding_rows
from invest.data.insider_fetcher import (
    extract_form4_filings,
    parse_form4_xml,
    parse_insider_bulk_zip,
    quarter_end,
)
from invest.data.politician_fetcher import PtrIndexEntry, _extract_trades_from_text
from invest.data.signal_tables import incremental_since


# ── Form 4 ───────────────────────────────────────────────────────────────

def _form4(issuer_cik: str, transactions: list[tuple]) -> str:
    rows = ''.join(f"""
      <nonDerivativeTransaction>
        <transactionDate><value>{day}</value></transactionDate>
        <transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
        <transactionAmounts>
          <transactionShares><value>{shares}</value></transactionShares>
          <transactionPricePerShare><value>{price}</value></transactionPricePerShare>
        </transactionAmounts>
      </nonDerivativeTransaction>""" for day, code, shares, price in transactions)
    return f"""<ownershipDocument>
      <issuer><issuerCik>{issuer_cik}</issuerCik></issuer>
      <reportingOwner><reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>
      </reportingOwner><nonDerivativeTable>{rows}</nonDerivativeTable></ownershipDocument>"""


def test_form4_keeps_exercise_and_sale_of_the_same_share_count():
    xml = _form4('0000000042', [('2026-01-05', 'M', 1000, 10), ('2026-01-05', 'S', 1000, 50)])

    rows = parse_form4_xml(xml, 'ACME', '42', '2026-01-06', 'acc-1')

    assert [(r['transaction_type'], r['line_no']) for r in rows] == [('M', 0), ('S', 1)]


def test_form4_filed_as_owner_of_another_company_is_ignored():
    xml = _form4('0000000099', [('2026-01-05', 'P', 1000, 10)])

    assert parse_form4_xml(xml, 'ACME', '42', '2026-01-06', 'acc-1') == []


def test_form4_date_after_filing_is_treated_as_a_typo():
    xml = _form4('42', [('2062-01-05', 'P', 10, 1), ('2026-01-05-05:00', 'P', 10, 1)])

    rows = parse_form4_xml(xml, 'ACME', '42', '2026-01-06', 'acc-1')

    assert [r['transaction_date'] for r in rows] == ['2026-01-06', '2026-01-05']


def test_form4_filings_are_not_capped():
    count = 60
    submissions = {'filings': {'recent': {
        'form': ['4'] * count, 'filingDate': ['2026-01-05'] * count,
        'accessionNumber': [str(i) for i in range(count)], 'primaryDocument': ['x.xml'] * count,
    }}}

    assert len(extract_form4_filings(submissions, since_date='2025-01-01')) == count


def test_bulk_data_set_gives_every_share_class_its_rows():
    files = {
        'SUBMISSION.tsv': 'ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\tISSUERCIK\n'
                          'a1\t31-JUL-2026\t4\t0000000042\n'
                          'a2\t31-JUL-2026\t4\t0000000099\n'
                          'a3\t31-JUL-2026\t4/A\t0000000042\n',
        'REPORTINGOWNER.tsv': 'ACCESSION_NUMBER\tRPTOWNERNAME\tRPTOWNER_RELATIONSHIP\tRPTOWNER_TITLE\n'
                              'a1\tDOE JANE\tOfficer\tCEO\n',
        'NONDERIV_TRANS.tsv': 'ACCESSION_NUMBER\tTRANS_DATE\tTRANS_CODE\tTRANS_SHARES\t'
                              'TRANS_PRICEPERSHARE\tSHRS_OWND_FOLWNG_TRANS\n'
                              + ''.join(f'{a}\t30-JUL-2026\tP\t100.0\t5.0\t100.0\n'
                                        for a in ('a1', 'a2', 'a3')),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, content in files.items():
            zf.writestr(name, content)

    rows = parse_insider_bulk_zip(buf.getvalue(), {'42': ['ACME-A', 'ACME-B']})

    assert [r['ticker'] for r in rows] == ['ACME-A', 'ACME-B']
    assert rows[0]['transaction_date'] == '2026-07-30'
    assert (rows[0]['reporter_title'], rows[0]['is_open_market']) == ('CEO', 1)


def test_quarter_end_and_incremental_window():
    assert quarter_end('2026q3') == '2026-09-30'
    assert quarter_end('2025q4') == '2025-12-31'
    assert incremental_since(None, '2025-01-01') == '2025-01-01'
    assert incremental_since('2026-01-10', '2025-01-01') == '2026-01-03'


# ── 13D / 13G ────────────────────────────────────────────────────────────

SCHEDULE_13D = """<edgarSubmission xmlns="http://www.sec.gov/edgar/schedule13D"><formData>
  <coverPageHeader><issuerInfo><issuerCIK>0000000042</issuerCIK></issuerInfo></coverPageHeader>
  <reportingPersons>
    <reportingPersonInfo><reportingPersonName>Small Fund LP</reportingPersonName>
      <aggregateAmountOwned>100</aggregateAmountOwned><percentOfClass>2.5</percentOfClass>
    </reportingPersonInfo>
    <reportingPersonInfo><reportingPersonName>Big Adviser LLC</reportingPersonName>
      <aggregateAmountOwned>400.00</aggregateAmountOwned><percentOfClass>9.6</percentOfClass>
    </reportingPersonInfo>
  </reportingPersons>
  <items1To7><item4><transactionPurpose>Seek  board
   seats.</transactionPurpose></item4></items1To7></formData></edgarSubmission>"""

SCHEDULE_13G = """<edgarSubmission xmlns="http://www.sec.gov/edgar/schedule13g"><formData>
  <coverPageHeader><issuerInfo><issuerCik>0000000042</issuerCik></issuerInfo></coverPageHeader>
  <coverPageHeaderReportingPersonDetails><reportingPersonName>Index Co</reportingPersonName>
    <reportingPersonBeneficiallyOwnedAggregateNumberOfShares>700
    </reportingPersonBeneficiallyOwnedAggregateNumberOfShares><classPercent>7.1</classPercent>
  </coverPageHeaderReportingPersonDetails></formData></edgarSubmission>"""


def test_renamed_schedule_forms_are_found_and_own_filings_skipped():
    submissions = {'filings': {'recent': {
        'form': ['SCHEDULE 13D', 'SCHEDULE 13G/A', 'SC 13D', '10-K', 'SCHEDULE 13G'],
        'filingDate': ['2026-01-05'] * 5,
        'accessionNumber': ['1-26-1', '1-26-2', '1-26-3', '1-26-4', '0000000042-26-5'],
        'primaryDocument': ['x.xml'] * 5,
    }}}

    found = extract_13d_filings(submissions, since_date='2025-01-01', own_cik='42')

    assert [f['form_type'] for f in found] == ['SCHEDULE 13D', 'SCHEDULE 13G/A', 'SC 13D']


def test_schedule_13d_group_is_one_stake():
    stakes = parse_13d_xml(SCHEDULE_13D, 'ACME', '42', '2026-01-05', 'a', 'SCHEDULE 13D')

    assert len(stakes) == 1
    assert (stakes[0]['holder_name'], stakes[0]['percent_of_class'], stakes[0]['shares_held']) == (
        'Big Adviser LLC', 9.6, 400.0)
    assert stakes[0]['is_activist'] == 1
    assert stakes[0]['purpose_text'] == 'Seek board seats.'


def test_one_share_claimed_as_a_large_stake_is_ignored():
    junk = SCHEDULE_13D.replace('400.00', '1.00')
    assert parse_13d_xml(junk, 'ACME', '42', '2026-01-05', 'a', 'SCHEDULE 13D') == []


def test_schedule_13g_is_passive_and_other_issuers_are_ignored():
    stakes = parse_13d_xml(SCHEDULE_13G, 'ACME', '0000000042', '2026-01-05', 'a', 'SCHEDULE 13G')
    assert (stakes[0]['percent_of_class'], stakes[0]['is_activist']) == (7.1, 0)

    assert parse_13d_xml(SCHEDULE_13G, 'BANK', '7', '2026-01-05', 'a', 'SCHEDULE 13G') == []


def test_stake_signal_counts_current_holders_not_filings():
    signal = _aggregate_stake_rows([
        ('Fund A', 'SCHEDULE 13D/A', 8.0, '2026-06-01', 1),
        ('Fund B', 'SCHEDULE 13D', 6.0, '2026-05-01', 1),
        ('Index Co', 'SCHEDULE 13G/A', 0.0, '2026-04-01', 0),
        ('FUND A', 'SCHEDULE 13D/A', 9.0, '2026-03-01', 1),
        ('Index Co', 'SCHEDULE 13G', 9.0, '2026-02-01', 0),
        ('Old Holder', 'SCHEDULE 13G', 9.0, '2024-02-01', 0),
    ], cutoff='2025-12-01')

    assert (signal['activist_count'], signal['activist_reducing_count']) == (2, 1)
    assert (signal['passive_count'], signal['total_holders_5pct']) == (0, 2)
    assert signal['max_stake_pct'] == 8.0
    assert (signal['recent_activist_name'], signal['recent_activist_change']) == ('Fund A', 'reduced')


# ── 13F ──────────────────────────────────────────────────────────────────

def _info_table(rows: list[tuple]) -> str:
    entries = ''.join(f"""<infoTable><nameOfIssuer>ACME</nameOfIssuer><cusip>{cusip}</cusip>
      <value>{value}</value><shrsOrPrnAmt><sshPrnamt>{shares}</sshPrnamt>
      <sshPrnamtType>{kind}</sshPrnamtType></shrsOrPrnAmt>{extra}</infoTable>"""
                      for cusip, value, shares, kind, extra in rows)
    return f'<informationTable xmlns="{holdings_fetcher.NS_13F}">{entries}</informationTable>'


def test_13f_adds_manager_lines_and_skips_options_and_bonds():
    xml = _info_table([
        ('000000001', 500, 10, 'SH', ''), ('000000001', 250, 5, 'SH', ''),
        ('000000001', 900, 90, 'SH', '<putCall>Put</putCall>'), ('000000002', 100, 100, 'PRN', ''),
    ])

    rows = holdings_fetcher.parse_holdings_xml(
        xml, 'Fund', '1', '2026-11-14', {'000000001': 'ACME'}, '2026-09-30')

    assert [(r['ticker'], r['shares'], r['value_usd'], r['quarter']) for r in rows] == [
        ('ACME', 15.0, 750.0, '2026Q3')]


@pytest.mark.parametrize(('filed', 'expected'), [('2022-11-14', 500_000.0), ('2023-02-14', 500.0)])
def test_13f_value_unit_changed_in_2023(filed, expected):
    xml = _info_table([('000000001', 500, 10, 'SH', '')])
    rows = holdings_fetcher.parse_holdings_xml(xml, 'Fund', '1', filed, {}, '2022-09-30')
    assert rows[0]['value_usd'] == expected


@pytest.mark.parametrize(('restated', 'expected'), [(True, 7.0), (False, 17.0)])
def test_13f_amendment_replaces_or_extends_the_original(monkeypatch, restated, expected):
    monkeypatch.setattr(holdings_fetcher, 'fetch_submissions', lambda *a: {'filings': {'recent': {
        'form': ['13F-HR/A', '13F-HR'], 'filingDate': ['2026-09-02', '2026-08-14'],
        'reportDate': ['2026-06-30'] * 2, 'accessionNumber': ['amend', 'orig']}}})
    tables = {'orig': _info_table([('000000001', 1, 10, 'SH', '')]),
              'amend': _info_table([('000000001', 1, 7, 'SH', '')])}
    monkeypatch.setattr(holdings_fetcher, 'fetch_holdings_xml', lambda cik, acc, rl: tables[acc])
    monkeypatch.setattr(holdings_fetcher, '_is_restatement', lambda *a: restated)

    rows = holdings_fetcher.fetch_holdings_for_fund('Fund', '1', cusip_map={})

    assert [(r['shares'], r['filing_date']) for r in rows] == [(expected, '2026-09-02')]


def test_holdings_signal_reports_exits_and_new_positions():
    signal = _aggregate_holding_rows([
        ('Buyer', 100, 1000, 1, True),
        ('Seller', 300, 3000, 2, True),
        ('Holder', 50, 500, 1, True), ('Holder', 40, 400, 2, True),
        ('First Filing', 9, 90, 1, False),
    ])

    assert signal['smart_money_holders'] == 3
    assert signal['new_positions'] == ['Buyer']
    assert signal['exited_positions'] == ['Seller']
    assert signal['quarter_change'] == 100 - 300 + 10
    assert signal['total_smart_money_value_usd'] == 1590


def test_cusip_map_uses_universe_spelling(monkeypatch, tmp_path):
    monkeypatch.setattr(holdings_fetcher, 'CUSIP_MAP_PATH', tmp_path / 'map.json')
    monkeypatch.setattr(holdings_fetcher, 'build_cusip_map',
                        lambda rl: {'1': 'BRKB', '2': 'ABDE', '3': 'ZZZ'})

    assert holdings_fetcher.get_cusip_map(['BRK-B', 'AB.DE']) == {'1': 'BRK-B', '2': 'ABDE', '3': 'ZZZ'}


# ── House PTRs ───────────────────────────────────────────────────────────

PTR_TEXT = """SP Apple Inc. - Common Stock (AAPL)
[ST]
S (partial) 12/24/202512/24/2025$5,000,001 -
$25,000,000
F\x00\x00 S\x00\x00: New
D\x00: Sold 45,000 shares.
SP Apple Inc. - Common Stock (AAPL)
[OP]
P 12/30/202512/30/2025$250,001 -
$500,000
D\x00: Purchased 20 call options with a strike price of $100.
Berkshire Hathaway Inc. (BRK.B) [ST]
Filing ID #20033725
ID Owner Asset Transaction
Type
Date Notification
Date
Amount Cap.
Gains >
$200?
P 01/16/202601/16/2026$1,001 - $15,000
Tesla, Inc. (TSLA) [OP]
P 01/16/202601/16/2026$1,001 - $15,000
D\x00: Purchased 10 put options.
Apple Inc. 4.5% bond (AAPL) [CS]
P 01/16/202601/16/2026$1,001 - $15,000
"""


def test_ptr_rows_never_mix_with_their_neighbours():
    entry = PtrIndexEntry('1', 'Doe, Jane', 'CA01', 2026, '1/23/2026')

    trades = _extract_trades_from_text(PTR_TEXT, entry)

    assert [(t['ticker'], t['transaction_type'], t['transaction_date'], t['amount_min'])
            for t in trades] == [
        ('AAPL', 'S', '2025-12-24', 5_000_001),
        ('AAPL', 'P', '2025-12-30', 250_001),
        ('BRK-B', 'P', '2026-01-16', 1_001),
    ]


# ── Rendering ────────────────────────────────────────────────────────────

def test_signals_cell_names_the_politician_who_traded_that_way():
    cell = HTMLGenerator()._format_signals_cell({}, {}, {}, {}, 'ACME', politician={
        'has_data': True, 'buy_count': 1, 'sell_count': 1, 'weighted_score': 2.0,
        'top_politicians': [{'name': 'Seller, Sam', 'buys': 0, 'sells': 1},
                            {'name': 'Buyer, Bea', 'buys': 1, 'sells': 0}],
    })

    assert '1 congress buy · Buyer' in cell
    assert 'Seller' not in cell


def test_signals_cell_escapes_holder_and_shows_direction():
    cell = HTMLGenerator()._format_signals_cell({}, {
        'has_data': True, 'activist_count': 1, 'passive_count': 0, 'max_stake_pct': 20.0,
        'recent_activist_name': 'A&B <Fund>', 'recent_activist_pct': 9.0,
        'recent_activist_change': 'reduced',
    }, {}, {}, 'ACME')

    assert '13D stake 9% A&amp;B &lt;Fund&gt; ↓' in cell


# ── Database round trip (needs TEST_DB_URL) ──────────────────────────────

@pytest.mark.skipif(not os.environ.get('TEST_DB_URL'), reason='needs a disposable database')
def test_storage_round_trip_and_migration():
    from invest.data import activist_db, holdings_db, insider_db, politician_db
    from invest.data.db import get_connection

    conn = get_connection()
    cur = conn.cursor()
    for table in ('insider_transactions', 'activist_stakes', 'fund_holdings', 'politician_trades'):
        cur.execute(f'DROP TABLE IF EXISTS {table}')
    # A table created by an earlier version, with the key that lost rows.
    cur.execute("""CREATE TABLE insider_transactions (
        id SERIAL PRIMARY KEY, ticker TEXT NOT NULL, cik TEXT NOT NULL,
        accession_number TEXT NOT NULL, filing_date TEXT NOT NULL, transaction_date TEXT NOT NULL,
        reporter_name TEXT NOT NULL, reporter_title TEXT, transaction_type TEXT NOT NULL,
        shares REAL NOT NULL, price_per_share REAL, shares_owned_after REAL,
        is_open_market INTEGER DEFAULT 0,
        UNIQUE(accession_number, reporter_name, transaction_date, shares))""")
    for module in (insider_db, activist_db, holdings_db, politician_db):
        module.ensure_schema(conn)
        module.ensure_schema(conn)

    xml = _form4('42', [('2026-01-05', 'M', 1000, 10), ('2026-01-05', 'S', 1000, 50)])
    for ticker in ('ACME-A', 'ACME-B'):
        rows = parse_form4_xml(xml, ticker, '42', '2026-01-06', 'acc-1')
        for _ in range(2):
            insider_db.insert_transactions(conn, rows)
        stakes = parse_13d_xml(SCHEDULE_13D, ticker, '42', '2099-01-05', 'a', 'SCHEDULE 13D')
        assert activist_db.insert_stakes(conn, stakes) == 1
        assert activist_db.insert_stakes(conn, stakes) == 0
        assert activist_db.compute_activist_signal(conn, ticker)['activist_count'] == 1
    cur.execute('SELECT COUNT(*) FROM insider_transactions')
    assert cur.fetchone()[0] == 4

    # A purchase reported in the issuer's home currency has no dollar value.
    cur.execute('DROP TABLE IF EXISTS current_stock_data')
    cur.execute('CREATE TABLE current_stock_data (ticker TEXT, country TEXT, current_price REAL)')
    cur.execute("INSERT INTO current_stock_data VALUES ('BRZ', 'Brazil', 2.5), ('USA', 'United States', 2.5)")
    today = date.today().isoformat()
    for ticker in ('BRZ', 'USA'):
        insider_db.insert_transactions(conn, parse_form4_xml(
            _form4('42', [(today, 'P', 100, 18), (today, 'P', 100, 2)]), ticker, '42', today, 'fx'))
    signals = insider_db.compute_all_insider_signals(conn)
    assert (signals['BRZ']['buy_count'], signals['BRZ']['dollar_conviction']) == (2, 200)
    assert signals['USA']['dollar_conviction'] == 2000
    assert insider_db.compute_insider_signal(conn, 'BRZ') == signals['BRZ']

    holding = {'fund_name': 'F', 'fund_cik': '1', 'cusip': '1', 'ticker': 'ACME', 'value_usd': 1}
    holdings_db.insert_holdings(conn, [
        {**holding, 'quarter': '2026Q2', 'filing_date': '2026-08-14', 'shares': 5},
        {**holding, 'quarter': '2026Q3', 'filing_date': '2026-11-14', 'shares': 8}])
    holdings_db.insert_holdings(conn, [
        {**holding, 'quarter': '2026Q3', 'filing_date': '2026-11-20', 'shares': 9}])
    assert holdings_db.compute_holdings_signal(conn, 'ACME')['quarter_change'] == 4

    entry = PtrIndexEntry('1', 'Doe, Jane', 'CA01', 2026, '1/23/2026')
    trades = _extract_trades_from_text(PTR_TEXT, entry)
    assert politician_db.insert_trades(conn, trades) == 3
    assert politician_db.insert_trades(conn, trades) == 0
    politician_db.log_doc(conn, 'bad', 'X', 'House', 2026, 0, status='error: timeout')
    politician_db.log_doc(conn, 'good', 'X', 'House', 2026, 0)
    assert politician_db.get_known_doc_ids(conn) == {'good'}
    assert politician_db.get_known_doc_ids(conn, 2026) == {'good'}
    conn.close()
