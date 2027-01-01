"""Readings of filings beside the exchanges' own data (insiders_clean/filed_check.py)."""
import pandas as pd
import pytest

from insiders_clean import filed_check as fc

D = '2026-12-22'


def read(shares=145350, side='Sale', day=D, who='Asha Rao', after=1000, event='e1', **k):
    return {'event_id': event, 'isin': 'INE1230123', 'symbol': 'ABC', 'company': 'Abc', 'trade_date_to': day, 'acquirer_name': who, 'is_promoter': True, 'action_type': side, 'is_market': True,
            'shares_traded': shares, 'shares_after': after, 'broadcast_ts': '2026-12-24', 'held_back_reason': None, 'from_scan': True, **k}


def listed(quantity=145350, side='SELL', day=D, who='ASHA RAO', after=1000, start=None, **k):
    return {'isin': 'INE1230123', 'quantity': quantity, 'side': side, 'trade_date_from': start or day, 'trade_date_to': day, 'person_name': who, 'person_role': 'promoter', 'is_market': True, 'holding_after': after, 'is_primary': True, **k}


def check(ours, theirs, every=None, **k):
    t, e = fc.data(pd.DataFrame(theirs) if theirs else None, **k)
    x = fc.compare(pd.DataFrame(ours), None, t, e, fc.in_filings(every or ours))
    return [(a, b if isinstance(b, str) else None) for a, b in zip(x['result'], x['what'])]


def test_the_same_and_not_there_yet():
    assert check([read()], [listed()]) == [('same', None)]
    assert check([read()], []) == [('waiting', None)] and check([read()], [listed(isin='INE9990999')]) == [('waiting', None)]
    dep = pd.DataFrame([{'isin': 'INE1230123', 'shares': 145350, 'trade_date': '2026-12-24', 'side': 'SELL', 'holder_name': 'Asha Rao', 'is_promoter': True}])
    assert check([read()], [], depository=dep) == [('same', None)]                                       # dated the day the shares moved
    sast = pd.DataFrame([{'isin': 'INE1230123', 'shares_traded': -145350, 'trade_date_to': D, 'action_type': 'Sale', 'acquirer_name': 'Asha Rao'}])
    assert check([read()], [], sast=sast) == [('same', None)]                                            # a sale written with a minus


@pytest.mark.parametrize('theirs,what', [(listed(145850), 'shares'), (listed(1453350), 'shares'), (listed(290700), 'shares'), (listed(side='BUY'), 'side'), (listed(day='2026-12-21'), 'day'), (listed(is_market=False), 'market')])
def test_what_the_data_has_otherwise_is_named(theirs, what):
    assert check([read()], [theirs]) == [('differs', what)]


def test_an_owner_we_called_an_outsider_and_never_the_other_way():
    assert check([read(is_promoter=False)], [listed()]) == [('differs', 'owner')] and check([read()], [listed(person_role='director')]) == [('same', None)]


def test_lots_that_make_up_a_filing_are_the_same():
    """Aarnav listed 3,36,000 and 3,13,000 for a filing of 6,49,000; Imagicaa 4,000 and 62,461 on two days; NR Agarwal one line for two filings."""
    assert check([read(649000)], [listed(336000), listed(313000, who='Vikram Rao')]) == [('same', None)]
    assert check([read(66461)], [listed(62461), listed(4000, day='2026-12-21')]) == [('same', None)]
    assert check([read(7270), read(1175, event='e2', day='2026-12-23')], [listed(8445, start=D, day='2026-12-23')]) == [('same', None)] * 2


def test_a_part_of_a_group_s_filing_is_waited_for():
    assert check([read(649000)], [listed(336000)]) == [('waiting', 'part')] and check([read()], [listed(99, who='Meena Shah')]) == [('waiting', 'part')]


def test_another_days_round_number_is_another_trade():
    assert check([read(10000)], [listed(10000, day='2026-12-20', after=5)]) == [('waiting', None)]
    assert check([read(10000)], [listed(10000, day='2026-12-20')]) == [('differs', 'day')]                # the same holding left: the same trade, a day misread


def test_a_trade_taken_for_a_copy_is_lost():
    """RPEL, 23 Dec 2026: three owners sold 1,45,350 each; one row was kept."""
    every = [read(after=n, event=f'e{n}') for n in (1, 2, 3)]
    theirs = [listed(who=w, after=n) for n, w in enumerate(('Asha Rao', 'Vikram Rao', 'Meena Rao'), 1)]
    assert check(every[:1], theirs, every) == [('differs', 'lost')] and check(every, theirs) == [('same', None)] * 3
    assert check(every[:1], theirs) == [('same', None)]                                                  # the others' filings were not read: nothing of ours is lost


def test_the_data_wins_where_the_shares_differ():
    t, _ = fc.data(pd.DataFrame([listed(145850)]))
    s = pd.DataFrame([read(), read(77777, event='e2', who='Vikram Rao')])
    x = fc.compare(s, None, t, t.iloc[:0])
    assert fc.hold(s, x, 'trade')['held_back_reason'].tolist() == ['exchange_differs', None] and fc.counts(x)['differences'] == {'shares': 1}
    again = fc.compare(fc.hold(s, x, 'trade'), None, t, t.iloc[:0])                                       # held back, it is still checked
    assert len(again) == 2
    assert fc.compare(pd.DataFrame([read(held_back_reason='lender_or_trustee')]), None, t, t.iloc[:0]).empty


def test_pledges():
    p = {'event_id': 'p1', 'isin': 'INE1230123', 'symbol': 'ABC', 'company': 'Abc', 'event_type': 'Creation', 'shares': 590123, 'event_from': D, 'promoter_name': 'Asha Rao', 'broadcast_date': '2026-12-24', 'post_event_holding': 9}
    got = lambda **k: fc.compare(None, pd.DataFrame([p]), *fc.data(pledges=(pd.DataFrame([{**p, **k}]), None)))  # noqa: E731
    assert got()['result'].tolist() == ['same'] and got(event_type='Release')['what'].tolist() == ['side']
    x = got(shares=590128)
    assert x['what'].tolist() == ['shares'] and fc.hold(pd.DataFrame([p]), x, 'pledge').empty and len(fc.hold(pd.DataFrame([p]), got(), 'pledge')) == 1
    assert fc.compare(None, None, *fc.data()).empty and fc.hold(None, x, 'pledge') is None


def test_a_held_back_row_does_not_stand_beside_the_list_s_own():
    from insiders_clean import same_day
    f = pd.DataFrame([read(held_back_reason='exchange_differs'), read(5, event='e2')])
    assert same_day.with_filed(pd.DataFrame(), f, 'stake')['event_id'].tolist() == ['e2']


def test_the_about_page_says_what_was_checked():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parents[1] / 'streamlit_app'))
    from screens.plain import evidence_more
    t, _ = fc.data(pd.DataFrame([listed(145850), listed(5, who='Vikram Rao')]))
    x = fc.compare(pd.DataFrame([read(), read(5, event='e2', who='Vikram Rao')]), None, t, t.iloc[:0])
    h = evidence_more.checked(x)
    assert 'We read 145,350 shares, from a scan' in h and '145,850' in h and 'Not listed yet' in h and evidence_more.checked(pd.DataFrame()) == ''


def test_the_nightly_step_runs_through_and_a_failure_keeps_what_was_read(monkeypatch, tmp_path):
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
    import clean_writer
    import same_day_filings as job
    monkeypatch.setattr(clean_writer, 'read_parquet', lambda r2, key: pd.DataFrame([listed(145850)]) if 'insider_trades' in key else None)
    s = pd.DataFrame([read()]).assign(trade_date_to=pd.Timestamp(D))
    reads = pd.DataFrame([{'status': 'ok', 'rows': json.dumps({'stakes': [read()], 'pledges': []})}])
    a, b, c, n = job.beside_the_data(None, s, pd.DataFrame(), reads)
    assert a['held_back_reason'].tolist() == ['exchange_differs'] and n['results'] == {'differs': 1}
    c.to_parquet(tmp_path / 'c.parquet')
    a, b, c, n = job.beside_the_data(None, s, pd.DataFrame(), pd.DataFrame())
    assert len(a) == 1 and c is None and n.startswith('failed')
