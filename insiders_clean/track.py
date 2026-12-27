"""Track record: what a stock did after each kind of filing was made public.

Built nightly by scripts/precompute_slim.py from the clean tables and the
price layer; the site's Track record page only reads the result.

Rules (docs/SIGNALS.md, "Track record"; the same measure as the ten-year test, docs/LONG_TEST.md, since 26 Dec 2026):
- Clock starts on the day the filing was made public (`broadcast_date`); entry is the first close after that day on which
  the stock traded, within five sessions, unless it was locked at its upper band.
- Judged against its peers (`peer_*`): the average of the shares that traded about as much that day (panel.py). Shown
  beside it: the return less Nifty 500 (`excess_*`).
- Exit at the last price traded by the end of 5, 21, 63 or 126 sessions, so a stock that stopped trading stays in; how
  many stopped is counted. Only complete windows count.
- Only companies worth Rs 100 Cr or more on the day itself, whatever they are worth now, and liquid enough to buy
  (Rs 10 lakh a day); the rest are counted by reason (`why`).
- One event per company per signal per 21 sessions, so a run of tranches is one decision, not twenty.
- Costs: 0.5 points off every buy (round trip with slippage; many are small). None off a sale: a reader avoids it.
- The average decides, with a 90% range from redrawing whole months; the median is shown.
- Prices adjusted for splits, bonuses, filed demergers and rights issues (adjust.KIND_ADJUSTED).
- Before the filing was public: the stock's move from the last trade date to the day made public, and the lag in
  sessions (insider signals only).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import signals
from .panel import Panel, interval, measure
from .universe import MIN_MARKET_CAP

HORIZONS = {'1W': 5, '1M': 21, '3M': 63, '6M': 126}
COST_PCT = 0.5
SPACING_SESSIONS = 21
MIN_VALUE = 25e5  # Rs 25 lakh: below this a trade is not counted as a decision

SIGNALS = {
    'promoter_buy': 'Promoter or 5%+ owner open-market buy (₹25 L+)',
    'promoter_buy_near_high': 'Promoter buy within 5% of the 52-week high',
    'promoter_buy_far_below_high': 'Promoter buy 30%+ below the 52-week high',
    'spotlight': 'One person buys 0.15%+ of market cap in 30 days',
    'cluster': '2+ decision-makers buying within 30 days',
    'officer_buy': 'Director or KMP under 5% open-market buy (₹25 L+)',
    'promoter_sell': 'Promoter or 5%+ owner open-market sale (₹25 L+)',
    'officer_sell': 'Director or KMP under 5% open-market sale (₹25 L+)',
    'window_open_buy': 'Promoter or officer buy in the first 5 sessions after results (₹25 L+)',
    'fund_deal_buy': 'Bulk/block net buy by a real fund (small caps)',
}
SALES = ('promoter_sell', 'officer_sell')     # read by a holder or a would-be buyer: nobody pays costs to stay out


def _space(ev: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """Keep the first event per company, then the next one at least
    SPACING_SESSIONS sessions later."""
    if ev.empty:
        return ev
    ev = ev.sort_values(['isin', 'day']).copy()
    ev['_i'] = sessions.searchsorted(ev['day'].to_numpy())
    keep, last = [], {}
    for idx, isin, i in zip(ev.index, ev['isin'], ev['_i']):
        if isin not in last or i - last[isin] >= SPACING_SESSIONS:
            keep.append(idx)
            last[isin] = i
    return ev.loc[keep].drop(columns='_i')


def _net_side(t: pd.DataFrame) -> pd.Series:
    """True for a trade on the side its decision-maker netted to on the day it was made public: the company's promoters
    are one (as in ideas.decisions), each director or KMP stands alone. A buy filed the same day as a larger sale by the
    same promoter group is not a buy (owner, 17 Dec 2026: Skipper's promoter group bought Rs 6.99 Cr and sold Rs 32.44 Cr
    on 25 Nov). Only that day counts, so nothing made public later changes an event."""
    side = t['side'].map({'BUY': 1.0, 'SELL': -1.0})
    roles = t['person_role'].isin(signals.DECISION_ROLES) & side.notna() & ~t['is_token']
    key = t['person_id'].astype(str).where(~signals.in_promoter_group(t), '__promoters__')
    net = (t['value'] * side).where(roles).groupby([t['isin'], t['day'], key]).transform('sum')
    return (net * side > 0).fillna(False).astype(bool)


def events(trades: pd.DataFrame, deals: pd.DataFrame | None, close: pd.DataFrame) -> pd.DataFrame:
    """One row per (signal, company, day made public): isin, day, signal, value, and `cap`, the market cap on the day."""
    t = signals.eligible(trades)
    t['cap'] = signals.cap_on_the_day(t)
    t = t.dropna(subset=['isin', 'seen'])
    t['day'] = t['seen'].dt.normalize()
    big = t[(t['value'] >= MIN_VALUE) & ~t['is_token'] & _net_side(t)]
    prom = signals.is_owner(big)   # promoters, and directors or KMP who hold 5% or more: owners, whatever title they filed
    off = big['person_role'].isin(['director', 'kmp']) & ~prom
    out = [big[prom & (big['side'] == 'BUY')].assign(signal='promoter_buy'),
           big[off & (big['side'] == 'BUY')].assign(signal='officer_buy'),
           big[prom & (big['side'] == 'SELL')].assign(signal='promoter_sell'),
           big[off & (big['side'] == 'SELL')].assign(signal='officer_sell')]
    if 'window_open_buy' in big:  # the results date is known before the trade, so no look-ahead (insiders_clean/trading_window.py)
        out.append(big[(prom | off) & (big['side'] == 'BUY') & big['window_open_buy'].astype('boolean').fillna(False)]
                   .assign(signal='window_open_buy'))
    # price context at the day made public: distance from the 52-week high
    pb = out[0]
    if not pb.empty:
        ff = close.ffill()
        hi = close.rolling(250, min_periods=120).max()
        px = [ff[i].asof(d) if i in ff else np.nan for i, d in zip(pb['isin'], pb['day'])]
        h = [hi[i].asof(d) if i in hi else np.nan for i, d in zip(pb['isin'], pb['day'])]
        off_high = pd.Series(px, index=pb.index) / pd.Series(h, index=pb.index) - 1
        out.append(pb[off_high >= -0.05].assign(signal='promoter_buy_near_high'))
        out.append(pb[off_high <= -0.30].assign(signal='promoter_buy_far_below_high'))
    # spotlight and cluster: the first day each was crossed, replayed day by day
    days = sorted(t['day'].unique())
    seen_spot, seen_clus, rows = set(), set(), []
    for d in days:
        end = pd.Timestamp(d) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        today = t[t['day'] == d]
        if today.empty or not (today['side'] == 'BUY').any():
            continue
        # Only what these two can read: the 90 days before, of the companies with a buy made public today (the others are
        # dropped just below). Same events, without re-reading the whole table each day (26 Dec 2026, ten years of filings).
        near = t[(t['seen'] <= end) & (t['seen'] > end - pd.Timedelta(days=91))
                 & t['isin'].isin(set(today.loc[today['side'] == 'BUY', 'isin']))]
        caps = today.groupby('isin')['cap'].max()
        sp = signals.spotlight(near, end)
        for isin in set(sp['isin']) & set(today.loc[today['side'] == 'BUY', 'isin']):
            if (isin, d) not in seen_spot:
                seen_spot.add((isin, d))
                rows.append({'isin': isin, 'day': pd.Timestamp(d), 'signal': 'spotlight', 'cap': caps.get(isin)})
        cl = signals.clusters(near, end)
        if not cl.empty:
            for isin in set(cl.loc[pd.to_datetime(cl['last_seen']).dt.normalize() == d, 'isin']):
                if (isin, d) not in seen_clus:
                    seen_clus.add((isin, d))
                    rows.append({'isin': isin, 'day': pd.Timestamp(d), 'signal': 'cluster', 'cap': caps.get(isin)})
    ev = pd.concat([x[['isin', 'day', 'signal', 'value', 'cap', 'trade_date_to']] for x in out if not x.empty]
                   + ([pd.DataFrame(rows)] if rows else []), ignore_index=True)
    if deals is not None and not deals.empty:
        d = deals.copy()
        d['date'] = pd.to_datetime(d['date'], errors='coerce')
        mm = d['client_is_market_maker'].astype('boolean').fillna(False)
        d = d[~mm & d['is_primary'].astype('boolean').fillna(False)
              & (signals.cap_on_the_day(d) < signals.SMALL_CAP_MAX_MCAP)]
        if 'client_type' in d:   # funds only, as the signal's name says (audit W18)
            d = d[d['client_type'].isin(signals.FUND_TYPES)]
        d = d.assign(signed_value=pd.to_numeric(d['signed_value'], errors='coerce'), cap=signals.cap_on_the_day(d))
        net = d.groupby(['isin', 'date'], as_index=False).agg(value=('signed_value', 'sum'), cap=('cap', 'max'))
        nb = net[net['value'] >= MIN_VALUE].rename(columns={'date': 'day'})
        ev = pd.concat([ev, nb.assign(signal='fund_deal_buy')], ignore_index=True)
    sessions = close.index
    return pd.concat([_space(g, sessions) for _, g in ev.groupby('signal')], ignore_index=True) if len(ev) else ev


def big_enough(ev: pd.DataFrame) -> pd.Series:
    """Worth Rs 100 Cr or more on the day of the event: a company that has since collapsed stays in the record, one that
    has since grown past the line does not enter it."""
    return pd.to_numeric(ev['cap'], errors='coerce').ge(MIN_MARKET_CAP)


def forward_returns(ev: pd.DataFrame, panel: Panel, index_close: pd.Series) -> pd.DataFrame:
    """Per event: `why` ('ok', or the reason it could not be bought), entry date and price, then for each horizon `ret_`
    (percent, after costs), `peer_` (less its peers), `moved_` (less the peers with the same past move), `excess_` (less
    Nifty 500) and `stopped_` (no trade in the last 60 sessions of the holding time)."""
    if ev.empty:
        return ev
    sessions = panel.sessions
    idx = index_close.reindex(sessions).ffill().to_numpy(dtype=float)
    ev = ev.reset_index(drop=True)
    out = measure(ev, panel, HORIZONS)
    cost = np.where(out['signal'].isin(SALES), 0.0, COST_PCT)
    col = np.array([panel.col.get(i, 0) for i in out['isin']], dtype=int)
    p = out.pop('p').to_numpy()
    got = p >= 0
    out['entry_date'] = pd.Series(sessions[np.where(got, p, 0)]).where(got)
    out['entry_price'] = np.where(got, panel.close[np.where(got, p, 0), col], np.nan)
    known = out['isin'].isin(panel.lines).to_numpy()
    if 'trade_date_to' in out:
        td = pd.to_datetime(out['trade_date_to'], errors='coerce')
        at = sessions.searchsorted(td.fillna(sessions[0]).to_numpy(), side='right') - 1
        pub = sessions.searchsorted(out['day'].to_numpy(), side='right') - 1
        ok = known & td.ge(sessions[0]).to_numpy() & (at >= 0) & (pub >= 0)
        with np.errstate(invalid='ignore', divide='ignore'):
            move = (panel.close[np.maximum(pub, 0), col] / panel.close[np.maximum(at, 0), col] - 1) * 100
        out['pre_move'] = np.where(ok, move, np.nan)
        out['lag_sessions'] = np.where(td.notna(), pub - at, np.nan)
    for h, n in HORIZONS.items():
        q = np.minimum(np.where(got, p, 0) + n, len(sessions) - 1)
        out[f'excess_{h}'] = out[f'ret_{h}'] - cost - (idx[q] / idx[np.where(got, p, 0)] - 1) * 100
        out[f'ret_{h}'] -= cost
        out[f'peer_{h}'] = out.pop(f'gross_{h}') - cost
        out[f'moved_{h}'] -= cost
        out[f'wiped_{h}'] -= cost
    return out


def summary(fr: pd.DataFrame) -> pd.DataFrame:
    """Per signal and horizon: cases; against peers the average, its 90% range (whole months redrawn), the median and the
    share that beat them; the average with stopped stocks counted as worth nothing; and the same cases against Nifty 500."""
    rows = []
    month = pd.to_datetime(fr['entry_date']).dt.strftime('%Y-%m')
    for sig, g in fr.groupby('signal'):
        for h in HORIZONS:
            d = g[g[f'peer_{h}'].notna()]
            x, nifty, n = d[f'peer_{h}'], d[f'excess_{h}'].dropna(), len(d)
            low, high = interval(x.to_numpy(), month[d.index].to_numpy()) if n else (np.nan, np.nan)
            def mid(c):
                return g[c].median() if c in g and g[c].notna().any() else np.nan
            rows.append({'signal': sig, 'label': SIGNALS.get(sig, sig), 'horizon': h, 'cases': n, 'months': month[d.index].nunique(),
                         'mean_peer': x.mean(), 'low': low, 'high': high, 'median_peer': x.median(),
                         'beat_peer': (x > 0).mean() * 100 if n else np.nan, 'mean_same_move': d[f'moved_{h}'].mean(),
                         'stopped': int(d[f'stopped_{h}'].sum()), 'mean_if_stopped_lost_all': d[f'wiped_{h}'].mean(),
                         'median_excess': nifty.median(), 'mean_excess': nifty.mean(),
                         'beat_index': (nifty > 0).mean() * 100 if len(nifty) else np.nan,
                         'median_return': d[f'ret_{h}'].median(), 'median_pre_move': mid('pre_move'), 'median_lag': mid('lag_sessions')})
    return pd.DataFrame(rows)


# --- Forward record (docs/TODO.md item 26) ----------------------------------
# The backtest above is re-measured every night on the whole history, so a
# rule change rewrites the past. The forward record does not: each run appends
# the events that fired since the last run to a new write-once file in R2
# (`ledger/forward/<run time>.parquet`), stamped with the run time and the rule
# version, and never edits a row. Outcomes are derived from those rows later,
# by the same forward_returns as the backtest.

RULES_VERSION = '2026-12-26.2'  # bump when a signal rule, threshold, spacing or cost changes
# .12-26.2: size and token buys by the market cap on the day, and the verdict on the average against peers (docs/LONG_TEST.md).
# .12-26: a director or KMP named in the promoter group or holding 5%+ counts with the promoters (signals.is_owner).
# .12-17: a promoter group's (or a director's) buys and sales made public the same day are netted (_net_side).
# .10-21: funds-only fund_deal_buy, one promoter group per company (audit W18, D1).
# .2: window_open_buy added. .3: clusters count a company's promoter group once (shareholding pattern).
LEDGER_PREFIX = 'ledger/forward/'
FIRE_WINDOW = 5  # sessions: an event made public this recently counts as firing now (covers missed runs)
LEDGER_COLS = ['signal', 'isin', 'day', 'value', 'recorded_at', 'rules_version', 'last_session', 'close_at_record']


def new_ledger_rows(ev: pd.DataFrame, ledger: pd.DataFrame, close: pd.DataFrame, run_at: pd.Timestamp) -> pd.DataFrame:
    """Events made public in the last FIRE_WINDOW sessions and not yet in the
    ledger (keyed on signal, ISIN and day made public). `close_at_record` is
    the latest close known at this run (adjusted as of this run)."""
    if ev.empty or close.empty:
        return pd.DataFrame(columns=LEDGER_COLS)
    sessions = close.index
    since = sessions[max(0, len(sessions) - FIRE_WINDOW)]
    fresh = ev[pd.to_datetime(ev['day']) >= since].copy()
    if not ledger.empty and len(fresh):
        seen = set(zip(ledger['signal'], ledger['isin'], pd.to_datetime(ledger['day'])))
        fresh = fresh[[k not in seen for k in zip(fresh['signal'], fresh['isin'], pd.to_datetime(fresh['day']))]]
    last = close.ffill().iloc[-1]
    fresh['recorded_at'] = run_at
    fresh['rules_version'] = RULES_VERSION
    fresh['last_session'] = sessions[-1]
    fresh['close_at_record'] = [float(last[i]) if i in last.index and pd.notna(last[i]) else np.nan for i in fresh['isin']]
    if 'value' not in fresh:
        fresh['value'] = np.nan
    return fresh[LEDGER_COLS].reset_index(drop=True)


# --- Tradability on the event day ------------------------------------------
# The research says leave out stocks a reader could not trade freely. Judged
# from the bhavcopy as it stood on the day made public, so no look-ahead:
# trade-for-trade or SME series that day, and locked days in the 20 sessions
# up to it (one price all day with a move of LOCK_MIN_MOVE% or more: NSE's
# narrowest band is 2%, so such a day is a band lock). Today's surveillance
# lists are not used here: their history starts on 12 Oct 2026.
T2T_SERIES, SME_SERIES = ('BE', 'BZ', 'ST'), ('SM', 'ST', 'SZ')
LOCK_WINDOW, LOCK_MIN_MOVE = 20, 1.9


def restrictions(ev: pd.DataFrame, px: pd.DataFrame | None) -> pd.DataFrame:
    """Adds `restriction` (plain words, '' when none) and `restricted` per
    event from NSE price rows (date, isin, series, open, high, low, close,
    prev_close, volume)."""
    out = ev.copy()
    out['restriction'] = ''
    if out.empty or px is None or px.empty:
        out['restricted'] = False
        return out
    p = px[['date', 'isin', 'series', 'open', 'high', 'low', 'close', 'prev_close', 'volume']].dropna(subset=['isin', 'date']).copy()
    p['date'] = pd.to_datetime(p['date'])
    move = (p['close'] / p['prev_close'].where(p['prev_close'] > 0) - 1).abs() * 100
    p['locked'] = ((p['open'] == p['high']) & (p['high'] == p['low']) & (p['low'] == p['close'])
                   & (p['volume'] > 0) & (move >= LOCK_MIN_MOVE)).fillna(False)
    by = {i: g.sort_values('date') for i, g in p.groupby('isin', sort=False)}
    why = []
    for i, day in zip(out['isin'], pd.to_datetime(out['day'])):
        g = by.get(i)
        upto = g[g['date'] <= day] if g is not None else None
        if upto is None or upto.empty:
            why.append('')
            continue
        series, w = str(upto['series'].iloc[-1]), []
        if series in T2T_SERIES:
            w.append('trade for trade')
        if series in SME_SERIES:
            w.append('SME')
        n = int(upto['locked'].tail(LOCK_WINDOW).sum())
        if n:
            w.append(f'{n} locked day{"s" if n > 1 else ""} in {LOCK_WINDOW}')
        why.append(', '.join(w))
    out['restriction'] = why
    out['restricted'] = out['restriction'] != ''
    return out
