"""The ten-year test on made-up prices with known answers (insiders_clean/longtest.py, docs/LONG_TEST.md)."""
import numpy as np
import pandas as pd
import pytest

from insiders_clean import longtest as lt

DAYS = pd.bdate_range('2018-01-01', periods=700)


def rows(line, close, days=None, symbol=None, serial='012', prev=None):
    days = DAYS[:len(close)] if days is None else days
    close = np.asarray(close, dtype=float)
    prev = np.r_[close[0], close[:-1]] if prev is None else prev
    return pd.DataFrame({'date': days, 'exchange': 'NSE', 'isin': line + serial, 'symbol': symbol or line[3:7], 'series': 'EQ',
                         'open': close * 0.99, 'high': close * 1.01, 'low': close * 0.98, 'close': close, 'prev_close': prev,
                         'volume': 1e5, 'value': 5e7})


def flat(n, start=100.0):
    return np.full(n, start) + np.arange(n) % 2 * 0.1


@pytest.fixture(scope='module')
def market():
    px = [rows(f'INE{i:04d}01', flat(700)).assign(value=1e7 * (i + 1)) for i in range(30)]
    up = flat(700)
    up[400:] *= 1.5                                    # +50% from session 400
    px.append(rows('INEUPUP01', up))
    px.append(rows('INEDEAD01', flat(420)))            # last trades on session 419
    px = pd.concat(px, ignore_index=True)
    p, _ = lt.adjusted(lt.one_series(px, None), None)
    return lt.Panel(p, min_lines=5)


def ev(line, i, signal='promoter_buy'):
    return {'isin': line, 'day': DAYS[i], 'value': 5e6, 'signal': signal}


def test_excess_is_against_peers_and_starts_the_day_after(market):
    m = lt.measure(pd.DataFrame([ev('INEUPUP01', 380), ev('INEUPUP01', 399)]), market)
    assert m['p'].tolist() == [381, 400]
    assert m['gross_1M'][0] > 40          # the jump falls inside the month
    assert abs(m['gross_1M'][1]) < 1      # made public on 399, bought at 400's close: the jump is missed


def test_a_company_that_stops_trading_stays_in_the_average(market):
    m = lt.measure(pd.DataFrame([ev('INEDEAD01', 400)]), market)
    assert np.isfinite(m['gross_6M'][0]) and m['stopped_6M'][0] and m['wiped_6M'][0] < -90
    assert not m['stopped_1M'][0]
    late = lt.measure(pd.DataFrame([ev('INEDEAD01', 450)]), market)
    assert late['p'][0] == -1 and late['why'][0] == 'did not trade within five sessions'


def test_random_picks_come_out_at_nothing(market):
    m = lt.measure(lt.random_picks(market, 3000), market)
    assert abs(m['gross_3M'].mean()) < 0.6


def test_two_splits_leave_one_whole_line():
    c = np.r_[np.full(100, 100.0), np.full(100, 50.0), np.full(100, 10.0)]
    px = pd.concat([rows('INEAAAA01', c[:100], DAYS[:100], 'AAAA', '012'), rows('INEAAAA01', c[100:200], DAYS[100:200], 'AAAA', '020'),
                    rows('INEAAAA01', c[200:], DAYS[200:300], 'AAAA', '038')])
    px['prev_close'] = np.r_[100.0, c[:-1]]
    acts = pd.DataFrame({'isin': ['INEAAAA01012', 'INEAAAA01020'], 'purpose': 'split', 'ex_date': [DAYS[100], DAYS[200]], 'ratio': None,
                         'face_value_from': [10.0, 5.0], 'face_value_to': [5.0, 1.0]})
    p, f = lt.adjusted(lt.one_series(px, None), acts)
    assert p['adj'].round(6).eq(10.0).all() and (f['kind'] == 'split_bonus').sum() == 2


def test_a_symbol_means_the_company_that_used_it_that_day():
    px = pd.concat([rows('INEOLD001', flat(100), DAYS[:100], 'ABC'), rows('INENEW001', flat(100), DAYS[300:400], 'ABC'),
                    rows('INEREN001', flat(200), DAYS[:200], 'BEFORE'), rows('INEREN001', flat(200), DAYS[200:400], 'AFTER')])
    find = lt.symbol_lines(px)
    assert find('ABC', DAYS[50]) == 'INEOLD001' and find('ABC', DAYS[350]) == 'INENEW001' and find('ABC', DAYS[200]) is None
    assert find('AFTER', DAYS[50]) == 'INEREN001'      # an old filing listed under today's symbol
    assert find('NONE', DAYS[50]) is None and find('ABC', pd.NaT) is None


def test_market_cap_from_the_holding_a_filing_states(market):
    c = lt.market_caps(pd.Series(['INEUPUP01'] * 2), pd.Series([DAYS[300], DAYS[500]]), pd.Series([1e6, 1e6]), pd.Series([10.0, 0.01]), market)
    c = c.set_index('date')['market_cap']
    assert c[DAYS[300]] == pytest.approx(1e7 * 100, rel=0.01) and c[DAYS[500]] == pytest.approx(1e7 * 150, rel=0.01)


def test_a_big_investors_record_uses_only_deals_already_over(market):
    d = [{'isin': f'INE{i:04d}01', 'day': DAYS[200 + 5 * i], 'client': 'c', 'type': 'individual', 'value': 5e6} for i in range(5)]
    soon, later = ({'isin': 'INE000901', 'day': DAYS[x], 'client': 'c', 'type': 'individual', 'value': 5e6} for x in (270, 320))
    assert lt.by_record(pd.DataFrame(d + [soon]), market).empty       # some of the five are not over yet
    got = lt.by_record(pd.DataFrame(d + [later]), market)
    assert got['signal'].tolist() == ['unproven_buy'] and got['day'].tolist() == [DAYS[320]]


def test_an_insiders_own_deal_is_not_an_outside_investors():
    base = {'client_is_market_maker': False, 'needs_review': False, 'client_type': 'individual', 'client_name': 'x', 'signed_value': 5e6, 'isin': 'A'}
    deals = pd.DataFrame([{**base, 'date': '2020-01-10', 'client_id': 'boss'}, {**base, 'date': '2020-01-10', 'client_id': 'other'}])
    who = pd.DataFrame({'isin': ['A'], 'person_id': ['boss'], 'seen': [pd.Timestamp('2020-01-14')]})
    assert lt.deal_events(deals, who, DAYS)['client'].tolist() == ['other']


def test_a_signal_holds_only_when_both_parts_do():
    def row(part, low, high, move, cases=50):
        return {'signal': 'promoter_buy', 'horizon': '6M', 'part': part, 'low': low, 'high': high, 'mean_same_move': move, 'cases': cases}
    good = pd.DataFrame([row('early', 1, 5, 2), row('late', 0.5, 4, 1)])
    assert lt.verdict(good, 'promoter_buy') == 'holds'
    for bad in (row('late', -0.5, 4, 1), row('late', 0.5, 4, -1), row('late', 0.5, 4, 1, 29)):
        assert lt.verdict(pd.DataFrame([row('early', 1, 5, 2), bad]), 'promoter_buy') == 'not shown to work'
    assert lt.verdict(good.assign(signal='promoter_sell'), 'promoter_sell') == 'not shown to work'


def test_splits_filed_in_older_words_and_beside_a_bonus_are_read():
    from insiders_clean import adjust
    a = pd.DataFrame([
        ('J', 'other', '04-Jan-2017', None, 'Fv Splt Frm Rs 10 To Re 1'),
        ('B', 'bonus', '08-Sep-2016', '1:1', 'Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share'),
        ('C', 'bonus', '08-Sep-2016', '1:1', 'Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share'),
        ('C', 'split', '08-Sep-2016', None, 'Stock Split From Rs 10 To Rs 2'),
        ('D', 'bonus', '08-Sep-2016', '1:1', 'Bonus 1:1'),
        ('E', 'dividend', '08-Sep-2016', None, 'Dividend - Rs 2 Per Share')], columns=['isin', 'purpose', 'ex_date', 'ratio', 'subject'])
    a['ex_date'] = pd.to_datetime(a['ex_date'], format='%d-%b-%Y')
    e = adjust.expected_factors(a).set_index('isin')
    assert e['expected'].round(6).drop('E').to_dict() == {'B': 0.1, 'C': 0.1, 'D': 0.5, 'J': 0.1}
    assert np.isnan(e.at['E', 'expected']) and not e.at['E', 'split_bonus']


def test_a_scheme_is_a_demerger_only_when_the_fall_is_past_any_band():
    from insiders_clean import adjust
    days = pd.bdate_range('2018-01-08', periods=4)
    px = pd.concat([pd.DataFrame({'exchange': 'NSE', 'isin': i, 'symbol': i, 'series': 'EQ', 'date': days, 'close': [100.0, 100, c, c],
                                  'prev_close': [100.0, 100, 100, c], 'value': 1e7, 'volume': 1e5}) for i, c in (('BIG', 40.0), ('SMALL', 85.0))])
    acts = pd.DataFrame({'isin': ['BIG', 'SMALL'], 'purpose': 'scheme', 'ex_date': days[2], 'subject': 'Scheme Of Arrangement'})
    live = adjust.implied_factors(px, actions=acts)
    assert not live['kind'].eq('demerger').any()
    f = adjust.implied_factors(px, actions=acts, scheme_fall=adjust.SCHEME_FALL)
    f = f[f['date'].eq(days[2])].set_index('isin')
    assert f.at['BIG', 'kind'] == 'demerger' and f.at['BIG', 'factor'] == 0.4
    assert f.at['SMALL', 'kind'] != 'demerger'


def test_a_split_only_bse_lists_is_added_once():
    """Avantel, on BSE alone in August 2023: NSE lists nothing. A bonus both list is applied once."""
    import research_test as rt
    nse = pd.DataFrame({'isin': ['INE001A01036'], 'purpose': ['bonus'], 'ex_date': ['2024-05-02'], 'ratio': ['1:1']})
    bse = pd.DataFrame({'isin': ['INE001A01036', 'INE005B01027', None, 'INE005B01027'], 'purpose': ['bonus', 'split', 'split', 'other'],
                        'ex_date': ['2024-05-03', '2023-08-14', '2023-08-14', '2023-08-14'], 'ratio': ['1:1', None, None, None]})
    out = rt.with_bse_actions(nse, bse)
    assert out[['isin', 'purpose']].values.tolist() == [['INE001A01036', 'bonus'], ['INE005B01027', 'split']]


def test_an_sme_fall_past_the_band_is_a_split_and_a_main_board_one_is_not():
    days = pd.bdate_range('2024-06-03', periods=4)
    def line(isin, series, closes):
        return pd.DataFrame({'exchange': 'NSE', 'isin': isin, 'symbol': isin[3:7], 'series': series, 'date': days, 'close': closes,
                             'prev_close': [np.nan, *closes[:-1]], 'value': 1.0})
    px = pd.concat([line('INE0O5T01014', 'SM', [7200., 7228, 2146, 2100]), line('INE528G01035', 'EQ', [40., 36.8, 16.2, 17]),
                    line('INE149K01016', 'EQ', [3100., 3116, 1183, 1200]), line('INE0O5T01022', 'ST', [100., 100, 82, 80])])
    acts = pd.DataFrame({'isin': ['INE149K01016'], 'ex_date': [days[2]], 'purpose': ['rights'], 'subject': ['Right Issue of Equity Shares'],
                         'ratio': [None], 'symbol': ['SAND']})
    p, f = lt.adjusted(lt.one_series(px[px['isin'].ne('INE0O5T01022')], None), acts)
    first = p.sort_values('date').groupby('isin')['adj'].first()
    basis = f[f['date'].eq(days[2])].set_index('isin')['kind_basis']
    assert basis['INE0O5T01'] == 'past_band' and abs(first['INE0O5T01'] - 7200 * 2146 / 7228) < 1e-6
    assert basis['INE149K01'] == 'rights_no_terms' and first['INE528G01'] == 40      # Yes Bank's fall was real


def test_a_bse_print_far_from_nse_on_both_sides_is_left_out_and_a_split_is_not():
    days = pd.bdate_range('2021-02-03', periods=4)
    row = lambda ex, isin, d, c: {'exchange': ex, 'isin': isin, 'symbol': isin[3:7], 'series': 'EQ', 'date': days[d], 'close': c, 'prev_close': np.nan, 'value': 1.0}  # noqa: E731
    nse = pd.DataFrame([row('NSE', 'INE398B01018', 0, 34.4), row('NSE', 'INE398B01018', 2, 36.0), row('NSE', 'INE001A01036', 0, 100.), row('NSE', 'INE001A01036', 3, 51.)])
    bse = pd.DataFrame([row('BSE', 'INE398B01018', 1, 21.7), row('BSE', 'INE001A01036', 1, 50.), row('BSE', 'INE398B01018', 3, 22.0)])
    p = lt.one_series(nse, bse).groupby('isin')['close'].apply(list)
    assert p['INE398B01'] == [34.4, 36.0, 22.0] and p['INE001A01'] == [100.0, 50.0, 51.0]


def test_the_ten_year_company_lookup_answers_all_the_cleaning_step_asks():
    import re
    from pathlib import Path
    here = Path(lt.__file__).parent
    asked = {m for f in ('insider.py', 'deals.py') for m in re.findall(r'\bmaster\.(\w+)\(', (here / f).read_text())}
    assert asked and all(hasattr(lt.LineMaster({}), m) for m in asked)      # 28 Dec 2026: writer_isin was missing, the test run failed
