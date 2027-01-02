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


def test_a_ratio_the_exchange_typed_wrong_is_put_right():
    """Sical, 18 Feb 2026: both lists say 11:5; the company offered 2 for every 9 and its share count rose 22%."""
    from insiders_clean.rights_terms import correct
    a = act(isin='INE075B01020', ratio='11:5', rights_issue_price=64.0)
    stats = {}
    assert correct(a, stats)['ratio'].tolist() == ['2:9'] and stats == {'rights_ratio_corrected': 1} and a['ratio'].tolist() == ['11:5']
    assert adjust.expected_factors(a).at[0, 'rights_new'] == pytest.approx(2 / 9)
    assert correct(act(isin='INE075B01020', ex_date='2027-02-18', ratio='11:5'))['ratio'].tolist() == ['11:5']     # another issue is left
    assert correct(act())['ratio'].tolist() == ['3:1'] and correct(None) is None


def test_the_audit_sets_a_filed_ratio_against_the_shares_added():
    from scripts.site_data_audit import rights_against_shares
    a = pd.concat([act(isin='INE075B01020', ratio='11:5'), act(isin='INE075B01020', ratio='2:9'), act()], ignore_index=True).assign(symbol='S')
    h = pd.DataFrame({'isin': 'INE075B01020', 'quarter_end': ['2025-12-31', '2026-03-31'], 'total_shares': [900, 1100]})
    r = rights_against_shares(a, h)
    assert r['off'].tolist() == [True, False, False] and r['added'].round(4).tolist()[:2] == [.2222, .2222] and pd.isna(r['added'].iloc[2])


def test_a_special_dividend_named_inside_the_whole_is_not_added_again():
    import pandas as pd

    from collectors.nse_events.parsers import special_counted_twice
    day = pd.Timestamp('2026-09-18')
    line = lambda i, s: {'isin': i, 'purpose': 'dividend', 'ex_date': day, 'subject': s}  # noqa: E731
    nse = pd.DataFrame([line('A', 'Dividend - Rs 1.20 Per Share/Special Dividend - Rs 0.20 Per Share'), line('B', 'Dividend - Rs 4 Per Share/Special Dividend - Rs 8 Per Share'), line('C', 'Dividend - Rs 2 Per Share')])
    bse = pd.DataFrame([{**line(i, s), 'dividend_per_share': v} for i, s, v in (('A', 'Special', .2), ('A', 'Final', 1.0), ('B', 'Final', 4.0), ('B', 'Special', 8.0), ('C', 'Final', 2.0))])
    assert special_counted_twice(nse, bse).to_dict() == {0: 1.2}
    assert special_counted_twice(nse, None).empty and special_counted_twice(nse, bse.iloc[:0]).empty


def test_rights_price_uses_the_face_value_of_its_own_day():
    import pandas as pd
    from insiders_clean import rights_terms
    row = lambda isin, purpose, day, face, prem=None, old=None, new=None: dict(
        isin=isin, purpose=purpose, ex_date=pd.Timestamp(day), face_value=face, rights_premium=prem,
        rights_issue_price=None if prem is None else prem + face, face_value_from=old, face_value_to=new)
    a = pd.DataFrame([row('D', 'rights', '2025-10-14', 2.0, 181.0), row('D', 'split', '2026-02-13', 2.0, None, 10.0, 2.0),   # split after: NSE's line has the new face
                      row('H', 'split', '2026-02-06', 2.0, None, 10.0, 2.0), row('H', 'rights', '2026-02-27', 2.0, 0.5),       # split before: right as it is
                      row('F', 'rights', '2025-10-14', 10.0, 50.0), row('F', 'split', '2026-02-13', 10.0, None, 10.0, 2.0)])   # the line still has the old face
    stats = {}
    got = rights_terms.face_of_the_day(a, stats)
    assert got[got['purpose'].eq('rights')]['rights_issue_price'].tolist() == [191.0, 2.5, 60.0]
    assert stats == {'rights_face_of_the_day': 1}
    assert a['rights_issue_price'].iloc[0] == 183.0
