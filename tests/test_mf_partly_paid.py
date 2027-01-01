"""Partly paid shares in the fund files: counted with the company's ordinary ones (blind sample, 1 Jan 2027)."""
import pandas as pd

from insiders_clean import mf_holdings as m


def _h(amc, month, isin, shares, active, value):
    return {'amc': amc, 'month': month, 'isin': isin, 'name': 'Airtel', 'shares': shares, 'active_shares': active, 'value_lakh': value, 'schemes': 1, 'active_schemes': 1, 'kind': 'mf'}


def _l(amc, month, scheme, q, v, blob='b1', isin='IN9397D01014', row_type='holding'):
    return {'amc': amc, 'month': month, 'scheme': scheme, 'isin': isin, 'name': 'Airtel partly paid', 'row_type': row_type, 'quantity': q, 'value_lakh': v, 'blob_sha256': blob}


AIR = 'INE397D01024'


def test_a_partly_paid_share_is_the_companys_share():
    h = pd.DataFrame([_h('a', '2026-02', AIR, 1000, 1000, 20.0), _h('a', '2026-03', AIR, 1100, 1100, 22.0), _h('b', '2026-02', AIR, 500, 0, 10.0), _h('b', '2026-03', AIR, 500, 0, 10.0),
                      _h('c', '2026-02', 'INE002A01018', 5, 5, 1.0)])
    key = m.scheme_key('Large Cap Fund', None)
    sc = pd.DataFrame([{'amc': 'a', 'month': '2026-02', 'scheme_key': key, 'scheme': 'Large Cap Fund', 'isin': AIR, 'name': 'Airtel', 'shares': 1000, 'value_lakh': 20.0, 'passive': False}])
    lines = pd.DataFrame([_l('a', '2026-02', 'Large Cap Fund', 60, 1.0), _l('a', '2026-02', 'Large Cap Fund', 60, 1.0, 'b2'),   # the same file sent twice
                          _l('a', '2026-02', 'Nifty 50 Index Fund', 40, 0.5), _l('c', '2026-02', 'Value Fund', 7, 0.1), _l('b', '2026-02', 'Value Fund', 9, 0.1),
                          _l('a', '2026-02', 'Large Cap Fund', 99, 1.0, isin=AIR), _l('a', '2026-02', 'Large Cap Fund', 100, 1.5, row_type='total')])
    rows = m.partly_paid_rows(lines)
    assert sorted(rows['shares']) == [7, 9, 40, 60]
    have, sc2, rep = m.add_partly_paid(h, sc, rows, {('a', '2026-02'), ('a', '2026-03'), ('c', '2026-02'), ('b', '2026-02')})
    x = have.set_index(['amc', 'month', 'isin'])
    a = x.loc[('a', '2026-02', AIR)]
    assert (a['shares'], a['active_shares'], a['value_lakh'], a['schemes'], a['active_schemes']) == (1100, 1060, 22.0, 2, 1)   # paid up in March: nothing was bought
    assert x.loc[('a', '2026-03', AIR), 'shares'] == 1100
    assert x.loc[('b', '2026-02', AIR), 'shares'] == 500 and rep['left_out'] == ['b']      # its March lines are not stored: left as it was in both months
    assert x.loc[('c', '2026-02', AIR), 'shares'] == 7 and x.loc[('c', '2026-02', AIR), 'kind'] == 'mf'   # a house with the partly paid ones only
    assert h['shares'].tolist() == [1000, 1100, 500, 500, 5]      # what was given is not changed
    s = sc2[sc2['amc'].eq('a')].set_index('scheme')['shares']
    assert s['Large Cap Fund'] == 1060 and s['Nifty 50 Index Fund'] == 40
    assert sc2.groupby('amc')['shares'].sum()['a'] == a['shares']


def test_nothing_filed_changes_nothing():
    h = pd.DataFrame([_h('a', '2026-02', AIR, 1000, 1000, 20.0)])
    got, sc, rep = m.add_partly_paid(h, None, m.partly_paid_rows(None), {('a', '2026-02')})
    assert got is h and sc is None and rep['added'] == {}
