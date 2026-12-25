"""Cash-flow rows must be found under Yahoo's current labels as well as the old ones."""

from types import SimpleNamespace

import pandas as pd
import pytest

from invest import dividend_aware_dcf, standard_dcf
from invest.data.statement_labels import CAPEX_ROWS, find_row
from invest.valuation.dcf_model import DCFModel
from invest.valuation.ensemble_model import EnsembleModel
from invest.valuation.growth_dcf_model import GrowthAdjustedDCFModel
from invest.valuation.model_registry import ModelRegistry

YEARS = pd.to_datetime(['2025-12-31', '2024-12-31', '2023-12-31'])
CURRENT = ('Operating Cash Flow', 'Capital Expenditure')
OLD = ('Total Cash From Operating Activities', 'Capital Expenditures')
both_labels = pytest.mark.parametrize('labels', [CURRENT, OLD], ids=['current', 'old'])


def _statement(rows):
    return pd.DataFrame.from_dict(rows, orient='index', columns=YEARS)


def _data(labels, capex=(-100.0, -80.0, -60.0)):
    ocf_label, capex_label = labels
    return {
        'info': {'sector': 'Healthcare', 'industry': 'Medical Devices', 'symbol': 'TEST', 'longName': 'Test'},
        'cashflow': _statement({ocf_label: [300.0, 250.0, 200.0], capex_label: list(capex)}),
        'income': _statement({'Total Revenue': [1000.0, 1000.0, 1000.0]}),
    }


@both_labels
def test_growth_dcf_uses_historical_capex(labels):
    # 25th percentile of 10%, 8% and 6% of revenue is 7%.
    assert GrowthAdjustedDCFModel()._estimate_historical_minimum_capex(_data(labels)) == pytest.approx(70.0)


@both_labels
@pytest.mark.parametrize('selector', [ModelRegistry, EnsembleModel])
def test_model_selection_sees_cash_flow_and_heavy_capex(labels, selector):
    chooser = selector()
    assert chooser._has_positive_cash_flow(_data(labels))
    assert chooser._is_reinvestment_heavy(_data(labels))
    assert not chooser._is_reinvestment_heavy(_data(labels, capex=(-10.0, -10.0, -10.0)))


@both_labels
def test_basic_dcf_derives_free_cash_flow(labels):
    assert DCFModel()._get_free_cash_flow(_data(labels)) == pytest.approx(200.0)


@both_labels
def test_older_dcf_functions_subtract_capex(labels, monkeypatch):
    cashflow = _data(labels)['cashflow']
    expected = (200.0 + 170.0 + 140.0) / 3  # operating cash flow less spending, averaged
    stock = SimpleNamespace(cashflow=cashflow, info={'sector': 'Healthcare'})

    assert dividend_aware_dcf._calculate_normalized_fcf(stock, 1.0, True, False) == pytest.approx(expected)

    monkeypatch.setattr(standard_dcf.yf, 'Ticker', lambda ticker: stock)
    common = dict(ticker='TEST', shares=10.0, cash=0.0, debt=0.0, current_price=10.0, verbose=False)
    derived = standard_dcf.calculate_dcf(fcf=1.0, use_normalized_fcf=True, **common)
    direct = standard_dcf.calculate_dcf(fcf=expected, use_normalized_fcf=False, **common)
    assert derived['fair_value_per_share'] == pytest.approx(direct['fair_value_per_share'])


def test_find_row_skips_empty_rows():
    statement = _statement({'Capital Expenditure': [None] * 3, 'Purchase Of PPE': [-5.0, -4.0, -3.0]})
    assert find_row(statement, CAPEX_ROWS) == 'Purchase Of PPE'
    assert find_row(_statement({'Other': [1.0, 1.0, 1.0]}), CAPEX_ROWS) is None
    assert find_row(None, CAPEX_ROWS) is None
