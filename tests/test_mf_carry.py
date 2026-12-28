"""A scheme with no file for a month-end is not a sale and a buy (Invesco Midcap, March 2026)."""
import pandas as pd

from insiders_clean import mf_holdings as mh


def _sc(rows):
    d = pd.DataFrame(rows, columns=['month', 'scheme_key', 'isin', 'shares'])
    return d.assign(amc='inv', scheme=d['scheme_key'], name=d['isin'], value_lakh=d['shares'] * 2.0, passive=False,
                    shares_gross=d['shares'], hedged=0.0, hedged_arb=0.0)


def _h(sc):
    x = mh.house_from_schemes(sc)
    v = sc.groupby(['amc', 'month', 'isin'])['value_lakh'].sum().reindex(pd.MultiIndex.from_frame(x[['amc', 'month', 'isin']])).to_numpy()
    return x.assign(value_lakh=v, schemes=1, active_schemes=1, kind='mf', shares_gross=x['shares'], active_gross=x['active_shares'], hedged=0.0, hedged_arb=0.0)


A, B = 'INE001A01010', 'INE002A01010'
BASE = [('2026-02', 'mid', A, 100.0), ('2026-02', 'big', A, 50.0), ('2026-02', 'big', B, 10.0),
        ('2026-03', 'big', A, 60.0), ('2026-03', 'big', B, 10.0),
        ('2026-04', 'mid', A, 130.0), ('2026-04', 'big', A, 60.0), ('2026-04', 'big', B, 10.0)]


def _net(h, prev, cur, **k):
    c = mh.changes(h[h['month'] == cur], h[h['month'] == prev], **k)
    return c.set_index('isin')['change'].to_dict()


def test_missing_month_is_carried_not_sold():
    sc = _sc(BASE)
    h, s, done, left = mh.carry_missing(_h(sc), sc)
    assert [(d['month'], d['scheme'], d['from']) for d in done] == [('2026-03', 'mid', '2026-02')] and not left
    assert _net(h, '2026-02', '2026-03')[A] == 10 and _net(h, '2026-03', '2026-04')[A] == 30
    row = h[(h['month'] == '2026-03') & (h['isin'] == A)].iloc[0]
    assert row['carried'] == 100 and row['shares'] == 160 and row['schemes'] == 2 and row['value_lakh'] == 320
    assert s[(s['month'] == '2026-03')]['shares'].sum() == h[h['month'] == '2026-03']['shares'].sum()   # schemes add up to the house


def test_split_in_the_gap_is_applied():
    sc = _sc([('2026-02', 'mid', A, 100.0), ('2026-02', 'big', B, 10.0), ('2026-03', 'big', B, 10.0), ('2026-04', 'mid', A, 200.0), ('2026-04', 'big', B, 10.0)])
    f = {'2026-03': pd.DataFrame({'isin': [A], 'factor': [2.0]}), '2026-04': pd.DataFrame(columns=['isin', 'factor'])}
    h, *_ = mh.carry_missing(_h(sc), sc, None, f)
    assert _net(h, '2026-02', '2026-03', factors=f['2026-03'])[A] == 0 and _net(h, '2026-03', '2026-04')[A] == 0


def test_latest_month_and_a_scheme_read_with_no_equity_are_left():
    sc = _sc([r for r in BASE if r[0] != '2026-04'])
    assert mh.carry_missing(_h(sc), sc)[2] == []
    sc = _sc(BASE)
    lists = pd.DataFrame({'amc': ['inv'], 'month': ['2026-03'], 'scheme_key': ['mid']})
    assert mh.carry_missing(_h(sc), sc, lists)[2] == []


def test_not_carried_when_it_may_be_there_under_another_name():
    sc = _sc(BASE + [('2026-03', 'pursuant to regulation', A, 100.0)])
    h, _, done, left = mh.carry_missing(_h(sc), sc)
    assert not done and left[0]['scheme'] == 'mid' and h['carried'].sum() == 0


def test_a_stand_in_file_is_read_alone():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
    import mf_portfolios
    from collectors.mf_portfolios.houses import HOUSES
    house = next(h for h in HOUSES if h.key == 'oldbridge')
    rec = lambda m, u, s=200: {'covers': {'month': m}, 'url': u, 'http_status': s}  # noqa: E731
    short, whole = rec('2026-03', 'https://oldbridgemf.com/uploads/flexi.xlsx'), rec('2026-03', house.stand_in['2026-03'])
    other = rec('2026-04', 'https://oldbridgemf.com/uploads/a.xlsx')
    assert mf_portfolios.only_stand_in(house, [short, whole, other]) == [whole, other]
    assert mf_portfolios.only_stand_in(house, [short, other]) == [short, other]   # not fetched yet: what is there is read
    failed = dict(whole, http_status=404)
    assert mf_portfolios.only_stand_in(house, [short, failed]) == [short, failed]


def test_a_carried_month_takes_the_new_isin_and_the_split():
    # MCX, January 2026, 1 to 5: a fund with no file that month was carried under the old ISIN at the old count beside the house's new one, so
    # one house held one share under two ISINs: 4,857,472 + 9,250 x 5 = 4,903,722
    old, new = 'INE745G01035', 'INE745G01043'
    sc = _sc([('2025-12', 'big', old, 971494.0), ('2025-12', 'sif', old, 9250.0), ('2025-12', 'sif', B, 10.0), ('2026-01', 'big', new, 4857472.0),
              ('2026-02', 'big', new, 4857472.0), ('2026-02', 'sif', new, 46250.0), ('2026-02', 'sif', B, 10.0)]).replace({'name': {old: 'MCX Ltd', new: 'MCX Ltd'}})
    f = {'2026-01': pd.DataFrame({'isin': [old], 'factor': [5.0]}), '2026-02': pd.DataFrame(columns=['isin', 'factor'])}
    h, _, done, _ = mh.carry_missing(_h(sc), sc, None, f)
    jan = h[h['month'].eq('2026-01') & ~h['isin'].eq(B)]
    assert done and jan['isin'].tolist() == [new] and jan['shares'].tolist() == [4903722.0]
