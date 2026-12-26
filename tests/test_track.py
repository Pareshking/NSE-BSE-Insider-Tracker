import numpy as np
import pandas as pd

from insiders_clean import track


def panel(n=200):
    days = pd.bdate_range('2026-01-01', periods=n)
    close = pd.DataFrame({'A': np.linspace(100, 199, n), 'B': np.full(n, 50.0)}, index=days)
    index = pd.Series(np.full(n, 1000.0), index=days)
    return close, index


def market(close, dead=None):
    """A Panel of A, B and twenty flat companies that trade as much, so A's peers are known. `dead`: A's last session."""
    from insiders_clean.panel import Panel
    rows = []
    for c in [*close.columns, *(f'P{n:02d}' for n in range(20))]:
        v = close[c] if c in close else pd.Series(100.0, index=close.index)
        g = pd.DataFrame({'date': close.index, 'isin': c, 'open': v * .99, 'high': v * 1.01, 'low': v * .98, 'close': v, 'adj': v,
                          'prev_close': v.shift(fill_value=v.iloc[0]), 'value': 5e6, 'src': 'NSE'})
        rows.append(g[:dead + 1] if dead is not None and c == 'A' else g)
    return Panel(pd.concat(rows, ignore_index=True), min_lines=5)


def one(day, signal='promoter_buy', isin='A', **k):
    return pd.DataFrame({'isin': [isin], 'day': [day], 'signal': [signal], 'value': [1e7], **{a: [b] for a, b in k.items()}})


def test_entry_is_the_close_of_the_session_after_the_day_made_public_and_a_buy_pays_costs():
    close, index = panel(260)
    fr = track.forward_returns(one(close.index[70]), market(close), index)
    assert fr['why'].iloc[0] == 'ok' and fr['entry_date'].iloc[0] == close.index[71]
    gain = (close['A'].iloc[71 + 21] / close['A'].iloc[71] - 1) * 100
    assert abs(fr['ret_1M'].iloc[0] - (gain - track.COST_PCT)) < 1e-9
    assert abs(fr['excess_1M'].iloc[0] - fr['ret_1M'].iloc[0]) < 1e-9          # flat index
    assert 0 < fr['peer_1M'].iloc[0] < fr['ret_1M'].iloc[0]                       # A is among its own peers, the rest are flat
    sale = track.forward_returns(one(close.index[70], 'promoter_sell'), market(close), index)
    assert abs(sale['ret_1M'].iloc[0] - gain) < 1e-9                              # nobody pays to stay out


def test_a_stock_that_stops_trading_stays_in_at_its_last_price():
    close, index = panel(260)
    fr = track.forward_returns(one(close.index[70]), market(close, dead=75), index)
    assert np.isfinite(fr['peer_6M'].iloc[0]) and bool(fr['stopped_6M'].iloc[0])
    assert abs(fr['ret_6M'].iloc[0] - ((close['A'].iloc[75] / close['A'].iloc[71] - 1) * 100 - track.COST_PCT)) < 1e-9
    s = track.summary(fr).set_index('horizon')
    assert s.at['6M', 'stopped'] == 1 and s.at['6M', 'mean_if_stopped_lost_all'] < -90


def test_incomplete_windows_and_shares_too_thin_to_buy_are_not_counted():
    close, index = panel(100)
    fr = track.forward_returns(pd.concat([one(close.index[85], isin='B'), one(close.index[20], isin='B')]), market(close), index)
    assert np.isfinite(fr['ret_1W'].iloc[0]) and np.isnan(fr['ret_1M'].iloc[0]) and np.isnan(fr['ret_6M'].iloc[0])
    assert fr['why'].iloc[1] == 'too little trading' and pd.isna(fr['entry_date'].iloc[1])     # under sixty sessions of trading yet
    s = track.summary(fr)
    assert s.loc[s['horizon'] == '1M', 'cases'].iloc[0] == 0


def test_size_is_judged_on_the_day_not_today():
    close, _ = panel()
    d = close.index
    fell = dict(_filing('p', 'promoter', 'BUY', 5e6, d[10]), market_cap=1e8, market_cap_at_trade=5e9)
    grew = dict(_filing('p', 'promoter', 'BUY', 5e6, d[10], isin='B'), market_cap=1e10, market_cap_at_trade=5e8)
    ev = track.events(pd.DataFrame([fell, grew]), None, close)
    ev = ev[ev['signal'] == 'promoter_buy'].set_index('isin')
    assert track.big_enough(ev).to_dict() == {'A': True, 'B': False}


def test_a_token_buy_is_judged_on_the_market_cap_of_the_day():
    from insiders_clean import signals
    t = pd.DataFrame([dict(_filing('p', 'promoter', 'BUY', signals.TOKEN_MAX_VALUE / 2, pd.Timestamp('2026-01-05')),
                           market_cap=signals.TOKEN_MIN_MCAP * 2, market_cap_at_trade=signals.TOKEN_MIN_MCAP / 2)])
    assert not signals.eligible(t)['is_token'].iloc[0]


def test_a_run_of_tranches_is_one_event():
    close, _ = panel()
    d = close.index
    ev = pd.DataFrame({'isin': ['A'] * 4, 'day': [d[5], d[8], d[20], d[30]], 'signal': 'x', 'value': 1e7})
    kept = track._space(ev, d)
    assert list(kept['day']) == [d[5], d[30]]


def test_move_before_the_filing():
    close, index = panel()
    d = close.index
    fr = track.forward_returns(one(d[90], trade_date_to=d[87]), market(close), index)
    assert abs(fr['pre_move'].iloc[0] - (close['A'].iloc[90] / close['A'].iloc[87] - 1) * 100) < 1e-9
    assert fr['lag_sessions'].iloc[0] == 3


def test_forward_ledger_appends_only_new_recent_events():
    days = pd.bdate_range('2026-09-01', periods=30)
    close = pd.DataFrame({'A': np.linspace(100, 130, 30), 'B': np.linspace(50, 40, 30)}, index=days)
    ev = pd.DataFrame({'signal': ['promoter_buy', 'promoter_buy', 'cluster'], 'isin': ['A', 'B', 'A'],
                       'day': [days[-1], days[-20], days[-2]], 'value': [3e6, 4e6, np.nan]})
    run = pd.Timestamp('2026-10-12 19:00')
    first = track.new_ledger_rows(ev, pd.DataFrame(), close, run)
    assert set(zip(first['signal'], first['isin'])) == {('promoter_buy', 'A'), ('cluster', 'A')}  # B is too old to be "firing now"
    assert (first['rules_version'] == track.RULES_VERSION).all() and (first['recorded_at'] == run).all()
    assert first.loc[first['signal'] == 'promoter_buy', 'close_at_record'].iloc[0] == 130
    again = track.new_ledger_rows(ev, first, close, run + pd.Timedelta(days=1))
    assert again.empty  # already recorded: never written twice
    fr = track.forward_returns(first.assign(day=pd.to_datetime(first['day'])), market(close), close['A'])
    assert 'recorded_at' in fr and 'peer_1W' in fr  # outcomes keep the stamped row


def test_model_basket_rules():
    from insiders_clean import basket
    days = pd.bdate_range('2026-01-01', periods=100)
    close = pd.DataFrame({'A': np.linspace(100, 150, 100), 'B': np.linspace(100, 80, 100), 'C': 100.0}, index=days)
    led = pd.DataFrame({'signal': ['cluster', 'cluster', 'promoter_buy', 'cluster', 'cluster'],
                        'isin': ['A', 'A', 'B', 'C', 'B'],
                        'day': [days[0], days[5], days[10], days[2], days[3]],
                        'recorded_at': days[[0, 5, 10, 2, 3]],
                        'evidence': ['leaning_positive', 'leaning_positive', 'no_edge', 'leaning_positive', 'leaning_positive'],
                        'trade_flags': ['', '', '', '', 'T2T,5% band']})
    pos = basket.positions(led, close)
    assert list(pos['isin']) == ['A', 'C']        # A once (already held), B no edge or flagged
    a = pos[pos['isin'] == 'A'].iloc[0]
    assert a['status'] == 'closed' and a['entry_date'] == days[1] and a['exit_date'] == days[1 + basket.HOLD_SESSIONS]
    assert abs(a['ret'] - ((close['A'].iloc[64] / close['A'].iloc[1] - 1) * 100 - basket.COST_PCT)) < 1e-9
    nav = basket.nav(pos, close, close['C'])
    assert nav['basket'].iloc[-1] > 100 and (nav['index'] == 100).all()
    assert basket.positions(led.drop(columns='evidence'), close).empty  # unstamped rows never open


def test_restrictions_judged_on_the_event_day():
    days = pd.bdate_range('2026-03-02', periods=6)
    px = pd.DataFrame({'date': list(days) * 2, 'isin': ['A'] * 6 + ['B'] * 6,
                       'series': ['EQ', 'EQ', 'BE', 'BE', 'BE', 'BE'] + ['EQ'] * 6,
                       'open': [100, 100, 100, 100, 100, 100] + [50, 52.5, 50, 50, 50, 50],
                       'high': [101, 101, 101, 101, 101, 101] + [51, 52.5, 51, 51, 51, 51],
                       'low': [99, 99, 99, 99, 99, 99] + [49, 52.5, 49, 49, 49, 49],
                       'close': [100, 100, 100, 100, 100, 100] + [50, 52.5, 50, 50, 50, 50],
                       'prev_close': [100] * 6 + [50, 50, 52.5, 50, 50, 50], 'volume': [10] * 12})
    ev = pd.DataFrame({'isin': ['A', 'A', 'B', 'B', 'C'], 'day': [days[1], days[3], days[0], days[4], days[2]]})
    out = track.restrictions(ev, px)
    assert list(out['restriction']) == ['', 'trade for trade', '', '1 locked day in 20', '']  # A moved to BE later; B locked at +5% on day 2
    assert list(out['restricted']) == [False, True, False, True, False]


def _filing(person, role, side, value, day, isin='A'):
    return {'isin': isin, 'company': 'Alpha', 'nse_symbol': 'ALPHA', 'person_id': person, 'person_name': person, 'person_role': role,
            'side': side, 'value': value, 'quantity': value / 100, 'signed_value': value if side == 'BUY' else -value,
            'pct_of_mcap': value / 1e10 * 100, 'market_cap': 1e10, 'trade_date_to': day, 'trade_date_from': day,
            'broadcast_date': day, 'is_market': True, 'is_primary': True, 'needs_review': False}


def test_a_buy_made_public_with_a_larger_sale_by_the_same_group_is_not_an_event():
    """Owner, 17 Dec 2026: Skipper's promoter group bought Rs 6.99 Cr and sold Rs 32.44 Cr the same day; that day is a
    promoter sale, not a buy and a sale. A director's sale does not cancel the promoters' buy; a sale made public on a
    later day does not reach back."""
    close, _ = panel()
    d = close.index
    t = pd.DataFrame([_filing('p1', 'promoter', 'BUY', 6.99e7, d[10]), _filing('p2', 'promoter_group', 'SELL', 32.44e7, d[10]),
                      _filing('p1', 'promoter', 'BUY', 5e7, d[40]), _filing('dir', 'director', 'SELL', 9e7, d[40]),
                      _filing('p1', 'promoter', 'BUY', 5e7, d[70]), _filing('p2', 'promoter_group', 'SELL', 9e7, d[71])])
    ev = track.events(t, None, close)
    got = set(zip(ev['signal'], ev['day']))
    assert ('promoter_buy', d[10]) not in got and ('promoter_sell', d[10]) in got
    assert ('promoter_buy', d[40]) in got and ('officer_sell', d[40]) in got
    assert ('promoter_buy', d[70]) in got and ('promoter_sell', d[71]) in got


def test_a_director_who_owns_five_percent_counts_with_the_owners():
    """26 Dec 2026: the title filed does not decide the record; the stake before the trade (or the promoter list) does."""
    close, _ = panel()
    d = close.index
    # Rs 1 Cr is 0.1% of the company for 1e5 shares, so 5e6 shares held is 5% and 4.9e6 is under it
    rows = [dict(_filing('owner', 'director', 'BUY', 1e7, d[10]), holding_before=5e6),
            dict(_filing('paid', 'director', 'BUY', 1e7, d[40], isin='B'), holding_before=4.9e6),
            dict(_filing('named', 'kmp', 'SELL', 1e7, d[70]), holding_before=None, promoter_group_id='group:A')]
    ev = track.events(pd.DataFrame(rows), None, close)
    got = {(s, i) for s, i in zip(ev['signal'], ev['isin']) if s.startswith(('promoter_', 'officer_'))}
    assert {('promoter_buy', 'A'), ('officer_buy', 'B'), ('promoter_sell', 'A')} <= got and ('officer_buy', 'A') not in got
