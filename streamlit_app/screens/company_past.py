"""Company page, "What did they do before?": insiders' and big investors' trades from 2016 to the start of the live tables,
and what the share did after (insiders_clean/past.py, built from the ten-year history). Nothing is drawn, and the page says
why, where the history has no such company."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from ui import charts as cg_charts
from ui import kit, lwchart
from ui.kit import esc

from insiders_clean import signals
from insiders_clean.pipeline import PRODUCT_START

FEW = 5            # fewer past buys than this say nothing about the people who made them
APART = pd.Timedelta(days=30)
KINDS = {'insider': 'Insiders', 'deal': 'Big investors'}
CLIENTS = {'mutual_fund': 'Mutual fund', 'insurer': 'Insurer', 'pension': 'Pension fund', 'pms_aif': 'PMS or AIF', 'fpi': 'Foreign fund',
           'individual': 'Individual', 'corporate': 'Company', 'trust': 'Trust'}


def on_todays_basis(past: pd.DataFrame, live) -> float:
    """What the stored closes must be multiplied by: 1, or the split since they were built, read off the last stored close
    against the live adjusted line on the same day."""
    if past.empty or not live or not len(live[0]):
        return 1.0
    line = pd.Series(live[1], index=pd.DatetimeIndex(live[0])).dropna()
    both = past.set_index('date')['close'].reindex(line.index).dropna()
    if both.empty or not both.iloc[-1] > 0:
        return 1.0
    f = float(line[both.index[-1]] / both.iloc[-1])
    return 1.0 if abs(f - 1) < 0.02 else f


def apart(m: pd.DataFrame) -> pd.DataFrame:
    """One case for a run of buys: the first, then the next made public 30 days later or more."""
    keep, last = [], None
    for i, d in zip(m.index, m['day']):
        if last is None or d - last >= APART:
            keep.append(i)
            last = d
    return m.loc[keep]


def after_buys(m: pd.DataFrame) -> str:
    """How the share did after its insiders' past buys, in one sentence; '' without a measured buy."""
    b = apart(m[(m['kind'] == 'insider') & (m['side'] == 'BUY') & m['peer_6M'].notna()].sort_values('day'))
    if b.empty:
        return ''
    n, up = len(b), int((b['peer_6M'] > 0).sum())
    s = f'Six months after {kit.plural(n, "past buy")} the share was {b["peer_6M"].mean():+.1f}% against similar shares on average, ahead {up} of {n} times'
    return s + ('; too few to say anything about them.' if n < FEW else '.')


def yearly(y: pd.DataFrame, live: pd.DataFrame) -> list[dict]:
    """Net rupees by calendar year: the history to 7 Oct 2025 and the live tables after it, each trade once."""
    net = (y['bought'] - y['sold']).groupby(y['year']).sum() if not y.empty else pd.Series(dtype=float)
    if live is not None and not live.empty:
        e = live[live['person_role'].isin(signals.DECISION_ROLES) & ~live['is_token'].astype(bool) & (live['date'] >= pd.Timestamp(PRODUCT_START))]
        net = net.add(e['signed_value'].groupby(e['date'].dt.year).sum(), fill_value=0)
    if net.empty:
        return []
    span = range(int(net.index.min()), int(net.index.max()) + 1)
    return [{'label': str(k), 'value': float(net.get(k, 0.0)), 'top': kit.rupees(net.get(k, 0.0), signed=True) if net.get(k, 0.0) else '–',
             'tone': 'pos' if net.get(k, 0.0) > 0 else 'down'} for k in span]


def render(isin, sym: str, hist, live: pd.DataFrame) -> None:
    from screens import proto
    if not isin or not store.has_past():
        return
    m, y, px = (store.past(k, isin) for k in ('moves', 'years', 'prices'))
    title = 'What did they do before?'
    if px.empty and m.empty:
        proto._qa(title, 'No history', 'Our ten-year history covers companies that have traded on NSE.', 'co-past')
        return
    f = on_todays_basis(px, hist)
    first, end = px['date'].min() if len(px) else m['day'].min(), pd.Timestamp(PRODUCT_START) - pd.Timedelta(days=1)
    bought, sold = (float(y[c].sum()) if len(y) else 0.0 for c in ('bought', 'sold'))
    ans = (f'Bought {kit.rupees(bought)}, sold {kit.rupees(sold)} on the market' if bought or sold else 'No promoter, director or KMP traded on the market')
    proto._qa(title, esc(ans), esc(f'Promoters, directors and KMP, {max(first, pd.Timestamp("2016-01-01")):%Y} to {kit.day(end)}.'), 'co-past')
    said = after_buys(m)
    if said:
        st.html(f'<p class="qa-why">{esc(said)}</p>')
    bars = yearly(y, live)
    if bars:
        st.html('<p class="qa-why">Net bought or sold on the market, by year</p>' + cg_charts.columns(bars))
    if len(px) >= 5:
        line = pd.Series(px['close'].to_numpy(dtype=float) * f, index=pd.DatetimeIndex(px['date']))
        if hist and len(hist[0]):      # the live line goes on from the stored one
            now = pd.Series(hist[1], index=pd.DatetimeIndex(hist[0])).dropna()
            line = pd.concat([line[line.index < now.index[0]], now.iloc[::5], now.iloc[-1:]])
            line = line[~line.index.duplicated(keep='last')]
        ins, dl = m[m['kind'] == 'insider'], m[m['kind'] == 'deal']
        marks = ins.assign(seen=ins['day'], person_name=ins['who'], role=ins['role'].map(kit.role))
        ev = pd.DataFrame({'day': dl['day'], 'kind': dl['side'].map({'BUY': 'deal_buy', 'SELL': 'deal_sell'}),
                           'text': [f'{"Bought" if s == "BUY" else "Sold"} {kit.rupees(v)} · {w}' for s, v, w in zip(dl['side'], dl['value'], dl['who'])]})
        chart = lwchart.price_chart(line.index, line.to_numpy(), marks, key=f'past_{sym}', events=ev if len(ev) else None, start=0)
        if chart:
            st.html(chart, unsafe_allow_javascript=True)
    if m.empty:
        return
    rows = m.assign(price=m['price'] * f, side_=m['side'].map({'BUY': 'Bought', 'SELL': 'Sold'}),
                    sub=[kit.role(r) if k == 'insider' else CLIENTS.get(r, 'Deal') for k, r in zip(m['kind'], m['role'])]).sort_values('day', ascending=False)
    kinds = [k for k in KINDS if (rows['kind'] == k).any()]
    pick = st.pills('Who', kinds, selection_mode='multi', default=kinds, key=f'co_past_{sym}', label_visibility='collapsed',
                    format_func=lambda k: f'{KINDS[k]} · {int((rows["kind"] == k).sum())}') if len(kinds) > 1 else kinds
    kit.table(rows[rows['kind'].isin(pick)], [
        kit.Col('day', 'Made public', 'date'), kit.Col('who', 'Who', sub='sub'), kit.Col('side_', 'Did'), kit.Col('value', 'Value', 'money'),
        kit.Col('price', 'Close then', 'price', phone=False), kit.Col('after_6M', 'Share, 6M', 'spct', phone=False),
        kit.Col('peer_6M', '6M vs similar', 'spct'), kit.Col('peer_12M', '12M vs similar', 'spct', phone=False)],
        limit=60, key=f'co_pastt_{sym}', empty_text='Pick who to show.')
    kit.caption('Each trade of ₹25 lakh or more made public before the tables above begin. Similar: shares that traded about as much that day. '
                'Blank: too thinly traded to buy, or the time is not up. Prices adjusted for splits and bonuses, not dividends.')
