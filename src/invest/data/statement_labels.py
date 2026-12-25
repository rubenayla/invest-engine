"""Row labels that Yahoo has used for the same cash-flow item, current label first."""

from typing import Optional, Sequence

import pandas as pd

OPERATING_CASH_FLOW_ROWS = (
    'Operating Cash Flow',
    'Cash Flow From Continuing Operating Activities',
    'Total Cash From Operating Activities',
)
CAPEX_ROWS = (
    'Capital Expenditure',
    'Capital Expenditures',
    'Purchase Of PPE',
    'Net PPE Purchase And Sale',
)


def find_row(statement: Optional[pd.DataFrame], labels: Sequence[str]) -> Optional[str]:
    """Return the first label whose row exists and holds a value, or None."""
    if statement is None or statement.empty:
        return None
    return next(
        (label for label in labels if label in statement.index and statement.loc[label].notna().any()),
        None,
    )
