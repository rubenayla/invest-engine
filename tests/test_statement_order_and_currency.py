"""Classic models must use the latest fiscal year, in the share price's currency.

PostgreSQL JSONB re-sorts object keys, so statements come back oldest year first
even though Yahoo supplies them newest first.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from invest.data.stock_data_reader import StockDataReader
from invest.valuation.dcf_model import DCFModel, EnhancedDCFModel
from invest.valuation.model_registry import ModelRegistry
from invest.valuation.rim_model import RIMModel
from scripts import run_classic_valuations as runner

YEARS = [f'{y}-12-31 00:00:00' for y in (2022, 2023, 2024, 2025)]  # JSONB order


def _row(name, *values):
    return {'index': name, **dict(zip(YEARS, values))}


CASHFLOW = [
    _row('Free Cash Flow', 900.0, 300.0, 200.0, 100.0),
    _row('Operating Cash Flow', 1000.0, 400.0, 300.0, 200.0),
    _row('Capital Expenditure', -100.0, -100.0, -100.0, -100.0),
]
BALANCE_SHEET = [
    _row('Stockholders Equity', 1000.0, 1200.0, 1400.0, 1600.0),
    _row('Total Debt', 50.0, 60.0, 70.0, 80.0),
    _row('Cash And Cash Equivalents', 5.0, 6.0, 7.0, 8.0),
]
INCOME = [
    _row('Total Revenue', 1000.0, 1100.0, 1210.0, 1331.0),
    _row('Net Income', 800.0, 300.0, 200.0, 160.0),
]


@pytest.fixture
def db_stock():
    """Stock data as StockDataReader returns it from a JSONB row."""
    row = MagicMock()
    values = {
        'ticker': 'TEST', 'current_price': 10.0, 'shares_outstanding': 100.0,
        'sector': 'Industrials', 'currency': 'USD', 'financial_currency': 'USD', 'exchange_rate_used': None,
        'cashflow_json': CASHFLOW, 'balance_sheet_json': BALANCE_SHEET, 'income_json': INCOME,
    }
    row.__getitem__.side_effect = values.get
    row.get.side_effect = values.get
    conn = MagicMock()
    conn.cursor.return_value.fetchone.return_value = row
    signals = ('insider', 'activist', 'holdings', 'japan', 'politician')
    patches = [patch.object(StockDataReader, f'get_{s}_signal', return_value=None) for s in signals]
    for p in patches:
        p.start()
    yield StockDataReader().get_stock_data('TEST', conn=conn)
    for p in patches:
        p.stop()


def _load(stock):
    reader = Mock()
    reader.get_stock_data.return_value = stock
    reader.get_market_inputs.return_value = {}
    return runner.load_stock_data('TEST', reader)


def test_reader_uses_latest_year_for_cash_flow(db_stock):
    assert db_stock['info']['freeCashflow'] == 100.0
    assert db_stock['info']['operatingCashflow'] == 200.0


def test_reader_skips_missing_latest_year():
    reader = StockDataReader()
    rows = reader._newest_first([{'index': 'Free Cash Flow', YEARS[0]: 1.0, YEARS[2]: 3.0, YEARS[3]: None}])
    assert list(rows[0]) == ['index', YEARS[3], YEARS[2], YEARS[0]]
    assert reader._latest_value(rows, 'Free Cash Flow') == 3.0


def test_models_use_latest_year(db_stock):
    data = _load(db_stock)
    assert DCFModel()._get_free_cash_flow(data) == 100.0
    # Mean of 2023-2025 operating cash flow (300) less mean investment (100)
    assert EnhancedDCFModel()._get_free_cash_flow(data) == pytest.approx(200.0)
    assert RIMModel()._calculate_roe(data) == pytest.approx(0.10)
    net_debt_adjusted = DCFModel()._convert_to_equity_value(1000.0, data)
    assert net_debt_adjusted == pytest.approx(1000.0 - 80.0 + 8.0)


def test_growth_rate_is_the_same_for_database_and_live_data(db_stock):
    """Yahoo frames arrive newest first; both routes must give +10%, not -9%."""
    live = {'income': pd.DataFrame(INCOME).set_index('index')[YEARS[::-1]]}
    assert DCFModel()._calculate_revenue_cagr(live) == pytest.approx(0.10)
    assert DCFModel()._calculate_revenue_cagr(_load(db_stock)) == pytest.approx(0.10)


def _in_currency(stock, price_currency, financial_currency, price, per_share, rate_used):
    """Re-express a USD stock as the fetcher would store a foreign listing."""
    fx = rate_used or 1.0
    stock['info'].update(
        currency=price_currency, financialCurrency=financial_currency, currentPrice=price,
        # Yahoo gives these two in the trading currency; the fetcher still
        # multiplies them by the reporting-currency rate.
        trailingEps=1.6 * per_share * fx, bookValue=16.0 * per_share * fx,
        revenuePerShare=13.31,
    )
    stock['financials']['_exchange_rate_used'] = rate_used
    return stock


@pytest.mark.parametrize(
    ('price_currency', 'financial_currency', 'units_per_usd', 'major_per_usd', 'rate_used'),
    [
        ('USD', 'USD', 1.0, 1.0, None),
        ('EUR', 'EUR', 0.8, 0.8, 1.25),
        ('JPY', 'JPY', 160.0, 160.0, 0.00625),
        ('GBp', 'GBP', 80.0, 0.8, 1.25),
        ('GBp', 'USD', 80.0, 0.8, None),
        ('USD', 'TWD', 1.0, 1.0, 0.03125),
        ('EUR', 'USD', 0.8, 0.8, None),
    ],
)
def test_upside_does_not_depend_on_currency(
    db_stock, price_currency, financial_currency, units_per_usd, major_per_usd, rate_used
):
    """The same business at the same value must show the same upside anywhere."""
    registry = ModelRegistry()
    rates = {'USD': 1.0, 'EUR': 1.25, 'GBP': 1.25, 'JPY': 0.00625, 'TWD': 0.03125}

    def upsides(stock):
        with patch.object(runner, 'get_rate', side_effect=rates.__getitem__):
            data = _load(stock)
        results = {m: runner.run_valuation(registry, m, 'TEST', data) for m in ('dcf', 'rim', 'simple_ratios')}
        assert all(r['suitable'] for r in results.values()), results
        return {m: r['upside'] for m, r in results.items()}

    import copy
    baseline = upsides(_in_currency(copy.deepcopy(db_stock), 'USD', 'USD', 10.0, 1.0, None))
    foreign = upsides(_in_currency(
        copy.deepcopy(db_stock), price_currency, financial_currency,
        10.0 * units_per_usd, major_per_usd, rate_used,
    ))
    assert foreign == pytest.approx(baseline)
