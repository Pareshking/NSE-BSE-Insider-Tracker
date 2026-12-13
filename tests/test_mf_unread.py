"""Per-stock flag for fund houses we don't read (streamlit_app/screens/funds_logic.unread_by_stock)."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'streamlit_app'))
from screens import funds_logic as fl  # noqa: E402


def _ch():
    return pd.DataFrame([
        # Sep quarter end: A mostly seen, B mostly not, C more than filed; hedged shares count (filed figures)
        {'amc': 'sbi', 'month': '2026-09', 'isin': 'A', 'shares': 900, 'shares_gross': 900},
        {'amc': 'axis', 'month': '2026-09', 'isin': 'B', 'shares': 50, 'shares_gross': 100},
        {'amc': 'sbi', 'month': '2026-09', 'isin': 'C', 'shares': 500, 'shares_gross': 500},
        {'amc': 'sbi', 'month': '2026-10', 'isin': 'A', 'shares': 950, 'shares_gross': 950},
    ])


def _sh():
    return pd.DataFrame([
        {'isin': 'A', 'quarter_end': '2026-06-30', 'mf_shares': 10, 'total_shares': 10_000},   # older quarter: not used
        {'isin': 'A', 'quarter_end': '2026-09-30', 'mf_shares': 1000, 'total_shares': 10_000},
        {'isin': 'B', 'quarter_end': '2026-09-30', 'mf_shares': 1000, 'total_shares': 10_000},
        {'isin': 'C', 'quarter_end': '2026-09-30', 'mf_shares': 400, 'total_shares': 10_000},
        {'isin': 'D', 'quarter_end': '2026-09-30', 'mf_shares': 0, 'total_shares': 10_000},    # no fund shares filed
        {'isin': 'E', 'quarter_end': '2026-12-31', 'mf_shares': 50, 'total_shares': 10_000},   # no month compared
    ])


def test_unread_by_stock():
    holders = pd.DataFrame([
        {'isin': 'B', 'quarter_end': '2026-09-30', 'type': 'mf', 'holder_name': 'Kotak Small Cap Fund', 'pct_of_company': 3.1},
        {'isin': 'B', 'quarter_end': '2026-09-30', 'type': 'mf', 'holder_name': 'Axis Midcap Fund', 'pct_of_company': 1.0},
        {'isin': 'B', 'quarter_end': '2026-09-30', 'type': 'banks_fi', 'holder_name': 'Union Bank of India', 'pct_of_company': 2.0},
        {'isin': 'B', 'quarter_end': '2026-06-30', 'type': 'mf', 'holder_name': 'Navi Flexi Cap Fund', 'pct_of_company': 1.5},
    ])
    u = fl.unread_by_stock(_ch(), _sh(), holders).set_index('isin')
    assert sorted(u.index) == ['A', 'B', 'C']
    a, b, c = u.loc['A'], u.loc['B'], u.loc['C']
    assert a['month'] == '2026-09' and a['ours'] == 900 and a['flag'] == '' and round(a['seen'], 2) == 0.9
    # B: 100 filed-basis shares of 1000 seen (the gross, not the hedged-net 50); 900 unread = 9% of the company
    assert b['ours'] == 100 and b['unread'] == 900 and b['unread_pct'] == 9.0 and b['flag'] == 'mostly unread'
    assert b['named'] == 'Kotak Small Cap Fund 3.10%'   # a read house, a bank and another quarter are not named
    assert c['flag'] == 'over filed' and c['unread'] == 0
    assert (u['houses'] == 2).all()


def test_unread_by_stock_empty():
    assert fl.unread_by_stock(None, _sh()).empty
    assert fl.unread_by_stock(_ch(), pd.DataFrame({'isin': ['A']})).empty


def test_unread_text():
    from screens import company
    u = fl.unread_by_stock(_ch(), _sh()).set_index('isin')
    ans, why = company._unread_text(u.loc['B'].to_dict() | {'isin': 'B'})
    assert ans.startswith('Mostly houses we don') and '10%' in ans
    assert 'Kotak' in why and 'None of them is named' in why
    assert company._unread_text(u.loc['A'].to_dict()) is None
    assert company._unread_text(u.loc['C'].to_dict())[0] == 'Our houses hold more than the filing'
