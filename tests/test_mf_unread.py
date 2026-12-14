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


def test_isin_change_is_one_company():
    # JSW Dulux (split Oct 2026): the houses' Sep month-end on the old ISIN, the filing kept under the new one;
    # the houses' own bridge (isin_before) links them. Figures from the stored tables, 14 Dec 2026.
    ch = pd.DataFrame([
        {'amc': 'sbi', 'month': '2026-09', 'isin': 'INE133A01011', 'shares': 8_441_311, 'shares_gross': 8_441_311},
        {'amc': 'sbi', 'month': '2026-10', 'isin': 'INE133A01029', 'isin_before': 'INE133A01011',
         'shares': 88_515_729, 'shares_gross': 88_515_729},
        # S. P. Apparels (split Dec 2026, after the last month-end): only the security master links the two ISINs
        {'amc': 'uti', 'month': '2026-09', 'isin': 'INE212I01016', 'shares': 3_514_011, 'shares_gross': 3_514_011},
    ])
    sh = pd.DataFrame([
        {'isin': 'INE133A01029', 'quarter_end': '2026-09-30', 'mf_shares': 8_619_761, 'total_shares': 45_540_314},
        {'isin': 'INE212I01024', 'quarter_end': '2026-09-30', 'mf_shares': 3_514_011, 'total_shares': 25_138_883},
    ])
    sec = pd.DataFrame([{'isin': 'INE212I01016', 'nse_symbol': 'SPAL'}, {'isin': 'INE212I01024', 'nse_symbol': 'SPAL'},
                        {'isin': 'INE133A01029', 'nse_symbol': 'JSWDULUX'}])
    u = fl.unread_by_stock(ch, sh, securities=sec).set_index('isin')
    assert u.loc['INE133A01029', 'ours'] == 8_441_311 and u.loc['INE133A01029', 'flag'] == ''
    assert u.loc['INE212I01024', 'seen'] == 1.0 and u.loc['INE212I01024', 'flag'] == ''
    # without the security master S. P. Apparels reads 0% seen, as it did on the site on 14 Dec
    assert fl.unread_by_stock(ch, sh).set_index('isin').loc['INE212I01024', 'ours'] == 0
