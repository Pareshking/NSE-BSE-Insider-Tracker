"""Track record: how stocks moved after each kind of filing was made public.

Three parts: two finished portfolio tests (docs/EARLY_TEST.md, docs/PORTFOLIO_TEST.md), and two records on one measure (insiders_clean/panel.py): the ten-year test (docs/LONG_TEST.md, artifacts/long_test.parquet)
and the nightly record of our own filings since Oct 2025 (insiders_clean/track.py): the first close after the filing was
public, the average return after costs less that of shares that traded about as much. Every signal tested is shown,
the failures too. This page only reads the results."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from data import store
from ui import charts, kit
from ui.kit import esc

from insiders_clean import backtests as bt
from insiders_clean import basket, evidence, track
from screens.ctx import load

MIN_CASES = 30  # below this a figure is shown, but marked "few cases"


PEERS, NIFTY = 'Similar shares', 'Nifty 500'


def _pct_cell(v, small: str, title: str, few: bool = False) -> str:
    if v is None or pd.isna(v):
        return '<td class="na">·</td>'
    tone = 'up' if v > 0 else 'down' if v < 0 else ''
    return (f'<td class="{tone}{" few" if few else ""}" title="{esc(title, quote=True)}"><b>{kit.pct(v, 1, signed=True)}</b>'
            + (f'<i>{esc(small)}</i>' if small else '') + '</td>')


def _cell(r, peers: bool) -> tuple[str, int]:
    """One horizon: the average excess and the share of cases that beat it; and the cases behind it."""
    if r is None or not r['cases']:
        return '<td class="na" title="No complete window yet">·</td>', 0
    m, beat, n = (r['mean_peer'], r['beat_peer'], int(r['cases'])) if peers else (r['mean_excess'], r['beat_index'], int(r['cases']))
    rng = f', likely between {r["low"]:+.1f}% and {r["high"]:+.1f}%' if peers and pd.notna(r['low']) else ''
    mid = r['median_peer'] if peers else r['median_excess']
    title = f'{n} cases{rng}; median {mid:+.1f}%' + (f'; {int(r["stopped"])} stopped trading' if r['stopped'] else '')
    return _pct_cell(m, f'{beat:.0f}%', title, n < MIN_CASES), n


def ten_years(long: pd.DataFrame) -> None:
    """Every signal of the ten-year test, six months against similar shares, by half and by year."""
    if long.empty:
        return
    d = long[(long['horizon'] == '6M') & (long['signal'] != 'random')]
    years = sorted(p for p in d['part'].unique() if p.isdigit())
    ahead = [r for r in d[d['part'] == 'all'].sort_values('mean', ascending=False).to_dict('records')]
    held = [r['label'] for r in ahead if r['verdict'] == 'holds']
    st.html('<h2 class="dt-h2">What has worked over ten years?</h2><p class="qa-answer">'
            + esc('Held in both halves: ' + ', '.join(held) if held else 'Nothing held in both halves') + '</p><p class="qa-why">'
            + esc(f'{len(held)} of {len(ahead)} signals tested. Six months after the filing, average after costs against shares that '
                  'traded about as much that day. To hold, a signal must be on the right side of zero, with its whole likely range, in 2016 to '
                  '2021 and again in 2022 to 2025. NSE filings and deals; companies since gone are in.') + '</p>')
    heads = ''.join(f'<th>{h}</th>' for h in ['Ten years', '2016-21', '2022-25', 'Read', 'Cases', *years])
    rows = []
    for r in ahead:
        g = d[d['signal'] == r['signal']].set_index('part')
        cells, ok = '', r['verdict'] == 'holds'
        for part in ['all', 'early', 'late', *years]:
            x = g.loc[part] if part in g.index else None
            if part == (years[0] if years else ''):
                cells += ('<td class="rd">' + kit.tag('held' if ok else 'not shown', ('buy' if r['mean'] > 0 else 'sell') if ok else 'mute')
                          + f'</td><td class="n">{kit.count(int(r["cases"]))}</td>')
            if x is None:
                cells += '<td class="na">·</td>'
                continue
            wide = part in ('all', 'early', 'late') and pd.notna(x['low'])
            cells += _pct_cell(x['mean'], f'{x["low"]:+.0f} to {x["high"]:+.0f}' if wide else '',
                               f'{int(x["cases"]):,} cases, median {x["median"]:+.1f}%, {x["beat"]:.0f}% beat them, {int(x["stopped"])} stopped trading',
                               x['cases'] < MIN_CASES)
        rows.append(f'<tr><th>{esc(r["label"])}</th>{cells}</tr>')
    st.html(f'<div class="ev-wrap"><table class="ev-t"><thead><tr><th>Signal</th>{heads}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    ctl = long[(long['signal'] == 'random') & (long['part'] == 'all') & (long['horizon'] == '6M')]
    kit.caption('Beside each average: its likely range. A year\'s cases show on hover. For a sale, below zero is the warning working. Faded: under '
                f'{MIN_CASES} cases.' + (f' Companies picked at random, the check on the measure: {ctl["mean"].iloc[0]:+.1f}%.' if len(ctl) else ''))


def portfolio() -> None:
    """The picks held as a portfolio, beside random strong shares: is it the insiders, or only strength? (insiders_clean/backtests.py)"""
    lost = [str(y) for y, (p, n) in bt.YEARS.items() if p < n]
    st.html('<h2 class="dt-h2">Do insider picks beat simply buying strong shares?</h2><p class="qa-answer">'
            'Not reliably: level in 2010 to 2015, ahead in 2020 to 2026</p><p class="qa-why">'
            + esc('The two buys under Worth reading, held as a portfolio: 25 equal places, six months each, 0.25% cost each way. They beat the Nifty '
                  '500 in both periods. The harder test is random shares also within 5% of their 52-week high, bought on the same days: the picks beat '
                  f'{bt.AHEAD_OF_STRONG["2010-15"]:.0f}% of 200 such portfolios in 2010-15 and {bt.AHEAD_OF_STRONG["2020-26"]}% in 2020-26. From ₹500 Cr up, '
                  f'as this site lists today, they beat only {bt.AHEAD_OF_STRONG_BIG_2010}% in 2010-15 ({bt.LINES[bt.BIG][0][0]}% a year against '
                  f'{bt.STRONG_BIG_2010}%). So a buy here is a reason to study a strong share, not to buy it unread.') + '</p>')

    def cell(v, fall=None):
        return _pct_cell(v, f'fell {abs(fall):.0f}%' if fall is not None else '', 'percent a year' + (f'; worst fall {fall}%' if fall is not None else ''))
    rows = ''.join(f'<tr><th>{esc(k)}</th>{cell(*a)}{cell(*b)}{cell(c)}</tr>' for k, (a, b, c) in bt.LINES.items())
    st.html('<div class="ev-wrap"><table class="ev-t ev-p"><thead><tr><th>A year</th><th>2010-15</th><th>2020-26</th><th>Begun 2024</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')
    kit.caption('"Fell": the worst fall on the way. A dot: not measured. The signals were chosen on 2016 to 2025, so 2020-26 flatters them; '
                '2010-15 took no part in the choice. The random lines are the middle of 200 portfolios.')
    heads = ''.join(f'<th>{y}</th>' for y in bt.YEARS)
    lines = ''.join(f'<tr><th>{esc(name)}</th>' + ''.join(_pct_cell(v[i], '', f'{y}') for y, v in bt.YEARS.items()) + '</tr>'
                    for i, name in enumerate((bt.PICKS, bt.NIFTY)))
    st.html(f'<div class="ev-wrap"><table class="ev-t"><thead><tr><th>Year by year</th>{heads}</tr></thead><tbody>{lines}</tbody></table></div>')
    kit.caption(f'Behind the Nifty 500 in {", ".join(lost[:-1])} and {lost[-1]}; 2014 alone made most of the 2010-15 gain. 2010 is from July, 2026 to 24 '
                'December. 2016 to 2019 were not run as a portfolio. No dividends, no tax.')


def _names(df: pd.DataFrame, securities: pd.DataFrame) -> pd.DataFrame:
    """Company name and NSE symbol from the securities list (its name column is display_name), keeping any
    the artifact already carries."""
    sec = securities.drop_duplicates('isin').set_index('isin') if not securities.empty else pd.DataFrame()
    df = df.copy()
    for col, src in (('company', 'display_name'), ('nse_symbol', 'nse_symbol')):
        mapped = df['isin'].map(sec[src]) if src in sec else pd.Series(None, index=df.index, dtype=object)
        df[col] = mapped.combine_first(df[col]) if col in df else mapped
    if 'name' in sec:
        df['company'] = df['company'].fillna(df['isin'].map(sec['name']))
    return df


def render():
    ctx = load()
    kit.head('Evidence', 'How stocks did after each kind of filing was made public, against shares that trade about as much, after costs.')
    ten_years(store.artifact('artifacts/long_test.parquet'))
    portfolio()
    summ = store.artifact('artifacts/track_summary.parquet')
    if summ.empty or 'mean_peer' not in summ:      # absent, or written before the measure changed (26 Dec 2026)
        kit.note('Not measured yet.', 'The nightly precompute writes the track record after the first run with prices.')
        return
    ev = store.artifact('artifacts/track_events.parquet')
    skipped = ev['why'].value_counts() if 'why' in ev else pd.Series(dtype=int)
    ev = ev[ev['why'] == 'ok'] if 'why' in ev else ev
    first = pd.to_datetime(ev['day']).min() if not ev.empty else None
    last = pd.to_datetime(ev['entry_date']).max() if not ev.empty else None
    months = max(1, round((last - first).days / 30.4)) if first is not None and last is not None else 0
    kit.tiles([
        kit.Tile('Events measured', kit.count(len(ev)), f'{kit.day(first)} to {kit.day(last)}'),
        kit.Tile('History', f'{months} months', 'our own record: an early read, not proof'),
        kit.Tile('Entry · costs', f'Next close · {track.COST_PCT:.2f} pts', 'first session after the day made public; round trip, buys only'),
    ])
    # The answers first (audit 19 Nov 2026: the live record sat in a grey subtitle under a scorecard whose "ahead" tags
    # read as a green light): what our own year says, and what the record kept since says.
    ahead, behind = [], []
    for sig, label in track.SIGNALS.items():
        k = evidence.verdict(summ[[c for c in summ if not c.startswith('ten_')]], sig)['kind']
        (ahead if k == 'leaning_positive' else behind if k == 'drag' else []).append(label)
    st.html('<h2 class="dt-h2">What does our own year of filings say?</h2><p class="qa-answer">'
            + (esc('Ahead: ' + ', '.join(ahead)) if ahead else 'None is clearly ahead') + '</p><p class="qa-why">'
            + esc((f'Behind: {", ".join(behind)}. ' if behind else '')
                  + f'Ahead or behind only when the whole likely range is on that side of zero, with {MIN_CASES} cases or more, over {months} '
                    'months. Where the ten years above cover the signal, they decide.')
            + '</p>')
    fw = store.artifact('artifacts/forward_outcomes.parquet')
    if not fw.empty and 'peer_1M' in fw:
        x1, x3 = (pd.to_numeric(fw[f'peer_{h}'], errors='coerce').dropna() for h in ('1M', '3M'))
        if len(x1):
            ans = f'1 month: average {x1.mean():+.1f}% against similar shares ({len(x1)} cases)' + (
                f'; 3 months: {x3.mean():+.1f}% ({len(x3)})' if len(x3) else '; no 3-month result yet')
            st.html('<h2 class="dt-h2">Is it working since we started recording?</h2>'
                    f'<p class="qa-answer">{esc(ans)}</p><p class="qa-why">The forward record: each signal stamped the night it fired '
                    'and never edited. It is the test the history above has to pass; where the two disagree, trust this one more as '
                    'it grows.</p>')
    bench = st.segmented_control('Benchmark', [PEERS, NIFTY], default=PEERS, key='tr_bench',
                                 label_visibility='collapsed') or PEERS
    peers = bench == PEERS
    if 'restricted' in ev:
        free = st.toggle('Tradable only', value=False, key='tr_free',
                         help='Leave out events where, on the day made public, the stock was trade for trade, on the SME board, '
                              f'or locked at its band on any of the last {track.LOCK_WINDOW} sessions (judged on that day, no hindsight)')
        if free:
            ev = ev[~ev['restricted'].astype(bool)]
            summ = track.summary(ev)
            kit.caption(f'{kit.count(len(ev))} events a reader could trade freely on the day; the scorecard below is re-measured on them.')
    index = 'shares that trade about as much' if peers else 'Nifty 500'
    with kit.card('Scorecard', 'tr_score', f'average return less {index}, after costs · share of cases that beat it'):
        heads = (''.join(f'<th title="Average return over {h} less {index}, after costs; the share of cases that beat it">{h}</th>'
                         for h in track.HORIZONS)
                 + '<th title="Cases with a complete 3-month window">Cases</th>'
                 + '<th title="Median move from the last trade date to the day made public (sessions in between)">Before</th>'
                 + '<th title="The read of our own year: against similar shares, 30+ cases, its whole likely range on one side of zero">Read</th>')
        rows = []
        for sig, label in track.SIGNALS.items():
            g = summ[summ['signal'] == sig].set_index('horizon')
            if g.empty:
                continue
            got = [_cell(g.loc[h] if h in g.index else None, peers) for h in track.HORIZONS]
            cells = ''.join(c for c, _ in got)
            n3 = dict(zip(track.HORIZONS, (n for _, n in got))).get('3M', 0)
            cells += f'<td class="n">{kit.count(n3) if n3 else "·"}</td>'
            pre = g['median_pre_move'].iloc[0] if 'median_pre_move' in g else None
            lag = g['median_lag'].iloc[0] if 'median_lag' in g else None
            cells += (f'<td class="n" title="{lag:.0f} sessions">{kit.pct(pre, 1, signed=True)}</td>'
                      if pre is not None and pd.notna(pre) and lag is not None and pd.notna(lag) else '<td class="na">—</td>')
            v = evidence.verdict(summ[[c for c in summ if not c.startswith('ten_')]], sig)
            cells += f'<td class="rd">{kit.tag(v["tag"].replace("Early read: ", ""), v["tone"])}</td>'
            rows.append(f'<tr><th>{esc(label)}</th>{cells}</tr>')
        st.html(f'<div class="ev-wrap"><table class="ev-t"><thead><tr><th>Signal</th>{heads}</tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')
        left = ', '.join(f'{int(n):,} {w}' for w, n in skipped.items() if w != 'ok')
        kit.caption(f'faded: under {MIN_CASES} cases · one event per company per signal per 21 sessions'
                    + (f' · not measured, as a reader could not have bought: {left}' if left else ''))

    _forward(ctx, peers)
    _basket(ctx)
    if ev.empty:
        return
    with kit.card('Every case', 'tr_cases', 'pick a signal; newest first'):
        pick = st.selectbox('Signal', list(track.SIGNALS), format_func=track.SIGNALS.get, key='tr_sig',
                            label_visibility='collapsed')
        rows = _names(ev[ev['signal'] == pick], ctx.securities).sort_values('day', ascending=False)
        kit.table(rows, [
            kit.Col('company', 'Company', 'co'), kit.Col('day', 'Made public', 'date'),
            kit.Col('entry_price', 'Entry', 'price', phone=False), kit.Col('value', 'Value', 'money', phone=False),
            kit.Col('pre_move', 'Before public', 'spct', phone=False), kit.Col('lag_sessions', 'Lag', 'num', phone=False),
            *([kit.Col('restriction', 'Tradability', phone=False)] if 'restriction' in rows else []),
            *[kit.Col(f'peer_{h}' if peers else f'excess_{h}', f'{h} vs {"similar" if peers else "Nifty"}', 'spct',
                      phone=(h in ('1M', '3M'))) for h in track.HORIZONS],
        ], limit=200)


def _forward(ctx, peers: bool):
    """The forward record: signals stamped the night they fired, never edited
    (insiders_clean/track.py). Drawn once it holds a row."""
    fw = store.artifact('artifacts/forward_outcomes.parquet')
    if fw.empty or 'peer_1M' not in fw:
        return
    uni = store.universe_isins()
    outside = int((~fw['isin'].isin(uni)).sum()) if uni is not None else 0
    if outside:
        fw = fw[fw['isin'].isin(uni)]
    fw = _names(fw, ctx.securities)
    fw['label'] = fw['signal'].map(track.SIGNALS).fillna(fw['signal'])
    started = pd.to_datetime(fw['recorded_at']).min()
    done = {h: fw[f'peer_{h}' if peers else f'excess_{h}'].dropna() for h in track.HORIZONS}
    sub = ' · '.join(f'{h} {kit.pct(x.mean(), 1, signed=True)} ({kit.plural(len(x), "case")})' for h, x in done.items() if len(x))
    with kit.card('Forward record', 'tr_fwd', f'recorded the night each signal fired since {kit.day(started)}, never edited · '
                  + (f'average excess {sub}' if sub else 'no complete window yet')):
        if outside:
            kit.caption(f'{kit.plural(outside, "row")} of companies now under ₹100 Cr not shown (the record itself is never edited)')
        kit.table(fw.sort_values(['day', 'recorded_at'], ascending=False), [
            kit.Col('company', 'Company', 'co'), kit.Col('label', 'Signal', 'text'),
            kit.Col('day', 'Made public', 'date'), kit.Col('recorded_at', 'Recorded', 'date', phone=False),
            kit.Col('close_at_record', 'Close then', 'price', phone=False), kit.Col('entry_price', 'Entry', 'price', phone=False),
            *[kit.Col(f'peer_{h}' if peers else f'excess_{h}', f'{h} vs {"similar" if peers else "Nifty"}', 'spct',
                      phone=(h == '1M')) for h in track.HORIZONS],
        ], limit=200)


def _basket(ctx):
    """Model basket: a paper portfolio on fixed rules from the forward record
    (insiders_clean/basket.py). Drawn once it holds a position."""
    pos = store.artifact('artifacts/basket_positions.parquet')
    if pos.empty:
        return
    nav = store.artifact('artifacts/basket_nav.parquet')
    pos = _names(pos, store.names())
    pos['label'] = pos['signal'].map(track.SIGNALS).fillna(pos['signal'])
    closed = pos[pos['status'] == 'closed']
    with kit.card('Model basket', 'tr_basket', f'paper portfolio, rules fixed in advance (version {basket.BASKET_VERSION}): '
                  f'every forward-record signal with an "ahead" early read, no surveillance or tight-band flag, '
                  f'equal weight, held {basket.HOLD_SESSIONS} sessions, {basket.COST_PCT:.2f} pts cost each'):
        if not nav.empty:
            b, i = float(nav['basket'].iloc[-1]), float(nav['index'].iloc[-1])
            kit.tiles([
                kit.Tile('Basket', kit.pct(b - 100, 1, signed=True), f'since {kit.day(nav["date"].iloc[0])}', 'up' if b > 100 else 'down'),
                kit.Tile('Nifty 500, same days', kit.pct(i - 100, 1, signed=True), 'price index'),
                kit.Tile('Open positions', kit.count(int((pos['status'] == 'open').sum())), f'{kit.count(len(closed))} closed'),
                kit.Tile('Closed in profit', f'{(closed["ret"] > 0).mean() * 100:.0f}%' if len(closed) else '—',
                         f'median {kit.pct(closed["ret"].median(), 1, signed=True)}' if len(closed) else 'none closed yet'),
            ])
            chart = charts.basket_vs_index(nav)
            if chart is not None:
                st.altair_chart(chart, width='stretch')
        kit.table(pos.sort_values(['status', 'entry_date'], ascending=[False, False]), [
            kit.Col('company', 'Company', 'co'), kit.Col('label', 'Signal', 'text', phone=False),
            kit.Col('entry_date', 'Entry', 'date'), kit.Col('entry_price', 'Entry price', 'price', phone=False),
            kit.Col('status', 'Status', 'text', phone=False), kit.Col('ret', 'Return after costs', 'spct'),
        ], limit=200)
