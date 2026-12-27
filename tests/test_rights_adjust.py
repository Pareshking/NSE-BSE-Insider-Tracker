"""A rights issue below the market lowers the price by arithmetic, not by selling (27 Dec 2026: SADHNANIQ read as a 70% fall)."""
import pandas as pd
import pytest

from insiders_clean import adjust


def px(closes, start='2026-02-16'):
    d = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({'exchange': 'NSE', 'isin': 'INE888C01040', 'symbol': 'X', 'series': 'EQ', 'date': d, 'close': closes,
                         'prev_close': [closes[0], *closes[:-1]], 'value': 1e6})


def act(**kw):
    return pd.DataFrame([{'isin': 'INE888C01040', 'purpose': 'rights', 'ex_date': '2026-02-18', 'ratio': '3:1', 'rights_issue_price': 1.0} | kw])


def test_the_factor_is_the_average_of_old_and_new_shares():
    f = adjust.implied_factors(px([5.6, 5.6, 2.1, 2.2]), actions=act())
    r = f.iloc[2]
    assert (r['kind'], r['kind_basis']) == ('rights', 'rights_terms')
    assert r['factor'] == pytest.approx((5.6 + 3 * 1.0) / 4 / 5.6)
    a = adjust.adjust_as_of(f, px([5.6, 5.6, 2.1, 2.2]), '2026-12-31')
    assert list(a['adj_close'].round(3)) == [2.15, 2.15, 2.1, 2.2]


@pytest.mark.parametrize('kw,closes', [
    ({'rights_issue_price': None}, [5.6, 5.6, 2.1]),      # BSE's list prints no terms: never guessed from the fall
    ({'ratio': None}, [5.6, 5.6, 2.1]),
    ({}, [5.6, 5.6, 5.5]),                                # the price did not move with the terms
    ({'rights_issue_price': 9.0}, [5.6, 5.6, 5.5]),       # issued above the market
])
def test_nothing_is_applied_without_the_terms_or_the_move(kw, closes):
    f = adjust.implied_factors(px(closes), actions=act(**kw))
    assert not (f['kind'] == 'rights').any()


def test_bse_and_nse_filings_of_one_issue_count_once():
    a = pd.concat([act(), act(ratio=None, rights_issue_price=None)], ignore_index=True)
    e = adjust.expected_factors(a)
    assert len(e) == 1 and e.at[0, 'rights_new'] == pytest.approx(3) and e.at[0, 'rights_price'] == 1.0


def test_an_action_the_exchange_list_leaves_out_comes_from_the_companys_filing():
    from collectors.nse_events.run_daily import filed_actions
    a = filed_actions()
    e = adjust.expected_factors(a[a['symbol'] == 'GICL'])
    assert e['expected'].tolist() == [0.25]        # split 10 to 5 and bonus 1:1 on one day


def test_a_trusts_distribution_is_its_total_not_total_plus_parts():
    from collectors.nse_events.parsers import parse_corporate_actions
    row = {'symbol': 'PGINVIT', 'exDate': '10-Nov-2025', 'subject': 'Distribution - Rs 3 Per Unit Consisting Of Interest Rs 2 Per Unit/ Dividend Rs 1 Per Unit'}
    assert parse_corporate_actions([row])[0]['dividend_per_share'].tolist() == [3.0]


def test_dividend_amounts_as_nse_prints_them():
    from collectors.nse_events.parsers import dividend_amount
    assert dividend_amount('Interim Dividend - Rs 5 Per Share/ Special Dividend - Rs 15 Per Share') == 20
    assert dividend_amount('Distribution - Rs 3.60 Per Unit') == 3.6
    assert dividend_amount('Distribution - Rs 1.556 Consisting Of Dividend - Rs 1.40 Per Unit/ Interest - Rs 0.156 Per Unit') == 1.556
    assert dividend_amount('Dividend') is None
