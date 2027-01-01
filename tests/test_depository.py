"""The depositories' trade reports (insiders_clean/depository.py). Names and companies are made up; the fields are BSE's."""
import json
from datetime import date

import pandas as pd

from collectors.bse import depository as collect
from insiders_clean import depository as D
from insiders_clean.sast import hold_back, mark_promoters, promoters_known


def row(i, who='ASHA K RAO', day='2026-12-10', kind='Sale of Shares - market', before=1000000, qty=100000, pct=10.0, reg='NOT DISCLOSURE', isin='INE111A01025', prom='Non-Promoter'):
    after = before - qty if kind.startswith('Sale') else before + qty
    per = pct / before
    return {'RTAReg29Id': str(i), 'ComName': 'ALPHA WORKS LIMITED EQ NEW FV RS. 2/-', 'ProISIN': isin, 'PromName': who, 'PreHold': str(before),
            'PerPreHold': str(pct), 'QTYTrans': str(qty), 'PerQTY': str(round(qty * per, 2)), 'PostHold': str(after), 'PerPostHold': str(round(after * per, 2)),
            'DATETrans': f'{day}T00:00:00', 'TransType': kind, 'Promoter_NonPromoter': prom, 'CreatedDate': '12/16/2026 05:20:51 PM', 'reg29_1_2': reg,
            'share_holdings': '0.0', 'percent_holdings': '0.0'}


class Master:
    records = {'INE111A01033': {'nse_symbol': 'ALPHA', 'bse_code': '500001', 'name': 'Alpha Works Ltd', 'display_name': 'Alpha Works'}}

    def record(self, i):
        return self.records.get(i)


def trades(*rows):
    return D.clean(D.parse(list(rows)), Master(), pd.Timestamp('2025-10-08'))


def test_a_trade_is_read_once_with_todays_isin():
    t, n = trades(row(1), row(2), row(3, day='2025-09-01'), row(4, kind='Acquisition of shares - offmarket'))
    assert len(t) == 2 and n['sent_twice'] == 1 and n['before_window'] == 1
    assert set(t['isin']) == {'INE111A01033'} and set(t['company']) == {'Alpha Works'}        # split since: same issuer, new ISIN
    assert dict(zip(t['route'], t['side'])) == {'market': 'SELL', 'off_market': 'BUY'}


def test_the_disclosure_adds_up_the_trades_since_the_last_one():
    t, _ = trades(row(1, day='2026-12-07', qty=150000, before=1000000, pct=10.0), row(2, day='2026-12-08', qty=60000, before=850000, pct=8.5, reg='29(2)'),
                  row(3, day='2026-12-09', qty=5000, before=790000, pct=7.9))
    s, n = D.as_sast(t, [])
    assert n == {'flagged': 1, 'not_an_investor': 0, 'a_filing_covers': 0, 'added': 1, 'there_and_back': 0, 'within_the_group': 0}
    r = s.iloc[0]
    assert r['shares_sold'] == 210000 and r['pct_sold'] == 2.1 and r['post_stake_pct'] == 7.9 and r['is_market'] and r['action_type'] == 'Sale'
    assert str(r['trade_date_from'])[:10] == '2026-12-07' and hold_back(s)[0]['held_back_reason'].isna().all()


def filing(**kw):
    return pd.DataFrame([{'isin': 'INE111A01033', 'action_type': 'Sale', 'trade_date_to': '2026-12-08', 'shares_acquired': None, 'shares_sold': 999,
                          'post_stake_pct': 50.0, 'acquirer_id': 'asha-k-rao-pacs'} | kw])


def test_a_move_already_filed_is_not_counted_again():
    t, _ = trades(row(1, day='2026-12-08', reg='29(2)', qty=300000))
    left = lambda f: len(D.as_sast(t, [], f)[0])   # noqa: E731
    assert left(filing(shares_sold=420000)) == 0                                                # the same holder, "& PACs", for them all
    assert left(filing(shares_sold=None)) == 0                                                  # the filing gives no number
    assert left(filing()) == 1                                                                  # 999 shares are not these 300,000 (Vishal Mega Mart, 2 Mar 2026)
    assert left(filing(acquirer_id='beta-holdings', shares_sold=300000)) == 0                   # the same shares, another name
    assert left(filing(acquirer_id='beta-holdings', post_stake_pct=7.0)) == 0                   # the same stake after
    assert left(filing(acquirer_id='beta-holdings')) == 1
    assert left(filing(action_type='Acquisition', shares_acquired=300000)) == 1                 # the other side of the trade
    assert left(filing(trade_date_to='2026-10-01')) == 1


def test_pledges_are_held_back_and_escrow_accounts_left_out():
    t, _ = trades(row(1, who='BETA CAPITAL LTD', kind='Acquisition of Shares - Encumbrance creation', reg='29(1)'),
                  row(2, who='ALPHA BONUS SUSPENSE ESCROW DEMAT ACCOUNT', kind='Acquisition of shares - Corporate Action - Merger', reg='29(1)'),
                  row(3, who='INVESTOR EDUCATION AND PROTECTION FUND AUTHORITY', kind='Acquisition of shares - Corporate Action - Transfer to IEPF Authority', reg='29(1)'))
    s, n = D.as_sast(t, [])
    assert n['not_an_investor'] == 2 and hold_back(s)[0]['held_back_reason'].tolist() == ['encumbrance_mode']


class Store:
    def __init__(self):
        self.files, self.r2, self.cw = {}, None, self

    def list_keys(self, _, prefix):
        return [k for k in self.files if k.startswith(prefix)]

    def read_parquet(self, _, k):
        return self.files.get(k)

    def put_parquet(self, _, k, df):
        self.files[k] = df


class BSE:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    def depository_trades(self, flag, a, b):
        self.asked.append((flag, a, b))
        return json.loads(json.dumps([r for r in self.rows if flag == '1' and a <= date.fromisoformat(r['DATETrans'][:10]) <= b]))


def test_the_first_run_reads_the_window_and_the_next_only_the_last_weeks():
    store, bse, stats = Store(), BSE([row(1), row(2, day='2025-11-05', qty=7)]), {}
    t = collect.update(store, bse, date(2026, 12, 28), Master(), stats)
    assert bse.asked[0][1] == date(2025, 10, 8) and len(bse.asked) == 30 and stats['new'] == 2 and len(t) == 2
    assert {'archive/bse_events/depository/year=2025.parquet', 'archive/bse_events/depository/year=2026.parquet', collect.TABLE} == set(store.files)
    bse.asked, bse.rows = [], [row(1), row(9, day='2026-12-24')]
    t = collect.update(store, bse, date(2026, 12, 28), Master(), stats := {})
    assert bse.asked[0][1] == date(2026, 12, 7) and stats['new'] == 1 and len(t) == 3


def test_the_joined_table_can_be_saved_whatever_the_filings_dates_are():
    import io
    t, _ = trades(row(1, day='2026-12-08', reg='29(2)', qty=300000))
    base = filing(event_id='f1', transaction_date='2026-12-01', trade_date_from='2026-12-01', broadcast_ts='02 Dec 2026', broadcast_date=pd.Timestamp('2026-12-02'),
                  is_promoter=False, is_market=True, shares_sold=999.0, isin='INE222A01011')
    as_date = base.assign(**{c: [date(2026, 12, 1)] for c in ('transaction_date', 'trade_date_from', 'trade_date_to')})
    for f in (base, as_date, base.assign(transaction_date=pd.Timestamp('2026-12-01'))):
        more, _n = D.as_sast(t, list(f.columns), f)
        got = D.join(f, hold_back(more)[0])
        buf = io.BytesIO()
        got.to_parquet(buf, index=False)
        back = pd.read_parquet(buf)
        assert back['source'].tolist() == ['filing', 'depository'] and [str(d)[:10] for d in back['transaction_date']] == ['2026-12-01', '2026-12-08']


def test_shares_that_leave_and_come_back_are_no_change():
    out = dict(day='2026-11-26', reg='29(2)', qty=400000, before=500000, pct=50.0)
    back = dict(day='2026-11-28', reg='29(1)', qty=400000, before=100000, pct=10.0, kind='Acquisition of shares - market')
    t, _ = trades(row(1, **out), row(2, **out | {'day': '2026-11-27'}), row(3, **back | {'day': '2026-11-27'}), row(4, **back))
    s, n = D.as_sast(t, [])
    assert len(t) == 4 and s.empty and n['there_and_back'] == 4
    t, _ = trades(row(1, **out), row(4, **back | {'day': '2026-12-20'}))          # three weeks apart: a sale, and a purchase
    assert len(D.as_sast(t, [])[0]) == 2
    t, _ = trades(row(1, **out), row(4, **back | {'before': 150000}))             # the holding did not return to where it was
    assert len(D.as_sast(t, [])[0]) == 2


def test_shares_passed_between_promoters_are_a_transfer():
    sell = dict(reg='29(2)', before=600000, pct=6.0, prom='Promoter')
    buy = dict(who='RAO HOLDINGS LLP', reg='29(1)', before=100000, pct=1.0, kind='Acquisition of shares - market', prom='Promoter')
    mode = lambda *r: D.as_sast(trades(*r)[0], [])[0].groupby('action_type')['mode'].first().to_dict()   # noqa: E731
    assert set(mode(row(1, qty=300000, **sell), row(2, day='2026-12-12', qty=300000, **buy)).values()) == {'Inter-se transfer'}
    assert set(mode(row(1, qty=300000, **sell), row(2, who='B RAO', qty=250000, **sell), row(3, qty=550000, **buy)).values()) == {'Inter-se transfer'}
    assert set(mode(row(1, qty=300000, **sell), row(2, qty=900000, **buy)).values()) == {'Market'}
    assert set(mode(row(1, qty=300000, **sell), row(2, qty=300000, **buy | {'prom': 'Non-Promoter'})).values()) == {'Market'}


def test_a_promoter_the_depositories_call_an_ordinary_holder():
    insider = pd.DataFrame([{'isin': 'INE111A01025', 'person_id': 'asha-k-rao', 'person_role': 'promoter'}, {'isin': 'INE222A01025', 'person_id': 'b-rao', 'person_role': 'promoter'},
                            {'isin': 'INE111A01025', 'person_id': 'c-das', 'person_role': 'director'}])
    members = pd.DataFrame([{'isin': 'INE111A01033', 'member_id': 'gamma-mutual-fund'}, {'isin': 'INE111A01033', 'member_id': None}])
    known = promoters_known(insider, members, None)
    df = pd.DataFrame({'isin': ['INE111A01033'] * 4, 'acquirer_id': ['asha-k-rao', 'b-rao', 'c-das', 'gamma-mutual-fund'],
                       'acquirer_name': ['Asha K Rao', 'B Rao', 'C Das', 'Gamma Mutual Fund'], 'is_promoter': [False] * 4})
    assert mark_promoters(df, known) == 1 and df['is_promoter'].tolist() == [True, False, False, False]   # b-rao is another company's
    assert not df['promoter_as_filed'].any() and mark_promoters(df, set()) == 0


def test_partly_paid_shares_belong_to_their_company():
    t, _ = trades(row(1, isin='IN9111A01014'), row(2, isin='IN9222A01013'))
    t = t.set_index('isin_filed')
    assert t.loc['IN9111A01014', 'isin'] == 'INE111A01033' and t.loc['IN9111A01014', 'symbol'] == 'ALPHA' and pd.isna(t.loc['IN9222A01013', 'isin'])


def test_a_number_bse_gives_to_another_trade_loses_nothing():
    """28 Dec 2026: BSE handed out its row numbers afresh, and new trades took the place of older ones in the archive."""
    old = [row(1), row(2, day='2026-11-20', qty=7)]
    store, bse = Store(), BSE(old)
    collect.update(store, bse, date(2026, 12, 28), Master(), {})
    k = 'archive/bse_events/depository/year=2026.parquet'
    store.files[k] = store.files[k].assign(event_id=['bse:sdd:1', 'bse:sdd:2'])        # as kept before
    bse.rows = [row(2, day='2026-12-24', qty=9), row(77) | {'CreatedDate': '12/27/2026 05:20:51 PM'}]
    t = collect.update(store, bse, date(2026, 12, 28), Master(), stats := {})
    assert len(t) == 3 and stats['new'] == 1 and t['event_id'].is_unique
    assert str(t.loc[t['trade_date'].eq('2026-12-10'), 'made_public'].iloc[0])[:10] == '2026-12-16'   # the first day it was public
