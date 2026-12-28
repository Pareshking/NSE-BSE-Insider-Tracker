"""Shares given for shares (a merger, a demerger) are not bought or sold; an allotment in an offer is marked (27 Dec 2026)."""
import pandas as pd

from insiders_clean import mf_holdings as M

OLD, NEW, TGT, CHILD = 'INE572A01036', 'INE685A01028', 'INE685A01028', 'INE1CDF01017'


def _h(month, rows):
    return pd.DataFrame([{'amc': a, 'month': month, 'isin': i, 'name': i, 'shares': float(q), 'active_shares': float(q), 'value_lakh': float(q),
                          'shares_gross': float(q)} for a, i, q in rows])


def test_a_merger_is_not_a_sale_and_a_purchase():
    houses = [f'h{n}' for n in range(6)]
    prev = _h('2026-06', [(a, OLD, 1000 + 7 * n) for n, a in enumerate(houses)] + [('h0', TGT, 300)])
    # 51 new for 100 old, the fraction dropped; h5 bought 200 more of the new share itself
    cur = _h('2026-07', [(a, TGT, int((1000 + 7 * n) * .51) + (300 if a == 'h0' else 0) + (200 if a == 'h5' else 0)) for n, a in enumerate(houses)])
    sw = M.share_swaps(cur, prev, None)
    assert sw[['old', 'new', 'kind']].values.tolist() == [[OLD, TGT, 'merger']] and abs(sw['ratio'].iat[0] - .51) < 6e-4
    ch = M.changes(cur, prev, swaps=sw).set_index('amc')
    assert set(ch['isin']) == {TGT}                                  # nobody sold out of the old share
    assert ch['change'].drop('h5').eq(0).all() and 195 <= ch.at['h5', 'change'] <= 201
    assert ch.at['h1', 'kind'] == 'held' and ch.at['h5', 'kind'] == 'added'


def test_a_merger_most_houses_traded_through_is_read_from_the_schemes():
    houses = [f'h{n}' for n in range(6)]
    # each house has two schemes that only got the merger's shares and one that also bought: no house total shows 51 for 100
    keys = [(a, k) for a in houses for k in 'xyz']
    held = {(a, k): 10000 + 700 * i for i, (a, k) in enumerate(keys)}
    got = {(a, k): held[a, k] * 51 // 100 + (3000 * (1 + houses.index(a)) if k == 'z' else 0) for a, k in keys}
    sch = lambda m, i, d: pd.DataFrame([{'amc': a, 'scheme_key': k, 'month': m, 'isin': i, 'shares_gross': float(v)} for (a, k), v in d.items()])  # noqa: E731
    sc0, sc1 = sch('2026-06', OLD, held), sch('2026-07', TGT, got)
    tot = lambda m, i, d: _h(m, [(a, i, sum(v for (b, _), v in d.items() if b == a)) for a in houses])  # noqa: E731
    prev, cur = tot('2026-06', OLD, held), tot('2026-07', TGT, got)
    assert M.share_swaps(cur, prev, None).empty
    sw = M.share_swaps(cur, prev, None, (sc1, sc0))
    assert sw[['old', 'new', 'ratio', 'kind']].values.tolist() == [[OLD, TGT, .51, 'merger']] and sw['agree'].iat[0] >= 12
    assert (M.changes(cur, prev, swaps=sw)['change'] > 0).all()        # what they bought on top stays bought
    odd = sc1.assign(shares_gross=[1000.0 + 977 * i for i in range(len(sc1))])   # shares bought in no one proportion
    assert M.share_swaps(cur, prev, None, (odd, sc0)).empty


def test_a_demerger_gives_shares_and_needs_the_filed_action():
    houses = [f'h{n}' for n in range(6)]
    prev = _h('2026-03', [(a, OLD, 100 * (n + 1)) for n, a in enumerate(houses)])
    cur = _h('2026-04', [(a, i, 100 * (n + 1)) for n, a in enumerate(houses) for i in (OLD, CHILD)])
    act = pd.DataFrame({'isin': [OLD], 'ex_date': [pd.Timestamp('2026-04-30')], 'purpose': ['demerger']})
    assert M.share_swaps(cur, prev, None).empty                       # an offer every house got alike is not a demerger
    sw = M.share_swaps(cur, prev, act)
    assert sw['kind'].tolist() == ['demerger'] and sw['ratio'].tolist() == [1.0]
    ch = M.changes(cur, prev, swaps=sw)
    assert ch['change'].eq(0).all() and len(ch) == 12


def test_houses_that_do_not_agree_are_left_as_filed():
    houses = [f'h{n}' for n in range(6)]
    prev = _h('2026-06', [(a, OLD, 1000) for a in houses])
    cur = _h('2026-07', [(a, TGT, 100 * (n + 1)) for n, a in enumerate(houses)])
    assert M.share_swaps(cur, prev, None).empty


def test_schemes_add_up_to_the_house_over_a_merger():
    base = {'amc': 'h', 'scheme': 's', 'name': 'n', 'passive': False, 'value_lakh': 1.0}
    prev = pd.DataFrame([{**base, 'name': 'Old Co', 'month': '2026-06', 'scheme_key': k, 'isin': OLD, 'shares': q} for k, q in (('a', 101.0), ('b', 99.0))])
    cur = pd.DataFrame([{**base, 'month': '2026-07', 'scheme_key': k, 'isin': TGT, 'shares': q} for k, q in (('a', 51.0), ('b', 50.0))])
    sw = pd.DataFrame([{'month': '2026-07', 'old': OLD, 'new': TGT, 'ratio': .51, 'kind': 'merger', 'houses': 6, 'agree': 6}])
    x = M.scheme_changes(cur, prev, swaps=sw)
    assert x['isin'].eq(TGT).all() and x['change'].eq(0).all() and x['status'].eq('held').all()


def test_a_new_issue_is_one_no_house_held_and_that_had_not_traded():
    h = pd.concat([_h('2026-06', [('h0', OLD, 1)]), _h('2026-07', [('h0', OLD, 1), ('h0', CHILD, 5), ('h0', TGT, 5)])])
    st = pd.DataFrame({'month': '2026-07', 'isin': [OLD, CHILD, TGT]})
    first = pd.Series({OLD: pd.Timestamp('2025-10-01'), TGT: pd.Timestamp('2025-10-01')})   # CHILD: allotted, not listed yet
    assert M.new_issues(st, h, first).tolist() == [False, True, False]


def test_shares_given_in_a_placement_are_the_funds_own_as_filed():
    st = pd.DataFrame({'month': ['2026-07', '2026-07', '2026-08'], 'isin': [OLD, OLD, OLD], 'house_kind': ['mf', 'pension', 'mf'], 'price': [2000.0, 2000.0, 2100.0]})
    a = pd.DataFrame({'isin': OLD, 'isin_filed': [CHILD, OLD, OLD], 'allotment_date': '2026-07-07', 'shares': [5e6, 1e6, 9e6], 'category': ['Mutual fund', 'Mutual fund', 'Insurance Company']})
    assert M.placed_with_funds(st, a.assign(isin_filed=OLD)).tolist() == [1200.0, 0.0, 0.0]
    assert M.placed_with_funds(st, a).tolist() == [1200.0, 0.0, 0.0]            # filed under an ISIN since changed: counted once
    assert M.placed_with_funds(st, None).tolist() == [0.0, 0.0, 0.0]


def test_the_filed_net_keeps_hedged_shares_in():
    prev = _h('2026-06', [('h0', OLD, 100)])
    cur = _h('2026-07', [('h0', OLD, 300)]).assign(shares=150.0, active_shares=150.0)
    st = M.by_stock(M.changes(cur, prev)).iloc[0]
    assert st['all_net'] == 50 and round(st['filed_net_cr'] / st['price'] * 1e7) == 200


def test_a_merger_is_read_though_most_houses_also_traded_and_one_file_still_shows_the_old_share():
    houses = [f'h{n}' for n in range(16)]
    prev = _h('2026-06', [(a, OLD, 10000 + 700 * n) for n, a in enumerate(houses)])
    cur = _h('2026-07', [(a, TGT, (10000 + 700 * n) * .51 + (0 if n < 6 else 900 * n)) for n, a in enumerate(houses)] + [('h15', OLD, 5)])
    sw = M.share_swaps(cur, prev, None)
    assert sw[['old', 'new', 'kind', 'agree']].values.tolist() == [[OLD, TGT, 'merger', 6]] and sw['ratio'].iat[0] == .51
    assert M.changes(cur, prev, swaps=sw).set_index(['amc', 'isin'])['change'].loc[('h8', TGT)].round() == 7200   # its own buying stays


def test_a_demerger_is_counted_against_the_holding_on_the_record_date():
    houses = [f'h{n}' for n in range(8)]
    prev = _h('2026-03', [(a, OLD, 100 * (n + 1)) for n, a in enumerate(houses)])
    now = [(a, 100 * (n + 1) + 37 * n * n + 11) for n, a in enumerate(houses)]      # every house traded it before the record date
    cur = _h('2026-04', [(a, i, q) for a, q in now for i in (OLD, CHILD)])
    sw = M.share_swaps(cur, prev, None)      # nothing filed: eight houses on 1 for 1
    assert sw[['old', 'new', 'ratio', 'agree']].values.tolist() == [[OLD, CHILD, 1.0, 8]]


def test_index_funds_buying_a_new_share_in_one_proportion_is_not_a_demerger():
    houses = [f'h{n}' for n in range(9)]
    prev = _h('2026-03', [(a, OLD, 1000 * (n + 1)) for n, a in enumerate(houses)])
    cur = _h('2026-04', [(a, i, q * 1000 * (n + 1)) for n, a in enumerate(houses) for i, q in ((OLD, 1), (CHILD, .137))])
    assert M.share_swaps(cur, prev, None).empty
