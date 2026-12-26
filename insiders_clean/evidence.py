"""What the measured record says about a signal, in one plain sentence.

Two records, the longer first. The ten-year test (docs/LONG_TEST.md) decides for every signal it covers; the nightly record
of our own filings since Oct 2025 (insiders_clean/track.py) decides only for the rest. Both judge the average return after
costs against shares that traded about as much on the day, never the median alone and never Nifty 500 (26 Dec 2026).

  leaning_positive ten years: holds in 2016-2021 and again in 2022-2025. Else our own record: the average is above peers at
                   3 months and at 6 (when it has enough cases), and the whole 90% range at the longer one is above zero
  drag             the same below zero
  no_edge          anything else, including a signal the ten years did not bear out whatever our own record says
  few              fewer than MIN_CASES cases at 3 months: too few to judge
  not_measured     no row for the signal
"""
from __future__ import annotations

import pandas as pd

MIN_CASES = 30
PEERS = 'shares that trade about as much'
SHORT, TEN = 'about a year of history', '2016 to 2025'
CAVEAT = '. About a year of history, so a hint, not proof; the reasons below matter more.'
NONE = {'kind': 'not_measured', 'tone': 'mute', 'tag': 'Not measured', 'text': 'Not measured yet.', 'said': 'Not measured yet', 'span': ''}


def with_ten_years(summary: pd.DataFrame, long: pd.DataFrame | None) -> pd.DataFrame:
    """The nightly summary with the ten-year result of each signal on its rows (ten_*), so every reader has both. `long`:
    artifacts/long_test.parquet; without it the nightly record stands alone."""
    if long is None or long.empty or summary.empty:
        return summary
    d = long[(long['part'] == 'all') & (long['horizon'] == '6M') & (long['signal'] != 'random')].drop_duplicates('signal')
    t = d[['signal', 'verdict', 'mean', 'low', 'high', 'median', 'beat', 'cases']]
    t = t.rename(columns={c: f'ten_{c}' for c in t.columns if c != 'signal'})
    # a kind only the ten-year test has (individuals', companies' and foreign funds' deals): a row with no cases of our own
    only = t[~t['signal'].isin(summary['signal'])].assign(horizon='6M', cases=0)
    out = summary.merge(t, on='signal', how='left')
    return pd.concat([out, only], ignore_index=True) if len(only) else out


def ten_years(summary: pd.DataFrame | None, signal: str) -> dict | None:
    """The ten-year result at six months: verdict, mean, low, high, median, beat, cases. None when not tested."""
    if summary is None or summary.empty or 'ten_verdict' not in summary:
        return None
    hit = summary[(summary['signal'] == signal) & summary['ten_verdict'].notna()]
    return None if hit.empty else {k: hit.iloc[0][f'ten_{k}'] for k in ('verdict', 'mean', 'low', 'high', 'median', 'beat', 'cases')}


def _row(summary: pd.DataFrame, signal: str, horizon: str):
    if 'mean_peer' not in summary:      # written before 26 Dec 2026: median against Nifty 500, no longer a reading
        return None
    hit = summary[(summary['signal'] == signal) & (summary['horizon'] == horizon)]
    if hit.empty or not int(hit['cases'].iloc[0]):
        return None
    r = hit.iloc[0]
    return {'n': int(r['cases']), 'mean': float(r['mean_peer']), 'low': float(r['low']), 'high': float(r['high']),
            'median': float(r['median_peer']), 'beat': float(r['beat_peer'])}


def _said(mean, low, high, n, months) -> str:
    rng = '' if pd.isna(low) else f', likely between {low:+.1f}% and {high:+.1f}%'
    return f'Average {mean:+.1f}% against {PEERS}, over {months} months after costs{rng} ({int(n):,} cases)'


def verdict(summary: pd.DataFrame | None, signal: str) -> dict:
    """{'kind', 'tone', 'tag', 'text', 'said' (the text without its caveat), 'span' (the history it rests on)}; tone is
    the kit's tag tone (buy, sell, mute)."""
    if summary is None or summary.empty:
        return dict(NONE)
    ten = ten_years(summary, signal)
    if ten is not None:
        said = _said(ten['mean'], ten['low'], ten['high'], ten['cases'], 6)
        if ten['verdict'] != 'holds':
            kind, tone, tag, tail = 'no_edge', 'mute', 'Ten years: not shown to work', ' It did not hold in both halves of 2016 to 2025.'
        elif ten['mean'] > 0:
            kind, tone, tag, tail = 'leaning_positive', 'buy', 'Ten years: ahead', ' It held in 2016 to 2021 and again in 2022 to 2025.'
        else:
            kind, tone, tag, tail = 'drag', 'sell', 'Ten years: behind', ' It held in 2016 to 2021 and again in 2022 to 2025.'
        return {'kind': kind, 'tone': tone, 'tag': tag, 'text': said + '.' + tail, 'said': said, 'span': TEN}
    r3, r6 = _row(summary, signal, '3M'), _row(summary, signal, '6M')
    if r3 is None:
        return dict(NONE)
    if r3['n'] < MIN_CASES:
        said = f'Only {r3["n"]} cases have a 3-month result (average {r3["mean"]:+.1f}% against {PEERS}): too few to judge'
        return {'kind': 'few', 'tone': 'mute', 'tag': 'Too few cases', 'text': said + '.', 'said': said, 'span': SHORT}
    six = r6 if r6 is not None and r6['n'] >= MIN_CASES else None
    j, months = (six, 6) if six else (r3, 3)
    said = _said(j['mean'], j['low'], j['high'], j['n'], months)
    if r3['mean'] > 0 and j['low'] > 0:      # a blank range (under four months of cases) is neither
        kind, tone, tag = 'leaning_positive', 'buy', 'Early read: ahead'
    elif r3['mean'] < 0 and j['high'] < 0:
        kind, tone, tag = 'drag', 'sell', 'Early read: behind'
    else:
        kind, tone, tag = 'no_edge', 'mute', 'Early read: no edge'
    return {'kind': kind, 'tone': tone, 'tag': tag, 'text': said + CAVEAT, 'said': said, 'span': SHORT}
