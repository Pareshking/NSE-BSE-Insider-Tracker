"""A fund house's first buy of a company and its exits (insiders_clean/mf_holdings.entries_exits): what counts, and what only looks like it."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from insiders_clean import mf_holdings as mh  # noqa: E402

A, B, C, Z = 'INE111A01011', 'INE222B01012', 'INE333C01013', 'INE999Z01019'
M = ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11']
Q = 1_000_000   # shares, at Rs 100 each: Rs 10 Cr


def rows(held: dict, months=M, price=100.0) -> pd.DataFrame:
    """{(house, scheme, isin): shares per month (None: not in the file)} -> scheme rows. Every house also holds Z, unchanged."""
    out, houses = [], {}
    for (amc, scheme, isin), qty in held.items():
        houses.setdefault(amc, scheme)
        out += [(amc, m, scheme, isin, float(q)) for m, q in zip(months, qty) if q]
    out += [(a, m, sc, Z, 50.0 * Q) for a, sc in houses.items() for m in months]
    d = pd.DataFrame(out, columns=['amc', 'month', 'scheme', 'isin', 'shares'])
    return d.assign(scheme_key=d['scheme'].str.lower(), name=d['isin'].map(lambda i: 'Co ' + i[3:7]), value_lakh=d['shares'] * price / 1e5,
                    passive=mh.is_passive(d['scheme']), shares_gross=d['shares'], hedged=0.0, hedged_arb=0.0)


def house(sc: pd.DataFrame, kind='mf') -> pd.DataFrame:
    x = sc.assign(_a=sc['shares'].where(~sc['passive'], 0), _g=sc['shares_gross'].where(~sc['passive'], 0))
    return x.groupby(['amc', 'month', 'isin'], as_index=False).agg(name=('name', 'first'), shares=('shares', 'sum'), active_shares=('_a', 'sum'), shares_gross=('shares_gross', 'sum'),
                                                                    active_gross=('_g', 'sum'), value_lakh=('value_lakh', 'sum')).assign(kind=kind)


def traded(**days) -> pd.DataFrame:
    """Every share trades from before our data to 11 Dec 2026, but those given."""
    t = pd.DataFrame({'first': pd.Timestamp('2026-05-04'), 'last': pd.Timestamp('2026-12-11')}, index=[A, B, C, Z])
    for i, (a, b) in days.items():
        t.loc[i] = [pd.Timestamp(a), pd.Timestamp(b)]
    return t


def run(sc, h=None, **k) -> pd.DataFrame:
    h = house(sc) if h is None else h
    r = mh.entries_exits(h, sc, traded=k.pop('traded', traded()), **k)
    return r[r['month'].eq(k.get('at', '2026-11'))].reset_index(drop=True)


def one(r, amc='sbi', isin=A):
    x = r[r['amc'].eq(amc) & r['isin'].eq(isin)]
    assert len(x) == 1, r
    return x.iloc[0]


def test_first_buy_is_held_now_and_at_no_earlier_month_end():
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [Q, 0, 0, 0, 0, Q], ('dsp', 'Mid Cap Fund', A): [0, 0, 0, 0, Q, Q]})
    stock = pd.DataFrame({'month': ['2026-11'], 'isin': [A], 'house_kind': ['mf'], 'total_shares': [100.0 * Q], 'placed_cr': [5.0]})
    r = run(sc, stock=stock)
    x = one(r)
    assert (x['side'], x['kind'], x['left_out'], x['shares_now'], x['value_cr'], x['pct_of_company']) == ('in', 'new', '', Q, 10.0, 1.0)
    assert x['schemes'] == 'Small Cap Fund' and x['placed'] and not x['listed_new'] and x['data_from'] == '2026-06' and x['houses_compared'] == 3
    assert one(r, 'uti')['left_out'] == 'back'        # held in June: not a first time
    assert not len(r[r['amc'].eq('dsp')])             # in since October: listed there, not again


def test_a_house_whose_months_are_not_read_is_neither_an_entry_nor_an_exit():
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', B): [Q] * 6, ('dsp', 'Mid Cap Fund', B): [Q] * 6})
    assert not len(run(sc[~(sc['amc'].eq('sbi') & sc['month'].eq('2026-10'))]))                                  # the month before missing
    assert not len(run(sc[~(sc['amc'].eq('sbi') & sc['month'].lt('2026-11'))]))                                  # its first month in our data
    assert not len(run(sc[~(sc['amc'].eq('sbi') & sc['month'].lt('2026-09'))]))                                  # two earlier months say too little
    r = run(sc[~(sc['amc'].eq('uti') & sc['month'].eq('2026-11'))])
    assert not len(r[r['side'].eq('out')]) and r['houses_left'].iloc[0] == 'uti' and r['houses_compared'].iloc[0] == 2   # the latest month missing
    x = one(run(sc[~(sc['amc'].eq('sbi') & sc['month'].eq('2026-07'))]))
    assert (x['house_from'], x['house_gaps'], x['left_out']) == ('2026-06', 1, '')                                # an older gap: said, not hidden


def test_a_file_that_holds_half_or_less_of_the_month_before_is_not_whole():
    sc = rows({('sbi', 'Small Cap Fund', A): [100 * Q] * 5 + [0]})
    assert not len(run(sc)) or run(sc)['houses_left'].iloc[0] == 'sbi'


def test_exits_and_cuts_are_measured_from_the_highest_holding():
    sc = rows({('sbi', 'Small Cap Fund', A): [Q, Q, Q, Q, Q, 0], ('uti', 'Value Fund', A): [10 * Q, 8 * Q, 6 * Q, 5 * Q, 4 * Q, 3 * Q],
               ('dsp', 'Mid Cap Fund', A): [10 * Q, 8 * Q, 6 * Q, 5 * Q, 4 * Q, 3 * Q + 1], ('axis', 'Mid Cap Fund', A): [10 * Q, 2 * Q, 2 * Q, 2 * Q, 2 * Q, 2 * Q],
               ('tata', 'Mid Cap Fund', A): [10 * Q, 2 * Q, 2 * Q, 0, 0, 0]})
    r = run(sc)
    x, y = one(r), one(r, 'uti')
    assert (x['kind'], x['shares_before'], x['shares_now'], x['cut_pct'], x['left_out']) == ('exit', Q, 0, 100, '')
    assert (y['kind'], y['shares_before'], y['shares_prev'], y['shares_now'], y['peak_month'], y['value_cr']) == ('cut', 10 * Q, 4 * Q, 3 * Q, '2026-06', 10.0)   # in stages
    assert y['cut_pct'] == pytest.approx(70)
    assert set(r['amc']) == {'sbi', 'uti'}   # dsp a share short of 70%; axis and tata did nothing in November
    older = mh.entries_exits(house(sc), sc, traded=traded())
    assert older[older['amc'].eq('tata')]['month'].tolist() == ['2026-09']


def test_a_split_a_bonus_and_a_new_isin_are_the_same_holding():
    new = 'INE111A01029'                      # the same company's ISIN after its split
    sc = rows({('sbi', 'Small Cap Fund', A): [Q, Q, Q, Q, 0, 0], ('sbi', 'Small Cap Fund', new): [0, 0, 0, 0, 10 * Q, 10 * Q], ('uti', 'Value Fund', A): [Q, 0, 0, 0, 0, 0],
               ('uti', 'Value Fund', new): [0, 0, 0, 0, 0, 10 * Q], ('dsp', 'Mid Cap Fund', A): [10 * Q, 5 * Q, 5 * Q, 5 * Q, 0, 0], ('dsp', 'Mid Cap Fund', new): [0, 0, 0, 0, 40 * Q, 30 * Q]})
    sc.loc[sc['isin'].eq(new), 'value_lakh'] /= 10
    f = {'2026-10': pd.DataFrame({'isin': [A], 'factor': [10.0]})}    # filed under the ISIN of before
    t = pd.concat([traded(**{A: ('2026-05-04', '2026-10-09')}), pd.DataFrame({'first': [pd.Timestamp('2026-10-12')], 'last': [pd.Timestamp('2026-12-11')]}, index=[new])])
    r = run(sc, factors=f, traded=t)
    assert not len(r[r['amc'].eq('sbi')])                             # no exit from the old ISIN, no entry in the new
    assert one(r, 'uti', new)['left_out'] == 'back' and not one(r, 'uti', new)['listed_new']
    x = one(r, 'dsp', new)
    assert (x['kind'], x['shares_before'], x['shares_now'], x['cut_pct']) == ('cut', 100 * Q, 30 * Q, 70)
    # a 1:1 bonus with the ISIN kept: twice the shares is no cut undone, half of them is a cut of half
    sc = rows({('sbi', 'Small Cap Fund', A): [Q, Q, Q, Q, Q, .7 * Q]})
    assert not len(run(sc))
    x = one(run(sc, factors={'2026-11': pd.DataFrame({'isin': [A], 'factor': [3.0]})}))
    assert x['shares_before'] == 3 * Q and x['cut_pct'] == pytest.approx(76.7, abs=.1)


def test_an_isin_changed_under_one_name_is_bridged():
    sc = rows({('sbi', 'Small Cap Fund', A): [Q, Q, Q, Q, Q, 0], ('sbi', 'Small Cap Fund', B): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [Q, 0, 0, 0, 0, 0]})
    sc.loc[sc['isin'].isin([A, B]), 'name'] = 'Same Company Ltd'
    assert not len(run(sc))


def test_shares_given_in_a_merger_or_a_demerger_are_not_bought_or_sold():
    held = {(a, 'Fund', A): [Q * k] * 5 + [0] for k, a in enumerate(('sbi', 'uti', 'dsp', 'axis', 'tata'), 1)}
    held |= {(a, 'Fund', B): [0] * 5 + [Q * k / 2] for k, a in enumerate(('sbi', 'uti', 'dsp', 'axis', 'tata'), 1)}
    sc = rows(held)
    sw = {'2026-11': pd.DataFrame([{'month': '2026-11', 'old': A, 'new': B, 'ratio': .5, 'kind': 'merger', 'houses': 5, 'agree': 5}])}
    assert not len(run(sc, swaps=sw))
    # two houses are too few to read a swap from: the old share stopped trading and the new one came in a ratio of whole numbers
    r = run(sc[sc['amc'].isin(['sbi', 'uti'])], traded=traded(**{A: ('2026-05-04', '2026-11-20')}))
    assert one(r)['left_out'] == 'stopped' and one(r, 'sbi', B)['left_out'] == 'given' and not len(r[r['left_out'].eq('')])
    # a demerger: the parent is kept and the child is new to everyone; a house that had sold the parent was given nothing
    sc = rows({('sbi', 'Fund', A): [Q] * 6, ('sbi', 'Fund', B): [0] * 5 + [Q], ('uti', 'Fund', A): [Q, 0, 0, 0, 0, 0], ('uti', 'Fund', B): [0] * 5 + [Q]})
    sw = {'2026-11': pd.DataFrame([{'month': '2026-11', 'old': A, 'new': B, 'ratio': 1.0, 'kind': 'demerger', 'houses': 5, 'agree': 5}])}
    r = run(sc, swaps=sw)
    assert r['amc'].tolist() == ['uti'] and r['left_out'].iloc[0] == ''
    act = pd.DataFrame({'isin': [A], 'purpose': ['Demerger'], 'ex_date': ['2026-10-20']})
    r = run(sc, actions=act, traded=traded(**{B: ('2026-11-25', '2026-12-11')}))   # too few houses to read it: from the filed demerger
    assert one(r, 'sbi', B)['left_out'] == 'given' and one(r, 'uti', B)['left_out'] == ''


def test_a_new_listing_is_marked_and_a_purchase_after_it_is_not():
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('sbi', 'Small Cap Fund', B): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [0, 0, 0, 0, 0, Q]})
    r = run(sc, traded=traded(**{A: ('2026-11-12', '2026-12-11')}))
    assert one(r)['listed_new'] and one(r)['left_out'] == '' and not one(r, 'sbi', B)['listed_new']
    assert not run(sc, traded=pd.DataFrame(columns=['first', 'last']))['listed_new'].any()    # no price files: not said


def test_hedges_index_funds_and_pension_funds():
    sc = rows({('sbi', 'Balanced Advantage Fund', A): [Q] * 6, ('sbi', 'Balanced Advantage Fund', B): [0] * 5 + [Q], ('uti', 'Nifty 500 Index Fund', A): [0] * 5 + [Q],
               ('uti', 'Value Fund', B): [Q] * 6, ('dsp', 'Nifty 500 Index Fund', A): [Q] * 6, ('dsp', 'Value Fund', A): [0] * 5 + [Q], ('axis', 'Nifty 500 Index Fund', A): [Q] * 5 + [0]})
    sc.loc[sc['amc'].eq('sbi') & sc['month'].eq('2026-11') & sc['isin'].isin([A, B]), 'shares'] = 0.0      # both hedged with futures
    r = run(sc)
    assert one(r)['left_out'] == 'hedged' and one(r, 'sbi', B)['left_out'] == 'hedged'
    assert one(r, 'uti')['left_out'] == 'index' and one(r, 'axis')['left_out'] == 'index' and one(r, 'axis')['side'] == 'out'
    assert one(r, 'dsp')['left_out'] == '' and one(r, 'dsp')['index_held']       # its index fund had it; a manager buys it for the first time
    pen = house(sc.assign(amc='nps_sbi'), 'pension')
    both = pd.concat([house(sc), pen])
    assert not mh.entries_exits(both, sc, traded=traded())['amc'].str.startswith('nps').any()


def test_a_hedge_taken_off_is_not_a_first_buy():
    sc = rows({('sbi', 'Balanced Advantage Fund', A): [Q] * 6})
    sc.loc[sc['isin'].eq(A) & sc['month'].lt('2026-11'), 'shares'] = 0.0
    assert not len(run(sc))


def test_small_ones_are_kept_with_the_reason():
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, 99_000], ('uti', 'Value Fund', A): [99_000] * 5 + [0], ('dsp', 'Value Fund', A): [100_000] * 5 + [0]})
    r = run(sc)
    assert one(r)['left_out'] == one(r, 'uti')['left_out'] == 'small' and one(r, 'dsp')['left_out'] == ''


def test_a_scheme_missing_from_the_file_has_not_sold():
    sc = rows({('sbi', 'Large Cap Fund', B): [Q] * 6, ('sbi', 'Small Cap Fund', A): [Q] * 5 + [None], ('uti', 'Value Fund', A): [Q] * 5 + [0]})
    assert one(run(sc))['left_out'] == 'scheme gone' and one(run(sc), 'uti')['left_out'] == ''
    lists = pd.DataFrame({'amc': ['sbi'], 'month': ['2026-11'], 'scheme_key': ['small cap fund']})   # read, with no share left
    assert one(run(sc, lists=lists))['left_out'] == ''
    # merged into another scheme of the house in August, all sold in November: a sale
    sc = rows({('sbi', 'Large Cap Fund', A): [0, 0, Q, Q, Q, 0], ('sbi', 'Small Cap Fund', A): [Q, Q, None, None, None, None]})
    assert one(run(sc))['left_out'] == '' and one(run(sc))['kind'] == 'exit'


def test_a_scheme_first_read_now_is_new_only_when_amfi_did_not_list_it_before():
    sc = rows({('sbi', 'Large Cap Fund', B): [Q] * 6, ('sbi', 'Special Fund', A): [0] * 5 + [Q]})
    assert one(run(sc))['new_scheme'] and one(run(sc))['left_out'] == ''
    amfi = lambda d: pd.DataFrame({'amc': ['sbi'], 'scheme_key': ['special fund'], 'date': [d]})  # noqa: E731
    assert one(run(sc, amfi=amfi('2026-08-31')))['left_out'] == 'scheme unread' and one(run(sc, amfi=amfi('2026-10-30')))['left_out'] == ''


def test_a_long_short_fund_moved_to_its_own_file_has_not_sold():
    sc = rows({('sbi', 'Large Cap Fund', B): [Q] * 6, ('sbi', 'Altiva Long Short Fund', A): [Q] * 5 + [None]})
    assert not len(run(sc))


def test_shares_joined_together_and_offers():
    sc = rows({('sbi', 'Small Cap Fund', A): [Q] * 5 + [Q / 10], ('dsp', 'Mid Cap Fund', A): [2 * Q] * 5 + [Q / 5], ('uti', 'Value Fund', B): [Q] * 5 + [0]})
    sc.loc[sc['isin'].eq(A) & sc['month'].eq('2026-11'), 'value_lakh'] *= 10
    off = mh.offer_months(pd.DataFrame({'route': ['tender offer', 'open market'], 'isin': [B, A], 'offer_close': ['2026-11-17', '2026-11-17']}),
                          pd.DataFrame({'offer_type': ['takeover', 'other'], 'symbol': ['cco', 'cco'], 'offer_close': ['2026-10-29', None]}), {'CCO': [C]})
    assert off.to_dict('records') == [{'month': '2026-11', 'isin': B, 'offer': 'buyback'}, {'month': '2026-11', 'isin': C, 'offer': 'open offer'}]
    r = run(sc, offers=off)
    assert one(r)['left_out'] == one(r, 'dsp')['left_out'] == 'joined' and one(r, 'uti', B)['offer'] == 'buyback'


def test_a_share_that_rose_was_sold_not_joined():
    # MTAR, Sterlite Technologies and four more, June to November 2026: the price more than doubled, the company's share count stayed, Rs 766 Cr of selling was left out
    sc = rows({('sbi', 'Small Cap Fund', A): [Q] * 5 + [Q / 5], ('dsp', 'Mid Cap Fund', A): [2 * Q] * 6})
    sc.loc[sc['isin'].eq(A) & sc['month'].eq('2026-11'), 'value_lakh'] *= 5
    assert one(run(sc))['left_out'] == ''                            # one house alone cut by the ratio; the other's count stayed
    alone = sc[~(sc['amc'].eq('dsp') & sc['isin'].eq(A))]
    assert one(run(alone))['left_out'] == ''                         # and one house alone never shows a consolidation
    tot = lambda now: pd.DataFrame({'month': M, 'isin': A, 'house_kind': 'mf', 'total_shares': [100.0 * Q] * 5 + [now]})  # noqa: E731
    assert one(run(sc, stock=tot(100.0 * Q)))['left_out'] == '' and one(run(sc, stock=tot(20.0 * Q)))['left_out'] == 'joined'


def test_a_share_no_one_could_trade_is_neither_a_first_buy_nor_an_exit():
    # HEG Graphite: handed out in September 2026, first traded on 27 November; HDFC listed it first in November, no more than it was given
    sc = rows({('sbi', 'Small Cap Fund', A): [Q] * 6, ('sbi', 'Small Cap Fund', B): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [Q] * 6, ('uti', 'Value Fund', B): [0, 0, 0, Q, Q, Q]})
    sw = {'2026-09': pd.DataFrame([{'month': '2026-09', 'old': A, 'new': B, 'ratio': 1.0, 'kind': 'demerger', 'houses': 2, 'agree': 2, 'basis': 'before'}])}
    t = traded(**{B: ('2026-11-27', '2026-12-11')})
    un = mh.not_yet_traded(house(sc), t, sw)
    assert un['2026-09'] == un['2026-10'] == {B} and not un['2026-11']
    r = run(sc, traded=t, swaps=sw, untraded=un)
    assert one(r, isin=B)['left_out'] == 'given' and not len(r[r['amc'].eq('uti')])


def test_a_month_whose_hedges_were_not_read_makes_no_peak():
    sc = rows({('sbi', 'Balanced Advantage Fund', A): [10 * Q] * 6})
    sc.loc[sc['isin'].eq(A), 'shares'] = [2.0 * Q, 2 * Q, 10 * Q, 2 * Q, 2 * Q, 1.9 * Q]
    sc.loc[sc['isin'].eq(A) & sc['month'].eq('2026-11'), 'shares_gross'] = 9.0 * Q
    assert not len(run(sc, gaps={('sbi', '2026-08')}))


def test_a_house_not_read_scheme_by_scheme_is_still_compared():
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('sbi', 'Nifty 500 Index Fund', B): [0, 0, 0, 0, 0, Q], ('sbi', 'Small Cap Fund', C): [Q] * 5 + [0]})
    r = mh.entries_exits(house(sc), traded=traded())
    r = r[r['month'].eq('2026-11')]
    assert one(r)['left_out'] == '' and one(r)['schemes'] == '' and one(r, 'sbi', B)['left_out'] == 'index' and one(r, 'sbi', C)['kind'] == 'exit'


def test_nothing_in_nothing_out_and_labels():
    assert list(mh.entries_exits(pd.DataFrame()).columns) == mh.FIRST_COLS
    assert mh.scheme_label('HDFC Flexi Cap Fund (An open ended dynamic equity scheme)') == 'HDFC Flexi Cap Fund'
    assert mh.scheme_label('SBI CONTRA FUND - An Open Ended Scheme') == 'Sbi Contra Fund'


def test_rebuild_writes_the_table(monkeypatch):
    import clean_writer
    import mf_portfolios as mp
    store = {}
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [Q] * 5 + [0]})
    sc = sc.drop(columns=['shares_gross', 'hedged', 'hedged_arb'])
    h = house(sc.assign(shares_gross=sc['shares'])).drop(columns=['shares_gross', 'active_gross']).assign(schemes=1, active_schemes=1)
    for (m, a), g in h.groupby(['month', 'amc']):
        store[f'{mp.ARCHIVE}month={m}/{a}.parquet'] = g
    for (m, a), g in sc.groupby(['month', 'amc']):
        store[f'{mp.SCHEME_ARCHIVE}month={m}/{a}.parquet'] = g
    for m in [*M, '2026-12']:
        store[f'prices/daily/nse/{m}.parquet'] = pd.DataFrame({'isin': [A, Z], 'date': pd.Timestamp(m + '-10')})
    monkeypatch.setattr(clean_writer, 'list_keys', lambda r2, p: [k for k in store if k.startswith(p)])
    monkeypatch.setattr(clean_writer, 'read_parquet', lambda r2, k: store.get(k))
    monkeypatch.setattr(clean_writer, 'put_parquet', lambda r2, k, d: store.__setitem__(k, d))
    rep = mp.rebuild(None)
    r = store['clean/current/mf_entries_exits.parquet']
    r = r[r['month'].eq('2026-11')]
    assert one(r)['kind'] == 'new' and one(r, 'uti')['kind'] == 'exit' and one(r)['schemes'] == 'Small Cap Fund'
    assert rep['entries_exits'] == {'2026-11 in listed': 1, '2026-11 out listed': 1}


def test_the_audit_reads_it_again_from_the_holdings():
    import site_data_audit as s
    sc = rows({('sbi', 'Small Cap Fund', A): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', A): [Q] * 5 + [0]})
    stock = pd.DataFrame({'month': '2026-11', 'isin': [A], 'house_kind': 'mf', 'total_shares': 100.0 * Q})
    e = mh.entries_exits(house(sc), sc, traded=traded(), stock=stock)
    for table, faults in ((e, 0), (e.assign(isin=Z), 2)):   # Z is held by both in every month: no first buy and no exit
        a = s.Audit(lambda p, t=table: t if 'entries' in p else house(sc), out=lambda *_: None)
        a.run(['mf_entries_exits'])
        assert len(a.found) == 6 and sum(f[2] > 0 for f in a.found) == faults, a.found


def test_a_cut_is_told_in_the_month_it_passes_the_line_and_not_again():
    """November 2026: 446 of 997 rows were houses down to 30% months before, with everything sold since the peak as the month's rupees."""
    sc = rows({('sbi', 'Small Cap Fund', A): [10 * Q, 10 * Q, 2 * Q, 2 * Q, 2 * Q, Q], ('uti', 'Value Fund', A): [10 * Q, 10 * Q, 2 * Q, 2 * Q, 2 * Q, 0]})
    r = run(sc)
    x, y = one(r), one(r, 'uti')
    assert (x['kind'], x['left_out'], x['value_cr']) == ('cut', 'low', 10.0)
    assert (y['kind'], y['left_out'], y['shares_before'], y['shares_prev'], y['value_cr']) == ('exit', '', 10 * Q, 2 * Q, 20.0)   # sold out now: told, with this month's part


def test_the_audit_finds_moves_that_were_neither():
    import site_data_audit as s
    sc = rows({('sbi', 'Small Cap Fund', A): [Q, Q, 2 * Q, Q, Q, Q], ('sbi', 'Small Cap Fund', A[:9] + '029'): [0, 0, 0, 0, 0, Q], ('uti', 'Value Fund', B): [0, 0, 0, Q, Q, Q]})
    h = house(sc).assign(carried=0.0)
    ch = pd.concat([mh.changes(h[h['month'].eq(b)], h[h['month'].eq(a)]) for a, b in zip(M, M[1:])], ignore_index=True)
    st = mh.stock_months(ch).assign(total_shares=100.0 * Q)
    e = pd.DataFrame({'month': ['2026-11'], 'amc': 'sbi', 'isin': A, 'left_out': 'joined', 'shares_prev': 2.0, 'shares_now': 1.0, 'value_cr': 5.0})
    holders = pd.DataFrame({'isin': [B, Z], 'quarter_end': '2026-09-30', 'type': 'mf', 'holder_name_filed': ['UTI FLEXI CAP FUND', 'SBI SMALL CAP FUND'], 'shares': [Q * .5, 50.0 * Q]})
    px = pd.DataFrame({'isin': [A, B, Z], 'date': ['2026-05-04', '2026-11-27', '2026-05-04']})
    t = {'mf_changes': ch, 'mf_holdings': h, 'mf_entries_exits': e, 'mf_stock_month': st, 'public_holders': holders, 'bse_public_holders': holders[:0], 'PRICES': px}
    a = s.Audit(lambda p: t[p.rsplit('/', 1)[-1].removesuffix('.parquet')], out=lambda *_: None)
    a.run(['mf_moves'])
    assert [f[2] for f in a.found] == [1, 2, 1, 1, 1, 0], a.found
    t['mf_changes'] = mh.changes(h[h['month'].eq('2026-09')], h[h['month'].eq('2026-08')], untraded={B})
    a.found.clear()
    a.run(['mf_moves'])
    assert a.found[0][2] == 0
