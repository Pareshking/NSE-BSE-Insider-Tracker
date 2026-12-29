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


def _one(month, amc, held, value=None):
    return pd.DataFrame([{'amc': amc, 'month': month, 'isin': i, 'name': i, 'shares': float(q), 'active_shares': float(q), 'value_lakh': (value or {}).get(i, 100.0) * q / 1e5,
                          'shares_gross': float(q), 'scheme_key': 's', 'scheme': 's'} for i, q in held.items()])


def _days(**d):
    return pd.DataFrame({k: [pd.Timestamp(a), pd.Timestamp(b)] for k, (a, b) in d.items()}, index=['first', 'last']).T


def test_the_last_house_out_is_a_sale_at_the_month_befores_price():
    # GANDHAR, November 2026: the only house sold all 283,909 shares, about Rs 7.1 Cr; the price was blank and the page read it as no change
    G = 'INE717W01049'
    prev, cur = _one('2026-10', 'x', {G: 283909, OLD: 10}, {G: 250.0}), _one('2026-11', 'x', {OLD: 10})
    k = M.stock_months(M.changes(cur, prev)).set_index('isin')
    assert k.at[G, 'price_basis'] == 'month before' and round(k.at[G, 'price'], 2) == 250 and k.at[OLD, 'price_basis'] == 'month-end'
    assert k.loc[G, ['all_net_cr', 'active_net_cr', 'filed_net_cr']].astype(float).round(1).eq(-7.1).all()
    half = pd.DataFrame({'isin': [G], 'factor': [2.0]})            # split 1:2 in between: twice the shares at half the price
    k = M.stock_months(M.changes(cur, prev, factors=half)).set_index('isin')
    assert k.at[G, 'all_net'] == -567818 and round(k.at[G, 'all_net_cr'], 1) == -7.1
    k = M.stock_months(M.changes(cur, prev.assign(value_lakh=0.0))).set_index('isin')
    assert pd.isna(k.at[G, 'price']) and k.at[G, 'price_basis'] == '' and pd.isna(k.at[G, 'all_net_cr'])       # no value filed: unknown, not nought


def test_a_merger_two_schemes_or_one_large_holder_show():
    # Cigniti into Coforge, 1 for 1, May 2026; Wim Plast into Cello, .86, one holder. Too few houses for the rule on houses.
    dead, new = 'INE675C01017', 'INE591G01025'
    t = _days(**{dead: ('2025-10-01', '2026-05-10'), new: ('2025-10-01', '2026-12-20')})
    prev = pd.concat([_one('2026-04', 'a', {dead: 34567, new: 1000}), _one('2026-04', 'b', {dead: 81234})])
    cur = pd.concat([_one('2026-05', 'a', {new: 35567}), _one('2026-05', 'b', {new: 81234})])
    sw = M.share_swaps(cur, prev, None, (cur, prev), t)
    assert sw[['old', 'new', 'ratio', 'kind']].values.tolist() == [[dead, new, 1.0, 'merger']] and M.changes(cur, prev, swaps=sw)['change'].eq(0).all()
    assert M.share_swaps(cur, prev, None, (cur, prev)).empty                                       # nothing says the old share stopped trading
    p1, c1 = _one('2026-04', 'a', {dead: 1234567}, {dead: 86.0}), _one('2026-05', 'a', {new: 1234567 * 86 // 100})
    assert M.share_swaps(c1, p1, None, (c1, p1), t)['ratio'].tolist() == [.86]
    assert M.share_swaps(c1, p1.assign(value_lakh=p1['value_lakh'] * 2), None, (c1, p1.assign(value_lakh=p1['value_lakh'] * 2)), t).empty      # not worth the same
    c2 = c1.assign(shares=1061000.0, active_shares=1061000.0, shares_gross=1061000.0)               # near, but bought: no whole ratio fits
    assert M.share_swaps(c2, p1, None, (c2, p1), t).empty


def test_a_share_handed_out_before_it_trades_is_not_bought():
    # HEG Graphite, September 2026: Rs 612 Cr read as bought by 17 houses; first traded on 27 November. A public issue is still a purchase.
    ipo = 'INE0AAA01012'
    prev = pd.concat([_one('2026-08', a, {OLD: q}) for a, q in (('a', 1000), ('b', 2000), ('c', 700))])
    cur = pd.concat([_one('2026-09', a, {OLD: q, CHILD: c, ipo: 50}) for a, q, c in (('a', 1000, 1000), ('b', 2400, 2000), ('c', 700, 650))])
    t = _days(**{OLD: ('2025-10-01', '2026-12-20'), CHILD: ('2026-11-27', '2026-12-20'), ipo: ('2026-10-07', '2026-12-20')})
    un = M.not_yet_traded(pd.concat([prev, cur]), t)
    assert un == {'2026-09': {CHILD}}
    ch = M.changes(cur, prev, untraded=un['2026-09']).groupby('isin')['change'].sum()
    assert ch[CHILD] == 0 and ch[ipo] == 150 and ch[OLD] == 400
    s = M.scheme_changes(cur.assign(passive=False), prev.assign(passive=False), untraded=un['2026-09'])
    assert s.groupby('isin')['change'].sum().to_dict() == ch.to_dict()
    # held by one house before it trades and missing from its next file: nothing to say, no exit
    assert CHILD not in set(M.changes(prev.assign(month='2026-10'), cur, untraded={CHILD})['isin'])


def test_a_child_listed_late_is_carried_in_full_while_it_cannot_trade():
    # Vedanta's four, first traded on 15 June 2026: Kotak first listed them in June, after selling half
    m4 = ['2026-03', '2026-04', '2026-05', '2026-06']
    f = lambda a, c: pd.concat([_one(x, a, {OLD: 100} | ({CHILD: n} if n else {})) for x, n in zip(m4, c)])  # noqa: E731
    sc = pd.concat([f('a', [0, 100, 100, 100]), f('k', [0, 0, 0, 40])], ignore_index=True).assign(passive=False, hedged=0.0, hedged_arb=0.0)
    h = sc.drop(columns=['scheme_key', 'scheme', 'passive']).assign(schemes=1, active_schemes=1, kind='mf', active_gross=sc['shares'])
    sw = {'2026-04': pd.DataFrame([{'month': '2026-04', 'old': OLD, 'new': CHILD, 'ratio': 1.0, 'kind': 'demerger', 'houses': 2, 'agree': 2, 'basis': 'after'}])}
    assert not M.carry_demerged(h, sc, {}, sw)[2]                                    # when it was sold is not known
    got = M.carry_demerged(h, sc, {}, sw, _days(**{CHILD: ('2026-06-15', '2026-12-20')}))[0]
    assert got[got['amc'].eq('k') & got['isin'].eq(CHILD)].set_index('month')['shares'].to_dict() == {'2026-04': 100, '2026-05': 100, '2026-06': 40}


def test_a_child_filed_under_the_parents_isin_goes_to_its_own():
    # Tata, February, March and May 2026: Allcargo Global on a second line under Allcargo Logistics' ISIN, so 17,112,968 read 34,225,936
    q, m4 = 17112968, ['2026-01', '2026-02', '2026-03', '2026-04']
    rows = [(x, OLD, 'Allcargo Logistics Ltd.', q) for x in m4 if x not in ('2026-02', '2026-03')]
    rows += [(x, OLD, 'Allcargo Global Ltd.', 2 * q) for x in ('2026-02', '2026-03')] + [('2026-04', CHILD, 'Allcargo Global Ltd.', q)]
    sc = pd.DataFrame([{'amc': 'tata', 'month': x, 'isin': i, 'name': n, 'shares': float(v), 'shares_gross': float(v), 'value_lakh': v / 1e4, 'scheme_key': 's', 'scheme': 's',
                        'passive': False, 'hedged': 0.0, 'hedged_arb': 0.0} for x, i, n, v in rows])
    h = sc.drop(columns=['scheme_key', 'scheme', 'passive']).assign(active_shares=sc['shares'], active_gross=sc['shares'], schemes=1, active_schemes=1, kind='mf')
    sw = {'2026-02': pd.DataFrame([{'month': '2026-02', 'old': OLD, 'new': CHILD, 'ratio': 1.0, 'kind': 'demerger', 'houses': 6, 'agree': 6, 'basis': 'before'}])}
    g, s, done = M.misfiled_children(h, sc, sw)
    assert len(done) == 2 and g.set_index(['month', 'isin'])['shares'].drop(('2026-01', OLD)).eq(q).all() and len(g) == 7 and s['shares'].sum() == h['shares'].sum()
    assert abs(g['value_lakh'].sum() - h['value_lakh'].sum()) < 1e-6
    own = lambda d: d.assign(name=d['name'].where(d['isin'].eq(CHILD), 'Allcargo Logistics Ltd.'))  # noqa: E731
    assert not M.misfiled_children(own(h), own(sc), sw)[2]          # under its own name twice the shares are twice the shares
