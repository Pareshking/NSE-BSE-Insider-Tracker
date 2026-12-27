"""A stake filing whose own figures disagree is held back; a trade cannot follow its own filing (27 Dec 2026)."""
import pandas as pd

from insiders_clean.sast import hold_back


def rows(*r):
    base = {'acquirer_name': 'Some Investor', 'mode': 'Open Market', 'is_promoter': False, 'shares_acquired': 1000.0, 'shares_sold': None,
            'pct_acquired': 1.0, 'pct_sold': None, 'shares_after': 5000.0, 'post_stake_pct': 5.0, 'trade_date_from': '2025-12-01',
            'trade_date_to': '2025-12-01', 'transaction_date': '2025-12-01', 'broadcast_ts': '03 Dec 2025'}
    return pd.DataFrame([base | x for x in r])


def test_figures_that_contradict_each_other():
    d, n = hold_back(rows({}, {'pct_acquired': 5.0}, {'pct_acquired': 1.6}, {'shares_after': None}, {'shares_acquired': 1.0, 'pct_acquired': 0.01}))
    assert d['held_back_reason'].fillna('').tolist() == ['', 'figures_disagree', '', '', '']
    assert n == {'figures_disagree': 1}


def test_a_trade_dated_after_its_filing():
    d, _ = hold_back(rows({}, {'trade_date_to': '2026-10-22', 'transaction_date': '2026-10-22', 'broadcast_ts': '23 Jan 2026'}))
    assert d['trade_date_to'].tolist() == ['2025-12-01', '2026-01-23'] and d['transaction_date'].tolist() == ['2025-12-01', '2026-01-23']
    assert d['trade_date_filed'].fillna('').tolist() == ['', '2026-10-22']
    assert d['trade_date_from'].tolist() == ['2025-12-01', '2025-12-01']


def test_a_symbol_on_no_list_finds_its_company_by_its_exact_name():
    from collectors.nse_events.run_daily import add_identity
    from insiders_clean.securities import SecurityMaster
    m = SecurityMaster(nse_list=pd.DataFrame([{'nse_symbol': 'MRO-TEK', 'isin': 'INE398B01018', 'name': 'Umiya Buildcon Limited'}]))
    d = add_identity(pd.DataFrame({'symbol': ['UMIYA-MRO', 'XYZ'], 'company': ['UMIYA BUILDCON LIMITED', 'Another Company Ltd']}), m)
    assert d['isin'].fillna('').tolist() == ['INE398B01018', '']
